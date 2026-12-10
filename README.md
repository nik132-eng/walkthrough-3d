# Home 3D walkthrough

A browser walkthrough of the house in `plan/floor-plan.png` (ground floor), `plan/basement-plan.png` (basement) and `plan/exterior-reference.webp` (exterior), built entirely in code:
the plan is traced into `data/plan.json`, Blender (Python) builds and lights the house, and a
three.js viewer displays it with baked lighting.

> This is a visualisation, not a construction document. See `docs/human-check.md`.

**Live:** https://walkthrough-3d.vercel.app

**New here? Read the [User guide](#user-guide):** what the live site does, tour, rearranging furniture, login and creating a home.

## User guide

### What you see today, and why there is no login or "new home"

There are two separate programs in this repo. It is easy to mix them up:

| | Standalone viewer (`viewer/`) | Multi-house web app (`apps/web/`) |
|---|---|---|
| What it is | The walkthrough of **one** home | Login, an admin page, many homes, per-user access, plan trace editor |
| Where it runs | **Live** at https://walkthrough-3d.vercel.app | **Not live yet.** It needs a database and file storage that only the owner can create (see "Put the web app online") |
| Login | None. Anyone with the link sees the home | Yes, own username and password, per-house access |
| Create a new home | No | Yes, for an admin (name, link, plan, files) |

If you open the link on your phone and see only the old home with no login and no "new home" button, that is **expected**: you are on the standalone viewer. The login, the admin page and the plan editor exist in the code and pass their tests, but they are not deployed. Section 4 lists what the owner has to create to turn them on.

**What is not built:** a "give photos or a plan and get a 3D home" button for ordinary users. A new home needs a plan trace (section 5) and a Blender build and light bake, which run on a computer, not on a phone. Self-serve upload, a job queue and GPU workers are deliberately out of scope for now.

### 1. Walking around (live site and web app)

Open the link in Chrome on the phone. The house loads (about 20 MB the first time).

| Do this | What happens |
|---|---|
| Drag on the screen | Look around |
| Tap the floor | Walk there (walls and furniture block you; the stair is a ramp) |
| Pinch | Zoom |
| Tap a room name at the bottom, or the small floor plan | Jump to that room |
| Computer: WASD or arrow keys | Walk |

Buttons on the right, top to bottom:

| Button | Does |
|---|---|
| ☀ | Day or evening lighting |
| ◐ | Change finishes (three styles) |
| ↔ | Measure: tap two points, the distance shows |
| ⌂ | Outside view: drag to orbit the house, 8 to 35 m away; tap again to come back |
| ▶ | Auto tour (see below) |
| ✥ | Rearrange furniture (see below) |
| ⤴ | Share: copies a link to this exact spot, direction, level, lighting and finish |

### 2. Auto tour (new)

Tap **▶**. The camera starts at the main door and flies through every room in order, about 30 seconds in total. The room name and a thin progress line show at the bottom. **Any tap, key press or scroll stops it** and you keep control from where it stopped. Tap ▶ again while it runs to stop it too.

The 30 s is fast (about 2.9 m/s). To slow it down, change `seconds` in `TOUR` at the top of `viewer/src/tour.js` (45 s is about 1.7 m/s).

### 3. Rearrange furniture (new)

Tap **✥**. The bottom bar shows **Move, Turn, ↻, Reset, Done**.

1. Walk close to a movable piece and **tap it** (chairs, sofas, tables, plants and similar: 28 pieces; counters, wardrobes, toilets and other fixtures are fixed).
2. **Move**: drag the arrows on the floor. It snaps to 5 cm. **Turn**: drag the ring, snaps to 15 degrees. **↻** turns it 15 degrees.
3. Let go. If the spot is legal the piece stays and the layout is saved. If not, the piece **turns red**, a message says why, and it slides back. Refused spots are: outside its room, inside a wall, in a doorway or a door's swing, on top of another piece, in front of a window (for solid pieces), or anywhere that leaves less than **0.68 m** to walk.
4. **Reset** puts every piece back to the designer layout. **Done** leaves the mode.

Where it is saved: **per user** on the web app (each person has their own layout of each house version). On the standalone viewer it is saved **in this browser only** and is not shared.

A moved piece loses its baked shadow and gets a soft contact shadow instead. The old spot keeps its baked shadow until the house is re-baked. This is a known limit.

### 4. Put the web app online (owner, once)

This is what turns on login, the admin page and "new house". You need to create these accounts; the code cannot do it for you. Keep every value out of Git and out of chat; put them in the Vercel project's Environment Variables.

1. **Neon** (free Postgres): create a project and copy its connection string into `DATABASE_URL`.
2. **Vercel Blob**: in the Vercel project, Storage, create a **private** Blob store. It gives `BLOB_READ_WRITE_TOKEN`. Also set `STORAGE_DRIVER=blob`.
3. Choose the **admin username and password** and set `ADMIN_USERNAME` and `ADMIN_PASSWORD` (10+ characters). Names only are listed in `apps/web/.env.example`.
4. In the Vercel project settings, **Root Directory** is currently `viewer` (the standalone viewer). To run the web app, make a second Vercel project from this repo with Root Directory `apps/web`, or switch this one. Keep the viewer project if you want the old public link to stay up.
5. After the first deploy, run once from a computer (with the same env vars set):
   ```bash
   cd apps/web
   npm ci
   npx prisma migrate deploy      # creates the tables
   npm run seed                   # creates the admin user from ADMIN_USERNAME / ADMIN_PASSWORD
   npm run upload-house -- https://YOUR-APP.vercel.app house-1 1 ../../viewer/public/house
   ```
   The last command uploads the current home as house `house-1`, version 1.
6. Open `https://YOUR-APP.vercel.app/login` on your phone and sign in as the admin.

Run it on your own computer first if you prefer: `cd apps/web && npm ci && npm run dev`, with a local Postgres and `STORAGE_DRIVER=local` (see `playwright.config.ts` for the test setup).

### 5. Using the web app

**Admin page** (`/admin`, admins only):

| Section | What you do |
|---|---|
| **New house** | Give a name and a link name (slug: lower-case letters, digits, dashes, e.g. `sharma-house`). The house is then at `/h/sharma-house`. It is empty until you upload a version. |
| **Upload a version** | Choose a house folder (the output of `node tools/pack_assets.mjs`, like `viewer/public/house/`). It uploads file by file and commits the version. A committed version never changes. |
| **Versions** | Switch the **active version** at any time. Rolling back is just switching to an older version. |
| **New project for a client** | Name, optionally a client account (gets view access; tick "Client may also edit and share it" to make them the owner). Opens the project page, where you upload the client's plan photos and do everything an owner does (section 7). |
| **Client accounts** | Username (3 to 40 of a-z 0-9 . _ -), password typed (10+) or generated; the password is shown **once** with "Copy sign-in message". "Reset password for ..." makes a new one (shown once) and signs that person out everywhere. Only needed when a client should sign in; a shared link needs no account. |
| **Give access** | Pick user and house, optionally an expiry date. **Revoke** removes it. A user sees only the houses they were given. |

**Viewers** go to `/login`, sign in, and open their house from the list or the link `/h/<slug>`. A user without access gets "no access", the same message as for a house that does not exist. Five wrong passwords for one username from one address lock login for 15 minutes. Sessions last 14 days.

**Share links** keep working: `/h/<slug>#p=...`. The person opening it must also have access, unless the house is set to an Open link (section 7, step 7).

### 6. Creating a new home (admin and a computer)

A new home is built, not uploaded as photos. The steps:

1. **Trace the plan** in the editor: `/admin/trace/<houseId>?v=1` (from the admin page, "Trace plan").
   - Upload the plan image (PNG, JPEG or WebP, 4 MB at most). Optionally upload snap lines made by `.venv/bin/python tools/scan_lines.py plan.png lines.json`.
   - **Scale**: tap two points on a known length, then type it (`9.83`, `983 cm` or `32'3"`).
   - **Wall**: tap two opposite corners. **Door / Window**: tap on the wall. **Beam**, **Room**: type the room name, tap two corners. Points snap to traced edges, detected lines and a 5 cm grid. Pinch to zoom, one finger to pan, Undo and Delete are in the bar.
   - **Save** keeps the trace on the server. **Export** gives `plan_src.json`. The 3D **preview** (dollhouse, no roof) is the screen to check and sign off on.
2. **Build it** on a computer:
   ```bash
   .venv/bin/python tools/build_plan.py --src plan_src.json --base data/plan_src.json --out /tmp/plan.json --no-overlay
   .venv/bin/python tools/check_overlay.py plan_src.json --base data/plan_src.json   # needs 95% or more
   ```
   Furniture comes from room templates (`tools/furnish.py`), then `tools/check_rules.py` checks paths, doors, windows and headroom.
3. **Sign off** `data/intake.json` (set `signedOff` to a date). The Blender steps refuse to run until it is set.
4. **Blender build and bake** (about 10 minutes per mode on a laptop), then `node tools/pack_assets.mjs`. See "Rebuild everything from the plan" below.
5. **Upload** the packed folder as a new version in `/admin`, and give people access.

Steps 2 to 4 need Python, Node and Blender's `bpy`. They cannot run on a phone.

### 6a. The admin-run flow (default)

Clients never make accounts. Public sign-up is **off** unless the env var `ALLOW_SIGNUP=1` is set; while it is off, `/signup` says
"Ask your admin" and `/login` shows no sign-up link.

1. **The client sends you** the floor plan (photo or PDF page as PNG/JPEG/WebP) and, if they like, a photo of the outside.
2. **You make the project**: `/admin`, "New project for a client" (no client account needed). It opens the project page.
3. **Upload the plan** there, Auto-trace it and fix the draft in the trace editor (or trace by hand), set the room types, press **Build my walkthrough**.
4. **The worker builds it on your own computer** (not on Vercel, no paid host): `worker/start.sh` (see `worker/README.md`). It checks
   the machine first and says in plain words what to install, then builds at best quality (`WORKER_QUALITY=fast` for quick
   drafts). Only the finished, packed files (`house.glb`, `*.ktx2`, lightmap previews, `plan.json` and the viewer's json files, 30 MB at most) are
   uploaded; the Blender files stay on your computer. If the internet drops, the finished build waits in `worker/outbox/`
   and is uploaded when the site answers again. Ctrl-C puts the job back in the queue.
   The terminal shows one progress line that fits the window: `[########............]  42%  step 6/8 baking the evening light: 3m10s so far, about 6 min left`.
   The percent never goes back and stays at 99 until the site has accepted the files (then `100%  done`); when a step runs
   longer than this machine usually takes it says "taking longer than usual" instead of going past 100. The worker learns
   this computer's real step times (`worker/.timings.json`, last 5 runs) so the time left gets better with each build.
   The project page shows the same, live: see "Watching a build" below.
5. **Choose how to share** in "5. Share" on the project page: **Private**, **Open link**, or **Link with username and password**.
6. **Send it**: "Copy link", or for the password mode "Copy credentials message" (link, username and, right after you set it, the password).

### 7. Self-serve (SaaS beta, only with `ALLOW_SIGNUP=1`)

With sign-up turned on, anyone can make their own walkthrough; payments are not in yet.

1. **Sign up** at `/signup` (link on `/` and `/login`): username (3-40 of `a-z 0-9 . _ -`), password (10+ characters), email optional. Five sign-ups per network address per 15 minutes.
2. **New project** at `/projects`: give it a name. You get a project page `/projects/<id>` and a private link name like `my-home-k3x9`.
3. **Upload** the floor plan image (PNG, JPEG or WebP, up to 4 MB) and, if you like, a photo of the outside.
4. **Trace**, automatically or by hand (or both: an automatic draft that you then fix).
   - **Auto-trace my plan** (needs the uploaded plan image): a worker reads the image and draws a first draft of the walls, doors, windows and rooms, usually in under a minute. The status line shows Queued, Tracing your plan, then Draft ready with what it found ("Found 27 walls, 8 doors, 10 windows and 9 rooms"), where the scale came from, and any warnings. Press **Review and fix in the editor** and check it before you build: it is a draft, not a finished trace.
     - Works best on clear CAD-style plans: walls drawn as two parallel lines, door swings as arcs, windows as thin lines in the wall, room names and sizes written as text (e.g. `BEDROOM 15'3"x11'0"`). Hand sketches, scans with heavy noise and plans with single-line walls give poor drafts or none ("found no walls": trace by hand).
     - **A phone photo of a printed plan works too**, within limits: the page is found, straightened (tilts up to about 25 degrees, sideways or upside down), evenly lit and its colour cast removed before tracing. On test photos a sharp, well-lit photo kept 60-90 % of what a clean scan gives; blur, noise, very small photos and a plan cut off by the frame do clearly worse (details: `docs/auto-trace-photos.md`). **Photo tips:**
       - Lay the page **flat** (no curl or fold) on a darker table, and hold the phone **straight above it**.
       - **Good, even light**: daylight, no flash glare, keep your shadow and the phone's off the page.
       - **The whole page in the frame**, filling most of it; hold still so it is sharp (tap to focus).
       - **Include a dimension**: room sizes or an overall length written on the plan let it set the scale. If none can be read, set the scale with the editor's Scale tool and one length you know.
       - A black-and-white copy works for walls and doors, but windows are only found from blue lines.
     - **Confidence**: the status shows a score ("Confidence 85 %"), with reasons. Low confidence says "review carefully, or trace this plan by hand in the editor": the draft is still saved, but expect to fix much of it. A high score is not a guarantee: always check.
     - A photo draft is drawn on a straightened copy of your photo, so in the editor it does not sit exactly on the photo you uploaded (the page warns). Check sizes and the scale, not positions on the image.
     - **Check the scale first.** It is read from the room sizes written on the plan, else a dimension line, else guessed from the wall thickness (the page warns; that guess is often 5-10 % off). Fix it with the editor's Scale tool and a length you know.
     - **Check every door**: doors without a clear swing arc are missed, and a gap may be taken for a door. Also expected: some thin or single-line walls missing, rooms split in the wrong place (doors drawn as grey leaves are not recognised). Furniture outlines are no longer kept as walls, and an unlabelled corridor is called "Passage". Measured on the house-1 ground floor against the hand trace (`tools/audit_fidelity.py`): 13 of 24 walls within 15 cm with 10 extra pieces, 7 of 7 doors, 10 of 10 windows, 7 of 10 rooms, every column, stair, projection, tag, dimension and furniture symbol (the symbol rules were tuned on this plan, so expect less on others); a smaller or blurred copy does clearly worse.
     - **Everything drawn, not just walls**: auto-trace also reads stairs (flights with their walking direction), columns, box-window/sunshade projections, the tags (D1, W2, V1, B1), sill notes (`W4 S.L.40"`), dimension strings, the north arrow and the furniture symbols (beds, bedsides, wardrobes, sofas incl. L-shapes, coffee and dining tables, chairs, TV and pooja units, counters, hob, sink, fridge, western and Indian WCs, basins). Under the confidence line, **"Captured from your drawing / not found"** lists what it found and what it did not. In the 3D build, the furniture drawn in a room **replaces** the standard furniture for that room type (rooms with nothing drawn keep the standard set); stairs, columns and sunshades are built too. Unsure detections are listed but not drawn. Measured numbers and limits: `docs/auto-trace-fidelity.md`.
     - **From the command line, offline**: `python3 tools/plan2house.py PLAN.png --out DIR [--fast] [--px-per-m N | --known-dim X0,Y0,X1,Y1,METRES]` traces the image, writes `plan_src.json`, a colour-coded `overlay.png` and `captured.txt`, then builds the bundle with the worker's own steps. No AI service or cloud call: OpenCV rules and the bundled OCR model only. Without Blender's Python it stops cleanly after `plan.json` (exit 3) and prints the command to finish on the Mac. `tools/audit_fidelity.py DRAFT.json` measures a draft of `plan/floor-plan.png` against the hand trace.
     - Auto-trace replaces the current trace, so if you have already traced something the page asks first. If you save in the editor while it runs, your save wins and the auto-trace stops with a message. At most 10 auto-traces per project a day; not on a published version.
   - **By hand**: "Open the trace editor". Set the scale (two taps + the length), tap the corners of walls, doors and windows, name each room, Save. Back on the project page, "Quick 3D preview" turns the trace around; "Walk inside" puts you at eye height (drag to look, arrows to step).
5. **Details**: style (warm, cool, natural) and what each room is (bedroom, kitchen, ...; guessed from its name). Save details.
6. **Build my walkthrough**: the page checks the trace (scale, a wall, a room) and queues the build. **Watching a build**: the status line refreshes by itself (every 5 seconds while something is queued or running) and says in plain words what is happening:
   - "Waiting for your build machine (nothing is running yet; it starts when you run worker/start.sh)": queued; nothing happens until the admin's computer runs the worker.
   - "Building 42 % - step 6/8 baking the evening light - about 6 min left - updated 10 s ago", with a progress bar: the worker's own numbers, sent with its heartbeat.
   - "The build machine stopped answering (last heard 4 min ago) ...": nothing heard for more than 3 minutes while running (the computer slept, was closed or lost the internet). Start it again; the build goes back to the queue by itself 3 hours after it started.
   - "Ready" (open the walkthrough), "Built; waiting for an admin to check it" (with `APPROVAL_REQUIRED=1`) or "Failed: <reason>". `/admin` shows the same line for every job and refreshes itself while one is queued or running.
7. **Share** (section "5. Share" on the project page). Choose how the walkthrough link works:
   - **Private link** (the default, also for every project made before this option): only people who sign in and were invited (and you) can open it. Anyone else is sent to the login page.
   - **Open link**: anyone who has the link can view it, with no sign-in and no invite. The page warns: "Anyone with this link can see inside your home. Switch to Private to stop sharing."
   - **Link with username and password**: the link first asks for a username and password that you set for this house (no account needed). Choose the username (default `guest`) and type a password (8+) or leave it empty to get one like `kq7m-3xvt-9hpw`; it is shown **once** (only a hash is stored). "Copy credentials message" copies the link, the username and that password. Five wrong tries from one network address lock that house's form for 15 minutes. A visitor stays unlocked for 14 days in that browser, for this house only. **Set a new password** (or switch to Private or Open) and everyone who opened it with the old one is locked out on their next request.
   - Once a version is Ready the full link shows (like `https://YOUR-APP.vercel.app/h/my-home-k3x9`) with a **Copy link** button ("Copied" when done; if the phone does not allow copying, the link is selected so you can press and hold it). Before the first build it says "Not built yet". "Open the walkthrough" in step 4 opens it too.
   - **Switching back to Private stops the link at once**: the next time an outside visitor loads the page or a file they are refused, and their browser was told not to keep any of it. (A download already in progress finishes.)
   - Open-link visitors can walk, tour, measure and rearrange, but their rearranging stays in their own browser; nothing is saved to your project. They cannot see your other projects, the project page, the trace editor or anything else.
   - **Invite specific people (optional)**: invite by username (they need an account: the admin makes it in `/admin`, or they sign up when sign-up is on). This only matters for a Private link; with an Open link nobody needs an invite. Invited people can walk around and rearrange (saved to their account), not edit. Invites stay when you switch modes.
   - The link name ends in 4 random characters, which makes it hard to guess but not impossible: treat an Open link like a house key and switch to Private when you are done sharing.

   To change the plan later, "start version 2" on the project page and build again. The link stays the same and shows the newest live version.
8. **Storage and deleting** (section "6. Storage and deleting" on the project page; owner or admin):
   - **Stored for this project: 12.4 MB** counts every file kept for it (built versions, plan images, the photo). `/projects` shows it per project and for all your projects; `/admin` per house and for the whole site.
   - **Delete old builds** keeps only the live version (and the version you are working on, or one being built) and deletes the files of every older build, after a confirmation. Older versions cannot be switched back to afterwards. Traces and plan images stay.
   - **Delete this project**: type the project's name to unlock the button. It deletes the project, its plan, trace, every build, the walkthrough link and all its stored files, for good. A build or auto-trace in progress is cancelled: the worker hears "project deleted" on its next heartbeat (within a minute), stops and deletes its local copy. The audit log keeps a line of what was deleted.

Owner (admin) steps:
- `/admin` lists the last 50 build and auto-trace jobs (auto-traces are marked; they never publish anything). With `APPROVAL_REQUIRED=1`, finished builds wait in REVIEW: press "Approve" to make them live. A failed build has "Retry".
- Run a worker on your own computer (Blender, the repo and its `.venv`/`.venv-bpy`): set `WORKER_TOKEN` (16+ random characters, e.g. `openssl rand -hex 24`) in Vercel env vars **and** in `worker/.env` with `WALK_API` (the site URL), then `worker/start.sh` (see `worker/README.md`). The worker asks `POST /api/worker/jobs/claim` for work with `Authorization: Bearer <WORKER_TOKEN>`, uploads the bundle and reports done or failed. A job a worker claimed but did not finish in 3 hours goes back in the queue (it fails after 3 claims).
- Env vars (names in `apps/web/.env.example`): `WORKER_TOKEN` (unset = worker API closed), `APPROVAL_REQUIRED` (`1` = review before going live), `ALLOW_SIGNUP` (`1` = public sign-up; default off), `MAX_PROJECTS_TOTAL` and `MAX_STORAGE_MB` (free-tier guard; unset = no cap: when reached, creating a project, uploading an image or queueing a build is refused with a message that says what to delete).
- Free space on the build computer: `worker/start.sh --clean` lists `worker/jobs`, `worker/outbox`, `worker/logs` and `worker/.timings.json` with their sizes and asks y/N (`--dry-run` only lists, `--yes` does not ask). It never touches `worker/.env` or anything outside `worker/`.

### 8. Check list for the owner

- [ ] Open https://walkthrough-3d.vercel.app on the phone: walk, ▶ tour, ✥ rearrange (drag a chair, try a doorway: it must go red and slide back).
- [ ] Create Neon and Blob, set the env vars (section 4), deploy `apps/web`, run migrate, seed and upload.
- [ ] Sign in as admin, create a user, give access, sign in as that user on the phone.
- [ ] Set `signedOff` in `data/intake.json` before any Blender work.

## Status

### Complete
- **Plan trace.** Walls, doors, windows, rooms, stair and verandah in `data/plan.json`, in metres. Scale from the written 32'3" x 35'3". `docs/overlay.png` shows the trace on the drawing: 95.9% of the traced wall outline lies within 3 px of the plan's lines.
- **Layout and style.** One warm-modern palette, about 100 furniture pieces, placed from room templates (`tools/furnish.py`) with a few hand overrides, and a three-layer lighting plan for all ten spaces (`tools/design_src.py`).
- **Path check.** Every room is reachable on foot with at least 0.68 m clear width (`tools/check_paths.py`), and `tools/audit_nav.mjs` confirms with the viewer's own collision code that every room, door, the stair foot and the verandah steps are reachable.
- **Collision audit.** `tools/audit_collision.py PLAN.json [--png X.png]` checks any plan.json (house 1 or a new house) against `docs/collision-contract.md`: exact wall seams, openings, door widths and reachability, plus about a million frames of the viewer's own `nav.js` (pushes against every solid, random walkers, spawns, path grid, doors). `tools/gen_layouts.py SEED` makes random valid traces; `tools/test_generic_robust.py` builds and audits them and feeds broken traces to `build_plan.py`, which refuses them with exit 2 and writes nothing.
- **Blender build.** Shell, stair, doors, windows, furniture, materials and procedural textures, all generated by scripts in `blender/`. No downloaded models or textures.
- **Sun direction by measurement.** `blender/lighting.py` ray-tests candidate sun positions through every opening and picks the one that lights the most rooms.
- **Light bake pipeline.** Cycles bake of direct and indirect light into lightmaps, denoised with OpenImageDenoise (`blender/bake.py`, `blender/denoise.py`).
- **Viewer.** First-person camera at 1.6 m, drag to look, tap the floor to walk, pinch to zoom, WASD on desktop, wall and furniture collision with sliding, stair as a ramp, room label, minimap with a "you are here" dot, jump to room, day/evening toggle, three finish styles, share link, a two-tap measure tool and a Tour button: a 30 s camera path from the main door through every room (`viewer/`, `viewer/src/tour.js`).
- **Asset packing.** Draco-compressed glTF and KTX2 textures (`tools/pack_assets.mjs`). Current payload is 14.5 MB against a 30 MB budget (five lightmap groups, day and evening).
- **Automated checks.** Headless phone-width test of collision, doors, stairs and routes (`tools/test_viewer.mjs`).
- **Critic rounds 1-6.** Fresh reviewers, one per room, until all ten rooms said yes, then a whole-home pass (yes). Every claim was checked against `data/plan.json` before acting; verdicts and fixes are in `docs/critic-log.md`.
- **Final light bakes.** Day and evening lightmaps baked on the frozen geometry; the day/evening toggle switches between them.
- **Contact sheet.** `renders/contact-sheet.png`, one final render per room.
- **Deployed** on Vercel at https://walkthrough-3d.vercel.app. The 390 px test (`node tools/test_viewer.mjs https://walkthrough-3d.vercel.app/`) passes all 23 checks against the live site, including the outside, basement and orbit-view checks.
- **Docs.** `docs/assumptions.md`, `docs/human-check.md`, `docs/critic-log.md`.
- **Click-to-trace editor (M3).** `apps/web` page `/admin/trace/<houseId>` (admins only): plan image as background, scale from two taps and a typed length (`9.83`, `983 cm` or `32'3"`), wall corners snapped to traced edges, to OpenCV-detected plan lines (`tools/scan_lines.py`, uploaded as JSON) and to a 5 cm grid, doors and windows on walls, beams, named rooms, a three.js dollhouse preview for the owner's sign-off, export to `plan_src.json` (`schemas/plan_src.schema.json`). `tools/build_plan.py --src` reads it instead of `tools/plan_src.py`; `tools/diff_plan.py` compares plans (5 cm), `tools/check_overlay.py` scores a trace on the drawing (95.9% today, gate 95% in `check_rules.py`).

### Phase 2 (basement, exterior, site, trees)
- **Fridge** moved so its doors face the kitchen, built in with a side panel and loft.
- **Basement** traced from `plan/basement-plan.png` into `data/plan.json` and built: hall with six columns and drop beams, rainwater tank under a flush cover, a parked car, 16-riser stair up to the house's north door (D2), 3.36 m vehicle opening and 5.6% ramp to the road.
- **Exterior** after the reference render: roof parapets, terrace over the verandah with glass balustrade, water tank on the stair head, a plain stairwell block north of the house (the basement stair arrives at the living room's north door; no room or stair on the terrace), stone pier, timber-clad columns, brown window frames.
- **Site:** road at the drawn level (2.1 m below the plot) with a kerb, retaining wall with the gate opening, paved plot, lawn, pots, planter, flower bed, a car, and procedural trees (broadleaf, cypress, palm) with a treeline. A deeper blue sky with clouds.
- **Viewer:** walk down the verandah steps to the forecourt, through the north door down to the basement, out up the ramp to the road; an Outside orbit view (house button) with the minimap and room chips following the level.
- **Checks:** `tools/audit_nav.mjs` walks seven routes across both levels, `tools/test_viewer.mjs` at 390 px covers outside, basement, the car, door D2 and the orbit view, `tools/check_coplanar.py` and `tools/check_basement.py` gate the geometry.
- **Open for the owner:** the exterior (chunk 4) and site (chunk 5) critic rounds said "no" on tone, trim and style only; see `docs/critic-log.md` and `docs/human-check.md`.

### Remaining
Chunks 4 and 5 (exterior and site) are built but unticked: their critic rounds said no on style only. See `docs/remaining-work.md`, `docs/critic-log.md` and the known limits in `docs/human-check.md`.

## Run the viewer locally

Needs Node 18 or newer.

```bash
cd viewer
npm install
npm run dev
```

Open http://localhost:5199. The packed assets in `viewer/public/house/` are in the repo
(`.ktx2` files through Git LFS, so run `git lfs pull` after cloning).

Controls: drag to look, tap or click the floor to walk, pinch or scroll to zoom, WASD or arrow
keys on desktop. Buttons on the right: day/evening, finishes, measure, outside view, tour (any tap or key stops it), share.

## Rebuild everything from the plan

Needs Python 3.11 with `uv`, and Node.

```bash
# one-time setup
python3 -m venv .venv && .venv/bin/pip install pillow numpy scipy opencv-python-headless
uv venv --python 3.11 .venv-bpy && uv pip install --python .venv-bpy/bin/python bpy numpy
(cd tools && npm install)
(cd viewer && npm install)

# 1. plan trace -> data/plan.json + docs/overlay.png, then the path check
.venv/bin/python tools/build_plan.py
.venv/bin/python tools/check_paths.py

# 2. textures, scene, sun study
.venv-bpy/bin/python blender/textures.py
.venv-bpy/bin/python blender/build_scene.py
.venv-bpy/bin/python blender/lighting.py

# 3. room renders (optional, used by the critics)
.venv-bpy/bin/python blender/render_rooms.py --samples 64 --size 1080x720

# 4. lightmap UVs + glTF export, then the bakes (about 10 minutes per mode on an M2)
.venv-bpy/bin/python blender/bake.py unwrap
.venv-bpy/bin/python blender/bake.py bake day
.venv-bpy/bin/python blender/bake.py bake evening

# 5. pack for the viewer
node tools/pack_assets.mjs

# 6. test at phone width (viewer must be running)
node tools/test_viewer.mjs http://localhost:5199/
```

Blender runs as the `bpy` Python module (5.0), so no Blender app install is needed.

## Folders

| Folder | Contents |
|---|---|
| `plan/` | input floor plan and exterior reference |
| `data/` | `plan.json`: walls, openings, rooms, stairs, furniture boxes, lights, jump points; `plan_src.json`: the trace as JSON |
| `tools/` | plan tracing, path check, asset packing, viewer test, critic packaging |
| `blender/` | Blender Python: shell, furniture, materials, textures, lighting, bake, renders |
| `viewer/` | three.js app (this is what gets deployed) |
| `renders/` | critic inputs per round; contact sheet when finished |
| `docs/` | overlay, assumptions, critic log, human-check |

## Trace a plan in the editor (M3)

```bash
.venv/bin/python tools/scan_lines.py plan/floor-plan.png lines.json     # snap lines, upload with the image
# /admin -> house -> "Trace plan": upload image + lines, Scale, Wall, Door, Window, Beam, Room, Save, Export
.venv/bin/python tools/build_plan.py --src plan_src.json --base data/plan_src.json --out /tmp/plan.json --no-overlay
.venv/bin/python tools/diff_plan.py /tmp/plan.json data/plan.json         # walls, doors, windows within 5 cm
.venv/bin/python tools/check_overlay.py plan_src.json --base data/plan_src.json   # >= 95% on the drawing
```
`--base` keeps what the editor does not trace (stairs, verandah, basement, site, slabs). Without it, a new house builds
with `--geometry-only` (no furniture, lights or views). `data/plan_src.json` is `tools/plan_src.py` as JSON
(`tools/plan_src_to_json.py`; `--check` in CI); building from it gives a byte-identical `data/plan.json`.

## Where to change things

- Wall, door or window positions: `tools/plan_src.py` (pixel coordinates on the plan image), then `tools/plan_src_to_json.py`.
- Furniture: the room templates in `tools/furnish.py`; which template runs where, and the exceptions by item id, in `tools/design_src.py`. Lights and finishes: `tools/design_src.py`.
- How a piece of furniture looks: its generator in `blender/furniture.py`.
- Colours and materials: `blender/materials.py`.

After any change, rerun from step 1.
