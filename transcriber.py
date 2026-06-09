"""
Transcriber — OpenAI Whisper (Local)
======================================
Converts meeting audio (WAV) to text using the local Whisper model.
Uses the 'base' model for a good speed/accuracy trade-off.

The model is loaded once and cached in memory for subsequent calls.
First load downloads the model (~140 MB) if not already cached.
"""

import os
import whisper

# Global model cache — loaded once, reused across calls
_model = None


def _get_model(model_name='base'):
    """Load and cache the Whisper model. Only runs once per session."""
    global _model
    if _model is None:
        print(f"[Transcriber] Loading Whisper '{model_name}' model...")
        print("[Transcriber] (First run may download the model — ~140 MB)")
        _model = whisper.load_model(model_name)
        print(f"[Transcriber] Model loaded successfully ✓")
    return _model


def transcribe_audio(audio_path, language='en'):
    """
    Transcribe a WAV audio file to text.

    Args:
        audio_path: Absolute path to the WAV audio file.
        language:   Language code (default: 'en' for English).
                    Set to None for auto-detection.

    Returns:
        Full transcript as a single string.

    Raises:
        FileNotFoundError: If the audio file doesn't exist.
    """
    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    file_size_mb = os.path.getsize(audio_path) / (1024 * 1024)
    print(f"[Transcriber] Transcribing: {audio_path} ({file_size_mb:.1f} MB)")

    model = _get_model()

    # Run transcription
    result = model.transcribe(
        audio_path,
        language=language,
        fp16=False,         # Use FP32 for broad CPU compatibility
        verbose=False,      # Don't print progress to stdout
    )

    transcript = result.get('text', '').strip()

    # Handle empty transcriptions
    if not transcript:
        transcript = "[No speech detected in recording]"

    word_count = len(transcript.split())
    print(f"[Transcriber] Done — {word_count} words transcribed ✓")

    return transcript
