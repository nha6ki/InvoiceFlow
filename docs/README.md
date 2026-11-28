# ドキュメント一覧

初めて使う場合は [READMEの導入手順](../README.md#start-locally-wsl--linux)から始めてください。
原本との転記確認、発注照合、支払承認は別の判断です。現在の標準操作は「確認してCSV出力」で、ローカル環境ではその後に任意でSheetsへ送信できます。支払承認・送金は実装していません。

## 使う・運用する

| 目的 | 資料 |
|---|---|
| ローカル画面の起動と日常操作 | [起動と操作](OPERATIONS.ja.md) |
| PDF・PNG・JPEGを抽出 | [書類入力](DOCUMENT_INPUTS.ja.md) |
| 確認状態・修正・CSVの仕様 | [転記確認と出力](TRANSCRIPTION.md) |
| n8nのノードとSheets列を設定 | [Google Sheets連携](N8N.md) |
| 旧環境から確認済みデータの送信へ更新 | [確認済み請求書の送信](SHEETS_CONFIRMED.ja.md) |
| 修正履歴とドラフトの扱い | [ドラフト修正](DRAFT_CORRECTIONS.ja.md) |

## 照合・評価を調べる

| 目的 | 資料 |
|---|---|
| 分割請求・受領累計の三者照合 | [三者照合デモ](THREE_WAY.ja.md) |
| 親子明細・情報行の扱い | [明細構造](LINE_STRUCTURE.ja.md) |
| 品目名・説明欄の境界と評価上の制約 | [明細境界](DETAIL_BOUNDARIES.ja.md) |
| 保存済みの抽出結果を再評価 | [保存済み結果の評価](SAVED_EVALUATION.ja.md) |
| 過去の検証結果と適用範囲 | [検証記録](VALIDATION.md) |

実験資料の結果や手順は記録時点のものです。現行画面の標準操作はREADMEと運用手順を参照してください。抽出完了や小数正規化後の差分ゼロは、支払承認や未知の帳票に対する精度保証を意味しません。

## 開発・保守

- [構成・責務・生成データ](ARCHITECTURE.md)
- [フォルダ整理後の起動・移行](REPOSITORY_LAYOUT.ja.md)
- [テストとCI](TESTING.md)
- [変更の進め方](../CONTRIBUTING.md)

公開デモとプロジェクトページは[個人サイトのリポジトリ](https://github.com/nha6ki/nha6ki.github.io/tree/redesign-astro/site)で管理します。このリポジトリの更新だけでは個人サイトは更新されません。
