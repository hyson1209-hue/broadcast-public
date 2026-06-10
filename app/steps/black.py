"""블랙(검은 화면) 구간 감지: ffmpeg blackdetect 필터의 stderr 출력을 파싱한다."""

import re
import subprocess
from pathlib import Path

from .fftools import find_tool


def detect_black(video_path: Path, pix_th: float = 0.10, min_duration: float = 0.1) -> list[dict]:
    cmd = [
        find_tool("ffmpeg"),
        "-i", str(video_path),
        "-vf", f"blackdetect=d={min_duration}:pix_th={pix_th}",
        "-an", "-f", "null", "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"블랙 구간 감지 실패: {result.stderr[-300:]}")
    return [
        {"start": round(float(m.group(1)), 3), "end": round(float(m.group(2)), 3)}
        for m in re.finditer(r"black_start:([\d.]+).*?black_end:([\d.]+)", result.stderr)
    ]
