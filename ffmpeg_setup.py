"""
FFmpeg Path and DLL Setup Helper
================================
Dynamically configures FFmpeg path and DLL directories on Windows,
ensuring Whisper and torchcodec can locate executables and shared libraries.
"""

import os
import sys
import glob
import shutil

def setup_ffmpeg():
    # 1. Check if ffmpeg is already in the system PATH
    if shutil.which("ffmpeg"):
        print("[FFmpeg Setup] FFmpeg already available in system PATH [OK]")
        return True

    print("[FFmpeg Setup] FFmpeg not found in system PATH. Attempting dynamic location...")

    # 2. Try to find the FFmpeg directory under WinGet Packages on Windows
    if sys.platform != "win32":
        print("[FFmpeg Setup] Automatic dynamic location is only supported on Windows.")
        return False

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        print("[FFmpeg Setup] LOCALAPPDATA not found in environment variables.")
        return False
        
    winget_packages_dir = os.path.join(local_app_data, "Microsoft", "WinGet", "Packages")
    if not os.path.exists(winget_packages_dir):
        print(f"[FFmpeg Setup] WinGet packages directory does not exist: {winget_packages_dir}")
        return False
        
    # Search for ffmpeg.exe in Gyan.FFmpeg.Shared folders
    search_pattern = os.path.join(winget_packages_dir, "Gyan.FFmpeg.Shared_*", "**", "ffmpeg.exe")
    ffmpeg_paths = glob.glob(search_pattern, recursive=True)
    
    # Fallback to Gyan.FFmpeg (static build) if Gyan.FFmpeg.Shared is not found
    if not ffmpeg_paths:
        search_pattern = os.path.join(winget_packages_dir, "Gyan.FFmpeg*", "**", "ffmpeg.exe")
        ffmpeg_paths = glob.glob(search_pattern, recursive=True)
        
    if not ffmpeg_paths:
        print("[FFmpeg Setup] ffmpeg.exe not found in WinGet Packages. Please install it using winget.")
        return False
        
    # Get the directory containing ffmpeg.exe
    ffmpeg_bin_dir = os.path.dirname(ffmpeg_paths[0])
    print(f"[FFmpeg Setup] Found FFmpeg bin directory: {ffmpeg_bin_dir}")
    
    # Add to os.environ["PATH"]
    path_entries = os.environ.get("PATH", "").split(";")
    if ffmpeg_bin_dir not in path_entries:
        os.environ["PATH"] = ffmpeg_bin_dir + ";" + os.environ.get("PATH", "")
        print("[FFmpeg Setup] Added FFmpeg to PATH environment variable.")
        
    # Add to DLL search directory (Python 3.8+ on Windows)
    if hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(ffmpeg_bin_dir)
            print("[FFmpeg Setup] Registered DLL directory via os.add_dll_directory() [OK]")
        except Exception as e:
            print(f"[FFmpeg Setup] Error calling os.add_dll_directory: {e}")
            
    return True

# Run setup immediately on import to ensure the environment is configured early
setup_ffmpeg()
