"""1단계: 정보 수집.

기본은 Gemini + 구글 검색 그라운딩입니다 (GEMINI_API_KEY 필요).
Gemini 키가 없거나 실패하면 Claude 웹 검색으로 대신 수집합니다.
결과는 사실·날짜·출처 URL이 담긴 JSON 하나입니다.
"""
from __future__ import annotations

import os

import requests

from common import covered_names, extract_json, log_usage, now_kst

GATHER_PROMPT = """당신은 예술과 공간 전문 리서처입니다. 오늘은 {today} 입니다.
아래 조건에 맞는 '{label}' 소식을 웹에서 찾아 주세요.

조건: {brief}
지역: {region}
{topic_line}{places}
이미 다룬 항목(다시 고르지 마세요): {done}

규칙
- 반드시 공식 출처(기관·미술관·갤러리·주최 측 페이지, 신뢰할 만한 언론)로 확인한 사실만 쓰세요.
- 날짜·장소·금액·자격 같은 숫자와 고유명사는 출처에 적힌 그대로 옮기세요.
- 사람·기관·작품·장소의 공식 영어 표기가 있으면 facts 에 함께 적으세요.
- 관람·운영 시간과 휴관일은 공식 페이지나 지자체 문화포털에서 찾아 facts 에 적으세요.
- 해외 소식은 그 기관의 공식 페이지(현지어나 영어)에서 확인하고, 요금은 현지 통화 그대로, 시간은 현지 시간으로 적으세요.
- 사람의 성별은 출처에 분명히 적혀 있을 때만 적고, 이름으로 짐작하지 마세요.
- 확인하지 못한 것은 추측하지 말고 "unverified" 목록에 적으세요.
- 가장 적합한 1건을 pick 에, 대안 2건을 alternates 에 넣으세요.

사진 후보 (images, 최대 6장)
- 공식 기관이나 원저작자가 올린 페이지에서, 이용 조건이 적힌 사진만 찾으세요. 공공누리, 한국관광공사·지자체·공공기관
  자료실, 위키미디어 공용처럼 사진마다 조건이 표시된 곳을 먼저 보세요.
- page_url 은 그 사진과 이용 조건이 함께 보이는 페이지, image_url 은 원본 크기 사진 파일의 https 주소.
- license 는 페이지에 적힌 그대로 다음 중 하나: KOGL-0, KOGL-1, KOGL-2, KOGL-3, KOGL-4, CC0, PDM, CC-BY, CC-BY-SA,
  CC-BY-NC, CC-BY-ND, PRESS(보도·홍보용), UNKNOWN. 확실하지 않으면 UNKNOWN. 추측하지 마세요.
- subject 는 사진에 주로 보이는 것: building, interior, landscape, artwork(작품이 보이면), person(알아볼 수 있는 사람이 있으면), performance.
- 전시나 공연을 소개할 때는 그것이 열리는 바로 그 건물의 외관·실내 사진이 좋습니다. 다른 장소의 사진은 넣지 마세요. 없으면 빈 목록으로 두세요.

장소 이름 (venue): 카드에서 소개하는 곳이나 행사가 열리는 건물의 이름입니다. 사진을 찾는 데 씁니다.
- ko, en 에 그 건물을 부르는 공식 이름과 흔히 부르는 이름을 구체적인 것부터 3개까지. 층, 전시실, 도시, 도로명 주소는 빼세요.
- 분관이 여럿이면 분관 이름까지 적으세요. 한 장소로 정할 수 없으면 빈 목록으로 두세요.

아래 JSON 하나로만 답하세요 (설명 문장 없이):
{{
  "pick": {{
    "name": "전시명/작가명/공모전명",
    "summary": "3~4문장 요약",
    "facts": ["확인된 사실 한 줄씩"],
    "key_dates": {{"start": "", "end": "", "deadline": ""}},
    "place": "",
    "venue": {{"ko": ["서울시립미술관 서소문본관", "서울시립미술관"], "en": ["Seoul Museum of Art"]}},
    "price_or_benefit": "",
    "official_url": "https://...",
    "sources": [{{"title": "", "url": "https://..."}}]
  }},
  "alternates": [{{"name": "", "official_url": "", "why": ""}}],
  "unverified": ["확인 못 한 점"],
  "images": [{{"shows": "무엇을 찍은 사진인지", "subject": "building", "page_url": "https://...", "image_url": "https://...",
              "license": "KOGL-1", "credit": "기관명, 작성자, 연도"}}]
}}"""


PLACES = """
사진이 확보된 장소 (반드시 이 가운데 한 곳과 관련된 것을 고르세요):
{names}
- 전시·공연은 그곳에서 열리는 것, 예술 공간·머무는 공간은 그 장소 자체, 작가는 그곳에서 전시 중이거나 최근 3개월 안에 전시한 작가,
  공모전은 그 장소를 운영하는 기관이 여는 것으로 고르세요.
- 고른 장소의 이름은 venue.ko 에 목록에 적힌 그대로 넣으세요.
- 맞는 것이 정말 없으면 지어내지 말고 pick.name 을 빈 문자열로 두세요."""


def _prompt(cfg: dict, category: dict, topic: str | None, places: list[dict] = (), skip: list[str] = ()) -> str:
    done = (covered_names() + list(skip)) or ["없음"]
    return GATHER_PROMPT.format(
        today=now_kst().strftime("%Y년 %m월 %d일"),
        label=category["label"],
        brief=category["brief"].strip(),
        region=cfg.get("region", "대한민국"),
        topic_line=f"사용자가 지정한 주제: {topic}" if topic else "",
        places=PLACES.format(names=", ".join(f"{v['ko'][0]} ({v['en'][0]})" for v in places)) if places else "",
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
    model = cfg["models"].get("research") or cfg["models"]["write"]
    messages = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 8},
             {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8, "max_content_tokens": 12000}]
    for _ in range(4):  # pause_turn 이면 이어서 진행
        resp = client.messages.create(
            model=model, max_tokens=16000, messages=messages, tools=tools,
            output_config={"effort": "medium"},
        )
        log_usage("웹 조사", resp)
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


def gather(cfg: dict, category: dict, topic: str | None = None, places: list[dict] = (), skip: list[str] = ()) -> dict:
    prompt = _prompt(cfg, category, topic, places, skip)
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
