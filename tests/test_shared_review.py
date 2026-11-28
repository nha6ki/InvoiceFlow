from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from invoiceflow import review_ui as ui
from invoiceflow import public_review
class SharedReviewTests(unittest.TestCase):
    def test_shared_intro_and_controls(self):
        local=ui.render_html()
        public=public_review.public_html(browser=True)
        for page in (local,public):
            self.assertEqual(page.count('<h2>請求書を確認してCSV出力</h2>'),1)
            self.assertIn('review_source.js?v=shared-1',page)
            self.assertIn('showPublicSource(current.sample_source??current.input_origin,current.id)',page)
            self.assertIn('id="confirm-transcription"',page)
            self.assertNotIn('onclick="load()"',page)
            self.assertNotIn('__REVIEW_MODE__',page)
        self.assertIn('ローカルDB',local)
        self.assertNotIn('15件のサンプル',local)
        self.assertIn('15件のサンプル',public)
        self.assertIn('<summary>請求書を追加</summary>',local)
        self.assertNotIn('<summary>請求書を追加</summary>',public)
        self.assertIn('再読み込みや言語切替で初期状態',public)

    def test_local_origin_does_not_guess_qwen(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ui,'ROOT',Path(tmp)):
            # safe_path's default is bound at import, so use an explicit safe-path stub.
            with patch.object(ui,'safe_path',side_effect=ValueError('unavailable')):
                self.assertEqual(ui.input_origin('qwen.stream.jsonl',7,None)['data_kind'],'saved_data')

if __name__=='__main__':unittest.main()
