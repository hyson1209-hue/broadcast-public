"""③ GPT 자막 교정: 텍스트만 GPT에 보내 교정하고, 타임코드는 코드가 보존한다.

- GPT에는 {index, text} 배열만 전달 → 응답 텍스트를 index 기준으로 덮어쓴다.
- 배치 실패(파싱 오류, index 불일치)는 해당 배치만 원본 유지하고 계속 진행.
- 저장 후 original.srt와 corrected.srt의 타임코드 라인이 동일한지 검증한다.
"""

import json
import os
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv
from openai import OpenAI

from .srt import write_srt

SYSTEM_PROMPT = (
    "당신은 한국어 방송 자막 교정 전문가입니다. 음성 인식(STT)으로 생성된 자막의 "
    "오탈자, 맞춤법, 띄어쓰기, 잘못 인식된 단어를 문맥에 맞게 교정하세요. "
    "의미를 바꾸거나, 문장을 합치거나 나누거나, 내용을 추가·삭제하지 마세요. "
    '입력은 {"items": [{"index": n, "text": "..."}]} 형식이며, '
    "정확히 같은 형식의 JSON으로만 응답하세요. "
    "모든 index를 빠짐없이 포함하고, 새로운 index를 만들지 마세요."
)


def correct_subtitles(
    segments: list[dict],
    out_dir: Path,
    on_progress: Callable[..., None],
    model: str = "gpt-4o-mini",
    batch_size: int = 50,
) -> list[dict]:
    load_dotenv(override=True)  # 서버 기동 후 .env에 키를 추가한 경우도 반영
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(".env에 OPENAI_API_KEY를 설정한 뒤 다시 실행하세요")
    client = OpenAI(api_key=api_key)

    corrected = [dict(seg) for seg in segments]
    total = len(corrected)
    failed_batches = 0

    for start in range(0, total, batch_size):
        end = min(start + batch_size, total)
        on_progress(f"자막 {start + 1}–{end} / {total} 교정 중", start / total)
        payload = {
            "items": [{"index": i, "text": corrected[i]["text"]} for i in range(start, end)]
        }
        try:
            items = _correct_batch(client, payload, model)
            expected = set(range(start, end))
            got = {item["index"] for item in items}
            if got != expected:
                raise ValueError(f"index 불일치: 요청 {len(expected)}개, 응답 {len(got)}개")
            for item in items:
                text = str(item["text"]).strip()
                if text:
                    corrected[item["index"]]["text"] = text
        except Exception:
            failed_batches += 1  # 이 배치는 원본 텍스트 유지

    srt_path = out_dir / "corrected.srt"
    write_srt(corrected, srt_path)
    _verify_timecodes(out_dir / "original.srt", srt_path)

    if failed_batches:
        on_progress(f"완료 (배치 {failed_batches}개는 교정 실패로 원본 유지)")
    return corrected


def _correct_batch(client: OpenAI, payload: dict, model: str) -> list[dict]:
    response = client.chat.completions.create(
        model=model,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    )
    return json.loads(response.choices[0].message.content)["items"]


def _timecode_lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if "-->" in line]


def _verify_timecodes(original: Path, corrected: Path) -> None:
    if _timecode_lines(original) != _timecode_lines(corrected):
        raise RuntimeError("타임코드 검증 실패: corrected.srt의 타임코드가 원본과 다릅니다")
