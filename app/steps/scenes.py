"""④ 장면 감지: PySceneDetect로 장면 경계를 찾고 장면별 중간 프레임을 키프레임으로 추출한다."""

import subprocess
from pathlib import Path
from typing import Callable

from scenedetect import ContentDetector, detect

from .fftools import find_tool


def detect_scenes(
    video_path: Path,
    job_dir: Path,
    on_progress: Callable[..., None],
    threshold: float = 27.0,
) -> list[dict]:
    on_progress("장면 경계 감지 중…", 0.3)
    scene_list = detect(str(video_path), ContentDetector(threshold=threshold))
    spans = [(start.get_seconds(), end.get_seconds()) for start, end in scene_list]
    if not spans:  # 장면 전환이 없으면 영상 전체를 1개 장면으로
        spans = [(0.0, _video_duration(video_path))]

    keyframe_dir = job_dir / "keyframes"
    keyframe_dir.mkdir(exist_ok=True)
    ffmpeg = find_tool("ffmpeg")

    scenes: list[dict] = []
    for i, (start, end) in enumerate(spans, start=1):
        name = f"scene_{i:03d}.jpg"
        midpoint = (start + end) / 2
        cmd = [
            ffmpeg, "-y",
            "-ss", f"{midpoint:.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", "scale=768:-2",  # 분석 비용 절감을 위해 가로 768px로 리사이즈
            str(keyframe_dir / name),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0 or not (keyframe_dir / name).exists():
            raise RuntimeError(f"키프레임 추출 실패 (장면 {i}): {result.stderr[-300:]}")
        scenes.append({"index": i, "start": round(start, 3), "end": round(end, 3), "keyframe": name})
        on_progress(f"키프레임 {i}/{len(spans)} 추출 중", 0.5 + 0.5 * i / len(spans))
    return scenes


def _video_duration(video_path: Path) -> float:
    result = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(video_path)],
        capture_output=True, text=True,
    )
    return float(result.stdout.strip())
