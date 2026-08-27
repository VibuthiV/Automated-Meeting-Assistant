"""
AI Meeting Automator — Flask Application
==========================================
Web server with Socket.IO for real-time status updates.
Serves API endpoints and manages the bot lifecycle.
The Next.js frontend (port 3000) proxies API calls here.
"""

# ── Eventlet monkey-patching disabled to prevent conflicts with native Windows blocking APIs ──
import os
import sys

if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception as e:
        print(f"[Startup] Warning: Failed to reconfigure stdout/stderr encoding: {e}")



import ffmpeg_setup
import os
import threading
from flask import Flask, request, jsonify, send_from_directory
from flask_socketio import SocketIO

# ── Initialize Flask App ─────────────────────────────────────
app = Flask(__name__)
app.config['SECRET_KEY'] = 'meeting-bot-secret-key-2024'


def _is_allowed_dev_origin(origin: str | None) -> bool:
    if not origin:
        return False
    return origin.startswith('http://localhost:3000') or origin.startswith('http://127.0.0.1:3000')


@app.after_request
def add_cors_headers(response):
    origin = request.headers.get('Origin')
    if _is_allowed_dev_origin(origin):
        response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Vary'] = 'Origin'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    return response


@app.errorhandler(500)
def handle_unexpected_error(error):
    """Return API errors as JSON so the frontend can display the real cause."""
    import traceback
    traceback.print_exc()
    return jsonify({'error': f'Internal server error: {str(error)}'}), 500

# Socket.IO with native threading for async support on Windows
socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode='threading',
    manage_session=False,
)

# ── Global State (single user, no database) ──────────────────
bot_state = {
    'running': False,       # Whether the bot is currently active
    'status': 'idle',       # Current pipeline step
    'results': None,        # Extracted insights + transcript
    'pdf_path': None,       # Path to generated PDF report
    'docx_path': None,      # Path to generated Word report
    'error': None,          # Error message if pipeline failed
    'manual_field_event': None,  # Threading event for join agent human-in-the-loop
    'mode': 'live',         # 'live' or 'local'
    'timeline': {},         # Step status tracking
    'live_chunks': [],      # Real-time transcript chunks emitted during live recording
}

def reset_bot_state(mode='live'):
    bot_state['running'] = True
    bot_state['status'] = 'starting'
    bot_state['mode'] = mode
    bot_state['results'] = None
    bot_state['pdf_path'] = None
    bot_state['docx_path'] = None
    bot_state['error'] = None
    bot_state['speaker_mapping'] = None
    bot_state['speaker_mapping_event'] = None
    bot_state['manual_field_event'] = None
    bot_state['live_chunks'] = []   # Reset live transcript chunk list
    bot_state['timeline'] = {
        'joining': {'status': 'idle', 'message': 'Waiting to start...', 'title': 'Joining Meeting'},
        'recording': {'status': 'idle', 'message': 'Waiting...', 'title': 'Recording Audio'},
        'waiting': {'status': 'idle', 'message': 'Waiting...', 'title': 'Meeting in Progress'},
        'transcribing': {'status': 'idle', 'message': 'Waiting...', 'title': 'Transcribing Audio'},
        'extracting': {'status': 'idle', 'message': 'Waiting...', 'title': 'Extracting Insights'},
        'reporting': {'status': 'idle', 'message': 'Waiting...', 'title': 'Generating Reports'},
        'calendar': {'status': 'idle', 'message': 'Waiting...', 'title': 'Calendar Sync'}
    }


class SocketIOWrapper:
    """Wrapper around Socket.IO to intercept and store status updates in the backend state."""
    def __init__(self, socketio, bot_state):
        self.socketio = socketio
        self.bot_state = bot_state

    def emit(self, event, data, *args, **kwargs):
        if event == 'status_update' and isinstance(data, dict):
            step = data.get('step')
            status = data.get('status')
            message = data.get('message')
            title = data.get('title')
            
            if step:
                if 'timeline' not in self.bot_state or not isinstance(self.bot_state['timeline'], dict):
                    self.bot_state['timeline'] = {}
                self.bot_state['timeline'][step] = {
                    'status': status or 'idle',
                    'message': message or '',
                    'title': title or self.bot_state['timeline'].get(step, {}).get('title', step.replace('_', ' ').capitalize())
                }
                if status:
                    self.bot_state['status'] = status

        self.socketio.emit(event, data, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.socketio, name)


# ══════════════════════════════════════════════════════════════
# ROUTES
# ══════════════════════════════════════════════════════════════

@app.route('/')
def index():
    """Root route — the Next.js frontend is the primary UI."""
    return jsonify({
        'status': 'ok',
        'message': 'AI Meeting Automator API is running. Use the Next.js frontend on port 3000.',
    })


@app.route('/run', methods=['POST'])
def run_bot():
    """
    Start the meeting bot pipeline in a background thread.
    Expects JSON body: { "url": "...", "platform": "meet|zoom|teams", "language": "auto" }
    """
    if bot_state['running']:
        return jsonify({'error': 'Bot is already running. Wait for it to finish.'}), 409

    data = request.json
    meeting_url = data.get('url', '').strip()
    platform = data.get('platform', '').strip().lower()
    meeting_config = data.get('meeting_config', {})  # Per-meeting overrides for join agent
    language = data.get('language', 'auto').strip()
    meeting_type = data.get('meeting_type', 'corporate').strip().lower()

    # Validate inputs
    if not meeting_url:
        return jsonify({'error': 'Meeting URL is required'}), 400
    if platform not in ('meet', 'zoom', 'teams'):
        return jsonify({'error': 'Invalid platform. Choose: meet, zoom, or teams'}), 400

    # Reset global state for new run
    reset_bot_state(mode='live')

    # Launch the pipeline in a daemon thread
    from main import run_pipeline
    thread = threading.Thread(
        target=run_pipeline,
        args=(meeting_url, platform, SocketIOWrapper(socketio, bot_state), bot_state, language, meeting_config),
        kwargs={'meeting_type': meeting_type},
        daemon=True,
    )
    thread.start()

    return jsonify({'message': 'Bot started successfully'}), 200


@app.route('/upload', methods=['POST'])
def upload_file():
    """
    Handle local file upload and start the local pipeline in a background thread.
    Expects multipart/form-data with a 'file' field and optional 'language' field.
    """
    if bot_state['running']:
        return jsonify({'error': 'Bot is already running. Wait for it to finish.'}), 409

    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    language = request.form.get('language', 'auto').strip()
    meeting_type = request.form.get('meeting_type', 'corporate').strip().lower()

    if file:
        import datetime
        from werkzeug.utils import secure_filename

        # Mark the session as local immediately so concurrent status polls
        # do not flip the UI back to the meeting URL flow while the file saves.
        bot_state['running'] = True
        bot_state['status'] = 'starting'
        bot_state['mode'] = 'local'

        try:
            # Save file to recordings directory
            filename = secure_filename(file.filename)
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            save_name = f'local_{timestamp}_{filename}'

            recordings_dir = os.path.join(os.path.dirname(__file__), 'recordings')
            os.makedirs(recordings_dir, exist_ok=True)
            file_path = os.path.join(recordings_dir, save_name)

            file.save(file_path)

            # Reset global state for new run while keeping local mode active
            reset_bot_state(mode='local')

            # Launch the local pipeline in a daemon thread
            from main import run_local_pipeline
            thread = threading.Thread(
                target=run_local_pipeline,
                args=(file_path, SocketIOWrapper(socketio, bot_state), bot_state, language),
                kwargs={'meeting_type': meeting_type},
                daemon=True,
            )
            thread.start()

            return jsonify({'message': 'File uploaded and bot started successfully'}), 200
        except Exception as e:
            bot_state['running'] = False
            bot_state['status'] = 'error'
            bot_state['error'] = f'Error uploading file: {str(e)}'
            return jsonify({'error': bot_state['error']}), 500


@app.route('/download/<file_type>')
def download_report(file_type):
    """
    Serve generated report files for download.
    file_type: 'pdf' or 'docx'
    """
    reports_dir = os.path.join(os.path.dirname(__file__), 'reports')

    if file_type == 'pdf' and bot_state.get('pdf_path'):
        filename = os.path.basename(bot_state['pdf_path'])
        return send_from_directory(reports_dir, filename, as_attachment=True)
    elif file_type == 'docx' and bot_state.get('docx_path'):
        filename = os.path.basename(bot_state['docx_path'])
        return send_from_directory(reports_dir, filename, as_attachment=True)
    else:
        return jsonify({'error': 'Report not available yet'}), 404


@app.route('/status')
def get_status():
    """Return current bot state as JSON (for page-refresh recovery)."""
    return jsonify({
        'running': bot_state['running'],
        'status': bot_state['status'],
        'results': bot_state['results'],
        'has_pdf': bot_state['pdf_path'] is not None,
        'has_docx': bot_state['docx_path'] is not None,
        'error': bot_state['error'],
        'timeline': bot_state.get('timeline'),
        'mode': bot_state.get('mode', 'live')
    })


@app.route('/live_transcript')
def get_live_transcript():
    """
    Return all live transcript chunks collected so far during the meeting.
    The frontend can poll this or use Socket.IO `live_transcript_chunk` events.
    """
    chunks = bot_state.get('live_chunks', [])
    return jsonify({
        'chunks': chunks,
        'total_chunks': len(chunks),
        'running': bot_state['running'],
    })


# ══════════════════════════════════════════════════════════════
# SOCKET.IO EVENTS
# ══════════════════════════════════════════════════════════════

@socketio.on('connect')
def handle_connect():
    """When a client connects, sync them with the current state."""
    socketio.emit('state_sync', {
        'running': bot_state['running'],
        'status': bot_state['status'],
        'results': bot_state['results'],
        'has_pdf': bot_state['pdf_path'] is not None,
        'has_docx': bot_state['docx_path'] is not None,
        'error': bot_state['error'],
        'timeline': bot_state.get('timeline'),
        'mode': bot_state.get('mode', 'live')
    })


@socketio.on('submit_speaker_mapping')
def handle_submit_speaker_mapping(data):
    """
    Received from frontend when user submits real names for speakers.
    data: {"SPEAKER_00": "Alice", "SPEAKER_01": "Bob"}
    """
    print(f"[Socket.IO] Received speaker mapping: {data}")
    bot_state['speaker_mapping'] = data
    if bot_state.get('speaker_mapping_event'):
        bot_state['speaker_mapping_event'].set()


@socketio.on('live_transcript_chunk')
def handle_live_transcript_chunk(data):
    """
    Received from the background transcription worker via socketio.emit().
    Stores the chunk text so the /live_transcript endpoint can serve it,
    and re-broadcasts to all connected browser clients.

    data: {
        chunk_index:  int,
        text:         str,
        start_time:   float (seconds),
        end_time:     float (seconds),
        word_count:   int,
    }
    """
    if isinstance(data, dict):
        # Persist in bot_state so page-refresh clients can catch up
        bot_state.setdefault('live_chunks', []).append(data)
    # The emit was already sent by the worker; no need to re-broadcast here
    # because the worker calls socketio.emit() directly with broadcast semantics


@socketio.on('manual_field_filled')
def handle_manual_field_filled(data):
    """
    Received from frontend when the user clicks "I'm done" after
    filling pre-join form fields in the browser window.
    Supports both explicit signal AND polling (whichever fires first).
    """
    import threading
    print(f"[Socket.IO] Received manual_field_filled signal: {data}")
    event = bot_state.get('manual_field_event')
    if event is None:
        event = threading.Event()
        bot_state['manual_field_event'] = event
    event.set()


@socketio.on('submit_prejoin_resume')
def handle_submit_prejoin_resume(data):
    """
    Alias for manual_field_filled — some frontends may use this event name.
    """
    handle_manual_field_filled(data)


# ══════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════

if __name__ == '__main__':
    # Create required directories on startup
    for dirname in ['session', 'recordings', 'reports']:
        os.makedirs(os.path.join(os.path.dirname(__file__), dirname), exist_ok=True)

    print("=" * 55)
    print("  AI Meeting Automator — http://localhost:5000")
    print("=" * 55)

    # Pre-load Whisper model in background to prevent timeout on first request
    def preload_model():
        try:
            from transcriber import _get_model
            print("[Startup] Pre-loading Whisper model in background...")
            _get_model('small')
            print("[Startup] Whisper model preloaded and ready ✓")
        except Exception as e:
            print(f"[Startup] Error pre-loading Whisper model: {e}")

    threading.Thread(target=preload_model, daemon=True).start()

    # Run with crash resilience — auto-restart on transient failures
    import time as _time
    MAX_RESTARTS = 3
    restart_count = 0

    while restart_count <= MAX_RESTARTS:
        try:
            if restart_count > 0:
                print(f"\n[Server] Restarting (attempt {restart_count}/{MAX_RESTARTS})...")
                _time.sleep(5)  # Brief delay before restart
            socketio.run(app, host='0.0.0.0', port=5000, debug=False, allow_unsafe_werkzeug=True)
            break  # Clean shutdown — don't restart
        except (SystemExit, KeyboardInterrupt):
            print("\n[Server] Shutting down gracefully...")
            break
        except Exception as e:
            restart_count += 1
            print(f"\n[Server] [Error] Server crashed: {e}")
            if restart_count > MAX_RESTARTS:
                print(f"[Server] Max restarts ({MAX_RESTARTS}) exceeded — giving up.")
                import traceback
                traceback.print_exc()
            else:
                print(f"[Server] Will attempt restart in 5 seconds...")

