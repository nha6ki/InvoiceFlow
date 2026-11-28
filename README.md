# InvoiceFlow

Review invoice fields against the original PDF or image, correct extraction errors, and export the confirmed transcription to CSV. Optionally send the confirmed invoice header to Google Sheets through a local n8n workflow.

**Transcription confirmation is not payment approval.** A purchase order is optional for transcription review and Sheets delivery. Order/receipt matching is a separate workflow; this application does not authorize or execute payments.

[Project page](https://nha6ki.github.io/projects/invoiceflow/) · [Documentation](docs/README.md) · [Japanese operating guide](docs/OPERATIONS.ja.md) · [Tests](docs/TESTING.md)

## What this repository contains

- PDF, PNG and JPEG input, with image-based extraction through local Ollama.
- Invoice Review: original document, editable fields, correction history, and **Confirm and export CSV**.
- Confirmation tied to a saved revision and snapshot hash; editing requires confirmation again.
- Optional n8n/Sheets delivery with a stable record key and recorded delivery outcomes.
- Separate two-way and three-way matching against purchase orders, receipts and prior approvals.
- Saved-output evaluation and automated tests. Model completion alone does not establish extraction accuracy.

The portfolio's browser demo is maintained in the [website repository](https://github.com/nha6ki/nha6ki.github.io/tree/redesign-astro/site). It uses saved samples; it does not run Ollama or send requests to a visitor's local n8n. Its sample list and deployment are separate from this repository's local database. `invoiceflow/public_review.py` and the Docker/Render files are a separate hosted sample implementation, not the portfolio deployment.

## Start locally (WSL / Linux)

Use Python 3.12 or 3.14, the versions configured in CI. Run commands from the repository root. Poppler is needed for PDF rendering; Ollama is needed only for new extraction. Google credentials and n8n are needed only for Sheets delivery.

### 1. Install and fetch example PDFs

```bash
git clone https://github.com/nha6ki/InvoiceFlow.git
cd InvoiceFlow
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
sudo apt-get install poppler-utils
.venv/bin/python -m invoiceflow.workflow fetch
```

`fetch` downloads the public examples listed in `sources.json` and checks their hashes. It does not populate the review database.

### 2. Extract one invoice

Start local Ollama with `qwen3.5:9b-q8_0` installed, then run:

```bash
.venv/bin/python -m invoiceflow.extract_invoice \
  --input data/UC2_F202500004_00-INV_20250701_EN16931_FX.pdf \
  --output vision-results-inputs \
  --model qwen3.5:9b-q8_0
```

PNG and JPEG paths are also accepted. The output folder contains `invoice.stream.jsonl`, `invoice.json`, a source copy and `report.json`. Keep the folder together under `vision-results*` so the UI can discover it. Existing saved outputs can be reviewed without running the model again. See [document input](docs/DOCUMENT_INPUTS.ja.md) for options and limits.

### 3. Review and export

```bash
.venv/bin/python -m invoiceflow.review_flow --db review.sqlite list
.venv/bin/python -m invoiceflow.review_sheets_ui --db review.sqlite --port 8765
```

The first command initializes a new database if needed. For existing records, use the same existing DB path in both commands; a new DB starts empty.

Open <http://localhost:8765>:

1. Import the saved `invoice.stream.jsonl`. Use the no-PO option if no matching purchase order is available. For the UC2 example only, `fixtures/po-uc1.json` is available as a synthetic PO.
2. Compare the source with the editable fields and correct any errors. Choose decimal normalization from the actual saved values, not the document language.
3. Enter the reviewer and note, acknowledge applicable warnings, then select **Confirm and export CSV**. The action saves changes with history and validates confirmation before export.

Missing source values must not be invented. Invalid values or unacknowledged warnings can prevent export. CSV repeats the invoice total on each detail row: **do not sum `gross_total` across rows**.

### 4. Optionally send to Google Sheets

Configure [n8n and the sheet columns](docs/N8N.md), following the [confirmed-delivery setup](docs/SHEETS_CONFIRMED.ja.md). After confirmation, use the separate **Send to Google Sheets** action. CSV export alone does not send anything.

CLI equivalent, for an existing confirmed review ID:

```bash
.venv/bin/python -m invoiceflow.send_to_sheets --db review.sqlite --id 1
.venv/bin/python -m invoiceflow.send_to_sheets --db review.sqlite --id 1 --send
```

The first command previews; the second sends. `--id` is a **review ID**. The explicit `--ledger-id` option is the legacy matching-approved ledger path.

Sheets receives invoice headers and confirmation metadata, not line items. A confirmed response means n8n returned matching invoice and confirmation fields; it is not an independent read-back of Sheets. For a timeout or uncertain result, inspect n8n Executions and Sheets before resending. Sequential resends use the same record key to update the row.

## Repository layout

| Location | Responsibility |
|---|---|
| `invoiceflow/` | Python application: extraction, review, matching, confirmation, delivery and evaluation |
| `invoiceflow/web/` | Review HTML, Sheets panel and source-display JavaScript |
| `tests/` | Regression and browser tests |
| `fixtures/` | Versioned test/demo inputs; synthetic POs and receipts |
| `docs/` | Setup, operating instructions, architecture and evidence |
| `deploy/` | Docker definition for the separate hosted sample implementation |
| `.github/workflows/` | CI configuration |
| `sources.json`, `audit.json` | Pinned sample definitions and historical baseline metadata |

Run application commands as `python -m invoiceflow.<module>` from the repository root. For example, `python -m invoiceflow.review_sheets_ui --db review.sqlite`. The former root-level `.py` entry points have moved; options and runtime data locations are unchanged. See [migration instructions](docs/REPOSITORY_LAYOUT.ja.md) and [the structure guide](docs/ARCHITECTURE.md).

## Tests and evidence

```bash
.venv/bin/python -m unittest discover -v
```

Fetch the public PDFs first. The default run skips optional browser tests. [Testing instructions](docs/TESTING.md) explain Playwright setup and CI. Automated tests use mocked model responses and local HTTP endpoints; they do not prove live model accuracy or a live Sheets write.

[Validation records](docs/VALIDATION.md) describe dated experiments and their limitations. `audit.json` is historical text-layer baseline metadata, not a vision accuracy benchmark. [Three-way matching](docs/THREE_WAY.ja.md) uses synthetic fixtures and checks cumulative quantities inside the approval transaction.

## Scope and data handling

- The local UI binds to loopback and has no organizational user accounts. Reviewer names are operator-entered attestations.
- Matching does not cover tax recalculation, returns, discounts or unit conversion. Complex line structures require review.
- Local inference keeps source images local to the configured model endpoint. Explicit Sheets delivery sends selected fields through n8n to Google.
- Runtime databases, source downloads, model outputs and credentials must remain outside Git. See the [structure guide](docs/ARCHITECTURE.md#generated-data) before adding files.
- `sources.json` pins public examples from [FNFE-MPE France_RFE](https://github.com/fnfempe/France_RFE). Check upstream terms before reuse or redistribution; this repository grants no rights to third-party PDFs or model weights.
