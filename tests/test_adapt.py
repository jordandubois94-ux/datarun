from datetime import date, datetime, timedelta

from datarun import adapt
from datarun import plan_engine as pe
from datarun import storage
from datarun.models import HARD, CheckIn, RUNNING_KINDS
from tests.conftest import make_activity

ALL = (date(2026, 1, 1), date(2028, 1, 1))


def _plan(conn):
    pe.ensure_plan(conn)


def _on(conn, day, kind=None):
    return [s for s in storage.get_planned(conn, day, day) if kind is None or s.kind == kind]


def test_done_and_missed(conn):
    _plan(conn)
    storage.upsert_activities(conn, [make_activity(1, "2027-01-11 19:00:00", 45)])
    storage.set_setting(conn, "last_sync", "2027-01-14T07:00:00")
    adapt.run_all(conn, date(2027, 1, 14))
    assert _on(conn, date(2027, 1, 11), "footing")[0].status == "faite"
    assert _on(conn, date(2027, 1, 13), "cotes")[0].status == "ratee"


def test_absent_several_days_no_past_rewrite(conn):
    _plan(conn)
    today = date(2027, 1, 20)
    before = {(s.id, s.day) for s in storage.get_planned(conn, *ALL) if s.day < today}
    storage.set_setting(conn, "last_sync", "2027-01-20T07:00:00")
    adapt.run_all(conn, today)
    after = storage.get_planned(conn, *ALL)
    past = [s for s in after if s.day < today and s.day >= date(2027, 1, 11)]
    assert all(s.status == "ratee" for s in past if s.kind in RUNNING_KINDS)
    assert {(s.id, s.day) for s in after if s.day < today} == before


def test_before_plan_start_nothing_missed(conn):
    _plan(conn)
    adapt.run_all(conn, date(2026, 12, 2))
    assert {s.status for s in storage.get_planned(conn, *ALL)} == {"prevue"}


def test_missed_long_run_moved_not_stacked(conn):
    _plan(conn)
    sat, sun = date(2027, 2, 6), date(2027, 2, 7)  # S9 : samedi sortie D+, dimanche sortie longue
    assert _on(conn, sat, "sortie_dplus")
    n_sun = len(_on(conn, sun))
    storage.set_setting(conn, "last_sync", "2027-02-07T07:00:00")
    msgs = adapt.run_all(conn, sun)
    assert len(_on(conn, sun)) == n_sun
    assert any("non replacée" in m for m in msgs)


def test_high_ratio_softens_next_hard(conn):
    _plan(conn)
    today = date(2027, 1, 12)
    acts = [make_activity(100 + i, datetime.combine(today - timedelta(days=i), datetime.min.time()).replace(hour=7),
                          40 if i < 7 else 20) for i in range(28)]
    storage.upsert_activities(conn, acts)
    adapt.run_all(conn, today)
    s = [x for x in _on(conn, date(2027, 1, 13)) if x.kind in RUNNING_KINDS][0]
    assert s.kind == "footing" and s.intensity == "facile"


def test_checkin_tired_softens_today(conn):
    _plan(conn)
    d = date(2027, 1, 13)
    cotes = _on(conn, d, "cotes")[0]
    adapt.apply_checkin(conn, CheckIn(d, fatigue=4), d)
    s = storage.get_planned_by_id(conn, cotes.id)
    assert s.kind == "footing" and s.duration_min == 36


def test_checkin_pain_rest_and_no_hard(conn):
    _plan(conn)
    d = date(2027, 1, 13)
    cotes = _on(conn, d, "cotes")[0]
    msgs = adapt.apply_checkin(conn, CheckIn(d, douleur="genou"), d)
    assert storage.get_planned_by_id(conn, cotes.id).status == "remplacee"
    later = storage.get_planned(conn, d + timedelta(days=1), date(2027, 1, 24))
    assert not [s for s in later if s.intensity in HARD and s.status == "prevue"]
    assert any("fais-toi examiner" in m for m in msgs)


def test_recurrent_pain_flagged(conn):
    _plan(conn)
    adapt.apply_checkin(conn, CheckIn(date(2027, 1, 13), douleur="genou"), date(2027, 1, 13))
    msgs = adapt.apply_checkin(conn, CheckIn(date(2027, 1, 20), douleur="Genou"), date(2027, 1, 20))
    assert any("Douleur récurrente (genou)" in m for m in msgs)


# ---- relecture finale ----

def _synced(conn, when):
    storage.set_setting(conn, "last_sync", when)


def test_late_sync_turns_missed_into_done(conn):  # C1
    _plan(conn)
    _synced(conn, "2027-01-14T07:00:00")
    adapt.run_all(conn, date(2027, 1, 14))
    assert _on(conn, date(2027, 1, 13), "cotes")[0].status == "ratee"
    storage.upsert_activities(conn, [make_activity(50, "2027-01-13 19:00:00", 60)])
    adapt.run_all(conn, date(2027, 1, 14))
    assert _on(conn, date(2027, 1, 13), "cotes")[0].status == "faite"


def test_no_missed_without_sync_after_the_day(conn):  # C1
    _plan(conn)
    _synced(conn, "2027-01-12T08:00:00")
    adapt.run_all(conn, date(2027, 1, 14))
    assert _on(conn, date(2027, 1, 11), "footing")[0].status == "ratee"
    assert _on(conn, date(2027, 1, 12), "footing")[0].status == "prevue"


def test_load_rule_once_per_day(conn):  # I1
    _plan(conn)
    today = date(2027, 1, 12)
    acts = [make_activity(100 + i, datetime.combine(today - timedelta(days=i), datetime.min.time()).replace(hour=7),
                          40 if i < 7 else 20) for i in range(28)]
    storage.upsert_activities(conn, acts)
    adapt.run_all(conn, today)
    adapt.run_all(conn, today)
    softened = [s for s in storage.get_planned(conn, today, today + timedelta(days=2))
                if s.title == "Footing facile (allégé)"]
    assert len(softened) == 1


def test_checkin_twice_no_compounding(conn):  # I1
    _plan(conn)
    d = date(2027, 1, 13)
    cotes = _on(conn, d, "cotes")[0]
    adapt.apply_checkin(conn, CheckIn(d, fatigue=4, envie="cuit"), d)
    adapt.apply_checkin(conn, CheckIn(d, fatigue=4, envie="cuit"), d)
    assert storage.get_planned_by_id(conn, cotes.id).duration_min == 36


def test_recurrent_pain_not_compounding(conn):  # I1
    _plan(conn)
    adapt.apply_checkin(conn, CheckIn(date(2027, 1, 13), douleur="genou"), date(2027, 1, 13))
    adapt.apply_checkin(conn, CheckIn(date(2027, 1, 20), douleur="genou"), date(2027, 1, 20))
    after_first = {s.id: s.duration_min for s in storage.get_planned(conn, date(2027, 1, 21), date(2027, 1, 27))}
    adapt.apply_checkin(conn, CheckIn(date(2027, 1, 20), douleur="genou"), date(2027, 1, 20))
    after_second = {s.id: s.duration_min for s in storage.get_planned(conn, date(2027, 1, 21), date(2027, 1, 27))}
    assert after_first == after_second


def test_reschedule_skips_day_with_done_session(conn):  # I3
    _plan(conn)
    from dataclasses import replace
    # S6 : côtes du mercredi 13 ratées ; jeudi 14 : footing fait ; pas de séance dure le vendredi
    storage.delete_planned(conn, _on(conn, date(2027, 1, 15), "seuil_montee")[0].id)
    tue = _on(conn, date(2027, 1, 12), "footing")[0]
    storage.insert_planned(conn, [replace(tue, id=None, day=date(2027, 1, 14))])
    storage.upsert_activities(conn, [make_activity(60, "2027-01-14 07:00:00", 40)])
    _synced(conn, "2027-01-14T12:00:00")
    adapt.run_all(conn, date(2027, 1, 14))
    thu = _on(conn, date(2027, 1, 14), "footing")[0]
    assert thu.status == "faite"
    assert not _on(conn, date(2027, 1, 14), "cotes")


def test_non_running_activity_does_not_validate_run(conn):  # I4
    _plan(conn)
    storage.upsert_activities(conn, [make_activity(70, "2027-01-17 09:00:00", 180, type_key="hiking")])
    _synced(conn, "2027-01-18T07:00:00")
    adapt.run_all(conn, date(2027, 1, 18))
    assert _on(conn, date(2027, 1, 17), "sortie_longue")[0].status == "ratee"


def test_quick_checkin_keeps_pain(conn):  # M3 (remonté en Important : sécurité)
    _plan(conn)
    d = date(2027, 1, 13)
    adapt.apply_checkin(conn, CheckIn(d, douleur="genou"), d)
    adapt.apply_checkin(conn, CheckIn(d, forme=5, fatigue=1, envie="frais"), d)
    assert d in pe.pain_days(conn, d, d)
