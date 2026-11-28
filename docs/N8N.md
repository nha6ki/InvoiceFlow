# Google Sheets delivery

Local delivery now requires confirmation of the current transcription, independent of PO approval. See [migration steps (Japanese)](SHEETS_CONFIRMED.ja.md). This describes the workflow configuration. UI labels may differ between n8n versions. Credentials and an instance export are not shipped.

## Sheet

Create an `Invoices` sheet with these exact first-row headers:

```text
record_key | invoice_number | issue_date | supplier | currency | gross_total | po_number | approved_by | approved_at | confirmed_by | confirmed_at | confirmation_note | snapshot_sha256 | payment_status
```

Create each name in its own column; the pipes above are separators, not part of a cell.

## Nodes

Connect a Webhook node to Google Sheets — Append or Update Row.

| Webhook setting | Value |
|---|---|
| HTTP Method | POST |
| Path | invoiceflow-register |
| Respond | When Last Node Finishes |
| Response Data | First Entry JSON or All Entries |

Select your Google Sheets credential, spreadsheet, and `Invoices` tab. Use `record_key` as the column to match on. Map every column manually:

| Column | Expression |
|---|---|
| record_key | `{{ $json.body.record_key }}` |
| invoice_number | `{{ $json.body.invoice_number }}` |
| issue_date | `{{ $json.body.issue_date }}` |
| supplier | `{{ $json.body.supplier }}` |
| currency | `{{ $json.body.currency }}` |
| gross_total | `{{ $json.body.gross_total }}` |
| po_number | `{{ $json.body.po_number }}` |
| approved_by | `{{ $json.body.approved_by }}` |
| approved_at | `{{ $json.body.approved_at }}` |
| confirmed_by | `{{ $json.body.confirmed_by }}` |
| confirmed_at | `{{ $json.body.confirmed_at }}` |
| confirmation_note | `{{ $json.body.confirmation_note }}` |
| snapshot_sha256 | `{{ $json.body.snapshot_sha256 }}` |
| payment_status | `{{ $json.body.payment_status }}` |

Use RAW value input to prevent text from being interpreted as formulas. In transcription mode approved_by and approved_at are blank; payment_status is not_approved.

Publish/activate the workflow. The default sender URL is:

```text
http://localhost:5678/webhook/invoiceflow-register
```

The `/webhook-test/` URL only works while n8n is listening for a test event. The review UI uses the production URL. This local demo assumes a locally reachable webhook; do not expose its unauthenticated endpoint on the public internet.

For self-hosted Google OAuth, create your own OAuth client, register the callback URL shown by n8n exactly, enable Sheets and Drive APIs, and add your Google account as a test user if the consent app is in testing mode. Never commit the OAuth client secret, tokens, or n8n credential exports.

## Confirm a write

Send from the review UI, then check the row in Sheets. The sender requires exactly one row with the expected record key and checks all other mapped fields in that row. Keep text and dates in the original format (for example, `2025-07-01`). The gross total can be a JSON number or a decimal string. This confirms the workflow response, not an independent read of the spreadsheet. An immediate `Workflow was started` acknowledgement is not accepted as a confirmed write.

Repeat the same invoice sequentially: its row should be updated, not appended. Check both invoice numbers after adding the second example. If a request times out or the response is invalid, inspect n8n Executions and Sheets before retrying; delivery may already have occurred.

CLI preview and explicit send (use the actual review ID):

```bash
.venv/bin/python -m invoiceflow.review_flow --db review.sqlite list
.venv/bin/python -m invoiceflow.send_to_sheets --db review.sqlite --id 1
.venv/bin/python -m invoiceflow.send_to_sheets --db review.sqlite --id 1 --send
```

CLI transcription deliveries appear in the UI history. Confirmation timestamps come from the confirmation event, not the send time. Edits require reconfirmation. The explicit --ledger-id option retains the legacy PO-approved delivery mode; it does not use the new transcription delivery log.
