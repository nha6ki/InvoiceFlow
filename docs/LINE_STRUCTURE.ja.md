# UC12の親子明細と欠損単価

公開サンプル `UC12_F202600025_SOUS-LIGNE_EXTENDED_FX.pdf` の原本を確認しました。

| 行 | 種別 | 親行 | 品目 | 単価 | 税抜明細額 |
|---|---|---|---|---|---|
| 1 | GROUP | なし | LIVRE-JOUET | 25.00 | 500.00 |
| 2 | DETAIL | 1 | LIVRE | 10.00 | 200.00 |
| 3 | DETAIL | 1 | JOUET | 15.00 | 300.00 |
| 4 | INFORMATION | なし | CADEAU | 空欄 | 0.00 |

原本PDFでは4行目の単価欄が空欄です。埋め込みXMLにも当該単価要素がありません。抽出結果には `null` が必要です。1行目500と内訳の200・300を足すと二重計上になります。PDFの税抜合計は500、税額80、税込合計580 EURです。

## 構造を保持する抽出

```bash
python3 -m invoiceflow.extract_invoice \
  --input data/UC12_F202600025_SOUS-LIGNE_EXTENDED_FX.pdf \
  --line-structure \
  --reference-pdf data/UC12_F202600025_SOUS-LIGNE_EXTENDED_FX.pdf \
  --output vision-results-structure
```

`--line-structure` は通常の明細項目に `description`、`line_type`、`parent_line_id` を追加します。行IDには番号、行種別には印字されたGROUP・DETAIL・INFORMATION、親行IDには印字された参照番号を要求します。種別と親行の記載がない場合は `null`、単価が空欄なら `null` とします。名前内部のハイフンを機械的に削除する処理は行いません。

`--reference-pdf` はFactur-Xの埋め込みXMLを推論後の評価に使います。モデルにはページ画像のみを渡します。`report.json` の `differences` は未補正の差分、`decimal_normalized_differences` は小数カンマ正規化後の差分です。正規化で親子関係・単価の欠損・品目名を修正することはありません。生成ごとに新しいフォルダへ保存するため、以前の結果との比較ができます。

## 発注台帳なしで原本を確認

UC12に対応する実際の発注台帳は用意されていません。抽出結果の確認用に `--review-only` を指定できます。

```bash
python3 -m invoiceflow.review_flow --db review-uc12.sqlite ingest \
  /path/to/invoice.stream.jsonl --review-only --decimal-comma
python3 -m invoiceflow.review_ui --db review-uc12.sqlite --port 8767
```

`http://localhost:8767` で対象の請求書を開きます。「原本から抽出した明細構造」には元のモデル出力の種別・親行・説明・単価を表示します。欠損値は「—」で表示します。抽出が間違っている場合は、原本との相違を履歴とともに確認できます。

承認判定には以下の制限があります。

- 発注台帳のないレビューは `purchase_order_unavailable` により承認を停止します。
- 種別や親行情報のある請求書は `unsupported_line_structure` により承認を停止します。古い出力の `1 GROUP`、`2 DETAIL #Parent: 1` なども検出します。
- 元の抽出結果に構造情報があれば、訂正JSONからその項目を削除しても承認は停止します。構造の誤抽出を承認可能な状態に戻す操作は、この変更の対応範囲に含めていません。
- 通常明細の既存の照合・承認は継続して利用できます。

親子構造を考慮した発注・受領照合、税計算、親子行のどちらを数量消費の対象にするかの業務ルールは今後の実装対象です。この段階では構造を保持し、通常明細としての誤承認を防ぎます。

## 検証

公開サンプルXMLの構造、空欄単価、抽出リクエスト、追加項目の型、親行の差分評価、原本由来の構造情報を消した場合の承認拒否、発注なしレビューを自動テストします。ブラウザテストでは構造表の表示と承認停止を確認します。自動テストのモデル応答は固定データです。実際のQwen出力は上のコマンドで別途検証してください。
