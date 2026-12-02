from datetime import date, datetime, timedelta

import pytest

from datarun import backup, coach_tools, config, courses, plan_edit, plan_engine as pe, storage
from datarun.config import RACE_DATE
from datarun.courses import Course

TODAY = date(2026, 12, 2)
SUN = date(2027, 3, 7)


@pytest.fixture
def plan(conn):
    pe.ensure_plan(conn)
    courses.liste(conn)              # relie le cross
    return conn


def snap(conn):
    return [s.to_dict() for s in storage.get_planned(conn, pe.week_start(1), RACE_DATE)]


def add(conn, **k):
    c = Course(None, **({"nom": "Trail test", "jour": SUN, "km": 30, "dplus": 1200} | k))
    cid, msgs = courses.save(conn, c, TODAY)
    assert cid and not msgs
    return cid


def test_cross_deja_dans_le_calendrier(plan):
    c = courses.liste(plan)
    assert [x.nom for x in c] == ["Cross"] and c[0].jour == date(2027, 1, 10)
    assert courses.session(plan, c[0]) and not courses.adaptee(plan, c[0])
    courses.delete(plan, c[0].id, TODAY)
    assert courses.liste(plan) == []                                  # ne revient pas tout seul
    assert [s.kind for s in storage.get_planned(plan, date(2027, 1, 10), date(2027, 1, 10))] == ["sortie_longue"]


def test_ajouter_puis_supprimer_remet_le_plan_exact(plan):
    before = snap(plan)
    cid = add(plan)
    assert snap(plan) == before                                       # rien ne bouge sans accord
    lines, _ = courses.preview(plan, courses.get(plan, cid), TODAY)
    assert lines and snap(plan) == before
    courses.put_in_plan(plan, cid, TODAY, force=True)
    day = storage.get_planned(plan, SUN, SUN)
    assert [(s.kind, s.title) for s in day] == [("course", "Trail test")]
    near = storage.get_planned(plan, SUN - timedelta(days=2), SUN + timedelta(days=4))
    assert all(s.intensity not in ("dur",) for s in near)
    courses.put_in_plan(plan, cid, TODAY, force=True)                 # deux fois de suite : sans effet
    assert courses.delete(plan, cid, TODAY) == 0
    assert snap(plan) == before


def test_annuler_dans_le_plan_puis_remettre_puis_supprimer(plan):
    before = snap(plan)
    cid = add(plan)
    courses.put_in_plan(plan, cid, TODAY, force=True)
    assert plan_edit.undo_last(plan, TODAY)[0]
    assert snap(plan) == before and not courses.adaptee(plan, courses.get(plan, cid))
    courses.put_in_plan(plan, cid, TODAY, force=True)
    courses.delete(plan, cid, TODAY)
    assert snap(plan) == before


def test_changer_la_date_deplace_tout(plan):
    before = snap(plan)
    cid = add(plan)
    courses.put_in_plan(plan, cid, TODAY, force=True)
    c = courses.get(plan, cid)
    c.jour = date(2027, 2, 21)
    assert courses.save(plan, c, TODAY) == (cid, [])
    assert [s.kind for s in storage.get_planned(plan, SUN, SUN)] != ["course"]
    assert storage.get_planned(plan, c.jour, c.jour)[0].title == "Trail test"
    courses.delete(plan, cid, TODAY)
    assert snap(plan) == before


def test_corriger_le_cross_n_allege_rien_autour(plan):
    c = courses.liste(plan)[0]
    veille = storage.get_planned(plan, date(2027, 1, 4), date(2027, 1, 9))
    c.km, c.nom = 8.6, "Cross du club"
    courses.save(plan, c, TODAY)
    assert storage.get_planned(plan, date(2027, 1, 4), date(2027, 1, 9)) == veille
    assert courses.session(plan, c).title == "Cross du club"


def test_seance_course_verrouillee_dans_le_plan(plan):
    s = courses.session(plan, courses.liste(plan)[0])
    for msgs in (plan_edit.delete(plan, s.id, True, TODAY), plan_edit.move(plan, s.id, date(2027, 1, 12), force=True, today=TODAY)):
        assert "page Courses" in msgs[0] and plan_edit.blocking(msgs)


def test_refus(plan):
    for k in ({"nom": " "}, {"jour": RACE_DATE}, {"km": 0}, {"lien": "javascript:alert(1)"}, {"jour": date(2027, 1, 10)}):
        c = Course(None, **({"nom": "X", "jour": SUN, "km": 10} | k))
        assert courses.save(plan, c, TODAY)[0] is None


def test_conseils():
    assert courses.warnings(Course(None, "X", date(2027, 4, 18), 10))
    assert courses.warnings(Course(None, "X", date(2027, 4, 3), 50, 2000, niveau="objectif"))
    assert not courses.warnings(Course(None, "X", SUN, 30, 1200))


def test_reconstruire_garde_les_courses(plan):
    cid = add(plan)
    courses.put_in_plan(plan, cid, TODAY, force=True)
    cross = courses.liste(plan)[0]
    courses.regenerate(plan, date(2027, 1, 4), "vacances", "coach")
    assert courses.session(plan, cross) and courses.adaptee(plan, courses.get(plan, cid))
    assert [s.kind for s in storage.get_planned(plan, SUN, SUN)] == ["course"]
    courses.delete(plan, cid, TODAY)
    ids = [s.id for s in storage.get_planned(plan, pe.week_start(1), RACE_DATE)]
    ref = pe.generate_plan(float(storage.get_setting(plan, "start_hours")), float(storage.get_setting(plan, "start_dplus")))
    assert len(ids) == len(ref)


def test_reconstruire_ne_ressuscite_pas_un_cross_supprime(plan):
    courses.delete(plan, courses.liste(plan)[0].id, TODAY)
    courses.regenerate(plan, date(2027, 1, 4), "x", "coach")
    assert "course" not in [s.kind for s in storage.get_planned(plan, date(2027, 1, 10), date(2027, 1, 10))]


def test_coach_ajoute_une_course_et_contexte(plan, capsys):
    code = coach_tools.main(["course-ajouter", "--nom", "Trail X", "--date", "2027-03-07", "--km", "30", "--dplus", "1200", "--force"],
                            conn=plan, today=TODAY)
    assert code == 0
    coach_tools.main(["contexte"], conn=plan, today=TODAY)
    out = capsys.readouterr().out
    assert "Trail X" in out and "plan adapté autour" in out and "Forme ce matin" in out


# ---------- sauvegarde ----------

@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "datarun.db")
    c = storage.connect(config.DB_PATH)
    storage.set_setting(c, "x", "1")
    yield c
    c.close()


def test_une_sauvegarde_par_jour(base):
    assert backup.run(TODAY) == "" and len(backup.saved()) == 1
    t = (backup.folder() / backup.saved()[0].name).stat().st_mtime_ns
    backup.run(TODAY)
    assert (backup.folder() / backup.saved()[0].name).stat().st_mtime_ns == t


def test_restaurer_est_reversible(base):
    backup.run(TODAY)
    storage.set_setting(base, "x", "2")
    backup.restore(backup.saved()[0].name, datetime(2026, 12, 2, 10, 0))
    assert storage.get_setting(base, "x") == "1"
    safety = next(s for s in backup.saved() if s.safety)
    backup.restore(safety.name, datetime(2026, 12, 2, 10, 1))
    assert storage.get_setting(base, "x") == "2"
    with pytest.raises(ValueError):
        backup.restore("../datarun.db", datetime(2026, 12, 2))


def test_rotation(base):
    for i in range(60):
        backup.run(TODAY + timedelta(days=i))
    days = [s.day for s in backup.saved()]
    assert len(days) == 14 + 2 and TODAY in days and TODAY + timedelta(days=59) in days


def test_copie_ailleurs(base, tmp_path):
    usb = tmp_path / "usb"
    assert backup.set_copy_dir(base, str(usb)) != ""
    usb.mkdir()
    assert backup.set_copy_dir(base, str(usb)) == ""
    assert backup.run(TODAY) == "" and len(list(usb.glob("*.zip"))) == 1
    (usb / "datarun-2026-12-02.zip").unlink()
    usb.rmdir()
    assert "pas accessible" in backup.run(TODAY)
