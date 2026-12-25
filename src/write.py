"""2단계: 카드 문구·캡션 작성 (Claude).

수집 결과(gather.json)에 있는 사실만으로 카드 문구를 씁니다.
피드백(수정 요청)이 있으면 반영해서 다시 씁니다.
"""
from __future__ import annotations

from typing import List, Literal, Optional

import anthropic
from pydantic import BaseModel

from common import now_kst


class InfoItem(BaseModel):
    label: str
    value: str


class Slide(BaseModel):
    type: Literal["cover", "text", "info", "closing"]
    title: str
    tag: Optional[str] = None           # cover: 분류 이름
    kicker: Optional[str] = None        # cover: 제목 위 작은 한 줄
    points: Optional[List[str]] = None  # text: 짧은 줄 목록
    body: Optional[str] = None          # text/closing: 짧은 문단
    image: Optional[str] = None         # 사용자가 올린 사진 파일 이름 (있을 때만)
    image_caption: Optional[str] = None # 사진 아래 한 줄 (작품명, 연도)
    items: Optional[List[InfoItem]] = None  # info: label/value
    action: Optional[str] = None        # closing: 마지막 한 가지 행동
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


SYSTEM = """당신은 예술 소식 인스타그램 계정의 에디터입니다.
톤: {tone}

카드 구성 규칙
- 총 {min_s}~{max_s}장. 첫 장은 type "cover", 마지막 장은 type "closing".
- cover: tag 는 분류 이름("{label}"). kicker 는 제목 위 작은 한 줄(25자 이내)로, 누구에게 필요한 소식인지
  또는 전시·작가·공모전 이름 (예: "졸업 전시를 앞둔 작가에게"). 핵심 숫자(마감일, 상금 등)는 여기에.
  title 은 두 줄 이내의 질문형 문장 또는 인용구. 줄을 나눌 자리에 줄바꿈 하나.
  인용구는 수집 자료에 그대로 있는 말만 쓰고, 없으면 질문형으로 (말을 지어내지 않기).
- text: 장마다 한 가지 이야기. points 만 쓰고 모두 합쳐 3~4줄, 한 줄은 25자 안팎. 길게 쓰지 않기.
- info: 기간·장소·관람료 또는 주최·자격·혜택·접수 기간을 label/value 로 3~5줄 정리. value 는 짧게.
- closing: title 한 줄 정리, body 에 방문/지원 전 확인 안내(두 줄 이내), action 에 독자가 할 한 가지 행동을
  날짜와 함께 (예: "저장해 두고 2월 28일 전에 들러 보세요", "1월 15일 마감 전 지원서를 준비하세요").
  sources 에는 출처 기관/매체 이름만 (URL 아님).
- 장 제목은 {t_max}자 이내, 본문은 {b_max}자 이내. 이모지·느낌표·과장 표현("역대급", "꼭 봐야 할") 쓰지 않기.
- 댓글 키워드 유도, "A vs B" 식 낚시 문구 쓰지 않기.
- image 는 비워 두기. 사용자의 수정 요청에 사진 파일 이름이 나올 때만 그 이름을 넣기.
- 캡션: 첫 줄은 제목, 빈 줄 뒤 3~5문장, 그다음 핵심 정보 줄. 해시태그는 6~10개를 hashtags 에.

사실 규칙 (가장 중요)
- 제공된 수집 자료에 있는 사실만 쓰세요. 날짜·금액·이름은 자료에 적힌 그대로.
- 자료에 없는 내용은 쓰지 말고, 애매한 점은 check_points 에 적으세요.
- 작품 이미지 설명은 자료에 근거가 있을 때만.
"""


def write_cards(cfg: dict, category: dict, gathered: dict, feedback: str | None = None,
                previous: dict | None = None) -> dict:
    c = cfg["cards"]
    system = SYSTEM.format(
        tone=cfg["tone"].strip(), min_s=c["min_slides"], max_s=c["max_slides"],
        t_max=c["title_max_chars"], b_max=c["body_max_chars"], label=category["label"],
    )
    user = [
        f"오늘: {now_kst():%Y-%m-%d}",
        f"분류: {category['label']}",
        "수집 자료(JSON):",
        str(gathered),
    ]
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
    if resp.stop_reason != "end_turn" or resp.parsed_output is None:
        raise RuntimeError(f"카드 문구를 만들지 못했습니다 (stop_reason={resp.stop_reason}). 다시 실행해 주세요.")
    cards = resp.parsed_output.model_dump(exclude_none=True)
    # 인스타 캐러셀 최대 10장
    cards["slides"] = cards["slides"][: min(10, c["max_slides"])]
    return cards
