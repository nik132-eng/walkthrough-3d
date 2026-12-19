"use client";

/* M3 click-to-trace editor. Plain 2D canvas (no drawing library). Everything is stored in plan image pixels; the scale
 * (two clicked points and a typed length) turns pixels into metres. Tap = place a point (snapped to traced corners, then
 * to detected plan lines, then to a 5 cm grid); one-finger drag = pan; pinch or wheel = zoom. */
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  allIds, doorSides, doorSwing, emptyDoc, exportDoc, horiz, inRect, nextId, openingRect, parseLength, r2, rectOf, slugId, snap,
  validateDoc, validateLines, DOOR_HEAD, SLAB, type Kind, type Lines, type PlanSrc, type Pt, type Rect,
} from "@/lib/trace/model";

const Preview3D = dynamic(() => import("./Preview3D"), { ssr: false, loading: () => <p className="muted">Loading 3D…</p> });

type Tool = "select" | "scale" | "wall" | "beam" | "door" | "window" | "room";
const TOOLS: [Tool, string, string][] = [
  ["select", "Select", "Tap an item to edit or delete it"],
  ["scale", "Scale", "Tap two points a known distance apart, then type the length"],
  ["wall", "Wall", "Tap two opposite corners of a wall"],
  ["beam", "Beam", "Tap two opposite corners of a beam or open-arch header (not a full wall)"],
  ["door", "Door", "Tap the two ends of a door opening (on a wall: across its whole thickness)"],
  ["window", "Window", "Tap the two ends of a window on a wall"],
  ["room", "Room", "Type the room name, then tap two opposite corners (again with the same name to add a part)"],
];
type Sel = { kind: Kind; id: string } | null;
type View = { zoom: number; tx: number; ty: number };
const SNAP_PX = 8;    // screen pixels: zoom in for walls thinner than this

export default function TraceEditor(props: { houseId: string; houseName: string; slug: string; version: number; traced: number[]; frozen: boolean; back?: { href: string; label: string } }) {
  const { houseId, version, frozen } = props;
  const api = `/api/admin/trace/${houseId}/${version}`;
  const [doc, setDocRaw] = useState<PlanSrc>(emptyDoc);
  const [lines, setLines] = useState<Lines | null>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [tool, setTool] = useState<Tool>("wall");
  const [sel, setSel] = useState<Sel>(null);
  const [pending, setPending] = useState<Pt[]>([]);
  const [roomName, setRoomName] = useState("");
  const [scaleLen, setScaleLen] = useState("");
  const [useLines, setUseLines] = useState(true);
  const [useGrid, setUseGrid] = useState(true);
  const [showLines, setShowLines] = useState(false);
  const [msg, setMsg] = useState("Loading…");
  const [last, setLast] = useState("");
  const [dirty, setDirty] = useState(false);
  const [preview, setPreview] = useState(false);
  const [exportErr, setExportErr] = useState<string[]>([]);
  const history = useRef<string[]>([]);
  const canvas = useRef<HTMLCanvasElement>(null);
  const view = useRef<View>({ zoom: 1, tx: 0, ty: 0 });
  const hover = useRef<Pt | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number; sx: number; sy: number }>());
  const gesture = useRef<{ moved: boolean; pinch?: { d: number; mx: number; my: number; zoom: number; tx: number; ty: number } }>({ moved: false });
  const st = useRef({ doc, lines, img, tool, sel, pending, showLines });
  st.current = { doc, lines, img, tool, sel, pending, showLines };

  const setDoc = useCallback((next: PlanSrc | ((d: PlanSrc) => PlanSrc), record = true) => {
    setDocRaw((d) => {
      const n = typeof next === "function" ? next(d) : next;
      if (record) { history.current.push(JSON.stringify(d)); if (history.current.length > 200) history.current.shift(); setDirty(true); }
      return n;
    });
  }, []);
  const scaled = Boolean(doc.editor?.scale);

  /* ---------------------------------------------------------------- load */
  useEffect(() => {
    let live = true;
    (async () => {
      const r = await fetch(api, { cache: "no-store" });
      if (!live) return;
      if (!r.ok) { setMsg(`Could not load the trace: ${r.status}`); return; }
      const t = await r.json();
      if (t.data) setDocRaw(t.data as PlanSrc);
      if (t.lines) setLines(t.lines as Lines);
      if (t.hasImage && t.imageShown !== false) loadImage(`${api}/image?t=${Date.now()}`);
      if (t.hasImage && t.imageShown === false) setMsg(`Your plan is a ${String(t.planKind).toUpperCase()}: press Auto-trace on the project page and the editor shows it here as an image.`);
      else setMsg(t.data ? `Loaded the saved trace of v${version}.` : `New trace for v${version}: upload the plan image, then set the scale.`);
    })();
    return () => { live = false; };
  }, [api, version]);   // eslint-disable-line react-hooks/exhaustive-deps

  function loadImage(src: string) {
    const im = new Image();
    im.onload = () => { setImg(im); fit(im); };
    im.onerror = () => setMsg("The plan image did not load.");
    im.src = src;
  }

  /* ---------------------------------------------------------------- view */
  const fit = useCallback((im?: HTMLImageElement | null) => {
    const c = canvas.current, i = im ?? st.current.img;
    if (!c) return;
    const w = i?.naturalWidth || 1000, h = i?.naturalHeight || 800;
    const zoom = Math.min(c.clientWidth / w, c.clientHeight / h) * 0.98;
    view.current = { zoom, tx: (c.clientWidth - w * zoom) / 2, ty: (c.clientHeight - h * zoom) / 2 };
    draw();
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  const toImg = (x: number, y: number): Pt => { const v = view.current; return [(x - v.tx) / v.zoom, (y - v.ty) / v.zoom]; };
  const zoomAt = (f: number, x: number, y: number) => {
    const v = view.current, z = Math.min(40, Math.max(0.05, v.zoom * f));
    view.current = { zoom: z, tx: x - (x - v.tx) * (z / v.zoom), ty: y - (y - v.ty) * (z / v.zoom) };
    draw();
  };

  /* ---------------------------------------------------------------- draw */
  const draw = useCallback(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight;
    if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    const g = c.getContext("2d")!;
    const { doc: d, lines: L, img: im, sel: s, pending: pend, showLines: sl, tool: tl } = st.current;
    const v = view.current;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    g.fillStyle = "#eee"; g.fillRect(0, 0, W, H);
    g.setTransform(dpr * v.zoom, 0, 0, dpr * v.zoom, dpr * v.tx, dpr * v.ty);
    if (im) { g.imageSmoothingEnabled = v.zoom < 2; g.drawImage(im, 0, 0); }
    const px = 1 / v.zoom;     // one screen pixel in image pixels
    const box = (r: Rect, fill: string | null, stroke?: string, lw = 1) => {
      if (fill) { g.fillStyle = fill; g.fillRect(r[0], r[1], r[2] - r[0], r[3] - r[1]); }
      if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw * px; g.strokeRect(r[0], r[1], r[2] - r[0], r[3] - r[1]); }
    };
    if (sl && L) {
      g.strokeStyle = "rgba(0,170,200,.8)"; g.lineWidth = px; g.beginPath();
      for (const [y, a, b] of L.h) { g.moveTo(a, y); g.lineTo(b, y); }
      for (const [x, a, b] of L.v) { g.moveTo(x, a); g.lineTo(x, b); }
      g.stroke();
    }
    g.font = `${12 * px}px system-ui`;
    for (const r of d.rooms) for (const q of r.rects) box(q, "rgba(60,160,255,.13)", "rgba(60,120,220,.6)");
    // what auto-trace read from the drawing (read-only here, passed through on save): faint outlines
    for (const q of d.columns ?? []) box(q, "rgba(140,0,0,.35)", "rgba(140,0,0,.8)");
    for (const p of d.projections ?? []) box(p.rect, null, "rgba(0,150,150,.9)", 1.5);
    for (const st of d.stairs ?? []) for (const run of st.runs) box(run.rect, "rgba(120,40,200,.10)", "rgba(120,40,200,.9)", 1.5);
    for (const f of d.furniture ?? []) box(f.rect, null, "rgba(255,120,0,.9)", 1.2);
    // room name in a chip at the room's top-left corner, not on the label point: the drawing's own label is there,
    // and writing the name over it read as the text twice ("Master Bedroom" over "M.BEDROOM")
    for (const r of d.rooms) {
      if (!r.rects.length) continue;
      const q = r.rects.reduce((a, b) => (b[1] < a[1] || (b[1] === a[1] && b[0] < a[0]) ? b : a));
      const tw = g.measureText(r.name).width, th = 12 * px, pad = 3 * px;
      g.fillStyle = "rgba(255,255,255,.9)"; g.fillRect(q[0] + pad, q[1] + pad, tw + 2 * pad, th + 2 * pad);
      g.fillStyle = "#1a4f9c"; g.fillText(r.name, q[0] + 2 * pad, q[1] + pad + th);
    }
    for (const w of d.walls) box(w.rect, w.z1 !== undefined && w.z1 < 2 ? "rgba(200,60,200,.45)" : "rgba(230,40,40,.5)", "rgba(160,0,0,.9)");
    for (const h of d.headers ?? []) box(h.rect, "rgba(255,150,0,.45)", "rgba(200,100,0,.9)");
    for (const w of d.windows) box(w.rect, "rgba(0,110,255,.65)", "#0040a0");
    for (const o of d.doors) {
      box(o.rect, "rgba(0,190,80,.5)", "#007a30");
      g.strokeStyle = "#007a30"; g.lineWidth = 2 * px; g.beginPath(); g.moveTo(...o.hinge); g.lineTo(...o.leaf_end); g.stroke();
    }
    if (s) {
      const it = find(d, s);
      if (it) for (const q of rectsOf(it)) box(q, null, "#ffd400", 3);
    }
    const sc = d.editor?.scale;
    const mark = (p: Pt, col: string) => { g.fillStyle = col; g.beginPath(); g.arc(p[0], p[1], 4 * px, 0, 7); g.fill(); };
    if (sc) { g.strokeStyle = "#c000c0"; g.lineWidth = 2 * px; g.beginPath(); g.moveTo(...sc.a); g.lineTo(...sc.b); g.stroke(); mark(sc.a, "#c000c0"); mark(sc.b, "#c000c0"); }
    for (const p of pend) mark(p, "#c000c0");
    const h = hover.current;
    if (h) {
      if (pend.length === 1 && tl !== "scale") { const r = rectOf(pend[0], h); box(r, null, "#c000c0", 1.5); }
      if (pend.length === 1 && tl === "scale") { g.strokeStyle = "#c000c0"; g.beginPath(); g.moveTo(...pend[0]); g.lineTo(...h); g.stroke(); }
      g.strokeStyle = "#c000c0"; g.lineWidth = px; g.beginPath();
      g.moveTo(h[0] - 12 * px, h[1]); g.lineTo(h[0] + 12 * px, h[1]); g.moveTo(h[0], h[1] - 12 * px); g.lineTo(h[0], h[1] + 12 * px); g.stroke();
    }
    c.dataset.zoom = String(v.zoom); c.dataset.tx = String(v.tx); c.dataset.ty = String(v.ty);
  }, []);
  useEffect(() => { draw(); }, [doc, lines, img, sel, pending, showLines, tool, draw]);
  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const ro = new ResizeObserver(() => draw());
    ro.observe(c);
    const wheel = (e: WheelEvent) => { e.preventDefault(); const b = c.getBoundingClientRect(); zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - b.left, e.clientY - b.top); };
    c.addEventListener("wheel", wheel, { passive: false });
    return () => { ro.disconnect(); c.removeEventListener("wheel", wheel); };
  }, [draw]);   // eslint-disable-line react-hooks/exhaustive-deps

  /* ---------------------------------------------------------------- input */
  // never snap further than 5 cm once the scale is known: a snap must not cost more than the 5 cm the plan is checked to
  const snapCtx = () => {
    const d = st.current.doc, r = SNAP_PX / view.current.zoom;
    return { doc: d, lines: st.current.lines, r: d.editor?.scale ? Math.min(r, 0.05 * d.px_per_m) : r, useLines, useGrid };
  };
  const local = (e: React.PointerEvent) => { const b = canvas.current!.getBoundingClientRect(); return { x: e.clientX - b.left, y: e.clientY - b.top }; };

  function onDown(e: React.PointerEvent) {
    const p = local(e);
    canvas.current!.setPointerCapture(e.pointerId);
    pointers.current.set(e.pointerId, { ...p, sx: p.x, sy: p.y });
    if (pointers.current.size === 1) gesture.current = { moved: false };
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      const v = view.current;
      gesture.current = { moved: true, pinch: { d: Math.hypot(a.x - b.x, a.y - b.y), mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2, zoom: v.zoom, tx: v.tx, ty: v.ty } };
    }
  }
  function onMove(e: React.PointerEvent) {
    const p = local(e);
    const ptr = pointers.current.get(e.pointerId);
    if (!ptr) {   // hover (mouse): show where a tap would land
      if (st.current.tool !== "select") { hover.current = snap(toImg(p.x, p.y), snapCtx()).p; draw(); }
      return;
    }
    const g = gesture.current;
    if (g.pinch && pointers.current.size >= 2) {
      ptr.x = p.x; ptr.y = p.y;
      const [a, b] = [...pointers.current.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y), mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, k = g.pinch;
      const z = Math.min(40, Math.max(0.05, k.zoom * d / Math.max(1, k.d)));
      view.current = { zoom: z, tx: mx - (k.mx - k.tx) * (z / k.zoom), ty: my - (k.my - k.ty) * (z / k.zoom) };
      draw();
      return;
    }
    if (!g.moved && Math.hypot(p.x - ptr.sx, p.y - ptr.sy) > 8) g.moved = true;
    if (g.moved) { view.current.tx += p.x - ptr.x; view.current.ty += p.y - ptr.y; draw(); }
    ptr.x = p.x; ptr.y = p.y;
  }
  function onUp(e: React.PointerEvent) {
    const had = pointers.current.delete(e.pointerId);
    if (!had) return;
    if (pointers.current.size === 0 && !gesture.current.moved) { const p = local(e); tap(toImg(p.x, p.y)); }
    if (pointers.current.size === 0) gesture.current = { moved: false };
  }

  function tap(raw: Pt) {
    if (frozen) { setMsg("This version is published; its trace is read-only. Open a new version number to trace."); return; }
    const t = st.current.tool, d = st.current.doc;
    if (t === "select") { setSel(hit(d, raw)); return; }
    const s = snap(raw, snapCtx());
    const first = st.current.pending[0];
    if (first && t !== "scale") {
      // a second corner that snapped onto the first one's line (a thin wall drawn with one face line) keeps the tap's
      // own position on that axis, on the 5 cm grid: two taps a few pixels apart mean a thickness, not zero
      for (const ax of [0, 1] as const) {
        if (Math.abs(s.p[ax] - first[ax]) < 0.5 && Math.abs(raw[ax] - first[ax]) > 2) {
          s.p[ax] = snap(raw, { ...snapCtx(), useLines: false, r: 0 }).p[ax];
          s.how += ` (kept the tap's ${"xy"[ax]})`;
        }
      }
    }
    hover.current = s.p;
    setLast(`(${r2(s.p[0])}, ${r2(s.p[1])}) px · ${s.how}`);
    const pend = st.current.pending;
    if (pend.length === 0) {
      if (t === "room" && !roomName.trim()) { setMsg("Type the room name first."); return; }
      setPending([s.p]);
      return;
    }
    const a = pend[0], b = s.p;
    setPending([]);
    if (t === "scale") { setPending([a, b]); setMsg("Type the real length between the two points and press Set scale."); return; }
    if (Math.abs(a[0] - b[0]) < 0.5 && Math.abs(a[1] - b[1]) < 0.5) { setMsg("The two points are the same; try again."); return; }
    const ids = allIds(d);
    if (t === "wall" || t === "beam") {
      const r = rectOf(a, b);
      if (r[2] - r[0] < 0.5 || r[3] - r[1] < 0.5) { setMsg("Tap two OPPOSITE corners (the wall needs a thickness)."); return; }
      if (t === "wall") {
        const id = nextId("w", ids);
        setDoc((x) => ({ ...x, walls: [...x.walls, { id, rect: r }], editor: { ...x.editor, grid: x.editor?.grid ?? a } }));
        setSel({ kind: "walls", id }); setMsg(`Wall ${id} added.`);
      } else {
        const id = nextId("bm", ids);
        setDoc((x) => ({ ...x, headers: [...(x.headers ?? []), { id, rect: r, z0: 2.4, z1: x.slab ?? SLAB }] }));
        setSel({ kind: "headers", id }); setMsg(`Beam ${id} added (2.4 m to the slab; edit below).`);
      }
    } else if (t === "door" || t === "window") {
      const r = openingRect(d, a, b);
      if (r[2] - r[0] < 0.5 || r[3] - r[1] < 0.5) { setMsg("Start on a wall, or tap two opposite corners of the opening."); return; }
      if (t === "door") {
        const id = nextId("d", ids);
        setDoc((x) => ({ ...x, doors: [...x.doors, { id, tag: "D", rect: r, head: x.door_head ?? DOOR_HEAD, state: "open", ...doorSwing(r, 0, 1) }] }));
        setSel({ kind: "doors", id }); setMsg(`Door ${id} added; use Hinge end / Swing side to match the plan.`);
      } else {
        const id = nextId("win", ids);
        setDoc((x) => ({ ...x, windows: [...x.windows, { id, tag: "W", rect: r, sill: 0.9, head: 2.1 }] }));
        setSel({ kind: "windows", id }); setMsg(`Window ${id} added.`);
      }
    } else if (t === "room") {
      const r = rectOf(a, b), name = roomName.trim();
      const ex = d.rooms.find((q) => q.name.toLowerCase() === name.toLowerCase());
      if (ex) {
        setDoc((x) => ({ ...x, rooms: x.rooms.map((q) => (q.id === ex.id ? { ...q, rects: [...q.rects, r] } : q)) }));
        setSel({ kind: "rooms", id: ex.id }); setMsg(`Added a part to ${name}.`);
      } else {
        const id = slugId(name, ids);
        setDoc((x) => ({ ...x, rooms: [...x.rooms, { id, name, written_size: "", rects: [r], ceiling: 2.7, floor: "floor_main", label: [r2((r[0] + r[2]) / 2), r2((r[1] + r[3]) / 2)] }] }));
        setSel({ kind: "rooms", id }); setMsg(`Room ${name} (${id}) added.`);
      }
    }
  }

  function applyScale() {
    const m = parseLength(scaleLen);
    const [a, b] = st.current.pending;
    if (!a || !b) { setMsg("Tap two points first."); return; }
    if (!(m > 0.1 && m < 1000)) { setMsg('Length: metres ("9.83"), cm, mm, or feet and inches ("32\'3\\"").'); return; }
    const ppm = Math.hypot(b[0] - a[0], b[1] - a[1]) / m;
    setDoc((x) => ({ ...x, px_per_m: ppm, editor: { ...x.editor, scale: { a, b, m: Math.round(m * 1e4) / 1e4 } } }));
    setPending([]);
    setMsg(`Scale set: ${ppm.toFixed(2)} px per metre (5 cm = ${(ppm * 0.05).toFixed(1)} px).`);
    setTool("wall");
  }

  function undo() {
    const prev = history.current.pop();
    if (prev) { setDocRaw(JSON.parse(prev)); setSel(null); setDirty(true); }
  }
  function remove() {
    if (!sel) return;
    setDoc((x) => ({ ...x, [sel.kind]: ((x[sel.kind] ?? []) as { id: string }[]).filter((q) => q.id !== sel.id) }));
    setSel(null);
  }
  function patch(p: Record<string, unknown>) {
    if (!sel) return;
    setDoc((x) => ({ ...x, [sel.kind]: ((x[sel.kind] ?? []) as { id: string }[]).map((q) => (q.id === sel.id ? clean({ ...q, ...p }) : q)) }));
    if (typeof p.id === "string") setSel({ ...sel, id: p.id });
  }

  /* ---------------------------------------------------------------- server */
  async function save() {
    const errs = validateDoc(doc);
    if (errs.length) { setMsg(`Not saved: ${errs[0]}`); return; }
    const r = await fetch(api, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(doc) });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { setDirty(false); setMsg(`Saved v${version} at ${new Date().toLocaleTimeString()}.`); }
    else setMsg(`Save failed (${r.status}): ${j.error ?? ""} ${(j.details ?? []).join("; ")}`);
  }
  async function uploadImage(f: File) {
    if (f.size > 4_000_000) { setMsg("The plan file must be at most 4 MB."); return; }
    const r = await fetch(`${api}/image`, { method: "PUT", headers: { "Content-Type": f.type || "application/octet-stream" }, body: f });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { setMsg(`Image upload failed (${r.status}): ${j.error ?? ""}`); return; }
    if (j.shown === false) {
      setImg(null);
      setMsg(`${String(j.kind).toUpperCase()} stored (${Math.round(f.size / 1024)} kB). Press Auto-trace on the project page: it reads the drawing and shows it here.`);
      return;
    }
    loadImage(`${api}/image?t=${Date.now()}`);
    setDoc((x) => ({ ...x, image: `plan/${f.name.replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 120)}` }), false);
    setMsg(`Plan image stored (${Math.round(f.size / 1024)} kB). Next: Scale.`);
    setTool("scale");
  }
  async function uploadLines(f: File) {
    let l: unknown;
    try { l = JSON.parse(await f.text()); } catch { setMsg("Snap lines: not JSON."); return; }
    const errs = validateLines(l);
    if (errs.length) { setMsg(`Snap lines: ${errs[0]}`); return; }
    const r = await fetch(`${api}/lines`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(l) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { setMsg(`Snap lines upload failed (${r.status}): ${j.error ?? ""}`); return; }
    const L = l as Lines;
    setLines(L);
    const im = st.current.img;
    const off = im && L.image && (L.image.w !== im.naturalWidth || L.image.h !== im.naturalHeight);
    setMsg(`Snap lines stored: ${j.h} horizontal, ${j.v} vertical.${off ? " WARNING: they were made for a different image size." : ""}`);
  }
  async function importDoc(f: File) {
    let d: PlanSrc;
    try { d = JSON.parse(await f.text()); } catch { setMsg("Import: not JSON."); return; }
    const errs = validateDoc(d);
    if (errs.length) { setMsg(`Import: ${errs.slice(0, 3).join("; ")}`); return; }
    const o = d.origin;
    d.editor = { scale: d.editor?.scale ?? { a: o, b: [o[0] + d.px_per_m, o[1]], m: 1 }, grid: d.editor?.grid ?? o };
    setDoc(d);
    setMsg(`Imported ${f.name}: ${d.walls.length} walls, ${d.doors.length} doors, ${d.windows.length} windows, ${d.rooms.length} rooms.`);
  }
  function doExport() {
    const out = exportDoc(doc);
    const errs = validateDoc(out);
    if (!scaled) errs.unshift("Set the scale first.");
    if (!doc.walls.length) errs.unshift("Trace at least one wall.");
    setExportErr(errs);
    if (errs.length) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1) + "\n"], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url; a.download = "plan_src.json"; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    setMsg(`Exported plan_src.json: build with tools/build_plan.py --src plan_src.json${doc.walls.length ? "" : ""}`);
  }

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const item = sel ? find(doc, sel) : null;
  const boxes = useMemo(() => (preview ? doc : null), [preview, doc]);
  const stats = `${doc.walls.length} walls · ${(doc.headers ?? []).length} beams · ${doc.doors.length} doors · ${doc.windows.length} windows · ${doc.rooms.length} rooms`;

  return (
    <>
      <h1><a href={props.back?.href ?? "/admin"}>{props.back?.label ?? "Admin"}</a> · Trace {props.houseName} <span className="muted">({props.slug}) v{version}{frozen ? " · published, read-only" : ""}</span></h1>
      <form className="bar" method="get">
        <label>Version<input name="v" type="number" min={1} max={9999} defaultValue={version} /></label>
        <button type="submit">Open</button>
        <span className="muted">Traced: {props.traced.length ? props.traced.map((n) => `v${n}`).join(", ") : "none yet"}</span>
      </form>
      <div className="bar tools" role="toolbar" aria-label="Tools">
        {TOOLS.map(([t, label, help]) => (
          <button key={t} type="button" aria-pressed={tool === t} title={help} onClick={() => { setTool(t); setPending([]); hover.current = null; setMsg(help); }}>{label}</button>
        ))}
        <button type="button" onClick={undo} title="Undo">Undo</button>
        <button type="button" onClick={remove} disabled={!sel} title="Delete the selected item">Delete</button>
        <button type="button" onClick={() => { const c = canvas.current!; zoomAt(1.4, c.clientWidth / 2, c.clientHeight / 2); }} aria-label="Zoom in">+</button>
        <button type="button" onClick={() => { const c = canvas.current!; zoomAt(1 / 1.4, c.clientWidth / 2, c.clientHeight / 2); }} aria-label="Zoom out">−</button>
        <button type="button" onClick={() => fit()}>Fit</button>
        <button type="button" onClick={() => { const c = canvas.current!; view.current = { zoom: 1, tx: 0, ty: 0 }; void c; draw(); }}>1:1</button>
        <button type="button" className="primary" onClick={save} disabled={frozen}>{dirty ? "Save*" : "Save"}</button>
      </div>
      <div className="bar">
        {tool === "scale" && (<>
          <label>Length between the points<input value={scaleLen} onChange={(e) => setScaleLen(e.target.value)} placeholder={'9.83 or 32\'3"'} /></label>
          <button type="button" className="primary" onClick={applyScale} disabled={pending.length < 2}>Set scale</button>
        </>)}
        {tool === "room" && <label>Room name<input value={roomName} onChange={(e) => setRoomName(e.target.value)} maxLength={80} /></label>}
        <label style={{ display: "flex", gap: 4, alignItems: "center" }}><input type="checkbox" checked={useLines} onChange={(e) => setUseLines(e.target.checked)} style={{ minHeight: 0 }} />Snap to plan lines</label>
        <label style={{ display: "flex", gap: 4, alignItems: "center" }}><input type="checkbox" checked={useGrid} onChange={(e) => setUseGrid(e.target.checked)} style={{ minHeight: 0 }} />Snap 5 cm</label>
        <label style={{ display: "flex", gap: 4, alignItems: "center" }}><input type="checkbox" checked={showLines} onChange={(e) => setShowLines(e.target.checked)} style={{ minHeight: 0 }} />Show lines</label>
      </div>
      <p role="status" className="muted" data-testid="status">{msg}</p>
      <p className="muted" data-testid="last">{scaled ? `Scale ${doc.px_per_m.toFixed(2)} px/m` : "Scale not set"} · {stats}{last ? ` · last point ${last}` : ""}</p>
      <div className="cols">
        <div className="stage">
          <canvas ref={canvas} aria-label="Plan" data-testid="plan-canvas" onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp}
            onPointerCancel={(e) => { pointers.current.delete(e.pointerId); gesture.current = { moved: false }; }}
            onPointerLeave={() => { hover.current = null; draw(); }} />
        </div>
        <div>
          <div className="panel">
            <h2>Selected</h2>
            {!item && <p className="muted">Nothing. Use Select and tap an item.</p>}
            {item && sel && <Props kind={sel.kind} item={item} onPatch={patch} ids={allIds(doc)} slab={doc.slab ?? SLAB} />}
          </div>
          <div className="panel">
            <h2>Files</h2>
            <label>Plan image or CAD file (PNG, JPEG, WebP, PDF, DXF; at most 4 MB)<input type="file" accept="image/png,image/jpeg,image/webp,application/pdf,.pdf,.dxf" disabled={frozen} onChange={(e) => e.target.files?.[0] && uploadImage(e.target.files[0])} /></label>
            <label>Snap lines (tools/scan_lines.py JSON)<input type="file" accept="application/json,.json" disabled={frozen} onChange={(e) => e.target.files?.[0] && uploadLines(e.target.files[0])} /></label>
            <p className="muted">{lines ? `${lines.h.length + lines.v.length} snap lines` : "No snap lines: run .venv/bin/python tools/scan_lines.py PLAN.png lines.json"}</p>
            <label>Import plan_src.json<input type="file" accept="application/json,.json" disabled={frozen} onChange={(e) => e.target.files?.[0] && importDoc(e.target.files[0])} /></label>
            <div className="bar"><button type="button" className="primary" onClick={doExport}>Export plan_src.json</button></div>
            {exportErr.length > 0 && <pre className="err" data-testid="export-errors">{exportErr.slice(0, 8).join("\n")}</pre>}
            <p className="muted">Then: <code>.venv/bin/python tools/build_plan.py --src plan_src.json</code> (add <code>--base data/plan_src.json</code> to keep stairs, basement and site).</p>
          </div>
        </div>
      </div>
      <h2>Preview (owner sign-off)</h2>
      <div className="bar"><button type="button" aria-pressed={preview} onClick={() => setPreview((p) => !p)}>{preview ? "Hide 3D preview" : "Show 3D preview"}</button>
        <span className="muted">Walls with door and window openings, roof off. Drag to turn, pinch or wheel to zoom.</span></div>
      {boxes && <Preview3D doc={boxes} />}
    </>
  );
}

/* ---------------------------------------------------------------- helpers */
type Item = { id: string; rect: Rect } | { id: string; rects: Rect[] };
function find(d: PlanSrc, s: NonNullable<Sel>): (Item & Record<string, unknown>) | null {
  return ((d[s.kind] ?? []) as (Item & Record<string, unknown>)[]).find((q) => q.id === s.id) ?? null;
}
const rectsOf = (it: Item): Rect[] => ("rects" in it ? it.rects : [it.rect]);
function hit(d: PlanSrc, p: Pt): Sel {
  const order: Kind[] = ["doors", "windows", "headers", "walls", "rooms"];
  for (const k of order) {
    for (const it of [...((d[k] ?? []) as Item[])].reverse()) {
      if (("rects" in it ? it.rects : [it.rect]).some((r) => inRect(p, r, 2))) return { kind: k, id: it.id };
    }
  }
  return null;
}
/** Drop empty optional numbers (a wall with no z0/z1 is full height). */
function clean<T extends Record<string, unknown>>(o: T): T {
  const out = { ...o };
  for (const k of ["z0", "z1"] as const) if (k in out && (out[k] === undefined || out[k] === null || Number.isNaN(out[k]))) delete out[k];
  return out;
}

function Props({ kind, item, onPatch, ids, slab }: { kind: Kind; item: Record<string, unknown>; onPatch: (p: Record<string, unknown>) => void; ids: Set<string>; slab: number }) {
  const [idDraft, setIdDraft] = useState(String(item.id));
  const [err, setErr] = useState("");
  useEffect(() => { setIdDraft(String(item.id)); setErr(""); }, [item.id]);
  const num = (k: string, label: string, opt = false) => (
    <label key={k}>{label}<input type="number" step="0.05" value={item[k] === undefined ? "" : String(item[k])} placeholder={opt ? "full" : ""}
      onChange={(e) => onPatch({ [k]: e.target.value === "" && opt ? undefined : Number(e.target.value) })} /></label>
  );
  const txt = (k: string, label: string, max = 40) => (
    <label key={k}>{label}<input value={String(item[k] ?? "")} maxLength={max} onChange={(e) => onPatch({ [k]: e.target.value })} /></label>
  );
  const commitId = () => {
    if (idDraft === item.id) return;
    if (!/^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(idDraft)) { setErr("Id: a letter, then letters, digits, _ or -"); return; }
    if (ids.has(idDraft)) { setErr("That id is taken"); return; }
    setErr(""); onPatch({ id: idDraft });
  };
  const door = item as { rect: Rect; hinge: Pt; leaf_end: Pt; state: string };
  const flip = (which: "end" | "side") => {
    const s = doorSides(door as never);
    onPatch(doorSwing(door.rect, which === "end" ? (s.hingeEnd ? 0 : 1) : s.hingeEnd, which === "side" ? (s.side > 0 ? -1 : 1) : s.side));
  };
  const r = (item.rect ?? (item.rects as Rect[])?.[0]) as Rect;
  return (
    <div className="bar" data-testid="props">
      <label>Id<input value={idDraft} onChange={(e) => setIdDraft(e.target.value)} onBlur={commitId} onKeyDown={(e) => e.key === "Enter" && commitId()} /></label>
      {kind === "walls" && <>{num("z0", "Bottom z (m)", true)}{num("z1", `Top z (m, empty = ${slab})`, true)}</>}
      {kind === "headers" && <>{num("z0", "Bottom z (m)")}{num("z1", "Top z (m)")}</>}
      {kind === "windows" && <>{txt("tag", "Tag", 16)}{num("sill", "Sill (m)")}{num("head", "Head (m)")}</>}
      {kind === "doors" && <>
        {txt("tag", "Tag", 16)}{num("head", "Head (m)")}
        <label>State<select value={door.state} onChange={(e) => onPatch({ state: e.target.value })}><option value="open">open</option><option value="closed">closed</option></select></label>
        <button type="button" onClick={() => flip("end")}>Hinge end</button>
        <button type="button" onClick={() => flip("side")}>Swing side</button>
      </>}
      {kind === "rooms" && <>
        {txt("name", "Name", 80)}{num("ceiling", "Ceiling (m)")}{txt("floor", "Floor finish")}{txt("written_size", "Written size")}
        <span className="muted">{(item.rects as Rect[]).length} part(s)</span>
      </>}
      {r && <span className="muted">[{r.map((v) => Math.round(v * 10) / 10).join(", ")}] px{horiz(r) ? "" : " (vertical)"}</span>}
      {err && <span className="err">{err}</span>}
    </div>
  );
}
