// Rearrange mode (M5): tap a movable piece, drag it on the floor (TransformControls: x/z, snap 5 cm) or turn it (y, snap 15 deg).
// On drop the rules in layout_rules.js decide; a refused drop turns the piece red and snaps it back. The layout is saved as
// [{ id, x, z, rotationY }] to the web app (data-layout-url) or, in the standalone viewer, to this browser's localStorage.
//
// Pieces: when the house.glb has per-piece nodes named `mv_<id>` (the export change in blender/bake.py), those are used.
// The current bundle has one merged `furn` node, so the piece's triangles are split out of it at run time: each triangle
// belongs to the plan.json item whose box holds it (nearest centre when boxes overlap). Only pieces that are selected or
// moved are split out, so the house draws as before until something moves. A piece with no triangles gets a plain box.
//
// Light: a piece at its designer pose keeps its baked lightmap and looks exactly as before. A moved piece drops the
// lightmap and takes one flat colour per material: the baked light on the floor around its new place (read from the
// small _lo.webp preview of the floor lightmap), so it matches the room and the spot; plus one soft contact-shadow plane
// under it (a fixed blurred texture, no shadow pass). The floor keeps the baked shadow of where the piece used to stand.
import * as THREE from 'three';
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js';
import { LayoutRules, carriedBy, cleanLayout, isMovable, SNAP } from './layout_rules.js';

const M = 0.02;                       // m of slack around an item's box when deciding which triangles belong to it
const AMBIENT_K = 1.0;               // the shading in movedMaterial already darkens upright and lower faces
const RED = new THREE.MeshBasicMaterial({ color: 0xd2452f, transparent: true, opacity: 0.88, depthWrite: true });

/** Where layouts are kept: the web app's API (per user, house and version) or localStorage in the standalone viewer. */
export function layoutStore(base) {
  const el = document.querySelector('[data-layout-url]');
  const url = el && el.dataset.layoutUrl, version = el ? Number(el.dataset.layoutVersion || 0) : 0;
  if (url) {
    return {
      kind: 'server',
      async load() {
        const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
        if (!r.ok) throw new Error(`layout ${r.status}`);
        return (await r.json()).items || [];
      },
      async save(items) {
        const r = await fetch(url, { method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ version, items }) });
        if (!r.ok) throw new Error(`layout ${r.status}`);
      },
    };
  }
  const key = `wt-layout:${location.pathname}:${base}`;
  return {
    kind: 'local',
    async load() { try { return JSON.parse(localStorage.getItem(key) || '[]'); } catch (_) { return []; } },
    async save(items) { try { localStorage.setItem(key, JSON.stringify(items)); } catch (_) { /* private mode: not kept */ } },
  };
}

// one soft, dark rounded square (alpha only), shared by every shadow plane
let shadowTex = null;
function contactShadowTexture() {
  if (shadowTex) return shadowTex;
  const N = 64, data = new Uint8Array(N * N * 4), edge = 0.3;
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const u = Math.abs((i + 0.5) / N - 0.5) * 2, v = Math.abs((j + 0.5) / N - 0.5) * 2;     // 0 centre .. 1 rim
    const d = Math.hypot(Math.max(0, u - (1 - edge)), Math.max(0, v - (1 - edge))) / edge;   // 0 inside the core .. 1 at the rim
    const a = Math.max(0, 1 - d), k = (j * N + i) * 4;
    data[k + 3] = Math.round(255 * a * a * (3 - 2 * a));
  }
  shadowTex = new THREE.DataTexture(data, N, N);
  shadowTex.needsUpdate = true;
  return shadowTex;
}

/** Unlit material for a moved piece: its colour times the room's light, with a fixed sky-and-ground shading by the face's
 *  direction so seat, back and legs still read apart (the baked lightmap no longer fits the piece). No scene lights. */
function movedMaterial(src) {
  const m = new THREE.MeshBasicMaterial({ name: `${src.name}|moved`, color: new THREE.Color(), map: src.map || null, vertexColors: !!src.vertexColors });
  m.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vWN;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvWN = normalize(mat3(modelMatrix) * normal);');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vWN;')
      .replace('#include <opaque_fragment>', 'vec3 wn = normalize(vWN);\noutgoingLight *= 0.70 + 0.30 * (0.5 + 0.5 * wn.y) + 0.05 * wn.x - 0.03 * wn.z;\n#include <opaque_fragment>');
  };
  m.customProgramCacheKey = () => 'wt-moved';
  return m;
}

export class Rearrange {
  /** o: { scene, camera, canvas, house, plan, base, assets, lmInfo, mode(), dirty(), toast(msg), onLayout(plan), onDrag(on) } */
  constructor(o) {
    Object.assign(this, o);
    this.rules = new LayoutRules(this.plan);
    this.byId = new Map(this.plan.furniture.map((f, i) => [f.id, { f, i }]));
    this.carried = carriedBy(this.plan);
    this.parentOf = new Map();
    for (const [p, ks] of Object.entries(this.carried)) for (const k of ks) this.parentOf.set(k.id, p);
    this.store = layoutStore(this.base);
    this.poses = new Map();          // accepted poses of moved pieces (what is saved)
    this.pieces = new Map();         // id -> { obj, meshes, shadow, split, ambient: {mode: Color} }
    this.on = false; this.sel = null; this.src = null; this.lmCache = {};
    this.status = { saved: 0, failed: 0, last: null, refused: 0 };
    this.tc = null;
  }

  // ---------------------------------------------------------------- split the merged furniture mesh
  prepare() {
    if (this.src) return;
    const t0 = performance.now();
    this.nodes = new Map();
    this.house.traverse((o) => { if (/^mv_/.test(o.name)) this.nodes.set(o.name.slice(3), o); });
    const meshes = [];
    this.house.traverse((o) => {
      if (!o.isMesh || o.userData.group !== 'furn' || o.userData.piece) return;
      for (let p = o; p; p = p.parent) if (/^mv_/.test(p.name)) return;
      meshes.push(o);
    });
    // items by 1 m bucket so each triangle tests only the few boxes near it
    const F = this.plan.furniture, B = 1.0, buckets = new Map();
    const key = (i, j) => `${i},${j}`;
    F.forEach((f, n) => {
      for (let i = Math.floor((f.x - f.w / 2 - M) / B); i <= Math.floor((f.x + f.w / 2 + M) / B); i++) {
        for (let j = Math.floor((f.y - f.d / 2 - M) / B); j <= Math.floor((f.y + f.d / 2 + M) / B); j++) {
          const k = key(i, j); if (!buckets.has(k)) buckets.set(k, []); buckets.get(k).push(n);
        }
      }
    });
    const wanted = (f) => isMovable(f) || this.parentOf.has(f.id);
    const v = new THREE.Vector3();
    this.src = meshes.map((mesh) => {
      const g = mesh.geometry, pos = g.attributes.position, idx = g.index ? g.index.array : null;
      mesh.updateMatrixWorld(true);
      const mw = mesh.matrixWorld, ident = mw.equals(new THREE.Matrix4());
      const nv = pos.count, P = new Float32Array(nv * 3);
      for (let k = 0; k < nv; k++) { v.fromBufferAttribute(pos, k); if (!ident) v.applyMatrix4(mw); P[k * 3] = v.x; P[k * 3 + 1] = v.y; P[k * 3 + 2] = v.z; }
      const n = (idx ? idx.length : nv) / 3, owner = new Int16Array(n).fill(-1);
      for (let t = 0; t < n; t++) {
        let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
        for (let c = 0; c < 3; c++) {
          const k = (idx ? idx[t * 3 + c] : t * 3 + c) * 3;
          const x = P[k], y = P[k + 1], z = P[k + 2];
          if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; if (z < z0) z0 = z; if (z > z1) z1 = z;
        }
        const cx = (x0 + x1) / 2, cz = (z0 + z1) / 2;
        const cand = buckets.get(key(Math.floor(cx / B), Math.floor(cz / B)));
        if (!cand) continue;
        let best = -1, bs = Infinity;
        for (const fi of cand) {
          const f = F[fi], fz = f.z0 || 0;
          if (x0 < f.x - f.w / 2 - M || x1 > f.x + f.w / 2 + M || z0 < f.y - f.d / 2 - M || z1 > f.y + f.d / 2 + M || y0 < fz - M || y1 > fz + f.h + M + 0.01) continue;
          const s = Math.max(Math.abs(cx - f.x) / (f.w / 2 + M), Math.abs(cz - f.y) / (f.d / 2 + M));
          if (s < bs) { bs = s; best = fi; }
        }
        if (best >= 0 && wanted(F[best])) owner[t] = best;
      }
      return { mesh, orig: idx ? idx.slice() : null, owner };
    });
    this.taken = new Set();         // item indices whose triangles are drawn by a piece, not by the merged mesh
    this.prepMs = performance.now() - t0;
  }

  rebuild() {
    for (const s of this.src) {
      if (!s.orig) continue;
      const out = new s.orig.constructor(s.orig.length);
      let n = 0;
      for (let t = 0; t < s.owner.length; t++) {
        if (s.owner[t] >= 0 && this.taken.has(s.owner[t])) continue;
        out[n++] = s.orig[t * 3]; out[n++] = s.orig[t * 3 + 1]; out[n++] = s.orig[t * 3 + 2];
      }
      s.mesh.geometry.setIndex(new THREE.BufferAttribute(out.subarray(0, n), 1));
      s.mesh.visible = n > 0;
    }
    this.dirty();
  }

  /** The piece object for item `id` (split out of the merged mesh on first use). */
  piece(id) {
    let pc = this.pieces.get(id);
    if (pc) { if (!pc.obj.visible || pc.split) this.take(pc, true); return pc; }
    this.prepare();
    const { f, i } = this.byId.get(id);
    const node = this.nodes.get(id);
    let obj, meshes = [], own = [i, ...(this.carried[id] || []).map((k) => this.byId.get(k.id).i)];
    if (node) {
      obj = node; obj.matrixAutoUpdate = true;
      obj.traverse((o) => { o.matrixAutoUpdate = true; if (o.isMesh) { o.userData.piece = id; meshes.push(o); } });
      own = [];
    } else {
      obj = new THREE.Group(); obj.name = `piece_${id}`;
      obj.position.set(f.x, 0, f.y);
      for (const s of this.src) {
        if (!s.orig) continue;
        const tri = [];
        for (let t = 0; t < s.owner.length; t++) if (own.includes(s.owner[t])) tri.push(s.orig[t * 3], s.orig[t * 3 + 1], s.orig[t * 3 + 2]);
        if (!tri.length) continue;
        const sg = s.mesh.geometry, geo = new THREE.BufferGeometry();
        for (const [name, a] of Object.entries(sg.attributes)) geo.setAttribute(name, a);   // shared vertex buffers: no new upload
        geo.setIndex(new THREE.BufferAttribute(new s.orig.constructor(tri), 1));
        geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(f.x, (f.z0 || 0) + f.h / 2, f.y), Math.hypot(f.w, f.d, f.h) / 2 + 0.1);
        const m = new THREE.Mesh(geo, s.mesh.material);
        m.position.set(-f.x, 0, -f.y);
        m.userData = { group: 'furn', piece: id };
        obj.add(m); meshes.push(m);
      }
      if (!meshes.length) {                                                // placeholder: the item's box
        const m = new THREE.Mesh(new THREE.BoxGeometry(f.w, Math.max(f.h, 0.02), f.d), new THREE.MeshBasicMaterial({ color: 0xb8ab98 }));
        m.position.set(0, (f.z0 || 0) + Math.max(f.h, 0.02) / 2, 0);
        m.userData = { group: 'furn', piece: id, placeholder: true };
        obj.add(m); meshes.push(m);
      }
      this.house.add(obj);
    }
    obj.userData.piece = id;
    const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ color: 0x000000, alphaMap: contactShadowTexture(), transparent: true, opacity: 0.5, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }));
    shadow.rotation.x = -Math.PI / 2; shadow.position.y = 0.004; shadow.scale.set(f.w + 0.22, f.d + 0.22, 1);
    shadow.visible = false; shadow.renderOrder = 1; shadow.userData = { group: 'glass', shadow: true };   // 'glass': never picked
    obj.add(shadow);
    pc = { id, f, obj, meshes, shadow, own, split: !node, orig: meshes.map((m) => m.material), moved: null, ambient: {} };
    this.pieces.set(id, pc);
    this.take(pc, true);
    return pc;
  }

  take(pc, on) {
    pc.obj.visible = on || !pc.split;
    if (!pc.split) return;
    for (const i of pc.own) { if (on) this.taken.add(i); else this.taken.delete(i); }
    this.rebuild();
  }

  /** A piece back at its designer pose and not selected goes back into the merged mesh: no extra draw calls. */
  release(pc) {
    if (this.poses.has(pc.id) || this.sel === pc) return;
    pc.obj.position.set(pc.f.x, 0, pc.f.y); pc.obj.rotation.set(0, 0, 0);
    this.look(pc, false);
    if (pc.split) this.take(pc, false);
  }

  // ---------------------------------------------------------------- light for moved pieces
  /** the 256 px preview of a lightmap group as pixels (the full maps are compressed GPU textures and cannot be read back) */
  async lightmapPixels(group, mode) {
    const k = `${group}_${mode}`;
    if (this.lmCache[k] !== undefined) return this.lmCache[k];
    const p = (async () => {
      try {
        const r = await fetch(`${this.base}lm/${group}_${mode}_lo.${this.assets.lmLo}`, { credentials: 'same-origin' });
        if (!r.ok) return null;
        const bmp = await createImageBitmap(await r.blob());
        const c = document.createElement('canvas'); c.width = bmp.width; c.height = bmp.height;
        const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(bmp, 0, 0);
        return g.getImageData(0, 0, c.width, c.height);
      } catch (e) { console.warn('layout: lightmap preview', e); return null; }
    })();
    this.lmCache[k] = p;
    return p;
  }

  /** Baked light on the floor around a pose (linear, times the lightmap range): a ring of points just outside the
   *  footprint plus its centre, each read from the floor lightmap where a ray straight down meets the floor. */
  async floorLight(pc, p, mode) {
    const img = await this.lightmapPixels('fc', mode);
    if (!img) return null;
    if (!this.floors) { this.floors = []; this.house.traverse((o) => { if (o.isMesh && o.userData.group === 'fc') this.floors.push(o); }); }
    const range = this.lmInfo[mode] ? this.lmInfo[mode].range : 1, rad = Math.max(pc.f.w, pc.f.d) / 2 + 0.3;
    const lin = (b) => { const x = b / 255; return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; };
    const ray = new THREE.Raycaster(), down = new THREE.Vector3(0, -1, 0);
    ray.far = 1.6;
    let r = 0, g = 0, b = 0, n = 0;
    for (let k = -1; k < 12; k++) {
      const a = (k / 12) * Math.PI * 2, x = k < 0 ? p.x : p.x + Math.cos(a) * rad, z = k < 0 ? p.z : p.z + Math.sin(a) * rad;
      ray.set(new THREE.Vector3(x, 1.2, z), down);
      const hit = ray.intersectObjects(this.floors, false).find((h) => h.point.y < 0.3 && h.uv1);
      if (!hit) continue;
      const px = Math.min(img.width - 1, Math.max(0, Math.floor(hit.uv1.x * img.width))), py = Math.min(img.height - 1, Math.max(0, Math.floor(hit.uv1.y * img.height)));
      const o = (py * img.width + px) * 4;
      r += lin(img.data[o]); g += lin(img.data[o + 1]); b += lin(img.data[o + 2]); n++;
    }
    return n ? new THREE.Color((r / n) * range, (g / n) * range, (b / n) * range) : null;
  }

  /** Light for a moved piece: what the floor around its new place receives, a little less for its mostly upright faces. */
  async ambient(pc, mode) {
    const p = this.poseOf(pc), key = `${mode}:${p.x.toFixed(2)},${p.z.toFixed(2)}`;
    if (pc.ambKey === key) return pc.amb;
    const c = (await this.floorLight(pc, p, mode)) || new THREE.Color(0.8, 0.8, 0.8);
    c.multiplyScalar(AMBIENT_K);
    pc.ambKey = key; pc.amb = c;
    return c;
  }

  /** moved = true: flat ambient colour per material + contact shadow; false: the original baked materials. */
  look(pc, moved) {
    pc.moved = moved;
    pc.shadow.visible = moved;
    if (!moved) { pc.meshes.forEach((m, k) => { m.material = pc.orig[k]; }); this.dirty(); return; }
    if (!pc.flat) pc.flat = pc.orig.map((src) => movedMaterial(src));
    pc.meshes.forEach((m, k) => { m.material = pc.flat[k]; });
    this.sync(pc);
  }

  /** Re-colour moved pieces after a change of time of day or finishes (their source materials carry the colour). */
  async sync(only) {
    const mode = this.mode();
    for (const pc of only ? [only] : this.pieces.values()) {
      if (!pc.moved || !pc.flat) continue;
      const amb = await this.ambient(pc, mode);
      if (mode !== this.mode() || !pc.moved) continue;
      pc.flat.forEach((m, k) => { const src = pc.orig[k]; m.color.copy(src.color).multiply(amb); if (m.map !== (src.map || null)) { m.map = src.map || null; m.needsUpdate = true; } });
      pc.shadow.material.opacity = 0.32 + 0.18 * Math.min(1, (amb.r + amb.g + amb.b) / 3);
    }
    this.dirty();
  }

  // ---------------------------------------------------------------- poses
  poseOf(pc) { return { x: pc.obj.position.x, z: pc.obj.position.z, rotationY: Math.atan2(Math.sin(pc.obj.rotation.y), Math.cos(pc.obj.rotation.y)) }; }
  atDesign(p, f) { return Math.abs(p.x - f.x) < 1e-3 && Math.abs(p.z - f.y) < 1e-3 && Math.abs(p.rotationY) < 1e-3; }
  place(pc, p) {
    pc.obj.position.set(p.x, 0, p.z); pc.obj.rotation.set(0, p.rotationY, 0); pc.obj.updateMatrixWorld(true);
    this.look(pc, !this.atDesign(p, pc.f));
  }

  items() { return [...this.poses].map(([id, p]) => ({ id, x: +p.x.toFixed(3), z: +p.z.toFixed(3), rotationY: +p.rotationY.toFixed(4) })); }

  async save() {
    const items = this.items();
    try { await this.store.save(items); this.status.saved++; this.status.last = items; this.toast(items.length ? 'Layout saved' : 'Designer layout restored'); }
    catch (e) { this.status.failed++; console.warn('layout save', e); this.toast('Could not save the layout'); }
  }

  layoutChanged() { this.onLayout(this.rules.planWith(this.poses)); }

  /** Read the saved layout and put the pieces there (called once the house has loaded). */
  async load() {
    let items = [];
    try { items = await this.store.load(); } catch (e) { console.warn('layout load', e); return 0; }
    const poses = cleanLayout(this.plan, items);
    if (!poses.size) return 0;
    for (const [id, p] of poses) {
      const f = this.byId.get(id).f;
      if (this.atDesign(p, f)) continue;
      this.poses.set(id, p);
      this.place(this.piece(id), p);
    }
    this.layoutChanged();
    return this.poses.size;
  }

  // ---------------------------------------------------------------- the mode, selection and drag
  controls() {
    if (this.tc) return this.tc;
    const tc = (this.tc = new TransformControls(this.camera, this.canvas));
    tc.setTranslationSnap(SNAP.move); tc.setRotationSnap(SNAP.turn); tc.setSpace('world');
    tc.size = matchMedia('(pointer: coarse)').matches ? 1.35 : 1.0;
    tc.showY = false;
    tc.addEventListener('change', () => this.dirty());
    tc.addEventListener('dragging-changed', (e) => {
      this.onDrag(e.value);
      if (e.value) { this.settle(); this.before = this.sel ? this.poseOf(this.sel) : null; }
      else if (this.sel && this.before) this.drop();
    });
    tc.addEventListener('objectChange', () => {                            // live hint while dragging: footprint rules only
      const pc = this.sel; if (!pc) return;
      const r = this.rules.check(pc.id, this.poseOf(pc), this.poses, { path: false });
      this.tint(pc, !r.ok);
    });
    this.helper = tc.getHelper();
    this.scene.add(this.helper);
    return tc;
  }

  tint(pc, red) {
    if (red) pc.meshes.forEach((m) => { m.material = RED; });
    else this.look(pc, !this.atDesign(this.poseOf(pc), pc.f));
    this.dirty();
  }

  setMode(mode) {
    const tc = this.controls();
    tc.setMode(mode);
    tc.showX = mode === 'translate'; tc.showZ = mode === 'translate'; tc.showY = mode === 'rotate';
    this.dirty();
  }

  enter() { this.on = true; this.controls().enabled = true; this.setMode('translate'); this.dirty(); }
  exit() { this.select(null); this.on = false; if (this.tc) this.tc.enabled = false; this.dirty(); }

  /** Which movable piece is under a ray hit? (a piece object, or a triangle of the merged mesh owned by a movable item) */
  pieceAt(hit) {
    if (!hit) return null;
    for (let o = hit.object; o; o = o.parent) if (o.userData && o.userData.piece) return o.userData.piece;
    this.prepare();
    const s = this.src.find((x) => x.mesh === hit.object);
    if (!s || hit.faceIndex == null) return null;
    // faceIndex counts triangles of the current (rebuilt) index: map it back to the original triangle
    const ix = hit.object.geometry.index.array, a = ix[hit.faceIndex * 3], b = ix[hit.faceIndex * 3 + 1], c = ix[hit.faceIndex * 3 + 2];
    for (let t = 0; t < s.owner.length; t++) {
      if (s.orig[t * 3] === a && s.orig[t * 3 + 1] === b && s.orig[t * 3 + 2] === c) {
        const fi = s.owner[t]; if (fi < 0) return null;
        const f = this.plan.furniture[fi];
        return this.parentOf.get(f.id) || (isMovable(f) ? f.id : null);
      }
    }
    return null;
  }

  select(id) {
    const prev = this.sel;
    if (prev && prev.id === id) return prev;
    this.sel = null;
    if (this.tc) this.tc.detach();
    if (prev) this.release(prev);
    if (!id) { this.dirty(); return null; }
    const pc = this.piece(id);
    this.sel = pc;
    this.controls().attach(pc.obj);
    this.dirty();
    return pc;
  }

  /** A tap in Rearrange mode: select the piece under it. Returns true when the tap was used. */
  tap(hit) {
    const id = this.pieceAt(hit);
    if (!id) { if (this.sel) { this.select(null); return true; } return false; }
    this.select(id);
    this.toast(`${this.byId.get(id).f.type.replace(/_/g, ' ')}: drag the arrows to move${this.tc.mode === 'rotate' ? ', the ring to turn' : ''}`);
    return true;
  }

  /** Finish a pending snap-back at once (a refused drop is still red and on its way back): called before the next drag or
   *  drop, so a late timer can never undo a pose accepted in between and the next drag starts from the real pose. */
  settle() {
    clearTimeout(this.backT);
    const b = this.backFix; this.backFix = null;
    if (b && this.pieces.get(b.pc.id) === b.pc) { this.place(b.pc, b.from); this.tint(b.pc, false); this.dirty(); }
  }

  /** The drag ended: accept the new pose, or turn red and snap back. */
  drop(p) {
    const pc = this.sel; if (!pc) return { ok: false, reason: 'nothing selected' };
    this.settle();
    const to = p || this.poseOf(pc), from = this.before || this.poses.get(pc.id) || { x: pc.f.x, z: pc.f.y, rotationY: 0 };
    this.before = null;
    const r = this.rules.check(pc.id, to, this.poses);
    if (!r.ok) {
      this.status.refused++;
      this.place(pc, to); this.tint(pc, true); this.toast(r.reason);
      this.backFix = { pc, from };
      this.backT = setTimeout(() => this.settle(), 450);
      return r;
    }
    this.place(pc, to);
    if (this.atDesign(to, pc.f)) this.poses.delete(pc.id); else this.poses.set(pc.id, to);
    this.layoutChanged();
    this.save();
    return r;
  }

  turnBy(a) {
    const pc = this.sel; if (!pc) return null;
    this.settle();
    const p = this.poseOf(pc);
    this.before = p;
    return this.drop({ ...p, rotationY: Math.atan2(Math.sin(p.rotationY + a), Math.cos(p.rotationY + a)) });
  }

  async reset() {
    this.select(null);
    const ids = [...this.poses.keys()];
    this.poses.clear();
    for (const id of ids) { const pc = this.pieces.get(id); if (pc) this.release(pc); }
    this.layoutChanged();
    await this.save();
  }

  /** for tests: screen position of a translate handle of the selected piece ('XZ' plane square, 'X' or 'Z' arrow) */
  handle(name = 'XZ') {
    if (!this.tc || !this.sel) return null;
    this.helper.updateMatrixWorld(true);
    const giz = this.tc._gizmo; giz.updateMatrixWorld(true);
    const pick = giz.picker[this.tc.mode].children.filter((c) => c.name === name);
    if (!pick.length) return null;
    // picker geometry is baked at its offset and the handle object sits at the gizmo centre: aim at a point inside the
    // floor-plane square (local 0.2, 0, 0.2), clear of the X and Z arrows' pickers
    const v = pick[0].localToWorld(name === 'XZ' ? new THREE.Vector3(0.2, 0, 0.2) : name === 'X' ? new THREE.Vector3(0.45, 0, 0) : new THREE.Vector3(0, 0, 0.45));
    const w = v.toArray();
    v.project(this.camera);
    const r = this.canvas.getBoundingClientRect();
    return { x: r.left + (v.x * 0.5 + 0.5) * r.width, y: r.top + (-v.y * 0.5 + 0.5) * r.height, z: v.z, world: w };
  }
}
