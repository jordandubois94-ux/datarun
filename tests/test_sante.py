from datetime import date

from datarun import plan_engine as pe, sante, storage
from datarun.sante import PainReport, triage

D = date(2027, 1, 20)


def test_light_soreness_is_green():
    t = triage(PainReport("quadriceps", "droit", 2, "Courbature", "Après l'effort", 1))
    assert t.level == "vert"


def test_moderate_pain_is_yellow():
    assert triage(PainReport("genou", "gauche", 4, "Sourde", "Pendant tout l'effort", 2)).level == "jaune"


def test_red_flags():
    assert triage(PainReport("achille", "droit", 3, "Vive / aiguë", "Pendant tout l'effort", 0,
                             {"claquement"})).level == "rouge"
    calf = triage(PainReport("mollet", "droit", 3, "Sourde", "Au repos", 1, {"gonflement", "chaleur"}))
    assert calf.level == "rouge"
    chest = triage(PainReport("poitrine", None, 2, "Sourde", "Pendant tout l'effort", 0))
    assert chest.level == "rouge" and chest.urgent_call


def test_bone_point_and_duration_need_a_pro():
    assert triage(PainReport("tibia", "droit", 3, "Sourde", "Pendant tout l'effort", 2, {"point_os"})).level == "orange"
    assert triage(PainReport("genou", "droit", 2, "Sourde", "Après l'effort", 15)).level == "orange"
    assert triage(PainReport("hanche", "droit", 3, "Sourde", "La nuit", 2)).level == "orange"


def test_record_pain_feeds_engine_and_resolve(conn):
    pe.ensure_plan(conn)
    t, msgs = sante.record_pain(conn, PainReport("mollet", "droit", 4, "Tiraillement", "Pendant tout l'effort", 2), D)
    assert t.level == "jaune"
    assert D in pe.pain_days(conn, D, D)
    assert any("Repos" in m for m in msgs)
    p = sante.list_pains(conn, active_only=True)[0]
    sante.resolve_pain(conn, p.id, D)
    assert not sante.list_pains(conn, active_only=True)
    assert D not in pe.pain_days(conn, D, D)


def test_soreness_does_not_touch_plan(conn):
    pe.ensure_plan(conn)
    sante.record_pain(conn, PainReport("quadriceps", "gauche", 2, "Courbature", "Après l'effort", 1), D)
    assert not storage.get_checkins(conn, D, D)



def test_serious_pain_message_matches_level(conn):
    pe.ensure_plan(conn)
    t, msgs = sante.record_pain(conn, PainReport("genou", "droit", 3, "Sourde", "Pendant tout l'effort", 0,
                                                 {"claquement"}), D)
    assert t.level == "rouge"
    assert not any("persiste" in m for m in msgs)


# ---- supprimer une douleur signalée par erreur

def _hard(conn, d):
    return [s.id for s in storage.get_planned(conn, d, date(2027, 1, 31)) if s.intensity == "dur" and s.status == "prevue"]


def test_deleting_a_pain_lifts_the_rule_and_gives_sessions_back(conn):
    from datarun import plan_edit
    pe.ensure_plan(conn)
    before = _hard(conn, D)
    sante.record_pain(conn, PainReport("ischios", "droit", 6, "Vive / aiguë", "Pendant tout l'effort", 0), D)
    assert _hard(conn, D) != before
    sante.delete_pain(conn, sante.list_pains(conn)[0].id, D)
    assert sante.list_pains(conn) == [] and not pe.pain_days(conn, D, date(2027, 1, 31))
    assert sante.recurring(conn, D) == []
    assert plan_edit.restore_softened(conn, D) == []
    assert _hard(conn, D) == before


def test_deleting_one_pain_keeps_the_other_active(conn):
    pe.ensure_plan(conn)
    for z in ("ischios", "genou"):
        sante.record_pain(conn, PainReport(z, "droit", 5, "Sourde", "Pendant tout l'effort", 0), D)
    sante.delete_pain(conn, next(p.id for p in sante.list_pains(conn) if p.zone == "genou"), D)
    assert [p.zone for p in sante.list_pains(conn, active_only=True)] == ["ischios"]
    assert pe.pain_days(conn, D, D)
    assert "ischio" in storage.get_checkins(conn, D, D)[0].douleur


def test_deleting_an_old_healed_pain_does_not_hide_a_current_one(conn):
    pe.ensure_plan(conn)
    old = date(2027, 1, 12)
    sante.record_pain(conn, PainReport("genou", "droit", 4, "Sourde", "Pendant tout l'effort", 0), old)
    sante.resolve_pain(conn, sante.list_pains(conn)[0].id, date(2027, 1, 14))
    sante.record_pain(conn, PainReport("mollet", "gauche", 5, "Sourde", "Pendant tout l'effort", 0), D)
    sante.delete_pain(conn, next(p.id for p in sante.list_pains(conn) if p.zone == "genou"), D)
    assert not pe.pain_days(conn, old, old) and pe.pain_days(conn, D, D)


def test_deleting_an_active_pain_reported_days_ago(conn):
    pe.ensure_plan(conn)
    sante.record_pain(conn, PainReport("genou", "droit", 4, "Sourde", "Pendant tout l'effort", 0), date(2027, 1, 18))
    sante.delete_pain(conn, sante.list_pains(conn)[0].id, D)
    assert not pe.pain_days(conn, date(2027, 1, 18), date(2027, 1, 31))
