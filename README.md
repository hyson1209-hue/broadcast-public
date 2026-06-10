# 영상 자동 분석 파이프라인

영상 파일 1개를 업로드하면 자막 추출·교정, 장면 감지, 장면별 AI 분석을 자동으로 수행하고
**원본/교정 SRT와 장면 메타데이터 JSON**을 내려받을 수 있는 로컬 웹 도구입니다.

![메인 화면](docs/screenshot-main.png)

## 파이프라인

| 단계 | 내용 | 사용 기술 |
|---|---|---|
| ① 오디오 추출 | 영상에서 16kHz mono WAV 추출 | ffmpeg |
| ② Whisper 자막 | 음성 인식 → `original.srt` | faster-whisper (로컬) |
| ③ GPT 자막 교정 | 오탈자·맞춤법 교정 → `corrected.srt` | OpenAI gpt-4o-mini |
| ④ 장면 감지 | 장면 전환 임계값 기준 분할 + 키프레임 추출 | PySceneDetect |
| ⑤ 장면별 GPT 분석 | 키프레임 + 자막 → 요약/인물/분위기/키워드 | OpenAI 비전 (Structured Outputs) |
| ⑥ 메타데이터 통합 | 영상 정보 + 장면 분석 → `metadata.json` | ffprobe |

**핵심 제약**
- 자막 타임코드는 절대 수정되지 않습니다 — GPT에는 텍스트만 전달되고, 저장 후 원본과 타임코드가 100% 일치하는지 코드로 재검증합니다.
- API 키는 `.env` 파일에서만 읽습니다.

## 주요 기능

### 타임라인 / QC 모니터

업로드한 영상을 페이지에서 직접 보며 **휠 스크롤·마우스 이동으로 스크럽**할 수 있습니다.
4개 레인에 QC 참고 정보가 색상별로 표시되고, 토글 버튼으로 항목별 표시/숨김이 가능합니다.
(장면 분할은 이와 무관하게 장면 전환 임계값만 사용합니다)

| 레인 | 색 | 감지 기준 (설정에서 조절 가능) |
|---|---|---|
| 블랙 | 🟥 빨강 | 화면 밝기 임계값 + 최소 지속시간 |
| 프리즈 | 🟦 시안 | 화면 정지 최소 지속시간 |
| 무음 | 🟦 파랑 | dB 임계값 + 최소 지속시간 |
| 클리핑 | 🟪 마젠타 | 오디오 피크 레벨(dBFS) |

![타임라인](docs/screenshot-timeline.png)

- 색상 칩을 클릭하면 해당 구간으로 즉시 이동
- 커서 위치의 장면 썸네일이 **탈리(빨간 테두리)** 로 자동 점등

### 장면 상세 (썸네일 더블클릭)

키프레임 썸네일을 더블클릭하면 해당 장면의 상세 모달이 열립니다.
장면 구간만 재생되는 비디오(구간 끝 자동 정지, 휠/마우스 구간 내 스크럽),
AI 분석 결과, 구간 자막, 원본 JSON을 한눈에 볼 수 있습니다.

![장면 상세 모달](docs/screenshot-scene-modal.png)

### 설정 페이지

⚙ SETTINGS 버튼으로 단계별 옵션을 한곳에서 조절합니다. 값은 브라우저에 저장되어 유지됩니다.

![설정 모달](docs/screenshot-settings.png)

## 설치

요구 사항: Python 3.12+, ffmpeg, OpenAI API 키

```powershell
# 1. ffmpeg 설치 (이미 있으면 생략)
winget install Gyan.FFmpeg

# 2. 가상환경 + 의존성
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# 3. API 키 설정 — .env 파일 생성
# OPENAI_API_KEY=sk-...
```

## 실행

```powershell
$env:FOR_DISABLE_CONSOLE_CTRL_HANDLER='1'   # faster-whisper Intel 런타임 충돌 방지 (필수)
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

브라우저에서 `http://127.0.0.1:8000` 접속 → 영상을 끌어다 놓고 **START ANALYSIS**.

- 최초 실행 시 Whisper 모델(기본 small, 약 500MB)이 자동 다운로드됩니다.
- 결과물은 `outputs/<job_id>/`에 저장되며, 페이지의 OUTPUT 칩으로도 내려받을 수 있습니다.

## 프로젝트 구조

```
app/
├── main.py              # FastAPI: 업로드 / 진행상황 / 파일 서빙 API
├── pipeline.py          # ①~⑥ 단계 오케스트레이터 (진행률·옵션 처리)
├── steps/
│   ├── audio.py         # ① ffmpeg 오디오 추출
│   ├── transcribe.py    # ② faster-whisper 전사
│   ├── correct.py       # ③ GPT 교정 (타임코드 보존 검증 포함)
│   ├── scenes.py        # ④ PySceneDetect 장면 감지 + 키프레임
│   ├── analyze.py       # ⑤ GPT 비전 장면 분석 (병렬)
│   ├── metadata.py      # ⑥ metadata.json 통합
│   ├── black.py         # 블랙 구간 감지 (참고용)
│   ├── silence.py       # 무음 구간 감지 (참고용)
│   ├── clipping.py      # 오디오 클리핑 감지 (참고용)
│   ├── freeze.py        # 화면 프리즈 감지 (참고용)
│   ├── srt.py           # SRT 직렬화 유틸
│   └── fftools.py       # ffmpeg/ffprobe 경로 탐색
└── static/index.html    # 단일 페이지 UI
```

## 산출물

- `original.srt` — Whisper 원본 자막
- `corrected.srt` — GPT 교정 자막 (타임코드 원본과 동일)
- `metadata.json` — 영상 정보 + 장면별 타임코드/키프레임/자막/AI 분석
