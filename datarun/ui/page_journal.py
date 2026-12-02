"""Page « Séances » : toutes les sorties (Garmin + saisies à la main), ressenti, ajout manuel."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from nicegui import ui

from datarun import adapt, analytics, bilan, journal, storage
from datarun.models import DoneSession
from datarun.ui import technique_view as tv, theme

SPORT_FR = {"course": "Course", "muscu": "Muscu", "natation": "Natation", "autre": "Autre"}
ZONE_COLORS = theme.ZONES


def _type_label(conn, s: DoneSession) -> str:
    r = conn.execute("SELECT type_key, name FROM activities WHERE id=?", (s.activity_ids[0],)).fetchone()
    if not r:
        return SPORT_FR.get(s.sport, s.sport)
    return journal.TYPE_LABEL.get(r["type_key"], SPORT_FR.get(s.sport, "Autre"))


def zones_bar(z: tuple[float, ...]) -> str:
    tot = sum(z)
    if tot <= 0:
        return '<span class="dr-faint dr-small">Pas de données cardio</span>'
    parts = "".join(f'<div title="Z{i + 1} : {m:.0f} min" style="width:{m / tot * 100:.2f}%;background:{ZONE_COLORS[i]}">'
                    f"</div>" for i, m in enumerate(z) if m > 0)
    return f'<div style="display:flex;height:6px;width:100%;border-radius:99px;overflow:hidden">{parts}</div>'


def session_form(conn, today_fn, on_saved) -> None:
    """Formulaire d'ajout d'une séance faite (sans montre, oubli de synchro, renfo, vélo…)."""
    gears = [g for g in journal.list_gear(conn) if not g.retired]
    v = {"rpe": 4}
    with ui.column().classes("gap-2 w-full"):
        with ui.row().classes("w-full gap-2 no-wrap"):
            d = ui.input("Date", value=today_fn().isoformat()).props("outlined dense type=date").classes("w-1/2")
            h = ui.input("Heure", value="18:00").props("outlined dense type=time").classes("w-1/2")
        typ = ui.select(list(journal.MANUAL_TYPES), value="Course sur route", label="Type") \
            .props("outlined dense").classes("w-full")
        with ui.row().classes("w-full gap-2 no-wrap"):
            dur = ui.number("Durée", value=45, min=1, max=1440, suffix="min").props("outlined dense").classes("w-1/3")
            dist = ui.number("Distance", value=None, min=0, max=300, step=0.1, suffix="km") \
                .props("outlined dense").classes("w-1/3")
            dp = ui.number("D+", value=None, min=0, max=10000, suffix="m").props("outlined dense").classes("w-1/3")
        ui.label("Effort perçu (1 très facile, 10 maximal)").classes("dr-label mt-1")
        with ui.row().classes("w-full items-center no-wrap gap-3"):
            lab = ui.label("4").classes("dr-num n-m dr-ocre").style("min-width:40px")
            ui.slider(min=1, max=10, step=1, value=4,
                      on_change=lambda e: (v.__setitem__("rpe", int(e.value)), lab.set_text(str(int(e.value))))) \
                .props("markers snap").classes("w-full")
        with ui.row().classes("w-full gap-2 no-wrap"):
            feel = ui.select(journal.FEELINGS, value="Bien", label="Ressenti").props("outlined dense").classes("w-1/2")
            hr = ui.number("FC moyenne", value=None, min=40, max=220, suffix="bpm").props("outlined dense") \
                .classes("w-1/2")
        gear = ui.select({g.id: g.name for g in gears}, value=None, label="Chaussures (facultatif)", clearable=True) \
            .props("outlined dense").classes("w-full") if gears else None
        com = ui.textarea("Commentaire").props("outlined dense autogrow").classes("w-full")

        def save():
            try:
                start = datetime.combine(date.fromisoformat(d.value), time.fromisoformat(h.value or "12:00"))
            except ValueError:
                ui.notify("Date ou heure invalide", type="negative")
                return
            if not dur.value:
                ui.notify("Indique la durée", type="negative")
                return
            journal.add_manual_session(conn, start, journal.MANUAL_TYPES[typ.value], float(dur.value),
                                       float(dist.value or 0), float(dp.value or 0), v["rpe"], hr.value or None,
                                       feeling=feel.value, comment=com.value or "",
                                       gear_id=gear.value if gear else None)
            msgs = adapt.match_sessions(conn, today_fn())
            ui.notify("Séance ajoutée" + (f". {msgs[0]}" if msgs else ""), type="positive")
            on_saved()

        theme.btn("Ajouter la séance", save).classes("mt-2")


def build(conn_factory, today_fn) -> None:
    @ui.page("/journal")
    def journal_page(ajout: str | None = None, seance: int | None = None):
        conn = conn_factory()
        st = {"days": 60, "sport": "Tout"}

        def open_add():
            with ui.dialog() as dlg, ui.card().classes("p-5").style("width:100%;max-width:520px"):
                ui.label("Ajouter une séance faite").classes("dr-h mb-2")
                ui.label("Pour une séance sans montre, un renfo, du vélo… Elle compte dans ta charge et valide la "
                         "séance prévue du même jour.").classes("dr-muted dr-small mb-2")
                session_form(conn, today_fn, lambda: (dlg.close(), listing.refresh(), stats.refresh()))
            dlg.open()

        def detail(s: DoneSession):
            meta = journal.get_meta(conn, s.group_id) or journal.SessionMeta(s.group_id)
            gears = {g.id: g.name for g in journal.list_gear(conn) if not g.retired}
            manual = s.group_id < 0
            with ui.dialog() as dlg, ui.card().classes("p-5 gap-2").style("width:100%;max-width:640px"):
                ui.label(f"{_type_label(conn, s)}, {s.day:%d/%m/%Y} à {s.start:%H:%M}").classes("dr-label")
                ui.label(f"{s.duration_min:.0f} min" + (f", {s.distance_km:.1f} km" if s.distance_km else "")
                         + (f", {s.dplus_m:.0f} m D+" if s.dplus_m else "")).classes("dr-h")
                with ui.column().classes("w-full gap-0"):
                    tv.bilan_body(bilan.make(conn, s))
                    ui.label("Temps par zone cardio").classes("dr-label mt-4 mb-2")
                    ui.html(zones_bar(s.hr_zone_min), sanitize=False).classes("w-full")
                    if s.sport == "course":
                        tv.tech_body(conn, s)
                ui.label("Ton ressenti").classes("dr-label mt-3")
                rpe = ui.slider(min=1, max=10, step=1, value=meta.rpe or 4).props("markers snap label-always")
                feel = ui.select(journal.FEELINGS, value=meta.feeling, label="Ressenti", clearable=True) \
                    .props("outlined dense").classes("w-full")
                g = ui.select(gears, value=meta.gear_id, label="Chaussures", clearable=True) \
                    .props("outlined dense").classes("w-full") if gears else None
                com = ui.textarea("Commentaire", value=meta.comment).props("outlined dense autogrow").classes("w-full")

                def save():
                    journal.save_meta(conn, s.group_id, rpe=int(rpe.value), feeling=feel.value,
                                      comment=com.value or "", gear_id=g.value if g else meta.gear_id)
                    dlg.close()
                    listing.refresh()

                def delete():
                    journal.delete_manual_session(conn, s.group_id)
                    dlg.close()
                    listing.refresh()
                    stats.refresh()

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Enregistrer", save)
                    if s.sport == "course":
                        theme.btn("Analyse complète", lambda: ui.navigate.to(f"/debrief?seance={s.group_id}"), "ghost")
                    theme.btn("Fermer", dlg.close, "ghost")
                    if manual:
                        theme.btn("Supprimer", delete, "danger")
            dlg.open()

        @ui.refreshable
        def stats():
            today = today_fn()
            first = today.replace(day=1)
            runs = [s for s in storage.get_done_sessions(conn, first, today) if s.sport == "course"]
            done, total = analytics.regularity(conn, today)
            with ui.element("div").classes("dr-grid three"):
                for big, small in (
                        (f"{sum(s.distance_km for s in runs):.0f}", "km de course ce mois-ci"),
                        (f"{sum(s.dplus_m for s in runs):.0f}", "mètres de D+ ce mois-ci"),
                        (f"{done}/{total}" if total else "–", "séances du plan réalisées")):
                    with theme.panel():
                        ui.label(big).classes("dr-num n-l dr-ocre")
                        ui.label(small).classes("dr-label mt-2")

        @ui.refreshable
        def listing():
            today = today_fn()
            sessions = storage.get_done_sessions(conn, today - timedelta(days=st["days"] - 1), today)
            if st["sport"] != "Tout":
                key = {"Course": "course", "Muscu": "muscu", "Natation": "natation", "Autre": "autre"}[st["sport"]]
                sessions = [s for s in sessions if s.sport == key]
            metas = journal.all_meta(conn)
            planned = {p.done_group_id: p for p in storage.get_planned(conn, today - timedelta(days=st["days"]), today)
                       if p.done_group_id}
            with theme.panel():
                if not sessions:
                    ui.label("Aucune séance sur cette période.").classes("dr-h2")
                    ui.label("Synchronise Garmin depuis la page Aujourd'hui ou ajoute une séance à la main.") \
                        .classes("dr-muted dr-small mt-1")
                for s in reversed(sessions):
                    m = metas.get(s.group_id)
                    p = planned.get(s.group_id)
                    row = ui.element("div").classes("dr-row cursor-pointer")
                    row.on("click", lambda _=None, s=s: detail(s))
                    with row:
                        with ui.column().classes("gap-0").style("min-width:58px"):
                            ui.label(f"{s.day:%d/%m}").classes("dr-tab").style("font-weight:700")
                            ui.label(f"{s.start:%H:%M}").classes("dr-faint dr-small dr-tab")
                        with ui.column().classes("gap-1 grow").style("min-width:0"):
                            title = _type_label(conn, s) + (f", prévu : {p.title}" if p else "")
                            ui.label(title).classes("dr-h2 ellipsis")
                            bits = [f"{s.duration_min:.0f} min"]
                            if s.distance_km:
                                bits.append(f"{s.distance_km:.1f} km")
                            if s.dplus_m:
                                bits.append(f"{s.dplus_m:.0f} m D+")
                            if s.sport == "course" and s.distance_km:
                                bits.append(f"{analytics.pace_str(s.duration_min / s.distance_km)}/km")
                            ui.label(", ".join(bits)).classes("dr-muted dr-small")
                            ui.html(zones_bar(s.hr_zone_min), sanitize=False).classes("w-full").style("max-width:340px")
                        with ui.column().classes("gap-1 items-end"):
                            if m and m.rpe:
                                ui.html(theme.chip(f"Effort {m.rpe}/10"), sanitize=False)
                            if m and m.feeling:
                                ui.label(m.feeling).classes("dr-small dr-muted")
                            if s.group_id < 0:
                                ui.label("saisie").classes("dr-faint dr-small")

        with theme.page("Séances", "Mes séances", "Tout ce que tu as fait, synchronisé ou saisi à la main. "
                                                   "Touche une séance pour noter ton ressenti."):
            stats()
            with ui.row().classes("w-full items-center justify-between mt-5 mb-3 gap-3"):
                with ui.row().classes("gap-2 items-center"):
                    ui.toggle(["Tout", "Course", "Muscu", "Natation", "Autre"], value="Tout",
                              on_change=lambda e: (st.__setitem__("sport", e.value), listing.refresh())) \
                        .props("unelevated no-caps dense toggle-color=primary toggle-text-color=white")
                    ui.select({14: "14 jours", 30: "30 jours", 60: "60 jours", 180: "6 mois", 730: "2 ans"}, value=60,
                              on_change=lambda e: (st.__setitem__("days", e.value), listing.refresh())) \
                        .props("outlined dense")
                theme.btn("Ajouter une séance", open_add)
            listing()
        if ajout:
            open_add()
        elif seance is not None:
            r = conn.execute("SELECT day FROM activities WHERE group_id=?", (seance,)).fetchone()
            for s in storage.get_done_sessions(conn, date.fromisoformat(r["day"]), date.fromisoformat(r["day"])) if r else []:
                if s.group_id == seance:
                    detail(s)
