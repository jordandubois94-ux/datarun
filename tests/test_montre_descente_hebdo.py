from datetime import date, datetime, timedelta

import pytest

from datarun import demarrage, descente, hebdo, montre, plan_edit, plan_engine as pe, storage, technique as tq
from datarun.montre import Seance
from tests.conftest import make_activity

TODAY = date(2026, 12, 2)


@pytest.fixture
def plan(conn):
    pe.ensure_plan(conn)
    return conn


class Garmin:
    """Compte Garmin simulé, avec une séance créée ailleurs (n° 1)."""

    def __init__(self):
        self.workouts, self.cal, self.n, self.fail = {1: "à moi"}, {}, 100, None

    def _go(self, name):
        if self.fail == name:
            raise ConnectionError("réseau")

    def upload_workout(self, p):
        self._go("upload")
        self.n += 1
        self.workouts[self.n] = p
        return {"workoutId": self.n}

    def schedule_workout(self, wid, d):
        self._go("schedule")
        self.n += 1
        self.cal[self.n] = (wid, d)
        return {"workoutScheduleId": self.n}

    def unschedule_workout(self, i):
        self._go("unschedule")
        if i not in self.cal:
            raise RuntimeError("API Error 404 - not found")
        del self.cal[i]

    def delete_workout(self, i):
        self._go("delete")
        if i not in self.workouts:
            raise RuntimeError("API Error 404")
        del self.workouts[i]


# ---------- lecture ----------

@pytest.mark.parametrize("txt,attendu", [
    ("2 x 5 x 600 m, récup 200 m, 2'40 entre les séries, allure 4'00", (2, 5, 600, "m", 200, "m")),
    ("10 × 45\" en côte, récup descente", (1, 10, 45, "s", 0, "tour")),
    ("15' échauffement · 3 × 8' au seuil sur tapis 6–8 %, récup 2' · retour au calme", (1, 3, 8, "min", 2, "min")),
    ("6x1000 r 1'30", (1, 6, 1000, "m", 90, "s")),
    ("5 x 1,5 km récup 2 min", (1, 5, 1500, "m", 2, "min")),
    ("30/30", None), ("45' en endurance, aisance respiratoire.", None), ("", None),
])
def test_comprendre(txt, attendu):
    s = montre.comprendre(txt, Seance("x"))
    assert (s and (s.series, s.reps, s.effort, s.effort_u, s.recup, s.recup_u)) == attendu


def test_allure_et_pause_comprises():
    s = montre.comprendre("20' échauffement, 2 x 5 x 600 m, récup 200 m, 2'40 entre les séries, allure 4'00", Seance("x"))
    assert (s.echauff, s.cible, s.bas, s.haut) == (20, "allure", 236, 244) and s.entre == pytest.approx(2.67, abs=0.01)


def test_toutes_les_seances_du_plan_sont_envoyables(plan):
    for p in storage.get_planned(plan, TODAY, date(2027, 4, 24)):
        if montre.possible(p, TODAY):
            s = montre.proposer(plan, p, TODAY)
            assert montre.check(s) == [], (p.title, s)
            assert s.fractionne == (p.kind in ("cotes", "seuil_montee"))


# ---------- format Garmin ----------

def test_series_mises_a_plat():
    s = Seance("F", 20, 10, True, reps=5, effort=600, effort_u="m", recup=200, recup_u="m", series=2, entre=2.5, cible="allure", bas=236, haut=244)
    st = montre.payload(s)["workoutSegments"][0]["workoutSteps"]
    assert [x["stepType"]["stepTypeKey"] for x in st] == ["warmup", "repeat", "interval", "recovery", "repeat", "interval", "cooldown"]
    assert st[1]["numberOfIterations"] == 4 and st[3]["endConditionValue"] == 150
    orders = [x["stepOrder"] for x in st] + [y["stepOrder"] for x in st for y in x.get("workoutSteps", [])]
    assert sorted(orders) == list(range(1, len(orders) + 1))
    e = st[1]["workoutSteps"][0]
    assert e["endConditionValue"] == 600 and 1000 / e["targetValueTwo"] == pytest.approx(236, abs=0.1) and e["targetValueOne"] < e["targetValueTwo"]


def test_bouton_tour_et_cardio():
    s = Seance("C", fractionne=True, reps=3, effort=45, effort_u="s", recup=0, recup_u="tour", cible="cardio", bas=150, haut=170)
    r = montre.etapes(s)[0]["workoutSteps"]
    assert r[1]["endCondition"]["conditionTypeKey"] == "lap.button" and "endConditionValue" not in r[1]
    assert (r[0]["targetValueOne"], r[0]["targetValueTwo"]) == (150, 170)


@pytest.mark.parametrize("k", [{"nom": " "}, {"duree": 0}, {"fractionne": True, "reps": 0}, {"fractionne": True, "effort": 5, "effort_u": "m"},
                               {"cible": "allure", "bas": 250, "haut": 240}, {"cible": "cardio"}, {"cible": "cardio", "bas": 20, "haut": 300}])
def test_refus(k):
    assert montre.check(Seance(**({"nom": "x"} | k)))


# ---------- envoi et retrait ----------

def first(conn):
    return next(p for p in storage.get_planned(conn, TODAY, date(2027, 2, 1)) if p.kind == "cotes")


def test_envoyer_puis_retirer_ne_touche_qu_aux_notres(plan):
    g, p = Garmin(), first(plan)
    e = montre.envoyer(plan, g, montre.proposer(plan, p, TODAY), p.day, p.id)
    assert list(g.cal.values()) == [(e.workout_id, p.day.isoformat())] and len(g.workouts) == 2
    assert montre.envoi_de(plan, p.id) and not montre.changee(plan, e)
    montre.retirer(plan, g, e.id)
    assert g.workouts == {1: "à moi"} and g.cal == {} and montre.liste(plan) == []
    montre.retirer(plan, g, e.id)                                       # deux clics : sans effet


def test_renvoyer_remplace_l_ancienne(plan):
    g, p = Garmin(), first(plan)
    montre.envoyer(plan, g, montre.proposer(plan, p, TODAY), p.day, p.id)
    plan_edit.move(plan, p.id, p.day + timedelta(days=1), force=True, today=TODAY)
    assert montre.changee(plan, montre.envoi_de(plan, p.id))
    q = storage.get_planned_by_id(plan, p.id)
    montre.envoyer(plan, g, montre.proposer(plan, q, TODAY), q.day, q.id)
    assert len(g.workouts) == 2 and len(g.cal) == 1 and len(montre.liste(plan)) == 1 and not montre.changee(plan, montre.envoi_de(plan, p.id))


def test_panne_au_milieu_ne_laisse_rien(plan):
    g = Garmin()
    g.fail = "schedule"
    with pytest.raises(ConnectionError):
        montre.envoyer(plan, g, Seance("x"), TODAY)
    assert g.workouts == {1: "à moi"} and montre.liste(plan) == []


def test_deja_effacee_dans_garmin_ou_panne(plan):
    g = Garmin()
    e = montre.envoyer(plan, g, Seance("x"), TODAY)
    g.fail = "delete"
    with pytest.raises(ConnectionError):
        montre.retirer(plan, g, e.id)
    assert montre.liste(plan)                                           # pas oubliée tant qu'elle existe là-bas
    g.fail = None
    g.workouts.pop(e.workout_id)
    montre.retirer(plan, g, e.id)
    assert montre.liste(plan) == []


# ---------- descentes ----------

def run(conn, i, d, down=None, up=200, typ="trail_running"):
    storage.upsert_activities(conn, [make_activity(i, f"{d}T10:00:00", 60, typ, dplus=up)])
    tq.store(conn, [{"activityId": i, "elevationLoss": down}])


def test_descente_mesuree_tapis_exclu(conn):
    run(conn, 1, date(2026, 12, 1), 300)
    run(conn, 2, date(2026, 12, 2), None, 150)
    run(conn, 3, date(2026, 12, 2), None, 400, "treadmill_running")
    assert descente.etat(conn, TODAY).semaine.fait == 450


def test_alerte_si_la_hausse_est_brutale(conn):
    for k in (1, 2, 3):
        run(conn, k, TODAY - timedelta(days=7 * k), 400)
    run(conn, 9, TODAY, 500)
    assert descente.etat(conn, TODAY).alerte == ""
    run(conn, 10, TODAY, 100)
    assert "grosse hausse" in descente.etat(conn, TODAY).alerte


def test_travail_de_descente_ajoute_puis_annule(plan):
    snap = lambda: [p.to_dict() for p in storage.get_planned(plan, TODAY, date(2027, 4, 24))]  # noqa: E731
    before = snap()
    n = descente.ajouter(plan, TODAY)
    assert n > 10 and descente.ajouter(plan, TODAY) == 0                # une seule fois
    for a, b in zip(before, snap()):
        assert (a["duration_min"], a["dplus_m"], a["day"], a["intensity"]) == (b["duration_min"], b["dplus_m"], b["day"], b["intensity"])
        assert 6 <= b["week"] <= 17 or a == b
    c = next(p for p in storage.get_planned(plan, TODAY, date(2027, 4, 24)) if descente.MARQUE in p.description and p.kind == "cotes")
    assert montre.proposer(plan, c, TODAY).fractionne                   # toujours lisible pour la montre
    assert plan_edit.undo_last(plan, TODAY)[0] and snap() == before


# ---------- bilan du dimanche ----------

SUN = date(2026, 12, 13)


def test_quand_l_ecrire(plan):
    at = lambda d, h: hebdo.a_ecrire(plan, datetime(d.year, d.month, d.day, h))  # noqa: E731
    mon = date(2026, 12, 7)
    assert at(SUN, 12) is None and at(SUN, 18) == mon
    assert at(SUN + timedelta(days=1), 9) == mon and at(SUN + timedelta(days=4), 9) is None
    hebdo.ecrire(plan, mon, SUN + timedelta(days=1))
    assert at(SUN + timedelta(days=1), 10) is None                      # figé le lundi


def test_mis_a_jour_le_dimanche_sans_doublon(plan):
    run(plan, 1, date(2026, 12, 9), 150)
    now = datetime(2026, 12, 13, 18)
    assert hebdo.auto(plan, now)
    run(plan, 2, SUN, 350)
    hebdo.auto(plan, now)
    notes = storage.get_notes(plan)
    assert len(notes) == 1 and "2 sorties" in notes[0][2] and "500 m descendus" in notes[0][2] and notes[0][1] == "Bilan de la semaine du 7 au 13 décembre"
    assert "Semaine prochaine" in notes[0][2] and hebdo.recent(plan, SUN)[0] == notes[0][1]
    assert hebdo.recent(plan, date(2026, 12, 16)) is None


def test_un_bilan_retouche_n_est_pas_ecrase(plan):
    run(plan, 1, date(2026, 12, 9), 150)
    hebdo.auto(plan, datetime(2026, 12, 13, 18))
    plan.execute("UPDATE coach_notes SET text='à la main'")
    hebdo.auto(plan, datetime(2026, 12, 13, 19))
    hebdo.auto(plan, datetime(2026, 12, 14, 9))
    assert [n[2] for n in storage.get_notes(plan)] == ["à la main"]


def test_semaine_vide(plan):
    assert "Pas de course" in hebdo.rediger(plan, date(2026, 12, 7), SUN)


# ---------- démarrage ----------

def test_demarrage_avec_windows(tmp_path):
    assert not demarrage.actif(tmp_path)
    demarrage.regler(True, tmp_path)
    assert demarrage.actif(tmp_path) and "demarrer.pyw" in (tmp_path / demarrage.NOM).read_text()
    demarrage.regler(False, tmp_path)
    demarrage.regler(False, tmp_path)
    assert not demarrage.actif(tmp_path)


def test_pas_de_bilan_pour_une_semaine_vide_avant_le_plan(plan):
    run(plan, 1, date(2026, 11, 20), 100)
    assert not hebdo.auto(plan, datetime(2026, 12, 2, 10)) and storage.get_notes(plan) == []


def test_feuille_de_route(plan):
    from datarun.ui import feuille
    for pour in ("moi", "poche", "proches", "<script>"):
        h = feuille.page(plan, TODAY, pour)
        assert "Oderen" in h and "<script>" not in h


def test_code_d_acces_limite():
    from datarun.ui import access
    access._essais.clear()
    for k in range(access.MAX_ESSAIS):
        assert not access.trop_d_essais("a", k)
        access._essais.setdefault("a", []).append(k)
    assert access.trop_d_essais("a", 10) and not access.trop_d_essais("b", 10)
    assert not access.trop_d_essais("a", 10 + access.FENETRE)
    access._essais.clear()
