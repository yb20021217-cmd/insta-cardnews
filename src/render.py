"""카드뉴스 렌더러 — cards.json → 단일 HTML → 헤드리스 크로미움으로 .slide 마다 1080×1350 JPEG 캡처.

디자인 값은 theme.json, 배치는 templates/slides.css 에 있습니다 (디자인 스펙 v3).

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
MAX_BODY_LINES = 4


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


def embed(path: Path, size: tuple[int, int]) -> str:
    """사진을 카드 크기로 맞춰 HTML 안에 넣습니다 (파일 하나만으로 열리도록)."""
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im = ImageOps.fit(im, size, Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=94)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def image_src(name: str | None, asset_dir: Path | None, size, warnings: list[str], idx: int) -> str | None:
    if not name or name == IMAGE_TOKEN:
        return None
    if name.startswith(("https://", "http://")):
        return name
    path = (asset_dir / Path(name).name) if asset_dir else None
    if path and path.is_file():
        return embed(path, size)
    warnings.append(f"{idx}번 장: 사진 파일 {name} 을 찾지 못해 사진 없이 만들었습니다.")
    return None


def bg(src: str) -> str:
    return f'<img class="bg" src="{escape(src)}" alt="">'


def cover_html(sl: dict, src: str | None, category: str) -> str:
    parts = (sl.get("tag") or category, sl.get("kicker"))
    kicker = " · ".join(x.strip() for x in parts if x and x.strip())
    return (f'<section class="slide cover">{bg(src or IMAGE_TOKEN)}<div class="scrim"></div>'
            f'<div class="copy"><p class="kicker">{escape(kicker)}</p>'
            f'<h1>{text(sl["title"])}</h1></div></section>')


def page_html(sl: dict, src: str | None, idx: int, total: int, handle: str) -> str:
    if sl.get("type") == "info":
        rows = "".join(f'<dt>{text(it["label"])}</dt><dd>{text(it["value"])}</dd>' for it in sl.get("items") or [])
        content = f'<dl class="info">{rows}</dl>'
    else:
        paras = list(sl.get("points") or []) + ([sl["body"]] if sl.get("body") else [])
        content = '<div class="lines">' + "".join(f"<p>{text(p)}</p>" for p in paras) + "</div>"
        if sl.get("image_caption"):
            content += f'<p class="credit">{text(sl["image_caption"])}</p>'
        if sl.get("action"):
            content += f'<p class="action">{text(sl["action"])}</p>'
        if sl.get("sources"):
            content += f'<p class="credit">출처 {text(" · ".join(sl["sources"]))}</p>'
    back = bg(src) + '<div class="dim"></div>' if src else ""
    return (f'<section class="slide page">{back}<div class="main"><h2>{text(sl.get("title"))}</h2>'
            f'<div>{content}</div></div><footer class="foot"><span class="no">{idx:02d} / {total:02d}</span>'
            f'<span>{escape(handle)}</span></footer></section>')


def build_html(cards: dict, handle: str, theme: dict, asset_dir: Path | None,
               cover_px: int, body_px: int) -> tuple[str, list[str]]:
    warnings: list[str] = []
    size, s, c, f = tuple(theme["size"]), theme["sizes"], theme["colors"], theme["fonts"]
    total = len(cards["slides"])
    common_bg = theme.get("body_background_image")
    slides = []
    for i, sl in enumerate(cards["slides"], start=1):
        src = image_src(sl.get("image"), asset_dir, size, warnings, i)
        if sl.get("type") == "cover":
            if not src:
                warnings.append("표지 사진이 없어 짙은 단색 배경으로 만들었습니다.")
            slides.append(cover_html(sl, src, cards.get("category", "")))
        else:
            if not src and common_bg:
                src = embed(ROOT / common_bg, size)
            slides.append(page_html(sl, src, i, total, handle))
    root = {
        "f-title": f'"{f["title"]}"', "f-body": f'"{f["body"]}"', "f-latin": f'"{f["latin"]}"',
        "cover-bg": c["cover_bg"], "body-bg": c["body_bg"], "text": c["text"],
        "mx": f'{s["margin_x"]}px', "mb": f'{s["margin_bottom"]}px', "kicker": f'{s["cover_kicker"]}px',
        "cover-title": f"{cover_px}px", "slide-title": f'{s["slide_title"]}px', "body": f"{body_px}px",
        "info-label": f'{s["info_label"]}px', "caption": f'{s["caption"]}px', "footer": f'{s["footer"]}px',
        "dim": theme["image_dim"], "grain": theme["grain_opacity"],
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
    const m = s.querySelector('.main');
    return { title: lines(s.querySelector('h1')), kicker: lines(s.querySelector('.kicker')),
             body: lines(s.querySelector('.lines')), overflow: !!m && m.scrollHeight > m.clientHeight };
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
                if m["title"] > MAX_TITLE_LINES:
                    warnings.append(f"{i}번 장: 표지 제목이 {m['title']}줄입니다 (2줄 이내로 줄여 주세요).")
                if m["kicker"] > 1:
                    warnings.append(f"{i}번 장: 표지 부제가 {m['kicker']}줄입니다 (1줄로 줄여 주세요).")
                if m["body"] > MAX_BODY_LINES:
                    warnings.append(f"{i}번 장: 본문이 {m['body']}줄입니다 (4줄 이내로 줄여 주세요).")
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
