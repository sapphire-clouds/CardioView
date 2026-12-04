# CardioView — Project Audit

Audit date: 2026-12-04 · Branch audited: `main` at `3a33c04` (after committing the pre-existing backend refactor)

## 1. How this audit was done (and what it could not do)

- Read every source file: `app.py`, `dicom_parser.py`, `image_utils.py`, `static/index.html` (2,793 lines), `README.md`, `requirements.txt`, plus git history, branches and remotes.
- Checks that **did** run: Python syntax check (`ast.parse`) on all three backend modules, an import-consistency check (every name `app.py` imports exists in the new modules), and `node --check` on the 1,087 lines of inline JavaScript. All passed.
- Checks that **did not** run: the application itself, any runtime test, and any benchmark. The environment used for this audit had no network access, so `pydicom`, Flask and the other requirements could not be installed. **No baseline performance numbers exist yet** — they are a required first step of Phase 4 and must be measured, not estimated.

## 2. Repository state

| Item | Finding |
|------|---------|
| Remote | `origin` → `https://github.com/sapphire-clouds/CardioView.git` |
| Branches | `main` only (tracks `origin/main`) |
| History | 7 commits before this audit; messages mostly "updated readme" |
| Uncommitted work found | A backend refactor (`app.py` split into `dicom_parser.py` + `image_utils.py`) plus small frontend fixes. Reviewed, found internally consistent, committed unchanged as `3a33c04` on `main` |
| `.gitignore` | Did not exist. `venv/` and `__pycache__/` were untracked but unprotected. Added in `5630250` |
| Line endings | Repo stores LF; the Windows working copy uses CRLF via Git's `autocrlf`. `.gitattributes` (`* text=auto`) now makes this explicit |
| Tracked binaries | `image.png`, `image1.png` (≈430 KB each) — README screenshots, kept |
| Tracked medical data | None found |
| Local Python | `__pycache__` shows CPython 3.13 on Windows; `venv/` is a Windows venv |

## 3. Current architecture

```
Browser (static/index.html — HTML + CSS + vanilla JS in one file)
   │  POST /api/parse          (multipart: file)
   │  POST /api/parse_series   (multipart: files[])
   ▼
Flask (app.py — routes only)
   ├── dicom_parser.py  load_dicom, tag serialization/grouping, summary, W/L presets from tags
   └── image_utils.py   pixel_array → rescale → window → uint8 → PNG → base64
```

- Uploads are written to `tempfile.NamedTemporaryFile` and deleted in `finally` blocks — good; nothing is retained after the request.
- `/api/parse` returns metadata, grouped tags **and** one base64 PNG (middle frame for multi-frame files) in one JSON body.
- `/api/parse_series` decodes every file, renders **every frame** to PNG, and returns all of them base64-encoded in a single JSON response, together with the first file's tags. Capped at 500 files per request.
- Flask serves `static/index.html` at `/`; there is no build step.

## 4. Features (verified by reading the code)

Working as described:
- Single-file upload (click or drag-and-drop) with status/progress UI
- Canvas rendering with wheel zoom, drag pan, pinch zoom, pan minimap
- Brightness / contrast sliders, invert, reset (`R`), save-as-PNG
- Series loading: multi-file upload, append, server-side sort by `InstanceNumber` then `SliceLocation`, filmstrip, play/pause, FPS 1–60, first/prev/next/last, scrubber, keyboard shortcuts
- Tag browser: grouped and raw-order views, search with highlighting, nested sequences, expand/collapse all
- Patient banner, dark/light theme, resizable divider, keyboard-shortcut overlay

**Not actually working:**
- **Window/level presets.** `BUILTIN_WL_PRESETS` (Brain, Lung, Bone, …) and `applyWL()` exist, but nothing calls `applyWL()`, and `drawCanvas()` never reads `wlEnabled`/`wlWC`/`wlWW`. The server's `windowPresets` (from the file's WindowCenter/Width) are sent but unused. The README advertises presets that have no effect.

## 5. DICOM pixel pipeline — correctness issues

| # | Issue | Where | Impact |
|---|-------|-------|--------|
| P1 | All windowing happens server-side, then the image is quantised to **8-bit PNG**. The browser never sees the 12–16-bit data | `image_utils.normalize_frame` | Changing W/L in the browser cannot recover detail outside the server's window. This is the core thing Phase 3 must fix |
| P2 | Browser "brightness/contrast" are CSS `filter`s applied to that 8-bit image | `drawCanvas()` | Not DICOM window/level; clips and bands |
| P3 | Window formula uses `c ± w/2` rather than the DICOM PS3.3 C.11.2.1.2 linear function (`c − 0.5 ± (w − 1)/2`) | `normalize_frame` | Small (≤1 grey level) but measurable difference from reference viewers |
| P4 | Only the first WindowCenter/Width pair is used; `VOILUTFunction` (e.g. SIGMOID) and `VOILUTSequence` are ignored | `normalize_frame` | Wrong display for files that rely on them |
| P5 | Without window tags, min/max normalisation is used per frame | `normalize_frame` | Brightness flickers between frames of a series |
| P6 | `RescaleSlope/Intercept` are applied to every modality | `normalize_frame` | Correct per the standard, but values are never labelled — nothing distinguishes HU from raw values |
| P7 | Whole `pixel_array` is decoded and cast to float64 per frame | `extract_all_frames` | High memory use for large multi-frame files |
| P8 | `MONOCHROME1` inversion was added in the refactor — correct, but only after 8-bit quantisation | `normalize_frame` | Fine for display, must move client-side with P1 |

## 6. Performance / architecture debt

- Every series frame is base64 PNG in one JSON body (≈33% base64 overhead + PNG `optimize=True` CPU cost); the UI waits for the whole series before showing anything.
- No per-frame endpoint, no lazy loading, no caching; frames are held as data URLs in memory.
- Series sorting ignores `SeriesInstanceUID`, so files from different series are merged into one stack.
- Only the first file's tags are kept for a series.

## 7. Code-quality and security debt

- `static/index.html` is a 2,793-line monolith (CSS ~1,500 lines + JS ~1,100 lines); global mutable state shared between viewer and series player.
- `warnings.filterwarnings("ignore")` globally hides pydicom warnings about malformed files.
- Some error paths return raw exception text to the client (`Cannot read DICOM: {e}`, per-file series errors).
- `MAX_CONTENT_LENGTH` is 512 MB; no rate limiting or auth (acceptable for local use, must be documented for deployment).
- `app.run(host="0.0.0.0")` exposes the dev server on the LAN when run directly.
- No tests, no CI, no Docker, no linting config.
- Fonts and icons load from Google Fonts / cdnjs — the app is not fully offline.

## 8. README accuracy problems

- Claims "nothing leaving your machine" — false: files are uploaded to the Flask server (local or remote).
- Advertises working W/L presets (see §4).
- Placeholder clone URL (`your-username/cardioview`) and an obsolete "copy index.html into static/" step.
- Known-limitations section still mentions open CORS, which the refactor removed.
- Project-structure section predates the module split.

## 9. Baseline performance

**Not measured.** The app could not be started in the audit environment (no network → no pydicom/Flask). Phase 4 starts by measuring the current `main` with a reproducible synthetic dataset (see IMPLEMENTATION_PLAN.md) before any optimisation lands.
