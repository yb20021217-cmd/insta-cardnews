"""사진 고르기: 사용 조건을 코드가 직접 확인한 사진만 카드에 넣습니다.

이 계정은 수익화를 목표로 하고, 사진을 자르고 글자를 얹습니다. 그래서 아래 셋을 모두 허락하는 조건만 씁니다.
  1) 상업적 이용  2) 변경(자르기·글자 얹기)  3) 재배포(SNS 게시)
'무료 다운로드', '보도용', '홍보용'이라는 말만으로는 쓰지 않고, 허락이 필요한 후보로 승인 메일에 적습니다.
공공누리 조건 원문: https://www.kogl.or.kr/info/license.do
"""
from __future__ import annotations

import html
import io
import ipaddress
import json
import re
import socket
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse

import requests
from PIL import Image, ImageOps

from common import now_kst

# key: (표시 이름, 페이지에 실제로 있어야 하는 표시, 출처 표시 의무)
ALLOWED = {
    "KOGL-0": ("공공누리 제0유형", r"공공누리[^<>\"']{0,20}0\s*유형", False),
    "KOGL-1": ("공공누리 제1유형", r"공공누리[^<>\"']{0,20}1\s*유형", True),
    "CC0": ("CC0 1.0", r"creativecommons\.org/publicdomain/zero/", False),
    "PDM": ("퍼블릭 도메인", r"creativecommons\.org/publicdomain/mark/", False),
    "CC-BY": ("CC BY", r"creativecommons\.org/licenses/by/\d", True),
}
REFUSED = {
    "KOGL-2": "공공누리 제2유형: 상업적 이용 금지", "KOGL-3": "공공누리 제3유형: 변경 금지",
    "KOGL-4": "공공누리 제4유형: 상업적 이용·변경 금지",
    "CC-BY-SA": "CC BY-SA: 만든 카드도 같은 조건으로 공개해야 함", "CC-BY-NC": "CC BY-NC: 상업적 이용 금지",
    "CC-BY-ND": "CC BY-ND: 변경 금지", "PRESS": "보도·홍보용: 상업적 이용과 편집 허락 확인 필요",
}
# 같은 페이지에 이 표시가 있으면 어느 조건이 이 사진 것인지 알 수 없어 쓰지 않습니다
CONFLICT = re.compile(r"공공누리[^<>\"']{0,20}[234]\s*유형|creativecommons\.org/licenses/by-(?:nc|nd|sa)", re.I)
# 글만 개방하고 사진은 뺀다는 안내 (정책브리핑 등)
EXCLUDES = re.compile(r"(?:사진|이미지)[^.<>]{0,40}(?:제외|별도[^.<>]{0,12}(?:허락|동의)|제3자)")
# 사진의 조건과 별개로 작품 저작권·초상권·공연 권리가 남는 것
SAFE_SUBJECTS = {"building", "interior", "landscape"}
SUBJECT_REASON = {"artwork": "작품이 찍혀 있어 작가의 저작권 허락이 따로 필요", "person": "사람이 찍혀 있어 초상권 확인 필요",
                  "performance": "공연 장면이라 출연자와 제작사 확인 필요"}
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; photo-license-check/1.0)"}
MIN_SIDE, MAX_BYTES, MAX_PHOTOS = 1080, 25_000_000, 4


def _fetch(url: str, limit: int) -> requests.Response:
    """공개된 https 주소만 엽니다 (주소는 웹에서 온 값이라 그대로 믿지 않음)."""
    for _ in range(5):
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname:
            raise ValueError("https 주소가 아님")
        for info in socket.getaddrinfo(u.hostname, 443):
            if not ipaddress.ip_address(info[4][0]).is_global:
                raise ValueError("공개 주소가 아님")
        r = requests.get(url, headers=HEADERS, timeout=30, stream=True, allow_redirects=False)
        if r.is_redirect:
            url = urljoin(url, r.headers["location"])
            continue
        r.raise_for_status()
        body = b""
        for chunk in r.iter_content(65536):
            body += chunk
            if len(body) > limit:
                raise ValueError("파일이 너무 큼")
        r._content = body
        return r
    raise ValueError("주소 이동이 너무 많음")


def check_page(page: str, license_key: str, image_url: str) -> str | None:
    """페이지 원문으로 조건을 확인합니다. 문제가 있으면 이유를, 없으면 None 을 돌려줍니다."""
    page = html.unescape(page)
    if not re.search(ALLOWED[license_key][1], page, re.I):
        return f"페이지에서 {ALLOWED[license_key][0]} 표시를 찾지 못함"
    if CONFLICT.search(page):
        return "페이지에 다른 이용 조건도 함께 있어 이 사진의 조건이 분명하지 않음"
    if EXCLUDES.search(re.sub(r"<[^>]+>", " ", page)):
        return "페이지에 사진은 별도 허락이 필요하다는 안내가 있음"
    name = unquote(urlparse(image_url).path.rsplit("/", 1)[-1])
    if len(name) < 5 or name not in unquote(page):
        return "이 사진이 해당 페이지에 있는지 확인하지 못함"
    return None


def commons_page(page_url: str) -> str:
    """위키미디어 공용은 페이지 아래 글에도 다른 조건이 적혀 있어, 사진 한 장의 조건만 공식 API 로 읽습니다."""
    title = unquote(urlparse(page_url).path.removeprefix("/wiki/"))
    api = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
           "&iiprop=url%7Cextmetadata&titles=" + quote(title))
    info = next(iter(json.loads(_fetch(api, 5_000_000).content)["query"]["pages"].values()))["imageinfo"][0]
    meta = {k: str(v.get("value", "")) for k, v in info.get("extmetadata", {}).items()}
    url = meta.get("LicenseUrl", "")
    if not url and meta.get("Copyrighted") == "False":
        url = "https://creativecommons.org/publicdomain/mark/1.0/"
    return " ".join([url, info["url"], meta.get("Restrictions", "")])


def collect(candidates: list[dict], out_dir: Path) -> dict:
    """{'used': [...], 'needs_permission': [...]} — 확인을 통과한 사진은 out_dir 에 저장합니다."""
    used, held = [], []
    for c in candidates or []:
        key = str(c.get("license") or "").upper().replace(" ", "-")
        subject = str(c.get("subject") or "").lower()
        why = None
        if key not in ALLOWED:
            why = REFUSED.get(key, "이용 조건이 확인되지 않음")
        elif subject not in SAFE_SUBJECTS:
            why = SUBJECT_REASON.get(subject, "무엇이 찍혔는지 확인되지 않음")
        elif ALLOWED[key][2] and not str(c.get("credit") or "").strip():
            why = "표시해야 할 출처를 확인하지 못함"
        elif len(used) >= MAX_PHOTOS:
            continue
        else:
            try:
                if urlparse(c["page_url"]).hostname == "commons.wikimedia.org":
                    page = commons_page(c["page_url"])
                else:
                    r = _fetch(c["page_url"], 5_000_000)
                    page = r.content.decode(r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8", "replace")
                why = check_page(page, key, c["image_url"])
                if not why:
                    im = ImageOps.exif_transpose(Image.open(io.BytesIO(_fetch(c["image_url"], MAX_BYTES).content))).convert("RGB")
                    if min(im.size) < MIN_SIDE:
                        why = f"사진이 작음 ({im.width}×{im.height})"
                    else:
                        im.thumbnail((2700, 2700))
                        name = f"photo-{len(used) + 1}.jpg"
                        out_dir.mkdir(parents=True, exist_ok=True)
                        im.save(out_dir / name, "JPEG", quality=92)
                        used.append({"file": name, "license": ALLOWED[key][0], "credit": str(c.get("credit") or "").strip(),
                                     "shows": c.get("shows", ""), "page_url": c["page_url"],
                                     "checked": now_kst().date().isoformat()})
            except Exception as e:  # 주소가 막혔거나 사진이 아님
                why = f"열어서 확인하지 못함 ({type(e).__name__})"
        if why:
            held.append({"shows": c.get("shows", ""), "page_url": c.get("page_url", ""), "why": why})
    return {"used": used, "needs_permission": held}


def credit_line(p: dict) -> str:
    return "사진 Photo: " + " / ".join(x for x in (p["credit"], p["license"]) if x)


def assign(cards: dict, photos: dict) -> None:
    """확인된 사진을 표지부터 차례로 넣고 출처를 붙입니다. 사용자가 이름을 지정한 장은 그대로 둡니다."""
    by_name = {p["file"]: p for p in photos.get("used", [])}
    slides = [s for s in cards["slides"] if s["type"] in ("cover", "text")]
    taken = {s.get("image") for s in cards["slides"]}
    free = [n for n in by_name if n not in taken]
    for s in slides:
        if not s.get("image") and free:
            s["image"] = free.pop(0)
    for s in cards["slides"]:
        s.pop("photo_credit", None)
        if s.get("image") in by_name:
            s["photo_credit"] = credit_line(by_name[s["image"]])


def caption_credits(cards: dict, photos: dict) -> str:
    """캡션 끝에 넣는 사진 출처. 공공누리·CC BY 는 출처, 링크, 변경 사실을 밝혀야 합니다."""
    names = {s.get("image") for s in cards["slides"]}
    lines = [f"{credit_line(p)} / {p['page_url']}" for p in photos.get("used", []) if p["file"] in names]
    return "\n".join(lines + ["사진은 카드에 맞게 자르고 글자를 얹었습니다. Photos cropped, text added."]) if lines else ""


def own_photos(cards: dict, photos: dict) -> list[str]:
    known = {p["file"] for p in photos.get("used", [])}
    return sorted({s["image"] for s in cards["slides"] if s.get("image") and s["image"] not in known})
