# Third-party notices

Code copied or adapted from other projects is listed here with its licence (AGENTS.md rule 7: MIT/Apache only, never GPL
or CC BY-NC weights). Ordinary package dependencies are covered by their own licence files in `node_modules` / site-packages.

| What | From | Licence | Where used |
|---|---|---|---|
| (none copied so far) | | | |

Notes:
- M3 trace editor (`apps/web/src/app/(tool)/admin/trace/`, `apps/web/src/lib/trace/model.ts`): written for this repo. No code
  was copied from house-planner, blueprint3d-modern, react-planner or other projects in research/04.
- Dependencies used by M3 (not copied): three 0.170.0 (MIT, already used by `viewer/`; added to `apps/web` for the admin
  preview, loaded only on `/admin/trace/*`), OpenCV via `opencv-python-headless` (Apache-2.0, a tools/ dependency, not shipped).
