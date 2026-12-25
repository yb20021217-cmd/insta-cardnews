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
import time
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse

import requests
from PIL import Image, ImageOps

from common import load_config, now_kst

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
WIKIMEDIA = ("wikimedia.org", "wikidata.org")


def _headers(host: str) -> dict:
    """위키미디어는 자동 프로그램에 연락처를 요구합니다. config.yaml 의 contact 를 위키미디어에만 보냅니다."""
    contact = str(load_config().get("contact") or "").strip()
    if contact and any(host == h or host.endswith("." + h) for h in WIKIMEDIA):
        return {"User-Agent": f"photo-license-check/1.0 ({contact})"}
    return HEADERS


MAX_BYTES, MAX_PHOTOS, MAX_LOOK = 25_000_000, 7, 14  # 마지막 장만 표지 사진을 다시 쓰므로 최대 7장
MAX_ENLARGE = 1.8  # 이보다 더 키워야 하는 작은 사진은 흐려 보여 쓰지 않습니다


def _fetch(url: str, limit: int, **post) -> requests.Response:
    """공개된 https 주소만 엽니다 (주소는 웹에서 온 값이라 그대로 믿지 않음)."""
    for _ in range(5):
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname:
            raise ValueError("https 주소가 아님")
        for info in socket.getaddrinfo(u.hostname, 443):
            if not ipaddress.ip_address(info[4][0]).is_global:
                raise ValueError("공개 주소가 아님")
        r = requests.request("POST" if post else "GET", url, headers=_headers(u.hostname), timeout=30, stream=True,
                             allow_redirects=False, **post)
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
    info = next(iter(fetch_json(api)["query"]["pages"].values()))["imageinfo"][0]
    meta = {k: str(v.get("value", "")) for k, v in info.get("extmetadata", {}).items()}
    # 'Public domain' 이라고만 나오면 찍힌 유물 이야기이고 사진에는 다른 조건이 있을 수 있어, 조건 주소가 있을 때만 인정합니다
    return " ".join([meta.get("LicenseUrl", ""), info["url"], meta.get("Restrictions", "")])


def flickr_page(page_url: str) -> str:
    """Flickr 는 화면을 긁지 않고 공식 oEmbed 로 사진 한 장의 조건을 읽습니다."""
    d = fetch_json("https://www.flickr.com/services/oembed/?format=json&url=" + quote(page_url, safe=""))
    return " ".join([str(d.get("license_url", "")), str(d.get("url", ""))])


def _fetch_polite(url: str, limit: int, **post) -> requests.Response:
    """잠시 쉬라는 응답(429 등)이면 알려 준 시간만큼 기다렸다 다시 엽니다. 1분 넘게 기다리라면 포기합니다."""
    for left in (2, 1, 0):
        try:
            return _fetch(url, limit, **post)
        except requests.HTTPError as e:
            if not left or e.response is None or e.response.status_code not in (429, 502, 503):
                raise
            after = e.response.headers.get("retry-after", "")
            wait = int(after) + 1 if after.isdigit() else 6
            if wait > 61:
                raise
            time.sleep(wait)


def fetch_json(url: str, **post) -> dict:
    return json.loads(_fetch_polite(url, 5_000_000, **post).content)


def enlarge(size: tuple[int, int]) -> float:
    """카드(1080×1350)를 꽉 채우려면 몇 배로 키워야 하는지. 1 이하면 줄여서 씁니다."""
    return max(1080 / size[0], 1350 / size[1])


def _license_name(key: str, page: str) -> str:
    m = re.search(r"creativecommons\.org/licenses/by/(\d\.\d)", page) if key == "CC-BY" else None
    return ALLOWED[key][0] + (f" {m.group(1)}" if m else "")


def _open(c: dict, key: str) -> tuple[str | None, dict | None]:
    """조건을 원래 페이지에서 확인하고 사진을 내려받습니다. (쓰지 못하는 이유, 사진)"""
    host = urlparse(c["page_url"]).hostname
    if host == "commons.wikimedia.org":
        page = commons_page(c["page_url"])
    elif host == "www.flickr.com":
        page = flickr_page(c["page_url"])
    else:
        r = _fetch(c["page_url"], 5_000_000)
        page = r.content.decode(r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8", "replace")
    if why := check_page(page, key, c["image_url"]):
        return why, None
    source = c["image_url"]
    if host == "data.si.re.kr":
        from venues import seoul_original
        source = seoul_original(c["page_url"]) or source
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(_fetch_polite(source, MAX_BYTES).content))).convert("RGB")
    if enlarge(im.size) > MAX_ENLARGE:
        return f"사진이 작음 ({im.width}×{im.height})", None
    return None, {"c": c, "im": im, "license": _license_name(key, page), "scale": round(max(1, enlarge(im.size)), 2)}


def collect(candidates: list[dict], out_dir: Path, look) -> dict:
    """{'used': [...], 'needs_permission': [...]} — 확인을 통과한 사진은 out_dir 에 저장합니다.

    look: 내려받은 [(제목, 사진)] 을 직접 보고 {번호: 판단} 을 돌려주는 함수. 실패하면 사진을 쓰지 않습니다.
    """
    ready, held, seen = [], [], set()

    def hold(c, why):
        held.append({"shows": c.get("shows", ""), "page_url": c.get("page_url", ""), "why": why})

    for c in candidates or []:
        key = str(c.get("license") or "").upper().replace(" ", "-")
        subject = str(c.get("subject") or "").lower()
        if c.get("image_url") in seen:
            continue
        seen.add(c.get("image_url"))
        if key not in ALLOWED:
            hold(c, REFUSED.get(key, "이용 조건이 확인되지 않음"))
        elif subject not in SAFE_SUBJECTS:
            hold(c, SUBJECT_REASON.get(subject, "무엇이 찍혔는지 확인되지 않음"))
        elif ALLOWED[key][2] and not str(c.get("credit") or "").strip():
            hold(c, "표시해야 할 출처를 확인하지 못함")
        elif len(ready) < MAX_LOOK:
            try:
                why, item = _open(c, key)
            except Exception as e:  # 주소가 막혔거나 사진이 아님
                why, item = f"열어서 확인하지 못함 ({type(e).__name__})", None
            if item:
                ready.append(item)
            else:
                hold(c, why)

    # 미리 직접 보고 골라 둔 사진(data/venues.json)은 순서대로 쓰고, 처음 보는 사진만 Claude 가 봅니다
    chosen = [r for r in ready if r["c"].get("reviewed")]
    ready = [r for r in ready if not r["c"].get("reviewed")]
    if len(chosen) >= MAX_PHOTOS - 2:
        ready = []
    try:
        seen_by = look([(r["c"].get("shows", ""), r["im"]) for r in ready]) if ready else {}
    except Exception as e:
        print("사진 내용 확인 실패:", type(e).__name__, e)
        seen_by = {}
    good = []
    for n, r in enumerate(ready, start=1):
        v = seen_by.get(n)
        print("사진 심사:", r["c"].get("shows", ""), "->", v and (v.subject, v.fits_place, v.outdated, v.repeat, v.quality, v.shows))
        if v is None:
            hold(r["c"], "사진 내용을 확인하지 못함")
        elif v.subject not in SAFE_SUBJECTS:
            hold(r["c"], SUBJECT_REASON.get(v.subject, "건물이나 공간 사진이 아님"))
        elif not v.fits_place:
            hold(r["c"], "소개하는 장소가 맞는지 분명하지 않음")
        elif v.outdated:
            hold(r["c"], "옛 사진이라 지금 모습과 다를 수 있음")
        elif not v.repeat and v.quality >= 3:
            good.append((r, v))
    # 표지에는 많이 키우지 않아도 되는 선명한 사진을 먼저
    good.sort(key=lambda x: (x[0]["scale"] > 1.4, -x[1].quality, x[0]["scale"]))
    picked = [(r, r["c"]["subject"], r["c"].get("shows", "")) for r in chosen] + [(r, v.subject, v.shows) for r, v in good]
    used = []
    for n, (r, subject, shows) in enumerate(picked[:MAX_PHOTOS], start=1):
        r["im"].thumbnail((2700, 2700))
        out_dir.mkdir(parents=True, exist_ok=True)
        r["im"].save(out_dir / f"photo-{n}.jpg", "JPEG", quality=92)
        used.append({"file": f"photo-{n}.jpg", "license": r["license"], "credit": str(r["c"].get("credit") or "").strip(),
                     "shows": shows, "subject": subject, "scale": r["scale"], "page_url": r["c"]["page_url"],
                     "checked": now_kst().date().isoformat()})
    return {"used": used, "needs_permission": held}


def credit_line(p: dict) -> str:
    return "사진 Photo: " + " / ".join(x for x in (p["credit"], p["license"]) if x)


def assign(cards: dict, photos: dict) -> None:
    """앞 장은 모두 다른 사진, 마지막 장은 표지 사진을 흑백으로. 사용자가 이름을 지정한 장은 그대로 둡니다."""
    by_name = {p["file"]: p for p in photos.get("used", [])}
    slides = [s for s in cards["slides"] if s["type"] != "closing"]
    taken = {s.get("image") for s in cards["slides"]}
    free = [n for n in by_name if n not in taken]
    for s in slides:
        if not s.get("image") and free:
            s["image"] = free.pop(0)
    cover = next((s.get("image") for s in slides if s["type"] == "cover"), None)
    for s in cards["slides"]:
        s.pop("mono", None)
        if s["type"] == "closing" and cover and s.get("image") in (None, "", cover):
            s.update(image=cover, mono=True)
        s.pop("photo_credit", None)
        if s.get("image") in by_name:
            s["photo_credit"] = credit_line(by_name[s["image"]])


def caption_credits(cards: dict, photos: dict) -> str:
    """캡션 끝에 넣는 사진 출처. 공공누리·CC BY 는 출처, 링크, 변경 사실을 밝혀야 합니다."""
    names = {s.get("image") for s in cards["slides"]}
    lines = [f"{credit_line(p)} / {p['page_url']}" for p in photos.get("used", []) if p["file"] in names]
    return "\n".join(lines + ["사진은 카드에 맞게 자르고 글자를 얹었으며 일부는 흑백으로 바꿨습니다. Photos cropped, text added, some in black and white."]) if lines else ""


def own_photos(cards: dict, photos: dict) -> list[str]:
    known = {p["file"] for p in photos.get("used", [])}
    return sorted({s["image"] for s in cards["slides"] if s.get("image") and s["image"] not in known})
