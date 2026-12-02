"""Remplit une base de démonstration avec un coureur inventé, pour essayer l'appli sans compte Garmin.

    .venv\\Scripts\\python.exe tools/demo.py
    (PowerShell)  $env:DATARUN_DATA="demo"; $env:DATARUN_TODAY="2027-01-27"; $env:DATARUN_PORT="8090"; .venv\\Scripts\\python.exe app.py

Rien ici ne vient d'une vraie personne. N'écrit que dans le dossier « demo ».
"""
import json
import math
import os
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent.parent
os.environ["DATARUN_DATA"] = str(ROOT / "demo")
sys.path.insert(0, str(ROOT))

from datarun import adapt, bilan, config, courses, forme, garmin_sync, plan_engine as pe, storage, technique  # noqa: E402
from datarun.bilan import Tour  # noqa: E402
from datarun.models import Activity  # noqa: E402

TODAY = date(2027, 1, 27)
rnd = random.Random(7)


def add(conn, i, start, minutes, km, up, hr, zones, name="Course", typ="running", laps=None, stream=False, **tech):
    z = [minutes * 60 * x / sum(zones) for x in zones]
    storage.upsert_activities(conn, [Activity(i, start, typ, name, km * 1000, minutes * 60, up, hr, hr + 16, tuple(z), i)])
    technique.store(conn, [{"activityId": i, "averageRunningCadenceInStepsPerMinute": 168 + rnd.uniform(-3, 3), "avgStrideLength": km * 1e5 / minutes / 168,
                            "elevationLoss": up * rnd.uniform(0.95, 1.05), **tech}])
    if laps:
        bilan.save_laps(conn, i, laps)
    if stream:
        save_stream(conn, i, laps)


def save_stream(conn, i, laps):
    c = {k: [] for k in ("t", "d", "v", "hr", "cad", "alt", "lat", "lon")}
    t = d = 0.0
    hr, v = 110.0, 0.0
    for lap in laps:
        goal_v, goal_hr, end = lap.km / lap.sec * 3600, lap.hr + 5, t + lap.sec
        while t < end - 1:
            v += (goal_v - v) * 0.45
            hr += (goal_hr - hr) * 0.07
            a = d / 400 * 2 * math.pi
            for k, x in zip(c, (round(t, 1), round(d, 1), round(v + rnd.uniform(-.25, .25), 2), round(hr + rnd.uniform(-1.5, 1.5)), round(160 + v * 1.1 + rnd.uniform(-2, 2)),
                                round(60 + 3 * math.sin(a), 1), 48.9 + 0.0007 * math.sin(a) * (1.6 if abs(math.sin(a)) < .9 else 1.5), 2.2 + 0.0006 * math.cos(a))):
                c[k].append(x)
            t, d = t + 5, d + v / 3.6 * 5
    info = {"zones": [120, 135, 150, 165, 180], "rpe": 70, "feel": 75, "kcal": 640, "elapsed": t + 60, "meteo": {"temp": 6, "vent": 9, "humidite": 80, "ciel": "quelques nuages"}}
    conn.execute("INSERT OR REPLACE INTO streams (activity_id, data, info) VALUES (?,?,?)", (i, json.dumps(c), json.dumps(info)))
    conn.commit()


def main() -> None:
    config.DATA_DIR.mkdir(exist_ok=True)
    config.DB_PATH.unlink(missing_ok=True)
    conn = storage.connect(config.DB_PATH)
    d0, n = TODAY - timedelta(days=400), 1000
    for k in range(400):                                     # avant et pendant le plan : 4 à 5 sorties par semaine
        d, prog = d0 + timedelta(days=k), k / 400
        n += 1
        wd = d.weekday()
        if d >= TODAY or wd in (3, 5) or (wd == 1 and rnd.random() < .5):
            continue
        at = datetime(d.year, d.month, d.day, 18, 30)
        base = 6.15 - 0.75 * prog + rnd.uniform(-.15, .15)
        split = {"fastestSplit_5000": 1560 - 260 * prog + rnd.uniform(0, 60), "fastestSplit_1000": 275 - 40 * prog + rnd.uniform(0, 15), "vO2MaxValue": round(47 + 7 * prog)}
        if wd == 2:
            laps = [Tour(2.4, 840, 138)]
            fast = 265 - 35 * prog
            for r in range(6):
                laps += [Tour(1.0, fast + rnd.uniform(-2, 2), 172 + r), Tour(0.3, 120, 150)]
            laps[-1] = Tour(1.2, 460, 138)
            sec, km = sum(x.sec for x in laps), sum(x.km for x in laps)
            add(conn, n, at, sec / 60, km, 45, 158, (6, 22, 14, 34, 8), laps=laps, **split)
        elif wd == 6:
            mins = 80 + 70 * prog + rnd.uniform(-10, 15)
            km = mins / (base + .5)
            add(conn, n, at.replace(hour=9), mins, km, 180 + 700 * prog * rnd.uniform(.6, 1.2), 143, (14, 60, 20, 5, 1), typ="trail_running")
        elif wd == 4:
            add(conn, n, at, 55, 55 / (base - .45), 70, 157, (6, 30, 26, 34, 4), **split)
        else:
            add(conn, n, at, 46, 46 / base, 60, 137, (25, 68, 7, 0, 0))
    laps = [Tour(2.9, 1020, 136)]
    for s in range(2):                                        # la séance du jour, avec toutes ses courbes
        for r in range(5):
            laps.append(Tour(0.8, 184 + rnd.uniform(-1.5, 1.5), 171 + r + s))
            laps.append(Tour(0.2, 75, 158) if r < 4 else Tour(0.4, 170, 140) if s == 0 else Tour(1.4, 520, 134))
    add(conn, 5000, datetime(TODAY.year, TODAY.month, TODAY.day, 18, 45), sum(x.sec for x in laps) / 60, sum(x.km for x in laps), 38, 157, (9, 24, 12, 24, 4), laps=laps, stream=True,
        vO2MaxValue=54)
    add(conn, 4000, datetime(2026, 9, 20, 7, 0), 405, 41.5, 2300, 146, (20, 55, 20, 5, 0), name="Trail de montagne", typ="trail_running", elevationLoss=2300)
    for k in range(60):
        forme.save(conn, forme.Night(TODAY - timedelta(days=k), round(rnd.gauss(462, 35)), round(rnd.gauss(80, 8)), round(52 + rnd.gauss(0, 1.2))))
    storage.set_setting(conn, technique.BACKFILL, "1")
    storage.set_setting(conn, "last_sync", f"{TODAY}T20:30:00")
    acts = storage.get_activities(conn, d0, TODAY)
    storage.set_group_ids(conn, garmin_sync.group_activities(acts))
    pe.ensure_plan(conn)
    adapt.match_sessions(conn, TODAY)
    courses.liste(conn)
    cid, _ = courses.save(conn, courses.Course(None, "Trail des Crêtes (exemple)", date(2027, 3, 7), 35, 1500), TODAY)
    courses.put_in_plan(conn, cid, TODAY, force=True)
    print(f"Démo prête dans {config.DATA_DIR} : {len(acts)} sorties inventées.")


if __name__ == "__main__":
    main()
