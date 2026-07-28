"""
Google Meet — Browser Automation (Production)
================================================
Joins a Google Meet call using Playwright with a saved login session.
Handles mic/camera toggle and delegates pre-join form handling to join_agent.

Meeting End Detection:
  - URL change away from meet.google.com
  - Participant count drops to 0
  - "You left the call" / "Meeting ended" text
  - 3-confirmation rule: condition must be true 3 times consecutively
    with 2-second gaps before declaring meeting ended
  - 4-hour hard limit fallback

First Run:
  - Browser opens visibly → log into your Google account manually
  - Session is saved to /session/ → all future runs are automatic
"""

import os
import time
from playwright.sync_api import sync_playwright

# Session directory stores the browser profile (cookies, login state)
SESSION_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'session')

# ── Detection Constants ──────────────────────────────────────
SILENCE_THRESHOLD = 180          # 3 minutes of silence
CONFIRMATION_REQUIRED = 3        # Must detect end 3 times in a row
CONFIRMATION_GAP = 2             # Seconds between confirmation checks
MAX_MEETING_DURATION = 4 * 3600  # 4 hours hard limit
CHECK_INTERVAL = 5               # Seconds between detection cycles


def join_meeting(meeting_url, socketio=None, bot_state=None, meeting_config=None):
    """
    Launch Chromium with saved Google session, navigate to the Meet URL,
    turn off mic and camera, and use join_agent to handle any pre-join form.

    Args:
        meeting_url:    Full Google Meet URL (e.g., https://meet.google.com/abc-defg-hij)
        socketio:       Flask-SocketIO instance for real-time UI updates.
        bot_state:      Shared bot state dict for cross-thread communication.
        meeting_config: Dict with user-supplied overrides (name, email, etc.)

    Returns:
        (browser_context, page) — caller is responsible for closing the browser.
    """
    pw = sync_playwright().start()

    # Launch persistent context to reuse saved login session
    browser = pw.chromium.launch_persistent_context(
        user_data_dir=SESSION_DIR,
        headless=False,  # Must be visible for first-time login
        args=[
            '--use-fake-ui-for-media-stream',           # Auto-allow mic/cam permissions
            '--disable-blink-features=AutomationControlled',  # Avoid bot detection
            '--no-sandbox',
        ],
        ignore_default_args=['--enable-automation'],
        channel='chromium',
    )

    page = browser.pages[0] if browser.pages else browser.new_page()

    # Navigate to the meeting URL
    print(f"[Meet] Navigating to: {meeting_url}")
    page.goto(meeting_url, wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(6000)  # Let the pre-join screen fully load

    # ── Turn Off Microphone ──────────────────────────────────
    try:
        mic_btn = page.locator('[aria-label*="microphone" i]').first
        if mic_btn.is_visible(timeout=5000):
            mic_btn.click()
            page.wait_for_timeout(500)
            print("[Meet] Microphone muted")
    except Exception:
        print("[Meet] Could not find mic button — may already be muted")

    # ── Turn Off Camera ──────────────────────────────────────
    try:
        cam_btn = page.locator('[aria-label*="camera" i]').first
        if cam_btn.is_visible(timeout=5000):
            cam_btn.click()
            page.wait_for_timeout(500)
            print("[Meet] Camera turned off")
    except Exception:
        print("[Meet] Could not find camera button — may already be off")

    # ── Pre-Join Form Agent ──────────────────────────────────
    # Handles any registration form (name, email, custom questions, etc.)
    # and clicks the join button when done.
    import join_agent
    agent_result = join_agent.run(
        page,
        platform='meet',
        meeting_config=meeting_config,
        socketio=socketio,
        bot_state=bot_state,
        session_id=f'meet_{id(page)}',
    )

    if agent_result.get('aborted'):
        print(f"[Meet] Join agent aborted: {agent_result.get('abort_reason')}")
        # Still return browser/page so caller can clean up
        return browser, page, pw

    page.wait_for_timeout(5000)  # Wait for join to complete
    print("[Meet] Join sequence complete")

    return browser, page, pw


ALONE_TIMEOUT = 120              # 2 minutes alone → auto-exit


def detect_meeting_end(page, recorder):
    """
    Block until the meeting ends. Uses a 3-confirmation rule to avoid
    false positives. Checks multiple signals:

      1. URL changed away from meet.google.com
      2. "You left the call" / "Meeting ended" text on page
      3. Bot is alone in meeting for 2+ minutes (all others left)
      4. Audio silent for 3+ minutes
      5. Hard limit: 4 hours maximum

    A condition must be true 3 consecutive times (2-second gaps)
    before the meeting is declared ended.

    Args:
        page:     Playwright page object (the meeting tab)
        recorder: AudioRecorder instance with .is_silent() method
    """
    print("[Meet] Monitoring for meeting end...")
    meeting_start = time.time()
    confirmation_count = 0
    last_confirmed_reason = ""
    alone_since = None  # Timestamp when bot first detected it's alone

    while True:
        try:
            elapsed = time.time() - meeting_start

            # ── Hard limit: 4 hours ──────────────────────────
            if elapsed >= MAX_MEETING_DURATION:
                print(f"[Meet] Hard limit reached ({MAX_MEETING_DURATION}s) — ending")
                return

            # ── Run all detection checks ─────────────────────
            end_detected, reason, alone_since = _check_meeting_ended(
                page, recorder, alone_since
            )

            if end_detected:
                # Same reason as last time → increment confirmation
                if reason == last_confirmed_reason:
                    confirmation_count += 1
                else:
                    # New reason — restart confirmation
                    confirmation_count = 1
                    last_confirmed_reason = reason

                print(f"[Meet] End signal ({confirmation_count}/{CONFIRMATION_REQUIRED}): {reason}")

                if confirmation_count >= CONFIRMATION_REQUIRED:
                    print(f"[Meet] Meeting ended (confirmed {CONFIRMATION_REQUIRED}x): {reason}")
                    return

                # Wait before next confirmation check
                time.sleep(CONFIRMATION_GAP)
                continue  # Skip the regular interval sleep
            else:
                # Reset confirmation counter if a check passes clean
                if confirmation_count > 0:
                    print(f"[Meet] End signal cleared — resetting confirmation count")
                confirmation_count = 0
                last_confirmed_reason = ""

        except Exception as e:
            # Page closed or navigated away unexpectedly
            print(f"[Meet] Detection error (likely meeting ended): {e}")
            return

        time.sleep(CHECK_INTERVAL)


def _check_meeting_ended(page, recorder, alone_since):
    """
    Run all meeting-end detection checks.
    Returns (is_ended: bool, reason: str, alone_since: float|None).
    """
    import re

    # ── Check 1: URL changed away from Meet ──────────────
    try:
        current_url = page.url
        if 'meet.google.com' not in current_url:
            return True, "URL changed away from meet.google.com", alone_since
    except Exception:
        return True, "Page inaccessible (likely closed)", alone_since

    # ── Check 2: End text on page ────────────────────────
    try:
        page_text = page.inner_text('body').lower()
        end_phrases = [
            'you left the meeting',
            'you left the call',
            'meeting ended',
            'the meeting has ended',
            'return to home screen',
            "you've been removed",
            'meeting code is no longer valid',
            'this call has ended',
            'you were removed from the meeting',
        ]
        for phrase in end_phrases:
            if phrase in page_text:
                return True, f"End text detected: '{phrase}'", alone_since
    except Exception:
        pass  # Page might be transitioning

    # ── Check 3: Alone in meeting for 2+ minutes ─────────
    try:
        participant_count = _get_participant_count(page)
        if participant_count is not None:
            if participant_count <= 1:
                # Bot is alone (count=1 means only the bot itself)
                if alone_since is None:
                    alone_since = time.time()
                    print(f"[Meet] Bot appears alone (participants={participant_count}) — starting {ALONE_TIMEOUT}s countdown")
                else:
                    alone_duration = time.time() - alone_since
                    remaining = ALONE_TIMEOUT - alone_duration
                    if alone_duration >= ALONE_TIMEOUT:
                        return True, "Alone in meeting (all others left)", alone_since
                    elif int(remaining) % 30 == 0 and remaining > 0:
                        print(f"[Meet] Still alone — {int(remaining)}s until auto-exit")
            else:
                # Others are present — reset alone timer
                if alone_since is not None:
                    print(f"[Meet] Participants re-joined (count={participant_count}) — cancelling auto-exit")
                    alone_since = None
    except Exception:
        pass

    # ── Check 4: Prolonged silence ───────────────────────
    if recorder.is_silent(SILENCE_THRESHOLD):
        return True, f"{SILENCE_THRESHOLD}s of silence detected", alone_since

    return False, "", alone_since


def _get_participant_count(page):
    """
    Try multiple strategies to get the current participant count in Google Meet.
    Returns the count as an int, or None if detection fails.
    """
    import re

    # Strategy 1: Read the participant count from the people button aria-label
    # e.g. aria-label="2 participants, open people panel"
    try:
        people_btn_selectors = [
            '[aria-label*="participant" i]',
            '[aria-label*="people" i]',
            '[aria-label*="everyone" i]',
            '[aria-label*="show everyone" i]',
            '[data-panel-id="2"]',  # People panel toggle button
        ]
        for selector in people_btn_selectors:
            btn = page.locator(selector).first
            if btn.is_visible(timeout=500):
                label = btn.get_attribute('aria-label') or ''
                text = btn.inner_text() or ''
                # Try to extract number from aria-label like "2 participants"
                nums = re.findall(r'\d+', label)
                if nums:
                    return int(nums[0])
                # Try inner text (sometimes shows just the number)
                nums = re.findall(r'\d+', text)
                if nums:
                    return int(nums[0])
    except Exception:
        pass

    # Strategy 2: Count participant tiles in the video grid
    try:
        tile_selectors = [
            '[data-participant-id]',
            '[data-requested-participant-id]',
        ]
        for selector in tile_selectors:
            tiles = page.locator(selector)
            count = tiles.count()
            if count > 0:
                return count
    except Exception:
        pass

    # Strategy 3: Check if the "No one else is here" text is visible
    try:
        body_text = page.inner_text('body').lower()
        alone_phrases = [
            'no one else is here',
            "you're the only one here",
            'waiting for others',
            'no other participants',
        ]
        for phrase in alone_phrases:
            if phrase in body_text:
                return 1  # Only the bot
    except Exception:
        pass

    return None

