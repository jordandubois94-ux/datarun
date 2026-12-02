from datetime import date

import pytest

from datarun import bilan, debrief as db, journal, storage
from datarun.bilan import Tour
from tests.conftest import make_activity

D = date(2026, 12, 2)


def series(n=5, sets=2, fast=144, slow=73, big=160, hr=178):
    out = []
    for s in range(sets):
        for i in range(n):
            out.append(Tour(0.6, fast, hr))
            last = i == n - 1
            if not (last and s == sets - 1):
                out.append(Tour(0.2, big if last else slow, 172))
    return out + [Tour(0.5, 237, 137)]


def details(points):
    """points : (t, d, m/s, fc)"""
    keys = ["sumDuration", "sumDistance", "directSpeed", "directHeartRate", "directDoubleCadence", "directElevation"]
    return {"metricDescriptors": [{"key": k, "metricsIndex": i} for i, k in enumerate(keys)],
            "activityDetailMetrics": [{"metrics": [t, d, v, h, 170, 50]} for t, d, v, h in points]}


class Watch:
    def __init__(self, raw, broken=False):
        self.raw, self.broken = raw, broken

    def get_activity_details(self, i, maxchart=0, maxpoly=0):
        return self.raw

    def get_activity_weather(self, i):
        if self.broken:
            raise ConnectionError
        return {"temp": 46, "windSpeed": 4, "weatherTypeDTO": {"desc": "Fair"}}

    def get_activity_hr_in_timezones(self, i):
        return [{"zoneLowBoundary": x} for x in (124, 139, 154, 170, 185)]

    def get_activity(self, i):
        return {"summaryDTO": {"directWorkoutRpe": 30, "directWorkoutFeel": 75, "elapsedDuration": 3600}}


def steady(minutes=60, kmh=12.0, hr=lambda t: 150):
    v = kmh / 3.6
    return details([(t, t * v, v, hr(t)) for t in range(0, minutes * 60 + 1, 5)])


def add(conn, i=1, minutes=60, km=12, raw=None, laps=None, zones=(0, None, 0, 0, 0), day=D, **k):
    storage.upsert_activities(conn, [make_activity(i, f"{day}T18:00:00", minutes, distance_km=km, zones=zones, **k)])
    if raw:
        db.fetch(conn, Watch(raw), i)
    if laps:
        bilan.save_laps(conn, i, laps)
    return storage.get_done_sessions(conn, day, day)[0]


def test_series_reconnues():
    r = db.repetitions(series())
    assert len(r) == 10 and [b.serie for b in r] == [1] * 5 + [2] * 5
    assert db.structure(r) == "2 × 5 × 600 m"
    assert db.recups(r) == "récup 200 m en 1'13, 2'40 entre les séries"
    assert r[-1].recup_sec is None                                     # après la dernière : retour au calme


def test_blocs_au_temps_et_pyramide():
    t = [Tour(2, 720, 140)]
    for km in (0.98, 1.06, 0.93):
        t += [Tour(km, 240, 180), Tour(0.3, 120, 150)]
    assert db.structure(db.repetitions(t)) == "3 × 4'00"
    t = [Tour(2, 720, 140)]
    for km in (0.2, 0.4, 0.8):
        t += [Tour(km, km * 220, 180), Tour(0.2, 90, 150)]
    assert db.structure(db.repetitions(t)) == "3 blocs de 200 à 800 m"


def test_sortie_continue_sans_repetitions():
    assert db.repetitions([Tour(1, 300 + i % 3 * 8, 150) for i in range(12)]) == []
    assert db.repetitions([Tour(1, 330, 150)] * 9 + [Tour(0.4, 220, 140)]) == []
    assert db.repetitions([]) == []


def test_kilometres_et_passages(conn):
    s = add(conn, raw=steady())
    c = db.courbe(conn, s.activity_ids)
    k = db.kilometres(c)
    assert len(k) == 12 and all(x.allure == pytest.approx(5, abs=0.01) for x in k)
    assert all(x.ajustee == pytest.approx(x.allure, abs=0.01) for x in k)
    p = {n: sec for n, sec, _ in db.passages(c)}
    assert p["1 km"] == pytest.approx(300, abs=1) and p["10 km"] == pytest.approx(3000, abs=2)


def test_la_montee_est_ramenee_au_plat(conn):
    raw = steady()
    for r in raw["activityDetailMetrics"]:
        r["metrics"][5] = r["metrics"][1] * 0.06                        # 6 % de pente
    s = add(conn, raw=raw, dplus=720)
    k = db.kilometres(db.courbe(conn, s.activity_ids))
    assert k[0].dplus == pytest.approx(60, abs=1) and k[0].ajustee < k[0].allure * 0.8


def test_echauffement_et_seance_mis_bout_a_bout(conn):
    add(conn, 1, 30, 6, steady(30))
    storage.upsert_activities(conn, [make_activity(2, f"{D}T18:40:00", 30, distance_km=6, group_id=1)])
    db.fetch(conn, Watch(steady(30)), 2)
    s = storage.get_done_sessions(conn, D, D)[0]
    c = db.courbe(conn, s.activity_ids)
    assert c.parts == [0, 1800] and c.t[-1] == 3600 and c.d[-1] == pytest.approx(12000, abs=5)
    assert "10 km" not in [n for n, *_ in db.passages(c)]               # aucun passage à cheval sur les deux


def test_analyse_fractionne(conn):
    laps = [Tour(2, 720, 140), *series()]
    minutes = sum(x.sec for x in laps) / 60
    s = add(conn, minutes=minutes, km=sum(x.km for x in laps), laps=laps, zones=(2, 5, 8, 20, 8))
    d = db.analyse(conn, s, D)
    assert d.titre == "Fractionné 2 × 5 × 600 m"
    assert any("Régularité remarquable" in x for x in d.bien) and any("48 h" in x for x in d.suite)
    assert "rép. 10" in db.texte(d)


def test_ralentir_sur_la_fin_est_dit(conn):
    laps = [Tour(2, 720, 140)]
    for i in range(6):
        laps += [Tour(1, 220 + i * 6, 180), Tour(0.3, 120, 150)]
    s = add(conn, minutes=60, laps=laps, zones=(10, 20, 10, 15, 5))
    assert any("Tu as ralenti" in x for x in db.analyse(conn, s, D).mieux)


def test_analyse_continue_meteo_et_ressenti(conn):
    s = add(conn, raw=steady(hr=lambda t: 140 + t / 120))
    d = db.analyse(conn, s, D)
    assert d.meteo == "ciel dégagé, 8 °C, vent 6 km/h" and d.rpe == 3 and d.feeling == "Bien"
    assert d.zones[2][1:3] == (154, 169) and any("dérivé" in x for x in d.mieux)
    journal.save_meta(conn, s.group_id, rpe=7)
    assert db.analyse(conn, s, D).rpe == 7                              # ce qu'il écrit dans l'appli passe avant la montre


def test_sans_courbes_ni_tours(conn):
    d = db.analyse(conn, add(conn), D)
    assert d.courbe is None and d.verdict and d.suite and d.kms == []


def test_panne_meteo_ne_bloque_pas(conn):
    add(conn)
    db.fetch(conn, Watch(steady(), broken=True), 1)
    assert db.missing(conn, [1, 2, -3]) == [2]
    assert db.analyse(conn, storage.get_done_sessions(conn, D, D)[0], D).meteo == ""


def test_comparaison_avec_les_seances_semblables(conn):
    old = date(2026, 11, 18)
    add(conn, 1, 45, 9, laps=[Tour(2, 720, 140), *series(fast=150)], day=old)
    add(conn, 3, 45, 9, day=date(2026, 11, 20))
    s = add(conn, 2, 45, 9, laps=[Tour(2, 720, 140), *series()])
    c = db.analyse(conn, s, D).comparables
    assert [x[0] for x in c] == [D, old] and c[0][2] < c[1][2]


def test_effort_juge_sans_son_echauffement(conn):
    day = date(2026, 11, 22)
    for i in range(12):                                                 # donne un cardio max de 200
        a = make_activity(100 + i, f"2026-10-{i + 1:02d}T10:00:00", 40)
        a.max_hr = 200
        storage.upsert_activities(conn, [a])
    warm, race = make_activity(1, f"{day}T13:00:00", 27, distance_km=3.9), make_activity(2, f"{day}T13:40:00", 34, distance_km=8.6, group_id=1)
    race.avg_hr = 190
    storage.upsert_activities(conn, [warm, race])
    d = db.analyse(conn, storage.get_done_sessions(conn, day, day)[0], D)
    assert d.titre == "Effort à fond, 8,6 km" and "effort de course" in d.verdict
    assert any("Échauffement à part" in x for x in d.bien)


def test_echauffement_d_un_trait_pas_compte_comme_repetition():
    r = db.repetitions([Tour(3.7, 1220, 140), Tour(0.05, 60, 120), *series(sets=1)])
    assert db.structure(r) == "5 × 600 m"
