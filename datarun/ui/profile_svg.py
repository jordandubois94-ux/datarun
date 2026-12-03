"""La montagne de la page d'accueil : le profil de la course dont la crête s'allume en rouge au fil de la prépa.

La silhouette est un SVG étiré sur toute la largeur ; les textes et le marqueur sont en HTML par-dessus."""
from __future__ import annotations

from datarun.config import RACE_KM
from datarun.course_profile import altitude_at, is_provisional, places
from datarun.ui.theme import FEU, smooth_path

W, H = 1600, 340
ALT_MIN, ALT_MAX = 250, 1500


def _y(alt: float) -> float:
    return H - (alt - ALT_MIN) / (ALT_MAX - ALT_MIN) * (H - 40)


def _silhouette() -> str:
    pts = [(k / RACE_KM * W, _y(altitude_at(k))) for k in range(RACE_KM + 1)]
    return f"{smooth_path(pts)}L{W} {H + 5}L0 {H + 5}Z"


def render_profile_svg(progress: float) -> str:
    progress = min(max(progress, 0.0), 1.0)
    km = progress * RACE_KM
    x, y = progress * 100, _y(altitude_at(km)) / H * 100
    front = _silhouette()
    line = front[:front.rindex(f"L{W} {H + 5}")]
    label = f"Tu es ici, km {round(km)}"
    side = f"left:calc({max(x, 1.2):.2f}% + 20px)" if progress < 0.6 else f"right:calc({100 - x:.2f}% + 20px)"
    tags = "".join(
        f'<div class="lieu" style="left:{p["km"] / RACE_KM * 100:.2f}%;top:{_y(altitude_at(p["km"])) / H * 100 - 1:.2f}%">'
        f'{p["nom"]}</div>'
        for p in places() if p["nom"] in ("Schnepfenried", "Vue des Alpes", "Saint-Amarin", "Oderen")
        and p["km"] is not None and abs(p["km"] - km) > 13)
    note = ", tracé provisoire" if is_provisional() else ""
    return f"""<div class="drh" role="img" aria-label="Profil de la course{note}. {label}.">
 <svg viewBox="0 0 {W} {H}" preserveAspectRatio="none">
  <defs><linearGradient id="dr-sol" x1="0" y1="0" x2="0" y2="1"><stop offset=".15" stop-color="#2d2f35"/><stop offset="1" stop-color="#15161a"/></linearGradient>
   <linearGradient id="dr-fait-c" x1="0" y1="0" x2="0" y2="1"><stop offset=".1" stop-color="{FEU}" stop-opacity=".75"/><stop offset="1" stop-color="{FEU}" stop-opacity=".06"/></linearGradient>
   <linearGradient id="dr-ligne" x1="0" x2="1" y1="0" y2="0"><stop offset="{progress:.3f}" stop-color="{FEU}"/><stop offset="{min(progress + .3, 1):.3f}" stop-color="#6d6f78"/></linearGradient>
   <clipPath id="dr-fait"><rect x="0" y="0" width="{progress * W:.1f}" height="{H}"/></clipPath></defs>
  <path d="{front}" fill="url(#dr-sol)"/>
  <path d="{front}" fill="url(#dr-fait-c)" clip-path="url(#dr-fait)"/>
  <path class="crete" d="{line}" pathLength="1" fill="none" stroke="url(#dr-ligne)" stroke-width="2.4" vector-effect="non-scaling-stroke"/>
 </svg>{tags}
 <div class="me" style="left:max(16px, {x:.2f}%);top:{y:.2f}%"></div>
 <div class="tag" style="{side};top:calc({y:.2f}% - 52px)">{label}</div>
</div>"""
