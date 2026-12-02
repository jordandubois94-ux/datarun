from datetime import date, datetime

from datarun import coach_tools, plan_engine as pe, storage

TODAY = date(2027, 1, 12)  # mardi S6


def _setup(conn):
    pe.ensure_plan(conn)
    return storage.get_planned(conn, date(2027, 1, 13), date(2027, 1, 13))[0]


def test_contexte_lists_ids(conn, capsys):
    wed = _setup(conn)
    assert coach_tools.main(["contexte"], conn=conn, today=TODAY) == 0
    out = capsys.readouterr().out
    assert "Semaine 6" in out
    assert f"#{wed.id}" in out


def test_modifier_refused_exit_2(conn, capsys):
    wed = _setup(conn)
    code = coach_tools.main(["modifier", str(wed.id), "--date", "2027-01-14", "--raison", "test"], conn=conn,
                            today=TODAY)
    assert code == 2
    assert "Deux séances dures" in capsys.readouterr().out
    assert storage.get_planned_by_id(conn, wed.id).day == date(2027, 1, 13)


def test_modifier_forced_logged_as_coach(conn):
    wed = _setup(conn)
    code = coach_tools.main(["modifier", str(wed.id), "--date", "2027-01-14", "--raison", "test", "--force"],
                            conn=conn, today=TODAY)
    assert code == 0
    last = storage.get_changes(conn, datetime(2000, 1, 1))[-1]
    assert last.author == "coach" and last.forced is True


def test_note_saved(conn):
    assert coach_tools.main(["note", "--titre", "Bilan S6", "--texte", "Bonne semaine."], conn=conn,
                            today=TODAY) == 0
    assert storage.get_notes(conn)[0][1] == "Bilan S6"


def test_supprimer_douleur_restores_sessions(conn, capsys):
    from datarun import sante
    wed = _setup(conn)
    sante.record_pain(conn, sante.PainReport("ischios", "droit", 6, "Sourde", "Pendant tout l'effort", 0), TODAY)
    pid = sante.list_pains(conn)[0].id
    assert storage.get_planned_by_id(conn, wed.id).intensity == "facile"
    assert coach_tools.main(["supprimer-douleur", str(pid)], conn=conn, today=TODAY) == 0
    assert "Séance remise" in capsys.readouterr().out
    assert storage.get_planned_by_id(conn, wed.id) == wed
    assert storage.get_changes(conn, datetime(2000, 1, 1))[-1].author == "coach"
    assert coach_tools.main(["supprimer-douleur", "999"], conn=conn, today=TODAY) == 1
