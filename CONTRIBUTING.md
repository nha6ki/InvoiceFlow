# Development checks

Start with the [README](README.md) and [structure guide](docs/ARCHITECTURE.md). Run commands from the repository root. Application code belongs in `invoiceflow/`, UI assets in `invoiceflow/web/`, and tests in `tests/`. Use package-relative imports in the application and `from invoiceflow import ...` in tests.

## Make a focused change

1. Check `git status --short` and preserve unrelated local changes.
2. Keep CLI arguments, JSON/CSV field names and database compatibility stable unless an explicit migration is part of the change.
3. Preserve raw extraction/source data and recorded history. Confirmation must refer to the current saved revision; a changed invoice requires confirmation again.
4. Update the relevant document in [docs](docs/README.md) when behavior changes. Keep historical experiment results clearly dated.

## Validate

Use [the test setup](docs/TESTING.md) for Python dependencies, Poppler, pinned samples and optional Playwright tests. Run relevant tests first and the full suite before publishing:

```bash
.venv/bin/python -m unittest discover -v
git diff --check
git diff --stat
git status --short
```

Record skipped tests and dependencies that prevented checks. Tests with mocked inference or local HTTP endpoints do not establish real model accuracy or real Google writes. For UI changes, check source display, editing, confirmation, CSV and applicable delivery behavior in a browser.

## Stage only intended files

Inspect `git diff --cached` before committing. Do not include local databases, extracted results, private documents, credentials or generated public-data exports. Add source/tests/documentation explicitly rather than staging the entire working directory. New helper scripts should be reviewed with their tests and usage instructions before publication.

If a change affects the portfolio demo, update and validate the separate website repository as well. Do not assume a push here deploys the website.
