// DATARUN — plan modifiable : cliquer une séance, la glisser vers un autre jour, cliquer un jour pour ajouter.
// Événements NiceGUI : dr_plan_open {id}, dr_plan_add {day}, dr_plan_move {id, day}.
(() => {
  if (window.drPlan) return;
  window.drPlan = true;
  let drag = null;
  const day = (e) => e.target.closest?.(".dr-day[data-day]");
  const clear = () => document.querySelectorAll(".dr-day.drop").forEach((d) => d.classList.remove("drop"));

  document.addEventListener("click", (e) => {
    const s = e.target.closest?.(".dr-ses[data-id]");
    if (s) return window.emitEvent("dr_plan_open", { id: +s.dataset.id });
    const d = day(e);
    if (d && d.dataset.open) window.emitEvent("dr_plan_add", { day: d.dataset.day });
  });
  document.addEventListener("dragstart", (e) => {
    const s = e.target.closest?.(".dr-ses[draggable=true]");
    if (!s) return;
    drag = { id: +s.dataset.id, from: s.closest(".dr-day").dataset.day };
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", s.textContent.trim());
    s.classList.add("dragging");
  });
  document.addEventListener("dragover", (e) => {
    const d = drag && day(e);
    if (!d || !d.dataset.open) return clear();
    e.preventDefault();
    if (!d.classList.contains("drop")) { clear(); d.classList.add("drop"); }
  });
  document.addEventListener("drop", (e) => {
    const d = drag && day(e);
    if (!d || !d.dataset.open) return;
    e.preventDefault();
    if (d.dataset.day !== drag.from) window.emitEvent("dr_plan_move", { id: drag.id, day: d.dataset.day });
  });
  document.addEventListener("dragend", () => {
    document.querySelectorAll(".dr-ses.dragging").forEach((s) => s.classList.remove("dragging"));
    clear();
    drag = null;
  });
})();
