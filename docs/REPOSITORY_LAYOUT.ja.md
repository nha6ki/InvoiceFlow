# フォルダ整理後の起動・移行

## 変更点

- アプリ本体：ルートのPythonファイル → `invoiceflow/`
- 画面素材：HTML・JavaScript → `invoiceflow/web/`
- 自動テスト：`test_*.py` → `tests/`
- Docker定義：`Dockerfile.review` → `deploy/Dockerfile.review`

DB、原本PDF・画像、抽出結果、確認・送信履歴は移動・初期化しません。`--db`、`--id`、`--input` 等のオプションとHTTPエンドポイントは従来のままです。

## 起動コマンド

リポジトリ直下で実行します。使用するPython環境はこれまでと同じものを使えます。

| 用途 | 新しいコマンド |
|---|---|
| 通常の画面 | `python -m invoiceflow.review_ui --db review.sqlite` |
| Sheets送信付きの画面 | `python -m invoiceflow.review_sheets_ui --db review-public.sqlite --port 8765` |
| 送信プレビュー | `python -m invoiceflow.send_to_sheets --db review-public.sqlite --id 1` |
| 実際に送信 | `python -m invoiceflow.send_to_sheets --db review-public.sqlite --id 1 --send` |
| PDF・画像の抽出 | `python -m invoiceflow.extract_invoice --input data/example.pdf` |
| 参照PDFの取得 | `python -m invoiceflow.workflow fetch` |
| 全テスト | `python -m unittest discover -v` |
| 一つのテストモジュール | `python -m unittest tests.test_transcription -v` |

`review-public.sqlite` は既存の公開サンプル用DBを使う例です。実際に使っているファイルを指定してください。DBが別フォルダにある場合は絶対パスを指定します。新しいDBを作る必要はありません。

起動中の旧サーバーはCtrl+Cで停止してから再起動してください。

```bash
cd "$HOME/projects/invoice-workflow-public"
"$HOME/projects/invoice-workflow/.venv/bin/python" \
  -m invoiceflow.review_sheets_ui \
  --db review-public.sqlite \
  --port 8765
```

## 手元だけにある補助スクリプト

この変更はGit管理済みファイルが対象です。未追跡のスクリプトやテストは削除も移動もしません。古いモジュール名をimportする手元の補助スクリプトでは、次のように変更してください。

```python
# Before
import review_flow as flow
from vision_backend import evaluate

# After
from invoiceflow import review_flow as flow
from invoiceflow.vision_backend import evaluate
```

例：手元の `import_prepared_reviews.py` が `import review_flow as flow` を使用している場合は更新が必要です。`prepare_invoice_review.py` など、今回移動していない独自モジュールへのimportは変えません。テストのmock先も `review_flow.some_function` から `invoiceflow.review_flow.some_function` のように変更します。

未追跡ファイルをまとめてGitに追加しないでください。追加する補助スクリプトの配置・依存関係・テストは別途確認します。

## 個人サイトとの関係

公開済みサイトのファイルはこのパッチでは変更しません。個人サイト側の同期スクリプト等が本リポジトリの旧パスを参照している場合は、次回同期前に参照先とパッケージの読み込み方法を更新してください。Python本体だけを旧来どおり平置きコピーすると相対importが解決できません。`invoiceflow/` 一式と必要なデータを保持して読み込む構成が必要です。
