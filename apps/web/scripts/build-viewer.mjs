// Builds ../../viewer for the web app and writes the viewer's body markup for the house page.
import { execSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const viewer = path.resolve(web, "../../viewer");
const run = (cmd) => execSync(cmd, { cwd: viewer, stdio: "inherit" });

if (!existsSync(path.join(viewer, "node_modules"))) run("npm ci");
run("npx vite build --config vite.web.config.js");

// decoders are generic libraries, not house data: they stay public
for (const d of ["basis", "draco"]) cpSync(path.join(viewer, "public", d), path.join(web, "public", d), { recursive: true });

const html = readFileSync(path.join(viewer, "index.html"), "utf8");
const m = html.match(/<body>([\s\S]*?)<script type="module"/);
if (!m) throw new Error("viewer/index.html: body markup not found");
mkdirSync(path.join(web, "src/generated"), { recursive: true });
writeFileSync(path.join(web, "src/generated/viewer-body.ts"), `export default ${JSON.stringify(m[1].trim())};\n`);
console.log("viewer built for the web app");
