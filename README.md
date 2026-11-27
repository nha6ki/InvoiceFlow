# InvoiceFlow

A local invoice review workflow: extract fields from PDF page images with an Ollama vision model, compare them with a purchase-order fixture, approve corrections in a browser, and send approved records to Google Sheets through n8n.

The model reads rendered page images. Embedded Factur-X XML is read separately by the evaluator after inference to check selected fields. Human approval is required before a record enters the review ledger; Google Sheets delivery is a separate explicit action.

## Workflow

1. Download the pinned public example PDFs with `workflow.py fetch`.
2. Run `vision_eval.py` to save the model response and an evaluation report.
3. Open the local review UI and import a completed model response with a PO fixture.
4. Compare the source PDF, extracted fields, and PO; correct values and approve.
5. Send the approved record to n8n and inspect the delivery result.

The SQLite ledger retains the original extraction, normalization changes, PO snapshot, and approval events. Delivery history records confirmed responses and uncertain outcomes so a failed request can be investigated before retrying.

## Quick start (WSL / Linux)

Requirements: Python 3.10 or newer, Poppler (`pdftoppm`, `pdftotext`), and a local Ollama installation with the selected vision model. The Sheets UI uses Linux file locking. n8n and Google OAuth credentials are required only for Sheets delivery.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# Ubuntu / WSL, if Poppler is not installed:
sudo apt-get install poppler-utils

.venv/bin/python workflow.py fetch
.venv/bin/python -m unittest discover -v
```

The manually verified model was `qwen3.5:9b-q8_0`. Install that model in Ollama before running extraction, or pass another installed vision-capable model and evaluate its results independently.

```bash
.venv/bin/python vision_eval.py \
  --model qwen3.5:9b-q8_0 \
  --file UC1_F202500003_00-INV_20250701_EN16931_FX.pdf \
  --output vision-results-uc1

# Initialize the review database before starting the Sheets-enabled UI.
.venv/bin/python review_flow.py --db review.sqlite list
.venv/bin/python review_sheets_ui.py --db review.sqlite
```

Open http://localhost:8765. Import the `.stream.jsonl` response and `fixtures/po-uc1.json`. Inspect the PDF before approval. For model values already using decimal points, leave the comma-decimal option unchecked. Choose the conversion according to the saved numeric strings; do not enable it just because the PDF uses French notation.

The UI can review and approve without n8n. Configure [Google Sheets delivery](docs/N8N.md) before using its send button. See [Japanese operating instructions](docs/OPERATIONS.ja.md), [validation scope](docs/VALIDATION.md), and [automated tests](docs/TESTING.md).

## Components

| File | Purpose |
|---|---|
| `vision_eval.py`, `vision_backend.py` | Render PDF pages, call local vision inference, save responses, compare selected reference fields |
| `review_flow.py` | Normalize, validate, approve, and maintain the SQLite review ledger |
| `review_ui.py`, `review_ui.html` | Local review and correction interface |
| `review_sheets_ui.py`, `sheets_panel.html` | Explicit send action and persistent delivery history |
| `send_to_sheets.py` | Validate approval records and POST ledger entries to n8n |
| `workflow.py` | Download/hash verification, reference evaluation, and legacy text-parser baseline |
| `scan_eval.py` | Separate raster OCR evaluation path (requires Tesseract) |

`workflow.py process` is an earlier baseline that writes a separate register. Use the review UI / `review_flow.py` path for human approval and Sheets delivery.

## Demonstrated scope

Two related official example invoices, UC1 (`F202500003`) and UC2 (`F202500004`), were manually taken through review and Google Sheets delivery. They share a layout, supplier, and PO conditions; this is an integration demonstration, not a broad extraction benchmark. UC2's reported evaluation had no differences in the compared fields.

PO fixtures are synthetic demonstration records, not actual buyer orders. The matcher covers exact names, quantities, net prices, line amounts, and the configured expected gross total. It does not track remaining PO quantities, aggregate invoices against an order, recompute tax, or support partial deliveries, discounts, price-base quantities, or unit conversion.

SQLite enforces a supplier/invoice-number uniqueness rule. Sheets uses a stable `record_key` to update or append sequentially. Sheets matching is not an atomic uniqueness guarantee; do not run parallel deliveries from the UI and CLI. A timeout may occur after a successful remote write.

This is a local portfolio demo, not a multi-user accounting service. The UI binds to loopback and does not provide user accounts or organizational authorization. Approval names are entered by the operator, not verified identities. Local inference avoids sending PDF images to a cloud model, but explicitly sending to Sheets transmits the selected invoice and approval fields to Google via n8n.

## Example sources

`sources.json` records paths, SHA-256 hashes, and the pinned commit of the [FNFE-MPE France_RFE repository](https://github.com/fnfempe/France_RFE). PDFs are downloaded separately and are not included here. Consult the upstream terms for use or redistribution of their files. No rights to third-party PDFs or model weights are granted by this repository.

Runtime databases, extracted answers, credentials, and n8n instance data are excluded from the publication export. Each operator configures their own Google credentials and spreadsheet.
