# 確認済みの請求書をGoogle Sheetsへ送る

公開デモはCSV出力のみです。以下はローカル環境の操作です。

## 1. Google Sheetsとn8nの設定（最初の1回）

既存のInvoicesシートの列は削除せず、末尾に次の5列を追加します。

```text
confirmed_by	confirmed_at	confirmation_note	snapshot_sha256	payment_status
```

`approved_by`、`approved_at`は既存列として残します。

n8nのGoogle Sheetsノードで列一覧を読み直し、次を設定します。

- Operation：Append or Update Row
- Column to match on：record_key（既存の設定を維持）
- Values to Send：既存項目に加えて、下表を設定
- OptionsのValue Input Modeが選べる場合はRAW（文字列を数式として評価しない設定）

| シート列 | Expression |
|---|---|
| confirmed_by | `{{ $json.body.confirmed_by }}` |
| confirmed_at | `{{ $json.body.confirmed_at }}` |
| confirmation_note | `{{ $json.body.confirmation_note }}` |
| snapshot_sha256 | `{{ $json.body.snapshot_sha256 }}` |
| payment_status | `{{ $json.body.payment_status }}` |
| approved_by | `{{ $json.body.approved_by }}` |
| approved_at | `{{ $json.body.approved_at }}` |

WebhookはRespondをWhen Last Node Finishes、Response DataをFirst Entry JSONにします。Publishで保存します。新しい送信ではapproved_by/approved_atは空欄になります。確認は発注照合の承認や支払承認を意味しないためです。旧承認履歴はローカルDBに残ります。

## 2. ローカルの画面を起動

```bash
cd "$HOME/projects/invoice-workflow-public"
"$HOME/projects/invoice-workflow/.venv/bin/python" -m invoiceflow.review_sheets_ui --db review.sqlite --port 8765
```

http://localhost:8765 を開きます。既に同じポートで起動している場合は、その端末でCtrl+Cを押してから起動します。

1. 請求書を選び、原本と入力値を比較し、必要な修正をします。
2. 確認者・メモを入力し、チェックを付けて「確認してCSV出力」を押します。
3. 確認後に現れる「Google Sheetsへ送信」を押します。
4. 「送信確認済み」と、Sheetsの対象行・確認者・確認日時を確認します。

CSV出力だけではSheetsに書き込みません。発注書がなくても原本との確認が済めば送信できます。照合承認済みの旧データも、初回は原本との確認操作が必要です。

## コマンドから送信する場合

`--id`は画面のレビューIDです（旧版の台帳IDではありません）。

```bash
python3 -m invoiceflow.send_to_sheets --db review.sqlite --id 1
python3 -m invoiceflow.send_to_sheets --db review.sqlite --id 1 --send
```

1行目はプレビューだけです。2行目は実際に送信します。画面と同じ確認条件・送信履歴を使います。旧方式の台帳送信は明示的な`--ledger-id`オプションに残しています。通常は使用しません。

## 再送と履歴

同じレビューの再送・修正後の送信は同じrecord_keyを使い、既存行を更新します。初回は従来同様に仕入先・請求書番号からキーを作ります。請求書番号がない場合は元の抽出データからキーを作るため、同じ内容の無番号請求書を別取引として扱う場合には注意が必要です。

修正すると確認が無効になるため、再確認前は送れません。送信中はDBの更新をロックします。送信値と結果を新しいtranscription_deliveriesテーブルに保存し、旧sheets_deliveriesの履歴は保持します。

タイムアウトや応答不一致は「結果未確認」です。書き込み済みの可能性があるため、n8nのExecutionsとSheetsを確認してから同じレビューを再送してください。HTTP 200だけを成功とは判定せず、請求書・確認情報の応答一致を確認します。この一致はn8nからの応答確認であり、Google Sheetsへの別途読み取り検証ではありません。

送信するのは請求書のヘッダーと確認情報です。明細はCSVで出力でき、今回のSheets更新では送信しません。
