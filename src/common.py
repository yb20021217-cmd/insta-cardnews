"""공통 설정·경로·작은 도구들."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "drafts"
DATA = ROOT / "data"
KST = timezone(timedelta(hours=9))


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def now_kst() -> datetime:
    return datetime.now(KST)


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def extract_json(text: str) -> dict:
    """모델 답변에서 JSON 객체 하나를 꺼냅니다 (```json 블록이 있어도 됨)."""
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(raw)


def history() -> list[dict]:
    return read_json(DATA / "history.json", []) or []


def next_category(cfg: dict) -> dict:
    """게시 기록을 보고 다음 차례 분류를 고릅니다 (돌아가며)."""
    cats = cfg["categories"]
    state = read_json(DATA / "state.json", {}) or {}
    last = state.get("last_category")
    keys = [c["key"] for c in cats]
    i = (keys.index(last) + 1) % len(keys) if last in keys else 0
    return cats[i]


def category_by_key(cfg: dict, key: str) -> dict:
    for c in cfg["categories"]:
        if c["key"] == key or c["label"] == key:
            return c
    raise SystemExit(f"config.yaml 에 없는 분류입니다: {key}")
