"""Synchronisation des activités Garmin et regroupement en séances."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from datarun import storage
from datarun.config import GROUP_GAP_MIN, TOKENS_DIR
from datarun.models import Activity

PAGE = 100


@dataclass
class SyncResult:
    new: int
    ok: bool
    message: str


def activity_from_garmin(raw: dict) -> Activity:
    zones = tuple(float(raw.get(f"hrTimeInZone_{i}") or 0) for i in range(1, 6))
    return Activity(
        id=int(raw["activityId"]),
        start=datetime.fromisoformat(raw["startTimeLocal"]),
        type_key=(raw.get("activityType") or {}).get("typeKey", "autre"),
        name=raw.get("activityName") or "",
        distance_m=float(raw.get("distance") or 0),
        duration_s=float(raw.get("duration") or 0),
        dplus_m=float(raw.get("elevationGain") or 0),
        avg_hr=raw.get("averageHR"),
        max_hr=raw.get("maxHR"),
        hr_zone_s=zones,
    )


def group_activities(acts: list[Activity]) -> dict[int, int]:
    """id → group_id : même jour, même famille de sport, écart ≤ GROUP_GAP_MIN."""
    mapping: dict[int, int] = {}
    prev: Activity | None = None
    gid = 0
    for a in sorted(acts, key=lambda a: a.start):
        if (prev is not None and a.start.date() == prev.start.date()
                and storage.sport_of(a.type_key) == storage.sport_of(prev.type_key)
                and a.start <= prev_end + timedelta(minutes=GROUP_GAP_MIN)):
            mapping[a.id] = gid
        else:
            gid = a.id
            mapping[a.id] = gid
        prev = a
        prev_end = a.start + timedelta(seconds=a.duration_s)
    return mapping


def sync(conn, client) -> SyncResult:
    from datarun import muscu, technique
    try:
        last = storage.last_activity_start(conn)
        first_time = storage.get_setting(conn, technique.BACKFILL) is None      # relire tout l'historique, une seule fois
        stop_before = last - timedelta(days=2) if last and not first_time else None
        fetched: list[Activity] = []
        start = 0
        while True:
            page = client.get_activities(start, PAGE)
            if not page:
                break
            acts = [activity_from_garmin(r) for r in page]
            fetched.extend(acts)
            technique.store(conn, page)
            start += len(page)
            if stop_before and min(a.start for a in acts) < stop_before:
                break
        new = storage.upsert_activities(conn, fetched)
        if fetched:
            days = {a.start.date() for a in fetched}
            touched = storage.get_activities(conn, min(days), max(days))
            storage.set_group_ids(conn, group_activities([a for a in touched if a.start.date() in days]))
        muscu.merge_watch(conn)
        storage.set_setting(conn, technique.BACKFILL, "1")
        storage.set_setting(conn, "last_sync", datetime.now().isoformat(timespec="seconds"))
        return SyncResult(new, True, f"{new} nouvelle(s) activité(s) Garmin" + _extras(conn, client))
    except Exception as e:  # réseau, jetons expirés, API Garmin…
        return SyncResult(0, False, f"Synchro Garmin impossible : {e}")


def _extras(conn, client) -> str:
    """Nuits et tours : un échec ici n'empêche pas la synchro des activités, mais il est dit."""
    from datarun import bilan, debrief, forme
    missing = ""
    for name, method, job in (("sommeil", "get_sleep_data", forme.sync), ("tours", "get_activity_splits", bilan.sync_laps),
                              ("courbes", "get_activity_details", debrief.sync)):
        if hasattr(client, method):
            try:
                job(conn, client, date.today())
            except Exception as e:
                missing += f". Données de {name} non récupérées ({e})"
    return missing


def login_client():
    from garminconnect import Garmin

    if not TOKENS_DIR.exists():
        raise RuntimeError("pas de jetons Garmin : lance d'abord « python garmin_connexion.py »")
    api = Garmin()
    try:
        api.login(str(TOKENS_DIR))
    except Exception as e:
        raise RuntimeError(f"{e} — relance « python garmin_connexion.py »") from e
    return api
