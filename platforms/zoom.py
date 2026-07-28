"""
Zoom — Browser Automation (Production)
=========================================
Joins a Zoom meeting via the web client using Playwright.
Handles the "Join from Your Browser" flow and delegates pre-join form
handling to join_agent for name, email, passcode, and custom fields.

Meeting End Detection:
  - "Meeting has ended" dialog
  - Join button reappearing (you got kicked)
  - Page redirect away from zoom.us
  - 3-confirmation rule with 2-second gaps
  - 4-hour hard limit fallback

First Run:
  - Browser opens visibly → log into Zoom if needed
  - Session is saved to /session/ → all future runs are automatic
"""

import os
import time
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

SESSION_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'session')

# ── Detection Constants ──────────────────────────────────────
SILENCE_THRESHOLD = 180          # 3 minutes of silence
CONFIRMATION_REQUIRED = 3        # Must detect end 3 times in a row
CONFIRMATION_GAP = 2             # Seconds between confirmation checks
MAX_MEETING_DURATION = 4 * 3600  # 4 hours hard limit
CHECK_INTERVAL = 5               # Seconds between detection cycles


def join_meeting(meeting_url, socketio=None, bot_state=None, meeting_config=None):
    """
    Launch browser, navigate to Zoom meeting URL, join via the web client.
    Delegates pre-join form filling to join_agent.

    Args:
        meeting_url:    Full Zoom meeting URL (e.g., https://zoom.us/j/123456789)
        socketio:       Flask-SocketIO instance for real-time UI updates.
        bot_state:      Shared bot state dict for cross-thread communication.
        meeting_config: Dict with user-supplied overrides (name, email, etc.)

    Returns:
        (browser_context, page)
    """
    pw = sync_playwright().start()

    browser = pw.chromium.launch_persistent_context(
        user_data_dir=SESSION_DIR,
        headless=False,
        args=[
            '--use-fake-ui-for-media-stream',
            '--disable-blink-features=AutomationControlled',
            '--no-sandbox',
        ],
        ignore_default_args=['--enable-automation'],
        channel='chromium',
    )

    page = browser.pages[0] if browser.pages else browser.new_page()

    print(f"[Zoom] Navigating to: {meeting_url}")
    page.goto(meeting_url, wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(5000)

    # ── Click "Join from Your Browser" (skip Zoom app download) ──
    try:
        join_browser = page.locator(
            'a:has-text("Join from Your Browser"), '
            'a:has-text("join from your browser"), '
            'a:has-text("Launch Meeting")'
        ).first
        if join_browser.is_visible(timeout=10000):
            join_browser.click()
            page.wait_for_timeout(3000)
            print("[Zoom] Clicked 'Join from Your Browser'")
    except Exception:
        print("[Zoom] Already in web client or no browser-join link found")

    # ── Accept cookies / terms dialog ───────────────────────
    try:
        agree_btn = page.locator(
            'button:has-text("I Agree"), '
            'button:has-text("Accept"), '
            'button:has-text("Close"), '
            '#onetrust-accept-btn-handler'
        ).first
        if agree_btn.is_visible(timeout=3000):
            agree_btn.click()
            page.wait_for_timeout(500)
            print("[Zoom] Clicked cookie agreement/accept button")
    except Exception:
        pass

    # ── Extract passcode from URL if present ─────────────────
    config = dict(meeting_config or {})
    try:
        parsed_url = urlparse(meeting_url)
        queries = parse_qs(parsed_url.query)
        pwd = queries.get('pwd', [''])[0]
        if pwd and 'passcode' not in config:
            config['passcode'] = pwd
            print(f"[Zoom] Extracted passcode from URL: {pwd[:4]}...")
    except Exception:
        pass

    # ── Pre-Join Form Agent ──────────────────────────────────
    # Handles passcode, name, email, custom registration fields, checkboxes,
    # and clicks the Join button when done.
    import join_agent
    agent_result = join_agent.run(
        page,
        platform='zoom',
        meeting_config=config,
        socketio=socketio,
        bot_state=bot_state,
        session_id=f'zoom_{id(page)}',
    )

    if agent_result.get('aborted'):
        print(f"[Zoom] Join agent aborted: {agent_result.get('abort_reason')}")
        return browser, page, pw

    page.wait_for_timeout(5000)

    # ── Click "Join without Video" if prompted in preview ───
    try:
        no_video_btn = page.locator(
            'button:has-text("Join without Video"), '
            'button:has-text("Join without video"), '
            '.preview-join-button'
        ).first
        if no_video_btn.is_visible(timeout=5000):
            no_video_btn.click()
            print("[Zoom] Clicked 'Join without Video'")
            page.wait_for_timeout(2000)
    except Exception:
        pass

    # ── Join Audio (Computer Audio) if prompted ──────────────
    try:
        audio_btn = page.locator(
            'button:has-text("Join Audio by Computer"), '
            'button:has-text("Join with Computer Audio"), '
            '.join-audio-by-computer, '
            '.join-audio-container button'
        ).first
        if audio_btn.is_visible(timeout=5000):
            audio_btn.click()
            print("[Zoom] Joined computer audio")
    except Exception:
        pass

    # ── Mute microphone ──────────────────────────────────────
    try:
        mute_btn = page.locator(
            '[aria-label*="mute" i], '
            '[aria-label*="Mute" i], '
            '.join-audio-container button'
        ).first
        if mute_btn.is_visible(timeout=5000):
            # check if it is currently unmuted
            label = mute_btn.get_attribute('aria-label') or ''
            if 'unmute' not in label.lower():
                mute_btn.click()
                print("[Zoom] Microphone muted")
    except Exception:
        pass

    # ── Stop video ───────────────────────────────────────────
    try:
        video_btn = page.locator(
            '[aria-label*="stop video" i], '
            '[aria-label*="Stop Video" i], '
            '.send-video-container button'
        ).first
        if video_btn.is_visible(timeout=3000):
            label = video_btn.get_attribute('aria-label') or ''
            if 'start video' not in label.lower():
                video_btn.click()
                print("[Zoom] Video stopped")
    except Exception:
        pass

    # ── Check for Captcha warning ────────────────────────────
    try:
        captcha = page.locator('[class*="captcha" i], #captcha, img[src*="captcha" i]').first
        if captcha.is_visible(timeout=1000):
            print("[Zoom] WARNING: Captcha detected! Please solve it manually in the browser window.")
    except Exception:
        pass

    page.wait_for_timeout(3000)
    print("[Zoom] Join sequence complete")

    return browser, page, pw


ALONE_TIMEOUT = 120              # 2 minutes alone → auto-exit


def detect_meeting_end(page, recorder):
    """
    Block until the Zoom meeting ends. Uses a 3-confirmation rule.
    Checks:
      1. URL no longer on zoom.us
      2. "Meeting has ended" dialog text
      3. Join button reappearing (kicked out)
      4. Bot is alone for 2+ minutes (all others left)
      5. Prolonged silence (3 min)
      6. Hard limit: 4 hours
    """
    print("[Zoom] Monitoring for meeting end...")
    meeting_start = time.time()
    confirmation_count = 0
    last_confirmed_reason = ""
    alone_since = None

    while True:
        try:
            elapsed = time.time() - meeting_start

            # ── Hard limit: 4 hours ──────────────────────────
            if elapsed >= MAX_MEETING_DURATION:
                print(f"[Zoom] Hard limit reached ({MAX_MEETING_DURATION}s) — ending")
                return

            # ── Run all detection checks ─────────────────────
            end_detected, reason, alone_since = _check_meeting_ended(
                page, recorder, alone_since
            )

            if end_detected:
                if reason == last_confirmed_reason:
                    confirmation_count += 1
                else:
                    confirmation_count = 1
                    last_confirmed_reason = reason

                print(f"[Zoom] End signal ({confirmation_count}/{CONFIRMATION_REQUIRED}): {reason}")

                if confirmation_count >= CONFIRMATION_REQUIRED:
                    print(f"[Zoom] Meeting ended (confirmed {CONFIRMATION_REQUIRED}x): {reason}")
                    return

                time.sleep(CONFIRMATION_GAP)
                continue
            else:
                if confirmation_count > 0:
                    print("[Zoom] End signal cleared — resetting")
                confirmation_count = 0
                last_confirmed_reason = ""

        except Exception as e:
            print(f"[Zoom] Detection error: {e}")
            return

        time.sleep(CHECK_INTERVAL)


def _check_meeting_ended(page, recorder, alone_since):
    """
    Run all Zoom meeting-end detection checks.
    Returns (is_ended: bool, reason: str, alone_since: float|None).
    """
    import re

    # ── Check 1: URL changed ─────────────────────────────
    try:
        current_url = page.url
        if 'zoom.us' not in current_url:
            return True, "URL navigated away from zoom.us", alone_since
    except Exception:
        return True, "Page inaccessible (likely closed)", alone_since

    # ── Check 2: End text / dialog ───────────────────────
    try:
        page_text = page.inner_text('body').lower()
        end_phrases = [
            'this meeting has been ended',
            'the host has ended the meeting',
            'meeting has ended',
            'you have been removed',
            'the meeting has ended for everyone',
            'this meeting has ended',
            'the host ended the meeting',
            'meeting ended by host',
            'you were removed from the meeting',
        ]
        for phrase in end_phrases:
            if phrase in page_text:
                return True, f"End text: '{phrase}'", alone_since
    except Exception:
        pass

    # ── Check 3: Join button reappeared (kicked or meeting reset) ──
    try:
        rejoin_selectors = [
            'button:has-text("Rejoin")',
            'button:has-text("Join")',
            '#joinBtn',
            'a:has-text("Join from Your Browser")',
        ]
        for selector in rejoin_selectors:
            btn = page.locator(selector).first
            if btn.is_visible(timeout=500):
                # Verify we're on a post-meeting page, not the initial join
                try:
                    body = page.inner_text('body').lower()
                    # Only trigger if we also see end-related context
                    if any(w in body for w in ['ended', 'left', 'removed', 'rejoin', 'feedback']):
                        return True, f"Post-meeting UI detected ({selector})", alone_since
                except Exception:
                    pass
    except Exception:
        pass

    # ── Check 4: Alone in meeting for 2+ minutes ─────────
    try:
        participant_count = _get_zoom_participant_count(page)
        if participant_count is not None:
            if participant_count <= 1:
                if alone_since is None:
                    alone_since = time.time()
                    print(f"[Zoom] Bot appears alone (participants={participant_count}) — starting {ALONE_TIMEOUT}s countdown")
                else:
                    alone_duration = time.time() - alone_since
                    remaining = ALONE_TIMEOUT - alone_duration
                    if alone_duration >= ALONE_TIMEOUT:
                        return True, "Alone in meeting (all others left)", alone_since
                    elif int(remaining) % 30 == 0 and remaining > 0:
                        print(f"[Zoom] Still alone — {int(remaining)}s until auto-exit")
            else:
                if alone_since is not None:
                    print(f"[Zoom] Participants re-joined (count={participant_count}) — cancelling auto-exit")
                    alone_since = None
    except Exception:
        pass

    # ── Check 5: Prolonged silence ───────────────────────
    if recorder.is_silent(SILENCE_THRESHOLD):
        return True, f"{SILENCE_THRESHOLD}s of silence detected", alone_since

    return False, "", alone_since


def _get_zoom_participant_count(page):
    """
    Try multiple strategies to get current participant count in Zoom web client.
    Returns the count as an int, or None if detection fails.
    """
    import re

    # Strategy 1: Participant button badge / aria-label
    try:
        btn_selectors = [
            '[aria-label*="participant" i]',
            '[aria-label*="Participants" i]',
            '.footer-button-base__button[aria-label*="articipant"]',
            '.participants-header__title',
        ]
        for selector in btn_selectors:
            btn = page.locator(selector).first
            if btn.is_visible(timeout=500):
                label = btn.get_attribute('aria-label') or ''
                text = btn.inner_text() or ''
                # Extract number from "Participants (3)" or "3 participants"
                nums = re.findall(r'\d+', label + ' ' + text)
                if nums:
                    return int(nums[0])
    except Exception:
        pass

    # Strategy 2: Count participant list items
    try:
        list_selectors = [
            '.participants-item',
            '[class*="participant-item"]',
            '.participants-ul li',
        ]
        for selector in list_selectors:
            items = page.locator(selector)
            count = items.count()
            if count > 0:
                return count
    except Exception:
        pass

    # Strategy 3: Check for "waiting for host" or alone indicators
    try:
        body_text = page.inner_text('body').lower()
        alone_phrases = [
            'waiting for the host',
            "you're the only one in this meeting",
            'no one else has joined',
        ]
        for phrase in alone_phrases:
            if phrase in body_text:
                return 1
    except Exception:
        pass

    return None

