# 영상 자동 분석 파이프라인 (웹 페이지) — 구현 계획

## Context

영상 파일 1개를 업로드하면 ①오디오 추출 → ②Whisper 자막 → ③GPT 자막 교정 → ④장면 감지 → ⑤장면별 GPT 분석 → ⑥메타데이터 통합을 자동 수행하고, **원본 SRT / 교정 SRT / 장면 메타데이터 JSON**을 내려받을 수 있는 로컬 웹 페이지를 만든다.

현재 폴더는 `CLAUDE.md`와 테스트용 `sample image.mp4`만 있는 빈 프로젝트.

**확정된 결정 (사용자 선택):**
- 자막 추출: **faster-whisper 로컬 실행** (무료, 파일 크기 제한 없음)
- 스택: **Python FastAPI + 단일 HTML 페이지**
- 장면 분석: **키프레임 이미지 + 자막 텍스트를 GPT 비전 모델에 전달**

**핵심 제약:**
- 자막 타임코드는 절대 수정하지 않는다 — GPT에는 텍스트만 보내고 타임코드는 코드가 보존
- API 키는 `.env`에서만 읽는다 (`OPENAI_API_KEY`)

## 프로젝트 구조

```
broadcast/
├── PLAN.md                  # 이 계획서 (사용자 요청: 계획을 MD로 저장)
├── .env.example             # OPENAI_API_KEY=, WHISPER_MODEL=small 등
├── .env                     # 사용자가 직접 작성 (git 제외 대상)
├── requirements.txt
├── app/
│   ├── main.py              # FastAPI 앱: 업로드/상태조회/결과 다운로드 API + 정적 페이지
│   ├── pipeline.py          # ①~⑥ 순차 실행 오케스트레이터, 단계별 진행상황 기록
│   ├── steps/
│   │   ├── audio.py         # ① ffmpeg로 오디오 추출 (16kHz mono WAV)
│   │   ├── transcribe.py    # ② faster-whisper → 세그먼트 → original.srt
│   │   ├── correct.py       # ③ GPT 텍스트 교정 → corrected.srt (타임코드 보존)
│   │   ├── scenes.py        # ④ PySceneDetect 장면 감지 + 장면별 키프레임 추출
│   │   ├── analyze.py       # ⑤ 키프레임+자막을 GPT 비전으로 장면별 분석
│   │   └── metadata.py      # ⑥ ffprobe 영상정보 + 장면분석 통합 → metadata.json
│   └── static/
│       └── index.html       # 업로드 폼 + 단계별 진행상황 + 결과 다운로드 링크
└── outputs/<job_id>/        # audio.wav, original.srt, corrected.srt,
                             # keyframes/scene_###.jpg, metadata.json
```

## 단계별 구현 계획

### 0. 프로젝트 골격
- `PLAN.md`(이 문서), `requirements.txt`, `.env.example` 생성
- 의존성: `fastapi`, `uvicorn`, `python-multipart`, `python-dotenv`, `openai`, `faster-whisper`, `scenedetect[opencv]`
- ffmpeg/ffprobe 설치 확인 (`ffmpeg -version`), 없으면 `winget install Gyan.FFmpeg` 안내
- **검증:** `pip install -r requirements.txt` 성공, ffmpeg 실행 확인

### 1. 웹 서버 + 작업(job) 관리 — `app/main.py`
- `POST /api/jobs`: 영상 업로드 → `outputs/<job_id>/`에 저장 → `BackgroundTasks`로 파이프라인 시작 → `job_id` 반환
- `GET /api/jobs/{id}`: 단계별 상태 JSON (각 단계 pending/running/done/error + 메시지) — 프론트가 1초 폴링
- `GET /api/jobs/{id}/files/{name}`: `original.srt` / `corrected.srt` / `metadata.json` 다운로드
- 작업 상태는 메모리 dict + `outputs/<job_id>/status.json` 동시 기록 (서버 재시작 후에도 결과 확인 가능)
- **검증:** 업로드 → job_id 수신 → 상태 폴링 응답 확인

### 2. ① 오디오 추출 — `steps/audio.py`
- `ffmpeg -i <video> -vn -ac 1 -ar 16000 audio.wav` (subprocess, Whisper 권장 포맷)
- **검증:** `sample image.mp4`로 audio.wav 생성, ffprobe로 길이가 원본과 일치하는지 확인

### 3. ② Whisper 자막 — `steps/transcribe.py`
- faster-whisper 모델 로드 (크기는 `.env`의 `WHISPER_MODEL`, 기본 `small`; 모델은 최초 1회 자동 다운로드)
- 세그먼트(start, end, text) 목록 → SRT 직렬화 유틸로 `original.srt` 작성
- 세그먼트 목록은 이후 단계가 쓰도록 구조체로 유지 (SRT 재파싱 불필요)
- **검증:** original.srt가 표준 SRT 형식(인덱스/타임코드/텍스트)이고 내용이 영상과 일치

### 4. ③ GPT 자막 교정 — `steps/correct.py` (타임코드 보존이 핵심)
- 세그먼트를 50개 단위 배치로 묶어 `{index, text}` JSON 배열만 GPT에 전송 (모델: `gpt-4o-mini`, 프롬프트: 오탈자·맞춤법·띄어쓰기 교정, 의미 변경 금지)
- 응답을 JSON으로 파싱해 **index 기준으로 원본 세그먼트에 텍스트만 덮어쓰기** — 타임코드는 코드가 들고 있는 원본 값 그대로 사용
- 안전장치: 응답 index 집합이 요청과 다르거나 파싱 실패 시 해당 배치는 원본 텍스트 유지(파이프라인 중단 없음)
- `corrected.srt` 작성 후 **원본과 타임코드 라인이 100% 동일한지 코드로 검증** (불일치 시 에러)
- **검증:** 두 SRT의 타임코드 라인을 diff하여 동일함을 자동 확인

### 5. ④ 장면 감지 — `steps/scenes.py`
- PySceneDetect `ContentDetector`(기본 threshold 27)로 장면 경계 검출 → `[(start_sec, end_sec)]`
- 장면이 0개면 영상 전체를 1개 장면으로 처리
- 각 장면의 중간 지점 프레임을 ffmpeg로 추출 → `keyframes/scene_001.jpg` (분석 비용 절감 위해 가로 768px로 리사이즈)
- **검증:** 샘플 영상에서 장면 수 ≥ 1, 키프레임 이미지 생성 확인

### 6. ⑤ 장면별 GPT 분석 — `steps/analyze.py`
- 장면마다: 키프레임 base64 + 해당 시간 구간의 교정 자막 텍스트 → `gpt-4o-mini`(비전) 호출
- Structured Outputs(JSON 스키마)로 응답 강제: `{summary, visual_description, people, objects, mood, keywords}`
- 장면 단위 실패는 `analysis: null` + 에러 기록으로 처리하고 다음 장면 계속
- **검증:** 각 장면에 스키마에 맞는 분석 객체가 채워졌는지 확인

### 7. ⑥ 메타데이터 통합 — `steps/metadata.py`
- ffprobe로 영상 정보(길이, 해상도, fps, 코덱) 수집
- 최종 `metadata.json`:
  ```json
  {
    "video": { "filename", "duration", "resolution", "fps" },
    "subtitles": { "original_srt": "...", "corrected_srt": "...", "segment_count": N },
    "scenes": [ { "index", "start", "end", "start_timecode", "end_timecode",
                  "keyframe", "subtitle_text", "analysis": { ... } } ]
  }
  ```
- **검증:** `json.load` 성공 + 장면 수/필드 무결성 확인

### 8. 프론트 페이지 — `app/static/index.html`
- 단일 페이지(바닐라 JS): 파일 선택 → 업로드 → 6단계 진행상황 표시(폴링) → 완료 시 SRT 2개·JSON 다운로드 링크 + 장면별 키프레임/분석 미리보기
- **검증:** 브라우저에서 `sample image.mp4` 업로드 → 전 과정 완료 → 3개 결과물 다운로드

## End-to-End 검증

1. `.env`에 `OPENAI_API_KEY` 설정 (사용자 확인 필요)
2. `uvicorn app.main:app` 실행 → `http://127.0.0.1:8000` 접속
3. 동봉된 `sample image.mp4` 업로드로 전체 파이프라인 실행
4. 자동 검증: original.srt와 corrected.srt의 타임코드 완전 일치, metadata.json 스키마 유효, 장면 수 ≥ 1

## 비고

- 최초 실행 시 faster-whisper 모델(수백 MB~) 다운로드 발생
- 잡 상태는 단일 사용자 로컬 도구 기준으로 단순하게 유지 (DB·큐 없음 — 과설계 배제)
- GPT 호출 비용: 교정은 텍스트 배치라 저렴, 장면 분석은 장면 수 × 이미지 1장 (gpt-4o-mini 기준 소액)
