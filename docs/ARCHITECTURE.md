# Repository structure

## Layout decisions

Application code is a Python package in `invoiceflow/`; its UI assets live in `invoiceflow/web/`. Tests live in `tests/`, and the hosted sample Dockerfile lives in `deploy/`. The root contains project configuration, entry documentation and source manifests.

Run modules from the repository root with `python -m invoiceflow.<module>`. No editable installation or `PYTHONPATH` change is required. Internal imports are relative to the package; tests import `invoiceflow` explicitly. This is a repository-run application, not a distributable wheel.

`invoiceflow/paths.py` defines the project root and the separate UI asset directory. Existing `data/`, `vision-results*/`, `fixtures/` and default UI database paths remain relative to the project root. CLI arguments that previously used the working directory continue to do so. Changing the code location does not migrate operator data or change database schemas.

For upgrade commands and local helper-script imports, see [the migration guide](REPOSITORY_LAYOUT.ja.md).

## Responsibilities

Python filenames below are relative to `invoiceflow/`; HTML and JavaScript are under `invoiceflow/web/`.

| Layer | Files | Boundary |
|---|---|---|
| Input and inference | `document_input.py`, `extract_invoice.py`, `vision_backend.py` | Prepare images and preserve source/model output; extraction is not confirmation |
| Review and matching | `review_flow.py`, `three_way.py` | SQLite review state, corrections and optional PO/receipt approval |
| Transcription | `transcription.py` | Validate a saved snapshot, record confirmation, export CSV independently of PO approval |
| Interface | `review_ui.py`, `review_ui.html`, `review_source.js` | Local HTTP routes, form and source rendering |
| Delivery | `review_sheets_ui.py`, `sheets_panel.html`, `send_to_sheets.py` | Add explicit local send actions and compare n8n responses against the confirmed payload |
| Evaluation | `vision_eval.py`, `evaluate_saved_invoice.py`, `replay_layout_eval.py`, `scan_eval.py` | Compare outputs with references; OCR and vision are distinct evaluation paths |
| Examples and baseline | `workflow.py`, `sources.json`, `audit.json`, `fixtures/` | Fetch pinned PDFs, load references and retain the earlier text-parser baseline |
| Hosted samples | `public_review.py`, `deploy/Dockerfile.review`, root `render.yaml` | Separate server-hosted demo; not the portfolio browser deployment |

`python -m invoiceflow.workflow process` is a legacy baseline with its own register. It is not the current transcription-confirmation entry point. `audit.json` records historical baseline/reference information, not application audit events. Application confirmation/correction/delivery history lives in the operator's SQLite database.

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

`tests/__init__.py` enables root discovery with `python -m unittest discover -v`. Individual modules run as `python -m unittest tests.test_transcription -v`. `.github/workflows/tests.yml` defines CI. `docs/README.md` indexes documents by task; dated evidence stays in `docs/VALIDATION.md` rather than being rewritten as a current benchmark.

The portfolio site is maintained separately. Shared UI changes may need a corresponding site update and browser verification; this repository's tests cannot establish that the deployed portfolio is current.

## Deployment

Build from the repository root:

```bash
docker build -f deploy/Dockerfile.review -t invoiceflow-review .
```

The image copies the `invoiceflow/` package (including web assets) and `fixtures/`, then starts `python -m invoiceflow.public_review`. `render.yaml` points to the moved Dockerfile. This is the separate hosted sample implementation, not the portfolio browser demo.
