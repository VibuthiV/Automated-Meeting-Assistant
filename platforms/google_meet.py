"""
Google Meet — Browser Automation
==================================
Joins a Google Meet call using Playwright with a saved login session.
Handles mic/camera toggle, join button, and meeting-end detection.

First Run:
  - Browser opens visibly → log into your Google account manually
  - Session is saved to /session/ → all future runs are automatic
"""

import os
import time
from playwright.sync_api import sync_playwright

# Session directory stores the browser profile (cookies, login state)
SESSION_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'session')


def join_meeting(meeting_url):
    """
    Launch Chromium with saved Google session, navigate to the Meet URL,
    turn off mic and camera, and click Join.

    Args:
        meeting_url: Full Google Meet URL (e.g., https://meet.google.com/abc-defg-hij)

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

    # ── Click Join Button ────────────────────────────────────
    joined = False

    # Try "Join now" button
    try:
        join_btn = page.locator('button:has-text("Join now")').first
        if join_btn.is_visible(timeout=5000):
            join_btn.click()
            joined = True
            print("[Meet] Clicked 'Join now'")
    except Exception:
        pass

    # Fallback: "Ask to join" button
    if not joined:
        try:
            ask_btn = page.locator('button:has-text("Ask to join")').first
            if ask_btn.is_visible(timeout=3000):
                ask_btn.click()
                joined = True
                print("[Meet] Clicked 'Ask to join'")
        except Exception:
            pass

    # Last resort: try the internal jsname attribute
    if not joined:
        try:
            page.locator('[jsname="Qx7uuf"]').first.click()
            print("[Meet] Clicked join via jsname fallback")
        except Exception:
            print("[Meet] WARNING: Could not find any join button!")

    page.wait_for_timeout(5000)  # Wait for join to complete
    print("[Meet] Join sequence complete")

    return browser, page


def detect_meeting_end(page, recorder):
    """
    Block until the meeting ends. Checks three signals every 5 seconds:
      1. URL changed away from meet.google.com (user was kicked or left)
      2. "Meeting ended" or similar text appears on page
      3. Audio has been silent for 3+ minutes (recorder.is_silent)

    Args:
        page:     Playwright page object (the meeting tab)
        recorder: AudioRecorder instance with .is_silent() method
    """
    SILENCE_THRESHOLD = 180  # 3 minutes in seconds
    print("[Meet] Monitoring for meeting end...")

    while True:
        try:
            # ── Check 1: URL changed away from Meet ──────────
            current_url = page.url
            if 'meet.google.com' not in current_url:
                print("[Meet] URL changed — meeting ended")
                return

            # ── Check 2: End text on page ────────────────────
            try:
                page_text = page.inner_text('body').lower()
                end_phrases = [
                    'you left the meeting',
                    'meeting ended',
                    'the meeting has ended',
                    'return to home screen',
                    'you\'ve been removed',
                    'meeting code is no longer valid',
                ]
                if any(phrase in page_text for phrase in end_phrases):
                    print("[Meet] End text detected on page")
                    return
            except Exception:
                pass  # Page might be transitioning

            # ── Check 3: Prolonged silence ───────────────────
            if recorder.is_silent(SILENCE_THRESHOLD):
                print(f"[Meet] {SILENCE_THRESHOLD}s of silence — meeting ended")
                return

        except Exception as e:
            # Page closed or navigated away unexpectedly
            print(f"[Meet] Detection error (likely meeting ended): {e}")
            return

        time.sleep(5)  # Check every 5 seconds
