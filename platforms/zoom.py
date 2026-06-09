"""
Zoom — Browser Automation
===========================
Joins a Zoom meeting via the web client using Playwright.
Handles the "Join from Your Browser" flow, name entry, and meeting-end detection.

First Run:
  - Browser opens visibly → log into Zoom if needed
  - Session is saved to /session/ → all future runs are automatic
"""

import os
import time
from playwright.sync_api import sync_playwright

SESSION_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'session')


def join_meeting(meeting_url):
    """
    Launch browser, navigate to Zoom meeting URL, join via the web client.

    Args:
        meeting_url: Full Zoom meeting URL (e.g., https://zoom.us/j/123456789)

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

    # ── Enter display name if prompted ───────────────────────
    try:
        name_input = page.locator('#inputname, [placeholder*="name" i]').first
        if name_input.is_visible(timeout=3000):
            name_input.fill('Meeting Bot')
            page.wait_for_timeout(500)
            print("[Zoom] Entered display name")
    except Exception:
        pass

    # ── Accept terms / cookies if prompted ───────────────────
    try:
        agree_btn = page.locator('button:has-text("I Agree"), button:has-text("Accept")').first
        if agree_btn.is_visible(timeout=2000):
            agree_btn.click()
            page.wait_for_timeout(500)
    except Exception:
        pass

    # ── Click "Join" button ──────────────────────────────────
    try:
        join_btn = page.locator(
            'button:has-text("Join"), #joinBtn, button.join-btn'
        ).first
        if join_btn.is_visible(timeout=5000):
            join_btn.click()
            print("[Zoom] Clicked 'Join' button")
    except Exception:
        print("[Zoom] Could not find Join button")

    page.wait_for_timeout(5000)

    # ── Mute microphone ──────────────────────────────────────
    try:
        mute_btn = page.locator(
            '[aria-label*="mute" i], '
            '[aria-label*="Mute" i], '
            '.join-audio-container button'
        ).first
        if mute_btn.is_visible(timeout=5000):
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
            video_btn.click()
            print("[Zoom] Video stopped")
    except Exception:
        pass

    # ── Join Audio (Computer Audio) if prompted ──────────────
    try:
        audio_btn = page.locator(
            'button:has-text("Join Audio by Computer"), '
            'button:has-text("Join with Computer Audio")'
        ).first
        if audio_btn.is_visible(timeout=3000):
            audio_btn.click()
            print("[Zoom] Joined computer audio")
    except Exception:
        pass

    page.wait_for_timeout(3000)
    print("[Zoom] Join sequence complete")

    return browser, page


def detect_meeting_end(page, recorder):
    """
    Block until the Zoom meeting ends. Checks every 5 seconds:
      1. URL no longer contains zoom.us
      2. "Meeting has ended" text on page
      3. Audio silent for 3+ minutes
    """
    SILENCE_THRESHOLD = 180
    print("[Zoom] Monitoring for meeting end...")

    while True:
        try:
            # ── Check 1: URL changed ─────────────────────────
            current_url = page.url
            if 'zoom.us' not in current_url:
                print("[Zoom] URL changed — meeting ended")
                return

            # ── Check 2: End text ────────────────────────────
            try:
                page_text = page.inner_text('body').lower()
                end_phrases = [
                    'this meeting has been ended',
                    'the host has ended the meeting',
                    'meeting has ended',
                    'you have been removed',
                    'the meeting has ended for everyone',
                    'this meeting has ended',
                ]
                if any(phrase in page_text for phrase in end_phrases):
                    print("[Zoom] End text detected")
                    return
            except Exception:
                pass

            # ── Check 3: Silence ─────────────────────────────
            if recorder.is_silent(SILENCE_THRESHOLD):
                print(f"[Zoom] {SILENCE_THRESHOLD}s of silence — meeting ended")
                return

        except Exception as e:
            print(f"[Zoom] Detection error: {e}")
            return

        time.sleep(5)
