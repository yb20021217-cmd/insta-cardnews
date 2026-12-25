"""카드뉴스 파이프라인 진입점 (GitHub Actions 와 내 컴퓨터에서 똑같이 씁니다).

  python src/pipeline.py draft   [--category artist|exhibition|contest] [--topic "주제"]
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

from common import (DATA, DRAFTS, category_by_key, history, load_config, next_category,  # noqa: E402
                    now_kst, read_json, write_json)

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


def cmd_draft(a, cfg):
    from gather import gather
    from write import write_cards

    cat = category_by_key(cfg, a.category) if a.category else next_category(cfg)
    draft_id = now_kst().strftime("%Y%m%d-%H%M") + f"-{cat['key']}"
    d = DRAFTS / draft_id
    gathered = gather(cfg, cat, a.topic)
    write_json(d / "gather.json", gathered)
    cards = write_cards(cfg, cat, gathered)
    cards["category_key"] = cat["key"]
    write_json(d / "cards.json", cards)
    n = render(d, cfg)
    write_json(d / "meta.json", {"id": draft_id, "status": "draft", "created": now_kst().isoformat(),
                                 "category": cat["key"], "revisions": 0})
    set_output(draft_id=draft_id, slides=n, title=cards["name"])


def cmd_revise(a, cfg):
    from write import write_cards

    d = DRAFTS / a.id
    meta = read_json(d / "meta.json")
    cat = category_by_key(cfg, meta["category"])
    prev = read_json(d / "cards.json")
    cards = write_cards(cfg, cat, read_json(d / "gather.json"), feedback=a.feedback, previous=prev)
    cards["category_key"] = cat["key"]
    write_json(d / "cards.json", cards)
    n = render(d, cfg)
    meta["revisions"] += 1
    meta.setdefault("feedback", []).append(a.feedback)
    write_json(d / "meta.json", meta)
    set_output(draft_id=a.id, slides=n)


def raw_url(repo: str, sha: str, draft_id: str, name: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{sha}/drafts/{draft_id}/{name}"


def full_caption(cards: dict) -> str:
    tags = " ".join(t if t.startswith("#") else f"#{t}" for t in cards.get("hashtags", [])[:30])
    cap = cards["caption"].strip() + ("\n\n" + tags if tags else "")
    return cap[:2200]


def cmd_issue_body(a, cfg):
    d = DRAFTS / a.id
    cards = read_json(d / "cards.json")
    gathered = read_json(d / "gather.json", {})
    meta = read_json(d / "meta.json")
    owner = a.repo.split("/")[0]
    lines = [f"@{owner} 새 카드뉴스가 준비됐어요. 확인 후 답장해 주세요.", ""]
    if meta.get("revisions"):
        lines += [f"> 수정 {meta['revisions']}회차: {meta['feedback'][-1]}", ""]
    lines += ["### 미리보기"]
    lines += [f'<img src="{raw_url(a.repo, a.sha, a.id, "preview.jpg")}" width="840" alt="카드 미리보기">', ""]
    lines += ["### 캡션", "```", full_caption(cards), "```", ""]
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
    result = IG(cfg).publish_carousel(urls, full_caption(cards))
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
