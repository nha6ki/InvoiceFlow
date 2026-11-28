# 分割請求の三者照合デモ

発注明細ごとに、発注数と受領累計の小さい方から承認済み請求数量を引き、今回の請求に使える残数を求めます。単価は発注明細と一致している必要があります。承認時は最新の受領と承認済み数量をトランザクション内で再確認します。

## デモを開始

発注書、受領記録、抽出結果はすべて合成データです。このシナリオでは画像抽出を再実行せず、抽出後のJSONから照合を始めます。

リポジトリ直下で実行します。新しい一時DBを使います。

```bash
demo_dir="$(mktemp -d)"
demo_db="$demo_dir/review.sqlite"
po=fixtures/po-three-way.json
demo=fixtures/three-way
python3 -m invoiceflow.review_flow --db "$demo_db" receive "$demo/receipt-1.json" --po "$po" &&
python3 -m invoiceflow.review_flow --db "$demo_db" ingest "$demo/invoice-1.json" --po "$po" &&
python3 -m invoiceflow.review_flow --db "$demo_db" approve 1 --actor Demo --note "初回受領を確認" --confirmed-gross-total 400.00 &&
python3 -m invoiceflow.review_flow --db "$demo_db" ingest "$demo/invoice-2.json" --po "$po" &&
python3 -m invoiceflow.review_flow --db "$demo_db" approve 2 --actor Demo --note "受領残数を確認" --confirmed-gross-total 300.00
```

最初の請求は `registered`、2件目は `needs_review` になります。2件目の `reconciliation` に受領60、承認済み40、今回30、残数20、超過10が表示されます。

## 追加受領と再照合

同じ端末で追加受領を登録し、レビュー画面を開きます。

```bash
python3 -m invoiceflow.review_flow --db "$demo_db" receive "$demo/receipt-2.json" --po "$po" &&
python3 -m invoiceflow.review_ui --db "$demo_db" --port 8766
```

http://localhost:8766 で `DEMO-INV-002` を開き、「照合し直す」を押します。受領累計70、残数30、超過0を確認し、原本PDFの税込合計（デモの2件目は `300.00`）を専用欄に入力し、確認者と理由を添えて承認します。入力値が請求値と一致した場合にだけ登録されます。承認後も画面には承認時点の数量と参照した受領ID、承認済み請求書番号が表示されます。

## 対応範囲

- 発注・受領データはJSONで入力します。照合キーは仕入先・通貨・発注番号・発注内で一意な品目名です。
- 三者照合は `"matching": "three_way"` を指定した発注書で有効になります。既存のデモ用発注書は従来方式で扱います。同じ発注番号の旧方式による承認済み請求は自動移行しません。
- 分割請求の税込合計は発注全体の総額と比較しません。税込合計の原本確認は人が行い、確認額と通貨を承認履歴に残します。税額の自動検証、返品、値引き、受領の取消、発注の改訂は対象外です。
- このデモは承認までを扱います。Google Sheets送信は従来どおり別操作です。
