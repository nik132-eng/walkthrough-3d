import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { doorSides, validateDoc, type PlanSrc } from "../src/lib/trace/model";

// M3 acceptance, automated: re-trace the current ground floor in the editor by clicking the corners of the hand trace
// (data/plan_src.json) on plan/floor-plan.png with up to 1.2 px of error per click, letting the editor snap, then export.
// With Python available ($PYTHON, or ../../.venv/bin/python), build plan.json from the export (build_plan.py --src
// --base) and require diff_plan.py (walls, doors, windows within 5 cm) and check_overlay.py (>= 95%) to pass.
// This replays the existing trace through the UI; it is not a human re-trace from scratch.
const ROOT = path.resolve("../..");
const REAL = JSON.parse(readFileSync(path.join(ROOT, "data/plan_src.json"), "utf8")) as PlanSrc;
const ADMIN = { username: "owner", password: "correct-horse-battery" };
test.setTimeout(240_000);

async function at(page: Page, x: number, y: number) {
  const c = page.getByTestId("plan-canvas");
  const b = (await c.boundingBox())!;
  const d = await c.evaluate((el) => ({ zoom: Number(el.dataset.zoom), tx: Number(el.dataset.tx), ty: Number(el.dataset.ty) }));
  return { x: b.x + d.tx + x * d.zoom, y: b.y + d.ty + y * d.zoom };
}

test("re-trace the real ground floor in the editor; the built plan matches within 5 cm", async ({ browser }) => {
  const page = await (await browser.newContext({ viewport: { width: 2000, height: 2300 } })).newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/");
  await page.goto("/admin");
  await page.getByLabel("Name", { exact: true }).fill("Retrace House");
  await page.getByLabel("Link name (slug)").fill("real-retrace");
  await page.getByRole("button", { name: "Create house" }).click();
  const href = await page.locator("tr", { hasText: "real-retrace · DRAFT" }).getByRole("link", { name: "Trace plan" }).getAttribute("href");
  await page.goto(`${href}?v=1`);
  await page.getByLabel(/Plan image/).setInputFiles(path.join(ROOT, "plan/floor-plan.png"));
  await expect(page.getByTestId("status")).toContainText("Plan image stored");
  await page.getByLabel(/Snap lines/).setInputFiles(path.join(ROOT, "plan/floor-plan.lines.json"));
  await expect(page.getByTestId("status")).toContainText("Snap lines stored");
  await page.getByRole("button", { name: "1:1" }).click();
  const box = (await page.getByTestId("plan-canvas").boundingBox())!;
  expect(box.width).toBeGreaterThanOrEqual(1570);
  expect(box.height).toBeGreaterThanOrEqual(1396);

  let n = 0;
  const jit = () => [0.9, -1.2, 0.4, -0.7, 1.1, -0.3][n++ % 6];
  const click = async (x: number, y: number) => { const p = await at(page, x + jit(), y + jit()); await page.mouse.click(p.x, p.y); };
  const rect = async (r: number[]) => { await click(r[0], r[1]); await click(r[2], r[3]); };
  const tool = (name: string) => page.getByRole("toolbar").getByRole("button", { name, exact: true }).click();
  const field = async (label: string | RegExp, v: string | number) => page.getByTestId("props").getByLabel(label).fill(String(v));
  const setId = async (id: string) => { const f = page.getByTestId("props").getByLabel("Id", { exact: true }); await f.fill(id); await f.press("Enter"); };

  // scale from the written 32'3" between the outer faces of the west and east walls
  await click(193, 215); await click(1099, 215);
  await page.getByLabel("Length between the points").fill(`32'3"`);
  await page.getByRole("button", { name: "Set scale" }).click();
  await expect(page.getByTestId("status")).toContainText("Scale set");

  await tool("Wall");
  for (const w of REAL.walls) {
    await rect(w.rect);
    await expect(page.getByTestId("status"), `wall ${w.id} ${w.rect}`).toContainText("added");
    if (w.z0 !== undefined) { await field("Bottom z (m)", w.z0); await field(/^Top z/, w.z1!); }
  }
  const doorRects = REAL.doors.map((d) => JSON.stringify(d.rect));
  await tool("Beam");
  for (const h of (REAL.headers ?? []).filter((x) => !doorRects.includes(JSON.stringify(x.rect)))) {
    await rect(h.rect);
    await setId(h.id); await field("Bottom z (m)", h.z0); await field("Top z (m)", h.z1);
  }
  await tool("Door");
  for (const d of REAL.doors) {
    await rect(d.rect);
    await setId(d.id); await field("Tag", d.tag); await field("Head (m)", d.head);
    const want = doorSides(d);
    if (want.hingeEnd === 1) await page.getByRole("button", { name: "Hinge end" }).click();
    if (want.side === -1) await page.getByRole("button", { name: "Swing side" }).click();
    if (d.state !== "open") await page.getByTestId("props").getByLabel("State").selectOption(d.state);
  }
  await tool("Window");
  for (const w of REAL.windows) {
    await rect(w.rect);
    await setId(w.id); await field("Tag", w.tag); await field("Sill (m)", w.sill); await field("Head (m)", w.head);
  }
  await tool("Room");
  for (const r of REAL.rooms) {
    await page.getByLabel("Room name").fill(r.name);
    for (const q of r.rects) await rect(q);
    await setId(r.id); await field("Ceiling (m)", r.ceiling); await field("Floor finish", r.floor); await field("Written size", r.written_size ?? "");
  }
  await expect(page.getByTestId("last")).toContainText(`${REAL.walls.length} walls · 3 beams · ${REAL.doors.length} doors · ${REAL.windows.length} windows · ${REAL.rooms.length} rooms`);
  await page.getByRole("button", { name: /^Save/ }).click();
  await expect(page.getByTestId("status")).toContainText("Saved v1");
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export plan_src.json" }).click()]);
  const doc = JSON.parse(readFileSync((await dl.path())!, "utf8")) as PlanSrc;
  expect(validateDoc(doc)).toEqual([]);
  const out = path.resolve("test-results/retrace-plan_src.json");
  writeFileSync(out, JSON.stringify(doc, null, 1));
  expect(doc.px_per_m).toBeCloseTo(REAL.px_per_m, 1);
  expect(doc.origin).toEqual(REAL.origin);
  await page.getByRole("button", { name: "Show 3D preview" }).click();
  await expect(page.getByTestId("preview3d")).toHaveAttribute("data-ready", "1", { timeout: 30_000 });
  await page.getByTestId("preview3d").screenshot({ path: "test-results/retrace-preview.png" });

  const py = process.env.PYTHON ?? (existsSync(path.join(ROOT, ".venv/bin/python")) ? path.join(ROOT, ".venv/bin/python") : "");
  test.skip(!py, "no Python with numpy/scipy/pillow: set PYTHON to run build_plan.py, diff_plan.py and check_overlay.py on the export");
  const run = (args: string[]) => {
    const r = spawnSync(py, args, { cwd: ROOT, encoding: "utf8" });
    console.log(`$ python ${args.join(" ")}\n${r.stdout}${r.stderr}`);
    return r.status;
  };
  const plan = path.resolve("test-results/retrace-plan.json");
  expect(run(["tools/build_plan.py", "--src", out, "--base", "data/plan_src.json", "--out", plan, "--no-overlay"])).toBe(0);
  expect(run(["tools/diff_plan.py", plan, "data/plan.json"])).toBe(0);
  expect(run(["tools/check_overlay.py", out, "--base", "data/plan_src.json"])).toBe(0);
});
