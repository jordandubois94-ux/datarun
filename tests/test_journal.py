from datetime import date, datetime

from datarun import adapt, analytics, journal, plan_engine as pe, storage

D = date(2027, 1, 20)


def test_manual_session_counts_and_validates_plan(conn):
    pe.ensure_plan(conn)
    s = [x for x in storage.get_planned(conn, D, D)][0]
    aid = journal.add_manual_session(conn, datetime(2027, 1, 20, 18), "running" if s.kind != "muscu"
                                     else "strength_training", 50, 9, 80, rpe=3)
    assert aid < 0
    done = storage.get_done_sessions(conn, D, D)
    assert done and done[0].hr_zone_min[1] == 50  # RPE 3 → zone 2
    adapt.match_sessions(conn, D)
    assert storage.get_planned_by_id(conn, s.id).status == "faite"
    assert journal.delete_manual_session(conn, aid)
    assert storage.get_planned_by_id(conn, s.id).status == "prevue"
    assert not journal.delete_manual_session(conn, 12345)


def test_manual_ids_never_collide(conn):
    a = journal.add_manual_session(conn, datetime(2027, 1, 1, 9), "running", 30)
    b = journal.add_manual_session(conn, datetime(2027, 1, 2, 9), "running", 30)
    assert b == a - 1


def test_gear_km(conn):
    g = journal.add_gear(conn, journal.Gear(None, "A", "Trail", date(2027, 1, 1), 100, 700, True))
    h = journal.add_gear(conn, journal.Gear(None, "B", "Route", date(2026, 1, 1), 0, 700, False))
    journal.add_manual_session(conn, datetime(2027, 1, 5, 9), "running", 60, 10)
    journal.add_manual_session(conn, datetime(2027, 1, 6, 9), "running", 30, 5, gear_id=h)
    journal.add_manual_session(conn, datetime(2026, 12, 6, 9), "running", 30, 7)       # avant mise en service
    journal.add_manual_session(conn, datetime(2027, 1, 7, 9), "strength_training", 30)
    km = journal.gear_km(conn)
    assert round(km[g]) == 110 and round(km[h]) == 5



def test_analytics_smoke(conn):
    pe.ensure_plan(conn)
    journal.add_manual_session(conn, datetime(2027, 1, 10, 9), "trail_running", 150, 22, 900, rpe=4)
    assert len(analytics.weekly_rows(conn, D)) == 20
    assert analytics.load_series(conn, D, 30)[-1].fitness > 0
    assert any(r.label == "Plus gros D+" for r in analytics.records(conn, D))


def test_old_default_start_time_is_corrected_but_user_choice_is_kept(conn):
    journal.set_json(conn, "race_cfg", {"target_min": 600, "start": "06:00"})
    assert journal.race_cfg(conn)["start"] == "05:00"
    journal.set_json(conn, "race_cfg", {"target_min": 600, "start": "06:00", "start_ok": True})
    assert journal.race_cfg(conn)["start"] == "06:00"


def test_old_untouched_checklist_becomes_the_official_one(conn):
    conn.execute("INSERT INTO checklist (item, category, done, mandatory) VALUES ('Sifflet', 'Obligatoire (à vérifier)', 0, 1)")
    conn.execute("INSERT INTO checklist (item, category, done, mandatory) VALUES ('Mon gri-gri', 'Perso', 1, 0)")
    items = [x["item"] for x in journal.list_checklist(conn)]
    assert "Carte d'identité avec photo" in items and "Mon gri-gri" in items and items.count("Sifflet") == 1
