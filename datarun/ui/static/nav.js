// Retour en arrière, fermeture des fenêtres et recherche dans tout le site.
(() => {
  if (window._drNav) return;
  window._drNav = true;

  // ---------- retour : on garde le chemin suivi dans cet onglet
  const KEY = "dr_chemin";
  const here = location.pathname + location.search;
  const meta = window.DR_PAGE || { nom: document.title, parent: ["/", "Ma journée"] };
  let path = [];
  try { path = JSON.parse(sessionStorage.getItem(KEY)) || []; } catch { path = []; }
  if (path.length > 1 && path[path.length - 2].u === here) path.pop();               // on vient de revenir
  else if (!path.length || path[path.length - 1].u !== here) {
    const top = path[path.length - 1];
    if (top && top.n === meta.nom && top.u.split("?")[0] === location.pathname) path[path.length - 1] = { u: here, n: meta.nom };   // autre séance, même page
    else path.push({ u: here, n: meta.nom });
  }
  path = path.slice(-30);
  const save = () => sessionStorage.setItem(KEY, JSON.stringify(path));
  save();
  const prev = path.length > 1 ? path[path.length - 2] : location.pathname !== "/" ? { u: meta.parent[0], n: meta.parent[1] } : null;

  function back() {
    if (!prev) return;
    if (path.length > 1) { path.pop(); save(); }
    location.href = prev.u;
  }

  // ---------- fenêtres : une croix partout, et le bouton « précédent » du téléphone les ferme
  const open = () => [...document.querySelectorAll(".q-dialog")].filter((d) => d.querySelector(".q-card")).pop();
  function closeDialog() {
    const d = open();
    if (!d) return false;
    const stop = [...d.querySelectorAll("button")].find((b) => /^(fermer|annuler|laisser comme avant|garder|ne rien changer)$/i.test(b.textContent.trim()));
    if (stop) stop.click();
    else for (const t of ["keydown", "keyup"]) window.dispatchEvent(new KeyboardEvent(t, { key: "Escape", code: "Escape", keyCode: 27, which: 27, bubbles: true }));
    return true;
  }
  let guard = false;
  function scan() {
    const b = document.getElementById("dr-back");
    if (b && !b.dataset.ok) {
      b.dataset.ok = "1";
      if (prev) { b.querySelector("span").textContent = prev.n; b.hidden = false; b.setAttribute("aria-label", `Revenir à ${prev.n}`); }
    }
    for (const c of document.querySelectorAll(".q-dialog .q-card")) {
      if (c.querySelector(":scope > .dr-x")) continue;
      const x = document.createElement("button");
      x.type = "button"; x.className = "dr-x"; x.setAttribute("aria-label", "Fermer"); x.textContent = "×";
      c.append(x);
      if (!guard) { guard = true; history.pushState({ ...history.state, dr: 1 }, ""); }
    }
  }
  addEventListener("popstate", () => {
    if (!guard) return;
    guard = false;
    if (!document.getElementById("dr-search").hidden) { hide(); return; }
    if (!closeDialog()) history.back();                                              // la fenêtre était déjà fermée
  });

  // ---------- recherche
  const LIENS = [["Ma journée", "/"], ["Plan", "/plan"], ["Débrief", "/debrief"], ["Mon niveau", "/niveau"], ["Mes courses", "/courses"], ["Signaler une douleur", "/sante"]];
  let box, input, list, timer, seq = 0, sel = -1;
  const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt) e.textContent = txt; return e; };

  function row(i) {
    const a = el("a", "r");
    a.href = i.url; a.setAttribute("role", "option");
    a.append(el("b", "", i.titre));
    if (i.detail) a.append(el("small", "", i.detail));
    return a;
  }
  function render(groups, empty) {
    list.replaceChildren();
    sel = -1;
    for (const g of groups) {
      list.append(el("div", "g", g.groupe));
      for (const i of g.items) list.append(row(i));
    }
    if (empty) list.append(el("p", "", empty));
    if (groups.length && input.value.trim()) move(1);
  }
  function home() { render([{ groupe: "Raccourcis", items: LIENS.map(([titre, url]) => ({ titre, url })) }]); }
  function move(d) {
    const rows = [...list.querySelectorAll("a")];
    if (!rows.length) return;
    sel = (sel + d + rows.length) % rows.length;
    rows.forEach((r, i) => r.classList.toggle("on", i === sel));
    rows[sel].scrollIntoView({ block: "nearest" });
  }
  async function ask() {
    const q = input.value.trim(), n = ++seq;
    if (!q) { home(); return; }
    try {
      const r = await fetch(`/dr-api/recherche?q=${encodeURIComponent(q)}`);
      const data = await r.json();
      if (n !== seq) return;
      render(data, data.length ? "" : `Rien pour « ${q} ». Essaie un autre mot : une date, un muscle, un exercice, une page.`);
    } catch { if (n === seq) render([], "La recherche ne répond pas. Vérifie que l'appli tourne encore sur le PC."); }
  }
  function show() {
    if (!box) return;
    box.hidden = false; document.documentElement.style.overflow = "hidden";
    input.value = ""; home(); input.focus();
  }
  function hide() { box.hidden = true; document.documentElement.style.overflow = ""; }

  function build() {
    box = el("div", "dr-search"); box.id = "dr-search"; box.hidden = true;
    const card = el("div", "card"), top = el("div", "top");
    card.setAttribute("role", "dialog"); card.setAttribute("aria-label", "Rechercher dans le site");
    input = el("input"); input.type = "search"; input.placeholder = "Une page, une date, un muscle, un exercice…"; input.autocomplete = "off"; input.spellcheck = false;
    input.setAttribute("aria-label", "Rechercher");
    const close = el("button", "", "Fermer"); close.type = "button"; close.onclick = hide;
    list = el("div", "list"); list.setAttribute("role", "listbox");
    top.append(input, close); card.append(top, list); box.append(card); document.body.append(box);
    box.addEventListener("click", (e) => { if (e.target === box) hide(); });
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(ask, 130); });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); move(e.key === "ArrowDown" ? 1 : -1); }
      else if (e.key === "Enter") { const r = list.querySelectorAll("a")[Math.max(sel, 0)]; if (r) location.href = r.href; }
      else if (e.key === "Escape") { e.stopPropagation(); hide(); }
    });
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest("#dr-back, .dr-x, [data-search]");
    if (!t) return;
    if (t.id === "dr-back") back();
    else if (t.classList.contains("dr-x")) closeDialog();
    else show();
  });
  addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable;
    if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) { e.preventDefault(); box.hidden ? show() : hide(); }
  });

  build();
  scan();
  if ("serviceWorker" in navigator && isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
  new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
})();
