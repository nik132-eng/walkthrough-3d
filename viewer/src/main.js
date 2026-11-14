import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';
import { KTX2Loader } from 'three/examples/jsm/loaders/KTX2Loader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { Nav } from './nav.js';

const $ = (id) => document.getElementById(id);
const BASE = '/house/';
const GROUPS = ['fc', 'walls', 'furn', 'site', 'emit', 'glass'];
const MODES = {
  day: { sky: 0xcfe2f3, top: 0x5f9be8, horizon: 0xdfeaf7, ground: 0x7d8a6a, exposure: 1.6, emit: 1.0, env: 0.55, icon: '☀' },
  evening: { sky: 0x182036, top: 0x0d1430, horizon: 0x3a3f66, ground: 0x15171c, exposure: 1.6, emit: 1.7, env: 0.3, icon: '☾' },
};

// ---------------------------------------------------------------- renderer
const canvas = $('view');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
const DPR = Math.min(window.devicePixelRatio || 1, 2);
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
const S = { x: 7.2, y: 5.6, onStair: false, h: 0, yaw: 0.6, pitch: -0.05, fov: window.innerWidth < window.innerHeight ? 84 : 68, mode: 'day', style: 0 };
let plan, matDefs, lmInfo, assets, nav, house;
const mats = new Map();          // "name|group" -> material
const texCache = new Map();
const lm = {};                   // lm[mode][group] = texture
let path = null, pathStuck = 0, autoYaw = false;
let measureOn = false;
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
  const p = loadTex(`${BASE}tex/${name}.${assets.tex}`).then((t) => {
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
  if (d.t && !d.e) albedo(d.t).then((t) => { if (!m.userData.mapOverride) { m.map = t; m.needsUpdate = true; dirty = true; } });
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
    } else if (lm[S.mode] && lm[S.mode][g] && 'lightMap' in m && !m.transparent) {
      if (m.lightMap !== lm[S.mode][g]) { m.lightMap = lm[S.mode][g]; m.needsUpdate = true; }
      m.lightMapIntensity = info.range * Math.PI;
    }
    if (m.isMeshStandardMaterial) m.envMapIntensity = M.env;
  }
  $('mode').textContent = M.icon;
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
        if (plan.style.variants[S.style] !== v) return;
        const tt = t.clone();
        const scale = (matDefs.floor_main.s || 0.6) / (v.floor === 'wood_oak' ? 1.0 : 0.6);
        tt.repeat.set(scale, scale); tt.needsUpdate = true;
        m.map = tt; m.needsUpdate = true; dirty = true;
      });
    }
  }
  set('rug_accent', v.accent);
  dirty = true;
}

async function boot() {
  progress('Loading the house…');
  const j = (f) => fetch(BASE + f).then((r) => r.json());
  [plan, matDefs, lmInfo, assets] = await Promise.all([j('plan.json'), j('materials.json'), j('lightmaps.json'), j('assets.json')]);
  nav = new Nav(plan);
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
  await loadLightmaps(S.mode, 'lo');                 // low-quality preview first
  applyMode();
  $('loader').classList.add('done');
  window.__tour.ready = true;
  setTimeout(() => $('hint').classList.add('off'), 6000);
  loadLightmaps(S.mode, 'hi').then(() => {           // then full quality, then the other time of day
    const other = S.mode === 'day' ? 'evening' : 'day';
    return loadLightmaps(other, 'lo').then(() => loadLightmaps(other, 'hi'));
  }).catch((e) => console.warn('lightmap load', e));
}

// ---------------------------------------------------------------- UI
function toast(t) { const e = $('toast'); e.textContent = t; e.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove('on'), 2200); }

function jump(room) {
  const v = plan.views[room];
  if (!v) return;
  $('fade').classList.add('on');
  setTimeout(() => {
    const p = nav.nearestFree(v.pos[0], v.pos[1]) || v.pos;
    S.x = p[0]; S.y = p[1]; S.onStair = false; S.h = 0; path = null;
    S.yaw = Math.atan2(-(v.look[0] - p[0]), -(v.look[1] - p[1]));
    S.pitch = -0.08;
    dirty = true;
    $('fade').classList.remove('on');
  }, 170);
}

function buildUI() {
  for (const r of plan.rooms) {
    const b = document.createElement('button');
    b.textContent = r.name; b.dataset.room = r.id;
    b.onclick = () => jump(r.id);
    $('rooms').appendChild(b);
  }
  $('mode').onclick = () => { S.mode = S.mode === 'day' ? 'evening' : 'day'; applyMode(); toast(S.mode === 'day' ? 'Daylight' : 'Evening lights'); writeHash(); };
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
    const room = nav.roomAt(x, y);
    if (room) jump(room.id);
    e.stopPropagation();
  });
}

const MAPB = [-0.4, -1.3, 12.7, 12.5];   // plan bounds shown on the minimap (x0, y0, x1, y1)
function mapToPlan(u, v) {
  const w = MAPB[2] - MAPB[0], h = MAPB[3] - MAPB[1], s = Math.max(w, h);
  return [MAPB[0] + (u - (1 - w / s) / 2) * s, MAPB[1] + (v - (1 - h / s) / 2) * s];
}
let lastRoom = null;
function drawMap() {
  const c = $('map'), g = c.getContext('2d'), N = c.width;
  const w = MAPB[2] - MAPB[0], h = MAPB[3] - MAPB[1], s = Math.max(w, h), k = N / s;
  const X = (x) => (x - MAPB[0] + (s - w) / 2) * k, Y = (y) => (y - MAPB[1] + (s - h) / 2) * k;
  g.clearRect(0, 0, N, N);
  const cur = nav.roomAt(S.x, S.y);
  for (const r of plan.rooms) {
    g.fillStyle = cur && cur.id === r.id ? 'rgba(185,96,58,0.30)' : 'rgba(28,26,24,0.06)';
    for (const q of r.rects) g.fillRect(X(q[0]), Y(q[1]), (q[2] - q[0]) * k, (q[3] - q[1]) * k);
  }
  g.fillStyle = '#1c1a18';
  for (const wl of plan.walls) { const q = wl.rect; g.fillRect(X(q[0]), Y(q[1]), Math.max(1.5, (q[2] - q[0]) * k), Math.max(1.5, (q[3] - q[1]) * k)); }
  g.strokeStyle = 'rgba(28,26,24,0.35)'; g.lineWidth = 1;
  for (const run of plan.stairs[0].runs) { const q = run.rect; g.strokeRect(X(q[0]), Y(q[1]), (q[2] - q[0]) * k, (q[3] - q[1]) * k); }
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
  if (cur !== lastRoom) {
    lastRoom = cur;
    $('roomname').textContent = S.onStair ? 'Staircase' : cur ? cur.name : 'Outside';
    $('roomsize').textContent = cur && !S.onStair ? cur.written_size : '';
    for (const b of $('rooms').children) b.classList.toggle('on', !!cur && b.dataset.room === cur.id);
  }
}

// ---------------------------------------------------------------- share link
function writeHash() {
  const v = plan.style.variants[S.style].id;
  history.replaceState(null, '', `#p=${S.x.toFixed(2)},${S.y.toFixed(2)},${S.yaw.toFixed(2)},${S.pitch.toFixed(2)}&m=${S.mode}&s=${v}`);
}
function readHash() {
  const q = new URLSearchParams(location.hash.slice(1));
  const p = (q.get('p') || '').split(',').map(Number);
  if (p.length === 4 && p.every(Number.isFinite)) {
    const f = nav.nearestFree(p[0], p[1], 3);
    if (f) { S.x = f[0]; S.y = f[1]; S.yaw = p[2]; S.pitch = Math.max(-1.2, Math.min(1.2, p[3])); }
  } else {
    const v = plan.views.living;
    S.x = v.pos[0]; S.y = v.pos[1]; S.yaw = Math.atan2(-(v.look[0] - v.pos[0]), -(v.look[1] - v.pos[1]));
  }
  if (q.get('m') === 'evening') S.mode = 'evening';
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
  const stair = nav.onStairArea(p.x, p.z) && p.y > 0.12 && p.y < 3.4;
  const route = nav.route(S, { x: p.x, y: p.z, stair });
  if (!route || !route.length) { toast('Can\'t walk there'); return; }
  path = route; pathStuck = 0; autoYaw = true;
  const end = route[route.length - 1];
  marker.position.set(end[0], stair ? p.y + 0.02 : 0.02, end[1]); marker.visible = true;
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
  canvas.setPointerCapture(e.pointerId);
  ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (ptrs.size === 1) { moved = 0; downAt = performance.now(); }
  if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch0 = Math.hypot(a.x - b.x, a.y - b.y); fov0 = S.fov; moved = 99; }
  canvas.classList.add('drag');
  $('hint').classList.add('off');
});
canvas.addEventListener('pointermove', (e) => {
  const p = ptrs.get(e.pointerId);
  if (!p) return;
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
  const had = ptrs.delete(e.pointerId);
  if (!ptrs.size) canvas.classList.remove('drag');
  if (!had || ptrs.size) return;
  if (moved <= 6 && performance.now() - downAt < 450) {
    const hit = pick(e.clientX, e.clientY);
    if (!hit) return;
    if (measureOn) measureTap(hit); else walkTo(hit);
  } else writeHashSoon();
}
canvas.addEventListener('pointerup', up);
canvas.addEventListener('pointercancel', (e) => { ptrs.delete(e.pointerId); });
canvas.addEventListener('wheel', (e) => { S.fov = Math.max(28, Math.min(85, S.fov + e.deltaY * 0.03)); dirty = true; e.preventDefault(); }, { passive: false });
window.addEventListener('keydown', (e) => { if (e.target.tagName !== 'INPUT') { keys.add(e.code); $('hint').classList.add('off'); } });
window.addEventListener('keyup', (e) => keys.delete(e.code));
window.addEventListener('blur', () => keys.clear());
let hashT = 0;
function writeHashSoon() { clearTimeout(hashT); hashT = setTimeout(() => plan && writeHash(), 400); }

// ---------------------------------------------------------------- frame loop
function step(dt) {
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
  const th = nav.height(S.x, S.y, S.onStair);
  if (Math.abs(th - S.h) > 1e-4) { S.h += (th - S.h) * Math.min(1, dt * 10); dirty = true; }
}

let last = performance.now(), frames = 0, fpsT = last;
function frame(now) {
  const dt = Math.min(0.05, (now - last) / 1000); last = now;
  if (house) {
    step(dt);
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
  teleport(x, y, yaw = 0) { S.x = x; S.y = y; S.yaw = yaw; S.onStair = false; S.h = 0; path = null; dirty = true; },
  // push the walker in a straight line for `dist` metres in small steps, as held keys would
  push(dx, dy, dist) { const n = Math.ceil(dist / 0.03), l = Math.hypot(dx, dy); for (let i = 0; i < n; i++) nav.move(S, (dx / l) * 0.03, (dy / l) * 0.03); dirty = true; return { x: S.x, y: S.y, onStair: S.onStair }; },
  room() { const r = nav.roomAt(S.x, S.y); return r ? r.id : null; },
  route(x, y) { return nav.route(S, { x, y, stair: false }); },
  // time n full frames; readPixels forces the GPU to finish each frame before the clock stops
  benchmark(n = 120) {
    const gl = renderer.getContext(), px = new Uint8Array(4), t = performance.now();
    for (let i = 0; i < n; i++) { S.yaw += 0.05; camera.rotation.set(S.pitch, S.yaw, 0); renderer.render(scene, camera); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); }
    return (n * 1000) / (performance.now() - t);
  },
  info() { return { calls: renderer.info.render.calls, tris: renderer.info.render.triangles, tex: renderer.info.memory.textures, geo: renderer.info.memory.geometries }; },
  force() { dirty = true; },
  grid(x0, y0, x1, y1) { const rows = []; for (let y = y0; y < y1; y += 0.1) { let r = ''; for (let x = x0; x < x1; x += 0.1) r += nav.free(x, y) ? '.' : '#'; rows.push(r); } return rows.join('\n'); },
  exposure(v) { renderer.toneMappingExposure = v; dirty = true; },
  debug() { const o = []; house.traverse((m) => { if (m.isMesh && o.length < 6) o.push({ n: m.name, p: m.parent.name, g: m.userData.group, mat: m.material.name, type: m.material.type, lm: !!m.material.lightMap, lmi: m.material.lightMapIntensity, attrs: Object.keys(m.geometry.attributes) }); }); return o; },
};

boot().catch((e) => { console.error(e); $('loadtext').textContent = 'Could not load the house. Please reload.'; });
requestAnimationFrame(frame);
