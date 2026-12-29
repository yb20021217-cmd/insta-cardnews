"""자료실이 막혔을 때 유료 조사를 낭비하지 않는지 확인합니다 (API 호출 없음): python tests/test_pick.py"""
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import gather  # noqa: E402
import photos  # noqa: E402
import pipeline  # noqa: E402
import venues  # noqa: E402
from common import category_by_key, load_config  # noqa: E402

CFG, DDP, CDG = load_config(), "동대문디자인플라자", "창덕궁"


def run(archive, recent, reply):
    """(조사한 [(분류, 장소들)], 고른 분류 또는 None)"""
    calls = []

    def fake_gather(cfg, cat, topic, places, skip):
        calls.append((cat["key"], [p["ko"][0] for p in places]))
        return {"pick": {"name": reply, "venue": {"ko": [reply]}} if reply else {"name": ""}}

    with tempfile.TemporaryDirectory() as t, patch.object(pipeline, "DRAFTS", Path(t)), \
            patch.object(gather, "gather", fake_gather), patch.object(pipeline, "recent_venues", lambda: recent), \
            patch.object(venues, "archive_open", side_effect=archive), \
            patch.object(photos, "collect", lambda c, d, look: {"used": c, "needs_permission": []}):
        try:
            return calls, pipeline._pick_with_photos(CFG, category_by_key(CFG, "artist"), "", True)[0]["key"]
        except SystemExit:
            return calls, None


# 막힘: 차례가 신진 작가여도 최근에 안 다룬 장소를 '예술 공간'으로 한 번만 조사
assert run([False], [CDG], DDP) == ([("space", [DDP])], "space")
# 막힘 + 소식 없음: 두 번째 유료 조사를 하지 않음
assert run([False], [CDG], "") == ([("space", [DDP])], None)
# 막힘 + 모두 최근에 다룸: 유료 조사 없이 멈춤
assert run([False], [CDG, DDP], DDP) == ([], None)
# 열림: 원래 차례대로 두 번까지
calls, _ = run([True, True], [CDG], "")
assert [c for c, _ in calls] == ["artist", "performance"]
# 첫 조사 뒤에 막힘: 두 번째는 '예술 공간'으로
calls, _ = run([True, False], [CDG], "")
assert [c for c, _ in calls] == ["artist", "space"]
print("통과")
