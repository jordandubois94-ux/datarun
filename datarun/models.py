"""Objets métier."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime

KINDS = {"club", "footing", "recup", "cotes", "seuil_montee", "tapis_incline", "sortie_longue",
         "sortie_dplus", "muscu", "course", "natation"}
INTENSITIES = {"facile", "modere", "dur", "course"}
STATUSES = {"prevue", "faite", "ratee", "remplacee"}
HARD = {"dur", "course"}
RUNNING_KINDS = KINDS - {"muscu", "natation"}
ENVIES = {None, "cuit", "ok", "frais", "montagne", "presse"}


@dataclass
class Activity:
    id: int
    start: datetime
    type_key: str
    name: str
    distance_m: float
    duration_s: float
    dplus_m: float
    avg_hr: float | None
    max_hr: float | None
    hr_zone_s: tuple[float, float, float, float, float]
    group_id: int = 0


@dataclass
class DoneSession:
    group_id: int
    day: date
    start: datetime
    sport: str
    duration_min: float
    distance_km: float
    dplus_m: float
    hr_zone_min: tuple[float, ...]
    activity_ids: list[int] = field(default_factory=list)


@dataclass
class PlannedSession:
    id: int | None
    day: date
    week: int
    phase: str
    kind: str
    title: str
    duration_min: int
    dplus_m: int
    intensity: str
    description: str = ""
    status: str = "prevue"
    source: str = "plan"
    done_group_id: int | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["day"] = self.day.isoformat()
        return d


@dataclass
class CheckIn:
    day: date
    forme: int = 3
    fatigue: int = 3
    sommeil: int = 3
    douleur: str | None = None
    temps_dispo_min: int | None = None
    envie: str | None = None


@dataclass
class PlanChange:
    author: str
    reason: str
    session_id: int | None
    before: dict | None
    after: dict | None
    forced: bool = False
    created_at: datetime | None = None
    id: int | None = None
