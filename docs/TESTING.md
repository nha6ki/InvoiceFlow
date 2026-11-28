# Automated tests

The `Tests` GitHub Actions workflow runs on pushes to `main`, pull requests, and manual dispatch. It uses Ubuntu 24.04 with Python 3.12 and 3.14. Each job installs Poppler, the pinned Python dependencies, and Playwright Chromium before fetching the SHA-256-verified public examples.

`RUN_BROWSER_TEST=1` enables optional browser tests, including review, draft correction and structured-line checks. The default local run skips these tests. Test counts change as coverage grows; use the actual run summary and skip reasons rather than a fixed expected count. Google Sheets delivery is tested through local HTTP endpoints and mocks. There are no real Google writes and no model inference calls in this suite.

No repository secrets or Google credentials are needed. Outbound downloads are required for dependencies, the browser, and pinned public PDFs. An unavailable upstream download can fail the job before tests run. Resource warnings remain visible; they are not automatically treated as test failures.

To reproduce locally from the repository root:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m playwright install --with-deps chromium
.venv/bin/python -m invoiceflow.workflow fetch
RUN_BROWSER_TEST=1 .venv/bin/python -W default::ResourceWarning -m unittest discover -v
```

Install `poppler-utils` separately if necessary. Playwright's `--with-deps` step may request administrative privileges to install Linux system libraries. Browser tests use temporary databases and local servers; they do not use the operator's review database. The existing browser test writes a diagnostic image to `/tmp/invoice-review-ui.png`; CI does not publish this image.

After pushing the workflow, inspect both Python jobs under the repository's Actions tab. Local test success does not establish that the GitHub-hosted jobs have passed.

Application code is in `invoiceflow/` and tests are in `tests/`. Root discovery is unchanged. Run an individual module with `python -m unittest tests.test_transcription -v`. Package-layout tests check CLI entry points, asset serving, runtime data paths and the minimal hosted application tree.
