// DATARUN — corps humain 3D (Z-Anatomy / BodyParts3D) : survol = zoom + fiche illustrée, clic = « j'ai mal ici ».
// Envoie l'événement NiceGUI « dr_body_pick » {zone, side, structure, label}.
import * as THREE from "./vendor/three.module.min.js";

const LEVEL = { vert: 0x5fd08a, jaune: 0xffc928, orange: 0xff8a2b, rouge: 0xff4433 };
const HOT = new THREE.Color(0x2997ff);
const HOME = { x: 0, y: 0.86, z: 0 };
const BASE = { Muscle: [0xb4553f, 0.62], Os: [0xe9dfc8, 0.7], "Tendon / ligament": [0xe3d3bf, 0.5] };

// légère lueur de contour, commune à toutes les pièces
function rim(mat, color, power, strength) {
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.rimC = { value: new THREE.Color(color) };
    sh.fragmentShader = "uniform vec3 rimC;\n" + sh.fragmentShader.replace("#include <dithering_fragment>",
      `#include <dithering_fragment>
       float rimF = pow(1.0 - clamp(abs(dot(normalize(vNormal), normalize(vViewPosition))), 0.0, 1.0), ${power.toFixed(1)});
       gl_FragColor.rgb += rimC * rimF * ${strength.toFixed(2)};`);
  };
  return mat;
}

const SKIN_VS = `varying vec3 vN; varying vec3 vV; varying vec3 vP;
void main(){ vP = position; vec4 mv = modelViewMatrix * vec4(position,1.0); vN = normalMatrix * normal; vV = -mv.xyz;
 gl_Position = projectionMatrix * mv; }`;
const SKIN_FS = `varying vec3 vN; varying vec3 vV; varying vec3 vP; uniform float opaque; uniform float fade; uniform float t; uniform float head; uniform vec2 mouth;
void main(){
  vec3 n = normalize(vN); vec3 v = normalize(vV);
  float f = 1.0 - abs(dot(n, v));
  float light = 0.45 + 0.55 * clamp(dot(n, normalize(vec3(0.35, 0.6, 0.75))), 0.0, 1.0);
  if (abs(vP.x) < 0.052 && vP.y > 0.73 && vP.y < 0.872 && vP.z > 0.0) discard;
  float face = smoothstep(1.455, 1.53, vP.y);                      // la tête garde sa peau : on reconnaît un humain
  float ends = smoothstep(0.10, 0.03, vP.y) * 0.25;
  float sweep = exp(-pow((vP.y - mod(t * 0.22, 2.3) + 0.2) * 9.0, 2.0));
  vec3 glow = mix(vec3(0.50, 0.86, 0.80), vec3(0.93, 1.0, 0.95), pow(f, 3.0));
  float shellA = pow(f, 2.4) * 0.62 + 0.035 + ends * (0.30 * light + 0.08) + sweep * 0.10;
  float lips = smoothstep(0.019, 0.010, length((vP.xy - mouth) * vec2(0.62, 1.9))) * step(0.0, vP.z);
  float wrap = 0.16 + 0.98 * pow(clamp(dot(n, normalize(vec3(0.62, 0.62, 0.48))) * 0.5 + 0.5, 0.0, 1.0), 2.1);
  vec3 skin = mix(vec3(0.60, 0.335, 0.225), vec3(0.50, 0.19, 0.15), lips * 0.6) * wrap + vec3(0.45, 0.75, 0.70) * pow(f, 4.0) * 0.30;
  float body = max(opaque, face * head);
  vec3 c = mix(glow * (0.75 + 0.4 * light), skin, body);
  float a = mix(shellA * fade, 1.0, body);
  gl_FragColor = vec4(c, a);
  #include <colorspace_fragment>
}`;

export async function mount(elId, opts = {}) {
  const host = document.getElementById(elId);
  if (!host || host.dataset.mounted) return host && host._dr;
  host.dataset.mounted = "1";
  const base = new URL("./anatomie/", import.meta.url);
  const [meta, buf, cat] = await Promise.all([
    fetch(new URL("corps.json", base)).then((r) => r.json()),
    fetch(new URL("corps.bin", base)).then((r) => r.arrayBuffer()),
    fetch("/dr-api/anatomie.json").then((r) => r.json()),
  ]);
  if (!host.isConnected) return null;
  const load = host.querySelector(".dra-load");
  if (load) load.remove();

  const canvas = document.createElement("canvas");
  canvas.className = "dra-canvas";
  canvas.setAttribute("aria-label", "Corps humain en 3D");
  host.prepend(canvas);
  const card = host.querySelector(".dra-card");

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(26, 1, 0.02, 30);
  scene.add(new THREE.HemisphereLight(0xf5f5f7, 0x2c2c2e, 1.5));
  const key = new THREE.DirectionalLight(0xfff0da, 2.6);
  const fill = new THREE.DirectionalLight(0xbfd4ea, 0.9);
  scene.add(key, fill);

  // ---- géométrie
  const ext = [0, 1, 2].map((i) => meta.hi[i] - meta.lo[i]);
  const parts = [];
  let skin = null;
  const skinU = { opaque: { value: 0 }, fade: { value: 1 }, t: { value: 0 }, head: { value: 1 }, mouth: { value: new THREE.Vector2(0, 1.545) } };
  let shorts = null, hair = null;
  for (const p of meta.parts) {
    const q = new Uint16Array(buf, p.o, p.nv * 3);
    const pos = new Float32Array(p.nv * 3);
    for (let i = 0; i < pos.length; i++) pos[i] = meta.lo[i % 3] + (q[i] / 65535) * ext[i % 3];
    const bytes = p.nv * 6;
    const idx = new Uint32Array(buf, p.o + bytes + ((4 - (bytes % 4)) % 4), p.nf * 3);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    g.computeVertexNormals();
    g.computeBoundingSphere();
    if (p.k === "peau") {
      skin = new THREE.Mesh(g, new THREE.ShaderMaterial({ uniforms: skinU, vertexShader: SKIN_VS, fragmentShader: SKIN_FS,
        transparent: true, depthWrite: false }));
      skin.renderOrder = 5;
      scene.add(skin);
      continue;
    }
    if (p.k === "short") {
      shorts = new THREE.Mesh(g, rim(new THREE.MeshStandardMaterial({ color: 0x3a3a3c, roughness: 0.85, side: THREE.DoubleSide, transparent: true }),
        0xc7c7cc, 3.0, 0.25));
      shorts.renderOrder = 6;
      scene.add(shorts);
      continue;
    }
    if (p.k === "cheveux") {
      hair = new THREE.Mesh(g, rim(new THREE.MeshStandardMaterial({ color: 0x2b1a12, roughness: 0.75, side: THREE.DoubleSide, transparent: true }),
        0xc7c7cc, 3.5, 0.2));
      hair.renderOrder = 7;
      scene.add(hair);
      continue;
    }
    const info = cat[p.k];
    const [col, rough] = BASE[info.type];
    const c = new THREE.Color(col);
    // chaque muscle a une teinte légèrement différente : on distingue les faisceaux
    let h = 0;
    for (const ch of p.k) h = (h * 31 + ch.charCodeAt(0)) % 997;
    c.offsetHSL(((h % 13) - 6) * 0.0016, 0, ((h % 17) - 8) * 0.0065);
    const mat = rim(new THREE.MeshStandardMaterial({ color: c, roughness: rough, metalness: 0, side: THREE.DoubleSide }),
      0xc7c7cc, 3.2, 0.22);
    const m = new THREE.Mesh(g, mat);
    m.userData = { key: p.k, side: info.cote ? p.s : "", rawSide: p.s, info, base: c.clone(), heat: 0 };
    parts.push(m);
    scene.add(m);
  }

  // halo au sol
  const gl = document.createElement("canvas");
  gl.width = gl.height = 256;
  const g2 = gl.getContext("2d");
  const gr = g2.createRadialGradient(128, 128, 4, 128, 128, 126);
  gr.addColorStop(0, "rgba(235,238,245,.45)");
  gr.addColorStop(0.5, "rgba(200,205,215,.12)");
  gr.addColorStop(1, "rgba(200,205,215,0)");
  g2.fillStyle = gr;
  g2.fillRect(0, 0, 256, 256);
  const halo = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 1.5),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(gl), transparent: true, depthWrite: false }));
  halo.rotation.x = -Math.PI / 2;
  halo.position.y = -0.005;
  scene.add(halo);

  // ---- état
  let yaw = 0.35, pitch = 0.04, homeD = 4.4, auto = true, yawGoal = null;
  const T = new THREE.Vector3(HOME.x, HOME.y, HOME.z);
  let D = homeD, zoom = null, hoverZoom = opts.hoverZoom !== false;
  let layer = "muscles", hover = null, selected = null, marks = new Map();
  let mouse = null, dirty = false, dwellKey = null, dwellT = 0, lostT = 0, lastHit = null;
  const keyOf = (m) => m.userData.key + "|" + m.userData.side;
  const visible = (m) => layer === "muscles" || layer === "peau" || m.userData.info.type !== "Muscle";
  const label = (m) => m.userData.info.nom + (m.userData.side ? `, côté ${m.userData.side}` : "");

  function resize() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    homeD = Math.max(4.35, 1.85 / camera.aspect);
    // laisse la place à la fiche sur grand écran
    if (w > 720) camera.setViewOffset(w, h, w * 0.14, 0, w, h); else camera.clearViewOffset();
    camera.updateProjectionMatrix();
    if (!zoom) D = homeD;
  }
  new ResizeObserver(resize).observe(host);
  resize();

  // ---- visée
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  function pick(x, y) {
    const r = canvas.getBoundingClientRect();
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    return ray.intersectObjects(parts.filter(visible), false)[0] || null;
  }

  // ---- fiche
  let cardKey = null;
  function showCard(m) {
    if (!card) return;
    const k = m ? keyOf(m) : null;
    if (k === cardKey) return;
    cardKey = k;
    if (!m) { card.classList.remove("on"); return; }
    const i = m.userData.info;
    card.replaceChildren();
    const el = (tag, cls, txt) => { const e = document.createElement(tag); e.className = cls; if (txt) e.textContent = txt; return e; };
    if (i.img) {
      const fig = el("div", "dra-fig");
      const im = new Image();
      im.src = i.img.src;
      im.alt = i.nom;
      fig.append(im);
      card.append(fig);
    }
    const body = el("div", "dra-body");
    body.append(el("div", "dra-kind", `${i.type} · ${i.zoneNom}`), el("div", "dra-name", label(m)), el("p", "dra-role", i.role));
    if (i.img) {
      const a = el("a", "dra-credit", `Image : ${i.img.auteur}, ${i.img.licence}`);
      a.href = i.img.page; a.target = "_blank"; a.rel = "noopener";
      body.append(a);
    }
    card.append(body);
    card.classList.add("on");
  }

  // ---- zoom : homothétie de centre P, donc le point visé reste sous le curseur
  function zoomTo(P, dist) {
    zoom = { P: P.clone(), T0: T.clone(), D0: D, k: 1, goal: Math.min(1, dist / D) };
  }
  function zoomOut() {
    if (!zoom) return;
    zoom = { out: true };
  }

  // ---- interaction
  let down = null, moved = 0, pinch = null;
  const touches = new Map();
  canvas.addEventListener("pointerdown", (e) => {
    touches.set(e.pointerId, e);
    canvas.setPointerCapture(e.pointerId);
    auto = false; yawGoal = null;
    if (touches.size === 2) {
      const [a, b] = [...touches.values()];
      pinch = { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), D };
      down = null;
      return;
    }
    down = { x: e.clientX, y: e.clientY, yaw, pitch };
    moved = 0;
  });
  canvas.addEventListener("pointermove", (e) => {
    if (touches.has(e.pointerId)) touches.set(e.pointerId, e);
    if (pinch && touches.size === 2) {
      const [a, b] = [...touches.values()];
      D = THREE.MathUtils.clamp((pinch.D * pinch.d) / Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), 0.6, homeD * 1.2);
      zoom = zoom || { held: true };
      moved = 99;
      return;
    }
    if (down) {
      const dx = e.clientX - down.x, dy = e.clientY - down.y;
      moved = Math.max(moved, Math.abs(dx) + Math.abs(dy));
      if (moved > 5) {
        yaw = down.yaw - dx * 0.008;
        pitch = THREE.MathUtils.clamp(down.pitch + dy * 0.005, -0.7, 0.9);
      }
    }
    if (e.pointerType === "mouse") { mouse = { x: e.clientX, y: e.clientY }; dirty = true; auto = false; }
  });
  const up = (e) => {
    touches.delete(e.pointerId);
    if (touches.size < 2) pinch = null;
    if (down && moved <= 5 && e.type === "pointerup") {
      const hit = pick(e.clientX, e.clientY);
      if (hit) {
        selected = keyOf(hit.object);
        showCard(hit.object);
        if (e.pointerType !== "mouse") zoomTo(hit.point, homeD * 0.4);
        const u = hit.object.userData;
        if (window.emitEvent) window.emitEvent("dr_body_pick", { zone: u.info.zone, side: u.side, structure: u.key, label: label(hit.object) });
      } else { selected = null; hover = null; showCard(null); zoomOut(); }
    }
    down = null;
  };
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);
  canvas.addEventListener("pointerleave", () => { mouse = null; hover = null; lastHit = null; });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const nd = THREE.MathUtils.clamp(D * Math.exp(e.deltaY * 0.0012), 0.55, homeD * 1.2);
    const hit = pick(e.clientX, e.clientY);
    if (hit) T.sub(hit.point).multiplyScalar(nd / D).add(hit.point);
    D = nd;
    zoom = D < homeD * 0.97 ? { held: true } : null;
    if (!zoom) T.set(HOME.x, HOME.y, HOME.z);
  }, { passive: false });

  const VIEWS = { face: 0, dos: Math.PI, droite: -Math.PI / 2, gauche: Math.PI / 2 };
  const api = {
    setView(v) { yawGoal = VIEWS[v] ?? 0; pitch = 0.04; auto = false; zoomOut(); },
    spin() { auto = true; yawGoal = null; zoomOut(); },
    setLayer(l) {
      layer = l;
      host.querySelectorAll("[data-layer]").forEach((b) => b.classList.toggle("on", b.dataset.layer === l));
      hover = null; showCard(null);
    },
    toggleZoom(b) { hoverZoom = !hoverZoom; b.classList.toggle("on", hoverZoom); if (!hoverZoom) zoomOut(); },
    setMarks(list) { marks = new Map((list || []).map((m) => [m.zone + "|" + (m.side || ""), m.level])); },
    clear() { selected = null; },
    focus(structure, side) {           // tests et liens directs
      const m = parts.find((p) => p.userData.key === structure && (!side || p.userData.rawSide === side));
      if (!m) return false;
      auto = false; selected = keyOf(m); showCard(m);
      const c = m.geometry.boundingSphere;
      T.copy(c.center); D = Math.max(0.8, c.radius * 6); zoom = { held: true };
      yawGoal = c.center.z < -0.005 ? Math.PI : 0;
      return true;
    },
    state: () => ({ D, homeD, T: T.toArray(), hover: hover && keyOf(hover), selected, zoom: !!zoom, layer, n: parts.length }),
  };
  host._dr = api;
  api.setMarks(opts.marks);
  api.setLayer("muscles");

  // ---- boucle
  const clock = new THREE.Clock();
  const tmp = new THREE.Color(), dir = new THREE.Vector3(), right = new THREE.Vector3(), upv = new THREE.Vector3();
  let onScreen = true;
  new IntersectionObserver((en) => { onScreen = en[0].isIntersecting; }).observe(host);
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function frame() {
    if (!host.isConnected) { renderer.dispose(); return; }
    requestAnimationFrame(frame);
    if (!onScreen || document.hidden) { clock.getDelta(); return; }
    const dt = Math.min(clock.getDelta(), 0.05), t = clock.elapsedTime;
    if (auto && !still) yaw += dt * 0.22;
    if (yawGoal !== null) {
      const d = Math.atan2(Math.sin(yawGoal - yaw), Math.cos(yawGoal - yaw));
      yaw += d * (1 - Math.exp(-dt * 6));
      if (Math.abs(d) < 0.002) yawGoal = null;
    }
    const e = 1 - Math.exp(-dt * 5.5);
    if (zoom && zoom.P) {
      zoom.k += (zoom.goal - zoom.k) * e;
      T.copy(zoom.T0).sub(zoom.P).multiplyScalar(zoom.k).add(zoom.P);
      D = zoom.D0 * zoom.k;
      if (Math.abs(zoom.k - zoom.goal) < 0.002) zoom = { held: true, auto: true };
    } else if (zoom && zoom.out) {
      D += (homeD - D) * e;
      T.lerp(tmpHome, e);
      if (Math.abs(D - homeD) < 0.01) { zoom = null; D = homeD; T.copy(tmpHome); }
    }

    // zoomé : en s'approchant du bord, on glisse le long du corps
    if (mouse && zoom && zoom.held && !down) {
      const r = canvas.getBoundingClientRect();
      const ny = (mouse.y - r.top) / r.height, nx = (mouse.x - r.left) / r.width;
      const band = 0.17, push = (v) => (v < band ? -(1 - v / band) : v > 1 - band ? 1 - (1 - v) / band : 0);
      const vy = push(ny), vx = push(nx);
      if (vy || vx) {
        right.set(Math.cos(yaw), 0, -Math.sin(yaw));
        T.addScaledVector(right, vx * dt * D * 0.28);
        T.y = THREE.MathUtils.clamp(T.y - vy * dt * D * 0.42, 0.02, 1.68);
        T.x = THREE.MathUtils.clamp(T.x, -0.5, 0.5);
        T.z = THREE.MathUtils.clamp(T.z, -0.4, 0.4);
        dirty = true;
      }
    }
    dir.set(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch));
    camera.position.copy(T).addScaledVector(dir, D);
    camera.lookAt(T);
    camera.updateMatrixWorld();
    key.position.copy(camera.position).add(upv.set(-1.2 * Math.cos(yaw), 1.6, 1.2 * Math.sin(yaw)));
    fill.position.copy(camera.position).multiplyScalar(-1).setY(1.5);

    const headOn = skinU.head.value > 0.5;
    for (const m of parts) m.visible = visible(m) && skinU.opaque.value < 0.55
      && !(headOn && (m.userData.info.zone === "tete") && layer !== "os");

    if (mouse && !down && (dirty || zoom)) {
      dirty = false;
      const hit = pick(mouse.x, mouse.y);
      hover = hit ? hit.object : null;
      lastHit = hit;
      canvas.style.cursor = hit ? "zoom-in" : "grab";
    }
    if (down) canvas.style.cursor = moved > 5 ? "grabbing" : canvas.style.cursor;
    if (mouse && hover) {
      lostT = 0;
      const k = keyOf(hover);
      if (k !== dwellKey) { dwellKey = k; dwellT = 0; }
      dwellT += dt;
      if (dwellT > 0.09) showCard(hover);
      if (hoverZoom && !down && dwellT > 0.28 && lastHit && (!zoom || zoom.out)) zoomTo(lastHit.point, homeD * 0.4);
    } else {
      dwellKey = null;
      lostT += dt;
      if (lostT > 0.7 && zoom && zoom.auto) zoomOut();
      if (lostT > 0.7) showCard(selected ? parts.find((p) => keyOf(p) === selected) : null);
    }

    const focusKey = hover ? keyOf(hover) : selected;
    const pulse = 0.5 + 0.5 * Math.sin(t * 3.2);
    for (const m of parts) {
      const u = m.userData, mat = m.material;
      const on = keyOf(m) === focusKey || keyOf(m) === selected;
      u.heat += ((on ? 1 : 0) - u.heat) * (1 - Math.exp(-dt * 12));
      const lv = marks.get(u.info.zone + "|" + u.side) || marks.get(u.info.zone + "|");
      tmp.copy(u.base);
      if (lv) tmp.lerp(new THREE.Color(LEVEL[lv]), 0.55 + 0.35 * pulse);
      if (focusKey && !on) tmp.multiplyScalar(0.62);
      mat.color.copy(tmp).lerp(HOT, u.heat * 0.72);
      mat.emissive.copy(HOT).multiplyScalar(u.heat * (0.16 + 0.07 * pulse));
      if (lv && !u.heat) mat.emissive.setHex(LEVEL[lv]).multiplyScalar(0.14 + 0.16 * pulse);
    }
    const wantOpaque = layer === "peau" && !hover && !selected ? 1 : 0;
    skinU.opaque.value += (wantOpaque - skinU.opaque.value) * (1 - Math.exp(-dt * 7));
    shorts.visible = skinU.opaque.value > 0.02;
    shorts.material.opacity = skinU.opaque.value;
    // la peau du visage s'efface quand on vise la tête ou la nuque, et dans la vue « Os »
    const fz = (hover || (selected && parts.find((p) => keyOf(p) === selected)))?.userData.info.zone;
    const wantHead = layer === "os" || fz === "tete" || fz === "nuque" ? 0 : 1;
    skinU.head.value += (wantHead - skinU.head.value) * (1 - Math.exp(-dt * 7));
    if (hair) {
      const o = Math.max(skinU.head.value, skinU.opaque.value);
      hair.visible = o > 0.03; hair.material.opacity = o;
    }
    skin.material.depthWrite = skinU.opaque.value > 0.6 || skinU.head.value > 0.6;
    skinU.fade.value = THREE.MathUtils.clamp((D / homeD - 0.3) / 0.6, 0.16, 1);
    skinU.t.value = still ? 0 : t;
    renderer.render(scene, camera);
  }
  const tmpHome = new THREE.Vector3(HOME.x, HOME.y, HOME.z);
  frame();
  return api;
}
