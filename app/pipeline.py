"""파이프라인 오케스트레이터: ①~⑥ 단계를 순서대로 실행하고 진행상황을 기록한다.

각 단계는 message(텍스트)와 progress(0~100)를 보고하며,
옵션(options)으로 단계별 동작 기준을 조절할 수 있다.
"""

from pathlib import Path
from typing import Callable

from .steps.analyze import analyze_scenes
from .steps.audio import extract_audio
from .steps.black import detect_black
from .steps.clipping import detect_clipping
from .steps.correct import correct_subtitles
from .steps.freeze import detect_freeze
from .steps.metadata import build_metadata
from .steps.scenes import detect_scenes
from .steps.silence import detect_silence
from .steps.srt import format_timestamp
from .steps.transcribe import transcribe

STEPS = [
    ("audio", "① 오디오 추출"),
    ("transcribe", "② Whisper 자막"),
    ("correct", "③ GPT 자막 교정"),
    ("scenes", "④ 장면 감지"),
    ("analyze", "⑤ 장면별 GPT 분석"),
    ("metadata", "⑥ 메타데이터 통합"),
]


def new_status(job_id: str, filename: str) -> dict:
    return {
        "job_id": job_id,
        "filename": filename,
        "overall": "running",
        "steps": [
            {"key": key, "label": label, "status": "pending", "message": "", "progress": 0}
            for key, label in STEPS
        ],
        "outputs": [],
    }


def run_pipeline(
    status: dict,
    job_dir: Path,
    video_path: Path,
    save: Callable[[], None],
    options: dict | None = None,
) -> None:
    ctx: dict = {}  # 단계 간 전달 데이터 (오디오 경로, 세그먼트 등)
    opt = options or {}

    def make_progress(step: dict):
        def progress(msg: str, frac: float | None = None) -> None:
            step["message"] = msg
            if frac is not None:
                step["progress"] = round(max(0.0, min(frac, 1.0)) * 100)
            save()

        return progress

    def step_audio(step: dict) -> None:
        ctx["audio_path"] = extract_audio(video_path, job_dir)
        status["outputs"].append({"name": "audio.wav", "label": "추출된 오디오 (16kHz mono WAV)"})

    def step_transcribe(step: dict) -> None:
        ctx["segments"] = transcribe(
            ctx["audio_path"], job_dir, make_progress(step),
            model_name=opt.get("whisper_model"),
        )
        step["message"] = f"자막 {len(ctx['segments'])}개 생성"
        status["outputs"].append({"name": "original.srt", "label": "원본 자막 (SRT)"})

    def step_correct(step: dict) -> None:
        ctx["corrected"] = correct_subtitles(
            ctx["segments"], job_dir, make_progress(step),
            model=opt.get("correct_model", "gpt-4o-mini"),
            batch_size=int(opt.get("correct_batch", 50)),
        )
        step["message"] = "교정 완료 — 타임코드 원본과 일치 검증됨"
        status["outputs"].append({"name": "corrected.srt", "label": "교정 자막 (SRT)"})

    def step_scenes(step: dict) -> None:
        progress = make_progress(step)
        progress("블랙 구간 감지 중…")
        black = detect_black(
            video_path,
            pix_th=float(opt.get("black_threshold", 0.10)),
            min_duration=float(opt.get("black_min_duration", 0.1)),
        )
        progress("무음 구간 감지 중…", 0.08)
        silence = detect_silence(
            ctx["audio_path"],
            noise_db=float(opt.get("silence_db", -35.0)),
            min_duration=float(opt.get("silence_min_duration", 0.5)),
        )
        progress("클리핑 구간 감지 중…", 0.14)
        clipping = detect_clipping(
            ctx["audio_path"],
            threshold_db=float(opt.get("clip_db", -0.5)),
        )
        progress("프리즈 구간 감지 중…", 0.2)
        freeze = detect_freeze(
            video_path,
            min_duration=float(opt.get("freeze_min_duration", 0.5)),
        )
        # 네 결과를 한 번에 공개해야 프론트 타임라인이 일부만 그리는 일이 없다
        status["black_segments"] = black
        status["silence_segments"] = silence
        status["clipping_segments"] = clipping
        status["freeze_segments"] = freeze
        save()
        # 장면 분할은 오직 장면 전환 임계값(ContentDetector) 기준 — 블랙/무음 등과 무관
        threshold = float(opt.get("scene_threshold", 27.0))
        ctx["scenes"] = detect_scenes(video_path, job_dir, progress, threshold=threshold)
        status["scenes"] = [
            {
                **scene,
                "start_timecode": format_timestamp(scene["start"]),
                "end_timecode": format_timestamp(scene["end"]),
            }
            for scene in ctx["scenes"]
        ]
        step["message"] = (
            f"장면 {len(ctx['scenes'])}개 감지 (전환 임계값 {threshold:g} 기준) · "
            f"블랙/무음/클리핑/프리즈는 타임라인 참고용"
        )

    def step_analyze(step: dict) -> None:
        ctx["analyzed"] = analyze_scenes(
            ctx["scenes"], ctx["corrected"], job_dir, make_progress(step),
            model=opt.get("analyze_model", "gpt-4o-mini"),
            max_workers=int(opt.get("analyze_workers", 4)),
        )
        status["scenes"] = [
            {
                **scene,
                "start_timecode": format_timestamp(scene["start"]),
                "end_timecode": format_timestamp(scene["end"]),
            }
            for scene in ctx["analyzed"]
        ]
        ok = sum(1 for s in ctx["analyzed"] if s["analysis"] is not None)
        step["message"] = f"장면 {ok}/{len(ctx['analyzed'])}개 분석 완료"

    def step_metadata(step: dict) -> None:
        meta = build_metadata(
            video_path, status["filename"], ctx["segments"], ctx["analyzed"], job_dir
        )
        status["video"] = meta["video"]
        status["subtitle_count"] = len(ctx["segments"])
        step["message"] = f"영상 {meta['video']['duration']}초, 장면 {len(meta['scenes'])}개 통합"
        status["outputs"].append({"name": "metadata.json", "label": "장면 메타데이터 (JSON)"})

    implemented: dict[str, Callable[[dict], None]] = {
        "audio": step_audio,
        "transcribe": step_transcribe,
        "correct": step_correct,
        "scenes": step_scenes,
        "analyze": step_analyze,
        "metadata": step_metadata,
    }

    for step in status["steps"]:
        fn = implemented.get(step["key"])
        if fn is None:
            step["status"] = "not_implemented"
            step["message"] = "아직 구현되지 않은 단계입니다"
            save()
            continue

        step["status"] = "running"
        save()
        try:
            fn(step)
        except Exception as exc:
            step["status"] = "error"
            step["message"] = str(exc)
            status["overall"] = "error"
            save()
            return
        step["status"] = "done"
        step["progress"] = 100
        save()

    status["overall"] = "done"
    save()
