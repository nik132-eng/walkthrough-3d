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
- `tools/auto_trace.py` (plan image -> draft plan_src.json): written for this repo, no code copied. OCR through the pip
  package `rapidocr-onnxruntime==1.2.3` (Apache-2.0; its bundled PP-OCRv3 ONNX models come from PaddleOCR, Apache-2.0),
  which pulls `onnxruntime` (MIT), `pyclipper` (MIT), `shapely` (BSD-3-Clause), `pyyaml` (MIT), `six` (MIT). Optional: without it
  the tracer still runs (generic room names, scale from the wall thickness). Not shipped to the viewer.
- `tools/plan_input.py` (PDF and DXF plans -> an image for auto_trace): written for this repo, no code copied. PDF pages are
  rendered by the pip package `pypdfium2` (Apache-2.0 or BSD-3-Clause; it bundles PDFium, BSD-3-Clause), DXF files are
  read by `ezdxf` (MIT). Build-machine dependencies only, not shipped to the viewer.
