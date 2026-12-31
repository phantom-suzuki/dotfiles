---
description: ADR 以外の Markdown（README / ガイド / spec / RFC / 記事）を、可読性・前後整合・参照リンク・更新漏れの観点でレビューする。修正は提案のみ。「ドキュメントレビュー」「ガイドを見て」のときに使う。
argument-hint: "[doc-file-path-or-glob] [--skip-second] [--with-gemini] [--scope this|related]"
---

# Skill: /review-doc

## 概要

`review-adr` が単一 ADR の論理レビュー特化（合意済み記録の保護）であるのに対し、`review-doc` は **ADR 以外の通常 Markdown ドキュメント** を可読性・整合性の観点でレビューする。コードではなく文書を対象とし、修正は提案のみで自動編集しない。

| | self-review | peer-review | review-adr | **review-doc** |
|---|---|---|---|---|
| 対象 | コード（自分） | PR（他者） | ADR (.md, docs/adr/) | **通常 Markdown（自分）** |
| 修正 | 自動コミット | なし（PR 投稿） | なし（提案のみ） | **なし（提案のみ）** |
| 第 2 の意見 | 外部 LLM 1〜N | 外部 LLM 2 | 外部 LLM 1（オプション 0 or 1） | **新しいコンテキストの Claude 1 体（オプションで省略）** |
| 想定時間 | 3〜5 分 | 5〜8 分 | 1〜2 分 | **1〜3 分** |
| 観点 | 品質・バグ | 5 軸俯瞰 | 論理 5 軸 | **文書 4 軸** |

## パラメータ

| パラメータ | デフォルト | 説明 |
|-----------|----------|------|
| `doc-file-path-or-glob` | (省略可) | 対象ドキュメントのパス or glob。省略時は最新変更の Markdown を自動検出（`docs/adr/` 配下を除外） |
| `--skip-second` | false | L2（新しいコンテキストの Claude）をスキップする。50 行未満の小さな文書では既定でスキップする |
| `--with-gemini` | false | Gemini を追加（opt-in） |
| `--scope` | `this` | `this` = 対象ドキュメントのみ / `related` = 同ディレクトリ・親ディレクトリの関連ファイルもインデックス化（推奨） |

## 前提条件

- `--with-gemini` 指定時のみ `gemini` CLI が利用可能（Gemini は opt-in）
- `jq` がインストール済み

## 観点（4 軸固定）

| # | 観点 | 概要 |
|---|------|------|
| R | 可読性 | 見出し階層、段落構成、用語、対象読者の前提と認知負荷、冒頭の文脈提示 |
| C | 前後整合 | Step 番号、表の整合、同一文書内の矛盾、表現の揺れ |
| L | 参照リンク | リンク切れ、内部相対パス、Issue/PR/ADR 番号、外部 URL の妥当性 |
| U | 更新漏れ | 同ディレクトリの README / 目次、対比表、関連ガイド・spec の追従更新 |

**review-adr との棲み分けと観点の絞り込み**:
- ADR の論理一貫性・既存矛盾は review-adr に委ねる
- 表記レベルの細かい指摘（typo、リンク文字列）は初出のみ指摘し、繰り返さない

## 対象判定（ADR 除外ルール）

以下は本スキルの対象外:
- `docs/adr/` 配下の `.md` → **review-adr に誘導**
- README に近い軽量ファイル（< 50 行で見出しが 1〜2 個）→ 警告して続行可否を確認
- スキル/プラグインの SKILL.md → self-review もしくは skill-design の領域
- コードを含む PR の Markdown 部分のみをレビューしたい場合 → peer-review が PR 全体を見るほうが筋が良い

## 実行手順

### Step 0: 対象ドキュメント特定

1. `doc-file-path-or-glob` 引数が与えられていればそれを使用
2. 省略されている場合、以下から最新変更の Markdown を検出:
   ```bash
   git status --porcelain '*.md' | awk '{print $2}' | grep -v '^docs/adr/'
   git log -1 --name-only --pretty=format: -- '*.md' | grep -v '^docs/adr/'
   ```
3. 候補が複数ある場合は AskUserQuestion で選択を求める
4. 対象が `docs/adr/` 配下なら警告し、review-adr の起動を提案して終了

### Step 1: 関連ファイルインデックス（`--scope related` のみ）

対象ドキュメントの同ディレクトリ + 親ディレクトリの README / 目次を `grep` ベースで軽量走査:

```bash
DOC_DIR=$(dirname "$DOC_PATH")
# 同ディレクトリの他 .md（自身を除く、最大 10 件）
related=$(find "$DOC_DIR" -maxdepth 1 -name "*.md" ! -path "$DOC_PATH" | head -10)
# 親ディレクトリの README / 目次
parent_idx="$DOC_DIR/../README.md"
# 対象ファイル中で参照されている内部リンク
referenced=$(grep -oE '\[[^]]*\]\(([^)]+\.md)\)' "$DOC_PATH" | sed -E 's/.*\(([^)]+)\).*/\1/' | sort -u)
```

ファイル本文の Read は **対象ドキュメントのみ**。関連ファイルは見出し（`grep -E '^#'`）と先頭 30 行程度のみ抽出して矛盾検出する。

### Step 2: L1 Claude 文書レビュー

対象ドキュメントを Read で取得し、4 軸で評価する。

- 軸ごとに `findings` を列挙: `{axis, severity, title, description, suggestion}`
- severity: `must-fix` / `should-fix` / `nit`
- 関連ファイルとの整合は Step 1 のインデックスと突合
- 出力先: `/tmp/review-doc-l1.json`

### Step 3: L2 新しいコンテキストの Claude によるセカンドオピニオン（デフォルト、オプションで Gemini）

`--skip-second` でなければ、Agent ツールでサブエージェントを 1 体起こし、L2 として独立にレビューさせる。
狙いは「書いた本人でも L1 でもない、新しいコンテキストの目」を入れることである。

- **fork ではない、新しいサブエージェント**を使う。会話の履歴と L1 の指摘を渡さない（渡すと L1 と同じ見方に寄る）
- モデルは `sonnet` を指定する。文書のレビューは範囲が明確で軽い作業のため
- 回数は 1 回。L2 の指摘を受けて L2 をやり直すことはしない
- 依頼文に対象ドキュメントの本文を貼らない。パスを渡し、サブエージェント自身に Read させる
- サブエージェントにはファイルを編集させない

依頼文は次の形にする（`<...>` を埋める）:

```markdown
## タスク
<対象ドキュメントの絶対パス> を読み、文書のレビューをしてください。ファイルは編集しません。

## 観点
- 可読性 / 前後整合 / 参照リンク / 更新漏れ
- 既存ドキュメントや実装との矛盾（リポジトリ内を grep して確かめてよい）
- 関連ファイル（`--scope related` のときだけ）: <Step 1 で集めたパスの一覧>

## 出力形式
次の JSON だけを返してください。指摘が無ければ findings を空にします。
{
  "findings": [{"category": "must-fix|should-fix|nit", "axis": "R|C|L|U", "title": "...", "description": "...", "suggestion": "..."}],
  "overall_summary": "..."
}
```

返ってきた JSON は、スクラッチパッド配下（例: `review-doc-l2.json`）に Write で保存する。

`--with-gemini` 指定時のみ、Gemini を追加で実行する（opt-in）。Gemini が失敗しても L1 と L2 の経路で続行する。

```bash
PROMPT_FILE=$(mktemp)
{
  echo "## タスク"
  echo "以下の Markdown ドキュメントを 4 軸（可読性 R / 前後整合 C / 参照リンク L / 更新漏れ U）でレビューしてください。"
  echo "出力は JSON 形式の findings を返してください。"
  echo "---"
  echo "## 対象ドキュメント ($DOC_PATH)"
  cat "$DOC_PATH"
} > "$PROMPT_FILE"

cat "$PROMPT_FILE" | bash ~/.claude/skills/peer-review/scripts/gemini-review.sh \
  > /tmp/review-doc-gemini.json
```


L2 のサブエージェントが失敗した場合や、JSON を返さなかった場合は、L1 のみで続行し、その旨を結果に書く。やり直しはしない。

### Step 4: 統合と提示

L1 / L2 の `findings` を統合し、severity でソートしてユーザーに提示する。

- L2 の指摘は、提示する前に統括セッションが対象ドキュメントの該当箇所を開いて確かめる。確かめられない指摘は「未確認」と付けるか、外す

- 重複除去: 同一 axis + 同一対象は 1 件にマージ
- 出力フォーマット:
  ```
  [must-fix / R] 可読性: Step 5 と Step 6 の前提が逆転しており、読者が混乱する
    → Step 順序を入れ替えるか、明示的に「先に Step 6 を完了してから Step 5」と注記する
  ```
- **ファイル編集は実施しない**

### Step 5: 反映方針の対話

ユーザーに以下を提示し、判断を仰ぐ:

1. 各 finding について「反映する / 反映しない / 保留」を確認
2. 反映する場合のみ、Edit 候補を 1 件ずつ diff 形式で提示してから Edit を実行

レビュー結果は `/tmp/review-doc-summary.md` にも書き出し、後で参照可能にする。

## エラーハンドリング

| エラー | 原因 | 対応 |
|--------|------|------|
| 対象ファイルが ADR | `docs/adr/` 配下を指定 | review-adr に誘導して終了 |
| 対象が極小（< 50 行・見出し 1-2 個） | README 等の軽量ファイル | 警告し、続行可否を AskUserQuestion で確認 |
| L2 のサブエージェントが失敗 | エラー / JSON が返らない | L1 のみで続行し、結果にその旨を書く。`--with-gemini` 指定時のみ Gemini 結果を補助として利用 |
| 対象が複数候補 | git status が複数 .md を返す | AskUserQuestion で選択 |

## 注意事項

- **ファイル編集は提案のみ**: ドキュメントの自動編集は行わず、ユーザーの明示承認後に 1 件ずつ Edit
- **観点の絞り込み**: 表記・リンク切れの細部は初出のみに留め、本スキルは可読性・整合・更新漏れにフォーカス
- **対話型判断**: finding 一覧で「全部対応」ではなく、1 件ずつ判断を仰ぐ
- **`--scope related` の使い所**: 関連ファイルとの更新漏れ（同ディレクトリの README、対比表など）を検出したいとき
- **対象は ADR 以外の Markdown のみ**: ADR は review-adr、コード変更は self-review、他者 PR は peer-review

## 関連スキル

- `/review-adr`: ADR (.md, docs/adr/) 専用レビュー
- `/peer-review`: PR 全体の俯瞰レビュー（他者 PR）
- `/self-review`: コード変更のセルフレビュー（自分のブランチ）
- `/review-dispatch`: どのレビュースキルを使うか迷ったときの判定ガイド
