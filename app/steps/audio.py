"""① 오디오 추출: ffmpeg로 영상에서 16kHz mono WAV를 뽑는다 (Whisper 권장 포맷)."""

import subprocess
from pathlib import Path

from .fftools import find_tool


def extract_audio(video_path: Path, out_dir: Path) -> Path:
    audio_path = out_dir / "audio.wav"
    cmd = [
        find_tool("ffmpeg"), "-y",
        "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "16000",
        str(audio_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0 or not audio_path.exists():
        raise RuntimeError(f"ffmpeg 오디오 추출 실패: {result.stderr[-500:]}")
    return audio_path
