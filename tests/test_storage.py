from datetime import date, datetime

from datarun import storage
from datarun.models import CheckIn, PlanChange, PlannedSession
from tests.conftest import make_activity


def test_upsert_is_idempotent(conn):
    acts = [make_activity(i, f"2026-11-1{i} 19:00:00", 30) for i in (1, 2, 3)]
    assert storage.upsert_activities(conn, acts) == 3
    assert storage.upsert_activities(conn, acts) == 0
    assert len(storage.get_activities(conn, date(2026, 11, 1), date(2026, 11, 30))) == 3


def test_done_session_aggregates_group(conn):
    acts = [
        make_activity(10, "2026-11-18 19:18:00", 23, group_id=1),
        make_activity(11, "2026-11-18 20:04:00", 8, group_id=1),
        make_activity(12, "2026-11-18 20:14:00", 4, group_id=1),
    ]
    storage.upsert_activities(conn, acts)
    done = storage.get_done_sessions(conn, date(2026, 11, 18), date(2026, 11, 18))
    assert len(done) == 1
    assert done[0].duration_min == 35
    assert len(done[0].activity_ids) == 3
    assert done[0].sport == "course"


def test_planned_roundtrip_and_update(conn):
    s = PlannedSession(None, date(2026, 12, 7), 1, "base", "club", "Club : muscu + footing", 60, 0, "modere",
                       source="club")
    (sid,) = storage.insert_planned(conn, [s])
    got = storage.get_planned(conn, date(2026, 12, 7), date(2026, 12, 7))
    assert got[0].title == "Club : muscu + footing" and got[0].id == sid
    got[0].status = "faite"
    storage.update_planned(conn, got[0])
    assert storage.get_planned_by_id(conn, sid).status == "faite"


def test_checkin_one_per_day(conn):
    storage.save_checkin(conn, CheckIn(date(2026, 12, 7), fatigue=2))
    storage.save_checkin(conn, CheckIn(date(2026, 12, 7), fatigue=4))
    got = storage.get_checkins(conn, date(2026, 12, 7), date(2026, 12, 7))
    assert len(got) == 1 and got[0].fatigue == 4


def test_change_log_roundtrip(conn):
    ch = PlanChange("coach", "test", 5, {"duration_min": 60}, {"duration_min": 45}, forced=True)
    storage.log_change(conn, ch)
    got = storage.get_changes(conn, datetime(2000, 1, 1))
    assert got[-1].before == {"duration_min": 60}
    assert got[-1].after == {"duration_min": 45}
    assert got[-1].forced is True and got[-1].author == "coach"
