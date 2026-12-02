"""Santé : zones du corps, journal des douleurs et niveau d'alerte.

Le niveau d'alerte n'est PAS un diagnostic : il dit seulement s'il faut adapter l'entraînement, demander un avis
ou consulter vite, à partir de signaux d'alerte reconnus. L'appli le répète partout.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from datarun import adapt, storage
from datarun.models import CheckIn

# id → (nom affiché, côté pertinent, ce qui la charge en trail)
ZONES: dict[str, tuple[str, bool, str]] = {
    "tete": ("Tête", False, ""),
    "nuque": ("Nuque", False, "Port du sac, regard au sol en descente."),
    "epaule": ("Épaule", True, "Bâtons, sac mal réglé."),
    "poitrine": ("Poitrine / thorax", False, ""),
    "dos": ("Haut du dos", False, "Sac, bâtons, posture en montée."),
    "bras": ("Bras", True, "Bâtons."),
    "coude": ("Coude", True, "Bâtons, chutes."),
    "avant_bras": ("Avant-bras", True, "Bâtons."),
    "main": ("Poignet / main", True, "Chutes en descente, bâtons."),
    "abdos": ("Abdominaux", False, "Gainage, toux, longue montée."),
    "lombaires": ("Lombaires", False, "Longues montées penché en avant, sac, manque de gainage."),
    "hanche": ("Hanche / fléchisseurs", True, "Montées raides, côtes répétées, tapis incliné."),
    "aine": ("Aine", True, "Changements d'appui, descentes techniques."),
    "fessier": ("Fessier", True, "Montées, relances, stabilité du bassin."),
    "quadriceps": ("Quadriceps", True, "Descentes (travail excentrique) : c'est LE muscle du 80 km."),
    "ischios": ("Ischio-jambiers", True, "Vitesse, fractionné, foulée longue."),
    "adducteurs": ("Adducteurs", True, "Terrain instable, descentes techniques."),
    "bandelette": ("Face externe de la cuisse", True, "Longues descentes, volume, dévers."),
    "genou": ("Genou", True, "Descentes, hausse rapide du volume, D- non entraîné."),
    "tibia": ("Tibia", True, "Hausse rapide du volume, sol dur, route."),
    "mollet": ("Mollet", True, "Montées, côtes, tapis incliné, avant-pied."),
    "achille": ("Tendon d'Achille", True, "Montées raides, tapis incliné, changement de chaussures (drop)."),
    "cheville": ("Cheville", True, "Terrain technique, entorses, descentes."),
    "talon": ("Talon / voûte plantaire", True, "Volume, chaussures usées, sol dur."),
    "pied": ("Pied / orteils", True, "Chaussures, descentes (orteils), volume."),
}

LOWER_LIMB = {"hanche", "aine", "fessier", "quadriceps", "ischios", "adducteurs", "bandelette", "genou", "tibia",
              "mollet", "achille", "cheville", "talon", "pied"}
BONY = {"tibia", "pied", "talon", "hanche"}

KINDS = ["Sourde", "Vive / aiguë", "Brûlure", "Tiraillement", "Lancinante", "Courbature"]
MOMENTS = ["Au début puis disparaît", "Pendant tout l'effort", "Après l'effort", "Au réveil", "Au repos",
           "La nuit"]
EVOLUTIONS = ["Mieux", "Stable", "Pire"]
FLAGS = {
    "gonflement": "Gonflement",
    "hematome": "Bleu / hématome",
    "chaleur": "Chaud / rouge",
    "claquement": "Claquement ou coup de fouet soudain",
    "appui": "Impossible d'appuyer / je boite",
    "fourmis": "Engourdissement / fourmillements",
    "point_os": "Douleur sur un point précis de l'os",
    "instable": "Articulation qui se dérobe / bloque",
    "fievre": "Fièvre",
    "souffle": "Essoufflement anormal / malaise",
}

LEVELS = {
    "vert": ("Gêne légère", "Tu peux t'entraîner en adaptant."),
    "jaune": ("À surveiller", "Adapte l'entraînement et surveille 48–72 h."),
    "orange": ("Avis d'un pro", "Arrête la course sur cette douleur et prends l'avis d'un médecin ou d'un kiné."),
    "rouge": ("Consulte vite", "Arrête l'effort. Consulte rapidement (le jour même)."),
}
LEVEL_ORDER = ["vert", "jaune", "orange", "rouge"]

DISCLAIMER = ("Ce niveau d'alerte n'est pas un diagnostic. Il s'appuie sur des signaux d'alerte connus ; "
              "en cas de doute, consulte un professionnel de santé.")


def zone_label(zone: str, side: str | None) -> str:
    name = ZONES.get(zone, (zone, False, ""))[0]
    return f"{name} {side}" if side else name


@dataclass
class PainReport:
    zone: str
    side: str | None
    intensity: int
    kind: str
    moment: str
    since_days: int = 0
    flags: set[str] = field(default_factory=set)
    evolution: str = "Stable"
    note: str = ""


@dataclass
class Triage:
    level: str
    title: str
    summary: str
    reasons: list[str]
    actions: list[str]
    urgent_call: bool = False


def _bump(cur: str, new: str) -> str:
    return new if LEVEL_ORDER.index(new) > LEVEL_ORDER.index(cur) else cur


def triage(p: PainReport) -> Triage:
    level, reasons, actions = "vert", [], []
    urgent = False
    f = p.flags

    def flag(new: str, why: str):
        nonlocal level
        level = _bump(level, new)
        reasons.append(why)

    # --- urgences générales ---
    if p.zone == "poitrine":
        flag("rouge", "Douleur thoracique")
        urgent = True
        actions.append("Arrête-toi. Si la douleur survient à l'effort, serre, irradie (bras, mâchoire, dos) ou "
                       "s'accompagne d'essoufflement, de sueurs ou de malaise : appelle le 15 (ou le 112).")
    if "souffle" in f:
        flag("rouge", "Essoufflement anormal / malaise")
        urgent = True
        actions.append("Malaise ou essoufflement inhabituel : arrête l'effort, appelle le 15 (ou le 112) si ça ne "
                       "passe pas rapidement au repos.")
    if p.zone == "tete" and (p.kind == "Vive / aiguë" or p.intensity >= 7):
        flag("rouge", "Mal de tête brutal ou intense")
        urgent = True
        actions.append("Mal de tête brutal et violent : appelle le 15 (ou le 112).")
    if p.zone == "mollet" and "gonflement" in f and ("chaleur" in f or p.moment in ("Au repos", "La nuit")):
        flag("rouge", "Mollet gonflé et chaud ou douloureux au repos")
        actions.append("Un mollet gonflé, chaud et douloureux doit être examiné le jour même "
                       "(un caillot doit être écarté), surtout après un long trajet ou une longue course.")
    if "claquement" in f:
        flag("rouge", "Claquement ou coup de fouet au moment de la douleur")
        actions.append("Après un claquement : arrêt immédiat, glace, ne force pas, fais-toi examiner rapidement.")
    if "appui" in f:
        flag("rouge", "Appui impossible ou boiterie")
        actions.append("Ne cours pas tant que tu boites. Fais-toi examiner rapidement.")
    if "fievre" in f and ("gonflement" in f or "chaleur" in f):
        flag("rouge", "Fièvre avec articulation ou zone gonflée et chaude")

    # --- avis d'un pro ---
    if p.intensity >= 8:
        flag("rouge", f"Douleur très forte ({p.intensity}/10)")
    elif p.intensity >= 6:
        flag("orange", f"Douleur forte ({p.intensity}/10)")
    if p.moment in ("Au repos", "La nuit"):
        flag("orange", "Douleur au repos ou la nuit")
    if "point_os" in f and p.zone in BONY:
        flag("orange", "Douleur sur un point précis de l'os")
        actions.append("Une douleur sur un point précis de l'os qui augmente avec la course doit être vue par un "
                       "médecin avant de reprendre : stop course en attendant.")
    if "fourmis" in f:
        flag("orange", "Engourdissement ou fourmillements")
    if "instable" in f:
        flag("orange", "Articulation instable ou qui se bloque")
    if "gonflement" in f or "hematome" in f:
        flag("orange", "Gonflement ou hématome")
    if p.evolution == "Pire":
        flag("orange", "Ça empire")
    if p.since_days >= 14 or (p.since_days >= 7 and p.evolution != "Mieux"):
        flag("orange", f"Dure depuis {p.since_days} jours sans s'améliorer")

    # --- adapter ---
    if 4 <= p.intensity <= 5:
        flag("jaune", f"Douleur modérée ({p.intensity}/10)")
    if p.moment == "Pendant tout l'effort":
        flag("jaune", "Présente pendant tout l'effort")
    if p.moment == "Au réveil" and p.zone in ("achille", "talon"):
        flag("jaune", "Raideur au réveil sur le tendon ou le talon")
    if p.since_days >= 4 and level == "vert" and p.kind != "Courbature":
        flag("jaune", f"Présente depuis {p.since_days} jours")
    if p.kind in ("Vive / aiguë", "Brûlure", "Lancinante") and p.intensity >= 3:
        flag("jaune", f"Douleur {p.kind.lower()}")

    if not reasons:
        reasons.append("Gêne légère, sans signal d'alerte")

    # --- actions par niveau ---
    trains = p.zone in LOWER_LIMB
    if level == "vert":
        if p.kind == "Courbature":
            actions.append("Courbatures : normal après une séance nouvelle ou une descente. Footing très facile ou "
                           "repos actif, ça passe en 2–4 jours.")
        else:
            actions.append("Continue en facile si la douleur reste ≤ 3/10 pendant et ne s'aggrave pas le lendemain.")
    elif level == "jaune":
        actions.append("Pas de séance dure, pas de nouveauté cette semaine. Raccourcis si la douleur monte au-delà "
                       "de 3/10 pendant l'effort.")
        if trains:
            actions.append("Remplace si besoin par du vélo, de l'elliptique ou de la natation sans douleur.")
        actions.append("Si ce n'est pas mieux dans 3 jours, demande l'avis d'un kiné ou d'un médecin.")
    elif level == "orange":
        actions.append("Stop course sur cette douleur. Activités sans douleur uniquement.")
        actions.append("Prends rendez-vous chez un médecin du sport ou un kiné cette semaine.")
    else:
        actions.append("Pas d'entraînement. Consulte rapidement (médecin, urgences si besoin).")

    zone_info = ZONES.get(p.zone, ("", False, ""))[2]
    if zone_info and level != "rouge":
        actions.append(f"Ce qui charge cette zone en trail : {zone_info}")

    title, summary = LEVELS[level]
    return Triage(level, title, summary, reasons, actions, urgent)


# ---------- journal ----------

@dataclass
class Pain:
    id: int
    created_at: datetime
    day: date
    zone: str
    side: str | None
    intensity: int
    kind: str
    moment: str
    since_days: int
    flags: set[str]
    evolution: str
    note: str
    level: str
    resolved_day: date | None

    @property
    def label(self) -> str:
        return zone_label(self.zone, self.side)

    @property
    def active(self) -> bool:
        return self.resolved_day is None


def _pain_row(r) -> Pain:
    return Pain(r["id"], datetime.fromisoformat(r["created_at"]), date.fromisoformat(r["day"]), r["zone"],
                r["side"], r["intensity"], r["kind"], r["moment"], r["since_days"] or 0,
                set(json.loads(r["flags"] or "[]")), r["evolution"], r["note"] or "", r["level"],
                date.fromisoformat(r["resolved_day"]) if r["resolved_day"] else None)


def list_pains(conn, active_only: bool = False) -> list[Pain]:
    q = "SELECT * FROM pains" + (" WHERE resolved_day IS NULL" if active_only else "") + " ORDER BY day DESC, id DESC"
    return [_pain_row(r) for r in conn.execute(q).fetchall()]


def record_pain(conn, p: PainReport, today: date) -> tuple[Triage, list[str]]:
    """Enregistre la douleur, calcule le niveau et prévient le moteur du plan.

    Seule une courbature sans signal d'alerte (niveau vert) n'est pas transmise au moteur : toute autre douleur
    passe par le check-in → repos du jour + plus de séance dure (règle de sécurité du moteur).
    """
    t = triage(p)
    conn.execute(
        "INSERT INTO pains (created_at, day, zone, side, intensity, kind, moment, since_days, flags, evolution, "
        "note, level, resolved_day) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
        (datetime.now().isoformat(timespec="seconds"), today.isoformat(), p.zone, p.side, p.intensity, p.kind,
         p.moment, p.since_days, json.dumps(sorted(p.flags)), p.evolution, p.note, t.level))
    conn.commit()
    if t.level == "vert" and p.kind == "Courbature":
        return t, ["Courbature notée : pas de changement au plan."]
    msgs = adapt.apply_checkin(conn, CheckIn(today, douleur=zone_label(p.zone, p.side).lower()), today)
    if t.level in ("orange", "rouge"):
        # le message générique du moteur (« si ça persiste… ») contredirait le niveau d'alerte
        msgs = [m for m in msgs if not m.startswith("Repos aujourd'hui")]
        msgs.insert(0, "Séances du jour retirées, plus aucune séance dure tant que la douleur est en cours. "
                       "Marque-la « guérie » quand un pro t'a autorisé à reprendre.")
    return t, msgs


def resolve_pain(conn, pain_id: int, today: date) -> None:
    conn.execute("UPDATE pains SET resolved_day=? WHERE id=?", (today.isoformat(), pain_id))
    conn.commit()
    if not list_pains(conn, active_only=True):
        # plus aucune douleur active : un check-in sans douleur lève la règle « pas de séance dure »
        cur = storage.get_checkins(conn, today, today)
        base = cur[0] if cur else CheckIn(today)
        base.douleur = None
        storage.save_checkin(conn, base)


def delete_pain(conn, pain_id: int, today: date) -> None:
    """Supprime une douleur signalée par erreur : elle disparaît de l'historique et des bilans du jour.
    (Une douleur réelle qui est passée se marque « guérie » avec resolve_pain.)"""
    gone = next((p for p in list_pains(conn) if p.id == pain_id), None)
    if gone is None:
        return
    conn.execute("DELETE FROM pains WHERE id=?", (pain_id,))
    conn.commit()
    rest, name = list_pains(conn), zone_label(gone.zone, gone.side).lower()
    for c in storage.get_checkins(conn, gone.day, today):
        if c.douleur and c.douleur.strip().lower() == name:
            other = next((p for p in rest if p.day <= c.day and (p.active or p.resolved_day > c.day)), None)
            c.douleur = zone_label(other.zone, other.side).lower() if other else None
            storage.save_checkin(conn, c)


def recurring(conn, today: date, days: int = 28) -> list[tuple[str, int]]:
    """Zones signalées au moins deux fois sur la période."""
    since = (today - timedelta(days=days)).isoformat()
    rows = conn.execute("SELECT zone, side, COUNT(*) n FROM pains WHERE day >= ? GROUP BY zone, side HAVING n >= 2",
                        (since,)).fetchall()
    return [(zone_label(r["zone"], r["side"]), r["n"]) for r in rows]
