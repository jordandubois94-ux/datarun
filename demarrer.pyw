"""Lance l'appli sans fenêtre (démarrage avec Windows). Le journal est dans data/app.log.

Si un serveur tourne déjà avec un code plus ancien, il est relancé.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from datarun import serveur  # noqa: E402

serveur.assurer()
