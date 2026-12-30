import os

from datarun import serveur


def test_a_relancer_sans_etat():
    assert serveur.a_relancer(None, 100.0)


def test_a_relancer_selon_la_date_du_code():
    assert serveur.a_relancer({"pid": 1, "debut": 100.0}, 150.0)
    assert not serveur.a_relancer({"pid": 1, "debut": 200.0}, 150.0)


def test_derniere_modif_ignore_pycache(tmp_path):
    (tmp_path / "datarun" / "__pycache__").mkdir(parents=True)
    app, mod, cache = tmp_path / "app.py", tmp_path / "datarun" / "a.py", tmp_path / "datarun" / "__pycache__" / "b.py"
    for f, t in ((app, 100), (mod, 200), (cache, 999)):
        f.write_text("")
        os.utime(f, (t, t))
    assert serveur.derniere_modif(tmp_path) == 200


def test_noter_et_lire_etat(tmp_path, monkeypatch):
    monkeypatch.setattr(serveur, "DATA", tmp_path)
    monkeypatch.setattr(serveur, "ETAT", tmp_path / "serveur.json")
    serveur.noter_demarrage()
    etat = serveur.lire_etat()
    assert etat["pid"] == os.getpid() and etat["debut"] > 0
