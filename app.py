"""
AI Meeting Automator — Flask Application
==========================================
Web server with Socket.IO for real-time status updates.
Serves the single-page UI and manages the bot lifecycle.
"""

import os
import threading
from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_socketio import SocketIO

# ── Initialize Flask App ─────────────────────────────────────
app = Flask(__name__)
app.config['SECRET_KEY'] = 'meeting-bot-secret-key-2024'

# Socket.IO with eventlet for async support on Windows
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

# ── Global State (single user, no database) ──────────────────
bot_state = {
    'running': False,       # Whether the bot is currently active
    'status': 'idle',       # Current pipeline step
    'results': None,        # Extracted insights + transcript
    'pdf_path': None,       # Path to generated PDF report
    'docx_path': None,      # Path to generated Word report
    'error': None,          # Error message if pipeline failed
}


# ── Helper: Emit Status ──────────────────────────────────────

def emit_status(step, message, status='running'):
    """
    Send a real-time status update to all connected clients.

    Args:
        step:    Pipeline step name (joining, recording, transcribing, etc.)
        message: Human-readable status message
        status:  One of 'running', 'done', 'error'
    """
    socketio.emit('status_update', {
        'step': step,
        'message': message,
        'status': status,
    })


# ══════════════════════════════════════════════════════════════
# ROUTES
# ══════════════════════════════════════════════════════════════

@app.route('/')
def index():
    """Serve the main single-page interface."""
    return render_template('index.html')


@app.route('/run', methods=['POST'])
def run_bot():
    """
    Start the meeting bot pipeline in a background thread.
    Expects JSON body: { "url": "...", "platform": "meet|zoom|teams" }
    """
    if bot_state['running']:
        return jsonify({'error': 'Bot is already running. Wait for it to finish.'}), 409

    data = request.json
    meeting_url = data.get('url', '').strip()
    platform = data.get('platform', '').strip().lower()

    # Validate inputs
    if not meeting_url:
        return jsonify({'error': 'Meeting URL is required'}), 400
    if platform not in ('meet', 'zoom', 'teams'):
        return jsonify({'error': 'Invalid platform. Choose: meet, zoom, or teams'}), 400

    # Reset global state for new run
    bot_state['running'] = True
    bot_state['status'] = 'starting'
    bot_state['results'] = None
    bot_state['pdf_path'] = None
    bot_state['docx_path'] = None
    bot_state['error'] = None

    # Launch the pipeline in a daemon thread
    from main import run_pipeline
    thread = threading.Thread(
        target=run_pipeline,
        args=(meeting_url, platform, socketio, bot_state),
        daemon=True,
    )
    thread.start()

    return jsonify({'message': 'Bot started successfully'}), 200


@app.route('/upload', methods=['POST'])
def upload_file():
    """
    Handle local file upload and start the local pipeline in a background thread.
    Expects multipart/form-data with a 'file' field.
    """
    if bot_state['running']:
        return jsonify({'error': 'Bot is already running. Wait for it to finish.'}), 409

    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if file:
        # Save file to recordings directory
        import datetime
        from werkzeug.utils import secure_filename
        
        filename = secure_filename(file.filename)
        timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        save_name = f'local_{timestamp}_{filename}'
        
        recordings_dir = os.path.join(os.path.dirname(__file__), 'recordings')
        os.makedirs(recordings_dir, exist_ok=True)
        file_path = os.path.join(recordings_dir, save_name)
        
        file.save(file_path)

        # Reset global state for new run
        bot_state['running'] = True
        bot_state['status'] = 'starting'
        bot_state['results'] = None
        bot_state['pdf_path'] = None
        bot_state['docx_path'] = None
        bot_state['error'] = None

        # Launch the local pipeline in a daemon thread
        from main import run_local_pipeline
        thread = threading.Thread(
            target=run_local_pipeline,
            args=(file_path, socketio, bot_state),
            daemon=True,
        )
        thread.start()

        return jsonify({'message': 'File uploaded and bot started successfully'}), 200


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
    })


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

    socketio.run(app, host='0.0.0.0', port=5000, debug=False)
