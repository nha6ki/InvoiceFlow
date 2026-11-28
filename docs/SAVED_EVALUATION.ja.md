# 保存済み抽出結果の二段階評価

`evaluate_saved_invoice.py` は保存済み invoice.json と評価用 Factur-X PDF を比較します。
推論・承認・DB更新は行いません。既存の report.json は出力先に指定しないでください。

- raw_differences: 名称、説明、構造、数値を項目別に評価。
- decimal_normalized_differences: 既存の小数正規化後の項目別差分。
- combined_text_rows: 同じ行位置の品目名と説明を ` - ` で連結して比較。空白の連続だけをまとめます。大文字小文字、アクセント、句読点、語順は変更しません。
- status: 未補正の厳密比較で決定。補助比較が一致しても pass に変更しません。

補助比較は、名称と説明を結合して抽出した場合を識別する限定的な診断です。
意味の同一性や品目の同一性、承認可能性を証明しません。異なる項目境界が同じ連結文字列になる場合があります。
行数が違う場合は余分な行と不足した行を不一致として表示します。行の並べ替えはしません。

## 実行例

```bash
python3 -m invoiceflow.evaluate_saved_invoice \
  --prediction vision-results-structure/対象フォルダ/invoice.json \
  --reference-pdf data/UC12_F202600025_SOUS-LIGNE_EXTENDED_FX.pdf \
  --output vision-results-structure/対象フォルダ/text-evaluation.json
```

## 次の独立した検証

UC13_F202600037_EN16931_FX.pdf を同じ設定で抽出し、同じ評価器で比較します。
UC12とともに開発中に確認済みの帳票なので、未知帳票への汎化性能の検証とは呼びません。
UC2のPDF/PNG/JPEG比較は入力形式の試験であり、独立した3帳票として数えません。
BASICWLのように参照XMLが明細を含まない帳票を、この明細評価の成功率には混ぜません。
その場合は明細の独立した正解作成か、ヘッダー限定評価が必要です。

公開記載では、対象帳票数、評価範囲、未補正差分、数値正規化後差分、補助比較を分けます。
今回の追加だけでは公開デモやポートフォリオは更新されません。
