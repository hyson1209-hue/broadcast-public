"""오디오 클리핑 구간 감지: 0.1초 윈도우별 피크 레벨(astats)이 임계값 이상이면 클리핑으로 판정.

추출된 audio.wav(16kHz mono)를 입력으로 사용한다.
"""

import re
import subprocess
from pathlib import Path

from .fftools import find_tool

WINDOW_SEC = 0.1
WINDOW_SAMPLES = 1600  # 16kHz 기준 0.1초


def detect_clipping(audio_path: Path, threshold_db: float = -0.5) -> list[dict]:
    cmd = [
        find_tool("ffmpeg"),
        "-i", str(audio_path),
        "-af",
        (
            f"asetnsamples=n={WINDOW_SAMPLES},"
            "astats=metadata=1:reset=1,"
            "ametadata=mode=print:key=lavfi.astats.Overall.Peak_level:file=-"
        ),
        "-f", "null", "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"클리핑 감지 실패: {result.stderr[-300:]}")

    # stdout 형식: "frame:N pts:P pts_time:T" 행 다음에 "lavfi.astats....Peak_level=-3.2" 행
    clipped_windows: list[float] = []
    current_time = 0.0
    for line in result.stdout.splitlines():
        m_time = re.search(r"pts_time:([\d.]+)", line)
        if m_time:
            current_time = float(m_time.group(1))
            continue
        m_peak = re.search(r"Peak_level=(-?[\d.]+|-inf)", line)
        if m_peak and m_peak.group(1) != "-inf" and float(m_peak.group(1)) >= threshold_db:
            clipped_windows.append(current_time)

    return _merge_windows(clipped_windows)


def _merge_windows(starts: list[float]) -> list[dict]:
    segments: list[dict] = []
    for t in starts:
        if segments and t - segments[-1]["end"] <= WINDOW_SEC * 1.5:
            segments[-1]["end"] = round(t + WINDOW_SEC, 3)
        else:
            segments.append({"start": round(t, 3), "end": round(t + WINDOW_SEC, 3)})
    return segments
