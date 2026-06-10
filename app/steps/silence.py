"""무음 구간 감지: ffmpeg silencedetect 필터의 stderr 출력을 파싱한다.

추출된 audio.wav를 입력으로 사용한다 (영상 디코딩 불필요, 빠름).
"""

import re
import subprocess
from pathlib import Path

from .fftools import find_tool

def detect_silence(
    audio_path: Path, noise_db: float = -35.0, min_duration: float = 0.5
) -> list[dict]:
    cmd = [
        find_tool("ffmpeg"),
        "-i", str(audio_path),
        "-af", f"silencedetect=noise={noise_db}dB:d={min_duration}",
        "-f", "null", "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"무음 구간 감지 실패: {result.stderr[-300:]}")

    segments: list[dict] = []
    open_start: float | None = None
    for line in result.stderr.splitlines():
        m_start = re.search(r"silence_start:\s*(-?[\d.]+)", line)
        if m_start:
            open_start = max(float(m_start.group(1)), 0.0)
            continue
        m_end = re.search(r"silence_end:\s*([\d.]+)", line)
        if m_end and open_start is not None:
            segments.append({"start": round(open_start, 3), "end": round(float(m_end.group(1)), 3)})
            open_start = None

    if open_start is not None:  # 파일 끝까지 무음이면 silence_end가 없다
        segments.append({"start": round(open_start, 3), "end": round(_duration(audio_path), 3)})
    return segments


def _duration(audio_path: Path) -> float:
    result = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(audio_path)],
        capture_output=True, text=True,
    )
    return float(result.stdout.strip())
