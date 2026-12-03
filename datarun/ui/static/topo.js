// DATARUN — carte de l'accueil : le vrai relief du Grand Ballon (height.bin) en courbes de niveau, ton parcours en or,
// une lumière rasante qui suit la souris. Une seule passe GPU, et l'image n'est redessinée que si quelque chose bouge.
// Se branche tout seul sur chaque <canvas class="drt-map"> qui apparaît dans la page (l'accueil se redessine après une synchro).

const DIR = new URL("./parcours/", import.meta.url);
let DATA = null;                                     // { M, tex (Uint8Array RGBA), route: [[u, v], ...] }

async function load() {
  if (DATA) return DATA;
  const [M, hbuf, route] = await Promise.all([
    fetch(new URL("terrain.json", DIR)).then((r) => r.json()),
    fetch(new URL("height.bin", DIR)).then((r) => r.arrayBuffer()),
    fetch(new URL("route.json", DIR)).then((r) => r.json()),
  ]);
  const H = new Uint16Array(hbuf), tex = new Uint8Array(M.w * M.h * 4);
  for (let i = 0; i < H.length; i++) { tex[i * 4] = H[i] >> 8; tex[i * 4 + 1] = H[i] & 255; tex[i * 4 + 3] = 255; }   // décimètres, sur deux octets
  const pts = route.pts.map(([lon, lat]) => [(lon - M.lon0) / (M.lon1 - M.lon0), (M.lat1 - lat) / (M.lat1 - M.lat0)]);
  DATA = { M, tex, route: pts };
  return DATA;
}

const VS = "attribute vec2 a; void main(){ gl_Position = vec4(a, 0., 1.); }";
const FS = `precision highp float;
uniform sampler2D T; uniform vec2 G; uniform vec2 R; uniform float px; uniform vec4 BOX; uniform vec2 KM; uniform vec2 Ms; uniform float rev; uniform float alt0;
float hAt(vec2 g){ g = clamp(g, vec2(0.), G - 1.); vec3 c = texture2D(T, (g + .5) / G).rgb; return (c.r * 65280. + c.g * 255.) / 10.; }
float Hm(vec2 uv){ vec2 g = uv * (G - 1.), i = floor(g), f = g - i;
  return mix(mix(hAt(i), hAt(i + vec2(1., 0.)), f.x), mix(hAt(i + vec2(0., 1.)), hAt(i + vec2(1., 1.)), f.x), f.y); }
float iso(float f, float df){ return 1. - smoothstep(0., 1.3, abs(fract(f + .5) - .5) / max(df, 1e-4)); }
void main(){
  vec2 p = vec2(gl_FragCoord.x, R.y - gl_FragCoord.y) / px;              // pixels CSS, origine en haut à gauche
  vec2 uv = (p - BOX.xy) / BOX.zw;
  vec3 bg = vec3(.039, .039, .035);
  if (uv.x < 0. || uv.y < 0. || uv.x > 1. || uv.y > 1.) { gl_FragColor = vec4(bg, 1.); return; }
  vec2 e = 1. / (G - 1.);
  float h = Hm(uv);
  float hx = (Hm(uv + vec2(e.x, 0.)) - Hm(uv - vec2(e.x, 0.))) / (2. * KM.x * 1000. * e.x);
  float hy = (Hm(uv + vec2(0., e.y)) - Hm(uv - vec2(0., e.y))) / (2. * KM.y * 1000. * e.y);
  vec3 n = normalize(vec3(-hx * 2.4, -hy * 2.4, 1.));
  vec3 L = normalize(vec3(-.5, -.5, .7)); float glow = 0.;
  if (Ms.x >= 0.) { L = normalize(vec3(Ms - p, 240.)); float d = distance(p, Ms); glow = exp(-d * d / 57800.); }
  float sh = max(dot(n, L), 0.);
  float dpp = length(vec2(hx, hy)) * KM.x * 1000. / BOX.z;             // mètres de dénivelé par pixel
  float c = max(iso(h / 50., dpp / 50.) * .11, iso(h / 250., dpp / 250.) * .32) * step(h, alt0 + rev * 1100.);
  float lit = Ms.x >= 0. ? .3 + glow * 1.5 : .55;
  vec3 col = bg + vec3(.17, .163, .15) * pow(sh, 1.5) * lit;
  col = mix(col, vec3(.953, .945, .918), clamp(c * (.55 + .6 * sh) + c * glow * 1.3, 0., 1.));
  float ed = smoothstep(0., .08, min(min(uv.x, 1. - uv.x), min(uv.y, 1. - uv.y)));
  gl_FragColor = vec4(mix(bg, col, ed), 1.);
}`;

async function mount(cv) {
  cv.dataset.mounted = "1";
  const host = cv.closest(".drt") || cv.parentElement, ov = cv.parentElement.querySelector(".drt-route");
  const gl = cv.getContext("webgl", { antialias: false });
  if (!gl) { cv.remove(); return; }
  let D;
  try { D = await load(); } catch { cv.remove(); return; }
  if (!cv.isConnected) return;
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
  const pr = gl.createProgram();
  gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pr);
  if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) { cv.remove(); return; }
  gl.useProgram(pr);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const a = gl.getAttribLocation(pr, "a"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, D.M.w, D.M.h, 0, gl.RGBA, gl.UNSIGNED_BYTE, D.tex);
  for (const p of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, p, gl.NEAREST);
  for (const p of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, p, gl.CLAMP_TO_EDGE);
  const U = {};
  for (const k of ["T", "G", "R", "px", "BOX", "KM", "Ms", "rev", "alt0"]) U[k] = gl.getUniformLocation(pr, k);
  gl.uniform1i(U.T, 0); gl.uniform2f(U.G, D.M.w, D.M.h); gl.uniform2f(U.KM, D.M.km_w, D.M.km_h); gl.uniform1f(U.alt0, D.M.min);

  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let W = 0, Hh = 0, dpr = 1, box = [0, 0, 1, 1], mouse = [-1, -1], dirty = true, t0 = performance.now(), seen = true;
  function layout() {
    W = host.clientWidth; Hh = host.clientHeight;
    if (!W || !Hh) return;
    dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    for (const c of [cv, ov]) { c.width = Math.round(W * dpr); c.height = Math.round(Hh * dpr); }
    const mh = Hh * (W < 700 ? 0.95 : 1.02), mw = mh * D.M.km_w / D.M.km_h;    // toute la carte tient en hauteur, calée à droite
    box = [W - mw * (W < 700 ? 0.85 : 1.0), (Hh - mh) / 2, mw, mh];
    drawRoute();
    dirty = true;
  }
  function drawRoute() {
    const x = ov.getContext("2d");
    x.setTransform(dpr, 0, 0, dpr, 0, 0);
    x.clearRect(0, 0, W, Hh);
    x.beginPath();
    D.route.forEach(([u, v], i) => { const X = box[0] + u * box[2], Y = box[1] + v * box[3]; i ? x.lineTo(X, Y) : x.moveTo(X, Y); });
    x.lineJoin = x.lineCap = "round";
    x.strokeStyle = "rgba(200, 164, 77, .28)"; x.lineWidth = 7; x.stroke();      // halo
    x.strokeStyle = "#c8a44d"; x.lineWidth = 2; x.stroke();
  }
  host.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse") return;
    const r = host.getBoundingClientRect();
    mouse = [e.clientX - r.left, e.clientY - r.top]; dirty = true;
  });
  host.addEventListener("pointerleave", () => { mouse = [-1, -1]; dirty = true; });
  new ResizeObserver(layout).observe(host);
  new IntersectionObserver((en) => { seen = en[0].isIntersecting; }).observe(host);
  layout();
  function frame(now) {
    if (!cv.isConnected) return;
    requestAnimationFrame(frame);
    const rev = still ? 1 : Math.min(1, (now - t0) / 2600);
    if (rev < 1) dirty = true;
    if (!dirty || !seen || document.hidden || !W) return;
    dirty = false;
    gl.viewport(0, 0, cv.width, cv.height);
    gl.uniform2f(U.R, cv.width, cv.height); gl.uniform1f(U.px, dpr);
    gl.uniform4f(U.BOX, ...box); gl.uniform2f(U.Ms, mouse[0], mouse[1]);
    gl.uniform1f(U.rev, 1 - Math.pow(1 - rev, 3));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    host.classList.add("drt-on");
  }
  requestAnimationFrame(frame);
}

const scan = () => document.querySelectorAll("canvas.drt-map:not([data-mounted])").forEach(mount);
new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
scan();
