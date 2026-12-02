from datetime import date

from datarun import garmin_sync, storage
from tests.conftest import FakeGarmin, garmin_raw


def test_club_session_split_is_one_group(conn):
    raws = [garmin_raw(1, "2026-11-18 19:18:00", 23), garmin_raw(2, "2026-11-18 20:04:00", 8),
            garmin_raw(3, "2026-11-18 20:14:00", 19), garmin_raw(4, "2026-11-18 20:52:00", 4)]
    garmin_sync.sync(conn, FakeGarmin(raws))
    groups = {a.group_id for a in storage.get_activities(conn, date(2026, 11, 18), date(2026, 11, 18))}
    assert len(groups) == 1
    done = storage.get_done_sessions(conn, date(2026, 11, 18), date(2026, 11, 18))
    assert len(done) == 1 and done[0].duration_min == 54


def test_morning_and_evening_runs_stay_separate(conn):
    raws = [garmin_raw(1, "2026-11-20 07:00:00", 40), garmin_raw(2, "2026-11-20 19:00:00", 45)]
    garmin_sync.sync(conn, FakeGarmin(raws))
    assert len(storage.get_done_sessions(conn, date(2026, 11, 20), date(2026, 11, 20))) == 2


def test_sync_twice_no_duplicates(conn):
    raws = [garmin_raw(i, f"2026-11-{10 + i} 19:00:00", 30) for i in range(5)]
    client = FakeGarmin(raws)
    assert garmin_sync.sync(conn, client).new == 5
    r = garmin_sync.sync(conn, client)
    assert r.ok and r.new == 0
    assert len(storage.get_activities(conn, date(2026, 11, 1), date(2026, 11, 30))) == 5


def test_sync_failure_returns_message(conn):
    garmin_sync.sync(conn, FakeGarmin([garmin_raw(1, "2026-11-18 19:00:00", 30)]))
    r = garmin_sync.sync(conn, FakeGarmin([], fail=True))
    assert r.ok is False
    assert r.message.startswith("Synchro Garmin impossible")
    assert len(storage.get_activities(conn, date(2026, 11, 1), date(2026, 11, 30))) == 1


def test_activity_from_garmin_handles_missing_fields():
    a = garmin_sync.activity_from_garmin(garmin_raw(7, "2026-11-18 19:00:00", 30, hr=False))
    assert a.avg_hr is None
    assert a.hr_zone_s == (0, 0, 0, 0, 0)
