"""카드뉴스 렌더러 — cards.json → 단일 HTML → 헤드리스 크로미움으로 .slide 마다 1080×1350 JPEG 캡처.

디자인 값은 theme.json, 배치는 templates/slides.css 에 있습니다 (매거진 디자인, 한영 병기).

사용법:
    python src/render.py drafts/<id>/cards.json --preview  # 저해상도 미리보기 한 장만
    python src/render.py drafts/<id>/cards.json            # cards.html + 게시용 JPEG (01.jpg ...)

내 컴퓨터에 설치된 크롬으로 캡처하려면 환경 변수 CARDNEWS_BROWSER=chrome (또는 msedge).
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
IMAGE_TOKEN = "{{IMAGE_URL}}"
MAX_TITLE_LINES = 2
MAX_BODY_LINES = 3
MAX_EN_LINES = 3
# 사진이 한 장뿐이어도 장마다 다르게 보이도록 잘라 쓰는 위치 (확대, 가로, 세로)
CROPS = [(1.35, 0.35, 0.3), (1.6, 0.7, 0.35), (1.45, 0.5, 0.65), (1.7, 0.3, 0.55)]


@dataclass
class Rendered:
    html: str
    images: list[Image.Image]
    jpegs: list[bytes]
    warnings: list[str] = field(default_factory=list)  # 승인 메일의 "게시 전에 확인" 에 들어감


def load_theme() -> dict:
    return json.loads((ROOT / "theme.json").read_text(encoding="utf-8"))


# ── HTML 만들기 ─────────────────────────────────────────────
def text(s: str | None) -> str:
    return escape((s or "").strip()).replace("\n", "<br>")


def embed(path: Path, size: tuple[int, int], crop: tuple[float, float, float] = (1, 0.5, 0.5),
          mono: bool = False) -> str:
    """사진을 카드 크기로 맞춰 HTML 안에 넣습니다 (파일 하나만으로 열리도록)."""
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    zoom, cx, cy = crop
    zoom = min(zoom, max(1, 2.2 / max(size[0] / im.width, size[1] / im.height)))  # 작은 사진은 덜 확대
    if zoom > 1:
        w, h = im.width / zoom, im.height / zoom
        x, y = (im.width - w) * cx, (im.height - h) * cy
        im = im.crop((round(x), round(y), round(x + w), round(y + h)))
    im = ImageOps.fit(im, size, Image.LANCZOS)
    if mono:
        im = ImageOps.grayscale(im).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=94)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def image_src(name: str | None, asset_dir: Path | None, size, warnings: list[str], idx: int,
              crop: tuple[float, float, float] = (1, 0.5, 0.5), mono: bool = False) -> str | None:
    if not name or name == IMAGE_TOKEN:
        return None
    if name.startswith(("https://", "http://")):
        return name
    path = (asset_dir / Path(name).name) if asset_dir else None
    if path and path.is_file():
        return embed(path, size, crop, mono)
    warnings.append(f"{idx}번 장: 사진 파일 {name} 을 찾지 못해 사진 없이 만들었습니다.")
    return None


def para(cls: str, s: str | None, tag: str = "p") -> str:
    return f'<{tag} class="{cls}">{text(s)}</{tag}>' if s and s.strip() else ""


def slide_html(sl: dict, src: str | None, dim: float, idx: int, total: int, handle: str, category: str) -> str:
    kind = sl.get("type")
    if kind == "cover":
        en = f'<span>{text(sl["tag_en"])}</span>' if sl.get("tag_en") else ""
        body = (f'<p class="tag">{text(sl.get("tag") or category)}{en}</p>'
                f'<h1>{text(sl["title"])}</h1>{para("h1-en", sl.get("title_en"))}{para("credit", sl.get("photo_credit"))}')
    else:
        body = f'<h2>{text(sl.get("title"))}</h2>{para("h2-en", sl.get("title_en"))}'
        if kind == "info":
            rows = "".join(
                f'<div><dt>{text(it["label"])} {text(it.get("label_en"))}</dt><dd>{text(it["value"])}'
                + (f'<span>{text(it["value_en"])}</span>' if it.get("value_en") else "") + "</dd></div>"
                for it in sl.get("items") or [])
            body += f'<dl class="facts">{rows}</dl>'
        else:
            body += para("ko", sl.get("body")) + para("en", sl.get("body_en"))
        body += para("credit", " · ".join(x for x in (sl.get("image_caption"), sl.get("photo_credit")) if x))
        if sl.get("sources"):
            body += para("credit", "출처 Source: " + " · ".join(sl["sources"]))
    dimmer = f'<div class="dim" style="opacity:{dim}"></div>' if src and dim else ""
    return (f'<section class="slide {escape(kind or "text")}">{bg(src or IMAGE_TOKEN)}{dimmer}<div class="scrim"></div>'
            f'<div class="copy">{body}</div><footer class="foot"><span>{escape(handle)}</span>'
            f'<span class="no">{idx} / {total}</span></footer></section>')


def bg(src: str) -> str:
    return f'<img class="bg" src="{escape(src)}" alt="">'


def build_html(cards: dict, handle: str, theme: dict, asset_dir: Path | None,
               cover_px: int, body_px: int) -> tuple[str, list[str]]:
    warnings: list[str] = []
    size, s, c, f = tuple(theme["size"]), theme["sizes"], theme["colors"], theme["fonts"]
    total = len(cards["slides"])
    dims = theme["image_dim"]
    has_cover = any(sl.get("image") for sl in cards["slides"] if sl.get("type") == "cover")
    pool = list(dict.fromkeys(sl["image"] for sl in cards["slides"] if sl.get("image"))) if has_cover else []
    reused = 0
    slides = []
    for i, sl in enumerate(cards["slides"], start=1):
        src, dim = image_src(sl.get("image"), asset_dir, size, warnings, i, mono=bool(sl.get("mono"))), dims["own"]
        if sl.get("type") == "cover":
            if not src:
                warnings.append("표지 사진이 없어 짙은 단색 배경으로 만들었습니다.")
        elif not src and pool:  # 사진이 없는 장은 이 카드의 사진을 번갈아, 다른 부분을 잘라 씁니다
            src, dim = image_src(pool[reused % len(pool)], asset_dir, size, [], i, CROPS[i % len(CROPS)]), dims["reused"]
            reused += 1
        if src and sl.get("type") in ("text", "closing"):  # 밝은 사진에서도 글이 읽히도록
            dim = max(dim, dims["text"])
        if sl.get("type") == "info":
            dim = max(dim, dims["info"])
        slides.append(slide_html(sl, src, dim, i, total, handle, cards.get("category", "")))
    if reused:
        warnings.append(f"쓸 수 있는 사진이 모자라 {reused}장은 앞에 나온 사진의 다른 부분을 썼습니다.")
    root = {
        "f-title": f'"{f["title"]}"', "f-body": f'"{f["body"]}"', "f-latin": f'"{f["latin"]}"',
        "bg": c["bg"], "text": c["text"], "mx": f'{s["margin_x"]}px', "tag": f'{s["cover_tag"]}px',
        "cover-title": f"{cover_px}px", "cover-en": f'{s["cover_en"]}px',
        "slide-title": f'{s["slide_title"]}px', "slide-title-en": f'{s["slide_title_en"]}px',
        "body": f"{body_px}px", "body-en": f'{s["body_en"]}px', "info-label": f'{s["info_label"]}px',
        "caption": f'{s["caption"]}px', "footer": f'{s["footer"]}px',
    }
    css = ":root { " + " ".join(f"--{k}: {v};" for k, v in root.items()) + " }\n"
    css += (ROOT / "templates" / "slides.css").read_text(encoding="utf-8")
    links = "\n".join(f'<link rel="stylesheet" href="{escape(u)}">' for u in theme["font_css"])
    html = (f'<!DOCTYPE html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=1080">\n<title>{escape(cards.get("name") or "카드뉴스")}</title>\n'
            f'{links}\n<style>\n{css}</style>\n</head>\n<body>\n' + "\n".join(slides) + "\n</body>\n</html>\n")
    return html, warnings


# ── 캡처 ───────────────────────────────────────────────────
# 서체가 정말 내려받아졌는지, 사진이 열렸는지 확인 (조용히 다른 글꼴로 찍히는 일 방지)
WAIT_ASSETS = """async (families) => {
  await document.fonts.ready;
  const name = f => f.family.replace(/["']/g, '');
  const faces = [...document.fonts];
  const fonts = families.filter(x => !faces.some(f => name(f) === x && f.status === 'loaded')
                                  || faces.some(f => name(f) === x && f.status === 'error'));
  const images = [];
  for (const i of document.querySelectorAll('img.bg')) {
    if (i.getAttribute('src').startsWith('{{')) continue;
    try { await i.decode(); } catch { images.push(i.src.slice(0, 120)); }
  }
  return { fonts, images };
}"""

MEASURE = """() => {
  const lines = el => el ? Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)) : 0;
  return [...document.querySelectorAll('.slide')].map(s => {
    const top = s.getBoundingClientRect().top, copy = s.querySelector('.copy');
    return { title: lines(s.querySelector('h1, h2')), titleEn: lines(s.querySelector('.h1-en, .h2-en')),
             tag: lines(s.querySelector('.tag')), body: lines(s.querySelector('.ko')), en: lines(s.querySelector('.en')),
             overflow: copy.getBoundingClientRect().top - top < 150 || copy.scrollWidth > copy.clientWidth };
  });
}"""


def _load(page, html: str, theme: dict) -> None:
    for _ in range(3):  # 폰트 CDN 이 잠깐 실패할 때 대비
        page.set_content(html, wait_until="load", timeout=60_000)
        failed = page.evaluate(WAIT_ASSETS, list(theme["fonts"].values()))
        if not failed["fonts"] and not failed["images"]:
            return
        page.wait_for_timeout(2000)
    raise RuntimeError(f"서체나 이미지를 불러오지 못해 캡처를 멈췄습니다: {failed}")


def _fit(page, var: str, hi: int, lo: int, ok) -> int:
    """조건에 맞을 때까지 글자 크기를 스펙 범위 안에서만 줄입니다."""
    for px in range(hi, lo - 1, -2):
        page.evaluate("([k, v]) => document.documentElement.style.setProperty(k, v)", [var, f"{px}px"])
        if all(ok(m) for m in page.evaluate(MEASURE)):
            return px
    return lo


def render_cards(cards: dict, handle: str, theme: dict | None = None, asset_dir: Path | None = None) -> Rendered:
    """asset_dir: 카드에 넣을 사진(cards.json 의 image 이름)이 들어 있는 폴더."""
    from playwright.sync_api import sync_playwright

    theme = theme or load_theme()
    W, H = theme["size"]
    s = theme["sizes"]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=os.environ.get("CARDNEWS_BROWSER") or None,
                                    args=["--font-render-hinting=none", "--force-color-profile=srgb"])
        try:
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            html, _ = build_html(cards, handle, theme, asset_dir, s["cover_title_max"], s["body_max"])
            _load(page, html, theme)
            cover_px = _fit(page, "--cover-title", s["cover_title_max"], s["cover_title_min"],
                            lambda m: m["title"] <= MAX_TITLE_LINES)
            # 본문 크기는 모든 장이 같도록 한 번에 정합니다
            body_px = _fit(page, "--body", s["body_max"], s["body_min"],
                           lambda m: m["body"] <= MAX_BODY_LINES and not m["overflow"])
            html, warnings = build_html(cards, handle, theme, asset_dir, cover_px, body_px)
            _load(page, html, theme)
            for i, m in enumerate(page.evaluate(MEASURE), start=1):
                for key, name, limit in (("title", "제목", MAX_TITLE_LINES), ("titleEn", "영어 제목", 2), ("tag", "분류 줄", 1),
                                         ("body", "본문", MAX_BODY_LINES), ("en", "영어 본문", MAX_EN_LINES)):
                    if m[key] > limit:
                        warnings.append(f"{i}번 장: {name}이 {m[key]}줄입니다 ({limit}줄 이내로 줄여 주세요).".replace("분류 줄이", "분류 이름이"))
                if m["overflow"]:
                    warnings.append(f"{i}번 장: 내용이 많아 글자가 겹치거나 잘릴 수 있습니다.")
            slides = page.locator(".slide")
            jpegs = [slides.nth(i).screenshot(type="jpeg", quality=92) for i in range(slides.count())]
        finally:
            browser.close()
    images = [Image.open(io.BytesIO(b)).convert("RGB") for b in jpegs]
    for i, im in enumerate(images, start=1):
        if im.size != (W, H):
            raise RuntimeError(f"{i}번 장 크기가 {im.size} 입니다 ({W}×{H} 이어야 함).")
    return Rendered(html, images, jpegs, warnings)


def contact_sheet(images: list[Image.Image], thumb_w: int = 440, cols: int = 3) -> Image.Image:
    """저해상도 미리보기 — 여러 장을 작게 한 장에 모읍니다."""
    th = round(thumb_w * images[0].height / images[0].width)
    gap = 16
    cols = min(cols, len(images))
    rows = (len(images) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * gap, rows * th + (rows + 1) * gap), "#D8D6D2")
    for i, im in enumerate(images):
        r, k = divmod(i, cols)
        sheet.paste(im.resize((thumb_w, th), Image.LANCZOS), (gap + k * (thumb_w + gap), gap + r * (th + gap)))
    return sheet


def save(r: Rendered, out_dir: Path, preview_only: bool = False) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    contact_sheet(r.images).save(out_dir / "preview.jpg", quality=75, optimize=True)
    if preview_only:
        return
    (out_dir / "cards.html").write_text(r.html, encoding="utf-8")
    for old in out_dir.glob("[0-9][0-9].jpg"):
        old.unlink()
    for i, b in enumerate(r.jpegs, start=1):
        (out_dir / f"{i:02d}.jpg").write_bytes(b)  # 인스타 API는 JPEG만


def main():
    import yaml

    ap = argparse.ArgumentParser()
    ap.add_argument("cards_json")
    ap.add_argument("--handle", default=None)
    ap.add_argument("--preview", action="store_true", help="저해상도 미리보기 한 장만 만들기")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    p = Path(a.cards_json)
    cards = json.loads(p.read_text(encoding="utf-8"))
    r = render_cards(cards, a.handle or cfg["account"]["handle"], asset_dir=p.parent)
    out_dir = Path(a.out) if a.out else p.parent
    save(r, out_dir, a.preview)
    for w in r.warnings:
        print("확인:", w)
    print(out_dir / "preview.jpg")


if __name__ == "__main__":
    main()
