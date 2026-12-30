# AI Code Review Bot

Pull Request の変更差分を LLM でレビューし、**NullPointer・セキュリティ脆弱性・ロジックエラー**を行コメントで指摘する GitHub Actions ワークフローです。

人のレビューを置き換えるものではなく、一次スクリーニングを目的としています。

<!-- TODO: PR に行コメントが付いたスクリーンショットをここに追加 -->

## 主な特徴

- **差分のみをレビュー**：ファイル全文は送らず、トークン消費を抑えます。
- **機密情報への配慮**：`.env` や秘密鍵などのファイル、および秘密情報らしき内容を含む差分は API に送りません。
- **ノイズ抑制**：信頼度 0.6 未満の指摘は除外し、1 回あたり最大 10 件に絞ります。
- **CI を止めない**：API 障害などでレビューに失敗しても、ジョブは失敗扱いにしません。
- **連投しない**：再実行時は前回のボットコメントを整理し、サマリーを更新します。すべてのリクエストが失敗した場合は前回の結果を残します。

## 処理の流れ

```mermaid
flowchart LR
  A[PR 作成・更新] --> B[差分を取得]
  B --> C[機密ファイル除外<br>上限行数で切り詰め]
  C --> D[バッチ分割して<br>LLM に送信]
  D --> E[pydantic で検証<br>信頼度で絞り込み]
  E --> F[行コメントと<br>サマリーを投稿]
```

## 導入手順

1. 次のファイルを対象リポジトリにコピーします：`.github/workflows/review.yml`、`src/`、`prompt.yaml`、`requirements.txt`（必要に応じて `.reviewignore`）
2. **Settings → Secrets and variables → Actions** で Secret `LLM_API_KEY` を登録します。
3. Pull Request を作成します。

OpenAI 互換の別サービスを使う場合は、Variables に `LLM_BASE_URL` と `LLM_MODEL` を設定します。

## 設定

| 環境変数 | 既定値 | 内容 |
|---|---|---|
| `LLM_MODEL` | `gpt-4o-mini` | 使用モデル |
| `LLM_BASE_URL` | なし | 互換 API の URL |
| `LLM_OUTPUT_LANG` | `Japanese` | 指摘の言語 |
| `CONFIDENCE_THRESHOLD` | `0.6` | 信頼度の下限 |
| `MAX_ISSUES` | `10` | 最大指摘件数 |
| `MAX_TOKENS` | `1500` | 1 リクエストの出力上限 |
| `LLM_TIMEOUT` | `60` | タイムアウト（秒） |
| `LLM_JSON_MODE` | `1` | JSON mode 非対応の場合は `0` |
| `MAX_DIFF_LINES` | `500` | レビューする変更行数の上限 |

`LLM_MODEL`、`LLM_BASE_URL`、`MAX_DIFF_LINES` 以外を変更するには、`review.yml` の `env` に追記してください。

## 評価

バグあり 7 件、問題なし 3 件の計 10 サンプルで、検出率と誤検知率を計測します。

判定基準は「ファイルとカテゴリが一致し、行番号が期待範囲の ±2 行以内」です。

| モデル | 実施日 | 実行回数 | 検出率 | 誤検知率 | 平均トークン |
|---|---|---|---|---|---|
| 未計測 | - | - | - | - | - |

サンプル数が少ないため、結果は初期的な観察にとどまります。

```bash
pip install -r requirements.txt -r eval/requirements-eval.txt
export LLM_API_KEY=...
python eval/run_eval.py --runs 3
```

`--selftest` を付けると API を呼ばずに採点処理だけを確認できます（モデルの精度ではありません）。

## 設計判断

| 判断 | 理由 |
|---|---|
| プロンプトを `prompt.yaml` に外部化 | コードを変えずに改善・比較するため |
| 行番号が差分内にあるか投稿前に確認 | GitHub API の 422 エラーを避けるため。該当しない指摘はサマリーに記載 |
| 上限行数（既定 500 行）で切り詰め | コストと実行時間に上限を設けるため |
| `pull_request_target` を使わない | 外部コードの実行時に Secret が漏れるリスクを避けるため |

## 制限事項

- 同一リポジトリのブランチからの PR を対象とします（fork からの PR はスキップ）。
- 同一リポジトリの PR ではワークフローが PR 側のコードを実行するため、書き込み権限を持つメンバーを信頼する前提です。
- 上限（既定 500 行）を超えた部分はレビューされません。人によるレビューが必要です。
- 秘密情報の内容検知は一部のパターンのみで、漏えいを完全には防げません。
- `credentials*` などの除外パターンにより、通常のソースコードが除外される場合があります。
- 一部のリクエストだけが失敗した場合、該当ファイルの前回コメントも削除されます。
- すべての再試行が失敗したリクエストのトークン数は集計されません。

## 開発

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check src tests eval
python -m pytest -q
```
