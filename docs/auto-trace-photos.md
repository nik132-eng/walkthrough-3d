# Auto-trace from phone photos: measured

`tools/auto_trace.py` straightens a phone photo of a plan before tracing it (`tools/plan_photo.py`). This page is what that
does and does not do, measured on synthetic photos; the tables come from `tools/test_auto_trace_photo.py --all --md`
(numbers below are from 2026-12-08, OpenCV 5.1.0, rapidocr-onnxruntime 1.2.3, 4 CPU). **Not every photo works**, and
no real phone photo has been measured yet (see "Not verified").

## What the photo path does
A clean scan or CAD export (background white and neutral almost everywhere) skips all of it: those drafts are byte-identical
to before. Anything else is treated as a photo:
1. **Page**: the largest bright, unsaturated 4-sided outline that does not touch the frame. Refused when it touches the
   frame edge (the plan lines are used instead).
2. **Perspective**: straight segments (OpenCV LSD) inside the page split into the plan's two line families; a RANSAC
   vanishing point per family; focal length from the two being perpendicular, else 0.75 x the long side (a 26 mm-equivalent
   phone lens; the synthetic camera uses 0.8, so the assumption is tested slightly wrong). Metric rectification, then the
   page edges as a fallback, then nothing.
3. **Resolution**: the page is resampled to a 1400..2400 px long side (small photos are upscaled).
4. **Light**: each colour channel divided by its own background (a closing, so shadow edges stay in place): shading,
   soft shadows and a colour cast go in one step; outside the page becomes white.
5. **Orientation**: OCR's text detector (wide vs tall text boxes) and its 0/180 classifier turn the page upright (0, 90,
   180, 270 degrees). **Fine deskew**: the angle within +-1 degree that makes the ink's row/column projections sharpest.
6. **Colour-independent walls**: when the ink has no usable colour (under 2 % of it clearly coloured, e.g. a black-and-white
   copy), walls come from the darkest ink only and light-grey ink stands in for the orange door leaves. With colour, the
   old colour cues are used as before.
7. **Scale**: as before (written room sizes, a dimension line, a single room size, the wall thickness); the report adds
   `scale.confidence` high / medium / low. A known length can be given instead: `trace(..., known_dim={"a": [x, y],
   "b": [x, y], "m": metres})` in input-photo pixels (CLI `--known-dim X0,Y0,X1,Y1,M`), or `px_per_m` in working pixels.
8. **Confidence** (`report.confidence`): score 0..1, level (usable draft >= 0.75, review carefully, needs manual < 0.55),
   `needs_manual`, reasons. Made from what the tracer can check itself: number of wall pieces, wall ends that meet
   nothing, room names read, scale source, whether the written room sizes match the rooms found at that scale, and the
   photo's resolution/perspective. A low-trust scale or written sizes that disagree with the rooms cap it at 0.5.

The draft's pixels are those of the straightened working image (`report.photo.H` maps photo pixels to it).

## Measured: recovery against the clean-scan auto-trace
Each photo is made from `plan/floor-plan.png` (or `b_*`: `plan/basement-plan.png`) printed on a page, photographed by a
pinhole camera on a table, then degraded. The draft is mapped back to plan pixels through the tracer's own homography and
the known truth, and compared with `auto_trace.compare()` against the auto-trace of the clean scan: matched within 15 cm /
what the clean scan finds (27 walls, 9 rooms, 8 doors, 10 windows on the ground floor; 4 walls, 2 rooms in the basement).
Scale error is against the clean scan's scale.

| variant | what | walls | rooms | doors | windows | scale (source, error vs clean) | confidence | needs_manual | s |
|---|---|---|---|---|---|---|---|---|---|
| flat | page flat on a wooden table, even light | 19/27 (70%) | 5/9 (56%) | 7/8 (88%) | 10/10 (100%) | room sizes, -0.5 % | 0.92 | no | 2.2 |
| tilt15 | camera tilted 15 deg | 19/27 (70%) | 5/9 (56%) | 4/8 (50%) | 10/10 (100%) | room sizes, -0.3 % | 0.85 | no | 2.6 |
| tilt25 | tilted 25 deg (pure pitch) | 17/27 (63%) | 3/9 (33%) | 4/8 (50%) | 10/10 (100%) | room sizes, -1.2 % | 0.83 | no | 2.6 |
| tilt25_oblique | tilted 18 + 17 deg (about 25 deg oblique) | 18/27 (67%) | 2/9 (22%) | 4/8 (50%) | 10/10 (100%) | dimension line, -0.4 % | 0.85 | no | 2.4 |
| rot8 | page turned 8 deg | 20/27 (74%) | 5/9 (56%) | 5/8 (62%) | 10/10 (100%) | room sizes, -0.6 % | 0.85 | no | 1.9 |
| rot90 | phone held sideways (90 deg) | 22/27 (81%) | 8/9 (89%) | 5/8 (62%) | 10/10 (100%) | room sizes, -0.1 % | 0.83 | no | 2.2 |
| rot180 | page upside down (180 deg) | 21/27 (78%) | 6/9 (67%) | 5/8 (62%) | 10/10 (100%) | room sizes, -0.4 % | 0.86 | no | 2.4 |
| gradient | light falling off to 45 % across the page | 25/27 (93%) | 8/9 (89%) | 6/8 (75%) | 10/10 (100%) | room sizes, -0.4 % | 0.83 | no | 2.4 |
| shadow | soft hand/phone shadow (50 % darker) on a corner | 23/27 (85%) | 8/9 (89%) | 6/8 (75%) | 10/10 (100%) | room sizes, -0.4 % | 0.84 | no | 2.3 |
| warm | warm (tungsten) colour cast | 20/27 (74%) | 7/9 (78%) | 5/8 (62%) | 7/10 (70%) | room sizes, -0.4 % | 0.85 | no | 2.4 |
| grey | black-and-white photocopy (no colour cues) | 18/27 (67%) | 7/9 (78%) | 8/8 (100%) | 0/10 (0%) | room sizes, -0.2 % | 0.87 | no | 2.4 |
| blur | out of focus / shake (Gaussian 1.6 px) | 15/27 (56%) | 2/9 (22%) | 4/8 (50%) | 10/10 (100%) | dimension line, -0.6 % | 0.5 | yes | 3.4 |
| noise_jpeg | sensor noise + JPEG quality 55 | 15/27 (56%) | 3/9 (33%) | 5/8 (62%) | 10/10 (100%) | room sizes, -0.2 % | 0.5 | yes | 2.3 |
| low1600 | photo 1600 px long | 19/27 (70%) | 4/9 (44%) | 6/8 (75%) | 10/10 (100%) | room sizes, -0.3 % | 0.84 | no | 1.6 |
| low1000 | photo 1000 px long | 18/27 (67%) | 6/9 (67%) | 6/8 (75%) | 10/10 (100%) | room sizes, -1.6 % | 0.85 | no | 1.6 |
| low800 | photo 800 px long | 16/27 (59%) | 3/9 (33%) | 4/8 (50%) | 9/10 (90%) | room size, -1.9 % | 0.5 | yes | 1.6 |
| typical | typical phone photo: 13 deg tilt, 3 deg turn, uneven warm light, slight blur, JPEG 75 | 13/27 (48%) | 2/9 (22%) | 4/8 (50%) | 10/10 (100%) | room size, -27.9 % | 0.5 | yes | 2.2 |
| hard | hard: 24 deg, shadow, gradient, blur, noise, 1400 px | 10/27 (37%) | 2/9 (22%) | 4/8 (50%) | 8/10 (80%) | wall thickness, +24.3 % | 0.5 | yes | 1.5 |
| dark_table | page on a dark desk | 19/27 (70%) | 8/9 (89%) | 8/8 (100%) | 10/10 (100%) | room sizes, -0.2 % | 0.84 | no | 2.4 |
| cutoff_page | page edge cut off by the frame (the drawing itself still in frame) | 18/27 (67%) | 8/9 (89%) | 6/8 (75%) | 10/10 (100%) | room sizes, -0.4 % | 0.81 | no | 2.5 |
| cutoff_plan | a fifth of the drawing outside the frame | 5/27 (19%) | 1/9 (11%) | 0/8 (0%) | 7/10 (70%) | wall thickness, +72.7 % | 0.5 | yes | 2.1 |
| b_flat | basement, nearly flat | 3/4 (75%) | 1/2 (50%) | 0/0 (nan%) | 0/0 (nan%) | dimension line, -0.2 % | 0.64 | no | 2.0 |
| b_typical | basement, typical phone photo | 3/4 (75%) | 0/2 (0%) | 0/0 (nan%) | 0/0 (nan%) | wall thickness, +20.7 % | 0.5 | yes | 1.9 |
| b_rot90 | basement, sideways (-90 deg) | 3/4 (75%) | 1/2 (50%) | 0/0 (nan%) | 0/0 (nan%) | wall thickness, +14.7 % | 0.5 | yes | 1.7 |

## Measured: the same drafts against the hand trace (ground floor)
For comparison, the clean scan scores walls 10/13/14 of 24, doors 6/7/1, windows 8/10/0, rooms 6 of 10, scale -0.5 %
(`tools/test_auto_trace.py`). Columns: matched within 5 cm / within 15 cm / unmatched extra pieces.

| variant | walls 5 cm / 15 cm / FP | doors | windows | rooms 15 cm | scale error |
|---|---|---|---|---|---|
| flat | 8/11/20 of 24 | 5/6/6 of 7 | 8/10/0 of 10 | 4 of 10 | -1.0 % |
| tilt15 | 8/11/19 of 24 | 4/5/4 of 7 | 8/10/0 of 10 | 3 of 10 | -0.7 % |
| tilt25 | 9/11/18 of 24 | 4/5/3 of 7 | 8/10/1 of 10 | 2 of 10 | -1.7 % |
| tilt25_oblique | 9/11/17 of 24 | 4/4/4 of 7 | 9/10/0 of 10 | 1 of 10 | -0.9 % |
| rot8 | 7/9/17 of 24 | 5/5/2 of 7 | 8/10/0 of 10 | 4 of 10 | -1.1 % |
| rot90 | 7/9/26 of 24 | 4/6/3 of 7 | 8/10/2 of 10 | 5 of 10 | -0.6 % |
| rot180 | 8/10/19 of 24 | 5/5/2 of 7 | 8/10/0 of 10 | 4 of 10 | -0.8 % |
| gradient | 9/12/21 of 24 | 5/6/4 of 7 | 8/10/1 of 10 | 5 of 10 | -0.8 % |
| shadow | 8/10/19 of 24 | 5/6/4 of 7 | 8/10/0 of 10 | 5 of 10 | -0.8 % |
| warm | 7/9/20 of 24 | 5/6/3 of 7 | 3/6/6 of 10 | 5 of 10 | -0.9 % |
| grey | 9/12/18 of 24 | 6/7/6 of 7 | 0/0/0 of 10 | 5 of 10 | -0.7 % |
| blur | 3/10/18 of 24 | 0/4/6 of 7 | 7/10/0 of 10 | 2 of 10 | -1.0 % |
| noise_jpeg | 7/9/28 of 24 | 4/4/5 of 7 | 7/10/0 of 10 | 2 of 10 | -0.7 % |
| low1600 | 7/9/27 of 24 | 5/6/4 of 7 | 8/10/2 of 10 | 4 of 10 | -0.7 % |
| low1000 | 7/11/20 of 24 | 3/6/5 of 7 | 8/10/0 of 10 | 4 of 10 | -2.0 % |
| low800 | 3/11/21 of 24 | 0/4/7 of 7 | 5/9/4 of 10 | 3 of 10 | -2.3 % |
| typical | 6/9/22 of 24 | 3/4/8 of 7 | 3/10/0 of 10 | 0 of 10 | -28.2 % |
| hard | 2/7/26 of 24 | 1/4/8 of 7 | 6/8/2 of 10 | 2 of 10 | +23.8 % |
| dark_table | 8/11/16 of 24 | 6/7/4 of 7 | 8/10/0 of 10 | 5 of 10 | -0.6 % |
| cutoff_page | 7/10/17 of 24 | 5/6/3 of 7 | 8/10/0 of 10 | 5 of 10 | -0.8 % |
| cutoff_plan | 1/3/26 of 24 | 0/0/12 of 7 | 4/7/1 of 10 | 0 of 10 | +71.9 % |

## What this shows (limits)
- **Works about as well as the clean scan** (60-90 % of its walls, OCR scale within 2 %): flat or tilted up to 25 deg
  (pure pitch or oblique), turned by a few degrees, 90 or 180 deg, uneven light, a soft shadow, a warm cast, a dark desk,
  1000-1600 px photos, and a page edge outside the frame as long as the drawing is inside.
- **Black-and-white copy**: walls and doors as good as colour (doors 8/8 via the grey fallback), but **no windows**
  (they are found only from blue glazing).
- **Blur and noise hurt most**: Gaussian 1.6 px or noise + JPEG 55 keep about 56 % of the walls and a quarter to a third
  of the rooms; both are flagged needs_manual (the written sizes no longer match the rooms).
- **The "typical" combination** (13 deg tilt, 3 deg turn, uneven warm light, slight blur, JPEG 75) keeps 48 % of the walls
  and 2 of 9 rooms, and its scale is **28 % wrong** (only one room size matched, and it matched the wrong room shape).
  It is flagged needs_manual; one known length (`known_dim`) brings the scale to +0.0 % (tested), the geometry stays a
  rough draft.
- **Hard photos** (24 deg, shadow + gradient + blur + noise at 1400 px): 37 % of the walls, scale from the wall thickness
  +24 %; flagged.
- **Plan partly outside the frame**: 19 % of the walls, scale +73 %; flagged (only because the scale is low-trust).
- **800 px photos**: 59 % of the walls, scale from a single room (-1.9 %), flagged.
- Extra pieces (false walls) go up on photos: 16-28 per draft against 14 on the clean scan.
- **The confidence score flags bad drafts, it does not certify good ones.** Every variant here under 40 % wall recovery
  (and every one with a scale off by more than 3 %) is flagged. But it cannot see geometry that is consistently shifted:
  in a trial with heavy sharpening (not shipped), a draft with 4 % wall recovery scored 0.85. And "usable draft" on the
  clean scan still means 13 of 24 walls within 15 cm of the hand trace.

## Not verified
- No real phone photo: these are synthetic (pinhole camera, Gaussian blur and noise, JPEG). Real lenses add distortion
  (barrel), real paper curls and folds (not modelled: a curled page is not a plane), glare and motion blur are directional.
- The web editor shows the uploaded photo under the draft, but the draft is drawn on the straightened copy, so it does
  **not** sit on the photo in the editor. The worker says so in the warnings. Storing the straightened image as the trace
  image needs a worker upload route (not built; see STATE.md).
- Only two plans of one CAD family were measured.
