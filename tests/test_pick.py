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
OPEN = [v["ko"][0] for v in venues.known("space", archive=False)]  # 자료실 없이 쓸 수 있는 모든 장소


def run(archive, recent, reply, start="artist"):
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
            return calls, pipeline._pick_with_photos(CFG, category_by_key(CFG, start), "", True)[0]["key"]
        except SystemExit:
            return calls, None


# 막힘: 차례대로 '작가'를, 해외 미술관까지 넣어 조사
calls, cat = run([False], [CDG], "테이트 모던")
assert cat == "artist" and len(calls) == 1 and {DDP, "테이트 모던"} <= set(calls[0][1])
# 막힘: 쓸 장소가 DDP 한 곳뿐인 공모전은 건너뜀
assert run([False, False], [], "", "contest")[0][0][0] == "exhibition"
# 막힘 + DDP 만 남음: 새 소식 분류는 조사하지 않고 '예술 공간'으로
assert run([False, False], [n for n in OPEN if n != DDP], DDP) == ([("space", [DDP])], "space")
# 막힘 + 모두 최근에 다룸: 유료 조사 없이 멈춤
assert run([False], OPEN, DDP) == ([], None)
# 열림: 원래 차례대로 두 번까지
calls, _ = run([True, True], [CDG], "")
assert [c for c, _ in calls] == ["artist", "performance"]
print("통과")
