# Transcription confirmation and export

InvoiceFlow separates three decisions:

- **Transcription review:** a reviewer attests that the saved fields match the source.
- **PO matching:** orders and, where configured, receipts and prior approvals are checked. A missing PO is `unavailable`, never automatically exempt.
- **Payment approval:** not implemented. CSV always records `not_approved`; neither confirmation nor the legacy matching approval authorizes payment.

## Review without a purchase order

Import a saved extraction with the no-PO option in the local UI, or use `review_flow.py ingest <saved.json> --review-only`. Open the source, save corrections, enter a reviewer and reason in the transcription panel and check the source attestation. Acknowledge missing values, discounts, structured rows and possible duplicates when applicable. Confirm the transcription, then download CSV. The browser demo follows the same Python code and resets its in-memory database on reload; download CSV before closing the tab.

Supplier and invoice total are required for export. Invalid numeric/date formats are blocked. Missing invoice numbers, dates, currencies and line values remain explicit warnings; record the reason rather than inventing a value. Confirmation is a human attestation, not an accuracy score or automatic verification. Discount arithmetic and parent/child lines require review; no tax calculation or automatic value correction is performed.

Confirmation records the full invoice snapshot, mutation revision, SHA-256, reviewer, timestamp, reason, warnings and duplicate candidates in `events`. Any saved edit, ingestion-context replacement or subsequent matching approval invalidates the old confirmation. A repeated confirmation of the same revision is idempotent. Export rechecks the revision in a database transaction. An existing database needs no destructive migration; old approvals are not silently treated as transcription confirmations.

## CSV

One row per invoice line (an invoice row if no lines exist). Invoice header fields repeat across lines: **do not sum `gross_total` across CSV rows**. `unit_price_excl_tax` and `line_amount_excl_tax` represent net values; `gross_total` is the invoice total including tax. Missing values remain empty. Structured rows and unit labels are preserved. Review and payment states, reviewer evidence and snapshot hash accompany every row. Spreadsheet-formula-like text is prefixed with an apostrophe; normal negative amounts remain numeric strings.

CSV is not a ledger registration or a payment instruction. Import it into Google Sheets manually if desired. The existing n8n sender still accepts only matching-approved ledger records; its safeguards have not been loosened. Source output and source PDFs remain unchanged.

Run `python3 -m unittest test_transcription -v` for confirmation, invalidation, stale edits, duplicate acknowledgement, discounts and CSV safety checks.

## Simplified review screen
The screen offers one action: Confirm and export CSV, with one reviewer and notes field. Changed values are saved with history before confirmation. If new warnings or errors require attention, the corrected draft remains saved and CSV is blocked until they are resolved or acknowledged. The source is expanded by default. PO recheck, matching approval, receipt actions and the matching ledger are removed from this screen. Existing matching APIs, CLI operations, historical records and approved-only Sheets sending remain available; they are not part of this review flow. Confirmation and CSV generation occur in sequence with the same server validation and audit trail.
