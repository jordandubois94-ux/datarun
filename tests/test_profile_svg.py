from datarun.ui.profile_svg import render_profile_svg


def test_marker_position():
    out = render_profile_svg(0.5)
    assert "km 40" in out and "left:max(16px, 50.00%)" in out


def test_bounds():
    assert "km 0" in render_profile_svg(-1)
    assert "km 80" in render_profile_svg(2)


def test_provisional_route_is_announced():
    assert "tracé provisoire" in render_profile_svg(0.2)
