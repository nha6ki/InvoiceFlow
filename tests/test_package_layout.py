"""Regression checks for CLI, runtime paths and packaged UI assets."""
from contextlib import closing
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import urlopen

from invoiceflow import review_flow, review_ui, review_sheets_ui, workflow
from invoiceflow.paths import PROJECT_ROOT, WEB_ROOT


class PackageLayoutTests(unittest.TestCase):
    def test_runtime_paths_stay_at_repository_root(self):
        self.assertEqual(PROJECT_ROOT, Path(__file__).resolve().parents[1])
        self.assertEqual(workflow.DATA, PROJECT_ROOT / 'data')
        self.assertEqual(review_ui.ROOT, PROJECT_ROOT)
        self.assertEqual(review_sheets_ui.ROOT, PROJECT_ROOT)
        self.assertEqual(WEB_ROOT, PROJECT_ROOT / 'invoiceflow' / 'web')

    def test_cli_modules_accept_help(self):
        for module in ('workflow', 'extract_invoice', 'review_flow', 'review_ui',
                       'review_sheets_ui', 'send_to_sheets', 'vision_eval',
                       'vision_backend', 'scan_eval', 'evaluate_saved_invoice',
                       'replay_layout_eval'):
            with self.subTest(module=module):
                result = subprocess.run([sys.executable, '-m', 'invoiceflow.' + module, '--help'],
                                        cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('usage:', result.stdout)

    def test_web_assets_do_not_depend_on_runtime_data_root(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db = root / 'review.sqlite'
            with closing(review_flow.connect(db)):
                pass
            with patch.object(review_ui, 'ROOT', root):
                server = review_sheets_ui.server(db, 0)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = f'http://127.0.0.1:{server.server_port}'
                    with urlopen(url) as response:
                        page = response.read().decode()
                    self.assertIn('Invoice Review', page)
                    self.assertIn('Google Sheets', page)
                    self.assertNotIn('__TOKEN__', page)
                    with urlopen(url + '/review_source.js') as response:
                        self.assertEqual(response.read(), (WEB_ROOT / 'review_source.js').read_bytes())
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()

    def test_hosted_tree_loads_without_root_python_files(self):
        # Mirror Docker COPY paths without requiring a Docker daemon.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(PROJECT_ROOT / 'invoiceflow', root / 'invoiceflow',
                            ignore=shutil.ignore_patterns('__pycache__'))
            shutil.copytree(PROJECT_ROOT / 'fixtures', root / 'fixtures')
            code = '''import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from invoiceflow import public_review
from invoiceflow.paths import PROJECT_ROOT, WEB_ROOT
assert PROJECT_ROOT == Path(sys.argv[1])
assert "Invoice Review" in public_review.public_html()
assert (WEB_ROOT / "review_source.js").is_file()
public_review.seed(PROJECT_ROOT / "test.sqlite")
'''
            result = subprocess.run([sys.executable, '-I', '-c', code, str(root)],
                                    cwd=root, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
