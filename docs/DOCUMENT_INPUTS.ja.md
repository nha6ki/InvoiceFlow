# PDF・PNG・JPEGの抽出と原本レビュー

`extract_invoice.py` はローカルOllamaへ画像を渡し、請求書をJSONに抽出します。PDFは全ページをページ順に画像化します。PNG・JPEGはEXIFの向きを反映し、透明部分を白に合成します。長辺は既定で2048pxに収めます。スキャンPDFも同じ画像経路を使います。

## 導入

リポジトリ直下で実行します。既存の仮想環境を使用できます。

```bash
python3 -m pip install -r requirements.txt
```

PDF変換には `pdftoppm`（Ubuntuの `poppler-utils`）が必要です。Ollamaで `qwen3.5:9b-q8_0` を利用できる状態にしてください。

## 一つの書類を抽出

```bash
python3 -m invoiceflow.extract_invoice \
  --input data/UC2_F202500004_00-INV_20250701_EN16931_FX.pdf \
  --output vision-results-inputs \
  --model qwen3.5:9b-q8_0
```

`--input` にPNG・JPG・JPEGのパスも指定できます。各実行は別の出力フォルダを作り、以下を保存します。

- `original.pdf`、`original.png` または `original.jpg` などの原本コピー
- `invoice.stream.jsonl` と `invoice.json` のモデル出力
- `invoice.source.json` の原本ファイル名・SHA-256・ページ数
- `report.json` の設定・処理時間・実行結果

`extracted` は抽出処理が終了した状態です。正解との比較には、独立に確認したJSONを `--reference path/to/reference.json` で指定します。正解データは推論終了後に読み込みます。評価には既存の `vision_backend.evaluate` を使用します。

既定のページ上限は16です。超過したPDFは全体をエラーにします。`--max-pages` で変更できます。複数ページでコンテキストが不足する場合は、モデルとGPUメモリに合わせて `--num-ctx` を調整してください。出力が途切れた場合は失敗として記録し、`--num-predict` を調整して再実行します。ページ数への対応と明細抽出の正確さは、それぞれ実書類で検証が必要です。

## 最初の比較実験

UC2とUC12を異なるレイアウトの入力として使い、UC2のPNG・JPEG版も処理します。次の画像2件はPDFと同一書類の形式比較です。

```bash
python3 -m invoiceflow.workflow fetch
mkdir -p data/input-formats
pdftoppm -f 1 -singlefile -r 200 -png \
  data/UC2_F202500004_00-INV_20250701_EN16931_FX.pdf \
  data/input-formats/uc2
pdftoppm -f 1 -singlefile -r 200 -jpeg \
  data/UC2_F202500004_00-INV_20250701_EN16931_FX.pdf \
  data/input-formats/uc2

for document in \
  data/UC2_F202500004_00-INV_20250701_EN16931_FX.pdf \
  data/UC12_F202600025_SOUS-LIGNE_EXTENDED_FX.pdf \
  data/input-formats/uc2.png \
  data/input-formats/uc2.jpg
do
  python3 -m invoiceflow.extract_invoice --input "$document" --output vision-results-inputs || break
done
```

この4入力では、2種類のレイアウトと3種類のファイル形式を検証します。実際に撮影・スキャンされた書類、傾きや影のある写真、複数ページの実請求書は、その後の検証対象です。

## Invoice Reviewで原本と比較

結果はプロジェクト内の `vision-results*` フォルダに置いてください。

```bash
python3 -m invoiceflow.review_ui --db review-inputs.sqlite --port 8766
```

`http://localhost:8766` を開き、対象の `invoice.stream.jsonl` を選んで取り込みます。対応する発注JSONがなければ発注書なしを選択できます。画面の原本PDFまたは画像と入力欄を比較します。原本コピーのハッシュが変わった場合は表示を停止します。必要な訂正を行い、確認者・メモとチェックを入力して「確認してCSV出力」を押します。発注照合は別工程です。

UC2には `fixtures/po-uc1.json` が対応します。UC12用の発注情報は別途用意する必要があります。発注情報がない段階では抽出結果と原本を比較してください。同一の抽出JSONの再取込は既存の重複防止処理により同じレビューに統合され、最初に取り込んだ原本への参照を保持します。入力形式別の抽出結果・原本コピーは実行フォルダに残ります。

## 検証範囲

自動テストでは画像の向き・透明部分、2ページPDFの順序、破損画像、原本照合、原本配信、出力打切りを確認します。モデル応答はテスト用に置き換えています。`RUN_BROWSER_TEST=1` では画像表示と転記確認・CSV出力もブラウザで確認します。実際のQwenによる精度・時間は上記コマンドを手元の環境で実行して測定します。

従来の `python -m invoiceflow.vision_eval --file ...` は公開サンプルの評価用として利用できます。PDFページ準備は新しい入力処理を共用し、従来のDPIと画像サイズを維持します。
