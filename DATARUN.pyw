"""DATARUN, l'appli du bureau : double-clic sur le raccourci.

- démarre le serveur en fond s'il ne tourne pas ;
- le relance tout seul si le code a changé depuis son démarrage ;
- ouvre DATARUN dans sa propre fenêtre (Edge ou Chrome en mode appli, sans barre d'adresse).

Fermer la fenêtre laisse le serveur tourner : le téléphone et la sauvegarde du jour continuent.
Raccourcis Bureau et menu Démarrer : .venv\\Scripts\\python.exe tools\\installer_raccourci.py
"""
import ctypes
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from datarun import serveur  # noqa: E402

NAVIGATEURS = [Path(os.environ.get(v, "")) / p for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
               for p in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")]


def message(texte: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, texte, "DATARUN", 0x10)


def ouvrir_fenetre(adresse: str) -> None:
    for exe in NAVIGATEURS:
        if exe.is_file():
            subprocess.Popen([str(exe), f"--app={adresse}", "--window-size=1440,920"])
            return
    webbrowser.open(adresse)


def main() -> None:
    serveur.assurer()
    if not serveur.attendre_pret():
        message("Le serveur DATARUN ne répond pas.\n\nRegarde data\\app.log pour voir l'erreur.")
        return
    ouvrir_fenetre(serveur.url())


if __name__ == "__main__":
    main()
