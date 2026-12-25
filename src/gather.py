"""1단계: 정보 수집.

기본은 Gemini + 구글 검색 그라운딩입니다 (GEMINI_API_KEY 필요).
Gemini 키가 없거나 실패하면 Claude 웹 검색으로 대신 수집합니다.
결과는 사실·날짜·출처 URL이 담긴 JSON 하나입니다.
"""
from __future__ import annotations

import os

import requests

from common import extract_json, history, now_kst

GATHER_PROMPT = """당신은 미술 전문 리서처입니다. 오늘은 {today} 입니다.
아래 조건에 맞는 '{label}' 소식을 웹에서 찾아 주세요.

조건: {brief}
지역: {region}
{topic_line}
이미 다룬 항목(다시 고르지 마세요): {done}

규칙
- 반드시 공식 출처(기관·미술관·갤러리·주최 측 페이지, 신뢰할 만한 언론)로 확인한 사실만 쓰세요.
- 날짜·장소·금액·자격 같은 숫자와 고유명사는 출처에 적힌 그대로 옮기세요.
- 확인하지 못한 것은 추측하지 말고 "unverified" 목록에 적으세요.
- 가장 적합한 1건을 pick 에, 대안 2건을 alternates 에 넣으세요.

아래 JSON 하나로만 답하세요 (설명 문장 없이):
{{
  "pick": {{
    "name": "전시명/작가명/공모전명",
    "summary": "3~4문장 요약",
    "facts": ["확인된 사실 한 줄씩"],
    "key_dates": {{"start": "", "end": "", "deadline": ""}},
    "place": "",
    "price_or_benefit": "",
    "official_url": "https://...",
    "sources": [{{"title": "", "url": "https://..."}}]
  }},
  "alternates": [{{"name": "", "official_url": "", "why": ""}}],
  "unverified": ["확인 못 한 점"]
}}"""


def _prompt(cfg: dict, category: dict, topic: str | None) -> str:
    done = [h.get("name") for h in history()[-40:]] or ["없음"]
    return GATHER_PROMPT.format(
        today=now_kst().strftime("%Y년 %m월 %d일"),
        label=category["label"],
        brief=category["brief"].strip(),
        region=cfg.get("region", "대한민국"),
        topic_line=f"사용자가 지정한 주제: {topic}" if topic else "",
        done=", ".join(done),
    )


def gather_gemini(cfg: dict, prompt: str) -> dict:
    key = os.environ["GEMINI_API_KEY"]
    model = cfg["models"]["gather"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
    }
    r = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=180)
    r.raise_for_status()
    cand = r.json()["candidates"][0]
    text = "".join(p.get("text", "") for p in cand["content"]["parts"])
    data = extract_json(text)
    # 그라운딩이 실제로 읽은 페이지 목록을 함께 보관 (승인 메일에서 확인용)
    chunks = (cand.get("groundingMetadata") or {}).get("groundingChunks") or []
    data["grounding"] = [
        {"title": c["web"].get("title", ""), "url": c["web"].get("uri", "")}
        for c in chunks if "web" in c
    ]
    data["gathered_by"] = f"gemini:{model}"
    return data


def gather_claude(cfg: dict, prompt: str) -> dict:
    import anthropic

    client = anthropic.Anthropic()
    model = cfg["models"]["write"]
    messages = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 8}]
    for _ in range(4):  # pause_turn 이면 이어서 진행
        resp = client.messages.create(
            model=model, max_tokens=16000, messages=messages, tools=tools,
            output_config={"effort": "medium"},
        )
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    if resp.stop_reason not in ("end_turn",):
        raise RuntimeError(f"Claude 수집이 끝나지 않았습니다: {resp.stop_reason}")
    texts = [b.text for b in resp.content if b.type == "text"]
    # 인용이 붙으면 답변 하나가 여러 조각으로 나뉘어 오므로 그대로 이어 붙입니다
    data = extract_json("".join(texts))
    data["gathered_by"] = f"claude-web-search:{model}"
    return data


def gather(cfg: dict, category: dict, topic: str | None = None) -> dict:
    prompt = _prompt(cfg, category, topic)
    errors = []
    if os.environ.get("GEMINI_API_KEY"):
        try:
            return gather_gemini(cfg, prompt)
        except Exception as e:  # 모델명 변경·쿼터 초과 등
            errors.append(f"Gemini 실패: {e}")
    data = gather_claude(cfg, prompt)
    if errors:
        data["notes"] = errors
    return data
