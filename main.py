"""
AI Meeting Automator — Main Pipeline
======================================
Orchestrates the full autonomous workflow:
  1. Join meeting via Playwright (saved session)
  2. Record system audio (WASAPI loopback)
  3. Detect meeting end (URL / text / silence)
  4. Speaker diarization (pyannote.audio if installed)
  5. Transcribe with Whisper (small model, multi-language support)
     — Uses real-time interval chunking: audio is transcribed every
       3 minutes during the meeting so post-processing is near-instant.
  6. Align speaker labels with transcript & ask user for names
  7. Extract insights with Groq + LLaMA 3.3 70B (with translation if needed)
  8. Generate PDF + Word reports
  9. Sync deadlines to Google Calendar
  10. Emit pipeline summary
"""

import ffmpeg_setup
import os
import time
import wave
import queue
import threading
import traceback
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def run_pipeline(meeting_url, platform, socketio, bot_state,
                  language='auto', meeting_config=None, meeting_type='corporate'):
    """
    Full autonomous pipeline — runs in a background thread.
    Emits Socket.IO events at each step so the web UI stays updated.
    """
    # Track resources that need cleanup on error
    recorder = None
    browser_context = None
    pw_context = None
    start_time = time.time()

    try:
        # Give eventlet hub a moment to flush the HTTP response to the client
        time.sleep(0.5)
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

        browser_context, page, pw_context = join_meeting(
            meeting_url,
            socketio=socketio,
            bot_state=bot_state,
            meeting_config=meeting_config,
        )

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
        recorder = AudioRecorder(
            output_path=recording_path,
            chunk_interval_seconds=180,  # flush a chunk every 3 minutes
        )
        recorder.start()

        socketio.emit('status_update', {
            'step': 'recording',
            'message': 'Audio recording active ✓',
            'status': 'done',
        })

        # ── Step 3: Wait for Meeting End ─────────────────────
        socketio.emit('status_update', {
            'step': 'waiting',
            'message': 'Monitoring meeting — transcribing audio in real-time...',
            'status': 'running',
        })

        # Resolve language code early so the background worker can use it
        from transcriber import transcribe_chunk, stitch_chunks, LANGUAGE_MAP
        lang_key = language.lower().strip() if language else 'auto'
        lang_code = LANGUAGE_MAP.get(lang_key, lang_key if len(lang_key) == 2 else None)

        # Live chunk buffer — filled by the background worker
        live_chunks = []       # list of transcribe_chunk() result dicts
        live_chunks_lock = threading.Lock()

        # Launch background transcription worker BEFORE detect_meeting_end()
        # so it processes audio while the meeting is still running
        worker_stop_event = threading.Event()
        worker_thread = threading.Thread(
            target=_transcription_worker,
            args=(recorder.get_chunk_queue(), lang_code, live_chunks,
                  live_chunks_lock, socketio, worker_stop_event),
            daemon=True,
            name='TranscriptionWorker',
        )
        worker_thread.start()
        print("[Pipeline] Real-time transcription worker started")

        # This blocks until the meeting ends
        detect_meeting_end(page, recorder)

        # Stop recording — this flushes the final partial chunk and puts
        # a None sentinel on the chunk_queue to signal the worker to exit
        recorder.stop()
        recorder = None  # Mark as cleaned up

        socketio.emit('status_update', {
            'step': 'waiting',
            'message': 'Meeting ended — finalizing transcript...',
            'status': 'done',
        })

        # Wait for the worker to finish transcribing all queued chunks
        # (it will exit when it sees the None sentinel from recorder.stop())
        print("[Pipeline] Waiting for transcription worker to drain queue...")
        worker_thread.join(timeout=300)  # up to 5 min for last chunk
        if worker_thread.is_alive():
            print("[Pipeline] WARNING: Transcription worker timed out — stopping")
            worker_stop_event.set()

        print(f"[Pipeline] Live transcription collected {len(live_chunks)} chunks")

        # Close the browser gracefully
        try:
            browser_context.close()
        except Exception:
            pass
        browser_context = None  # Mark as cleaned up

        try:
            pw_context.stop()
        except Exception:
            pass
        pw_context = None  # Mark as cleaned up

        # Get audio duration from the file
        duration_seconds = 0
        try:
            with wave.open(recording_path, 'rb') as wf:
                duration_seconds = wf.getnframes() / wf.getframerate()
        except Exception:
            duration_seconds = time.time() - start_time

        # ── Step 4: Speaker Diarization ──────────────────────
        socketio.emit('status_update', {
            'step': 'diarizing',
            'message': 'Analyzing speaker voices (diarization)...',
            'status': 'running',
        })

        import diarizer
        diarization_segments = []
        speakers_detected = 0
        if diarizer.is_available():
            try:
                diarization_segments = diarizer.diarize_audio(recording_path, socketio=socketio)
                speakers_detected = diarizer.get_speaker_count(diarization_segments)
            except Exception as e:
                print(f"[Pipeline] Diarization skipped/failed: {e}")
                # Always emit done so the UI doesn't show 'running' forever
                socketio.emit('status_update', {
                    'step': 'diarizing',
                    'message': f'Speaker diarization skipped (error: {str(e)[:60]}) ✓',
                    'status': 'done',
                })
        else:
            print("[Pipeline] Speaker diarization unavailable (pyannote or HF_TOKEN missing)")
            socketio.emit('status_update', {
                'step': 'diarizing',
                'message': 'Speaker diarization skipped (unavailable) ✓',
                'status': 'done',
            })

        # ── Step 5: Transcribe Audio ─────────────────────────
        socketio.emit('status_update', {
            'step': 'transcribing',
            'message': f'Finalizing transcript (language: {language})...',
            'status': 'running',
        })

        from transcriber import transcribe_audio, stitch_chunks, LANGUAGE_MAP
        lang_key = language.lower().strip() if language else 'auto'
        lang_code = LANGUAGE_MAP.get(lang_key, lang_key if len(lang_key) == 2 else None)

        with live_chunks_lock:
            collected_chunks = list(live_chunks)

        if collected_chunks:
            # Fast path: stitch all pre-transcribed live chunks
            print(f"[Pipeline] Stitching {len(collected_chunks)} live chunks — skipping full-WAV re-transcription")
            transcript_data = stitch_chunks(collected_chunks)
            if not transcript_data or not transcript_data.get('text', '').strip():
                # Edge case: all chunks were silent / empty — fall back
                print("[Pipeline] Live chunks empty — falling back to full-WAV transcription")
                transcript_data = transcribe_audio(recording_path, language=language, socketio=socketio)
        else:
            # Fallback for very short meetings or chunking disabled
            print("[Pipeline] No live chunks collected — transcribing full WAV")
            transcript_data = transcribe_audio(recording_path, language=language, socketio=socketio)

        transcript = transcript_data.get('text', '')
        word_timestamps = transcript_data.get('word_timestamps', [])
        language_detected = transcript_data.get('language_detected', 'unknown')

        word_count = len(transcript.split()) if transcript.strip() else 0

        # Warn the user if the transcript is suspiciously short
        if word_count < 10:
            print(f"[Pipeline] WARNING: Very short transcript ({word_count} words) — audio may be silent or too quiet")
            socketio.emit('status_update', {
                'step': 'transcribing',
                'message': f'⚠️ Only {word_count} words detected. Audio may be too quiet or silent. Check WASAPI loopback device.',
                'status': 'done',
            })
        else:
            socketio.emit('status_update', {
                'step': 'transcribing',
                'message': f'Transcription complete — {word_count} words ({language_detected}) ✓',
                'status': 'done',
            })

        # ── Step 6: Align Speakers & Mapping ──────────────────
        speaker_labeled_transcript = None
        if diarization_segments and word_timestamps:
            speaker_labeled_transcript = diarizer.align_speakers_with_transcript(
                diarization_segments, word_timestamps
            )

        if speaker_labeled_transcript and speakers_detected > 0:
            unique_speakers = sorted(list(set(seg['speaker'] for seg in diarization_segments)))
            
            mapping_event = threading.Event()
            bot_state['speaker_mapping_event'] = mapping_event
            bot_state['speaker_mapping'] = None
            
            socketio.emit('speaker_mapping_request', {
                'speakers': unique_speakers,
                'status': 'waiting'
            })
            
            print(f"[Pipeline] Waiting up to 60s for user speaker name mapping...")
            if mapping_event.wait(timeout=60.0):
                mapping = bot_state.get('speaker_mapping')
                if mapping:
                    print(f"[Pipeline] Applying speaker mapping: {mapping}")
                    speaker_labeled_transcript = diarizer.apply_speaker_names(
                        speaker_labeled_transcript, mapping
                    )
            else:
                print("[Pipeline] Speaker name mapping timed out. Using default speaker IDs.")

        final_transcript = speaker_labeled_transcript if speaker_labeled_transcript else transcript

        # ── Step 7: Extract Insights & Translate ─────────────
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': 'Analyzing transcript with Groq LLM...',
            'status': 'running',
        })

        from extractor import extract_insights, translate_insights
        insights = extract_insights(final_transcript, meeting_type=meeting_type)

        # If language is not English, translate results back to English
        if language_detected and language_detected != 'en' and language_detected != 'unknown':
            socketio.emit('status_update', {
                'step': 'extracting',
                'message': f'Translating meeting insights from {language_detected} to English...',
                'status': 'running',
            })
            insights = translate_insights(insights, language_detected)

        # Store language in insights for report metadata
        insights['_original_language'] = language_detected

        total_items = sum(
            len(insights.get(k, [])) for k in
            ['deadlines', 'action_items', 'decisions', 'key_topics',
             'follow_ups', 'risks_mentioned', 'assignment_deadlines',
             'exam_dates', 'agreed_next_steps', 'job_roles']
        )
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': f'Extracted {total_items} insights [{insights.get("meeting_type", meeting_type)}] ✓',
            'status': 'done',
        })

        # ── Step 8: Generate Reports ─────────────────────────
        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Generating PDF and Word reports...',
            'status': 'running',
        })

        from reporter import generate_pdf, generate_docx
        pdf_path = generate_pdf(insights, final_transcript, timestamp)
        docx_path = generate_docx(insights, final_transcript, timestamp)

        bot_state['pdf_path'] = pdf_path
        bot_state['docx_path'] = docx_path

        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Reports generated (PDF + Word) ✓',
            'status': 'done',
        })

        # ── Step 9: Notion Sync ──────────────────────────────
        socketio.emit('status_update', {
            'step': 'notion',
            'message': 'Syncing action items to Notion...',
            'status': 'running',
        })

        from notion_sync import sync_to_notion
        notion_result = sync_to_notion(insights, socketio=socketio,
                                       meeting_type=meeting_type)

        socketio.emit('status_update', {
            'step': 'notion',
            'message': notion_result.get('message', 'Notion sync complete'),
            'status': 'done',
            'data': notion_result,
        })

        # ── Done: Send Results to UI & Summary ───────────────
        results = dict(insights)  # include all meeting-type-specific fields
        results['transcript'] = final_transcript
        # Ensure the standard UI fields always exist (backwards compat)
        for _k in ('meeting_summary', 'participants', 'deadlines', 'action_items',
                   'decisions', 'key_topics', 'follow_ups', 'risks_mentioned'):
            results.setdefault(_k, [])
        results.setdefault('meeting_summary', '')

        bot_state['results'] = results
        bot_state['status'] = 'complete'
        bot_state['running'] = False

        socketio.emit('bot_complete', results)

        # Emit pipeline summary
        events_created = len(notion_result.get('created', []))
        report_paths = {
            'pdf': pdf_path,
            'docx': docx_path
        }
        
        socketio.emit('pipeline_summary', {
            'duration_seconds': round(duration_seconds, 1),
            'word_count': word_count,
            'speakers_detected': speakers_detected,
            'events_created': events_created,
            'language_detected': language_detected,
            'report_paths': report_paths,
        })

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

    finally:
        # ── Guaranteed Resource Cleanup ──────────────────────
        if recorder is not None:
            try:
                recorder.stop()
                print("[Pipeline] Recorder stopped during cleanup")
            except Exception:
                pass

        if browser_context is not None:
            try:
                browser_context.close()
                print("[Pipeline] Browser closed during cleanup")
            except Exception:
                pass

        if pw_context is not None:
            try:
                pw_context.stop()
                print("[Pipeline] Playwright stopped during cleanup")
            except Exception:
                pass

        # Clean up leftover interval chunk files
        try:
            chunks_dir = os.path.join(BASE_DIR, 'recordings', 'chunks')
            if os.path.isdir(chunks_dir):
                for fname in os.listdir(chunks_dir):
                    if fname.endswith('.wav'):
                        try:
                            os.remove(os.path.join(chunks_dir, fname))
                        except Exception:
                            pass
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════
# BACKGROUND TRANSCRIPTION WORKER
# ═══════════════════════════════════════════════════════════

def _transcription_worker(chunk_queue, lang_code, live_chunks, lock,
                           socketio, stop_event):
    """
    Background thread: drains the recorder's chunk_queue and transcribes
    each interval WAV in real time while the meeting is still running.

    Args:
        chunk_queue:  queue.Queue from AudioRecorder.get_chunk_queue().
                      Items are dicts {path, chunk_index, offset_seconds,
                      duration_seconds} or None (sentinel = stop).
        lang_code:    ISO language code or None for auto-detect.
        live_chunks:  Shared list to append transcribe_chunk() results into.
        lock:         threading.Lock protecting live_chunks.
        socketio:     SocketIOWrapper for live updates.
        stop_event:   threading.Event; set externally to force-stop the loop.
    """
    from transcriber import transcribe_chunk, _get_model

    # Pre-load model once for the entire worker lifetime
    print("[TranscriptionWorker] Pre-loading Whisper model...")
    model = _get_model('small')
    print("[TranscriptionWorker] Model ready. Waiting for audio chunks...")

    chunks_processed = 0

    while not stop_event.is_set():
        try:
            # Block up to 5 seconds waiting for the next chunk
            item = chunk_queue.get(timeout=5)
        except queue.Empty:
            # No chunk arrived in 5s — loop and check stop_event
            continue

        # None is the sentinel: recorder has stopped, no more chunks coming
        if item is None:
            print("[TranscriptionWorker] Received stop sentinel — exiting")
            break

        chunk_path = item.get('path', '')
        chunk_index = item.get('chunk_index', chunks_processed)
        offset_sec = item.get('offset_seconds', 0.0)
        duration_sec = item.get('duration_seconds', 0.0)

        print(f"[TranscriptionWorker] Transcribing chunk {chunk_index:03d} "
              f"(offset={offset_sec:.1f}s, duration={duration_sec:.1f}s)")

        # Emit live progress to the UI
        socketio.emit('status_update', {
            'step': 'waiting',
            'message': f'Transcribing chunk {chunk_index + 1} '
                       f'({offset_sec / 60:.1f}–{(offset_sec + duration_sec) / 60:.1f} min)...',
            'status': 'running',
        })

        # Transcribe with the warm model
        result = transcribe_chunk(
            chunk_path=chunk_path,
            lang_code=lang_code,
            offset_seconds=offset_sec,
            model=model,
        )

        # Store result thread-safely
        with lock:
            live_chunks.append(result)

        chunks_processed += 1
        chunk_text = result.get('text', '')
        word_count = len(chunk_text.split()) if chunk_text else 0

        print(f"[TranscriptionWorker] Chunk {chunk_index:03d} done: {word_count} words")

        # Push live transcript chunk to the browser
        socketio.emit('live_transcript_chunk', {
            'chunk_index': chunk_index,
            'text': chunk_text,
            'start_time': round(offset_sec, 1),
            'end_time': round(offset_sec + duration_sec, 1),
            'word_count': word_count,
        })

        # Delete the temp chunk file to free disk space
        if os.path.exists(chunk_path):
            try:
                os.remove(chunk_path)
            except Exception as del_err:
                print(f"[TranscriptionWorker] Could not delete chunk file: {del_err}")

    print(f"[TranscriptionWorker] Finished. Total chunks processed: {chunks_processed}")


def run_local_pipeline(file_path, socketio, bot_state, language='auto',
                        meeting_type='corporate'):
    """
    Autonomous pipeline for locally uploaded files — runs in a background thread.
    Skips browser joining and recording steps.
    """
    try:
        # Give eventlet hub a moment to flush the HTTP response to the client
        time.sleep(0.5)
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

        # Get local file audio duration
        duration_seconds = 0
        try:
            with wave.open(file_path, 'rb') as wf:
                duration_seconds = wf.getnframes() / wf.getframerate()
        except Exception:
            pass

        # ── Step 4: Speaker Diarization ──────────────────────
        socketio.emit('status_update', {
            'step': 'diarizing',
            'message': 'Analyzing speaker voices (diarization)...',
            'status': 'running',
        })

        import diarizer
        diarization_segments = []
        speakers_detected = 0
        if diarizer.is_available():
            try:
                diarization_segments = diarizer.diarize_audio(file_path, socketio=socketio)
                speakers_detected = diarizer.get_speaker_count(diarization_segments)
            except Exception as e:
                print(f"[Pipeline] Diarization skipped/failed: {e}")
                socketio.emit('status_update', {
                    'step': 'diarizing',
                    'message': f'Speaker diarization skipped (error: {str(e)[:60]}) ✓',
                    'status': 'done',
                })
        else:
            print("[Pipeline] Speaker diarization unavailable (pyannote or HF_TOKEN missing)")
            socketio.emit('status_update', {
                'step': 'diarizing',
                'message': 'Speaker diarization skipped (unavailable) ✓',
                'status': 'done',
            })

        # ── Step 5: Transcribe Audio ─────────────────────────
        socketio.emit('status_update', {
            'step': 'transcribing',
            'message': f'Transcribing uploaded file with Whisper (small model, language: {language})...',
            'status': 'running',
        })

        from transcriber import transcribe_audio
        transcript_data = transcribe_audio(file_path, language=language, socketio=socketio)
        transcription_error = transcript_data.get('error')
        if transcription_error:
            raise RuntimeError(transcription_error)

        transcript = transcript_data.get('text', '')
        if not transcript.strip() or transcript.startswith('[No speech detected'):
            raise RuntimeError('No speech was detected in the uploaded audio file.')
        word_timestamps = transcript_data.get('word_timestamps', [])
        language_detected = transcript_data.get('language_detected', 'unknown')

        word_count = len(transcript.split()) if transcript.strip() else 0
        if word_count < 10:
            print(f"[Pipeline] WARNING: Very short transcript ({word_count} words)")
            socketio.emit('status_update', {
                'step': 'transcribing',
                'message': f'⚠️ Only {word_count} words detected. Audio may be too quiet or corrupt.',
                'status': 'done',
            })
        else:
            socketio.emit('status_update', {
                'step': 'transcribing',
                'message': f'Transcription complete — {word_count} words ({language_detected}) ✓',
                'status': 'done',
            })

        # ── Step 6: Align Speakers & Mapping ──────────────────
        speaker_labeled_transcript = None
        if diarization_segments and word_timestamps:
            speaker_labeled_transcript = diarizer.align_speakers_with_transcript(
                diarization_segments, word_timestamps
            )

        if speaker_labeled_transcript and speakers_detected > 0:
            unique_speakers = sorted(list(set(seg['speaker'] for seg in diarization_segments)))
            
            mapping_event = threading.Event()
            bot_state['speaker_mapping_event'] = mapping_event
            bot_state['speaker_mapping'] = None
            
            socketio.emit('speaker_mapping_request', {
                'speakers': unique_speakers,
                'status': 'waiting'
            })
            
            print(f"[Pipeline] Waiting up to 60s for user speaker name mapping...")
            if mapping_event.wait(timeout=60.0):
                mapping = bot_state.get('speaker_mapping')
                if mapping:
                    print(f"[Pipeline] Applying speaker mapping: {mapping}")
                    speaker_labeled_transcript = diarizer.apply_speaker_names(
                        speaker_labeled_transcript, mapping
                    )
            else:
                print("[Pipeline] Speaker name mapping timed out. Using default speaker IDs.")

        final_transcript = speaker_labeled_transcript if speaker_labeled_transcript else transcript

        # ── Step 7: Extract Insights & Translate ─────────────
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': 'Analyzing transcript with Groq LLM...',
            'status': 'running',
        })

        from extractor import extract_insights, translate_insights
        insights = extract_insights(final_transcript, meeting_type=meeting_type)

        if _extraction_failed(insights):
            raise RuntimeError(
                insights.get('meeting_summary', 'Insight extraction failed.')
            )

        # If language is not English, translate results back to English
        if language_detected and language_detected != 'en' and language_detected != 'unknown':
            socketio.emit('status_update', {
                'step': 'extracting',
                'message': f'Translating meeting insights from {language_detected} to English...',
                'status': 'running',
            })
            insights = translate_insights(insights, language_detected)

        # Store language in insights for report metadata
        insights['_original_language'] = language_detected

        total_items = sum(
            len(insights.get(k, [])) for k in
            ['deadlines', 'action_items', 'decisions', 'key_topics',
             'follow_ups', 'risks_mentioned', 'assignment_deadlines',
             'exam_dates', 'agreed_next_steps', 'job_roles']
        )
        socketio.emit('status_update', {
            'step': 'extracting',
            'message': f'Extracted {total_items} insights [{insights.get("meeting_type", meeting_type)}] ✓',
            'status': 'done',
        })

        # ── Step 8: Generate Reports ─────────────────────────
        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Generating PDF and Word reports...',
            'status': 'running',
        })

        from reporter import generate_pdf, generate_docx
        pdf_path = generate_pdf(insights, final_transcript, timestamp)
        docx_path = generate_docx(insights, final_transcript, timestamp)

        bot_state['pdf_path'] = pdf_path
        bot_state['docx_path'] = docx_path

        socketio.emit('status_update', {
            'step': 'reporting',
            'message': 'Reports generated (PDF + Word) ✓',
            'status': 'done',
        })

        # ── Step 9: Notion Sync ──────────────────────────────
        socketio.emit('status_update', {
            'step': 'notion',
            'message': 'Syncing action items to Notion...',
            'status': 'running',
        })

        from notion_sync import sync_to_notion
        notion_result = sync_to_notion(insights, socketio=socketio,
                                       meeting_type=meeting_type)

        socketio.emit('status_update', {
            'step': 'notion',
            'message': notion_result.get('message', 'Notion sync complete'),
            'status': 'done',
            'data': notion_result,
        })

        # ── Done: Send Results to UI & Summary ───────────────
        results = dict(insights)  # include all meeting-type-specific fields
        results['transcript'] = final_transcript
        for _k in ('meeting_summary', 'participants', 'deadlines', 'action_items',
                   'decisions', 'key_topics', 'follow_ups', 'risks_mentioned'):
            results.setdefault(_k, [])
        results.setdefault('meeting_summary', '')

        bot_state['results'] = results
        bot_state['status'] = 'complete'
        bot_state['running'] = False

        socketio.emit('bot_complete', results)

        # Emit pipeline summary
        events_created = len(notion_result.get('created', []))
        report_paths = {
            'pdf': pdf_path,
            'docx': docx_path
        }
        
        socketio.emit('pipeline_summary', {
            'duration_seconds': round(duration_seconds, 1),
            'word_count': word_count,
            'speakers_detected': speakers_detected,
            'events_created': events_created,
            'language_detected': language_detected,
            'report_paths': report_paths,
        })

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


def _extraction_failed(insights):
    """Identify the empty fallback returned when every LLM request failed."""
    if not isinstance(insights, dict):
        return True
    summary = str(insights.get('meeting_summary', '')).lower()
    return summary.startswith('extraction failed')
