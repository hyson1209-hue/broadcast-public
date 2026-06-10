"""화면 프리즈(정지) 구간 감지: ffmpeg freezedetect 필터의 stderr 출력을 파싱한다."""

import re
import subprocess
from pathlib import Path

from .fftools import find_tool


def detect_freeze(video_path: Path, min_duration: float = 0.5) -> list[dict]:
    cmd = [
        find_tool("ffmpeg"),
        "-i", str(video_path),
        "-vf", f"freezedetect=n=-60dB:d={min_duration}",
        "-map", "0:v", "-an", "-f", "null", "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"프리즈 감지 실패: {result.stderr[-300:]}")

    segments: list[dict] = []
    open_start: float | None = None
    for line in result.stderr.splitlines():
        m_start = re.search(r"freeze_start:\s*(-?[\d.]+)", line)
        if m_start:
            open_start = max(float(m_start.group(1)), 0.0)
            continue
        m_end = re.search(r"freeze_end:\s*([\d.]+)", line)
        if m_end and open_start is not None:
            segments.append({"start": round(open_start, 3), "end": round(float(m_end.group(1)), 3)})
            open_start = None

    if open_start is not None:  # 영상 끝까지 프리즈면 freeze_end가 없다
        segments.append({"start": round(open_start, 3), "end": round(_duration(video_path), 3)})
    return segments


def _duration(video_path: Path) -> float:
    result = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(video_path)],
        capture_output=True, text=True,
    )
    return float(result.stdout.strip())
