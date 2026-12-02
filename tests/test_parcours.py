import re

import pytest

from datarun import anatomie, course_profile as cp
from datarun.config import RACE_KM
from datarun.sante import ZONES


@pytest.fixture(autouse=True)
def isolated_route(tmp_path, monkeypatch):
    monkeypatch.setattr(cp, "USER_ROUTE", tmp_path / "parcours.json")
    cp._reset()
    yield
    cp._reset()


def gpx(pts, ele=True):
    body = "".join(f'<trkpt lat="{b}" lon="{a}">{f"<ele>{c}</ele>" if ele else ""}</trkpt>' for a, b, c, _ in pts)
    return (f'<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{body}'
            f'</trkseg></trk></gpx>').encode()


def test_provisional_route_matches_official_figures():
    assert cp.is_provisional()
    assert abs(cp.route()["km_mesures"] - 79.9) < 2
    assert 3200 <= cp.total_dplus() <= 3900
    assert cp.profile()[-1][0] == RACE_KM


def test_route_visits_places_in_announced_order():
    km = {p["nom"]: p["km"] for p in cp.places()}
    assert km["Schnepfenried"] < km["Vue des Alpes"] < km["Saint-Amarin"] < km["Oderen"]


def test_altitudes_agree_with_terrain():
    pts = cp.route()["pts"][::100]
    assert sum(abs(cp.ground(a, b) - c) for a, b, c, _ in pts) / len(pts) < 25


def test_import_gpx_replaces_route_then_can_be_removed():
    pts = cp.route()["pts"]
    info = cp.import_gpx(gpx(pts))
    assert not cp.is_provisional() and 78 < info["km"] < 82
    cp.remove_import()
    assert cp.is_provisional()


def test_import_gpx_without_elevation_uses_terrain():
    cp.import_gpx(gpx(cp.route()["pts"], ele=False))
    assert 3000 <= cp.total_dplus(10) <= 4500


@pytest.mark.parametrize("data, msg", [
    (b"pas du xml", "illisible"),
    (b"<gpx></gpx>", "moins de 50 points"),
    (b'<!DOCTYPE a [<!ENTITY x "y">]><gpx/>', "refus"),
    ('<?xml version="1.0" encoding="utf-16"?><!DOCTYPE a [<!ENTITY x "y">]><gpx/>'.encode("utf-16"), "refus"),
])
def test_bad_files_are_refused_with_a_clear_message(data, msg):
    with pytest.raises(ValueError, match=msg):
        cp.import_gpx(data)
    assert cp.is_provisional()


def test_gpx_elsewhere_or_too_short_is_refused():
    pts = cp.route()["pts"]
    with pytest.raises(ValueError, match="sort de la zone"):
        cp.import_gpx(gpx([(a - 4, b, c, k) for a, b, c, k in pts]))
    with pytest.raises(ValueError, match="pas le 80 km"):
        cp.import_gpx(gpx(pts[:600]))


# ---- corps 3D

def test_every_zone_can_be_reached_on_the_body():
    assert {v[2] for v in anatomie.STRUCTURES.values()} == set(ZONES)


def test_every_structure_has_a_mesh_on_both_sides_when_relevant():
    import json
    meta = json.loads((anatomie.STATIC / "anatomie" / "corps.json").read_text(encoding="utf-8"))
    have = {}
    for p in meta["parts"]:
        have.setdefault(p["k"], set()).add(p["s"])
    for k, v in anatomie.STRUCTURES.items():
        assert k in have, k
        if ZONES[v[2]][1]:
            assert {"droit", "gauche"} <= have[k], k


def test_every_structure_has_a_credited_image():
    im = anatomie.images()
    for k in anatomie.STRUCTURES:
        assert k in im, k
        assert (anatomie.STATIC / "anatomie" / "img" / f"{k}.webp").exists(), k
        assert im[k]["auteur"] and im[k]["licence"] and re.match(r"https://", im[k]["page"]), k
