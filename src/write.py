"""2단계: 카드 문구·캡션 작성 (Claude).

수집 결과(gather.json)에 있는 사실만으로 카드 문구를 씁니다.
피드백(수정 요청)이 있으면 반영해서 다시 씁니다.
"""
from __future__ import annotations

from typing import List, Literal, Optional

import anthropic
from pydantic import BaseModel

from common import log_usage, now_kst


class InfoItem(BaseModel):
    label: str
    label_en: str
    value: str
    value_en: str


class Slide(BaseModel):
    type: Literal["cover", "text", "info", "closing"]
    title: str
    title_en: str
    tag: Optional[str] = None           # cover: 분류 이름
    tag_en: Optional[str] = None        # cover: 영어 분류와 도시
    body: Optional[str] = None          # text/closing: 짧은 본문
    body_en: Optional[str] = None
    image: Optional[str] = None         # 사용자가 올린 사진 파일 이름 (있을 때만)
    image_caption: Optional[str] = None # 사진 설명 한 줄 (작품명, 연도, 사진 출처)
    items: Optional[List[InfoItem]] = None
    sources: Optional[List[str]] = None # closing: 출처 기관 이름


class Source(BaseModel):
    title: str
    url: str


class CardNews(BaseModel):
    category: str
    name: str                 # 다룬 대상 (중복 방지 기록용)
    slides: List[Slide]
    caption: str
    hashtags: List[str]
    sources: List[Source]
    check_points: List[str]   # 승인 전에 사람이 확인하면 좋은 점


SYSTEM = """당신은 국내외 예술과 공간을 소개하는 인스타그램 매거진의 에디터입니다.
독자는 한국인과 예술·여행에 관심 있는 해외 독자입니다. 모든 카드를 한국어와 영어로 함께 씁니다.
톤: {tone}

카드 구성 규칙
- 총 {min_s}~{max_s}장. 첫 장은 type "cover", 마지막 장은 type "closing".
- cover: tag 는 "{label}", tag_en 은 영어 분류와 도시 (예: "{label_en} in Seoul"). 도시가 없으면 "{label_en}".
  title 은 두 줄, 한 줄 13자 이내. 무엇을 왜 볼 만한지 바로 알 수 있게 쓰고, 줄을 나눌 자리에 줄바꿈 하나.
  인용구는 수집 자료에 그대로 있는 말만 (말을 지어내지 않기).
- text: 장마다 한 가지 이야기. body 는 두세 줄, 한 줄 27자 안팎. body_en 은 두세 줄, 한 줄 50자 안팎.
- info: 기간·장소·요금·예약 또는 주최·자격·혜택·접수 기간을 items 로 3~4줄. value 는 한 줄로 짧게.
- closing: title 은 독자가 할 한 가지 행동을 두 줄 이내로 (예: "저장해 두고\n2월 28일 전에 들러 보세요").
  body 는 방문/지원 전 확인 안내 두 줄 이내. sources 에는 출처 기관/매체 이름만 (URL 아님).
- 장 제목은 한국어 {t_max}자 이내, body 는 {b_max}자 이내. 이모지·느낌표·과장 표현("역대급", "꼭 봐야 할") 쓰지 않기.
- 댓글 키워드 유도, "A vs B" 식 낚시 문구 쓰지 않기.
- image 는 비워 두기. 사용자의 수정 요청에 사진 파일 이름이 나올 때만 그 이름을 넣기.
- 캡션: 첫 줄은 한국어 제목, 빈 줄 뒤 한국어 3~4문장과 핵심 정보 줄, 빈 줄 뒤 영어로 2~3문장과 핵심 정보 줄.
  해시태그는 한국어와 영어를 섞어 6~10개를 hashtags 에.

영어 규칙
- 직역하지 말고 해외 독자가 바로 이해하는 짧고 자연스러운 영어로. 한국어 카드에 없는 사실을 더하지 않기.
- 사람·기관·작품·장소의 영어 이름은 자료에 있는 공식 표기를 쓰고, 없으면 로마자로 적은 뒤 check_points 에 "영어 표기 확인"으로 남기기.
- 사람을 가리킬 때 he, she 를 쓰지 말고 이름이나 the artist 로 쓰기. 자료에 성별이 분명히 적혀 있을 때만 예외.
- 날짜는 "8 Jan – 28 Feb 2027" 형식, 금액은 자료의 통화 그대로, 환산하지 않기 (예: "KRW 15,000", "EUR 14").
- 해외 장소는 도시와 나라를 함께 적기 (예: "독일 베를린", "Berlin, Germany").
- 외국어 안내, 외국인 예약·지원 가능 여부는 자료로 확인된 경우에만 쓰기.

소개 기준
- 호텔·스테이 등 상업 공간도 건축, 디자인, 작품처럼 예술적으로 볼 점을 중심으로 소개하고, 광고처럼 권하지 않기.
- 직접 다녀온 것처럼 쓰지 않기.

사실 규칙 (가장 중요)
- 제공된 수집 자료에 있는 사실만 쓰세요. 날짜·금액·이름은 자료에 적힌 그대로.
- 자료에 없는 내용은 쓰지 말고, 애매한 점은 check_points 에 적으세요.
- 작품 이미지 설명은 자료에 근거가 있을 때만.
"""


def write_cards(cfg: dict, category: dict, gathered: dict, feedback: str | None = None,
                previous: dict | None = None, photos: list[str] = ()) -> dict:
    c = cfg["cards"]
    # 장마다 다른 사진을 쓰므로 장 수를 사진 수에 맞춥니다 (마지막 장은 표지 사진의 흑백)
    max_s = min(c["max_slides"], max(c["min_slides"], len(photos) + 1)) if photos else c["max_slides"]
    system = SYSTEM.format(
        tone=cfg["tone"].strip(), min_s=c["min_slides"], max_s=max_s,
        t_max=c["title_max_chars"], b_max=c["body_max_chars"], label=category["label"],
        label_en=category["label_en"],
    )
    user = [
        f"오늘: {now_kst():%Y-%m-%d}",
        f"분류: {category['label']}",
        "수집 자료(JSON):",
        str(gathered),
    ]
    if photos:
        user += ["", "앞 장부터 차례로 들어갈 사진 (마지막 장에는 1번 사진이 흑백으로 다시 들어감):",
                 *[f"{n}. {shows}" for n, shows in enumerate(photos, start=1)],
                 "사진 설명을 카드에 옮기지는 말고, 그 장의 내용이 사진과 어긋나지 않게만 순서를 정하세요. "
                 "사진에 없는 건물이나 작품을 사진 속 장면처럼 소개하지 마세요. 사진 설명은 자료가 아니므로 사실의 근거로 쓰지 마세요."]
    if previous and feedback:
        user += ["", "이전에 만든 카드(JSON):", str(previous),
                 "", f"사용자 수정 요청: {feedback}",
                 "수정 요청을 반영해 전체를 다시 만들어 주세요. 요청과 무관한 부분은 그대로 두세요."]

    client = anthropic.Anthropic()
    resp = client.beta.messages.parse(
        model=cfg["models"]["write"],
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": "\n".join(user)}],
        output_config={"effort": "medium"},
        output_format=CardNews,
        # 안전 분류기가 거절할 때 다른 모델로 자동 재시도
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    log_usage("글쓰기", resp)
    if resp.stop_reason != "end_turn" or resp.parsed_output is None:
        raise RuntimeError(f"카드 문구를 만들지 못했습니다 (stop_reason={resp.stop_reason}). 다시 실행해 주세요.")
    cards = resp.parsed_output.model_dump(exclude_none=True)
    # 인스타 캐러셀 최대 10장
    cards["slides"] = cards["slides"][: min(10, c["max_slides"])]  # 넘친 장은 render 가 사진을 다시 쓰고 알려 줍니다
    return cards
