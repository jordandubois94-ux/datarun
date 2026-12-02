from datetime import date, timedelta

import pytest

from datarun import adapt, bilan, forme, garmin_sync, plan_engine as pe, storage, technique
from datarun.models import CheckIn
from tests.conftest import FakeGarmin, garmin_raw, make_activity

WED = date(2027, 1, 13)              # côtes (dur)


@pytest.fixture
def plan(conn):
    pe.ensure_plan(conn)
    return conn


def nights(conn, last: date, sleep=460, bb=88, rhr=47, n=20):
    for i in range(1, n + 1):
        forme.save(conn, forme.Night(last - timedelta(days=i), sleep, bb, rhr))


def hard(conn, d=WED):
    return next(s for s in storage.get_planned(conn, d, d) if s.kind != "muscu")


# ---------- forme ----------

def test_bonne_nuit(conn):
    nights(conn, WED)
    forme.save(conn, forme.Night(WED, 480, 90, 47))
    f = forme.score(conn, WED)
    assert f.score >= 90 and f.label == "En forme"
    assert [p.name for p in f.parts] == ["Sommeil", "Body Battery au réveil", "Cardio de repos"]


def test_sans_montre_pas_de_score(conn):
    nights(conn, WED)
    assert forme.score(conn, WED) is None
    forme.save(conn, forme.Night(WED, None, None, 47))
    assert forme.score(conn, WED) is None


def test_cardio_haut_baisse_le_score(conn):
    nights(conn, WED)
    forme.save(conn, forme.Night(WED, 460, 88, 47))
    a = forme.score(conn, WED).score
    forme.save(conn, forme.Night(WED, 460, 88, 54))
    assert forme.score(conn, WED).score < a - 15


def test_mauvaise_nuit_allege_une_seule_fois_et_se_reprend(plan):
    nights(plan, WED)
    origin = hard(plan)
    forme.save(plan, forme.Night(WED, 280, 35, 55))
    assert len(forme.apply(plan, WED)) == 1
    assert hard(plan).intensity == "facile"
    assert forme.apply(plan, WED) == []
    assert forme.take_back(plan, WED) == []
    assert hard(plan) == origin
    assert forme.apply(plan, WED) == [] and hard(plan) == origin      # son choix est respecté


def test_nuit_correcte_ne_touche_a_rien(plan):
    nights(plan, WED)
    forme.save(plan, forme.Night(WED, 420, 70, 48))
    assert forme.apply(plan, WED) == [] and hard(plan).intensity == "dur"


def test_checkin_cuit_n_allege_pas_deux_fois(plan):
    nights(plan, WED)
    forme.save(plan, forme.Night(WED, 280, 35, 55))
    forme.apply(plan, WED)
    eased = hard(plan)
    msgs = adapt.apply_checkin(plan, CheckIn(WED, fatigue=4, envie="cuit"), WED)
    assert "déjà allégée" in msgs[0] and hard(plan) == eased


def test_course_jamais_allegee(plan):
    d = date(2027, 1, 10)
    nights(plan, d)
    forme.save(plan, forme.Night(d, 200, 20, 60))
    assert forme.apply(plan, d) == []
    adapt.apply_checkin(plan, CheckIn(d, fatigue=5, envie="cuit"), d)
    adapt.apply_checkin(plan, CheckIn(d, envie="montagne"), d)
    assert [s.title for s in storage.get_planned(plan, d, d)] == ["Cross"]


class Watch(FakeGarmin):
    def __init__(self, raws, broken=False):
        super().__init__(raws)
        self.broken, self.asked = broken, []

    def get_sleep_data(self, d):
        if self.broken:
            raise ConnectionError("coupé")
        self.asked.append(d)
        return {"dailySleepDTO": {"sleepTimeSeconds": 27000}, "restingHeartRate": 47,
                "sleepBodyBattery": [{"value": 20}, {"value": 91}]}

    def get_activity_splits(self, i):
        return {"lapDTOs": [{"distance": 1000, "duration": 300, "averageHR": 150, "elevationGain": 3}] * 5}


def test_synchro_nuits_tours_et_technique(conn):
    today = date.today()
    raw = garmin_raw(1, f"{today} 08:00:00", 25) | {"averageRunningCadenceInStepsPerMinute": 170, "vO2MaxValue": 60}
    w = Watch([raw])
    r = garmin_sync.sync(conn, w)
    assert r.ok and "non récup" not in r.message
    assert forme.nights(conn, today, today) == [forme.Night(today, 450, 91, 47)]
    assert len(bilan.laps(conn, [1])) == 5 and technique.of(conn, [1])[0].cadence == 170
    w.asked.clear()
    garmin_sync.sync(conn, w)
    assert len(w.asked) == 2                                          # seulement les 2 dernières nuits


def test_panne_du_sommeil_dite_mais_activites_gardees(conn):
    r = garmin_sync.sync(conn, Watch([garmin_raw(1, f"{date.today()} 08:00:00", 25)], broken=True))
    assert r.ok and r.new == 1 and "sommeil non récup" in r.message


# ---------- bilan ----------

def done(conn, day, minutes, zones, **k):
    storage.upsert_activities(conn, [make_activity(500, f"{day}T18:00:00", minutes, zones=zones, **k)])
    storage.set_setting(conn, "last_sync", f"{day + timedelta(days=1)}T08:00:00")
    adapt.match_sessions(conn, day)
    return storage.get_done_sessions(conn, day, day)[0]


def test_bilan_footing_trop_rapide(plan):
    d = date(2027, 1, 11)
    b = bilan.make(plan, done(plan, d, 60, (0, 10, 40, 10, 0)))
    assert b.ton == "attention" and "83 %" in b.phrase and b.titre == "Footing facile"


def test_bilan_footing_facile(plan):
    b = bilan.make(plan, done(plan, date(2027, 1, 11), 60, (10, 50, 0, 0, 0)))
    assert b.ton == "ok" and "facile" in b.phrase


def test_bilan_seance_trop_courte(plan):
    b = bilan.make(plan, done(plan, date(2027, 1, 11), 30, (5, 25, 0, 0, 0)))
    assert "de moins que prévu" in b.phrase and "facile" in b.phrase


def test_bilan_hors_plan(conn):
    b = bilan.make(conn, done(conn, date(2026, 12, 1), 40, (0, 40, 0, 0, 0)))
    assert b.titre == "Sortie libre" and b.phrase


def test_derive_cardio():
    stable = [bilan.Tour(1, 330, 150) for _ in range(10)]
    assert abs(bilan.drift(stable)) < 0.1
    assert bilan.drift([bilan.Tour(1, 330, 145 if i < 5 else 162) for i in range(10)]) > 8
    assert bilan.drift(stable[:4]) is None                            # trop court
    assert bilan.drift([bilan.Tour(1, 240 if i % 2 else 420, 150) for i in range(10)]) is None   # fractionné


# ---------- technique ----------

def test_vdot_connu():
    assert technique.vdot(5000, 20 * 60) == pytest.approx(49.8, abs=0.3)      # tables de Daniels
    assert technique.temps(50, 10000) == pytest.approx(41 * 60 + 21, abs=15)
    assert technique.temps(50, 42195) == pytest.approx(3 * 3600 + 10 * 60 + 49, abs=60)


def test_allures_dans_le_bon_ordre():
    a = technique.allures(52)
    assert all(lent > vite for _, lent, vite, _ in a)
    assert a[0][1] > a[1][1] > a[2][1] > a[3][1]
    assert 4.6 < a[0][2] < 5.1


def test_niveau_et_meilleurs_ignorent_les_erreurs_gps(conn):
    d = date(2026, 11, 20)
    acts = [make_activity(i, f"{d - timedelta(days=i)}T10:00:00", 40, distance_km=8) for i in (1, 2)]
    storage.upsert_activities(conn, acts)
    technique.store(conn, [{"activityId": 1, "fastestSplit_5000": 1200}, {"activityId": 2, "fastestSplit_1000": 60}])
    n = technique.niveau(conn, d)
    assert n.source == "5 km en 20:00"
    assert [m.nom for m in technique.meilleurs(conn, d)] == ["5 km"]


def test_fc_max_ignore_les_pics_isoles(conn):
    d = date(2026, 11, 20)
    acts = [make_activity(i, f"{d - timedelta(days=i)}T10:00:00", 40) for i in range(1, 12)]
    acts[0].max_hr = 240
    storage.upsert_activities(conn, acts)
    assert technique.fc_max(conn, d) == 170
    assert technique.fc_zones(conn, d) == []
    nights(conn, d)
    z = technique.fc_zones(conn, d)
    assert len(z) == 5 and z[1] == ("Facile", 121, 133)
