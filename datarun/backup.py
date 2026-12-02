"""Sauvegarde quotidienne des données (base + tracé importé) dans data/sauvegardes, avec copie facultative ailleurs.

Les secrets (code d'accès, clé de session, jetons Garmin) n'y sont pas.
"""
from __future__ import annotations

import re
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from datarun import config, storage

COPY_DIR = "backup_copy_dir"         # réglage : dossier de copie choisi par l'athlète (clé USB, dossier synchronisé…)
KEEP_DAYS, KEEP_MONTHS = 14, 12
NAME = re.compile(r"datarun-(\d{4}-\d{2}-\d{2})(-avant-restauration-\d{6})?\.zip\Z")

last_error = ""                      # affiché sur l'accueil


@dataclass
class Saved:
    name: str
    day: date
    size: int
    safety: bool                     # faite juste avant une restauration


def folder() -> Path:
    return config.DATA_DIR / "sauvegardes"


def saved() -> list[Saved]:
    out = []
    for f in folder().glob("datarun-*.zip"):
        m = NAME.match(f.name)
        if m:
            out.append(Saved(f.name, date.fromisoformat(m[1]), f.stat().st_size, bool(m[2])))
    return sorted(out, key=lambda s: s.name, reverse=True)


def _write(name: str) -> Path:
    """Copie cohérente même si l'appli écrit en même temps, puis mise en place d'un coup."""
    folder().mkdir(parents=True, exist_ok=True)
    dest = folder() / name
    with tempfile.TemporaryDirectory(dir=folder()) as tmp:
        copy, pack = Path(tmp) / "datarun.db", Path(tmp) / "pack.zip"
        src, dst = sqlite3.connect(config.DB_PATH), sqlite3.connect(copy)
        try:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("la base est abîmée")
        finally:
            src.close()
            dst.close()
        with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "datarun.db")
            route = config.DATA_DIR / "parcours.json"
            if route.exists():
                z.write(route, "parcours.json")
        pack.replace(dest)
    return dest


def _prune() -> None:
    normal = [s for s in saved() if not s.safety]
    keep = {s.name for s in normal[:KEEP_DAYS]}
    first_of_month: dict[str, str] = {}
    for s in reversed(normal):
        first_of_month.setdefault(f"{s.day:%Y-%m}", s.name)
    keep |= set(list(first_of_month.values())[-KEEP_MONTHS:])
    safety = [s.name for s in saved() if s.safety][:5]
    for s in saved():
        if s.name not in keep and s.name not in safety:
            (folder() / s.name).unlink(missing_ok=True)


def run(today: date, force: bool = False) -> str:
    global last_error
    last_error = _run(today, force)
    return last_error


def _run(today: date, force: bool) -> str:
    """Sauvegarde du jour (une seule fois par jour, sauf force). Renvoie un message d'erreur, ou une chaîne vide."""
    if not config.DB_PATH.exists():
        return ""
    dest = folder() / f"datarun-{today.isoformat()}.zip"
    try:
        if force or not dest.exists():
            _write(dest.name)
            _prune()
    except (OSError, sqlite3.Error, RuntimeError) as e:
        return f"Sauvegarde impossible : {e}"
    conn = storage.connect(config.DB_PATH)
    try:
        extra = storage.get_setting(conn, COPY_DIR)
    finally:
        conn.close()
    if extra:
        try:
            target = Path(extra) / dest.name
            if force or not target.exists():
                shutil.copy2(dest, target)
        except OSError:
            return f"Sauvegarde faite sur le PC, mais pas la copie : le dossier {extra} n'est pas accessible."
    return ""


def set_copy_dir(conn, path: str) -> str:
    """Enregistre le dossier de copie (vide = aucun). Renvoie un message d'erreur, ou une chaîne vide."""
    path = path.strip().strip('"')
    if path:
        p = Path(path)
        if not p.is_absolute() or not p.is_dir():
            return "Ce dossier n'existe pas. Colle son chemin complet, par exemple D:\\Sauvegardes."
        try:
            with tempfile.TemporaryFile(dir=p):
                pass
        except OSError:
            return "Je ne peux pas écrire dans ce dossier."
        if p.resolve() == folder().resolve():
            return "C'est déjà le dossier des sauvegardes : choisis-en un autre."
    storage.set_setting(conn, COPY_DIR, path)
    return ""


def restore(name: str, now: datetime) -> None:
    """Remet les données d'une sauvegarde. L'état actuel est sauvegardé juste avant, donc c'est réversible."""
    if not NAME.match(name) or not (folder() / name).is_file():
        raise ValueError("Cette sauvegarde n'existe plus.")
    with tempfile.TemporaryDirectory(dir=folder()) as tmp:
        with zipfile.ZipFile(folder() / name) as z:
            members = set(z.namelist())
            if "datarun.db" not in members:
                raise ValueError("Cette sauvegarde est incomplète.")
            z.extract("datarun.db", tmp)
            route = z.read("parcours.json") if "parcours.json" in members else None
        src = sqlite3.connect(Path(tmp) / "datarun.db")
        try:
            if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Cette sauvegarde est abîmée.")
            _write(f"datarun-{now:%Y-%m-%d}-avant-restauration-{now:%H%M%S}.zip")
            live = sqlite3.connect(config.DB_PATH, timeout=20)
            try:
                src.backup(live)
            finally:
                live.close()
        finally:
            src.close()
    target = config.DATA_DIR / "parcours.json"
    if route is None:
        target.unlink(missing_ok=True)
    else:
        target.write_bytes(route)
    from datarun import course_profile
    course_profile._reset()
    storage.connect(config.DB_PATH).close()      # recrée les tables plus récentes que la sauvegarde
