"""⑤ 장면별 GPT 분석: 키프레임 이미지 + 해당 구간 자막을 GPT 비전으로 분석한다.

- 장면 단위 실패는 analysis=None으로 기록하고 다음 장면을 계속 처리한다.
- 응답은 JSON 스키마(Structured Outputs)로 강제한다.
"""

import base64
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv
from openai import OpenAI

RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "scene_analysis",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "장면 내용 한 문장 요약"},
                "visual_description": {"type": "string", "description": "화면에 보이는 것의 묘사"},
                "people": {"type": "array", "items": {"type": "string"}, "description": "등장 인물 묘사"},
                "objects": {"type": "array", "items": {"type": "string"}, "description": "주요 사물"},
                "mood": {"type": "string", "description": "장면의 분위기"},
                "keywords": {"type": "array", "items": {"type": "string"}, "description": "검색용 키워드"},
            },
            "required": ["summary", "visual_description", "people", "objects", "mood", "keywords"],
            "additionalProperties": False,
        },
    },
}

SYSTEM_PROMPT = (
    "당신은 방송 영상 아카이브 전문가입니다. 주어진 장면 키프레임 이미지와 "
    "해당 구간의 자막을 바탕으로 장면을 한국어로 분석하세요. "
    "자막이 없으면 이미지만으로 분석하세요."
)


def analyze_scenes(
    scenes: list[dict],
    segments: list[dict],
    job_dir: Path,
    on_progress: Callable[..., None],
    model: str = "gpt-4o-mini",
    max_workers: int = 4,
) -> list[dict]:
    load_dotenv(override=True)
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(".env에 OPENAI_API_KEY를 설정한 뒤 다시 실행하세요")
    client = OpenAI(api_key=api_key)

    results = [
        {**scene, "subtitle_text": _subtitle_for(scene, segments), "analysis": None}
        for scene in scenes
    ]

    total = len(results)
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, 8))) as pool:
        futures = {
            pool.submit(_analyze_one, client, job_dir, item, model): i
            for i, item in enumerate(results)
        }
        for future in as_completed(futures):
            i = futures[future]
            try:
                results[i]["analysis"] = future.result()
            except Exception:
                pass  # 실패한 장면은 analysis=None 유지
            done += 1
            on_progress(f"장면 {done}/{total} 분석 완료", done / total)

    failed = sum(1 for r in results if r["analysis"] is None)
    if failed:
        on_progress(f"완료 (장면 {failed}개 분석 실패)")
    return results


def _subtitle_for(scene: dict, segments: list[dict]) -> str:
    overlapping = [
        seg["text"] for seg in segments
        if seg["start"] < scene["end"] and seg["end"] > scene["start"]
    ]
    return " ".join(overlapping)


def _analyze_one(client: OpenAI, job_dir: Path, item: dict, model: str) -> dict:
    image_b64 = base64.b64encode(
        (job_dir / "keyframes" / item["keyframe"]).read_bytes()
    ).decode()
    subtitle = item["subtitle_text"] or "(이 구간에는 자막이 없습니다)"
    response = client.chat.completions.create(
        model=model,
        response_format=RESPONSE_FORMAT,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": f"장면 구간: {item['start']:.1f}s–{item['end']:.1f}s\n자막: {subtitle}",
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                    },
                ],
            },
        ],
    )
    return json.loads(response.choices[0].message.content)
