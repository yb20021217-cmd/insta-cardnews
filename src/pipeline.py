"""카드뉴스 파이프라인 진입점 (GitHub Actions 와 내 컴퓨터에서 똑같이 씁니다).

  python src/pipeline.py draft   [--category exhibition|space|artist|performance|stay|contest] [--topic "주제"]
  python src/pipeline.py revise  --id <draft-id> --feedback "고칠 내용"
  python src/pipeline.py issue-body --id <draft-id> --repo owner/name --sha <commit>
  python src/pipeline.py publish --id <draft-id> --repo owner/name --sha <commit>
  python src/pipeline.py render-only --id <draft-id>      # theme.json 만 바꾸고 다시 그릴 때
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (DATA, DRAFTS, category_after, category_by_key, history, load_config, next_category,  # noqa: E402
                    now_kst, read_json, recent_venues, write_json)

APPROVE_HELP = """### 어떻게 답하면 되나요?
이 메일에 **답장**하거나 아래에 댓글을 달면 됩니다. 첫 줄만 봅니다.

| 답장 첫 줄 | 하는 일 |
|---|---|
| `승인` | 지금 바로 인스타그램에 게시 |
| `수정: 고칠 내용` | 반영해서 다시 만들고 새 미리보기를 보내 드림 |
| `반려` | 게시하지 않고 이 요청을 닫음 |
"""


def set_output(**kv):
    path = os.environ.get("GITHUB_OUTPUT")
    for k, v in kv.items():
        print(f"{k}={v}")
        if path:
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{k}={v}\n")


def render(draft_dir: Path, cfg: dict):
    from render import render_cards, save

    cards = read_json(draft_dir / "cards.json")
    r = render_cards(cards, cfg["account"]["handle"], asset_dir=draft_dir)
    save(r, draft_dir)  # cards.html, 01.jpg ..., preview.jpg
    write_json(draft_dir / "render.json", {"warnings": r.warnings})
    return len(r.images)


NEED_PHOTOS = 4  # 앞 장마다 다른 사진 + 마지막 장(표지의 흑백) = 최소 5장 (venues.ENOUGH 와 같게)


def _pick_with_photos(cfg, cat, topic, switch):
    """사진이 충분한 주제를 고릅니다. 모자라면 한 번만 다른 주제로 다시 찾고, 그래도 없으면 글을 쓰지 않고 멈춥니다."""
    import photos
    import venues
    from gather import gather

    skip, tried = [], []
    for _ in range(1 if topic else 2):
        archive = bool(topic) or venues.archive_open()
        if switch and not archive:  # 몇 곳 안 되는 장소에서 새 소식을 찾으면 조사비만 나가므로, 장소 자체를 소개하는 분류로 갑니다
            cat = category_by_key(cfg, "space")
        draft_id = now_kst().strftime("%Y%m%d-%H%M") + f"-{cat['key']}"
        d = DRAFTS / draft_id
        places = []
        if not topic:
            for _ in cfg["categories"] if switch else [cat]:  # 쓸 장소가 없는 분류는 조사하지 않고 넘깁니다
                places = venues.known(cat["key"], recent_venues(), archive)
                if places or not switch:
                    break
                cat = category_after(cfg, cat["key"])
            if not places:
                tried.append(f"{cat['label']} (지금 사진을 받을 수 있는 장소 없음)")
                break
            draft_id = now_kst().strftime("%Y%m%d-%H%M") + f"-{cat['key']}"
            d = DRAFTS / draft_id
        gathered = gather(cfg, cat, topic, places, skip)
        pick = gathered.get("pick") or {}
        if pick.get("name"):
            place = venues.complete(pick.get("venue"))
            pick["venue"] = {k: v for k, v in (place or {}).items() if k in ("ko", "en")}
            extra, notes = venues.find(place)  # 장소 사진 후보
            found = photos.collect(extra + (gathered.pop("images", None) or []), d,  # 조건과 내용을 확인한 사진만 저장
                                   lambda items: venues.look(items, cfg, pick["name"], pick.get("place", "")))
            found["notes"] = notes
            if len(found["used"]) >= (1 if topic else NEED_PHOTOS):
                return cat, draft_id, d, gathered, found
            for p in found["used"]:  # 방금 저장한 사진만 지웁니다
                (d / p["file"]).unlink()
            if d.exists() and not any(d.iterdir()):
                d.rmdir()
            skip.append(pick["name"])
            tried.append(f"{pick['name']} (쓸 수 있는 사진 {len(found['used'])}장{', ' + ', '.join(notes) if notes else ''})")
        else:
            tried.append(f"{cat['label']} (맞는 소식 없음)")
        print("초안을 만들지 못한 주제:", tried[-1])
        if not archive:  # 남은 장소가 거의 없어 다시 조사해도 비용만 나갑니다
            break
        if switch:
            cat = category_after(cfg, cat["key"])
    raise SystemExit("사진이 충분한 주제를 찾지 못해 초안을 만들지 않았습니다: " + " / ".join(tried))


def cmd_draft(a, cfg):
    import photos
    from write import write_cards

    cat = category_by_key(cfg, a.category) if a.category else next_category(cfg)
    cat, draft_id, d, gathered, found = _pick_with_photos(cfg, cat, a.topic, switch=not a.category)
    write_json(d / "gather.json", gathered)
    write_json(d / "photos.json", found)
    cards = write_cards(cfg, cat, gathered, photos=[p["shows"] for p in found["used"]])
    cards["category_key"] = cat["key"]
    photos.assign(cards, found)
    write_json(d / "cards.json", cards)
    n = render(d, cfg)
    write_json(d / "meta.json", {"id": draft_id, "status": "draft", "created": now_kst().isoformat(),
                                 "category": cat["key"], "revisions": 0})
    set_output(draft_id=draft_id, slides=n, title=cards["name"])


def cmd_revise(a, cfg):
    import photos
    from write import write_cards

    d = DRAFTS / a.id
    meta = read_json(d / "meta.json")
    cat = category_by_key(cfg, meta["category"])
    prev = read_json(d / "cards.json")
    cards = write_cards(cfg, cat, read_json(d / "gather.json"), feedback=a.feedback, previous=prev,
                        photos=[p["shows"] for p in read_json(d / "photos.json", {}).get("used", [])])
    cards["category_key"] = cat["key"]
    photos.assign(cards, read_json(d / "photos.json", {}))
    write_json(d / "cards.json", cards)
    n = render(d, cfg)
    meta["revisions"] += 1
    meta.setdefault("feedback", []).append(a.feedback)
    write_json(d / "meta.json", meta)
    set_output(draft_id=a.id, slides=n)


def raw_url(repo: str, sha: str, draft_id: str, name: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{sha}/drafts/{draft_id}/{name}"


def full_caption(cards: dict, found: dict | None = None) -> str:
    from photos import caption_credits

    tags = " ".join(t if t.startswith("#") else f"#{t}" for t in cards.get("hashtags", [])[:30])
    tail = "\n\n".join(x for x in (caption_credits(cards, found or {}), tags) if x)
    body = cards["caption"].strip()[: 2200 - len(tail) - 2]  # 길면 본문을 줄이고 출처는 남김
    return body + ("\n\n" + tail if tail else "")


def photo_lines(cards: dict, found: dict) -> list[str]:
    from photos import own_photos

    lines = ["### 사진 사용 조건"]
    for p in found.get("used", []):
        lines.append(f"- [ ] `{p['file']}` {p['shows']}: **{p['license']}**, 출처 {p['credit'] or '표시 의무 없음'} "
                     f"([조건 확인한 페이지]({p['page_url']}), {p['checked']})")
        if p.get("subject") == "interior":
            lines.append("  - 실내 사진입니다. 그 시설이 사진의 상업적 이용을 제한하는지 확인해 주세요.")
        if p.get("scale", 1) > 1.4:
            lines.append(f"  - 원본이 작아 {p['scale']}배로 키웠습니다. 흐려 보이지 않는지 봐 주세요.")
    for name in own_photos(cards, found):
        lines.append(f"- [ ] `{name}`: 직접 올린 사진입니다. **상업적 이용과 편집을 허락받았는지** 확인해 주세요.")
    if len(lines) == 1:
        lines.append("- 조건이 확인된 사진이 없어 사진 없이 만들었습니다.")
    lines += [f"- {n}" for n in found.get("notes", [])]
    if found.get("needs_permission"):
        lines += ["", "쓰지 않은 후보와 이유 (허락을 받으면 쓸 수 있는 것도 있음)"]
        lines += [f"- [{p['shows'] or '사진'}]({p['page_url']}): {p['why']}" for p in found["needs_permission"][:8]]
    return lines + [""]


def cmd_issue_body(a, cfg):
    d = DRAFTS / a.id
    cards = read_json(d / "cards.json")
    gathered = read_json(d / "gather.json", {})
    meta = read_json(d / "meta.json")
    found = read_json(d / "photos.json", {})
    owner = a.repo.split("/")[0]
    lines = [f"@{owner} 새 카드뉴스가 준비됐어요. 확인 후 답장해 주세요.", ""]
    if meta.get("revisions"):
        lines += [f"> 수정 {meta['revisions']}회차: {meta['feedback'][-1]}", ""]
    lines += ["### 미리보기"]
    lines += [f'<img src="{raw_url(a.repo, a.sha, a.id, "preview.jpg")}" width="840" alt="카드 미리보기">', ""]
    lines += ["### 캡션", "```", full_caption(cards, found), "```", ""]
    lines += photo_lines(cards, found)
    checks = (read_json(d / "render.json", {}) or {}).get("warnings", []) + list(cards.get("check_points", [])) + list(gathered.get("unverified", []))
    if checks:
        lines += ["### 게시 전에 확인해 주세요"] + [f"- [ ] {c}" for c in checks] + [""]
    lines += ["### 출처"] + [f"- [{s['title']}]({s['url']})" for s in cards.get("sources", [])]
    if gathered.get("notes"):
        lines += ["", "<sub>수집 메모: " + " / ".join(gathered["notes"]) + "</sub>"]
    lines += ["", f"<sub>수집: {gathered.get('gathered_by', '?')} · 작성: {cfg['models']['write']}</sub>", ""]
    lines += [APPROVE_HELP, f"<!-- draft-id: {a.id} -->"]
    out = d / "issue.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)


def cmd_publish(a, cfg):
    from publish import IG

    d = DRAFTS / a.id
    meta = read_json(d / "meta.json")
    if meta.get("status") == "published":
        raise SystemExit("이미 게시된 초안입니다. 두 번 게시하지 않습니다.")
    cards = read_json(d / "cards.json")
    imgs = sorted(p.name for p in d.glob("[0-9][0-9].jpg"))
    urls = [raw_url(a.repo, a.sha, a.id, n) for n in imgs]
    result = IG(cfg).publish_carousel(urls, full_caption(cards, read_json(d / "photos.json", {})))
    meta.update(status="published", published=now_kst().isoformat(), **result)
    write_json(d / "meta.json", meta)
    h = history()
    h.append({"id": a.id, "name": cards.get("name"), "category": meta["category"],
              "permalink": result.get("permalink"), "date": now_kst().date().isoformat()})
    write_json(DATA / "history.json", h)
    state = read_json(DATA / "state.json", {}) or {}
    state["last_category"] = meta["category"]
    write_json(DATA / "state.json", state)
    set_output(permalink=result.get("permalink", ""))


def cmd_render_only(a, cfg):
    print(render(DRAFTS / a.id, cfg), "장 다시 그림")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("draft"); p.add_argument("--category"); p.add_argument("--topic")
    p = sub.add_parser("revise"); p.add_argument("--id", required=True); p.add_argument("--feedback", required=True)
    for name in ("issue-body", "publish"):
        p = sub.add_parser(name); p.add_argument("--id", required=True)
        p.add_argument("--repo", required=True); p.add_argument("--sha", required=True)
    p = sub.add_parser("render-only"); p.add_argument("--id", required=True)
    a = ap.parse_args()
    cfg = load_config()
    {"draft": cmd_draft, "revise": cmd_revise, "issue-body": cmd_issue_body,
     "publish": cmd_publish, "render-only": cmd_render_only}[a.cmd](a, cfg)


if __name__ == "__main__":
    main()
