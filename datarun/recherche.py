"""Recherche dans tout le site : pages, réglages, séances faites et prévues, courses, muscles, exercices, bilans, douleurs.

Elle tolère les accents oubliés, les fautes de frappe et les mots voisins (« mal au mollet », « ravito », « vo2 »).
"""
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher

from datarun import anatomie, bilan, courses, course_profile, debrief, journal, muscu, sante, storage

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
SPORT = {"course": "Course à pied", "muscu": "Muscu", "natation": "Natation", "autre": "Autre séance"}

# (titre, explication, adresse, mots associés)
PAGES = [
    ("Ma journée", "Séance du jour, forme, check-in", "/", "accueil aujourd'hui home seance du jour demain synchroniser garmin synchro fatigue cuit presse envie"),
    ("Coach", "Les bilans et ce qui a changé dans ton plan", "/coach", "bilan conseil modification historique journal claude"),
    ("Plan", "Tes 20 semaines, à modifier", "/plan", "programme planning calendrier semaine entrainement deplacer modifier ajouter seance prevue agenda"),
    ("Débrief", "L'analyse complète de ta dernière sortie", "/debrief", "analyse seance derniere commentaire bpm vitesse allure compte rendu"),
    ("Débrief : les courbes", "Vitesse, cardio, cadence, altitude", "/debrief?onglet=Courbes", "graphique courbe bpm cardiaque frequence vitesse cadence altitude"),
    ("Débrief : tour par tour", "Répétitions ou kilomètres", "/debrief?onglet=D%C3%A9tail", "fractionne repetition tour kilometre split intervalle serie recup"),
    ("Débrief : intensité", "Temps par zone et par allure", "/debrief?onglet=Intensit%C3%A9", "zone cardio allure temps meilleur passage"),
    ("Débrief : comparaison", "Tes séances semblables et le tracé", "/debrief?onglet=Comparaison", "comparer semblable trace gps carte"),
    ("Mes séances", "Tout ce que tu as fait", "/journal", "historique liste activite sortie journal garmin ressenti"),
    ("Ajouter une séance faite", "Sans montre, vélo, renfo…", "/journal?ajout=1", "saisir manuel main oublie velo noter"),
    ("Montre", "Envoyer ou retirer une séance", "/montre", "garmin forerunner envoyer seance poignet synchroniser retirer supprimer entrainement structure"),
    ("Descentes", "Mètres descendus et travail de descente", "/analyse?onglet=Descentes", "descente descendre quadriceps cuisse d- denivele negatif excentrique courbature"),
    ("Feuille de route", "À imprimer, pour toi et tes proches", "/course?onglet=Feuille%20de%20route", "imprimer pdf roadbook proche famille ami supporter papier passage poche"),
    ("Bilan de la semaine", "Écrit tout seul le dimanche", "/coach", "dimanche hebdo hebdomadaire resume semaine"),
    ("Démarrer avec le PC", "Allumer le site tout seul", "/reglages", "demarrage automatique windows allumer rallumer lancer"),
    ("Muscu", "Tes séances, tes charges", "/muscu", "renfo renforcement musculation gainage squat poids charge exercice serie haltere salle"),
    ("Mon niveau", "VO2max, vitesse, endurance, progression", "/niveau", "vo2 vo2max vma vdot progression progres forme physique endurance performance evolution level"),
    ("Allures de travail", "Footing, seuil, VMA", "/analyse?vue=technique", "allure vitesse rythme seuil vma footing pace zone kmh"),
    ("Zones cardio", "Tes battements par zone", "/analyse?vue=technique", "bpm frequence cardiaque coeur fc max repos zone pouls battement"),
    ("Cadence et foulée", "Leur évolution mois par mois", "/analyse?vue=technique&onglet=%C3%89volution", "technique pas foulee rendement economie style"),
    ("Meilleurs temps", "1 km, 5 km, 10 km et équivalents", "/analyse?vue=technique&onglet=Records", "record chrono perf performance 10km 5km semi marathon"),
    ("Vitesse de montée", "Mètres grimpés par heure", "/analyse?vue=technique&onglet=Records", "cote denivele d+ grimper ascension"),
    ("Volume par semaine", "Heures et dénivelé, fait et prévu", "/analyse", "charge kilometrage heure denivele semaine objectif"),
    ("Charge et fatigue", "Ratio de charge, fond, fraîcheur", "/analyse?onglet=Fatigue", "blessure risque ratio surcharge fraicheur fond surentrainement"),
    ("Répartition de l'intensité", "Facile contre dur, et tes records", "/analyse?onglet=Intensit%C3%A9", "80/20 facile dur zone polarise"),
    ("Récupération", "Sommeil, Body Battery, cardio de repos", "/analyse?vue=recup", "sommeil nuit dormir fatigue body battery repos recup forme matin score"),
    ("Mes courses", "Calendrier avant le Grand Ballon", "/courses", "cross trail competition calendrier course dossard objectif ajouter"),
    ("Parcours 3D", "La carte du Grand Ballon en relief", "/parcours", "carte trace gpx relief 3d map denivele profil montagne vosges survol"),
    ("Pronostic", "Ton temps probable au Grand Ballon", "/course", "temps estimation prediction objectif arrivee chrono fourchette"),
    ("Plan de course", "Tronçon par tronçon, heures de passage", "/course?onglet=Plan%20de%20course", "strategie ravito barriere horaire troncon passage allure course"),
    ("Nourriture et boisson", "Besoins et tests de ravitaillement", "/course?onglet=Nutrition", "manger boire gel ravito ravitaillement glucide eau nutrition digestion hydratation"),
    ("Matériel", "Chaussures et sac de course", "/materiel", "chaussure basket usure km equipement sac checklist liste obligatoire frontale baton"),
    ("Corps : où as-tu mal ?", "Signaler une douleur", "/sante", "douleur mal blessure blesse muscle os tendon sante anatomie corps kine"),
    ("Réglages", "Synchro, téléphone, sauvegarde, export", "/reglages", "parametre option configuration"),
    ("Sauvegarde", "Copier ou retrouver tes données", "/reglages", "backup restaurer cle usb donnees copie recuperer"),
    ("Utiliser sur le téléphone", "Adresse et code d'accès", "/reglages", "mobile telephone code acces wifi iphone android"),
    ("Exporter vers mon agenda", "Le plan en .ics", "/reglages", "agenda calendrier google ics export telecharger"),
]

VIDES = set("de la le les l d du des un une mon ma mes ton ta tes et ou a au aux en je j tu il est c ce cette veux voir montre moi comment quel quelle quels "
            "sur pour dans par avec que qui quand ai as page s y the".split())


def norm(t: str) -> list[str]:
    t = unicodedata.normalize("NFD", t.lower().replace("œ", "oe").replace("×", "x"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    out = []
    for w in re.findall(r"[a-z0-9]+(?:[.,][0-9]+)?", t):
        w = w.replace(",", ".")
        out.append(w[:-1] if len(w) > 3 and w[-1] in "sx" else w)
    return out


@dataclass
class Entree:
    titre: str
    detail: str
    url: str
    groupe: str
    mots: str = ""
    poids: float = 1.0
    t: set[str] = field(default_factory=set)          # mots du titre
    m: set[str] = field(default_factory=set)          # tous les mots


def _date_mots(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year} {d:%d} {d:%m} {d:%d/%m}"


def _jour(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def index(conn, today: date) -> list[Entree]:
    zones = " ".join(sante.zone_label(z, None) for z in sante.ZONES)
    out = [Entree(t, d, u, "Pages", m + (f" {zones}" if u == "/sante" else ""), 1.12) for t, d, u, m in PAGES]
    for s in reversed(storage.get_done_sessions(conn, today - timedelta(days=1500), today)):
        reps = max((debrief.repetitions(bilan.laps(conn, [i])) for i in s.activity_ids), key=len) if s.sport == "course" else []
        km = f"{s.distance_km:.1f} km".replace(".", ",") if s.distance_km else f"{s.duration_min:.0f} min"
        titre = f"Fractionné {debrief.structure(reps)}" if reps else "Sortie longue" if s.sport == "course" and s.duration_min >= 90 else SPORT.get(s.sport, "Séance")
        url = f"/debrief?seance={s.group_id}" if s.sport == "course" else f"/journal?seance={s.group_id}"
        out.append(Entree(f"{titre}, {_jour(s.day)}" + (f" {s.day.year}" if s.day.year != today.year else ""), km + (f", {s.dplus_m:.0f} m de montée" if s.dplus_m >= 50 else ""),
                          url, "Séances faites", f"{_date_mots(s.day)} {s.distance_km:.0f} seance sortie " + ("aujourd'hui" if s.day == today else "hier" if (today - s.day).days == 1 else ""),
                          1.0 - min((today - s.day).days, 700) / 7000))
    for p in storage.get_planned(conn, today, today + timedelta(days=200)):
        if p.status == "prevue":
            out.append(Entree(f"{p.title}, {_jour(p.day)}", f"Prévu : {p.duration_min} min" + (f", {p.dplus_m} m D+" if p.dplus_m else ""), f"/plan?seance={p.id}", "Séances prévues",
                              f"{_date_mots(p.day)} {p.kind} {p.description} prevu prochaine " + ("demain" if (p.day - today).days == 1 else ""), 0.97 - (p.day - today).days / 4000))
    for c in courses.liste(conn):
        out.append(Entree(c.nom, f"{_jour(c.jour)}, {c.km:g} km".replace(".", ","), "/courses", "Courses", f"{_date_mots(c.jour)} {c.lieu} {c.type} course competition {c.note}", 1.1))
    out += [Entree(p["nom"], f"km {p['km']:.0f} du parcours" if p.get("km") is not None else "Sur la carte", "/parcours", "Parcours", "lieu village ravito carte")
            for p in course_profile.places()]
    for k, (nom, typ, zone, role, *_ ) in anatomie.STRUCTURES.items():
        out.append(Entree(nom, f"{typ} : {role}", f"/sante?structure={k}", "Corps", "muscle anatomie", 0.95, set(norm(f"{zone} {sante.zone_label(zone, None)}"))))
    for p in muscu.programmes(conn):
        out.append(Entree(p.nom, f"Séance de muscu, {p.minutes} min", "/muscu", "Muscu", " ".join(e.nom for e in p.exos) + " renfo exercice"))
        out += [Entree(e.nom, f"Exercice de « {p.nom} »", "/muscu", "Muscu", "exercice renfo", 0.9) for e in p.exos]
    for when, title, text in storage.get_notes(conn, 60):
        out.append(Entree(title, f"Bilan du {when:%d/%m/%Y}", "/coach", "Bilans du coach", text[:1500] + " bilan coach note"))
    for p in sante.list_pains(conn):
        out.append(Entree(p.label, f"Douleur {'en cours' if p.active else 'passée'}, {p.intensity}/10, le {p.day:%d/%m/%Y}", "/sante", "Douleurs", f"douleur mal blessure {p.note}"))
    out += [Entree(g.name, f"Chaussures, {g.kind.lower()}", "/materiel", "Matériel", "chaussure basket") for g in journal.list_gear(conn)]
    out += [Entree(i["item"], "Sac de course", "/materiel", "Matériel", "sac obligatoire liste", 0.9) for i in journal.list_checklist(conn)]
    seen, uniq = set(), []
    for e in out:
        if (e.titre, e.url) not in seen:
            seen.add((e.titre, e.url))
            e.t |= set(norm(e.titre))
            e.m = e.t | set(norm(e.detail)) | set(norm(e.mots))
            uniq.append(e)
    return uniq


def _proche(q: str, w: str) -> float:
    """Ressemblance entre un mot cherché et un mot de l'index, de 0 à 1."""
    if q == w:
        return 1.0
    if q[0].isdigit() or w[0].isdigit():               # « 22 » n'est pas « 220 »
        return 0.0
    if w.startswith(q) and len(q) >= 2:
        return 0.75 + 0.2 * len(q) / len(w)
    if len(q) < 4:
        return 0.0
    if q in w:
        return 0.7
    if len(w) >= 4 and q.startswith(w):
        return 0.66
    if abs(len(q) - len(w)) > 3:
        return 0.0
    m = SequenceMatcher(None, q, w)
    r = m.ratio() if m.real_quick_ratio() >= 0.7 else 0.0
    return r * 0.8 if r >= 0.72 else 0.0


_cache: dict[int, tuple[float, date, list[Entree]]] = {}
TTL = 20.0


def chercher(conn, q: str, today: date, limit: int = 24, entrees: list[Entree] | None = None) -> list[Entree]:
    q = q[:80]
    brut = norm(q)
    mots = [w for w in brut if w not in VIDES] or brut
    if not mots:
        return []
    if entrees is None:
        hit = _cache.get(0)
        if hit and time.monotonic() - hit[0] < TTL and hit[1] == today:
            entrees = hit[2]
        else:
            entrees = index(conn, today)
            _cache[0] = (time.monotonic(), today, entrees)
    vocab = set().union(*(e.m for e in entrees)) if entrees else set()
    sim = [{w: s for w in vocab if (s := _proche(x, w)) > 0} for x in mots]
    out = []
    for e in entrees:
        tot = found = 0.0
        for table in sim:
            best = max((s * (1.0 if w in e.t else 0.72) for w, s in table.items() if w in e.m), default=0.0)
            tot += best
            found += best > 0
        if found and (found == len(mots) or (len(mots) >= 2 and found >= len(mots) * 0.5)):
            cover = sum(any(w in table for table in sim) for w in e.t) / max(len(e.t), 1)
            out.append((tot / len(mots) * (1.0 if found == len(mots) else 0.6) * e.poids + 0.12 * cover, e))
    out.sort(key=lambda x: -x[0])
    if not out:
        return []
    top = out[0][0]
    keep: list[Entree] = []
    per: dict = {}
    for s, e in out:
        if s < top * 0.45 or len(keep) >= limit:
            break
        serie = (e.groupe, e.titre.split(",")[0])                     # « Club : seuil » revient chaque semaine : 3 suffisent
        if per.get(e.groupe, 0) < 7 and per.get(serie, 0) < (3 if e.groupe == "Séances prévues" else 5):
            per[e.groupe], per[serie] = per.get(e.groupe, 0) + 1, per.get(serie, 0) + 1
            keep.append(e)
    return keep


def as_json(items: list[Entree]) -> list[dict]:
    """Résultats rangés par groupe, le groupe du meilleur résultat d'abord."""
    groups: dict[str, list[dict]] = {}
    for e in items:
        groups.setdefault(e.groupe, []).append({"titre": e.titre, "detail": e.detail, "url": e.url})
    return [{"groupe": g, "items": v} for g, v in groups.items()]
