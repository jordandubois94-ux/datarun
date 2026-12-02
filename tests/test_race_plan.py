from datetime import date, datetime, timedelta

import pytest

from datarun import course_profile as cp, race_plan as rp
from datarun.config import RACE_KM
from tests.conftest import make_activity
from datarun import storage


@pytest.fixture(autouse=True)
def provisional_route(tmp_path, monkeypatch):
    monkeypatch.setattr(cp, "USER_ROUTE", tmp_path / "parcours.json")
    cp._reset()
    yield
    cp._reset()


def names(conn):
    return [s.nom for s in rp.load(conn).troncons]


def test_proposed_plan_covers_the_whole_course_in_order(conn):
    t = rp.load(conn).troncons
    fins = [s.fin for s in t]
    assert fins == sorted(fins) and fins[-1] == RACE_KM and len(set(fins)) == len(fins) and 8 <= len(t) <= 12
    assert all(s.consigne and s.effort in rp.EFFORTS for s in t)
    n = names(conn)
    assert n.index("Schnepfenried") < n.index("Vue des Alpes") < n.index("Saint-Amarin") < n.index("Oderen")
    assert all(not s.manger and s.glucides is None for s in t)               # la nourriture reste à remplir


def test_only_the_announced_aid_station_is_confirmed(conn):
    t = rp.load(conn).troncons
    assert [s.nom for s in t if s.ravito == "confirme"] == ["Oderen"]
    assert sum(s.ravito != "non" for s in t) == 7


def test_times_add_up_to_the_target_including_stops(conn):
    c = rp.compute(rp.load(conn), 725, "05:00", 60, 500)
    assert c.total == pytest.approx(725)
    assert c.legs[-1].arrivee == datetime(2027, 4, 24, 17, 5)
    assert c.legs[0].depart == datetime(2027, 4, 24, 5, 0)
    for a, b in zip(c.legs, c.legs[1:]):
        assert b.depart == a.arrivee + timedelta(minutes=a.t.arret)


def test_manual_time_is_kept_and_the_others_absorb_the_difference(conn):
    p = rp.load(conn)
    before = rp.compute(p, 725, "05:00", 60, 500)
    s = p.troncons[0]
    assert rp.save_troncon(conn, rp.edited(s, minutes=90)) == []
    after = rp.compute(rp.load(conn), 725, "05:00", 60, 500)
    assert after.legs[0].minutes == 90 and after.total == pytest.approx(725)
    assert after.legs[5].minutes < before.legs[5].minutes if before.legs[0].minutes < 90 else True


def test_impossible_manual_times_lengthen_the_race_instead_of_cheating(conn):
    for s in rp.load(conn).troncons[:-1]:
        assert rp.save_troncon(conn, rp.edited(s, minutes=90)) == []
    c = rp.compute(rp.load(conn), 600, "05:00", 60, 500)
    assert c.total > 800 and all(leg.minutes > 10 for leg in c.legs)


def test_split_then_delete_then_undo(conn):
    n = len(names(conn))
    assert rp.add_troncon(conn, "Col perdu", 48.0) == []
    p = rp.load(conn)
    i = names(conn).index("Col perdu")
    assert p.troncons[i - 1].fin < 48 < p.troncons[i + 1].fin and len(p.troncons) == n + 1
    assert rp.delete_troncon(conn, p.troncons[i].id) == []
    assert len(names(conn)) == n
    assert rp.undo(conn) and "Col perdu" in names(conn)
    assert rp.undo(conn) and len(names(conn)) == n
    assert not rp.undo(conn)


def test_bad_edits_are_refused(conn):
    p = rp.load(conn)
    a, last = p.troncons[1], p.troncons[-1]
    assert rp.save_troncon(conn, rp.edited(a, nom=" "))
    assert rp.save_troncon(conn, rp.edited(a, fin=p.troncons[2].fin))         # deux points au même km
    assert rp.save_troncon(conn, rp.edited(a, fin=95))
    assert rp.save_troncon(conn, rp.edited(a, barriere="25:70"))
    assert rp.save_troncon(conn, rp.edited(a, effort="turbo"))
    assert rp.delete_troncon(conn, last.id)
    assert rp.save_troncon(conn, rp.edited(last, fin=70))
    assert not rp.undo(conn)                                                  # rien n'a été enregistré


def test_moving_a_point_reorders_the_sections(conn):
    s = next(x for x in rp.load(conn).troncons if x.nom == "Vue des Alpes")
    assert rp.save_troncon(conn, rp.edited(s, fin=58.0)) == []
    n = names(conn)
    assert n.index("Saint-Amarin") < n.index("Vue des Alpes")


def test_food_is_saved_and_compared_to_the_need(conn):
    s = rp.load(conn).troncons[0]
    assert rp.save_troncon(conn, rp.edited(s, manger="2 gels", glucides=50, eau=500)) == []
    c = rp.compute(rp.load(conn), 725, "05:00", 60, 500)
    assert c.legs[0].besoin_glucides == pytest.approx(c.legs[0].minutes)      # 60 g/h
    assert (c.remplis, c.glucides_prevus) == (1, 50)


def test_cutoff_margin_and_night(conn):
    s = next(x for x in rp.load(conn).troncons if x.nom == "Saint-Amarin")
    rp.save_troncon(conn, rp.edited(s, barriere="14:00"))
    leg = next(x for x in rp.compute(rp.load(conn), 725, "05:00", 60, 500).legs if x.t.nom == "Saint-Amarin")
    assert leg.marge == pytest.approx((datetime(2027, 4, 24, 14) - leg.arrivee).total_seconds() / 60)
    assert rp.compute(rp.load(conn), 725, "05:00", 60, 500).legs[0].nuit


def test_minutes_by_km_follow_the_plan(conn):
    c = rp.compute(rp.load(conn), 725, "05:00", 60, 500)
    m = rp.minutes_by_km(c)
    assert len(m) == RACE_KM + 1 and m[0] == 0 and m[-1] == pytest.approx(725, abs=0.1) and m == sorted(m)


def test_reset_gives_back_the_proposal_and_can_be_undone(conn):
    s = rp.load(conn).troncons[0]
    rp.save_troncon(conn, rp.edited(s, nom="Mon point"))
    rp.reset(conn)
    assert "Mon point" not in names(conn)
    assert rp.undo(conn) and "Mon point" in names(conn)


def test_scenarios_use_forecast_and_goal(conn):
    today = date(2026, 12, 2)
    assert [k for k, *_ in rp.scenarios(conn, today, 600)] == ["but"]         # pas de sortie : seulement l'objectif
    storage.upsert_activities(conn, [make_activity(1, "2026-08-16 08:00:00", 402, dplus=2786, distance_km=37.6)])
    sc = {k: m for k, _, m in rp.scenarios(conn, today, 600)}
    assert sc["but"] == 600 and sc["prono"] < sc["prudent"]
    assert rp.chosen(conn, today, {"target_min": 600})[0] == "prono"
    assert rp.chosen(conn, today, {"target_min": 600, "allure": "but"}) == ("but", 600)


def test_plan_is_rebuilt_when_the_official_route_has_other_places(conn, monkeypatch):
    monkeypatch.setattr(cp, "places", lambda: [])
    t = rp.load(conn).troncons
    assert t[-1].fin == RACE_KM and len(t) >= 6


def test_displayed_times_are_rounded_to_the_nearest_minute(conn):
    c = rp.compute(rp.load(conn), 775, "05:00", 60, 500)
    assert c.legs[-1].heure == "17:55"
