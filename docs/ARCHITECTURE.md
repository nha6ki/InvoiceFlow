# Repository structure

## Layout decisions

This is a script-based local application. CLI entry points, Python modules and UI assets currently live together at the repository root. `review_ui.py` and `review_sheets_ui.py` resolve assets and input directories relative to their source files. Tests import these modules directly; Docker copies an explicit set of root files.

Moving files into `src/`, `templates/` or `tests/` solely for appearance would require coordinated changes to imports, source lookup, test discovery, documentation and Docker packaging. Keep existing entry points stable. Consider a package layout when installation as a reusable package or additional deployment targets makes the migration worthwhile.

## Responsibilities

| Layer | Files | Boundary |
|---|---|---|
| Input and inference | `document_input.py`, `extract_invoice.py`, `vision_backend.py` | Prepare images and preserve source/model output; extraction is not confirmation |
| Review and matching | `review_flow.py`, `three_way.py` | SQLite review state, corrections and optional PO/receipt approval |
| Transcription | `transcription.py` | Validate a saved snapshot, record confirmation, export CSV independently of PO approval |
| Interface | `review_ui.py`, `review_ui.html`, `review_source.js` | Local HTTP routes, form and source rendering |
| Delivery | `review_sheets_ui.py`, `sheets_panel.html`, `send_to_sheets.py` | Add explicit local send actions and compare n8n responses against the confirmed payload |
| Evaluation | `vision_eval.py`, `evaluate_saved_invoice.py`, `replay_layout_eval.py`, `scan_eval.py` | Compare outputs with references; OCR and vision are distinct evaluation paths |
| Examples and baseline | `workflow.py`, `sources.json`, `audit.json`, `fixtures/` | Fetch pinned PDFs, load references and retain the earlier text-parser baseline |
| Hosted samples | `public_review.py`, `Dockerfile.review`, `render.yaml` | Separate server-hosted demo; not the portfolio browser deployment |

`workflow.py process` is a legacy baseline with its own register. It is not the current transcription-confirmation entry point. `audit.json` records historical baseline/reference information, not application audit events. Application confirmation/correction/delivery history lives in the operator's SQLite database.

## Generated data

| Location | Treatment |
|---|---|
| `fixtures/`, `sources.json` | Versioned, reproducible input definitions; do not put private invoices here |
| `data/` | Downloaded source documents; ignored |
| `vision-results*/`, `scan-results*/` | Model responses, source copies and reports; ignored |
| `*.sqlite*`, `*.db`, `*.db-*` | Local databases and sidecars; ignored |
| `prepared-review-*/`, `model-review-*/`, `public-review-data-*/` | Generated preparation/export folders from local helper workflows; ignored |
| `backups/`, `.env*`, credential/token files | Local backup/configuration/secrets; ignored, except a non-secret `.env.example` |

Keep each extraction folder intact because metadata references its source copy. UI discovery expects model responses under a root `vision-results*` directory. Ignoring a path neither removes already tracked files nor replaces a staged-diff review.

## Tests and documentation

Root `test_*.py` files preserve `python -m unittest discover -v` and direct module test commands. `.github/workflows/tests.yml` defines CI. `docs/README.md` indexes documents by task; dated evidence stays in `docs/VALIDATION.md` rather than being rewritten as a current benchmark.

The portfolio site is maintained separately. Shared UI changes may need a corresponding site update and browser verification; this repository's tests cannot establish that the deployed portfolio is current.
