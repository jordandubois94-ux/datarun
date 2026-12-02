"""Modification du plan par l'athlète : déplacer, échanger, annuler, rétablir après une douleur."""
from dataclasses import replace
from datetime import date, datetime

import pytest

from datarun import plan_engine as pe, plan_edit, sante, storage
from datarun.models import CheckIn

MON = date(2027, 1, 11)  # lundi S6


@pytest.fixture
def plan(conn):
    pe.ensure_plan(conn)
    return conn


def on(conn, d, kind=None):
    return [s for s in storage.get_planned(conn, d, d) if kind is None or s.kind == kind]


def last(conn):
    return storage.get_changes(conn, datetime(2000, 1, 1))[-1]


def test_swap_is_checked_as_a_whole(plan):
    """Échanger mercredi (côtes) et vendredi (seuil) est valide, même si chaque moitié seule ne l'est pas toujours."""
    a, b = on(plan, date(2027, 1, 13), "cotes")[0], on(plan, date(2027, 1, 15), "seuil_montee")[0]
    assert plan_edit.move(plan, a.id, b.day, swap=True, today=MON) == []
    assert storage.get_planned_by_id(plan, a.id).day == date(2027, 1, 15)
    assert storage.get_planned_by_id(plan, b.id).day == date(2027, 1, 13)
    assert last(plan).author == "utilisateur"


def test_move_refused_then_kept_on_request(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    msgs = plan_edit.move(plan, a.id, date(2027, 1, 14), today=MON)
    assert msgs and "Deux séances dures" in msgs[0]
    assert storage.get_planned_by_id(plan, a.id).day == date(2027, 1, 13)
    plan_edit.move(plan, a.id, date(2027, 1, 14), force=True, today=MON)
    assert storage.get_planned_by_id(plan, a.id).day == date(2027, 1, 14)
    assert last(plan).forced is True


def test_refused_swap_changes_nothing(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    tue = on(plan, date(2027, 1, 12), "footing")[0]
    thu = date(2027, 1, 14)
    storage.insert_planned(plan, [replace(tue, id=None, day=thu)])
    before = {(s.id, s.day) for s in storage.get_planned(plan, MON, date(2027, 1, 17))}
    assert plan_edit.move(plan, a.id, thu, swap=True, today=MON)
    assert {(s.id, s.day) for s in storage.get_planned(plan, MON, date(2027, 1, 17))} == before


def test_past_done_and_race_day_are_locked(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    assert plan_edit.move(plan, a.id, date(2027, 1, 16), force=True, today=date(2027, 1, 14))
    assert plan_edit.move(plan, a.id, date(2027, 1, 10), force=True, today=MON)
    race = on(plan, date(2027, 4, 24), "course")[0]
    assert "jour de la course" in plan_edit.move(plan, race.id, date(2027, 4, 23), force=True, today=MON)[0]
    assert "jour de la course" in plan_edit.delete(plan, race.id, today=MON)[0]
    pe.set_status(plan, a, "faite", "test")
    assert "déjà" in plan_edit.save(plan, replace(a, duration_min=20), today=MON)[0]


def test_moving_outside_the_plan_is_refused(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    assert "20 semaines" in plan_edit.move(plan, a.id, date(2027, 5, 3), force=True, today=MON)[0]


def test_undo_edit_move_delete_and_add(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    plan_edit.save(plan, replace(a, duration_min=40, title="Côtes courtes"), today=MON)
    assert plan_edit.undo_last(plan, today=MON)[0]
    assert storage.get_planned_by_id(plan, a.id).duration_min == a.duration_min

    plan_edit.delete(plan, a.id, today=MON)
    assert not on(plan, a.day, "cotes")
    assert plan_edit.undo_last(plan, today=MON)[0]
    assert on(plan, a.day, "cotes")[0].title == a.title

    n = len(on(plan, date(2027, 1, 14)))
    assert "Volume" in plan_edit.add(plan, date(2027, 1, 14), "footing", "Footing", 60, 0, "facile", "", today=MON)[0]
    assert plan_edit.add(plan, date(2027, 1, 14), "muscu", "Gainage", 30, 0, "facile", "", today=MON) == []
    assert len(on(plan, date(2027, 1, 14))) == n + 1
    assert plan_edit.undo_last(plan, today=MON)[0]
    assert len(on(plan, date(2027, 1, 14))) == n


def test_undo_swap_restores_both_then_goes_further_back(plan):
    a, b = on(plan, date(2027, 1, 13), "cotes")[0], on(plan, date(2027, 1, 15), "seuil_montee")[0]
    plan_edit.save(plan, replace(a, duration_min=50), today=MON)
    plan_edit.move(plan, a.id, b.day, swap=True, today=MON)
    assert plan_edit.undo_last(plan, today=MON)[0]
    assert storage.get_planned_by_id(plan, a.id).day == a.day and storage.get_planned_by_id(plan, b.id).day == b.day
    assert storage.get_planned_by_id(plan, a.id).duration_min == 50
    assert plan_edit.undo_last(plan, today=MON)[0]
    assert storage.get_planned_by_id(plan, a.id).duration_min == a.duration_min
    assert not plan_edit.undo_last(plan, today=MON)[0]


def test_undo_never_touches_engine_or_coach_changes(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    pe.apply_change(plan, "coach", "test", a, replace(a, duration_min=45), today=MON)
    assert not plan_edit.undo_last(plan, today=MON)[0]


def test_sessions_softened_by_a_healed_pain_can_come_back(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    p = sante.PainReport("ischios", "droit", 6, "Vive / aiguë", "Pendant tout l'effort", 0)
    sante.record_pain(plan, p, MON)
    assert storage.get_planned_by_id(plan, a.id).kind == "footing"
    assert plan_edit.softened(plan, MON) == []                       # douleur active : on ne propose rien
    sante.resolve_pain(plan, sante.list_pains(plan)[0].id, MON)
    back = plan_edit.softened(plan, MON)
    assert a.id in [s.id for s, _ in back]
    assert plan_edit.restore_softened(plan, MON) == []
    s = storage.get_planned_by_id(plan, a.id)
    assert (s.kind, s.duration_min, s.day, s.status) == ("cotes", a.duration_min, a.day, "prevue")
    assert plan_edit.softened(plan, MON) == []
    assert plan_edit.undo_last(plan, today=MON)[0]                   # il change d'avis : la proposition revient
    assert a.id in [x.id for x, _ in plan_edit.softened(plan, MON)]


def test_softened_session_edited_since_is_left_alone(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    sante.record_pain(plan, sante.PainReport("ischios", "droit", 6, "Vive / aiguë", "Pendant tout l'effort", 0), MON)
    sante.resolve_pain(plan, sante.list_pains(plan)[0].id, MON)
    plan_edit.save(plan, replace(storage.get_planned_by_id(plan, a.id), duration_min=25), today=MON)
    assert a.id not in [s.id for s, _ in plan_edit.softened(plan, MON)]


def test_regenerate_keeps_sessions_added_by_the_athlete(plan):
    plan_edit.add(plan, date(2027, 1, 21), "natation", "Piscine", 40, 0, "facile", "", today=MON)
    pe.regenerate_from(plan, date(2027, 1, 18), "test", "coach")
    assert [s.title for s in on(plan, date(2027, 1, 21)) if s.source == "utilisateur"] == ["Piscine"]


def test_bad_values_are_refused(plan):
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    assert plan_edit.save(plan, replace(a, duration_min=0), today=MON)
    assert plan_edit.save(plan, replace(a, title="  "), today=MON)
    assert plan_edit.save(plan, replace(a, kind="yoga"), today=MON)


def test_checkin_rules_still_apply_to_edited_sessions(plan):
    from datarun import adapt
    a = on(plan, date(2027, 1, 13), "cotes")[0]
    plan_edit.save(plan, replace(a, duration_min=50), today=MON)
    adapt.apply_checkin(plan, CheckIn(a.day, fatigue=4), a.day)
    assert storage.get_planned_by_id(plan, a.id).kind == "footing"
