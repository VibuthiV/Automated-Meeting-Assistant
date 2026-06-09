"""
Audio Recorder — WASAPI Loopback
==================================
Records system audio (what you hear through speakers/headphones)
using pyaudiowpatch on Windows. Runs in a background thread.

Key feature: Tracks audio silence so platform modules can detect
when a meeting has gone quiet for too long (meeting ended).
"""

import os
import wave
import time
import threading
import numpy as np

try:
    import pyaudiowpatch as pyaudio
except ImportError:
    raise ImportError(
        "pyaudiowpatch is required for WASAPI loopback recording.\n"
        "Install with: pip install PyAudioWPatch"
    )


class AudioRecorder:
    """
    Records system audio via WASAPI loopback device.
    Runs in a background thread. Exposes silence tracking for
    meeting-end detection.

    Usage:
        recorder = AudioRecorder('recordings/meeting.wav')
        recorder.start()
        # ... wait for meeting to end ...
        recorder.stop()  # saves the WAV file
    """

    def __init__(self, output_path, silence_threshold_rms=50):
        """
        Args:
            output_path:          Where to save the WAV file.
            silence_threshold_rms: RMS level below which audio counts as silence.
                                   Lower = more sensitive. Default 50 works for
                                   most setups.
        """
        self.output_path = output_path
        self.silence_threshold_rms = silence_threshold_rms

        # Recording state
        self._recording = False
        self._thread = None
        self._frames = []

        # Silence tracking (thread-safe)
        self._last_sound_time = time.time()
        self._lock = threading.Lock()

        # Audio format — set from device info during recording
        self._sample_rate = None
        self._channels = None
        self._sample_width = 2  # 16-bit (paInt16)

        # Ensure output directory exists
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # ── Public API ───────────────────────────────────────────

    def start(self):
        """Start recording in a background thread."""
        if self._recording:
            return
        self._recording = True
        self._last_sound_time = time.time()
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()
        print("[Recorder] Recording started")

    def stop(self):
        """Stop recording and save the WAV file to disk."""
        self._recording = False
        if self._thread:
            self._thread.join(timeout=10)
        self._save_wav()
        print("[Recorder] Recording stopped")

    def is_silent(self, threshold_seconds):
        """
        Has the audio been silent for at least `threshold_seconds`?
        Called by platform modules to detect meeting end.
        """
        with self._lock:
            elapsed = time.time() - self._last_sound_time
        return elapsed >= threshold_seconds

    @property
    def silence_duration(self):
        """How many seconds of continuous silence so far."""
        with self._lock:
            return time.time() - self._last_sound_time

    # ── Internal: Recording Loop ─────────────────────────────

    def _record_loop(self):
        """Main recording loop — runs in the background thread."""
        p = pyaudio.PyAudio()

        try:
            # ── Find WASAPI Loopback Device ──────────────────
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = p.get_device_info_by_index(
                wasapi_info['defaultOutputDevice']
            )

            loopback_device = self._find_loopback_device(p, default_speakers)

            if not loopback_device:
                print("[Recorder] ERROR: No WASAPI loopback device found!")
                print("[Recorder] Make sure you have audio output devices available.")
                return

            # Set audio format from device
            self._sample_rate = int(loopback_device['defaultSampleRate'])
            self._channels = loopback_device['maxInputChannels']

            print(f"[Recorder] Device: {loopback_device['name']}")
            print(f"[Recorder] Rate: {self._sample_rate} Hz, Channels: {self._channels}")

            # ── Open Audio Stream ────────────────────────────
            chunk_size = 1024
            stream = p.open(
                format=pyaudio.paInt16,
                channels=self._channels,
                rate=self._sample_rate,
                input=True,
                input_device_index=loopback_device['index'],
                frames_per_buffer=chunk_size,
            )

            # ── Read Loop ────────────────────────────────────
            while self._recording:
                try:
                    data = stream.read(chunk_size, exception_on_overflow=False)
                    self._frames.append(data)

                    # Calculate RMS for silence detection
                    audio_array = np.frombuffer(data, dtype=np.int16)
                    rms = np.sqrt(np.mean(audio_array.astype(np.float64) ** 2))

                    # Update last-sound timestamp if audio is above threshold
                    if rms > self.silence_threshold_rms:
                        with self._lock:
                            self._last_sound_time = time.time()

                except Exception as e:
                    if self._recording:  # Only log if we didn't intentionally stop
                        print(f"[Recorder] Read error: {e}")
                    break

            # Cleanup
            stream.stop_stream()
            stream.close()

        except Exception as e:
            print(f"[Recorder] Fatal error: {e}")
        finally:
            p.terminate()

    def _find_loopback_device(self, p, default_speakers):
        """
        Find the WASAPI loopback device matching the default speakers.
        pyaudiowpatch exposes loopback devices with '[Loopback]' suffix
        or an 'isLoopbackDevice' flag.
        """
        target_name = default_speakers['name']

        # First pass: exact match with [Loopback] suffix
        for i in range(p.get_device_count()):
            dev = p.get_device_info_by_index(i)
            if dev['name'] == f"{target_name} [Loopback]":
                return dev

        # Second pass: isLoopbackDevice flag matching speaker name
        for i in range(p.get_device_count()):
            dev = p.get_device_info_by_index(i)
            if (dev.get('isLoopbackDevice', False)
                    and target_name in dev['name']):
                return dev

        # Third pass: any loopback device
        for i in range(p.get_device_count()):
            dev = p.get_device_info_by_index(i)
            if dev.get('isLoopbackDevice', False):
                return dev

        return None

    # ── Internal: Save WAV ───────────────────────────────────

    def _save_wav(self):
        """Save all recorded audio frames to a WAV file."""
        if not self._frames:
            print("[Recorder] WARNING: No audio frames were recorded!")
            # Create an empty WAV so downstream doesn't crash
            with wave.open(self.output_path, 'wb') as wf:
                wf.setnchannels(2)
                wf.setsampwidth(self._sample_width)
                wf.setframerate(44100)
                wf.writeframes(b'')
            return

        try:
            with wave.open(self.output_path, 'wb') as wf:
                wf.setnchannels(self._channels or 2)
                wf.setsampwidth(self._sample_width)
                wf.setframerate(self._sample_rate or 44100)
                wf.writeframes(b''.join(self._frames))

            file_size_mb = os.path.getsize(self.output_path) / (1024 * 1024)
            print(f"[Recorder] Saved: {self.output_path} ({file_size_mb:.1f} MB)")
        except Exception as e:
            print(f"[Recorder] Error saving WAV: {e}")
