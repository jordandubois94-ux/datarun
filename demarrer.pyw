"""Lance l'appli sans fenêtre (démarrage avec Windows). Le journal est dans data/app.log.

On passe par python.exe, caché, et non pythonw.exe : c'est lui que le pare-feu de Windows laisse répondre au téléphone.
"""
import os
import socket
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent
with socket.socket() as s:
    s.settimeout(1)
    running = s.connect_ex(("127.0.0.1", int(os.environ.get("DATARUN_PORT", 8080)))) == 0
if not running:
    (ROOT / "data").mkdir(exist_ok=True)
    with open(ROOT / "data" / "app.log", "w", encoding="utf-8") as log:
        subprocess.Popen([str(ROOT / ".venv" / "Scripts" / "python.exe"), "app.py"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         env={**os.environ, "DATARUN_NO_BROWSER": "1", "PYTHONIOENCODING": "utf-8"}, creationflags=subprocess.CREATE_NO_WINDOW)
