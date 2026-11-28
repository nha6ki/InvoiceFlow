# Validation record and limits

Recorded on 2026-11-27 from development tests and operator-reported manual runs.

| Check | Evidence / result |
|---|---|
| UC1 extraction, review, approval, and Sheets delivery | Operator completed the workflow and confirmed the sheet row |
| UC2 extraction | User-provided log: qwen3.5:9b-q8_0, one rendered page, differences=[], status=pass, elapsed 17.96 seconds |
| UC2 review and Sheets delivery | Operator reported completion after instructions to check a new row and approval fields |
| Sequential resend | Operator reported completion of the check that the original invoice row was not duplicated |
| Sender tests | 4 tests passed in the development environment |
| Sheets UI delivery tests | 7 tests passed in the development environment, including HTTP delivery through a local mock endpoint |

The 11 sender/UI tests cover stable keys and approval metadata, rejection of unapproved or altered records, missing databases, invalid acknowledgements, retry payload consistency, request-token rejection, concurrent UI-send rejection, and uncertain outcomes after timeout/restart. They do not call a live Google service.

UC2 PDF SHA-256:

```text
074b65c5320a1d5845c95cda006953388a27912fdfc108649de5b3abdc9eb012
```

Its selected output fields were invoice F202500004, issue date 2025-07-01, supplier LE VENDEUR, currency EUR, PO202525478, and gross total 12000.00. The two lines contained 200 × 40.00 = 8000.00 and 5 × 400.00 = 2000.00. Gross total includes tax; the matcher does not recompute tax.

The two documents are related official examples, not independent layouts or real buyer transactions. PO fixtures are synthetic. No broad extraction accuracy, throughput, production reliability, or accounting-compliance claim follows from these runs. Model outputs may differ on a repeat run.

`audit.json` belongs to the earlier text-layer baseline and must not be presented as the vision model's benchmark. Images are clean rasterizations of PDFs, not camera scans. The vision evaluator compares six invoice fields and five fields per reference line, including line count; it does not validate every character in the document.

Fresh-environment installation, the entire local test suite, and live Google OAuth configuration must be checked by the person reproducing the project. The publication package has not been installed on a fresh user machine during this preparation step.

## Publication-copy test run

After fetching the public PDFs and correcting SQLite/HTTP resource cleanup, the operator ran the full default suite on Python 3.14: 28 tests discovered, 27 successful, and 1 optional browser test skipped. The supplied log showed no ResourceWarning. The added CI configuration enables that browser test; GitHub-hosted results are recorded separately in Actions.


## Three-way matching

The repository demo uses synthetic orders, receipts, and invoice JSON. The first invoice consumes 40 of the 60 units received against an order for 100. A second invoice for 30 is held with a 10-unit excess. Adding a second receipt for 10 allows the same invoice to be reconsidered and approved. Automated tests exercise this sequence, receipt replay, duplicate invoices, and competing approvals. The demo ends at the local ledger and does not send to Google Sheets.

## Amount review demo

This demo injects a tax-inclusive line amount into a JSON fixture based on the UC1 PDF. The fixture is a deliberately incorrect input, not a model result. Use a separate SQLite database.

```bash
demo_dir="$(mktemp -d)"
demo_db="$demo_dir/review.sqlite"
python3 -m invoiceflow.review_flow --db "$demo_db" ingest \
  fixtures/amount-review/UC1_F202500003_00-INV_20250701_EN16931_FX.json \
  --po fixtures/po-uc1.json
python3 -m invoiceflow.review_ui --db "$demo_db" --port 8767
```

Open http://localhost:8767 and select F202500003. The first line shows 200 × 40 = 8,000, an input of 9,600, and a difference of 1,600. Compare with the PDF, correct the line to 8000.00, recheck, and approve with a reason. A regression test verifies that the incorrect input cannot enter the ledger and that approval history retains the before and after values.

The arithmetic check applies to rows with quantity and unit price. It does not validate subtotal rows such as the UC11 row discussed below.

## Net amount prompt experiment

Each pair used Qwen 3.5 9B Q8, 200 DPI page images, and the same decimal-comma normalization for scoring. The experimental invocation added `--explicit-net-line-total` to `vision_eval.py`. The Factur-X reference was read after inference, and each configuration ran once per PDF.

| Document | Role | Line amount differences (baseline → explicit net) | All scored differences (baseline → explicit net) |
|---|---|---:|---:|
| UC11 | Prompt development | 2 → 0 | 4 → 2 |
| UC4 | Check outside prompt development | 0 → 0 | 0 → 0 |
| UC13 AUTOF202600035 | Check outside prompt development | 0 → 0 | 9 → 9 |

In UC11, a value of 95.95 including tax was replaced by the correct 90.95 excluding tax. The other two cases establish only that the measured line-amount results did not regress on those examples. UC13 retained one invoice-number and eight item-name differences. A separate description-splitting prompt experiment left seven item-name differences unchanged across UC3, UC10, and UC11. None of these small comparisons estimates performance on unseen suppliers or production invoices.
