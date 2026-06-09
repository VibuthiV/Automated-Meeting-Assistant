"""
Microsoft Teams — Browser Automation
======================================
Joins a Teams meeting via the web client using Playwright.
Handles the "Continue on this browser" flow and meeting-end detection.

First Run:
  - Browser opens visibly → log into your Microsoft account manually
  - Session is saved to /session/ → all future runs are automatic
"""

import os
import time
from playwright.sync_api import sync_playwright

SESSION_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'session')


def join_meeting(meeting_url):
    """
    Launch browser, navigate to Teams meeting URL, join via web.

    Args:
        meeting_url: Full Teams meeting URL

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

    # ── Enter name if prompted (guest join) ──────────────────
    try:
        name_input = page.locator(
            '[data-tid="prejoin-display-name-input"], '
            'input[placeholder*="name" i]'
        ).first
        if name_input.is_visible(timeout=3000):
            name_input.fill('Meeting Bot')
            page.wait_for_timeout(500)
            print("[Teams] Entered display name")
    except Exception:
        pass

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

    # ── Click "Join now" ─────────────────────────────────────
    try:
        join_btn = page.locator(
            'button:has-text("Join now"), '
            '[data-tid="prejoin-join-button"], '
            'button:has-text("Join meeting")'
        ).first
        if join_btn.is_visible(timeout=10000):
            join_btn.click()
            print("[Teams] Clicked 'Join now'")
    except Exception:
        print("[Teams] Could not find Join button")

    page.wait_for_timeout(5000)
    print("[Teams] Join sequence complete")

    return browser, page


def detect_meeting_end(page, recorder):
    """
    Block until the Teams meeting ends. Checks every 5 seconds:
      1. URL no longer on Teams domain
      2. "Meeting has ended" text on page
      3. Audio silent for 3+ minutes
    """
    SILENCE_THRESHOLD = 180
    print("[Teams] Monitoring for meeting end...")

    while True:
        try:
            # ── Check 1: URL changed ─────────────────────────
            current_url = page.url
            if ('teams.microsoft.com' not in current_url
                    and 'teams.live.com' not in current_url):
                print("[Teams] URL changed — meeting ended")
                return

            # ── Check 2: End text ────────────────────────────
            try:
                page_text = page.inner_text('body').lower()
                end_phrases = [
                    'meeting has ended',
                    'the meeting has ended',
                    'you left the meeting',
                    'call ended',
                    'you\'ve been removed',
                    'rejoin',
                    'the call has ended',
                ]
                if any(phrase in page_text for phrase in end_phrases):
                    print("[Teams] End text detected")
                    return
            except Exception:
                pass

            # ── Check 3: Silence ─────────────────────────────
            if recorder.is_silent(SILENCE_THRESHOLD):
                print(f"[Teams] {SILENCE_THRESHOLD}s of silence — meeting ended")
                return

        except Exception as e:
            print(f"[Teams] Detection error: {e}")
            return

        time.sleep(5)
