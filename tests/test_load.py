from datetime import date, datetime, timedelta

import pytest

from datarun import load
from datarun.models import DoneSession, PlannedSession


def done(minutes, sport="course", dplus=0, zones=None):
    z = zones if zones is not None else (0, minutes, 0, 0, 0)
    return DoneSession(1, date(2026, 12, 7), datetime(2026, 12, 7, 19), sport, minutes, minutes / 5, dplus, z, [1])


def test_load_from_zones():
    assert load.session_load(done(60)) == 90.0
    assert load.session_load(done(60, dplus=200)) == 120.0


def test_load_without_hr():
    assert load.session_load(done(40, zones=(0, 0, 0, 0, 0))) == 60.0


def test_muscu_load():
    assert load.session_load(done(45, sport="muscu", zones=(0, 0, 0, 0, 0))) == 45.0


def test_planned_load():
    s = PlannedSession(None, date(2027, 1, 15), 6, "developpement", "seuil_montee", "Seuil", 60, 100, "dur")
    assert load.planned_load(s) == 225.0


def test_ratio_steady():
    today = date(2027, 1, 31)
    loads = {today - timedelta(days=i): 10.0 for i in range(28)}
    assert load.load_ratio(loads, today) == pytest.approx((70.0, 70.0, 1.0))


def test_ratio_no_history():
    assert load.load_ratio({}, date(2027, 1, 31)) == (0.0, 0.0, None)
