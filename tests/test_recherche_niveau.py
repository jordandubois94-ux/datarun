from datetime import date, timedelta

import pytest

from datarun import courses, niveau, plan_engine as pe, recherche as rc, storage, technique as tq
from datarun.bilan import Tour, save_laps
from datarun.ui import theme
from tests.conftest import make_activity

D = date(2026, 12, 2)


@pytest.fixture
def base(conn):
    pe.ensure_plan(conn)
    courses.liste(conn)
    storage.upsert_activities(conn, [make_activity(1, "2026-11-22T13:00:00", 60, distance_km=12.5), make_activity(2, "2026-12-02T19:00:00", 50)])
    save_laps(conn, 2, [Tour(2, 700, 140)] + [Tour(0.6, 144, 178), Tour(0.2, 73, 170)] * 5)
    return conn, rc.index(conn, D)


def first(base, q, n=1):
    return [(e.titre, e.url) for e in rc.chercher(base[0], q, D, entrees=base[1])[:n]]


@pytest.mark.parametrize("q,url", [
    ("vo2", "/niveau"), ("VO2max", "/niveau"), ("progression", "/niveau"), ("sommeil", "/analyse?vue=recup"), ("someil", "/analyse?vue=recup"),
    ("chaussures", "/materiel"), ("chausure", "/materiel"), ("sauvegarde", "/reglages"), ("ravito", "/course?onglet=Nutrition"), ("carte", "/parcours"),
    ("cross", "/courses"), ("où est mon plan", "/plan"), ("bpm", "/analyse?vue=technique"), ("soleaire", "/sante?structure=soleaire"), ("gpx", "/parcours"),
])
def test_trouve_du_premier_coup(base, q, url):
    assert url in [u for _, u in first(base, q, 3)], first(base, q, 5)


def test_seances_par_date_et_par_type(base):
    assert first(base, "22 novembre")[0][1] == "/debrief?seance=1"
    assert first(base, "22/11")[0][1] == "/debrief?seance=1"
    assert "/debrief?seance=2" in [u for _, u in first(base, "600", 3)]
    assert "/debrief?seance=2" in [u for _, u in first(base, "fractioné", 6)]


def test_seance_prevue_mene_a_sa_fiche(base):
    s = next(s for s in storage.get_planned(base[0], D, D + timedelta(days=200)) if s.kind == "cotes")
    assert f"/plan?seance={s.id}" in [u for _, u in first(base, f"côtes {s.day.day} janvier", 4)]


def test_douleur_en_langage_courant(base):
    r = rc.chercher(base[0], "j'ai mal au mollet", D, entrees=base[1])
    assert r[0].url == "/sante"
    assert any(e.groupe == "Corps" for e in rc.chercher(base[0], "mollet", D, entrees=base[1])[:3])


def test_un_nombre_se_cherche_exactement(base):
    assert rc._proche("22", "220") == 0 and rc._proche("22", "22") == 1


def test_rien_et_recherche_bizarre(base):
    for q in ("", "   ", "zzzzqqq", "<script>", "'; drop table", "a" * 500):
        assert isinstance(rc.chercher(base[0], q, D, entrees=base[1]), list)
    assert rc.chercher(base[0], "zzzzqqq", D, entrees=base[1]) == []


def test_toutes_les_adresses_sont_dans_le_menu():
    """Chaque page est accessible par le menu, et la recherche ne mène nulle part ailleurs."""
    menu = {u.split("?")[0] for _, _, tabs in theme.HUBS for _, u, _ in tabs} | {"/reglages"}
    assert {u.split("?")[0] for *_, u, _ in rc.PAGES} == menu


# ---------- niveau ----------

def fill(conn, start: date, weeks: int, pace: float, s5000: int, dplus=100):
    acts, raws = [], []
    for w in range(weeks):
        for k in (0, 2, 4):
            d = start + timedelta(days=7 * w + k)
            i = d.toordinal()
            acts.append(make_activity(i, f"{d}T18:00:00", 10 * pace, distance_km=10, dplus=dplus))
            raws.append({"activityId": i, "fastestSplit_5000": s5000, "vO2MaxValue": 50})
    storage.upsert_activities(conn, acts)
    tq.store(conn, raws)


def test_progression_mesuree(conn):
    fill(conn, date(2025, 8, 4), 18, 6.0, 1500)
    fill(conn, date(2026, 8, 3), 18, 5.2, 1200)
    n = niveau.analyse(conn, D)
    assert n.now.vdot == pytest.approx(49.8, abs=0.3) and n.now.vdot > n.an.vdot + 8
    assert n.now.vma > n.now.seuil > 12
    assert n.now.heures == pytest.approx(2.6, abs=0.3) and n.now.regularite == 1
    assert "un an" in n.phrases[0] and len(n.mois) == 13
    assert {a.nom for a in n.axes} == {"Vitesse", "Endurance longue", "Volume", "Montée", "Régularité"}
    assert all(0 <= a.score <= 100 for a in n.axes)
    assert min(n.axes, key=lambda a: a.score).nom.lower() in " ".join(n.phrases)


def test_niveau_sans_donnees(conn):
    n = niveau.analyse(conn, D)
    assert n.now.vdot is None and n.axes == [] and "Pas encore" in n.titre


def test_une_date_passee_ignore_la_suite(conn):
    fill(conn, date(2026, 8, 3), 17, 5.2, 1200)
    runs = tq.sorties(conn, D, 900)
    e = niveau.etat(runs, [], date(2026, 8, 1))
    assert e.vdot is None and e.heures is None
