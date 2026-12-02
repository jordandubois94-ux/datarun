"""Dates et constantes du plan (spec §6)."""
import json
import os
from datetime import date
from pathlib import Path

PLAN_START = date(2026, 12, 7)      # lundi de la semaine 1
RACE_DATE = date(2027, 4, 24)       # Trail du Grand Ballon, 80 km
CROSS_DATE = date(2027, 1, 10)
CLUB_END = date(2027, 1, 10)        # après le cross : séances en solo
N_WEEKS = 20

RACE_NAME = "Trail du Grand Ballon"
RACE_KM = 80
RACE_DPLUS = 3500                   # 79,9 km et 3 503 m D+ annoncés (provisoires) sur grandballon.com
RACE_PLACE = "Markstein, Hôtel Wolf"  # départ et arrivée
RACE_START = "05:00"                 # vague 1 ; vague 2 à 05:15
RACE_LIMIT_H = 17                    # barrière horaire finale

PEAK_HOURS = 10.5
PEAK_DPLUS = 3800
HOURS_GROWTH = 1.10
DPLUS_GROWTH = 1.25
RECOVERY_FACTOR = 0.70

GROUP_GAP_MIN = 45

DATA_DIR = Path(os.environ.get("DATARUN_DATA") or Path(__file__).parent.parent / "data")
DB_PATH = DATA_DIR / "datarun.db"


def _perso() -> dict:
    """Réglages personnels hors du code : data/perso.json, par exemple {"cote_courte": "…", "cote_longue": "…"}."""
    try:
        return json.loads((DATA_DIR / "perso.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


COTE_COURTE = _perso().get("cote_courte", "côte courte")          # où faire les côtes vives
COTE_LONGUE = _perso().get("cote_longue", "terrain vallonné")      # où trouver de longues montées et descentes
TOKENS_DIR = Path.home() / ".garminconnect"
