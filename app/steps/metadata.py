"""⑥ 메타데이터 통합: ffprobe 영상 정보 + 자막 + 장면 분석을 metadata.json으로 합친다."""

import json
import subprocess
from pathlib import Path

from .fftools import find_tool
from .srt import format_timestamp


def build_metadata(
    video_path: Path,
    filename: str,
    segments: list[dict],
    analyzed_scenes: list[dict],
    job_dir: Path,
) -> dict:
    metadata = {
        "video": {"filename": filename, **_probe(video_path)},
        "subtitles": {
            "original_srt": "original.srt",
            "corrected_srt": "corrected.srt",
            "segment_count": len(segments),
        },
        "scenes": [
            {
                "index": s["index"],
                "start": s["start"],
                "end": s["end"],
                "start_timecode": format_timestamp(s["start"]),
                "end_timecode": format_timestamp(s["end"]),
                "keyframe": f"keyframes/{s['keyframe']}",
                "subtitle_text": s["subtitle_text"],
                "analysis": s["analysis"],
            }
            for s in analyzed_scenes
        ],
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return metadata


def _probe(video_path: Path) -> dict:
    result = subprocess.run(
        [
            find_tool("ffprobe"), "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,codec_name,avg_frame_rate",
            "-show_entries", "format=duration",
            "-of", "json", str(video_path),
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe 실패: {result.stderr[-300:]}")
    data = json.loads(result.stdout)
    stream = data["streams"][0] if data.get("streams") else {}

    num, _, den = (stream.get("avg_frame_rate") or "0/1").partition("/")
    fps = round(float(num) / float(den), 3) if den and float(den) != 0 else None

    return {
        "duration": round(float(data["format"]["duration"]), 3),
        "resolution": f"{stream.get('width')}x{stream.get('height')}",
        "fps": fps,
        "codec": stream.get("codec_name"),
    }
