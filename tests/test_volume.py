"""Le plan repart des heures vraiment courues, et une séance écourtée se voit."""
from datetime import date, timedelta

from datarun import adapt, demarrage, plan_engine as pe, storage, volume
from datarun.models import RUNNING_KINDS
from tests.conftest import make_activity

LUNDI = date(2027, 1, 25)            # semaine 8 ; les semaines 6 et 7 sont en solo


def _semaine(conn, w):
    return [s for s in storage.get_planned(conn, *volume._bornes(w)) if s.status != "remplacee"]


def _heures(conn, w):
    return sum(s.duration_min for s in _semaine(conn, w) if s.kind in RUNNING_KINDS) / 60


def _courir(conn, today, minutes, par_semaine=2, synchro=None):
    """`minutes` par sortie, sur les quatre semaines d'avant."""
    acts = [make_activity(1000 + 10 * k + i, f"{pe.week_start(pe.week_of(today) - k) + timedelta(days=2 * i)} 19:00:00", minutes, dplus=50)
            for k in range(1, 5) for i in range(par_semaine)]
    storage.upsert_activities(conn, acts)
    storage.set_setting(conn, "last_sync", f"{synchro or today}T19:00:00")


def test_le_plan_non_suivi_repart_du_volume_reel(conn):
    pe.ensure_plan(conn)
    _courir(conn, LUNDI, 70)                              # 2 h 20 par semaine, contre plus de 5 prévues
    apres = _heures(conn, 10)
    msgs = adapt.run_all(conn, LUNDI)
    assert any("Tu as couru 2 h 20 au mieux" in m for m in msgs)
    assert _heures(conn, 8) <= 2.5 * 1.1 + 0.6 and _heures(conn, 9) <= 3.4         # récup, puis charge : +10 % au plus, aux minimums près
    assert _heures(conn, 10) == apres                     # au-delà de la semaine prochaine, rien ne bouge
    longue = next(s for s in _semaine(conn, 9) if s.kind == "sortie_longue")
    assert longue.title == f"Sortie longue {longue.duration_min // 60} h {longue.duration_min % 60:02d}" and longue.duration_min >= 60
    assert all(s.duration_min >= 45 for s in _semaine(conn, 9) if s.kind in ("cotes", "seuil_montee"))
    assert volume.cible(conn, 9).hours == _heures(conn, 9) < volume.cible(conn, 10).hours


def test_une_seule_fois(conn):
    pe.ensure_plan(conn)
    _courir(conn, LUNDI, 70)
    adapt.run_all(conn, LUNDI)
    avant = [s.to_dict() for w in (8, 9) for s in _semaine(conn, w)]
    assert volume.suivre(conn, LUNDI) == [] and [s.to_dict() for w in (8, 9) for s in _semaine(conn, w)] == avant


def test_plan_suivi_rien_ne_bouge(conn):
    pe.ensure_plan(conn)
    _courir(conn, LUNDI, 95, par_semaine=4)               # plus de 6 h par semaine
    avant = _heures(conn, 8), _heures(conn, 9)
    assert volume.reference(conn, LUNDI) is None and volume.suivre(conn, LUNDI) == []
    assert (_heures(conn, 8), _heures(conn, 9)) == avant


def test_sans_synchro_recente_rien_ne_bouge(conn):
    """Montre pas synchronisée depuis dix jours : on ne conclut pas qu'il n'a pas couru."""
    pe.ensure_plan(conn)
    _courir(conn, LUNDI, 70, synchro=LUNDI - timedelta(days=10))
    assert volume.suivre(conn, LUNDI) == []


def test_club_et_choix_de_l_athlete_jamais_touches(conn):
    pe.ensure_plan(conn)
    lundi = date(2026, 12, 28)                            # semaine 4 : trois séances de club et une sortie longue
    choisie = next(s for s in _semaine(conn, 5) if s.kind in RUNNING_KINDS and s.source == "club")
    _courir(conn, lundi, 60)
    adapt.run_all(conn, lundi)
    club = [s.duration_min for s in _semaine(conn, 4) if s.source == "club"]
    assert club == [60, 75, 75] and storage.get_planned_by_id(conn, choisie.id).duration_min == choisie.duration_min
    lundi = date(2027, 1, 18)
    longue = next(s for s in _semaine(conn, 7) if s.kind == "sortie_longue")
    from dataclasses import replace
    pe.apply_change(conn, "utilisateur", "je la veux", longue, replace(longue, duration_min=100), force=True, today=lundi)
    _courir(conn, lundi, 60)
    adapt.run_all(conn, lundi)
    assert storage.get_planned_by_id(conn, longue.id).duration_min == 100


def test_seance_ratee_ne_compte_plus_dans_les_10_pourcent(conn):
    pe.ensure_plan(conn)
    s = _semaine(conn, 6)
    total = pe.week_hours(s)
    ratee = next(x for x in s if x.kind == "sortie_longue")
    ratee.status = "ratee"
    assert abs(pe.week_hours(s) - (total - ratee.duration_min / 60)) < 1e-9


def test_seance_faite_en_partie(conn):
    pe.ensure_plan(conn)
    dimanche = date(2027, 1, 17)
    longue = next(s for s in storage.get_planned(conn, dimanche, dimanche) if s.kind == "sortie_longue")
    storage.upsert_activities(conn, [make_activity(1, f"{dimanche} 09:00:00", 65, dplus=113)])
    storage.set_setting(conn, "last_sync", f"{dimanche}T19:00:00")
    msgs = adapt.run_all(conn, dimanche)
    s, faite = storage.get_planned_by_id(conn, longue.id), storage.get_done_sessions(conn, dimanche, dimanche)[0]
    assert s.status == "faite" and any("faite(s) en partie" in m for m in msgs)
    assert volume.en_partie(s, faite) == f"65 min sur {longue.duration_min}, 113 m de montée sur {longue.dplus_m}"
    faite.duration_min, faite.dplus_m = longue.duration_min * .9, longue.dplus_m * .6
    assert volume.en_partie(s, faite) == "" and volume.en_partie(s, None) == ""


def test_wifi_ferme_par_defaut(conn, tmp_path, monkeypatch):
    monkeypatch.setattr("datarun.config.DB_PATH", tmp_path / "t.db")
    assert demarrage.wifi_ouvert() is False
    storage.set_setting(conn, demarrage.WIFI, "1")
    assert demarrage.wifi_ouvert() is True
