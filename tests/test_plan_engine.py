from datetime import date, timedelta

import pytest

from datarun import plan_engine as pe
from datarun import storage
from datarun.models import HARD, RUNNING_KINDS


@pytest.fixture(scope="module")
def plan():
    return pe.generate_plan(4.5, 400)


def test_targets_respect_growth_and_peak():
    t = pe.weekly_targets(4.5, 400)
    assert len(t) == 20 and t[0].hours == 4.5
    last_charge = None
    for w, typ in zip(t, pe.WEEK_TYPES):
        if typ == "charge":
            if last_charge is not None:
                assert w.hours <= last_charge * 1.10 + 1e-9
            last_charge = w.hours
    assert max(w.hours for w in t) == 10.5
    assert t[18].hours == pytest.approx(5.25)
    assert 3500 <= max(w.dplus for w in t) <= 3800


def test_week_dates():
    assert pe.week_start(1) == date(2026, 12, 7)
    assert pe.week_start(20) == date(2027, 4, 19)
    assert pe.week_of(date(2026, 12, 2)) == 0
    assert pe.week_of(date(2027, 1, 10)) == 5


def test_week1_club_template(plan):
    w1 = {s.day.weekday(): s for s in plan if s.week == 1 and s.kind != "footing"}
    assert w1[0].kind == "club" and w1[2].kind == "club" and w1[4].kind == "club"
    assert w1[5].kind == "muscu"
    assert w1[6].kind == "sortie_longue" and w1[6].duration_min >= 90


def test_cross_on_jan_10(plan):
    w5 = [s for s in plan if s.week == 5]
    assert any(s.kind == "course" and s.day == date(2027, 1, 10) for s in w5)
    assert not any(s.kind == "sortie_longue" for s in w5)


def test_no_club_after_cross(plan):
    assert not any(s.source == "club" for s in plan if s.week >= 6)


def test_race_day(plan):
    race = [s for s in plan if s.day == date(2027, 4, 24) and s.kind == "course"]
    assert len(race) == 1 and race[0].dplus_m == 3500


def test_no_consecutive_hard_days(plan):
    hard_days = sorted({s.day for s in plan if s.intensity in HARD})
    for a, b in zip(hard_days, hard_days[1:]):
        assert (b - a).days > 1, (a, b)


def test_week_hours_close_to_target(plan):
    targets = pe.weekly_targets(4.5, 400)
    for w in range(2, 20):
        sess = [s for s in plan if s.week == w]
        longs = [s for s in sess if s.kind == "sortie_longue"]
        if longs and longs[0].duration_min in (90, 390):
            continue
        h = sum(s.duration_min for s in sess if s.kind in RUNNING_KINDS) / 60
        assert abs(h - targets[w - 1].hours) <= 0.15 * targets[w - 1].hours, (w, h)


def test_longest_run_near_six_hours(plan):
    longest = max(s.duration_min for s in plan if s.kind == "sortie_longue")
    assert 330 <= longest <= 390


def test_ensure_plan_once(conn):
    assert pe.ensure_plan(conn) is True
    n = len(storage.get_planned(conn, date(2026, 1, 1), date(2028, 1, 1)))
    assert pe.ensure_plan(conn) is False
    assert len(storage.get_planned(conn, date(2026, 1, 1), date(2028, 1, 1))) == n


def test_long_run_grows_at_most_30_min(plan):
    longest = 0
    for w in range(1, 21):
        longs = [s.duration_min for s in plan if s.week == w and s.kind == "sortie_longue"]
        if longs:
            if longest:
                assert longs[0] <= max(longest + 30, 90), (w, longs[0], longest)
            longest = max(longest, longs[0])


def test_tous_les_volumes_de_depart_donnent_un_plan():
    from datarun import plan_engine as pe
    for k in range(11):
        plan = pe.generate_plan(4.5 + k * 0.05 + 0.013, 400 + k * 37.3)
        assert all(isinstance(s.duration_min, int) and s.duration_min > 0 for s in plan)
