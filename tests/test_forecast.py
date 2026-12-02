from datetime import date, datetime, timedelta

import pytest

from datarun import forecast as f, plan_engine as pe, storage
from tests.conftest import make_activity

T = date(2026, 12, 2)


def run(conn, id, days_ago, km, dplus, minutes):
    start = datetime.combine(T - timedelta(days=days_ago), datetime.min.time()).replace(hour=8)
    storage.upsert_activities(conn, [make_activity(id, start, minutes, dplus=dplus, distance_km=km)])


def test_nothing_without_a_long_enough_run(conn):
    assert f.forecast(conn, T) is None
    run(conn, 1, 10, 8, 50, 40)
    assert f.forecast(conn, T) is None


def test_extrapolates_a_single_run(conn):
    run(conn, 1, 100, 40, 1750, 400)          # 57,5 km-effort : la moitié de la course
    x = f.forecast(conn, T)
    assert x.today_min == pytest.approx(400 * 2 ** 1.12 + 21, abs=1)
    assert x.low < x.race_min < x.high
    assert x.longest_share == pytest.approx(0.5)


def test_long_mountain_run_outweighs_short_flat_one(conn):
    run(conn, 1, 100, 37.6, 2786, 402)
    run(conn, 2, 100, 21, 100, 105)
    x = f.forecast(conn, T)
    assert x.refs[0].session.dplus_m == 2786 and x.refs[0].weight > 4 * x.refs[1].weight


def test_old_runs_and_future_runs_are_ignored(conn):
    run(conn, 1, 400, 40, 1750, 400)
    run(conn, 2, -5, 40, 1750, 300)
    assert f.forecast(conn, T) is None


def test_expected_training_gain_shrinks_to_zero_at_race_day(conn):
    run(conn, 1, 0, 40, 1750, 400)
    pe.ensure_plan(conn)
    now = f.forecast(conn, T)
    assert 0 < now.gain <= f.MAX_GAIN and now.race_min < now.today_min
    assert f.forecast(conn, date(2027, 4, 24)).gain == 0


def test_history_only_uses_what_was_known(conn):
    run(conn, 1, 100, 40, 1750, 400)
    run(conn, 2, 5, 40, 1750, 340)
    h = dict(f.history(conn, T))
    assert min(h) >= T - timedelta(days=100)
    assert h[T] < h[T - timedelta(days=14)]


def test_judge_orders_goals(conn):
    run(conn, 1, 100, 40, 1750, 400)
    x = f.forecast(conn, T)
    assert "hors de portée" in f.judge(x.low * 0.8, x)
    assert "réaliste" in f.judge(x.race_min * 1.02, x)
    assert "prudent" in f.judge(x.high * 1.1, x)
