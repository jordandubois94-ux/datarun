from datetime import date

from datarun import plan_engine as pe
from datarun.models import PlannedSession
from datarun.ui.seance_dessin import blocs, dessin, duree, titre_court


def ses(kind, desc, minutes=60, intensity="dur"):
    return PlannedSession(1, date(2027, 1, 27), 8, "developpement", kind, "Titre", minutes, 0, intensity, desc)


def test_cotes_alternent_effort_et_recup():
    _, desc, _ = pe._desc("cotes", "developpement", 45)
    b = blocs(ses("cotes", desc, 45))
    assert b[0].genre == "échauffement" and b[0].minutes == 20
    assert sum(x.genre == "effort" for x in b) == 10
    assert sum(x.genre == "récup" for x in b) == 9            # pas de récup après la dernière
    assert b[-1].genre == "retour au calme" and b[-1].minutes >= 5


def test_seuil_et_series():
    b = blocs(ses("seuil_montee", "15' échauffement · 3 × 8' au seuil, récup 2' · retour au calme", 60))
    assert [x.minutes for x in b if x.genre == "effort"] == [8, 8, 8]
    b = blocs(ses("club", "2 x 5 x 600 m, récup 200 m, 2'40 entre les séries", 70))
    assert sum(x.genre == "effort" for x in b) == 10 and sum(x.genre == "entre les séries" for x in b) == 1


def test_sortie_continue_un_seul_bloc():
    b = blocs(ses("sortie_longue", "vallonné, allure facile", 155, "facile"))
    assert len(b) == 1 and b[0].minutes == 155 and b[0].niveau == 2


def test_rien_a_dessiner_si_le_contenu_est_inconnu():
    assert blocs(ses("muscu", "Renforcement : squats", 45, "modere")) == []
    assert blocs(ses("club", "Séance du club (contenu décidé par le club).", 75)) == []
    assert dessin(ses("muscu", "Renforcement", 45)) == ""


def test_le_texte_libre_est_echappe():
    assert "<script" not in dessin(ses("footing", "<script>", 40, "facile"), "<script>alert(1)</script>")


def test_titre_court():
    assert titre_court("Sortie longue 2 h 35") == titre_court("Sortie longue 3 h") == "Sortie longue"
    assert titre_court("Footing facile (avant Trail des Crêtes (exemple))") == "Footing facile"
    assert titre_court("Club : muscu + footing") == "Club : muscu + footing"


def test_duree_lisible():
    assert duree(45) == "45 min" and duree(155) == "2 h 35" and duree(120) == "2 h"
