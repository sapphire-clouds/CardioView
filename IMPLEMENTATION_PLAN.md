# CardioView — Implementation Plan

Working branch: `feature/cardioview-upgrade` (branched from `main` at `3a33c04`). See PROJECT_AUDIT.md for the findings this plan addresses.

## Status

| Phase | Scope | Status |
|-------|-------|--------|
| 0 | Commit pre-existing refactor separately; `.gitignore` / `.gitattributes` | **Done** — `3a33c04` (on `main`), `5630250` |
| 1 | Audit and plan | **Done** — this file and PROJECT_AUDIT.md |
| 2 | React + TypeScript migration | Not started — **blocked: needs npm** |
| 3 | High-bit-depth pixel pipeline + client-side W/L | Not started — **blocked: needs pydicom to test** |
| 4 | Per-frame binary loading, lazy loading, cache, benchmarks | Not started — blocked (same) |
| 5 | Distance / angle / ROI tools | Not started |
| 6 | De-identification export | Not started — blocked (same) |
| 7 | Backend + frontend tests, GitHub Actions | Not started |
| 8 | Docker | Not started |
| 9 | README rewrite, screenshots, final verification | Not started |

### Why work stopped after Phase 1

The session that produced Phases 0–1 had **no network access**: `pip install`, `npm install` and `git push` were all refused, and GitHub was not linked. Every later phase needs to run code (pytest against pydicom, Vite/Vitest) before committing, and the project rules forbid committing untested code or inventing benchmarks. Nothing in Phases 2+ has been written.

**Branch not yet pushed.** `feature/cardioview-upgrade` and the refactor commit on `main` exist only locally.

## How to continue

1. Make sure the environment can install packages (PyPI + npm registry) and push to GitHub.
2. `git checkout feature/cardioview-upgrade`
3. Backend env (Linux/macOS: `python3 -m venv .venv && . .venv/bin/activate`; Windows: `py -m venv .venv && .venv\Scripts\activate`), then `pip install -r requirements.txt pytest`.
4. Start Phase 4's **baseline benchmark first** (against the current code, before changing the pipeline), then Phase 2.
5. Push: `git push -u origin feature/cardioview-upgrade` (and `git push origin main` for the refactor commit, or merge it via the PR).

## Key technical decisions (proposed)

### Frontend (Phase 2)
- New `frontend/` folder: Vite + React + TypeScript, CSS Modules. The existing CSS variables, dark/light theme and layout are ported, not redesigned.
- Production build goes to `frontend/dist`; Flask serves it at `/`. During development Vite proxies `/api` to Flask. The legacy `static/index.html` is kept until the React app reaches feature parity, then removed in its own commit.
- State: React state + context + custom hooks (`useStudy`, `useFrameCache`, `useViewport`, `useWindowLevel`, `usePlayback`). No Redux.
- `services/api.ts` owns all HTTP; components never call `fetch` directly.

### Pixel pipeline (Phase 3)
- Server sends **stored pixel values** for one frame as raw little-endian binary (`application/octet-stream`; `Int16`/`Uint16`/`Uint8`/`Float32`, matching BitsAllocated + PixelRepresentation, with BitsStored masking/sign-extension done by pydicom). Shape, dtype, slope/intercept, photometric interpretation and window presets come from the metadata endpoint.
- Browser applies, in order: modality LUT (slope/intercept → float), VOI (DICOM PS3.3 C.11.2.1.2 linear; LINEAR_EXACT and SIGMOID if `VOILUTFunction` says so), MONOCHROME1 inversion, then a user brightness/contrast layer expressed as WC/WW offsets (so brightness/contrast stay real window/level, not CSS filters).
- Rendering: Canvas 2D `ImageData` filled from a lookup table built for the current window. For a 512×512 frame this is a ~262k-element loop; WebGL is adopted only if Phase 4 measurements show Canvas can't keep interactive W/L dragging smooth.
- RGB/YBR data is sent as 8-bit RGB and W/L disabled for it (documented).
- Values are labelled **HU** only when Modality is CT and RescaleType is HU or absent with slope/intercept present; otherwise "pixel value" / "modality value".
- Reference tests: synthetic datasets with known stored values (signed, unsigned, 12-in-16 bit, slope≠1, MONOCHROME1, multi-frame) and hand-computed expected display values, shared as JSON fixtures between pytest and Vitest so both sides check the same numbers.
- Compressed transfer syntaxes are decoded on the server by pydicom + pylibjpeg plugins; the browser always receives decoded data. Lossy sources are flagged in the UI.

### Frame loading (Phase 4)
- `POST /api/studies` — upload one or many files; server stores them in a per-study temporary directory, parses headers only (`stop_before_pixels`), groups by SeriesInstanceUID, sorts by ImagePositionPatient/InstanceNumber, returns study metadata + frame index (no pixels).
- `GET /api/studies/<id>/frames/<n>` — one frame, raw binary, `Cache-Control: private, max-age`, ETag.
- `GET /api/studies/<id>/frames/<n>/thumbnail` — small 8-bit PNG for the filmstrip.
- `DELETE /api/studies/<id>` — called on new upload and `pagehide`; plus server-side TTL cleanup (default 15 min) so uploads are not retained.
- Client: LRU frame cache bounded by bytes (default ~256 MB), loads current frame first, then neighbours outward, bounded concurrency (4), AbortController for frames scrolled away from.
- Range requests and streaming are not planned: one frame per request already bounds payloads, and HTTP/1.1 keep-alive handles the request count. Revisit only if measurements say otherwise.
- Benchmarks: a script generates a synthetic CT-like series (e.g. 200 × 512×512 16-bit, plus one 100-frame multi-frame file), then measures old vs new: upload-to-first-frame time, total series time, response sizes, server peak RSS. Results recorded in `docs/benchmarks.md` with machine details.

### Measurement tools (Phase 5)
- Single `viewport` transform (image ↔ screen) used by rendering and all tools; pure functions with unit tests.
- Distance (mm via PixelSpacing, falling back to ImagerPixelSpacing with a label, or pixels if neither), angle (3-point), rectangle ROI with mean / min / max / SD / pixel count computed on modality values from the typed array.
- Measurements stored per frame in image coordinates, cleared individually or all at once.

### De-identification (Phase 6)
- Server-side, based on the DICOM PS3.15 Annex E Basic Application Level Confidentiality Profile, applied recursively through sequences with pydicom's `Dataset.walk`; remove private tags (`remove_private_tags`); replace UIDs consistently within a study; add `PatientIdentityRemoved=YES` and `DeidentificationMethod`.
- Before writing it, evaluate the maintained `deid` package (pydicom org) against implementing the Annex E action table directly; pick whichever can be tested more thoroughly with fewer dependencies.
- Burned-in annotations: not removed; flag `BurnedInAnnotation=YES` / ultrasound / secondary capture in the UI with a clear warning. Never labelled "anonymized".

### Testing / CI / Docker (Phases 7–8)
- pytest with synthetic DICOM built in fixtures (no real patient data committed; `*.dcm` is gitignored).
- Vitest + React Testing Library for components, hooks, W/L maths, viewport transforms, measurements.
- GitHub Actions: backend (install, ruff, pytest) and frontend (npm ci, tsc --noEmit, eslint, vitest, vite build) jobs.
- Multi-stage Dockerfile (Node build → Python slim runtime with waitress), `.dockerignore`, optional `docker-compose.yml`.

## Commit plan (adapted)

1. ✅ `refactor: split backend into dicom_parser and image_utils modules` (pre-existing work, on `main`)
2. ✅ `chore: add gitignore and gitattributes`
3. ✅ `docs: add project audit and implementation plan`
4. `test: add backend test harness and synthetic DICOM fixtures`
5. `perf: add reproducible benchmark and record baseline`
6. `feat: scaffold React + TypeScript frontend with Vite`
7. `feat: port viewer, tag browser and series player to React`
8. `feat: serve raw high-bit-depth frame data`
9. `feat: implement client-side modality and VOI window/level`
10. `feat: add study session, per-frame endpoints and lazy loading`
11. `perf: record post-optimisation benchmarks`
12. `feat: add distance and angle measurement tools`
13. `feat: add ROI statistics`
14. `feat: add DICOM de-identification export`
15. `test: add frontend component and interaction tests`
16. `ci: add GitHub Actions workflows`
17. `build: add Docker support`
18. `docs: rewrite README with architecture, API and benchmarks`
