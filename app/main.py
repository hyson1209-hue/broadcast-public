"""영상 자동 분석 파이프라인 웹 서버.

POST /api/jobs                 영상 업로드 → 파이프라인 백그라운드 실행 → job_id 반환
GET  /api/jobs/{id}            단계별 진행상황 조회 (프론트가 폴링)
GET  /api/jobs/{id}/files/{f}  결과 파일 다운로드
"""

import json
import re
import shutil
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .pipeline import new_status, run_pipeline

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = BASE_DIR / "outputs"
STATIC_DIR = Path(__file__).resolve().parent / "static"

ALLOWED_FILES = {"audio.wav", "original.srt", "corrected.srt", "metadata.json"}

app = FastAPI(title="영상 자동 분석 파이프라인")

JOBS: dict[str, dict] = {}


def save_status(status: dict) -> None:
    job_dir = OUTPUTS_DIR / status["job_id"]
    (job_dir / "status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8"
    )


@app.post("/api/jobs")
async def create_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    whisper_model: str = Form("small"),
    correct_model: str = Form("gpt-4o-mini"),
    correct_batch: int = Form(50),
    scene_threshold: float = Form(27.0),
    black_threshold: float = Form(0.10),
    black_min_duration: float = Form(0.1),
    silence_db: float = Form(-35.0),
    silence_min_duration: float = Form(0.5),
    clip_db: float = Form(-0.5),
    freeze_min_duration: float = Form(0.5),
    analyze_model: str = Form("gpt-4o-mini"),
    analyze_workers: int = Form(4),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="업로드된 파일이 없습니다")

    job_id = uuid.uuid4().hex[:12]
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    video_path = job_dir / ("input" + Path(file.filename).suffix.lower())
    with video_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    options = {
        "whisper_model": whisper_model,
        "correct_model": correct_model,
        "correct_batch": correct_batch,
        "scene_threshold": scene_threshold,
        "black_threshold": black_threshold,
        "black_min_duration": black_min_duration,
        "silence_db": silence_db,
        "silence_min_duration": silence_min_duration,
        "clip_db": clip_db,
        "freeze_min_duration": freeze_min_duration,
        "analyze_model": analyze_model,
        "analyze_workers": analyze_workers,
    }
    status = new_status(job_id, file.filename)
    status["options"] = options
    JOBS[job_id] = status
    save_status(status)

    background_tasks.add_task(
        run_pipeline, status, job_dir, video_path, lambda: save_status(status), options
    )
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    status = JOBS.get(job_id)
    if status is None:
        # 서버 재시작 후에도 디스크에 남은 결과는 조회 가능
        status_file = OUTPUTS_DIR / job_id / "status.json"
        if not status_file.exists():
            raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다")
        status = json.loads(status_file.read_text(encoding="utf-8"))
    return status


@app.get("/api/jobs/{job_id}/files/{name}")
async def download_file(job_id: str, name: str):
    if name not in ALLOWED_FILES:
        raise HTTPException(status_code=404, detail="허용되지 않은 파일입니다")
    path = OUTPUTS_DIR / job_id / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="파일이 아직 생성되지 않았습니다")
    return FileResponse(path, filename=name)


@app.get("/api/jobs/{job_id}/video")
async def get_video(job_id: str):
    matches = list((OUTPUTS_DIR / job_id).glob("input.*"))
    if not matches:
        raise HTTPException(status_code=404, detail="영상을 찾을 수 없습니다")
    return FileResponse(matches[0])


@app.get("/api/jobs/{job_id}/keyframes/{name}")
async def get_keyframe(job_id: str, name: str):
    if not re.fullmatch(r"scene_\d{3}\.jpg", name):
        raise HTTPException(status_code=404, detail="허용되지 않은 파일입니다")
    path = OUTPUTS_DIR / job_id / "keyframes" / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="키프레임이 아직 생성되지 않았습니다")
    return FileResponse(path)


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
