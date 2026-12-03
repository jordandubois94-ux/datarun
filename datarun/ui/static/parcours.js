// DATARUN — parcours du Grand Ballon en 3D : relief réel bioluminescent (bleu-vert, halo bloom), déplacement libre, survol guidé, profil lié.
import * as THREE from "./vendor/three.module.min.js";
import { MapControls } from "./vendor/MapControls.js";
import { EffectComposer } from "./vendor/postprocessing/EffectComposer.js";
import { RenderPass } from "./vendor/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "./vendor/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "./vendor/postprocessing/OutputPass.js";

const EXAG = 1.45;                       // relief légèrement accentué
const LIFT = 0.022;                      // le tracé flotte 22 m au-dessus du sol

const RIB_VS = `attribute vec3 prev; attribute vec3 next; attribute float side; attribute float km;
uniform vec2 res; uniform float width; varying float vKm; varying float vSide;
void main(){
  vKm = km; vSide = side;
  vec4 c = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  vec4 p = projectionMatrix * modelViewMatrix * vec4(prev, 1.0);
  vec4 n = projectionMatrix * modelViewMatrix * vec4(next, 1.0);
  vec2 a = (n.xy / max(n.w, 1e-4) - p.xy / max(p.w, 1e-4)) * res;
  vec2 d = length(a) > 1e-5 ? normalize(a) : vec2(1.0, 0.0);
  c.xy += vec2(-d.y, d.x) * side * width / res * c.w;
  gl_Position = c;
}`;
const RIB_FS = `uniform float cur; uniform float alpha; varying float vKm; varying float vSide;
void main(){
  float e = abs(vSide);
  vec3 done = vec3(0.95, 0.70, 0.22), todo = vec3(0.62, 0.45, 0.14);     // or : déjà parcouru, plus sombre : à venir
  vec3 c = vKm < cur ? done : todo;
  c = mix(c, vec3(0.01, 0.04, 0.05), smoothstep(0.58, 0.72, e));       // liseré sombre : détache l'or des lueurs bleu-vert
  gl_FragColor = vec4(c, alpha * (1.0 - smoothstep(0.9, 1.0, e)));
  #include <colorspace_fragment>
}`;

export async function mount(elId, opts = {}) {
  const host = document.getElementById(elId);
  if (!host || host.dataset.mounted) return host && host._dr;
  host.dataset.mounted = "1";
  const $ = (s) => host.querySelector(s);
  const dir = new URL("./parcours/", import.meta.url);
  const [data, hbuf] = await Promise.all([
    fetch("/dr-api/parcours.json").then((r) => r.json()),
    fetch(new URL("height.bin", dir)).then((r) => r.arrayBuffer()),
  ]);
  if (!host.isConnected) return null;
  const M = data.terrain, H = new Uint16Array(hbuf);
  const small = Math.min(window.innerWidth, window.innerHeight) < 600;

  const view = $(".drp3-view");
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-label", "Carte 3D du parcours");
  view.prepend(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, logarithmicDepthBuffer: false,
    powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, small ? 1.5 : 2));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.03, 90);
  scene.background = new THREE.Color(0x03080a);                          // nuit bleu-noir
  // halo réel : rendu, puis bloom à demi-résolution, puis conversion des couleurs
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(256, 256), small ? 0.45 : 0.65, 0.4, 0.2));
  composer.addPass(new OutputPass());

  // ---- repères : x vers l'est, z vers le sud, en km
  const X = (lon) => ((lon - M.lon0) / (M.lon1 - M.lon0) - 0.5) * M.km_w;
  const Z = (lat) => ((M.lat1 - lat) / (M.lat1 - M.lat0) - 0.5) * M.km_h;
  function ground(x, z) {
    const gx = THREE.MathUtils.clamp((x / M.km_w + 0.5) * (M.w - 1), 0, M.w - 1.001);
    const gz = THREE.MathUtils.clamp((z / M.km_h + 0.5) * (M.h - 1), 0, M.h - 1.001);
    const i = gx | 0, j = gz | 0, fx = gx - i, fz = gz - j, k = j * M.w + i;
    return ((H[k] * (1 - fx) + H[k + 1] * fx) * (1 - fz) + (H[k + M.w] * (1 - fx) + H[k + M.w + 1] * fx) * fz) / 10;
  }
  const Y = (m) => ((m - M.min) / 1000) * EXAG;

  // ---- relief
  const st = small ? 2 : 1;
  const nw = Math.floor((M.w - 1) / st) + 1, nh = Math.floor((M.h - 1) / st) + 1;
  const pos = new Float32Array(nw * nh * 3), uv = new Float32Array(nw * nh * 2), nor = new Float32Array(nw * nh * 3);
  const cw = (M.km_w / (M.w - 1)) * st, ch = (M.km_h / (M.h - 1)) * st;
  for (let j = 0, k = 0; j < nh; j++) for (let i = 0; i < nw; i++, k++) {
    const x = i * cw - M.km_w / 2, z = j * ch - M.km_h / 2, gi = i * st, gj = j * st;
    const h = (a, b) => (H[Math.min(Math.max(b, 0), M.h - 1) * M.w + Math.min(Math.max(a, 0), M.w - 1)] / 10000) * EXAG;
    pos[k * 3] = x; pos[k * 3 + 1] = h(gi, gj) - (M.min / 1000) * EXAG; pos[k * 3 + 2] = z;
    const dx = (h(gi - st, gj) - h(gi + st, gj)) / (2 * cw), dz = (h(gi, gj - st) - h(gi, gj + st)) / (2 * ch);
    const l = Math.hypot(dx, 1, dz);
    nor[k * 3] = dx / l; nor[k * 3 + 1] = 1 / l; nor[k * 3 + 2] = dz / l;
    uv[k * 2] = gi / (M.w - 1); uv[k * 2 + 1] = 1 - gj / (M.h - 1);
  }
  const idx = new Uint32Array((nw - 1) * (nh - 1) * 6);
  for (let j = 0, q = 0; j < nh - 1; j++) for (let i = 0; i < nw - 1; i++) {
    const a = j * nw + i, b = a + 1, c = a + nw, d = c + 1;
    idx[q++] = a; idx[q++] = c; idx[q++] = b; idx[q++] = b; idx[q++] = c; idx[q++] = d;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
  geo.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  geo.setIndex(new THREE.BufferAttribute(idx, 1));
  const tu = { time: { value: 0 }, half: { value: new THREE.Vector2(M.km_w / 2, M.km_h / 2) }, alt0: { value: M.min }, exag: { value: EXAG } };
  // bioluminescent : plus de photo, un sol bleu-noir dont les lignes du relief émettent la lumière
  const mat = new THREE.MeshStandardMaterial({ color: 0x0b1a1f, roughness: 0.95, metalness: 0, transparent: true });
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, tu);
    sh.uniforms.halfSize = tu.half;
    sh.vertexShader = "varying vec3 vW; varying vec3 vN;\n" + sh.vertexShader.replace("#include <begin_vertex>", "#include <begin_vertex>\n vW = position; vN = normal;");
    sh.fragmentShader = `varying vec3 vW; varying vec3 vN; uniform float time; uniform vec2 halfSize; uniform float alt0; uniform float exag;
      float hs(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float ns(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f);
        return mix(mix(hs(i), hs(i+vec2(1,0)), f.x), mix(hs(i+vec2(0,1)), hs(i+vec2(1,1)), f.x), f.y); }
      float iso(float v, float w){ return 1.0 - smoothstep(0.0, w, abs(fract(v - 0.5) - 0.5) / max(fwidth(v), 1e-4)); }
    ` + sh.fragmentShader.replace("#include <dithering_fragment>", `#include <dithering_fragment>
      float alt = vW.y / exag * 1000.0 + alt0;                              // altitude réelle, en mètres
      vec3 glow = vec3(0.08, 0.95, 0.78);                                    // bleu-vert
      float wave = exp(-pow((alt - (alt0 - 100.0 + fract(time * 0.035) * 1250.0)) / 70.0, 2.0));   // onde qui monte des vallées
      float steep = 1.0 - clamp(normalize(vN).y, 0.0, 1.0);
      float lines = iso(alt / 50.0, 0.9) * 0.14 + iso(alt / 250.0, 1.3) * 0.6;
      vec3 col = gl_FragColor.rgb * vec3(0.5, 0.75, 0.85);
      col += glow * lines * (0.45 + 1.1 * wave);
      col += glow * steep * 0.035 * (0.5 + wave);
      // brume de vallée, phosphorescente, qui dérive lentement
      float m = ns(vW.xz * 0.55 + vec2(time * 0.02, 0.0)) * 0.6 + ns(vW.xz * 1.7 - vec2(time * 0.03, time * 0.01)) * 0.4;
      float fogV = smoothstep(0.42, 0.0, vW.y) * smoothstep(0.35, 0.85, m) * 0.4;
      col = mix(col, vec3(0.02, 0.16, 0.15), fogV);
      gl_FragColor.rgb = col;
      // bords fondus, irréguliers : pas de plateau rectangulaire
      vec2 q = abs(vW.xz) / halfSize;
      float edge = length(pow(q, vec2(3.0))) + (ns(vW.xz * 0.8) - 0.5) * 0.28;
      gl_FragColor.a *= 1.0 - smoothstep(0.62, 0.98, edge);`);
  };
  const terrain = new THREE.Mesh(geo, mat);
  scene.add(terrain);
  scene.add(new THREE.HemisphereLight(0x6fb8c4, 0x020607, 0.55));       // lumière froide et faible : le relief se devine
  const sun = new THREE.DirectionalLight(0x9fe8ff, 0.7);
  sun.position.set(9, 6, 3);
  scene.add(sun);

  // ---- tracé
  const R = data.pts.map(([lon, lat, , km]) => {
    const x = X(lon), z = Z(lat);
    return { x, z, y: Y(ground(x, z)) + LIFT, km };
  });
  const n = R.length;
  const cols = { position: [], prev: [], next: [], side: [], km: [] };
  const tri = [];
  for (let i = 0; i < n; i++) {
    const p = R[i], a = R[Math.max(i - 1, 0)], b = R[Math.min(i + 1, n - 1)];
    for (const s of [-1, 1]) {
      cols.position.push(p.x, p.y, p.z); cols.prev.push(a.x, a.y, a.z); cols.next.push(b.x, b.y, b.z);
      cols.side.push(s); cols.km.push(p.km);
    }
    if (i < n - 1) { const q = i * 2; tri.push(q, q + 1, q + 2, q + 1, q + 3, q + 2); }
  }
  const rg = new THREE.BufferGeometry();
  for (const [k, v] of Object.entries(cols)) rg.setAttribute(k, new THREE.Float32BufferAttribute(v, k === "side" || k === "km" ? 1 : 3));
  rg.setIndex(tri);
  const ru = { res: { value: new THREE.Vector2(1, 1) }, width: { value: 7 }, cur: { value: 0 } };
  const ribbon = (alpha, depthTest) => {
    const m = new THREE.Mesh(rg, new THREE.ShaderMaterial({ uniforms: { ...ru, alpha: { value: alpha } }, vertexShader: RIB_VS,
      fragmentShader: RIB_FS, transparent: true, depthTest, depthWrite: false, side: THREE.DoubleSide }));
    m.frustumCulled = false;
    m.renderOrder = depthTest ? 3 : 2;
    scene.add(m);
  };
  ribbon(0.28, false);                   // deviné à travers la montagne
  ribbon(1, true);

  const at = (km) => {
    km = THREE.MathUtils.clamp(km, 0, data.km);
    let a = 0, b = n - 1;
    while (b - a > 1) { const m = (a + b) >> 1; if (R[m].km <= km) a = m; else b = m; }
    const f = (km - R[a].km) / Math.max(R[b].km - R[a].km, 1e-6);
    return { x: R[a].x + (R[b].x - R[a].x) * f, y: R[a].y + (R[b].y - R[a].y) * f, z: R[a].z + (R[b].z - R[a].z) * f };
  };
  const smooth = (km, w) => {
    let x = 0, y = 0, z = 0;
    for (let i = -4; i <= 4; i++) { const p = at(km + (i / 4) * w); x += p.x; y += p.y; z += p.z; }
    return new THREE.Vector3(x / 9, y / 9, z / 9);
  };

  // ---- étiquettes
  const labels = [];
  const layer = $(".drp3-labels");
  const addLabel = (txt, cls, p, km) => {
    const e = document.createElement(km === null || km === undefined ? "div" : "button");
    e.className = "drp3-tag " + cls;
    const s = document.createElement("span");
    s.textContent = txt;
    e.append(s);
    if (e.tagName === "BUTTON") { e.title = `Aller au km ${km}`; e.addEventListener("click", () => { stop(); setKm(km); flyTo(km); }); }
    layer.append(e);
    labels.push({ e, p });
    return e;
  };
  for (const l of data.lieux) {
    const x = X(l.lon), z = Z(l.lat);
    const start = l.nom === "Markstein";
    addLabel(start ? "Markstein, départ et arrivée" : l.km !== null ? `${l.nom} · km ${Math.round(l.km)}` : l.nom,
      start ? "start" : l.km !== null ? "on" : "off", new THREE.Vector3(x, Y(ground(x, z)) + 0.06, z), start ? 0 : l.km);
  }
  for (const c of opts.points || []) {
    const p = at(c.km);
    addLabel(c.nom, "rav", new THREE.Vector3(p.x, p.y + 0.03, p.z), c.km);
  }
  const me = { p: new THREE.Vector3() };
  me.e = document.createElement("div");
  me.e.className = "drp3-me";
  layer.append(me.e);

  // ---- contrôles
  const ctl = new MapControls(camera, canvas);
  ctl.enableDamping = true;
  ctl.dampingFactor = 0.09;
  ctl.minDistance = 0.5;
  ctl.maxDistance = 34;
  ctl.maxPolarAngle = 1.42;
  ctl.zoomToCursor = true;
  ctl.screenSpacePanning = false;
  const home = () => ({ pos: new THREE.Vector3(-3.0, 11.2, 17.2), tgt: new THREE.Vector3(0.4, 0.2, 1.3) });
  camera.position.copy(home().pos);
  ctl.target.copy(home().tgt);

  let tween = null;
  function fly(posGoal, tgtGoal, ms = 1400) {
    tween = { p0: camera.position.clone(), t0: ctl.target.clone(), p1: posGoal, t1: tgtGoal, s: performance.now(), ms };
  }
  function flyTo(km) {
    const p = at(km), t = new THREE.Vector3(p.x, p.y, p.z);
    const d = camera.position.clone().sub(ctl.target).setY(0).normalize();
    fly(t.clone().addScaledVector(d, 3.2).add(new THREE.Vector3(0, 1.9, 0)), t);
  }

  // ---- profil
  const prof = $(".drp3-profile canvas"), pctx = prof.getContext("2d");
  const N = 401, alt = [];
  {
    let j = 0;
    for (let i = 0; i < N; i++) {
      const k = (i / (N - 1)) * data.km;
      while (j < n - 2 && data.pts[j + 1][3] < k) j++;
      const a = data.pts[j], b = data.pts[j + 1];
      alt.push(a[2] + (b[2] - a[2]) * THREE.MathUtils.clamp((k - a[3]) / Math.max(b[3] - a[3], 1e-6), 0, 1));
    }
  }
  const up = [0];
  { let ref = alt[0], t = 0; for (let i = 1; i < N; i++) { if (alt[i] - ref > 5) { t += alt[i] - ref; ref = alt[i]; } else if (ref - alt[i] > 5) ref = alt[i]; up.push(t); } }
  const upTot = up[N - 1], lo = Math.min(...alt) - 60, hi = Math.max(...alt) + 90;
  let km = 0, playing = false, speed = 1;
  function drawProfile() {
    const w = prof.clientWidth, h = prof.clientHeight, r = window.devicePixelRatio || 1;
    if (!w) return;
    if (prof.width !== Math.round(w * r)) { prof.width = Math.round(w * r); prof.height = Math.round(h * r); }
    pctx.setTransform(r, 0, 0, r, 0, 0);
    pctx.clearRect(0, 0, w, h);
    const px = (i) => (i / (N - 1)) * w, py = (a) => h - 18 - ((a - lo) / (hi - lo)) * (h - 22);
    const path = () => {
      pctx.beginPath();
      pctx.moveTo(0, h - 18);
      for (let i = 0; i < N; i++) pctx.lineTo(px(i), py(alt[i]));
      pctx.lineTo(w, h - 18);
      pctx.closePath();
    };
    path();
    pctx.fillStyle = "#2d2f35";
    pctx.fill();
    pctx.save();
    pctx.beginPath();
    pctx.rect(0, 0, (km / data.km) * w, h);
    pctx.clip();
    path();
    pctx.fillStyle = "#c8a44d";
    pctx.fill();
    pctx.restore();
    pctx.fillStyle = "#a0a1a7";
    pctx.font = "500 11px -apple-system, Inter, sans-serif";
    for (let k = 0; k <= data.km; k += w < 480 ? 20 : 10) {
      pctx.textAlign = k === 0 ? "left" : k >= data.km ? "right" : "center";
      pctx.fillText(k ? `${k}` : "0 km", (k / data.km) * w, h - 4);
    }
    const i = Math.round((km / data.km) * (N - 1));
    pctx.strokeStyle = "#ececee";
    pctx.lineWidth = 2;
    pctx.beginPath(); pctx.moveTo(px(i), py(alt[i])); pctx.lineTo(px(i), h - 18); pctx.stroke();
    pctx.fillStyle = "#ececee";
    pctx.beginPath(); pctx.arc(px(i), py(alt[i]), 6, 0, 7); pctx.fill();
    pctx.fillStyle = "#0b0c0e";
    pctx.beginPath(); pctx.arc(px(i), py(alt[i]), 2.5, 0, 7); pctx.fill();
  }
  const fr = (v, d = 0) => v.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
  function setKm(v) {
    km = THREE.MathUtils.clamp(v, 0, data.km);
    ru.cur.value = km;
    const p = at(km);
    me.p.set(p.x, p.y, p.z);
    const i = Math.round((km / data.km) * (N - 1));
    const a = Math.max(i - 2, 0), b = Math.min(i + 2, N - 1);
    const slope = ((alt[b] - alt[a]) / (((b - a) / (N - 1)) * data.km * 1000)) * 100;
    $("[data-f=km]").textContent = fr(km, 1);
    $("[data-f=alt]").textContent = fr(alt[i]);
    $("[data-f=pente]").textContent = (slope > 0 ? "+" : slope < 0 ? "−" : "") + fr(Math.abs(slope));
    $("[data-f=dplus]").textContent = fr(Math.round((upTot - up[i]) / 10) * 10);
    if (opts.minutes) {
      const k = Math.min(Math.floor(km), opts.minutes.length - 2), m = opts.start + opts.minutes[k] + (opts.minutes[k + 1] - opts.minutes[k]) * (km - k);
      $("[data-f=heure]").textContent = `${Math.floor(m / 60) % 24}:${String(Math.floor(m % 60)).padStart(2, "0")}`;
    }
    drawProfile();
  }
  let scrub = false;
  const scrubAt = (e) => { const r = prof.getBoundingClientRect(); setKm(((e.clientX - r.left) / r.width) * data.km); };
  prof.addEventListener("pointerdown", (e) => { scrub = true; prof.setPointerCapture(e.pointerId); stop(); scrubAt(e); });
  prof.addEventListener("pointermove", (e) => { if (scrub) scrubAt(e); });
  prof.addEventListener("pointerup", () => { if (scrub) flyTo(km); scrub = false; });
  prof.addEventListener("pointercancel", () => { scrub = false; });
  prof.addEventListener("keydown", (e) => {
    const d = { ArrowRight: 0.5, ArrowLeft: -0.5, PageUp: 5, PageDown: -5 }[e.key];
    if (d) { e.preventDefault(); stop(); setKm(km + d); flyTo(km); }
  });

  // ---- survol
  const playBtn = $("[data-a=play]");
  function stop() { playing = false; playBtn.textContent = "Survoler la course"; playBtn.classList.remove("on"); }
  function play() {
    if (km >= data.km - 0.1) setKm(0);
    playing = true; tween = null;
    playBtn.textContent = "Pause"; playBtn.classList.add("on");
  }
  canvas.addEventListener("pointerdown", () => { stop(); tween = null; });
  canvas.addEventListener("wheel", () => { stop(); tween = null; }, { passive: true });
  const spinCam = (a) => {
    const o = camera.position.clone().sub(ctl.target).applyAxisAngle(new THREE.Vector3(0, 1, 0), a);
    fly(ctl.target.clone().add(o), ctl.target.clone(), 600);
  };
  const scaleCam = (k) => {
    const o = camera.position.clone().sub(ctl.target);
    o.setLength(THREE.MathUtils.clamp(o.length() * k, ctl.minDistance, ctl.maxDistance));
    fly(ctl.target.clone().add(o), ctl.target.clone(), 450);
  };
  const tilt = () => {
    const o = camera.position.clone().sub(ctl.target), s = new THREE.Spherical().setFromVector3(o);
    s.phi = s.phi > 0.8 ? 0.12 : 1.22;
    fly(ctl.target.clone().add(new THREE.Vector3().setFromSpherical(s)), ctl.target.clone(), 900);
  };
  const ACT = {
    play: () => (playing ? stop() : play()),
    speed: (b) => { speed = speed === 1 ? 3 : speed === 3 ? 8 : 1; b.textContent = `Vitesse ×${speed}`; },
    home: () => { stop(); const h = home(); fly(h.pos, h.tgt); },
    left: () => { stop(); spinCam(0.6); }, right: () => { stop(); spinCam(-0.6); },
    in: () => { stop(); scaleCam(0.6); }, out: () => { stop(); scaleCam(1.6); }, tilt: () => { stop(); tilt(); },
  };
  host.querySelectorAll("[data-a]").forEach((b) => b.addEventListener("click", () => ACT[b.dataset.a](b)));

  function resize() {
    const w = view.clientWidth, h = view.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    composer.setPixelRatio(renderer.getPixelRatio());
    composer.setSize(w, h);
    camera.aspect = w / h;
    camera.fov = w < h ? 58 : 42;
    camera.updateProjectionMatrix();
    ru.res.value.set(w, h);
    ru.width.value = small ? 7 : 8;
    drawProfile();
  }
  new ResizeObserver(resize).observe(view);
  resize();
  setKm(0);
  const ld = $(".drp3-load");
  if (ld) ld.remove();

  // ---- boucle
  let onScreen = true;
  new IntersectionObserver((en) => { onScreen = en[0].isIntersecting; }).observe(view);
  const clock = new THREE.Clock(), v = new THREE.Vector3(), fp = new THREE.Vector3(), ft = new THREE.Vector3();
  const hidden = (p) => {                // l'étiquette est-elle derrière une crête ?
    for (let i = 1; i < 28; i++) {
      const f = i / 28;
      const x = p.x + (camera.position.x - p.x) * f, y = p.y + 0.02 + (camera.position.y - p.y) * f, z = p.z + (camera.position.z - p.z) * f;
      if (Math.abs(x) < M.km_w / 2 && Math.abs(z) < M.km_h / 2 && Y(ground(x, z)) > y + 0.015) return true;
    }
    return false;
  };
  let tick = 0;
  function frame() {
    if (!host.isConnected) { composer.dispose(); renderer.dispose(); return; }
    requestAnimationFrame(frame);
    if (!onScreen || document.hidden) { clock.getDelta(); return; }
    const dt = Math.min(clock.getDelta(), 0.06);
    tu.time.value += dt;
    if (playing) {
      setKm(km + dt * 0.42 * speed);
      const back = smooth(km - 1.5, 1.6), look = smooth(km + 0.7, 0.9);
      const gy = Y(ground(back.x, back.z));
      fp.set(back.x, Math.max(gy + 0.62, look.y + 0.5), back.z);
      const e = 1 - Math.exp(-dt * (1.1 + speed * 0.35));
      camera.position.lerp(fp, e);
      ctl.target.lerp(ft.copy(look), e * 1.1 > 1 ? 1 : e * 1.1);
      camera.lookAt(ctl.target);
      if (km >= data.km) stop();
    } else if (tween) {
      const f = Math.min((performance.now() - tween.s) / tween.ms, 1), s = f * f * (3 - 2 * f);
      camera.position.lerpVectors(tween.p0, tween.p1, s);
      ctl.target.lerpVectors(tween.t0, tween.t1, s);
      camera.lookAt(ctl.target);
      if (f >= 1) tween = null;
    } else ctl.update();
    // ne jamais passer sous le sol
    const floor = Y(ground(camera.position.x, camera.position.z)) + 0.09;
    if (camera.position.y < floor) { camera.position.y = floor; camera.lookAt(ctl.target); }
    camera.updateMatrixWorld();

    const w = view.clientWidth, h = view.clientHeight;
    tick++;
    const used = [];
    for (const l of labels) {
      v.copy(l.p).project(camera);
      const out = v.z > 1 || Math.abs(v.x) > 1.05 || Math.abs(v.y) > 1.05;
      const sx = (v.x * 0.5 + 0.5) * w, sy = (-v.y * 0.5 + 0.5) * h;
      if (tick % 8 === 1 || l.hid === undefined) l.hid = hidden(l.p);
      const lw = l.w || (l.w = l.e.offsetWidth);
      const clash = !out && !l.hid && used.some((u) => Math.abs(u.x - sx) < (u.w + lw) / 2 + 4 && Math.abs(u.y - sy) < 30);
      const show = !out && !l.hid && !clash;
      if (show) used.push({ x: sx, y: sy, w: lw });
      l.e.style.transform = `translate(${sx}px,${sy}px) translate(-50%,-100%)`;
      l.e.classList.toggle("hide", !show);
    }
    v.copy(me.p).project(camera);
    me.e.style.transform = `translate(${(v.x * 0.5 + 0.5) * w}px,${(-v.y * 0.5 + 0.5) * h}px) translate(-50%,-50%)`;
    me.e.classList.toggle("hide", v.z > 1);
    composer.render();
  }
  frame();
  const api = { setKm, flyTo, play, stop, state: () => ({ km, playing, cam: camera.position.toArray(), tgt: ctl.target.toArray(), pts: n, upTot }) };
  host._dr = api;
  return api;
}
