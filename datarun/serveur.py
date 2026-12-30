"""Le serveur qui tourne en fond : le démarrer caché, savoir s'il a l'ancien code, l'arrêter.

Utilisé par DATARUN.pyw (l'appli du bureau) et demarrer.pyw (démarrage avec Windows).
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = Path(os.environ.get("DATARUN_DATA") or ROOT / "data")
ETAT = DATA / "serveur.json"          # écrit par app.py au démarrage : {"pid": …, "debut": …}
SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def port() -> int:
    return int(os.environ.get("DATARUN_PORT", 8080))


def url() -> str:
    return f"http://127.0.0.1:{port()}/"


def en_marche() -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port())) == 0


def noter_demarrage() -> None:
    """Appelé par le serveur lui-même quand il démarre."""
    DATA.mkdir(parents=True, exist_ok=True)
    ETAT.write_text(json.dumps({"pid": os.getpid(), "debut": time.time()}), encoding="utf-8")


def lire_etat() -> dict | None:
    try:
        etat = json.loads(ETAT.read_text(encoding="utf-8"))
        return etat if isinstance(etat.get("pid"), int) and isinstance(etat.get("debut"), (int, float)) else None
    except (OSError, ValueError, AttributeError):
        return None


def derniere_modif(racine: Path = ROOT) -> float:
    """Date de la dernière modification du code Python (app.py et datarun/)."""
    fichiers = [racine / "app.py", *(racine / "datarun").rglob("*.py")]
    return max((f.stat().st_mtime for f in fichiers if f.exists() and "__pycache__" not in f.parts), default=0.0)


def a_relancer(etat: dict | None, modif: float) -> bool:
    """Le serveur en marche a-t-il un code plus ancien que celui du disque ?"""
    return etat is None or modif > etat["debut"]


def _pid_du_port() -> int | None:
    """Repli quand serveur.json manque (serveur lancé par une ancienne version)."""
    try:
        sortie = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10, creationflags=SANS_FENETRE).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for ligne in sortie.splitlines():
        m = re.search(rf":{port()}\s+\S+\s+LISTENING\s+(\d+)", ligne)
        if m:
            return int(m.group(1))
    return None


def arreter() -> None:
    etat = lire_etat()
    pid = etat["pid"] if etat else _pid_du_port()
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=SANS_FENETRE)
    if en_marche() and (autre := _pid_du_port()) and autre != pid:    # serveur.json périmé
        subprocess.run(["taskkill", "/PID", str(autre), "/T", "/F"], capture_output=True, creationflags=SANS_FENETRE)
    for _ in range(50):
        if not en_marche():
            break
        time.sleep(0.2)
    ETAT.unlink(missing_ok=True)


def demarrer_cache() -> None:
    """Lance app.py sans fenêtre. Le journal est dans data/app.log.

    On passe par python.exe, caché, et non pythonw.exe : c'est lui que le pare-feu de Windows laisse répondre au téléphone.
    """
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / "app.log", "w", encoding="utf-8") as log:
        subprocess.Popen([str(ROOT / ".venv" / "Scripts" / "python.exe"), "app.py"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         env={**os.environ, "DATARUN_NO_BROWSER": "1", "PYTHONIOENCODING": "utf-8"}, creationflags=SANS_FENETRE)


def attendre_pret(delai: float = 60) -> bool:
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        try:
            with urllib.request.urlopen(url(), timeout=2) as r:
                if r.status < 500:
                    return True
        except OSError:
            pass
        time.sleep(0.4)
    return False


def assurer(relancer_si_modifie: bool = True) -> None:
    """Serveur en marche, avec le code le plus récent."""
    if en_marche():
        if not (relancer_si_modifie and a_relancer(lire_etat(), derniere_modif())):
            return
        arreter()
    demarrer_cache()
