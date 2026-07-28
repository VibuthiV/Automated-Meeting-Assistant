"""
Microsoft Teams — Browser Automation (Production)
====================================================
Joins a Teams meeting via the web client using Playwright.
Handles the "Continue on this browser" flow and delegates pre-join form
handling to join_agent for name and custom registration fields.

Meeting End Detection:
  - "Call ended" banner
  - URL change away from Teams domain
  - "Rejoin" button appearing
  - 3-confirmation rule with 2-second gaps
  - 4-hour hard limit fallback

First Run:
  - Browser opens visibly → log into your Microsoft account manually
  - Session is saved to /session/ → all future runs are automatic
"""

import os
import time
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
    Launch browser, navigate to Teams meeting URL, join via web.
    Delegates pre-join form filling to join_agent.

    Args:
        meeting_url:    Full Teams meeting URL.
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

    print(f"[Teams] Navigating to: {meeting_url}")
    page.goto(meeting_url, wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(6000)

    # ── Click "Continue on this browser" / "Join on the web" ─
    try:
        web_btn = page.locator(
            'a:has-text("Continue on this browser"), '
            'button:has-text("Continue on this browser"), '
            'a:has-text("Join on the web instead"), '
            'button:has-text("Join on the web instead")'
        ).first
        if web_btn.is_visible(timeout=10000):
            web_btn.click()
            page.wait_for_timeout(5000)
            print("[Teams] Clicked 'Continue on this browser'")
    except Exception:
        print("[Teams] Already in web client or no web-join link found")

    # ── Turn off microphone ──────────────────────────────────
    try:
        mic_toggle = page.locator(
            '[data-tid="toggle-mute"], '
            '[aria-label*="Microphone" i], '
            '[aria-label*="microphone" i]'
        ).first
        if mic_toggle.is_visible(timeout=5000):
            mic_toggle.click()
            page.wait_for_timeout(500)
            print("[Teams] Microphone muted")
    except Exception:
        pass

    # ── Turn off camera ──────────────────────────────────────
    try:
        cam_toggle = page.locator(
            '[data-tid="toggle-video"], '
            '[aria-label*="Camera" i], '
            '[aria-label*="camera" i]'
        ).first
        if cam_toggle.is_visible(timeout=3000):
            cam_toggle.click()
            page.wait_for_timeout(500)
            print("[Teams] Camera turned off")
    except Exception:
        pass

    # ── Pre-Join Form Agent ──────────────────────────────────
    # Handles display name, any custom registration fields, and clicks
    # the join button when done.
    import join_agent
    agent_result = join_agent.run(
        page,
        platform='teams',
        meeting_config=meeting_config,
        socketio=socketio,
        bot_state=bot_state,
        session_id=f'teams_{id(page)}',
    )

    if agent_result.get('aborted'):
        print(f"[Teams] Join agent aborted: {agent_result.get('abort_reason')}")
        return browser, page, pw

    page.wait_for_timeout(5000)
    print("[Teams] Join sequence complete")

    return browser, page, pw


ALONE_TIMEOUT = 120              # 2 minutes alone → auto-exit


def detect_meeting_end(page, recorder):
    """
    Block until the Teams meeting ends. Uses a 3-confirmation rule.
    Checks:
      1. URL no longer on Teams domain
      2. "Call ended" / "Meeting ended" banner text
      3. "Rejoin" button appearing
      4. Bot is alone for 2+ minutes (all others left)
      5. Prolonged silence (3 min)
      6. Hard limit: 4 hours
    """
    print("[Teams] Monitoring for meeting end...")
    meeting_start = time.time()
    confirmation_count = 0
    last_confirmed_reason = ""
    alone_since = None

    while True:
        try:
            elapsed = time.time() - meeting_start

            # ── Hard limit: 4 hours ──────────────────────────
            if elapsed >= MAX_MEETING_DURATION:
                print(f"[Teams] Hard limit reached ({MAX_MEETING_DURATION}s) — ending")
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

                print(f"[Teams] End signal ({confirmation_count}/{CONFIRMATION_REQUIRED}): {reason}")

                if confirmation_count >= CONFIRMATION_REQUIRED:
                    print(f"[Teams] Meeting ended (confirmed {CONFIRMATION_REQUIRED}x): {reason}")
                    return

                time.sleep(CONFIRMATION_GAP)
                continue
            else:
                if confirmation_count > 0:
                    print("[Teams] End signal cleared — resetting")
                confirmation_count = 0
                last_confirmed_reason = ""

        except Exception as e:
            print(f"[Teams] Detection error: {e}")
            return

        time.sleep(CHECK_INTERVAL)


def _check_meeting_ended(page, recorder, alone_since):
    """
    Run all Teams meeting-end detection checks.
    Returns (is_ended: bool, reason: str, alone_since: float|None).
    """
    import re

    # ── Check 1: URL changed ─────────────────────────────
    try:
        current_url = page.url
        if ('teams.microsoft.com' not in current_url
                and 'teams.live.com' not in current_url):
            return True, "URL navigated away from Teams", alone_since
    except Exception:
        return True, "Page inaccessible (likely closed)", alone_since

    # ── Check 2: End/call-ended text on page ─────────────
    try:
        page_text = page.inner_text('body').lower()
        end_phrases = [
            'meeting has ended',
            'the meeting has ended',
            'you left the meeting',
            'call ended',
            "you've been removed",
            'the call has ended',
            'you were removed from the meeting',
            'your meeting has expired',
            'this meeting has ended',
        ]
        for phrase in end_phrases:
            if phrase in page_text:
                return True, f"End text: '{phrase}'", alone_since
    except Exception:
        pass

    # ── Check 3: Rejoin button appeared ──────────────────
    try:
        rejoin_selectors = [
            'button:has-text("Rejoin")',
            'button:has-text("rejoin")',
            '[data-tid="rejoin-call-button"]',
            'button:has-text("Return to call")',
        ]
        for selector in rejoin_selectors:
            btn = page.locator(selector).first
            if btn.is_visible(timeout=500):
                return True, f"Rejoin button appeared ({selector})", alone_since
    except Exception:
        pass

    # ── Check 4: Call-ended banner (Teams-specific) ──────
    try:
        banner_selectors = [
            '[data-tid="call-ended-banner"]',
            '[class*="call-ended"]',
            '[class*="callEnded"]',
        ]
        for selector in banner_selectors:
            banner = page.locator(selector).first
            if banner.is_visible(timeout=500):
                return True, f"Call-ended banner visible ({selector})", alone_since
    except Exception:
        pass

    # ── Check 5: Alone in meeting for 2+ minutes ─────────
    try:
        participant_count = _get_teams_participant_count(page)
        if participant_count is not None:
            if participant_count <= 1:
                if alone_since is None:
                    alone_since = time.time()
                    print(f"[Teams] Bot appears alone (participants={participant_count}) — starting {ALONE_TIMEOUT}s countdown")
                else:
                    alone_duration = time.time() - alone_since
                    remaining = ALONE_TIMEOUT - alone_duration
                    if alone_duration >= ALONE_TIMEOUT:
                        return True, "Alone in meeting (all others left)", alone_since
                    elif int(remaining) % 30 == 0 and remaining > 0:
                        print(f"[Teams] Still alone — {int(remaining)}s until auto-exit")
            else:
                if alone_since is not None:
                    print(f"[Teams] Participants re-joined (count={participant_count}) — cancelling auto-exit")
                    alone_since = None
    except Exception:
        pass

    # ── Check 6: Prolonged silence ───────────────────────
    if recorder.is_silent(SILENCE_THRESHOLD):
        return True, f"{SILENCE_THRESHOLD}s of silence detected", alone_since

    return False, "", alone_since


def _get_teams_participant_count(page):
    """
    Try multiple strategies to get current participant count in Teams web client.
    Returns the count as an int, or None if detection fails.
    """
    import re

    # Strategy 1: Roster button badge / aria-label
    try:
        btn_selectors = [
            '[aria-label*="participant" i]',
            '[aria-label*="People" i]',
            '[data-tid="roster-button"]',
            '#roster-button',
        ]
        for selector in btn_selectors:
            btn = page.locator(selector).first
            if btn.is_visible(timeout=500):
                label = btn.get_attribute('aria-label') or ''
                text = btn.inner_text() or ''
                # Extract number from "People (3)" or "3 participants"
                nums = re.findall(r'\d+', label + ' ' + text)
                if nums:
                    return int(nums[0])
    except Exception:
        pass

    # Strategy 2: Count roster list items
    try:
        list_selectors = [
            '[data-tid="roster-participant"]',
            '[class*="roster-participant"]',
            '.calling-roster-section li',
        ]
        for selector in list_selectors:
            items = page.locator(selector)
            count = items.count()
            if count > 0:
                return count
    except Exception:
        pass

    # Strategy 3: Check for alone indicators in page text
    try:
        body_text = page.inner_text('body').lower()
        alone_phrases = [
            "you're the only one here",
            'waiting for others to join',
            'no one else has joined',
            'only you are in this call',
        ]
        for phrase in alone_phrases:
            if phrase in body_text:
                return 1
    except Exception:
        pass

    return None

