"""SRT 직렬화: 세그먼트 목록 [{start, end, text}] → SRT 파일."""

from pathlib import Path


def format_timestamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(segments: list[dict], path: Path) -> None:
    blocks = [
        f"{i}\n{format_timestamp(seg['start'])} --> {format_timestamp(seg['end'])}\n{seg['text'].strip()}\n"
        for i, seg in enumerate(segments, start=1)
    ]
    path.write_text("\n".join(blocks), encoding="utf-8")
