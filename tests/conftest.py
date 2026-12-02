from datetime import datetime, timedelta

import pytest

from datarun import storage
from datarun.models import Activity


@pytest.fixture
def conn(tmp_path):
    c = storage.connect(tmp_path / "t.db")
    yield c
    c.close()


def make_activity(id, start, minutes, type_key="running", dplus=0, zones=(0, None, 0, 0, 0),
                  group_id=0, distance_km=None):
    """Fabrique une activité. zones en minutes ; None en Z2 = toute la durée en Z2."""
    if isinstance(start, str):
        start = datetime.fromisoformat(start)
    z = tuple(minutes if v is None else v for v in zones)
    return Activity(
        id=id, start=start, type_key=type_key, name="Course à pied",
        distance_m=(distance_km if distance_km is not None else minutes / 5) * 1000,
        duration_s=minutes * 60, dplus_m=dplus, avg_hr=140.0, max_hr=170.0,
        hr_zone_s=tuple(v * 60 for v in z), group_id=group_id or id,
    )


def garmin_raw(id, start, minutes, type_key="running", dplus=0, hr=True):
    """Dict au format Garmin get_activities."""
    d = {
        "activityId": id, "startTimeLocal": start, "activityType": {"typeKey": type_key},
        "activityName": "Course", "distance": minutes / 5 * 1000, "duration": minutes * 60,
        "elevationGain": dplus,
    }
    if hr:
        d.update({"averageHR": 140, "maxHR": 170, "hrTimeInZone_1": 0, "hrTimeInZone_2": minutes * 60,
                  "hrTimeInZone_3": 0, "hrTimeInZone_4": 0, "hrTimeInZone_5": 0})
    return d


class FakeGarmin:
    def __init__(self, raws, fail=False):
        self.raws = sorted(raws, key=lambda r: r["startTimeLocal"], reverse=True)
        self.fail = fail

    def get_activities(self, start, limit):
        if self.fail:
            raise ConnectionError("réseau indisponible")
        return self.raws[start:start + limit]
