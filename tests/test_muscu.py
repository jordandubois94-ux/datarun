from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from datarun import adapt, journal, muscu, plan_edit, plan_engine as pe, storage
from datarun.muscu import Exo, Programme, Serie
from tests.conftest import make_activity

T = date(2027, 1, 11)  # lundi S6
NOW = datetime(2027, 1, 16, 10, 0)


def prog(conn, **kw):
    p = Programme(None, "Jambes lourdes", 50, "", [Exo("Squat", 3, 8, "reps", 40), Exo("Planche", 2, 45, "s")], True)
    p = replace(p, **kw)
    assert muscu.save_programme(conn, p) == []
    return next(x for x in muscu.programmes(conn) if x.nom == p.nom)


def test_default_programmes_are_there_once_and_stay_deleted(conn):
    first = muscu.programmes(conn)
    assert len(first) == 5 and all(p.exos for p in first)
    muscu.delete_programme(conn, first[0].id)
    assert len(muscu.programmes(conn)) == 4


def test_create_edit_and_duplicate(conn):
    p = prog(conn)
    p.exos.append(Exo("Fente arrière", 3, 10, "reps", 12.5, True))
    assert muscu.save_programme(conn, p) == []
    got = next(x for x in muscu.programmes(conn) if x.id == p.id)
    assert got.exos[2].texte() == "3 × 10 par côté, 12,5 kg" and got.exos[1].texte() == "2 × 45 s"
    copy = muscu.duplicate(conn, p.id)
    assert copy.id != p.id and copy.exos == got.exos and copy.nom == "Jambes lourdes (copie)"


@pytest.mark.parametrize("bad", [
    dict(nom="  "), dict(minutes=0), dict(exos=[]), dict(exos=[Exo("", 3, 8)]), dict(exos=[Exo("Squat", 0, 8)]),
    dict(exos=[Exo("Squat", 3, 0)]), dict(exos=[Exo("Squat", 3, 8, "reps", -5)]), dict(exos=[Exo("Squat", 3, 8, "litres")]),
])
def test_bad_programmes_are_refused(conn, bad):
    n = len(muscu.programmes(conn))
    assert muscu.save_programme(conn, replace(Programme(None, "X", 30, "", [Exo("Squat", 3, 8)], False), **bad))
    assert len(muscu.programmes(conn)) == n


def test_same_name_twice_is_refused(conn):
    prog(conn)
    assert "existe déjà" in muscu.save_programme(conn, Programme(None, "jambes lourdes", 30, "", [Exo("Squat", 3, 8)], False))[0]


# ---- faire une séance

def test_draft_survives_a_page_reload_then_is_saved(conn):
    p = prog(conn)
    d = muscu.start(conn, p.id, NOW)
    d.exos[0].series[0] = Serie(8, 42.5, True)
    muscu.save_draft(conn, d)
    assert muscu.draft(conn).exos[0].series[0] == Serie(8, 42.5, True)
    for e in d.exos:
        for s in e.series:
            s.fait = True
    aid = muscu.finish(conn, d, 48, rpe=6, comment="bien")
    assert muscu.draft(conn) is None
    s = storage.get_done_sessions(conn, NOW.date(), NOW.date())[0]
    assert (s.group_id, s.sport, s.duration_min) == (aid, "muscu", 48)
    log = muscu.seances_faites(conn)[0]
    assert log.nom == "Jambes lourdes" and len(log.exos[0].series) == 3 and log.volume == 8 * 42.5 + 2 * 8 * 40


def test_only_checked_sets_are_kept_and_an_empty_session_is_refused(conn):
    d = muscu.start(conn, prog(conn).id, NOW)
    with pytest.raises(ValueError):
        muscu.finish(conn, d, 30)
    assert muscu.draft(conn) is not None
    d.exos[0].series[0].fait = True
    muscu.finish(conn, d, 30)
    log = muscu.seances_faites(conn)[0]
    assert [e.nom for e in log.exos] == ["Squat"] and len(log.exos[0].series) == 1


def test_finishing_validates_the_planned_strength_session(conn):
    pe.ensure_plan(conn)
    sat = next(s for s in storage.get_planned(conn, NOW.date(), NOW.date()) if s.kind == "muscu")
    d = muscu.start(conn, prog(conn).id, NOW)
    d.exos[0].series[0].fait = True
    muscu.finish(conn, d, 50)
    adapt.match_sessions(conn, NOW.date())
    assert storage.get_planned_by_id(conn, sat.id).status == "faite"


def test_watch_recording_of_the_same_session_is_not_counted_twice(conn):
    storage.upsert_activities(conn, [make_activity(900, NOW - timedelta(minutes=5), 52, "strength_training")])
    d = muscu.start(conn, prog(conn).id, NOW)
    d.exos[0].series[0].fait = True
    assert muscu.finish(conn, d, 50) == 900
    assert len(storage.get_done_sessions(conn, NOW.date(), NOW.date())) == 1


def test_deleting_the_session_deletes_its_sets(conn):
    d = muscu.start(conn, prog(conn).id, NOW)
    d.exos[0].series[0].fait = True
    aid = muscu.finish(conn, d, 50)
    assert journal.delete_manual_session(conn, aid)
    assert muscu.seances_faites(conn) == [] and muscu.progression(conn, "Squat") == []


def test_next_time_starts_from_what_was_lifted_and_suggests_more_only_if_easy(conn):
    p = prog(conn)

    def do(day, kg, reps, rpe):
        d = muscu.start(conn, p.id, NOW + timedelta(days=day))
        for s in d.exos[0].series:
            s.kg, s.reps, s.fait = kg, reps, True
        muscu.finish(conn, d, 50, rpe=rpe)

    do(0, 45, 8, 6)
    d = muscu.start(conn, p.id, NOW + timedelta(days=7))
    assert d.exos[0].series[0].kg == 45 and d.exos[0].series[0].fait is False
    assert "47,5 kg" in d.exos[0].conseil
    muscu.drop_draft(conn)
    do(7, 45, 8, 9)
    assert "47,5" not in muscu.start(conn, p.id, NOW + timedelta(days=14)).exos[0].conseil
    muscu.drop_draft(conn)
    do(14, 45, 6, 6)
    assert "47,5" not in muscu.start(conn, p.id, NOW + timedelta(days=21)).exos[0].conseil
    assert [x.kg for x in muscu.progression(conn, "squat")] == [45, 45, 45]


# ---- mettre dans le plan

def test_schedule_fills_generic_sessions_and_adds_the_others(conn):
    pe.ensure_plan(conn)
    p = prog(conn)
    sat, thu = date(2027, 1, 16), date(2027, 1, 14)
    assert muscu.schedule(conn, p, [thu, sat], today=T) == []
    a = [s for s in storage.get_planned(conn, sat, sat) if s.kind == "muscu"]
    assert len(a) == 1 and a[0].title == "Muscu : Jambes lourdes" and "Squat" in a[0].description
    b = storage.get_planned(conn, thu, thu)
    assert [s.kind for s in b] == ["muscu"] and b[0].duration_min == 50
    assert muscu.programme_de(conn, b[0]).id == p.id
    assert plan_edit.undo_last(conn, today=T)[0]                     # une seule annulation pour tout
    assert storage.get_planned(conn, thu, thu) == []
    assert [s.title for s in storage.get_planned(conn, sat, sat) if s.kind == "muscu"] == ["Muscu"]


def test_scheduling_the_same_programme_twice_does_not_duplicate(conn):
    pe.ensure_plan(conn)
    p, thu = prog(conn), date(2027, 1, 14)
    muscu.schedule(conn, p, [thu], today=T)
    muscu.schedule(conn, p, [thu], today=T)
    assert len(storage.get_planned(conn, thu, thu)) == 1


def test_repeat_days_stay_inside_the_plan_and_skip_race_week(conn):
    d = muscu.jours(date(2027, 4, 1), {3}, 12)
    assert d == [date(2027, 4, 1), date(2027, 4, 8), date(2027, 4, 15)]
    assert muscu.jours(date(2027, 1, 12), {1, 3}, 2) == [date(2027, 1, 12), date(2027, 1, 14), date(2027, 1, 19), date(2027, 1, 21)]


def test_legs_before_a_hard_session_or_the_race_are_flagged(conn):
    pe.ensure_plan(conn)
    p = prog(conn)
    assert "veille" in muscu.alertes(conn, p, [date(2027, 1, 12)])[0]     # mercredi : côtes
    assert muscu.alertes(conn, p, [date(2027, 1, 14 + 2)]) == []
    assert "course" in muscu.alertes(conn, p, [date(2027, 4, 16)])[0]
    assert muscu.alertes(conn, replace(p, jambes=False), [date(2027, 1, 12)]) == []


def test_past_day_is_refused(conn):
    pe.ensure_plan(conn)
    assert muscu.schedule(conn, prog(conn), [T - timedelta(days=1)], today=T)


def test_watch_synced_after_the_manual_entry_replaces_it(conn):
    pe.ensure_plan(conn)
    d = muscu.start(conn, prog(conn).id, NOW)
    d.exos[0].series[0].fait = True
    old = muscu.finish(conn, d, 50, rpe=7)
    adapt.match_sessions(conn, NOW.date())
    storage.upsert_activities(conn, [make_activity(901, NOW, 53, "strength_training")])
    assert old < 0 and muscu.merge_watch(conn) == 1 and muscu.merge_watch(conn) == 0
    done = storage.get_done_sessions(conn, NOW.date(), NOW.date())
    assert [s.group_id for s in done] == [901] and muscu.seances_faites(conn)[0].rpe == 7
    sat = next(s for s in storage.get_planned(conn, NOW.date(), NOW.date()) if s.kind == "muscu")
    assert (sat.status, sat.done_group_id) == ("faite", 901)


def test_regenerating_the_plan_keeps_my_strength_sessions_and_the_runs_of_the_day(conn):
    pe.ensure_plan(conn)
    p, tue, sat = prog(conn), date(2027, 1, 19), date(2027, 1, 23)
    runs = [s.title for s in storage.get_planned(conn, tue, tue)]
    muscu.schedule(conn, p, [tue, sat], today=T)
    pe.regenerate_from(conn, date(2027, 1, 18), "test", "coach")
    assert [s.title for s in storage.get_planned(conn, tue, tue) if s.kind != "muscu"] == runs != []
    assert [s.title for s in storage.get_planned(conn, sat, sat) if s.kind == "muscu"] == ["Muscu : Jambes lourdes"]


def test_renaming_a_programme_keeps_the_link_with_the_plan(conn):
    pe.ensure_plan(conn)
    p, thu = prog(conn), date(2027, 1, 14)
    muscu.schedule(conn, p, [thu], today=T)
    muscu.save_programme(conn, replace(p, nom="Cuisses"))
    assert muscu.programme_de(conn, storage.get_planned(conn, thu, thu)[0]).nom == "Cuisses"
