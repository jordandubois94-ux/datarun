"""Boutons « Envoyer sur ma montre » / « Retirer » et fenêtre de réglage de la séance."""
from __future__ import annotations

from datetime import date

from nicegui import run, ui

from datarun import garmin_sync, montre, storage
from datarun.config import DB_PATH
from datarun.models import PlannedSession
from datarun.montre import Seance
from datarun.ui import theme


def _send(s: Seance, jour: date, planned_id: int | None) -> str:
    conn = storage.connect(DB_PATH)
    try:
        montre.envoyer(conn, garmin_sync.login_client(), s, jour, planned_id)
        return ""
    except ValueError as e:
        return str(e)
    except Exception as e:
        return f"Garmin n'a pas accepté l'envoi : {e}"
    finally:
        conn.close()


def _remove(eid: int) -> str:
    conn = storage.connect(DB_PATH)
    try:
        montre.retirer(conn, garmin_sync.login_client(), eid)
        return ""
    except Exception as e:
        return f"Je n'ai pas pu la retirer de Garmin : {e}"
    finally:
        conn.close()


async def remove(e: montre.Envoi, on_change) -> None:
    n = ui.notification("Je la retire de Garmin…", spinner=True, timeout=None)
    err = await run.io_bound(_remove, e.id)
    n.dismiss()
    ui.notify(err or "Retirée. Elle quittera la montre à la prochaine synchro.", type="negative" if err else "positive", multi_line=True)
    on_change()


def editor(conn, s: Seance, jour: date, planned_id: int | None, today_fn, on_change) -> None:
    """Réglage de la séance avant l'envoi."""
    v = {"jour": jour}
    with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:560px;width:100%"):
        ui.label("Envoyer sur ma montre").classes("dr-h")

        def put(k, conv=lambda x: x):
            def f(e):
                setattr(s, k, conv(e.value))
                preview.refresh()
            return f

        num = lambda x: float(x or 0)  # noqa: E731

        def number(lab, k, suffix="", lo=0, hi=1000, step=1, w="w-1/2"):
            ui.number(lab, value=getattr(s, k), min=lo, max=hi, step=step, suffix=suffix, on_change=put(k, num)).props("outlined dense").classes(w)

        @ui.refreshable
        def preview():
            bad = montre.check(s)
            with ui.column().classes("w-full gap-1 mt-1").style("background:var(--voile);border-radius:14px;padding:14px 18px"):
                for x in bad or montre.resume(s):
                    ui.label(x).classes("dr-small" + (" dr-red" if bad else ""))
                if not bad:
                    ui.label(f"Environ {montre.duree(s):.0f} min").classes("dr-muted dr-small")

        @ui.refreshable
        def fields():
            ui.toggle({False: "Sortie continue", True: "Fractionné"}, value=s.fractionne, on_change=lambda e: (setattr(s, "fractionne", e.value), fields.refresh(), preview.refresh())) \
                .props("unelevated no-caps toggle-color=primary toggle-text-color=white")
            with ui.row().classes("w-full gap-2 no-wrap"):
                number("Échauffement", "echauff", "min", 0, 120, 5)
                number("Retour au calme", "retour", "min", 0, 120, 5)
            if not s.fractionne:
                number("Durée", "duree", "min", 3, 900, 5, "w-full")
            else:
                with ui.row().classes("w-full gap-2 no-wrap"):
                    ui.number("Répétitions", value=s.reps, min=1, max=40, on_change=put("reps", lambda x: int(x or 0))).props("outlined dense").classes("w-1/2")
                    ui.number("Séries", value=s.series, min=1, max=10, on_change=lambda e: (setattr(s, "series", int(e.value or 1)), preview.refresh(), entre.set_visibility(s.series > 1))) \
                        .props("outlined dense").classes("w-1/2")
                for lab, k in (("Effort", "effort"), ("Récup", "recup")):
                    with ui.row().classes("w-full gap-2 no-wrap"):
                        box = ui.number(lab, value=getattr(s, k), min=0, on_change=put(k, num)).props("outlined dense").classes("w-1/2")
                        ui.select(montre.UNITES, value=getattr(s, k + "_u"), label="Unité", on_change=put(k + "_u")).props("outlined dense").classes("w-1/2") \
                            .on_value_change(lambda e, b=box: b.set_enabled(e.value != "tour"))
                        box.set_enabled(getattr(s, k + "_u") != "tour")
                with ui.element("div").classes("w-full") as entre:
                    number("Pause entre les séries", "entre", "min", 0.1, 60, 0.5, "w-full")
                entre.set_visibility(s.series > 1)
            ui.label("Cible pendant l'effort" if s.fractionne else "Cible").classes("dr-label mt-1")

            def new_target(e):
                s.cible = e.value
                s.bas, s.haut = {"allure": (236, 244), "cardio": (130, 157)}.get(e.value, (None, None))
                fields.refresh()
                preview.refresh()

            ui.toggle(montre.CIBLES, value=s.cible, on_change=new_target).props("unelevated no-caps toggle-color=primary toggle-text-color=white")
            if s.cible != "aucune":
                pace = s.cible == "allure"
                with ui.row().classes("w-full gap-2 no-wrap"):
                    for lab, k in ((("Au plus vite", "bas"), ("Au plus lent", "haut")) if pace else (("Au moins", "bas"), ("Au plus", "haut"))):
                        val = getattr(s, k)
                        ui.input(lab, value=montre.mmss(val) if pace and val else f"{val:.0f}" if val else "",
                                 on_change=put(k, montre.sec_km if pace else lambda x: float(x) if str(x).strip().isdigit() else None)) \
                            .props(f'outlined dense suffix="{"/km" if pace else "bpm"}"' + ("" if pace else " inputmode=numeric")).classes("w-1/2")
                ui.label("La montre vibre quand tu sors de la cible.").classes("dr-muted dr-small")

        def read():
            r = montre.comprendre(text.value or "", s)
            if not r:
                ui.notify("Je n'ai pas compris. Écris par exemple : 2 x 5 x 600 m, récup 200 m, allure 4'00", type="warning", multi_line=True)
                return
            for k, x in r.__dict__.items():
                setattr(s, k, x)
            fields.refresh()
            preview.refresh()

        ui.input("Nom sur la montre", value=s.nom, on_change=put("nom", lambda x: x or "")).props("outlined dense maxlength=60").classes("w-full")
        if planned_id is None:
            ui.input("Jour", value=jour.isoformat(), on_change=lambda e: v.__setitem__("jour", e.value)).props(f"outlined dense type=date min={today_fn().isoformat()}").classes("w-full")
        with ui.row().classes("w-full gap-2 no-wrap items-center"):
            text = ui.input("Ou écris ta séance", placeholder="2 x 5 x 600 m, récup 200 m, allure 4'00").props("outlined dense").classes("grow").on("keydown.enter", read)
            theme.btn("Remplir", read, "ghost")
        fields()
        preview()
        box = ui.column().classes("w-full gap-0")

        async def send():
            box.clear()
            try:
                d = date.fromisoformat(v["jour"]) if isinstance(v["jour"], str) else v["jour"]
                bad = montre.check(s) or ([] if d >= today_fn() else ["Choisis aujourd'hui ou un jour à venir."])
            except ValueError:
                bad = ["Choisis un jour."]
            err = bad[0] if bad else None
            if not err:
                go.set_enabled(False)
                go.set_text("Envoi…")
                err = await run.io_bound(_send, s, d, planned_id)
                go.set_enabled(True)
                go.set_text("Envoyer")
            if err:
                with box:
                    ui.label(err).classes("dr-alert bad mt-2")
                return
            dlg.close()
            ui.notify("Envoyée. Ouvre Garmin Connect sur ton téléphone pour synchroniser la montre.", type="positive", multi_line=True, timeout=8000)
            on_change()

        with ui.row().classes("gap-2 mt-2"):
            go = theme.btn("Envoyer", send)
            theme.btn("Annuler", dlg.close, "ghost")
    dlg.open()


def controls(conn, p: PlannedSession, today_fn, on_change, big: bool = True) -> None:
    """Envoyer ou retirer une séance du plan."""
    e = montre.envoi_de(conn, p.id)
    if e:
        changed = montre.changee(conn, e)
        with ui.row().classes("items-center gap-2"):
            ui.html(theme.chip("Sur ta montre" if not changed else "Modifiée depuis l'envoi", theme.SAPIN if not changed else theme.MIEL), sanitize=False)
            if changed and montre.possible(p, today_fn()):
                theme.btn("Renvoyer", lambda: editor(conn, montre.proposer(conn, p, today_fn()), p.day, p.id, today_fn, on_change))
            theme.btn("Retirer de la montre", lambda: remove(e, on_change), "ghost")
    elif montre.possible(p, today_fn()):
        theme.btn("Envoyer sur ma montre", lambda: editor(conn, montre.proposer(conn, p, today_fn()), p.day, p.id, today_fn, on_change), "" if big else "ghost")
