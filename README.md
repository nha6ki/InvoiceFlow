# InvoiceFlow

A local invoice review workflow: extract fields from PDF page images with an Ollama vision model, review them against the source, confirm the transcription and export CSV. When purchase orders are available, match invoices against orders and receipts, then send matching-approved records to Google Sheets through n8n.

The model reads rendered page images. Embedded Factur-X XML is read separately by the evaluator after inference to check selected fields. Transcription confirmation does not authorize payment or enter the matching-approved ledger. Matching approval remains required for the existing Google Sheets delivery; the CSV export is a separate transcription-only path. This application does not implement payment approval or execute payments.

## Workflow

1. Download the pinned public example PDFs with `workflow.py fetch`.
2. Run `vision_eval.py` to save the model response and an evaluation report.
3. Open the local review UI and import a completed model response with an optional PO fixture. Without a PO, choose the transcription-only option.
4. Save corrections, confirm the saved transcription against the source and download CSV. Missing printed fields may remain blank with a documented reason. If a PO exists, compare the source PDF, extracted fields, and PO. For a three-way PO, the review also checks receipts and prior approvals. Correct values and approve matching separately.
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

See [transcription confirmation and export](docs/TRANSCRIPTION.md) for review states, invalidation rules and CSV fields.

## Components

| File | Purpose |
|---|---|
| `vision_eval.py`, `vision_backend.py` | Render PDF pages, call local vision inference, save responses, compare selected reference fields |
| `review_flow.py`, `three_way.py` | Validate invoices, reconcile receipts and prior approvals, and maintain the SQLite review ledger |
| `transcription.py` | Snapshot-based transcription confirmation and CSV export; independent of matching approval |
| `review_ui.py`, `review_ui.html` | Local review and correction interface |
| `review_sheets_ui.py`, `sheets_panel.html` | Explicit send action and persistent delivery history |
| `send_to_sheets.py` | Validate approval records and POST ledger entries to n8n |
| `workflow.py` | Download/hash verification, reference evaluation, and legacy text-parser baseline |
| `scan_eval.py` | Separate raster OCR evaluation path (requires Tesseract) |

`workflow.py process` is an earlier baseline that writes a separate register. Use the review UI / `review_flow.py` path for human approval and Sheets delivery.

## Review demos

- [Partial receipts and invoices (Japanese)](docs/THREE_WAY.ja.md). A PO orders 100 units, 60 have been received, and 40 have already been approved. A new claim for 30 units is held because 20 remain available. Adding a 10-unit receipt lets the same invoice be reviewed again. The approval history retains the quantities and the receipt and invoice IDs used in the decision.
- [Tax-inclusive amount entered as a net line amount](docs/VALIDATION.md#amount-review-demo). With 200 units at 40 each, the review flags an entered amount of 9,600 against a calculated 8,000. The operator checks the source PDF, corrects the field, and records the reason for approval.

Three-way matching is enabled explicitly on a PO. It checks cumulative approved quantities against both ordered and received quantities inside the approval transaction. PO and receipt fixtures are synthetic. The matcher requires unambiguous item names and does not handle subtotal rows, tax recalculation, returns, discounts, or unit conversion. An arithmetic check can flag an inconsistent amount but cannot establish that an invoice with internally consistent values is correct.

## Extraction and delivery evidence

Two related official examples, UC1 and UC2, were manually taken through review and Google Sheets delivery. A separate image-only comparison on three examples tested a prompt that distinguishes printed net (HT) and tax-inclusive (TTC) amounts. After applying the same decimal normalization to both outputs, UC11 had two fewer line-amount differences. The two other documents already had no line-amount differences, so they showed no regression on that field. Invoice identifiers and item names still differed on some examples. See [the validation record](docs/VALIDATION.md) for the comparison and its limits.

SQLite enforces a supplier/invoice-number uniqueness rule. Sheets uses a stable `record_key` to update or append sequentially. Sheets matching is not an atomic uniqueness guarantee; do not run parallel deliveries from the UI and CLI. A timeout may occur after a successful remote write.

This is a local portfolio demo, not a multi-user accounting service. The UI binds to loopback and does not provide user accounts or organizational authorization. Approval names are entered by the operator, not verified identities. Local inference avoids sending PDF images to a cloud model, but explicitly sending to Sheets transmits the selected invoice and approval fields to Google via n8n.

## Example sources

`sources.json` records paths, SHA-256 hashes, and the pinned commit of the [FNFE-MPE France_RFE repository](https://github.com/fnfempe/France_RFE). PDFs are downloaded separately and are not included here. Consult the upstream terms for use or redistribution of their files. No rights to third-party PDFs or model weights are granted by this repository.

Runtime databases, extracted answers, credentials, and n8n instance data are excluded from the publication export. Each operator configures their own Google credentials and spreadsheet.

## PDF and image input

Use `extract_invoice.py --input path/to/invoice.pdf` with local Ollama to process PDF, PNG or JPEG invoices. Saved results retain a source copy for Invoice Review. See [PDF and image input instructions](docs/DOCUMENT_INPUTS.ja.md) for setup, format comparisons and validation limits.
