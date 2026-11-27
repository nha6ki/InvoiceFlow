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
