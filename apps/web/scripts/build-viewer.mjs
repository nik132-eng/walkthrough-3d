// Builds ../../viewer for the web app and writes the viewer's body markup for the house page.
import { execSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const viewer = path.resolve(web, "../../viewer");
const run = (cmd) => execSync(cmd, { cwd: viewer, stdio: "inherit" });

// check for vite itself: a bare node_modules folder (e.g. a build cache) is not an install
if (!existsSync(path.join(viewer, "node_modules", "vite"))) run("npm ci --include=dev"); // Vercel sets NODE_ENV=production, which skips devDependencies (vite)
run("npx vite build --config vite.web.config.js");

// decoders are generic libraries, not house data: they stay public
for (const d of ["basis", "draco"]) cpSync(path.join(viewer, "public", d), path.join(web, "public", d), { recursive: true });

const html = readFileSync(path.join(viewer, "index.html"), "utf8");
const m = html.match(/<body>([\s\S]*?)<script type="module"/);
if (!m) throw new Error("viewer/index.html: body markup not found");
mkdirSync(path.join(web, "src/generated"), { recursive: true });
writeFileSync(path.join(web, "src/generated/viewer-body.ts"), `export default ${JSON.stringify(m[1].trim())};\n`);
// the layout API checks saved layouts with the viewer's own rules (one source: viewer/src/layout_rules.js, no imports)
writeFileSync(path.join(web, "src/generated/layout-rules.js"), readFileSync(path.join(viewer, "src/layout_rules.js"), "utf8"));
writeFileSync(path.join(web, "src/generated/layout-rules.d.ts"), [
  "export type Pose = { x: number; z: number; rotationY: number };",
  "export type Plan = { furniture: Array<{ id: string; type: string; movable?: boolean; z0?: number }>; site: { plot: number[] } } & Record<string, unknown>;",
  "export function cleanLayout(plan: Plan, items: unknown): Map<string, Pose>;",
  "export function isMovable(f: { type: string; movable?: boolean; z0?: number }): boolean;",
  "",
].join("\n"));
// the trace API and editor validate plan_src.json with the same schema as tools/plan_src_json.py (one source: schemas/)
writeFileSync(path.join(web, "src/generated/plan-src.schema.json"), readFileSync(path.resolve(web, "../../schemas/plan_src.schema.json"), "utf8"));
console.log("viewer built for the web app");
