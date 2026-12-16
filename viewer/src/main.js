import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';
import { KTX2Loader } from 'three/examples/jsm/loaders/KTX2Loader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { Nav } from './nav.js';
import { planTour } from './tour.js';
import { Rearrange } from './rearrange.js';

const $ = (id) => document.getElementById(id);
// the web app sets data-asset-base on the viewer wrapper (per house, per version); the standalone viewer keeps /house/
const BASE = document.querySelector('[data-asset-base]')?.dataset.assetBase || '/house/';
const GROUPS = ['fc', 'walls', 'bsmt', 'furn', 'site', 'flora', 'land', 'emit', 'glass'];   // flora and land carry no lightmap
const MODES = {
  day: { sky: 0xcfe2f3, top: 0x5f9be8, horizon: 0xdfeaf7, ground: 0x7d8a6a, exposure: 1.6, emit: 1.0, env: 0.55, flora: 1.0, land: 0.95, icon: '☀' },
  evening: { sky: 0x182036, top: 0x0d1430, horizon: 0x3a3f66, ground: 0x15171c, exposure: 1.6, emit: 1.7, env: 0.3, flora: 0.3, land: 0.26, icon: '☾' },
};

// ---------------------------------------------------------------- renderer
const canvas = $('view');
// phones: no MSAA, lower pixel ratio, default GPU preference and one time of day in memory at once
const MOBILE = matchMedia('(pointer: coarse)').matches || Math.min(window.innerWidth, window.innerHeight) < 700;
function fatal(msg) { const t = $('loadtext'); if (t) t.textContent = msg; const l = $('loader'); if (l) l.classList.remove('done'); }
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: !MOBILE, powerPreference: MOBILE ? 'default' : 'high-performance' });
} catch (e) {
  console.error(e); fatal('This browser could not start 3D graphics (WebGL). Try Chrome or Safari, and close other tabs.'); throw e;
}
const DPR = Math.min(window.devicePixelRatio || 1, MOBILE ? 1.5 : 2);
// a phone can lose the GL context under memory pressure; reload once instead of showing a frozen page
canvas.addEventListener('webglcontextlost', (e) => {
  e.preventDefault();
  let again = false; try { again = sessionStorage.getItem('ctxlost') === '1'; sessionStorage.setItem('ctxlost', '1'); } catch (_) { /* ignore */ }
  if (again) fatal('The phone ran out of graphics memory. Close other tabs and reload.'); else location.reload();
});
// anything that goes wrong while loading must show on screen instead of hanging on the loader
function bootFailed(e) { if (!window.__tour || !window.__tour.ready) { console.error(e); $('loadtext').textContent = `Could not load the house: ${(e && (e.message || e.reason && e.reason.message)) || 'unknown error'}. Please reload.`; } }
window.addEventListener('error', bootFailed);
window.addEventListener('unhandledrejection', bootFailed);
renderer.setPixelRatio(DPR);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.AgXToneMapping;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(68, 1, 0.05, 150);
camera.rotation.order = 'YXZ';
const pmrem = new THREE.PMREMGenerator(renderer);
const envMap = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

// sky dome: horizon haze to zenith colour, darker below the horizon
const sky = new THREE.Mesh(new THREE.SphereGeometry(140, 24, 12), new THREE.ShaderMaterial({
  side: THREE.BackSide, depthWrite: false,
  uniforms: { top: { value: new THREE.Color() }, horizon: { value: new THREE.Color() }, ground: { value: new THREE.Color() } },
  vertexShader: 'varying vec3 d; void main(){ d = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: 'uniform vec3 top; uniform vec3 horizon; uniform vec3 ground; varying vec3 d; void main(){ float h = normalize(d).y; vec3 c = h > 0.0 ? mix(horizon, top, pow(h, 0.55)) : mix(horizon, ground, min(1.0, -h * 8.0)); gl_FragColor = vec4(c, 1.0); }',
}));
sky.renderOrder = -1; sky.frustumCulled = false;
scene.add(sky);

function resize() {
  const w = window.innerWidth, h = window.innerHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);
resize();

// ---------------------------------------------------------------- state
// portrait phones get a taller field of view so rooms do not feel cropped
const S = { x: 7.2, y: 5.6, level: 'g', onStair: false, h: 0, orbit: false, yaw: 0.6, pitch: -0.05, fov: window.innerWidth < window.innerHeight ? 84 : 68, mode: 'day', style: 0 };
let plan, matDefs, lmInfo, assets, nav, house;
const mats = new Map();          // "name|group" -> material
const texCache = new Map();
const lm = {};                   // lm[mode][group] = texture
let path = null, pathStuck = 0, autoYaw = false, controls = null, pendingOrbit = null, saved = null;
let autoTour = null, tourPlan = null;   // the tour that is running, and its planned path (planned once, when first started)
let measureOn = false;
let RA = null, raDrag = false;      // Rearrange mode (src/rearrange.js), created once the house has loaded; raDrag: a piece is being dragged
const mpts = [];
const keys = new Set();
let dirty = true;

// ---------------------------------------------------------------- loading
let loaded = 0, total = 1;
function progress(text) {
  $('bar').style.width = `${Math.min(100, Math.round((loaded / total) * 100))}%`;
  if (text) $('loadtext').textContent = text;
}
const texLoader = new THREE.TextureLoader();
let ktx2 = null;
function loadTex(url) {
  return new Promise((res, rej) => {
    if (url.endsWith('.ktx2')) {
      if (!ktx2) ktx2 = new KTX2Loader().setTranscoderPath('/basis/').detectSupport(renderer);
      ktx2.load(url, res, undefined, rej);
    } else texLoader.load(url, res, undefined, rej);
  });
}
function albedo(name) {
  if (texCache.has(name)) return texCache.get(name);
  const p = loadTex(`${BASE}tex/${name}.${assets.tex}`).catch((e) => { console.warn('texture', name, e); return null; }).then((t) => {
    if (!t) return null;
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.colorSpace = THREE.SRGBColorSpace;
    t.flipY = false;
    t.anisotropy = 4;
    dirty = true;
    return t;
  });
  texCache.set(name, p);
  return p;
}
async function loadLightmaps(mode, quality) {
  const info = lmInfo[mode];
  const ext = quality === 'lo' ? assets.lmLo : assets.lm;
  const jobs = Object.keys(info.maps).map(async (g) => {
    const t = await loadTex(`${BASE}lm/${g}_${mode}${quality === 'lo' ? '_lo' : ''}.${ext}`);
    t.flipY = false;
    t.colorSpace = THREE.SRGBColorSpace;
    t.channel = 1;
    t.generateMipmaps = false;
    t.minFilter = t.magFilter = THREE.LinearFilter;
    t.needsUpdate = true;
    lm[mode] = lm[mode] || {};
    const old = lm[mode][g];
    lm[mode][g] = t;
    if (old && old !== t) old.dispose();
    loaded++; progress();
  });
  await Promise.all(jobs);
  if (mode === S.mode) applyMode();
}

// standard materials take light from the lightmap only; the environment adds reflections, not fill light
const noIblDiffuse = THREE.ShaderChunk.lights_fragment_maps.replace('iblIrradiance += getIBLIrradiance( geometryNormal );', '');
function makeMaterial(name, group) {
  const d = matDefs[name] || { c: '#ff00ff' };
  const col = new THREE.Color(d.c);
  let m;
  if (group === 'glass' || d.a) {
    m = new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: d.a || 0.18, depthWrite: false, side: THREE.DoubleSide });
  } else if (group === 'flora') {
    m = new THREE.MeshBasicMaterial({ color: col, vertexColors: true });      // shading is in the vertex colours
  } else if (d.e) {
    m = new THREE.MeshBasicMaterial({ color: col });
    m.userData.emit = d.e;
  } else if (d.m || (d.r ?? 1) < 0.35) {
    m = new THREE.MeshStandardMaterial({ color: col, roughness: d.r ?? 0.5, metalness: d.m || 0, envMap, envMapIntensity: 0.5 });
    m.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace('#include <lights_fragment_maps>', noIblDiffuse); };
  } else {
    m = new THREE.MeshBasicMaterial({ color: col });
  }
  m.name = name;
  m.userData.base = name; m.userData.group = group; m.userData.def = d;
  if (d.t && !d.e) albedo(d.t).then((t) => { if (t && !m.userData.mapOverride) { m.map = t; m.needsUpdate = true; dirty = true; } });
  return m;
}

function groupOf(obj) {
  for (let o = obj; o; o = o.parent) {
    const n = (o.name || '').split('_')[0].replace(/\d+$/, '');
    if (GROUPS.includes(o.name)) return o.name;
    if (GROUPS.includes(n)) return n;
  }
  return 'furn';
}

function applyMode() {
  const M = MODES[S.mode], info = lmInfo[S.mode];
  scene.background = new THREE.Color(M.sky);
  // the dome writes display colours directly, so hand it sRGB values untouched
  for (const k of ['top', 'horizon', 'ground']) sky.material.uniforms[k].value.setHex(M[k], THREE.LinearSRGBColorSpace);
  renderer.toneMappingExposure = M.exposure;
  for (const m of mats.values()) {
    const g = m.userData.group;
    if (m.userData.emit) {
      const k = Math.min(2.2, 0.9 + 0.12 * m.userData.emit) * M.emit;
      m.color.set(m.userData.def.c).multiplyScalar(k);
    } else if (g === 'flora' || g === 'land') {
      m.color.set(m.userData.def.c).multiplyScalar(M[g]);                      // unbaked: one brightness per time of day
    } else if (lm[S.mode] && lm[S.mode][g] && 'lightMap' in m && !m.transparent) {
      if (m.lightMap !== lm[S.mode][g]) { m.lightMap = lm[S.mode][g]; m.needsUpdate = true; }
      m.lightMapIntensity = info.range * Math.PI;
    }
    if (m.isMeshStandardMaterial) m.envMapIntensity = M.env;
  }
  $('mode').textContent = M.icon;
  if (RA) RA.sync();
  dirty = true;
}

function applyStyle() {
  const v = plan.style.variants[S.style];
  const set = (base, hex) => { for (const m of mats.values()) if (m.userData.base === base) m.color.set(hex); };
  for (const m of mats.values()) {
    const sw = m.userData.def.swap;
    if (sw === 'wall') m.color.set(v.wall);
    else if (sw === 'accent') m.color.set(v.accent);
    else if (sw === 'fabric') m.color.set(v.fabric);
    else if (sw === 'wood') m.color.set(v.wood);
    else if (sw === 'floor') {
      m.userData.mapOverride = true;
      albedo(v.floor).then((t) => {
        if (!t || plan.style.variants[S.style] !== v) return;
        const tt = t.clone();
        const scale = (matDefs.floor_main.s || 0.6) / (v.floor === 'wood_oak' ? 1.0 : 0.6);
        tt.repeat.set(scale, scale); tt.needsUpdate = true;
        m.map = tt; m.needsUpdate = true; dirty = true;
      });
    }
  }
  set('rug_accent', v.accent);
  if (RA) RA.sync();
  dirty = true;
}

async function boot() {
  progress('Loading the house…');
  const j = (f) => fetch(BASE + f).then((r) => r.json());
  [plan, matDefs, lmInfo, assets] = await Promise.all([j('plan.json'), j('materials.json'), j('lightmaps.json'), j('assets.json')]);
  nav = new Nav(plan);
  if (!plan.basement) {                                   // a SaaS house (tools/generic_plan.py): bounds and orbit from its slab
    const H = plan.floor_slabs[0], cx = (H[0] + H[2]) / 2, cy = (H[1] + H[3]) / 2, r = Math.max(H[2] - H[0], H[3] - H[1]);
    MAP_HOUSE = [H[0] - 0.4, H[1] - 0.4, H[2] + 0.4, H[3] + 0.4];
    ORBIT_HOME = { pos: [cx + r * 1.1, 1.2 + r * 0.6, cy + r * 1.3], target: [cx, 1.2, cy] };
  }
  if (!lmInfo.evening) $('mode').style.display = 'none';   // fast bakes have the day lightmaps only
  total = 100 + Object.keys(lmInfo.day.maps).length * 2;
  readHash();
  const draco = new DRACOLoader().setDecoderPath('/draco/');
  const gltf = await new Promise((res, rej) => new GLTFLoader().setDRACOLoader(draco).load(BASE + assets.glb, res, (e) => {
    if (e.total) { loaded = Math.round((e.loaded / e.total) * 100); progress(); }
  }, rej));
  loaded = 100; progress('Lighting the rooms…');
  house = gltf.scene;
  house.traverse((o) => {
    if (!o.isMesh) return;
    const g = groupOf(o);
    const key = `${o.material.name}|${g}`;
    if (!mats.has(key)) mats.set(key, makeMaterial(o.material.name, g));
    o.material = mats.get(key);
    o.userData.group = g;
    if (g === 'glass') o.renderOrder = 2;
    o.matrixAutoUpdate = false; o.updateMatrix();
  });
  scene.add(house);
  buildUI();
  applyStyle();
  try { await loadLightmaps(S.mode, 'lo'); } catch (e) { console.warn('preview lightmaps', e); }   // low-quality preview first
  applyMode();
  $('loader').classList.add('done');
  if (pendingOrbit) enterOrbit(pendingOrbit);
  window.__tour.ready = true;
  setTimeout(() => $('hint').classList.add('off'), 6000);
  // the client's own furniture layout loads after the house is on screen
  RA = new Rearrange({
    scene, camera, canvas, house, plan, base: BASE, assets, lmInfo, mode: () => S.mode, dirty: () => { dirty = true; }, toast,
    onLayout: layoutChanged, onDrag: (on) => { raDrag = on; if (on) { ptrs.clear(); canvas.classList.remove('drag'); } },
  });
  RA.load().then((n) => { if (n) toast(`Your furniture layout (${n} moved)`); }).catch((e) => console.warn('layout', e)).finally(() => { window.__tour.layoutReady = true; });
  loadLightmaps(S.mode, 'hi').then(() => {           // then full quality, then (desktop only) the other time of day
    const other = S.mode === 'day' ? 'evening' : 'day';
    if (MOBILE || !lmInfo[other]) return null;
    return loadLightmaps(other, 'lo').then(() => loadLightmaps(other, 'hi'));
  }).catch((e) => console.warn('lightmap load', e));
}

// ---------------------------------------------------------------- UI
function toast(t) { const e = $('toast'); e.textContent = t; e.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove('on'), 2200); }

// standing spots for the rooms that are not in plan.views: the basement, its stair, and the forecourt
const EXTRA_VIEWS = {
  basement: { level: 'b', pos: [2.6, 3.4], look: [7.7, 8.4] },
  bstair: { level: 'b', pos: [0.7, 0.4], look: [3.5, -0.45] },
  outside: { level: 'g', pos: [15.2, 3.4], look: [9.5, 3.2] },
};
function jump(room) {
  const v = (plan.basement && EXTRA_VIEWS[room]) || plan.views[room] || (plan.upper && plan.upper.views && plan.upper.views[room]);
  if (!v) return;
  stopTour();
  if (S.orbit) exitOrbit(false);
  $('fade').classList.add('on');
  setTimeout(() => {
    const level = v.level || 'g';
    const p = nav.nearestFree(v.pos[0], v.pos[1], 1.5, level) || v.pos;
    S.level = level; S.x = p[0]; S.y = p[1]; S.onStair = false; S.h = nav.height(p[0], p[1], S); path = null;
    S.yaw = Math.atan2(-(v.look[0] - p[0]), -(v.look[1] - p[1]));
    S.pitch = -0.08;
    dirty = true;
    $('fade').classList.remove('on');
  }, 170);
}

// phones keep one time of day in GPU memory: load the other on demand and free the one just left
function freeMode(mode) { const g = lm[mode]; if (!g) return; for (const t of Object.values(g)) t.dispose(); delete lm[mode]; }
async function ensureMode(mode) {
  if (!MOBILE || lm[mode] || !lmInfo[mode]) return;
  try { await loadLightmaps(mode, 'lo'); } catch (e) { console.warn('lightmaps', e); return; }
  freeMode(mode === 'day' ? 'evening' : 'day');
  loadLightmaps(mode, 'hi').catch((e) => console.warn('lightmap hi', e));
}

function buildUI() {
  const up = plan.upper && plan.upper.views ? plan.upper.rooms.filter((r) => plan.upper.views[r.id]) : [];            // the terrace, when the stair reaches it
  const chips = [...plan.rooms, ...up, ...(plan.basement ? [{ id: 'outside', name: 'Outside' }, ...plan.basement.rooms] : [])];   // a SaaS house: its rooms (and terrace) only
  for (const r of chips) {
    const b = document.createElement('button');
    b.textContent = r.name; b.dataset.room = r.id;
    b.onclick = () => jump(r.id);
    $('rooms').appendChild(b);
  }
  $('orbit').onclick = () => (S.orbit ? exitOrbit(true) : enterOrbit());
  $('tour').onclick = (e) => { if (autoTour) stopTour(); else startTour(); e.currentTarget.blur(); };   // blur: a later key press must not press the button again
  $('rearrange').onclick = (e) => { if (RA && RA.on) exitRearrange(); else enterRearrange(); e.currentTarget.blur(); };
  $('rmove').onclick = () => raMode('translate');
  $('rturn').onclick = () => raMode('rotate');
  $('r15').onclick = () => { if (!RA || !RA.sel) toast('Tap a piece first'); else RA.turnBy(Math.PI / 12); };
  $('rreset').onclick = () => { if (RA) RA.reset(); };
  $('rdone').onclick = () => exitRearrange();
  $('mode').onclick = () => { S.mode = S.mode === 'day' ? 'evening' : 'day'; applyMode(); ensureMode(S.mode); toast(S.mode === 'day' ? 'Daylight' : 'Evening lights'); writeHash(); };
  $('style').onclick = () => { S.style = (S.style + 1) % plan.style.variants.length; applyStyle(); toast(`Finishes: ${plan.style.variants[S.style].name}`); writeHash(); };
  $('measure').onclick = () => {
    measureOn = !measureOn;
    $('measure').classList.toggle('on', measureOn);
    canvas.classList.toggle('measure', measureOn);
    clearMeasure();
    toast(measureOn ? 'Tap two points to measure' : 'Measure off');
  };
  $('share').onclick = async () => {
    writeHash();
    const url = location.href;
    try {
      if (navigator.share) await navigator.share({ title: document.title, url });
      else { await navigator.clipboard.writeText(url); toast('Link copied'); }
    } catch (e) { if (e && e.name !== 'AbortError') { toast('Copy the address bar link'); } }
  };
  const map = $('map');
  map.addEventListener('pointerdown', (e) => {
    const r = map.getBoundingClientRect();
    const [x, y] = mapToPlan((e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height);
    const room = nav.roomAt(x, y, S.level);
    if (room && ((plan.basement && EXTRA_VIEWS[room.id]) || plan.views[room.id] || (plan.upper && plan.upper.views && plan.upper.views[room.id]))) jump(room.id);
    e.stopPropagation();
  });
}

// plan bounds shown on the minimap (x0, y0, x1, y1): the house, the plot when you are outside, the basement and the road below it
let MAP_HOUSE = [-0.4, -1.3, 12.7, 12.5];   // a SaaS house: its slab + 0.4 m (set in boot)
const MAP_PLOT = [-4.8, -3.0, 17.2, 14.4], MAP_BSMT = [-0.4, -6.4, 10.6, 11.6];
function mapBounds() {
  if (S.level === 'b') return MAP_BSMT;
  const r = nav.roomAt(S.x, S.y, 'g');
  return r && r.id === 'outside' ? MAP_PLOT : MAP_HOUSE;
}
function mapToPlan(u, v) {
  const B = mapBounds(), w = B[2] - B[0], h = B[3] - B[1], s = Math.max(w, h);
  return [B[0] + (u - (1 - w / s) / 2) * s, B[1] + (v - (1 - h / s) / 2) * s];
}
let lastRoom = null;
function drawMap() {
  const c = $('map'), g = c.getContext('2d'), N = c.width;
  const B = mapBounds(), w = B[2] - B[0], h = B[3] - B[1], s = Math.max(w, h), k = N / s;
  const X = (x) => (x - B[0] + (s - w) / 2) * k, Y = (y) => (y - B[1] + (s - h) / 2) * k;
  const box = (q, fill, stroke) => { if (fill) { g.fillStyle = fill; g.fillRect(X(q[0]), Y(q[1]), (q[2] - q[0]) * k, (q[3] - q[1]) * k); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = 1; g.strokeRect(X(q[0]), Y(q[1]), (q[2] - q[0]) * k, (q[3] - q[1]) * k); } };
  g.clearRect(0, 0, N, N);
  const cur = nav.roomAt(S.x, S.y, S.level);
  const hi = (r) => (cur && cur.id === r.id ? 'rgba(185,96,58,0.30)' : 'rgba(28,26,24,0.06)');
  const wall = (q) => { g.fillStyle = '#1c1a18'; g.fillRect(X(q[0]), Y(q[1]), Math.max(1.5, (q[2] - q[0]) * k), Math.max(1.5, (q[3] - q[1]) * k)); };
  if (S.level === 'u' && plan.upper) {
    const up = plan.upper;
    for (const q of plan.roof_slabs) box(q, 'rgba(120,110,100,0.10)', 'rgba(28,26,24,0.25)');
    for (const r of up.parapet.rects) wall(r);
    for (const wl of up.head.walls) wall(wl.rect);
    box(up.head.roof.rect, 'rgba(28,26,24,0.06)', null);
    for (const t of nav.cl.treads) { g.beginPath(); t.poly.forEach((p, i) => (i ? g.lineTo(X(p[0]), Y(p[1])) : g.moveTo(X(p[0]), Y(p[1])))); g.closePath(); g.strokeStyle = 'rgba(28,26,24,0.30)'; g.stroke(); }
  } else if (S.level === 'b') {
    const bs = plan.basement;
    box(nav.road, 'rgba(60,60,64,0.14)'); box(bs.ramp.rect, 'rgba(60,60,64,0.22)');
    for (const r of bs.rooms) for (const q of r.rects) box(q, hi(r));
    box(bs.tank.outer, null, 'rgba(28,26,24,0.35)');
    for (const wl of bs.walls) wall(wl.rect);
    for (const q of bs.columns) wall(q);
    for (const run of bs.stair.runs) box(run.rect, null, 'rgba(28,26,24,0.35)');
    box(bs.stair.platform, null, 'rgba(28,26,24,0.35)');
  } else {
    if (mapBounds() === MAP_PLOT) { box(nav.plot, 'rgba(90,140,70,0.10)', 'rgba(28,26,24,0.45)'); box(nav.pit, 'rgba(60,60,64,0.25)'); for (const q of plan.site.solids) box(q, 'rgba(28,26,24,0.18)'); }
    for (const r of plan.rooms) for (const q of r.rects) box(q, hi(r));
    for (const wl of plan.walls) wall(wl.rect);
    g.strokeStyle = 'rgba(28,26,24,0.35)'; g.lineWidth = 1;
    for (const st of plan.stairs || []) {
      if (st.climb) { for (const t of st.climb.treads) { g.beginPath(); t.poly.forEach((p, i) => (i ? g.lineTo(X(p[0]), Y(p[1])) : g.moveTo(X(p[0]), Y(p[1])))); g.closePath(); g.strokeStyle = 'rgba(28,26,24,0.30)'; g.stroke(); } continue; }
      for (const run of st.runs) box(run.rect, null, 'rgba(28,26,24,0.35)');
    }
    if (plan.verandah) box(plan.verandah.steps.rect, null, 'rgba(28,26,24,0.5)');
  }
  if (path && path.length) {
    g.strokeStyle = 'rgba(185,96,58,0.9)'; g.lineWidth = 2; g.setLineDash([4, 4]); g.beginPath(); g.moveTo(X(S.x), Y(S.y));
    for (const p of path) g.lineTo(X(p[0]), Y(p[1]));
    g.stroke(); g.setLineDash([]);
  }
  // you are here: dot + view cone
  const px = X(S.x), py = Y(S.y), a = -S.yaw - Math.PI / 2;
  g.fillStyle = 'rgba(185,96,58,0.35)';
  g.beginPath(); g.moveTo(px, py); g.arc(px, py, 34, a - 0.5, a + 0.5); g.closePath(); g.fill();
  g.fillStyle = '#b9603a'; g.strokeStyle = '#fff'; g.lineWidth = 3;
  g.beginPath(); g.arc(px, py, 8, 0, Math.PI * 2); g.fill(); g.stroke();
  const key = S.orbit ? 'orbit' : `${S.level}:${cur ? cur.id : ''}:${S.onStair}`;
  if (key !== lastRoom) {
    lastRoom = key;
    $('roomname').textContent = S.orbit ? 'Outside view' : S.onStair ? 'Staircase' : cur ? cur.name : 'Outside';
    $('roomsize').textContent = cur && !S.onStair && !S.orbit ? cur.written_size : '';
    for (const b of $('rooms').children) b.classList.toggle('on', !S.orbit && !!cur && b.dataset.room === cur.id);
  }
}

// ---------------------------------------------------------------- share link
function writeHash() {
  const v = plan.style.variants[S.style].id;
  const o = S.orbit ? `&o=${[...camera.position.toArray(), ...controls.target.toArray()].map((n) => n.toFixed(1)).join(',')}` : '';
  history.replaceState(null, '', `#p=${S.x.toFixed(2)},${S.y.toFixed(2)},${S.yaw.toFixed(2)},${S.pitch.toFixed(2)}&l=${S.level}&m=${S.mode}&s=${v}${o}`);
}
function readHash() {
  const q = new URLSearchParams(location.hash.slice(1));
  const p = (q.get('p') || '').split(',').map(Number);
  const lvl = q.get('l') === 'b' ? 'b' : q.get('l') === 'u' && plan.upper ? 'u' : 'g';
  if (p.length === 4 && p.every(Number.isFinite)) {
    const f = nav.nearestFree(p[0], p[1], 3, lvl);
    if (f) { S.level = lvl; S.x = f[0]; S.y = f[1]; S.yaw = p[2]; S.pitch = Math.max(-1.2, Math.min(1.2, p[3])); S.h = nav.height(f[0], f[1], S); }
  } else {
    const v = plan.views.living || Object.values(plan.views)[0];
    const f = nav.nearestFree(v.pos[0], v.pos[1], 3, 'g') || v.pos;    // never start inside furniture (a free view is kept as is)
    S.x = f[0]; S.y = f[1]; S.yaw = Math.atan2(-(v.look[0] - v.pos[0]), -(v.look[1] - v.pos[1]));
  }
  if (q.get('m') === 'evening' && lmInfo.evening) S.mode = 'evening';
  const o = (q.get('o') || '').split(',').map(Number);
  if (o.length === 6 && o.every(Number.isFinite)) pendingOrbit = o;
  const i = plan.style.variants.findIndex((v) => v.id === q.get('s'));
  if (i >= 0) S.style = i;
}

// ---------------------------------------------------------------- picking, walking, measuring
const ray = new THREE.Raycaster();
function pick(cx, cy) {
  const r = canvas.getBoundingClientRect();
  ray.setFromCamera(new THREE.Vector2(((cx - r.left) / r.width) * 2 - 1, -((cy - r.top) / r.height) * 2 + 1), camera);
  const hits = ray.intersectObject(house, true).filter((h) => h.object.userData.group !== 'glass');
  return hits[0] || null;
}
const marker = new THREE.Mesh(new THREE.RingGeometry(0.16, 0.22, 32), new THREE.MeshBasicMaterial({ color: 0xb9603a, transparent: true, opacity: 0.9, depthTest: false }));
marker.rotation.x = -Math.PI / 2; marker.visible = false; marker.renderOrder = 5; scene.add(marker);

function walkTo(hit) {
  const p = hit.point;
  const U = plan.upper;                                  // the roof terrace: its floor is at U.z, the treads below it
  const level = p.y < -1.5 ? 'b' : U && p.y >= U.z - 0.1 ? 'u' : 'g';   // basement floor and the road are 2 m or more below the ground floor
  const stair = level === 'g' && nav.onStairArea(p.x, p.z) && p.y > 0.12 && p.y < (U ? U.z - 0.1 : 3.4);
  const route = nav.route(S, { x: p.x, y: p.z, stair, level });
  if (!route || !route.length) { toast('Can\'t walk there'); return; }
  path = route; pathStuck = 0; autoYaw = true;
  const end = route[route.length - 1];
  marker.position.set(end[0], p.y + 0.02, end[1]); marker.visible = true;
  dirty = true;
}

const mline = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0xb9603a, depthTest: false }));
mline.renderOrder = 6; mline.visible = false; scene.add(mline);
const mdots = [0, 1].map(() => { const d = new THREE.Mesh(new THREE.SphereGeometry(0.035, 12, 8), new THREE.MeshBasicMaterial({ color: 0xb9603a, depthTest: false })); d.renderOrder = 6; d.visible = false; scene.add(d); return d; });
function clearMeasure() { mpts.length = 0; mline.visible = false; mdots.forEach((d) => (d.visible = false)); $('mlabel').style.display = 'none'; dirty = true; }
function feetInches(m) { const inches = Math.round(m / 0.0254); return `${Math.floor(inches / 12)}' ${inches % 12}"`; }
function measureTap(hit) {
  if (mpts.length === 2) clearMeasure();
  mpts.push(hit.point.clone());
  mdots[mpts.length - 1].position.copy(hit.point); mdots[mpts.length - 1].visible = true;
  if (mpts.length === 2) {
    mline.geometry.setFromPoints(mpts); mline.visible = true;
    const d = mpts[0].distanceTo(mpts[1]);
    $('mlabel').textContent = `${d.toFixed(2)} m · ${feetInches(d)}`;
    $('mlabel').style.display = 'block';
    window.__tour.lastMeasure = d;
  }
  dirty = true;
}

// ---------------------------------------------------------------- input
const ptrs = new Map();
let pinch0 = 0, fov0 = S.fov, moved = 0, downAt = 0;
canvas.addEventListener('pointerdown', (e) => {
  if (S.orbit) return;                                  // OrbitControls owns the pointer in the outside view
  canvas.setPointerCapture(e.pointerId);
  ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (ptrs.size === 1) { moved = 0; downAt = performance.now(); }
  if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch0 = Math.hypot(a.x - b.x, a.y - b.y); fov0 = S.fov; moved = 99; }
  canvas.classList.add('drag');
  $('hint').classList.add('off');
});
canvas.addEventListener('pointermove', (e) => {
  if (S.orbit) return;
  const p = ptrs.get(e.pointerId);
  if (!p || raDrag) return;
  const dx = e.clientX - p.x, dy = e.clientY - p.y;
  p.x = e.clientX; p.y = e.clientY;
  if (ptrs.size === 1) {
    moved += Math.abs(dx) + Math.abs(dy);
    if (moved > 6) {
      const k = 0.0042 * (S.fov / 68);
      S.yaw += dx * k; S.pitch = Math.max(-1.25, Math.min(1.25, S.pitch + dy * k));
      autoYaw = false; dirty = true;
    }
  } else if (ptrs.size === 2) {
    const [a, b] = [...ptrs.values()];
    const d = Math.hypot(a.x - b.x, a.y - b.y);
    if (pinch0 > 0) { S.fov = Math.max(28, Math.min(95, fov0 * (pinch0 / d))); dirty = true; }
  }
});
function up(e) {
  if (S.orbit) return;
  const had = ptrs.delete(e.pointerId);
  if (!ptrs.size) canvas.classList.remove('drag');
  if (!had || ptrs.size) return;
  if (moved <= 6 && performance.now() - downAt < 450) {
    const hit = pick(e.clientX, e.clientY);
    if (!hit) return;
    if (RA && RA.on && RA.tap(hit)) return;
    if (measureOn) measureTap(hit); else walkTo(hit);
  } else writeHashSoon();
}
canvas.addEventListener('pointerup', up);
canvas.addEventListener('pointercancel', (e) => { ptrs.delete(e.pointerId); });
canvas.addEventListener('wheel', (e) => { if (S.orbit) return; stopTour(); S.fov = Math.max(28, Math.min(85, S.fov + e.deltaY * 0.03)); dirty = true; e.preventDefault(); }, { passive: false });
window.addEventListener('keydown', (e) => { if (S.orbit) return; if (autoTour) { stopTour(); return; } if (e.target.tagName !== 'INPUT') { keys.add(e.code); $('hint').classList.add('off'); } });   // the key that ends a tour only ends it
window.addEventListener('keyup', (e) => keys.delete(e.code));
window.addEventListener('blur', () => keys.clear());
let hashT = 0;
function writeHashSoon() { clearTimeout(hashT); hashT = setTimeout(() => plan && writeHash(), 400); }

// ---------------------------------------------------------------- outside (orbit) view
let ORBIT_HOME = { pos: [31, 3.4, -6.5], target: [6.5, 1.2, 5.6] };   // the exterior reference's viewpoint, looking at the house (a SaaS house: set in boot)
function enterOrbit(pose) {
  if (S.orbit) return;
  stopTour();
  exitRearrange();
  saved = { x: S.x, y: S.y, level: S.level, onStair: S.onStair, h: S.h, yaw: S.yaw, pitch: S.pitch, fov: S.fov };
  S.orbit = true; path = null; marker.visible = false;
  if (measureOn) $('measure').onclick();
  if (!controls) {
    controls = new OrbitControls(camera, canvas);
    Object.assign(controls, { enablePan: false, enableDamping: true, dampingFactor: 0.08, minDistance: 8, maxDistance: 35, minPolarAngle: 0.2, maxPolarAngle: 1.45, rotateSpeed: 0.7 });   // polar limit keeps the camera above the ground
    controls.addEventListener('change', () => { dirty = true; writeHashSoon(); });
  }
  const p = pose ? pose.slice(0, 3) : ORBIT_HOME.pos, t = pose ? pose.slice(3) : ORBIT_HOME.target;
  controls.target.set(...t);
  camera.position.set(...p);
  camera.fov = window.innerWidth < window.innerHeight ? 62 : 50; camera.updateProjectionMatrix();
  controls.enabled = true; controls.update();
  document.body.classList.add('orbit'); $('orbit').classList.add('on');
  lastRoom = null; dirty = true; writeHash();
  toast('Drag to orbit · pinch to zoom');
}
function exitOrbit(restore) {
  if (!S.orbit) return;
  S.orbit = false; controls.enabled = false;
  if (saved) Object.assign(S, saved);
  camera.fov = S.fov; camera.updateProjectionMatrix();
  document.body.classList.remove('orbit'); $('orbit').classList.remove('on');
  lastRoom = null; dirty = true; writeHash();
}

// ---------------------------------------------------------------- auto tour
// About 30 s from the main door through the rooms in plan.views order (src/tour.js plans the path on the walkable cells).
// The camera is placed from the tour clock each frame, so the walker state S stays the single source of position and look.
// Any tap, key press or mouse wheel ends it where it stands and gives the controls back.
function startTour() {
  if (!house || autoTour) return;
  exitRearrange();
  if (!tourPlan) { try { tourPlan = planTour(plan, nav); } catch (e) { console.warn('tour', e); } }
  if (!tourPlan) { toast('The tour is not available for this house'); return; }
  const run = (autoTour = { t: 0, ready: false, room: null });
  if (S.orbit) exitOrbit(false);
  if (measureOn) $('measure').onclick();
  path = null; marker.visible = false; keys.clear(); ptrs.clear(); canvas.classList.remove('drag');
  document.body.classList.add('touring');
  Object.assign($('tour'), { textContent: '■', title: 'Stop the tour' }); $('tour').classList.add('on'); $('tour').setAttribute('aria-label', 'Stop the tour');
  $('fade').classList.add('on');
  setTimeout(() => {                                    // cut to the main door behind the same quick fade as jumping to a room
    if (autoTour !== run) return;
    const c = tourPlan.at(0);
    S.level = 'g'; S.onStair = false; S.x = c.x; S.y = c.y; S.yaw = c.yaw; S.pitch = c.pitch; S.h = nav.height(c.x, c.y, S);
    run.ready = true; lastRoom = null; dirty = true;
    $('fade').classList.remove('on');
  }, 170);
  toast('Tap anywhere to stop the tour');
}
function stopTour(finished) {
  if (!autoTour) return;
  autoTour = null;
  document.body.classList.remove('touring');
  Object.assign($('tour'), { textContent: '▶︎', title: 'Auto tour of every room' }); $('tour').classList.remove('on'); $('tour').setAttribute('aria-label', 'Start the auto tour');
  $('fade').classList.remove('on');
  S.yaw = Math.atan2(Math.sin(S.yaw), Math.cos(S.yaw));
  lastRoom = null; dirty = true; writeHashSoon();
  if (finished) toast('End of the tour');
}
function tourStep(raw) {
  const run = autoTour;
  if (!run.ready) return;
  run.t = Math.min(tourPlan.duration, run.t + Math.min(raw, 0.25));          // wall-clock time, so a slow phone gets there on time; a hidden tab stops the clock
  const c = tourPlan.at(run.t);
  S.x = c.x; S.y = c.y; S.yaw = c.yaw; S.pitch = c.pitch; S.h = nav.height(c.x, c.y, S);
  const r = nav.roomAt(c.x, c.y, 'g');
  if (r && r.id !== run.room) { run.room = r.id; $('tourname').textContent = r.name; }
  $('tourprog').style.width = `${(c.progress * 100).toFixed(1)}%`;
  dirty = true;
  if (run.t >= tourPlan.duration) stopTour(true);
}
// a tap spent on stopping the tour does not also walk to the spot; taps on buttons still do their job (the tour button itself toggles)
document.addEventListener('pointerdown', (e) => { if (autoTour && !(e.target.closest && e.target.closest('#tour'))) { stopTour(); if (e.target === canvas) e.stopPropagation(); } }, true);

// ---------------------------------------------------------------- rearrange furniture (src/rearrange.js)
function enterRearrange() {
  if (!RA || RA.on) return;
  stopTour();
  if (S.orbit) exitOrbit(false);
  if (measureOn) $('measure').onclick();
  path = null; marker.visible = false;
  RA.enter(); raMode('translate');
  document.body.classList.add('rearrange'); $('rearrange').classList.add('on');
  toast('Tap a piece of furniture to move it');
}
function exitRearrange() {
  if (!RA || !RA.on) return;
  RA.exit(); raDrag = false;
  document.body.classList.remove('rearrange'); $('rearrange').classList.remove('on');
  dirty = true;
}
function raMode(m) { if (!RA) return; RA.setMode(m); $('rmove').classList.toggle('on', m === 'translate'); $('rturn').classList.toggle('on', m === 'rotate'); }
// a moved piece changes where the walker can go: rebuild collision and paths from the plan with the layout applied
function layoutChanged(p) {
  nav = new Nav(p);
  tourPlan = null;
  if (!nav.free(S.x, S.y, S.level)) { const f = nav.nearestFree(S.x, S.y, 2, S.level); if (f) { S.x = f[0]; S.y = f[1]; } }
  path = null; marker.visible = false; dirty = true;
}

// ---------------------------------------------------------------- frame loop
function step(dt, raw) {
  if (autoTour) { tourStep(raw); return; }
  let fx = 0, fz = 0;
  if (keys.has('KeyW') || keys.has('ArrowUp')) fz += 1;
  if (keys.has('KeyS') || keys.has('ArrowDown')) fz -= 1;
  if (keys.has('KeyA')) fx -= 1;
  if (keys.has('KeyD')) fx += 1;
  if (keys.has('ArrowLeft')) { S.yaw += 1.8 * dt; dirty = true; }
  if (keys.has('ArrowRight')) { S.yaw -= 1.8 * dt; dirty = true; }
  if (fx || fz) {
    path = null; marker.visible = false;
    const sp = (keys.has('ShiftLeft') || keys.has('ShiftRight') ? 3.2 : 1.9) * dt / Math.hypot(fx, fz);
    const sin = Math.sin(S.yaw), cos = Math.cos(S.yaw);
    nav.move(S, (-sin * fz + cos * fx) * sp, (-cos * fz - sin * fx) * sp);
    dirty = true; writeHashSoon();
  } else if (path && path.length) {
    const t = path[0], dx = t[0] - S.x, dy = t[1] - S.y, d = Math.hypot(dx, dy);
    if (d < 0.12) { path.shift(); if (!path.length) { path = null; marker.visible = false; writeHashSoon(); } }
    else {
      const sp = Math.min(d, 1.7 * dt), bx = S.x, by = S.y;
      nav.move(S, (dx / d) * sp, (dy / d) * sp);
      if (Math.hypot(S.x - bx, S.y - by) < sp * 0.25) { pathStuck += dt; if (pathStuck > 0.7) { path = null; marker.visible = false; } } else pathStuck = 0;
      if (autoYaw) {
        const want = Math.atan2(-dx, -dy);
        let diff = want - S.yaw; diff = Math.atan2(Math.sin(diff), Math.cos(diff));
        S.yaw += diff * Math.min(1, dt * 2.2);
      }
    }
    dirty = true;
  }
  const th = nav.height(S.x, S.y, S);
  if (Math.abs(th - S.h) > 1e-4) { S.h += (th - S.h) * Math.min(1, dt * 10); dirty = true; }
}

let last = performance.now(), frames = 0, fpsT = last;
function frame(now) {
  const raw = (now - last) / 1000, dt = Math.min(0.05, raw); last = now;
  if (house && S.orbit) {
    const moved = controls.update();
    if (moved || dirty) { sky.position.copy(camera.position); renderer.render(scene, camera); drawMap(); dirty = false; frames++; }
  } else if (house) {
    step(dt, raw);
    if (dirty) {
      camera.position.set(S.x, plan.meta.eye + S.h, S.y);
      sky.position.copy(camera.position);
      camera.rotation.set(S.pitch, S.yaw, 0);
      if (camera.fov !== S.fov) { camera.fov = S.fov; camera.updateProjectionMatrix(); }
      renderer.render(scene, camera);
      drawMap();
      if (mpts.length === 2) {
        const mid = mpts[0].clone().add(mpts[1]).multiplyScalar(0.5).project(camera);
        const l = $('mlabel');
        l.style.display = mid.z < 1 ? 'block' : 'none';
        l.style.left = `${(mid.x * 0.5 + 0.5) * window.innerWidth}px`; l.style.top = `${(-mid.y * 0.5 + 0.5) * window.innerHeight}px`;
      }
      dirty = false; frames++;
    }
  }
  if (now - fpsT > 1000) { window.__tour.fps = frames; frames = 0; fpsT = now; }
  requestAnimationFrame(frame);
}

// hooks for automated checks (collision, performance)
window.__tour = {
  ready: false, fps: 0, state: S,
  teleport(x, y, yaw = 0, level = 'g') { if (S.orbit) exitOrbit(); S.level = level; S.x = x; S.y = y; S.yaw = yaw; S.onStair = false; S.h = nav.height(x, y, S); path = null; dirty = true; },
  // push the walker in a straight line for `dist` metres in small steps, as held keys would
  push(dx, dy, dist) { const n = Math.ceil(dist / 0.03), l = Math.hypot(dx, dy); for (let i = 0; i < n; i++) nav.move(S, (dx / l) * 0.03, (dy / l) * 0.03); dirty = true; return { x: S.x, y: S.y, onStair: S.onStair, level: S.level }; },
  room() { const r = nav.roomAt(S.x, S.y, S.level); return r ? r.id : null; },
  route(x, y, level = S.level) { return nav.route(S, { x, y, stair: false, level }); },
  orbit(on) { if (on) enterOrbit(); else exitOrbit(); },
  orbitInfo() { return { on: S.orbit, cam: camera.position.toArray(), target: controls ? controls.target.toArray() : null, dist: controls ? camera.position.distanceTo(controls.target) : 0, polar: controls ? controls.getPolarAngle() : 0, hash: location.hash }; },
  tourInfo() { return { on: !!autoTour, ready: !!(autoTour && autoTour.ready), t: autoTour ? autoTour.t : 0, duration: tourPlan ? tourPlan.duration : 0, strict: tourPlan ? tourPlan.strict : null }; },
  tourStop() { stopTour(); },
  tourSeek(t) { if (autoTour) autoTour.t = Math.min(tourPlan.duration, Math.max(0, t)); },
  walkable(x, y) { return nav.free(x, y, 'g'); },
  // time n full frames; readPixels forces the GPU to finish each frame before the clock stops
  benchmark(n = 120) {
    const gl = renderer.getContext(), px = new Uint8Array(4), t = performance.now();
    for (let i = 0; i < n; i++) { S.yaw += 0.05; camera.rotation.set(S.pitch, S.yaw, 0); renderer.render(scene, camera); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); }
    return (n * 1000) / (performance.now() - t);
  },
  info() { return { calls: renderer.info.render.calls, tris: renderer.info.render.triangles, tex: renderer.info.memory.textures, geo: renderer.info.memory.geometries }; },
  force() { dirty = true; },
  // rearrange mode (M5)
  rearrange(on) { if (on) enterRearrange(); else exitRearrange(); return !!(RA && RA.on); },
  raSelect(id) { return RA && RA.on ? !!RA.select(id) : false; },
  raHandle(name) { return RA ? RA.handle(name) : null; },
  raDrop(id, x, z, rotationY = 0) { if (!RA || !RA.on) return null; RA.select(id); RA.before = RA.poseOf(RA.sel); return RA.drop({ x, z, rotationY }); },
  raPose(id) { const pc = RA && RA.pieces.get(id); return pc && pc.obj.visible ? { ...RA.poseOf(pc), moved: pc.moved, red: pc.meshes.some((m) => m.material.color && m.material.color.getHex() === 0xd2452f) } : null; },
  raState() { return RA ? { on: RA.on, sel: RA.sel ? RA.sel.id : null, items: RA.items(), status: RA.status, store: RA.store.kind, prepMs: RA.prepMs || 0, pieces: [...RA.pieces.values()].filter((p) => p.obj.visible).map((p) => ({ id: p.id, meshes: p.meshes.length, placeholder: !!p.meshes[0].userData.placeholder })) } : null; },
  raMaterials(id) { const pc = RA && RA.pieces.get(id); return pc ? pc.meshes.map((m, k) => ({ orig: pc.orig[k].name, type: pc.orig[k].type, c: pc.orig[k].color.getHexString(), map: !!pc.orig[k].map, now: m.material.name, nc: m.material.color.getHexString() })) : null; },
  raReset() { return RA ? RA.reset() : null; },
  aim(yaw, pitch) { S.yaw = yaw; S.pitch = pitch; dirty = true; },
  project(x, y, z) { camera.position.set(S.x, plan.meta.eye + S.h, S.y); camera.rotation.set(S.pitch, S.yaw, 0); camera.updateMatrixWorld(); const v = new THREE.Vector3(x, y, z).project(camera); const r = canvas.getBoundingClientRect(); return { x: r.left + (v.x * 0.5 + 0.5) * r.width, y: r.top + (-v.y * 0.5 + 0.5) * r.height, z: v.z }; },
  pickAt(cx, cy) { const h = pick(cx, cy); return h ? { name: h.object.name, group: h.object.userData.group, mat: h.object.material.name, point: h.point.toArray(), uv1: h.uv1 ? h.uv1.toArray() : null } : null; },
  grid(x0, y0, x1, y1, level = 'g') { const rows = []; for (let y = y0; y < y1; y += 0.1) { let r = ''; for (let x = x0; x < x1; x += 0.1) r += nav.free(x, y, level) ? '.' : '#'; rows.push(r); } return rows.join('\n'); },
  exposure(v) { renderer.toneMappingExposure = v; dirty = true; },
  debug() { const o = []; house.traverse((m) => { if (m.isMesh && o.length < 6) o.push({ n: m.name, p: m.parent.name, g: m.userData.group, mat: m.material.name, type: m.material.type, lm: !!m.material.lightMap, lmi: m.material.lightMapIntensity, attrs: Object.keys(m.geometry.attributes) }); }); return o; },
};

boot().catch((e) => { console.error(e); $('loadtext').textContent = 'Could not load the house. Please reload.'; });
requestAnimationFrame(frame);
