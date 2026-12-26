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


def drafted() -> list[Path]:
    """만든 순서대로 정렬한 초안 폴더 (게시 전·반려 포함)."""
    return sorted(p.parent for p in DRAFTS.glob("*/cards.json"))


def covered_names(limit: int = 80) -> list[str]:
    """이미 게시했거나 초안으로 만든 대상 이름. 승인을 기다리는 사이 같은 소재를 또 고르지 않게 합니다."""
    names = [h.get("name") for h in history()] + [read_json(d / "cards.json", {}).get("name") for d in drafted()]
    return list(dict.fromkeys(n for n in names if n))[-limit:]


def next_category(cfg: dict) -> dict:
    """마지막으로 만든 초안의 다음 차례 분류를 고릅니다 (돌아가며)."""
    cats = cfg["categories"]
    done = drafted()
    last = read_json(done[-1] / "cards.json", {}).get("category_key") if done else None
    last = last or (read_json(DATA / "state.json", {}) or {}).get("last_category")
    keys = [c["key"] for c in cats]
    i = (keys.index(last) + 1) % len(keys) if last in keys else 0
    return cats[i]


def category_after(cfg: dict, key: str) -> dict:
    keys = [c["key"] for c in cfg["categories"]]
    return cfg["categories"][(keys.index(key) + 1) % len(keys)]


def recent_venues(limit: int = 6) -> list[str]:
    """최근 초안에서 소개한 장소 이름. 같은 곳이 연달아 나오지 않게 합니다."""
    out = []
    for d in drafted()[-limit:]:
        venue = ((read_json(d / "gather.json", {}) or {}).get("pick") or {}).get("venue") or {}
        out += venue.get("ko") or [] if isinstance(venue, dict) else []
    return out


def category_by_key(cfg: dict, key: str) -> dict:
    for c in cfg["categories"]:
        if c["key"] == key or c["label"] == key:
            return c
    raise SystemExit(f"config.yaml 에 없는 분류입니다: {key}")


def log_usage(step: str, resp) -> None:
    """단계마다 쓴 토큰을 실행 기록에 남깁니다. 비용을 확인할 때 봅니다."""
    u = getattr(resp, "usage", None)
    n = lambda o, k: getattr(o, k, None) or 0
    print(f"사용량 {step} ({getattr(resp, 'model', '?')}): 입력 {n(u, 'input_tokens')}, "
          f"캐시 저장 {n(u, 'cache_creation_input_tokens')}, 캐시 읽기 {n(u, 'cache_read_input_tokens')}, "
          f"출력 {n(u, 'output_tokens')}, 검색 {n(n(u, 'server_tool_use'), 'web_search_requests')}회")
