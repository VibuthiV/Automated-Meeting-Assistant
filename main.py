"""
AI Meeting Automator — Main Pipeline
======================================
Orchestrates the full autonomous workflow:
  1. Join meeting via Playwright (saved session)
  2. Record system audio (WASAPI loopback)
  3. Detect meeting end (URL / text / silence)
  4. Transcribe with Whisper (base model)
  5. Extract insights with Ollama + Mistral
  6. Generate PDF + Word reports
  7. Sync deadlines to Google Calendar
"""

import os
import time
import traceback
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def run_pipeline(meeting_url, platform, socketio, bot_state):
    """
    Full autonomous pipeline — runs in a background thread.
    Emits Socket.IO events at each step so the web UI stays updated.
    """
    try:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        recording_path = os.path.join(
            BASE_DIR, 'recordings', f'meeting_{timestamp}.wav'
        )

        # ── Step 1: Join Meeting ──────────────────────────────
        socketio.emit('status_update', {
            'step': 'joining',
            'message': f'Launching browser and joining {platform.upper()} meeting...',
            'status': 'running',
        })

        # Import the correct platform module
        if platform == 'meet':
            from platforms.google_meet import join_meeting, detect_meeting_end
        elif platform == 'zoom':
            from platforms.zoom import join_meeting, detect_meeting_end
        elif platform == 'teams':
            from platforms.teams import join_meeting, detect_meeting_end

        browser_context, page = join_meeting(meeting_url)

        socketio.emit('status_update', {
            'step': 'joining',
            'message': f'Successfully joined {platform.upper()} meeting ✓',
            'status': 'done',
        })

        # ── Step 2: Start Recording ──────────────────────────
        socketio.emit('status_update', {
            'step': 'recording',
            'message': 'Starting system audio recording (WASAPI loopback)...',
            'status': 'running',
        })

        from recorder import AudioRecorder
        recorder = AudioRecorder(output_path=recording_path)
        recorder.start()

        socketio.emit('status_update', {
            'step': 'recording',
            'message': 'Audio recording active ✓',
            'status': 'done',
        })

        # ── Step 3: Wait for Meeting End ─────────────────────
        socketio.emit('status_update', {
            'step': 'waiting',
            'message': 'Monitoring meeting — will auto-detect when it ends...',
            'status': 'running',
        })

        # This blocks until the meeting ends
        detect_meeting_end(page, recorder)

        # Stop recording
        recorder.stop()

        socketio.emit('status_update', {
            'step': 'waiting',
            'message': 'Meeting ended — recording saved ✓',
            'status': 'done',
        })

        # Close the browser gracefully
        try:
            browser_context.close()
        except Exception:
            pass

        # ── Step 4: Transcribe Audio ─────────────────────────
        socketio.emit('status_update', {
            'step': 'transcribing',
            'message': 'Transcribing audio with Whisper (base model)... this may take a few minutes',
            'status': 'running',
        })

        from transcriber import transcribe_audio
        transcript = transcribe_audio(recording_path)

        word_count = len(transcript.split())
        socketio.emit('status_update', {
            'step': 'transcribing',
            'message': f'Transcription complete — {word_count} words ✓',
            'status': 'done',
        })

        # ── Step 5: Extract Insights ─────────────────────────
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': 'Analyzing transcript with LLaMA 3.3 (via Groq)...',
            'status': 'running',
        })

        from extractor import extract_insights
        insights = extract_insights(transcript)

        total_items = (
            len(insights.get('deadlines', []))
            + len(insights.get('action_items', []))
            + len(insights.get('decisions', []))
            + len(insights.get('key_topics', []))
            + len(insights.get('follow_ups', []))
            + len(insights.get('risks_mentioned', []))
        )
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': f'Extracted {total_items} insights ✓',
            'status': 'done',
        })

        # ── Step 6: Generate Reports ─────────────────────────
        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Generating PDF and Word reports...',
            'status': 'running',
        })

        from reporter import generate_pdf, generate_docx
        pdf_path = generate_pdf(insights, transcript, timestamp)
        docx_path = generate_docx(insights, transcript, timestamp)

        bot_state['pdf_path'] = pdf_path
        bot_state['docx_path'] = docx_path

        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Reports generated (PDF + Word) ✓',
            'status': 'done',
        })

        # ── Step 7: Google Calendar Sync ─────────────────────
        socketio.emit('status_update', {
            'step': 'calendar',
            'message': 'Syncing deadlines to Google Calendar...',
            'status': 'running',
        })

        from calendar_sync import sync_to_calendar
        calendar_result = sync_to_calendar(insights)

        socketio.emit('status_update', {
            'step': 'calendar',
            'message': calendar_result,
            'status': 'done',
        })

        # ── Done: Send Results to UI ─────────────────────────
        results = {
            'meeting_summary': insights.get('meeting_summary', ''),
            'participants': insights.get('participants', []),
            'deadlines': insights.get('deadlines', []),
            'action_items': insights.get('action_items', []),
            'decisions': insights.get('decisions', []),
            'key_topics': insights.get('key_topics', []),
            'follow_ups': insights.get('follow_ups', []),
            'risks_mentioned': insights.get('risks_mentioned', []),
            'transcript': transcript,
        }

        bot_state['results'] = results
        bot_state['status'] = 'complete'
        bot_state['running'] = False

        socketio.emit('bot_complete', results)
        print("[Pipeline] ✅ All steps completed successfully!")

    except Exception as e:
        # ── Handle Errors ────────────────────────────────────
        error_msg = f'Error: {str(e)}'
        print(f"[Pipeline] ❌ Pipeline error:\n{traceback.format_exc()}")

        bot_state['error'] = error_msg
        bot_state['status'] = 'error'
        bot_state['running'] = False

        socketio.emit('status_update', {
            'step': 'error',
            'message': error_msg,
            'status': 'error',
        })
        socketio.emit('bot_error', {'error': error_msg})


def run_local_pipeline(file_path, socketio, bot_state):
    """
    Autonomous pipeline for locally uploaded files — runs in a background thread.
    Skips browser joining and recording steps.
    """
    try:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

        # ── Fast-forward Steps 1-3 ──────────────────────────
        socketio.emit('status_update', {
            'step': 'joining',
            'title': 'Meeting Upload',
            'message': 'File uploaded locally ✓',
            'status': 'done',
        })
        socketio.emit('status_update', {
            'step': 'recording',
            'title': 'Audio Processing',
            'message': 'Skipped live recording (using local file) ✓',
            'status': 'done',
        })
        socketio.emit('status_update', {
            'step': 'waiting',
            'title': 'Meeting Status',
            'message': 'Ready for analysis ✓',
            'status': 'done',
        })

        # ── Step 4: Transcribe Audio ─────────────────────────
        socketio.emit('status_update', {
            'step': 'transcribing',
            'message': 'Transcribing uploaded file with Whisper... this may take a few minutes',
            'status': 'running',
        })

        from transcriber import transcribe_audio
        transcript = transcribe_audio(file_path)

        word_count = len(transcript.split())
        socketio.emit('status_update', {
            'step': 'transcribing',
            'message': f'Transcription complete — {word_count} words ✓',
            'status': 'done',
        })

        # ── Step 5: Extract Insights ─────────────────────────
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': 'Analyzing transcript with LLaMA 3.3 (via Groq)...',
            'status': 'running',
        })

        from extractor import extract_insights
        insights = extract_insights(transcript)

        total_items = (
            len(insights.get('deadlines', []))
            + len(insights.get('action_items', []))
            + len(insights.get('decisions', []))
            + len(insights.get('key_topics', []))
            + len(insights.get('follow_ups', []))
            + len(insights.get('risks_mentioned', []))
        )
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': f'Extracted {total_items} insights ✓',
            'status': 'done',
        })

        # ── Step 6: Generate Reports ─────────────────────────
        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Generating PDF and Word reports...',
            'status': 'running',
        })

        from reporter import generate_pdf, generate_docx
        pdf_path = generate_pdf(insights, transcript, timestamp)
        docx_path = generate_docx(insights, transcript, timestamp)

        bot_state['pdf_path'] = pdf_path
        bot_state['docx_path'] = docx_path

        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Reports generated (PDF + Word) ✓',
            'status': 'done',
        })

        # ── Step 7: Google Calendar Sync ─────────────────────
        socketio.emit('status_update', {
            'step': 'calendar',
            'message': 'Syncing deadlines to Google Calendar...',
            'status': 'running',
        })

        from calendar_sync import sync_to_calendar
        calendar_result = sync_to_calendar(insights)

        socketio.emit('status_update', {
            'step': 'calendar',
            'message': calendar_result,
            'status': 'done',
        })

        # ── Done: Send Results to UI ─────────────────────────
        results = {
            'meeting_summary': insights.get('meeting_summary', ''),
            'participants': insights.get('participants', []),
            'deadlines': insights.get('deadlines', []),
            'action_items': insights.get('action_items', []),
            'decisions': insights.get('decisions', []),
            'key_topics': insights.get('key_topics', []),
            'follow_ups': insights.get('follow_ups', []),
            'risks_mentioned': insights.get('risks_mentioned', []),
            'transcript': transcript,
        }

        bot_state['results'] = results
        bot_state['status'] = 'complete'
        bot_state['running'] = False

        socketio.emit('bot_complete', results)
        print("[Pipeline] ✅ Local upload processing completed successfully!")

    except Exception as e:
        # ── Handle Errors ────────────────────────────────────
        error_msg = f'Error: {str(e)}'
        print(f"[Pipeline] ❌ Local pipeline error:\n{traceback.format_exc()}")

        bot_state['error'] = error_msg
        bot_state['status'] = 'error'
        bot_state['running'] = False

        socketio.emit('status_update', {
            'step': 'error',
            'message': error_msg,
            'status': 'error',
        })
        socketio.emit('bot_error', {'error': error_msg})
