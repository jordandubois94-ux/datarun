"""Démarrage avec Windows (au choix de l'athlète, dans Réglages) et adresses pour le téléphone."""
from __future__ import annotations

import os
import socket
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent
NOM = "DATARUN.cmd"
WIFI = "wifi_ouvert"            # réglage : l'appli répond aussi aux autres appareils du wifi
TAILSCALE = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"


def dossier() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def actif(d: Path | None = None) -> bool:
    return ((d or dossier()) / NOM).exists()


def regler(on: bool, d: Path | None = None) -> None:
    f = (d or dossier()) / NOM
    if on:
        py = ROOT / ".venv" / "Scripts" / "pythonw.exe"
        f.write_text(f'@echo off\r\ncd /d "{ROOT}"\r\nstart "" "{py}" "{ROOT / "demarrer.pyw"}"\r\n', encoding="mbcs" if os.name == "nt" else "utf-8", newline="")
    else:
        f.unlink(missing_ok=True)


def wifi_ouvert() -> bool:
    """Faux par défaut : seul ce PC peut ouvrir l'appli, et le téléphone par Tailscale. Lu au démarrage du serveur."""
    from datarun import storage
    from datarun.config import DB_PATH
    conn = storage.connect(DB_PATH)
    try:
        return storage.get_setting(conn, WIFI) == "1"
    finally:
        conn.close()


def wifi_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return None


def prive_ip() -> str | None:
    """Adresse du réseau privé Tailscale, s'il est installé et connecté."""
    if not TAILSCALE.exists():
        return None
    try:
        r = subprocess.run([str(TAILSCALE), "ip", "-4"], capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    ip = r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
    return ip if ip.startswith("100.") else None
