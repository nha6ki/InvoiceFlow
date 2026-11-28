# Transcription confirmation and export

InvoiceFlow separates three decisions:

- **Transcription review:** a reviewer attests that the saved fields match the source.
- **PO matching:** orders and, where configured, receipts and prior approvals are checked. A missing PO is `unavailable`, never automatically exempt.
- **Payment approval:** not implemented. CSV always records `not_approved`; neither confirmation nor the legacy matching approval authorizes payment.

## Review without a purchase order

Import a saved extraction with the no-PO option in the local UI, or use `python -m invoiceflow.review_flow ingest <saved.json> --review-only`. Compare the source with the fields, edit any errors, enter a reviewer and reason, and check the source attestation. Acknowledge missing values, discounts, structured rows and possible duplicates when applicable. Select Confirm and export CSV; the UI saves edits and validates confirmation before generating the download. The browser demo follows the same Python code and resets its in-memory database on reload; download CSV before closing the tab.

Supplier and invoice total are required for export. Invalid numeric/date formats are blocked. Missing invoice numbers, dates, currencies and line values remain explicit warnings; record the reason rather than inventing a value. Confirmation is a human attestation, not an accuracy score or automatic verification. Discount arithmetic and parent/child lines require review; no tax calculation or automatic value correction is performed.

Confirmation records the full invoice snapshot, mutation revision, SHA-256, reviewer, timestamp, reason, warnings and duplicate candidates in `events`. Any saved edit, ingestion-context replacement or subsequent matching approval invalidates the old confirmation. A repeated confirmation of the same revision is idempotent. Export rechecks the revision in a database transaction. An existing database needs no destructive migration; old approvals are not silently treated as transcription confirmations.

## CSV

One row per invoice line (an invoice row if no lines exist). Invoice header fields repeat across lines: **do not sum `gross_total` across CSV rows**. `unit_price_excl_tax` and `line_amount_excl_tax` represent net values; `gross_total` is the invoice total including tax. Missing values remain empty. Structured rows and unit labels are preserved. Review and payment states, reviewer evidence and snapshot hash accompany every row. Spreadsheet-formula-like text is prefixed with an apostrophe; normal negative amounts remain numeric strings.

CSV is not a ledger registration or a payment instruction. Import it into Google Sheets manually if desired. The local n8n sender accepts the current confirmed transcription independently of PO approval. Sending is a separate explicit action; see [Sheets setup](SHEETS_CONFIRMED.ja.md). Source output and source PDFs remain unchanged.

Run `python3 -m unittest tests.test_transcription -v` for confirmation, invalidation, stale edits, duplicate acknowledgement, discounts and CSV safety checks.

## Simplified review screen
The screen offers one action: Confirm and export CSV, with one reviewer and notes field. Changed values are saved with history before confirmation. If new warnings or errors require attention, the corrected draft remains saved and CSV is blocked until they are resolved or acknowledged. The source is expanded by default. PO recheck, matching approval, receipt actions and the matching ledger are removed from this screen. Existing matching APIs, CLI operations, historical records and the explicit legacy `--ledger-id` Sheets mode remain available; they are not part of this review flow. Confirmation and CSV generation occur in sequence with the same server validation and audit trail.
