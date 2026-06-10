"""② Whisper 자막: faster-whisper로 오디오를 전사해 original.srt를 만든다."""

import os
from pathlib import Path
from typing import Callable

from faster_whisper import WhisperModel

from .srt import write_srt

_models: dict[str, WhisperModel] = {}


def _get_model(name: str) -> WhisperModel:
    if name not in _models:
        _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
    return _models[name]


def transcribe(
    audio_path: Path,
    out_dir: Path,
    on_progress: Callable[..., None],
    model_name: str | None = None,
) -> list[dict]:
    model_name = model_name or os.environ.get("WHISPER_MODEL", "small")
    on_progress(f"모델({model_name}) 준비 중 — 최초 실행 시 다운로드가 발생합니다")
    model = _get_model(model_name)

    seg_iter, info = model.transcribe(str(audio_path), vad_filter=True)
    segments: list[dict] = []
    for seg in seg_iter:
        text = seg.text.strip()
        if not text:
            continue
        segments.append({"start": seg.start, "end": seg.end, "text": text})
        on_progress(
            f"{seg.end:.0f}s / {info.duration:.0f}s 전사 중 (언어: {info.language})",
            seg.end / info.duration if info.duration else None,
        )

    if not segments:
        raise RuntimeError("음성을 찾지 못했습니다 (전사된 자막이 0개)")

    write_srt(segments, out_dir / "original.srt")
    return segments
