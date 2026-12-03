"use client";

/* Fast 3D preview of a trace (no bake): extruded walls with door and window openings, beams, glass, open door leaves and
 * room floors, roof off (dollhouse). OrbitControls: one finger turns, two fingers zoom and pan. Renders only when the
 * view changes. three.js is loaded only on this admin page, so the house viewer's payload does not change. */
import { useEffect, useRef } from "react";
import { previewBoxes, type PlanSrc } from "@/lib/trace/model";

const COLORS: Record<string, number> = { wall: 0xf3efe7, header: 0xe0c9a6, glass: 0x7fb4e0, leaf: 0x8a5a3c };
const FLOORS = [0xd9c4a3, 0xc8d6c0, 0xd6c6d9, 0xc2d3df, 0xe0d2b8, 0xcfd9c9, 0xe3cfc7, 0xc9cbe0];

export default function Preview3D({ doc }: { doc: PlanSrc }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let disposed = false;
    let cleanup = () => {};
    (async () => {
      const THREE = await import("three");
      const { OrbitControls } = await import("three/examples/jsm/controls/OrbitControls.js");
      if (disposed || !host.current) return;
      const el = host.current;
      const boxes = previewBoxes(doc);
      const renderer = new THREE.WebGLRenderer({ antialias: true });
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
      el.appendChild(renderer.domElement);
      const scene = new THREE.Scene();
      scene.background = new THREE.Color(0xdfe7ee);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8270, 2.2));
      const sun = new THREE.DirectionalLight(0xffffff, 1.6);
      sun.position.set(-6, 14, -4);          // no shadow maps: phone-first, flat shading only
      scene.add(sun);
      const group = new THREE.Group();
      const mats = new Map<string, InstanceType<typeof THREE.MeshLambertMaterial>>();
      const mat = (key: string, color: number, opacity = 1) => {
        if (!mats.has(key)) mats.set(key, new THREE.MeshLambertMaterial({ color, transparent: opacity < 1, opacity }));
        return mats.get(key)!;
      };
      const unit = new THREE.BoxGeometry(1, 1, 1);
      const rooms = [...new Set(boxes.filter((b) => b.kind === "floor").map((b) => b.room))];
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const b of boxes) {
        // plan metres: x east, y south, z up  ->  three: x east, y up, z south
        let m;
        if (b.kind === "leaf") {
          const dx = b.x1 - b.x0, dy = b.y1 - b.y0, len = Math.hypot(dx, dy);
          m = new THREE.Mesh(unit, mat("leaf", COLORS.leaf));
          m.scale.set(len, b.z1 - b.z0, 0.04);
          m.position.set((b.x0 + b.x1) / 2, (b.z0 + b.z1) / 2, (b.y0 + b.y1) / 2);
          m.rotation.y = -Math.atan2(dy, dx);
        } else {
          const color = b.kind === "floor" ? FLOORS[rooms.indexOf(b.room) % FLOORS.length] : COLORS[b.kind];
          m = new THREE.Mesh(unit, mat(b.kind === "floor" ? `f${rooms.indexOf(b.room)}` : b.kind, color, b.kind === "glass" ? 0.45 : 1));
          m.scale.set(Math.max(0.005, b.x1 - b.x0), Math.max(0.005, b.z1 - b.z0), Math.max(0.005, b.y1 - b.y0));
          m.position.set((b.x0 + b.x1) / 2, (b.z0 + b.z1) / 2, (b.y0 + b.y1) / 2);
        }
        group.add(m);
        minX = Math.min(minX, b.x0, b.x1); maxX = Math.max(maxX, b.x0, b.x1); minY = Math.min(minY, b.y0, b.y1); maxY = Math.max(maxY, b.y0, b.y1);
      }
      if (!boxes.length) { minX = minY = 0; maxX = maxY = 10; }
      scene.add(group);
      const cx = (minX + maxX) / 2, cz = (minY + maxY) / 2, size = Math.max(maxX - minX, maxY - minY, 4);
      const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 500);
      const dist = size * 1.5 + 4;                   // dollhouse: from the south-east, 50 degrees down
      camera.position.set(cx + dist * 0.38, dist * 0.77, cz + dist * 0.66);
      const controls = new OrbitControls(camera, renderer.domElement);
      controls.target.set(cx, 0.8, cz);
      controls.maxPolarAngle = Math.PI * 0.49;      // stay above the ground
      controls.minDistance = 2; controls.maxDistance = size * 4;
      controls.update();
      const render = () => renderer.render(scene, camera);
      const resize = () => {
        const w = el.clientWidth, h = el.clientHeight;
        renderer.setSize(w, h, false);
        renderer.domElement.style.width = "100%"; renderer.domElement.style.height = "100%";
        camera.aspect = w / Math.max(1, h); camera.updateProjectionMatrix(); render();
      };
      controls.addEventListener("change", render);
      const ro = new ResizeObserver(resize);
      ro.observe(el);
      resize();
      el.dataset.boxes = String(boxes.length);
      el.dataset.ready = "1";
      cleanup = () => {
        ro.disconnect(); controls.dispose(); unit.dispose(); mats.forEach((x) => x.dispose()); renderer.dispose();
        renderer.domElement.remove();
      };
    })();
    return () => { disposed = true; cleanup(); };
  }, [doc]);
  return <div ref={host} className="preview" data-testid="preview3d" aria-label="3D preview" />;
}
