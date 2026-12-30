"""Crée les raccourcis « DATARUN » (Bureau et menu Démarrer), avec l'icône de l'appli.

PowerShell, depuis le dossier du projet :
    .venv\\Scripts\\python.exe tools\\installer_raccourci.py
"""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CIBLE = ROOT / ".venv" / "Scripts" / "pythonw.exe"
LANCEUR = ROOT / "DATARUN.pyw"
ICONE = ROOT / "datarun" / "ui" / "static" / "icones" / "datarun.ico"
MENU = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def bureau() -> Path:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"], capture_output=True, text=True, check=True)
    return Path(r.stdout.strip())


def raccourci(lnk: Path) -> None:
    ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:DR_LNK); "
          "$s.TargetPath = $env:DR_CIBLE; $s.Arguments = '\"' + $env:DR_LANCEUR + '\"'; "
          "$s.WorkingDirectory = $env:DR_ROOT; $s.IconLocation = $env:DR_ICONE; "
          "$s.Description = 'DATARUN, coach trail'; $s.Save()")
    env = {**os.environ, "DR_LNK": str(lnk), "DR_CIBLE": str(CIBLE), "DR_LANCEUR": str(LANCEUR), "DR_ROOT": str(ROOT), "DR_ICONE": str(ICONE)}
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, check=True)
    print(f"  ✓ {lnk}")


if __name__ == "__main__":
    for manquant in (p for p in (CIBLE, LANCEUR, ICONE) if not p.exists()):
        raise SystemExit(f"Introuvable : {manquant}")
    raccourci(bureau() / "DATARUN.lnk")
    raccourci(MENU / "DATARUN.lnk")
    print("\nDouble-clic sur DATARUN. Pour l'épingler : clic droit sur la fenêtre ouverte dans la barre des tâches → Épingler.")
