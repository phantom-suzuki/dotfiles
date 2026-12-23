# Codex CLI 設定・Effort 運用ルール

Codex CLI (`~/.codex/`) の設定管理方針と reasoning effort の使い分けの正本。

## dotfiles 管理方針

| 対象 | 実体 | chezmoi 管理 | 理由 |
|---|---|---|---|
| Codex 共通指示 | `~/.codex/AGENTS.md` | ✅ `dot_codex/AGENTS.md` | クリーン・ポータブル。委譲時のグローバル指針 |
| ポータブル設定 seed | `~/.codex/config.seed.toml` | ✅ `dot_codex/config.seed.toml` | model / effort / features / agents の 4 設定のみ切り出し |
| config 本体 | `~/.codex/config.toml` | ❌ 管理外 | 大半が Codex.app の自動生成・マシン固有（下記） |
| 認証情報 | `~/.codex/auth.json` | ❌ 管理外 | 秘密情報。dotfiles に絶対に入れない |

### config.toml を丸ごと追跡しない理由

`~/.codex/config.toml` はポータブルな設定が `model` / `model_reasoning_effort` / `[features]` の **3 つだけ**で、残りは Codex.app が自動管理する内容:

- `[projects.*]` … 各リポの絶対パス + trust_level（起動のたび自動蓄積）
- `notify` / `[mcp_servers.node_repl]` … `/Applications/Codex.app/...` のパス・SHA256・app バージョン（別マシンで動かない）
- `[marketplaces.*]` / `[plugins.*]` / `[notice]` … timestamp・ローカルキャッシュパス（常時 churn）

丸ごと `chezmoi add` すると `chezmoi diff` が常時差分まみれになり、かつマシン固有パスが別マシンで有害になるため、ポータブルな 3 設定だけを `config.seed.toml` として切り出している。新マシンでは Codex.app に config.toml を自動生成させた後、seed の値を手で反映する。

## AGENTS.md のスコープ（グローバル + プロジェクト階層）

Codex は AGENTS.md を「グローバル + プロジェクト階層」で読み込み、近い方が後勝ちで上書き連結する。

| 層 | パス | 役割 |
|---|---|---|
| グローバル | `~/.codex/AGENTS.md`（`dot_codex/AGENTS.md`） | 全プロジェクト共通の委譲実行指針 |
| プロジェクト階層 | repo root から cwd までの各ディレクトリの `AGENTS.md`（順に連結） | リポジトリ固有・サブディレクトリ固有の規約 |

- 競合したら **cwd に近い側が優先**（近い方が後勝ち）。
- 読み込み合計サイズは `project_doc_max_bytes`（config.toml、デフォルト 32KiB）で制御する。
  グローバル AGENTS.md は Codex の context 上限を意識して短く保ち、固有規約はプロジェクト側に置く。
- config 全体の優先順位（概略）: `CLI/--config` が最優先、次いで profile / project スコープ、
  その下に user（`~/.codex/config.toml`）、最後に defaults。公式ドキュメントは完全な全順序を明示
  しておらず、profile と project の上下も確定ではない（2026-07 再検証）。上書きが効かないときは
  `--config` 明示で回避する。project スコープは provider / auth / notification / profile 選択 /
  telemetry 等のマシンローカルなキーを上書きできない点に注意。

## Codex 拡張機構（skills / hooks / MCP）

Codex は Claude Code の拡張機構に 1:1 対応する仕組みを公式に持つ（Issue #14 の調査）。

| Claude Code | Codex 相当 | 要点 |
|---|---|---|
| CLAUDE.md | `AGENTS.md` | グローバル + プロジェクト階層（root→cwd 連結）・近い方が後勝ち・`project_doc_max_bytes` で制御 |
| skills（SKILL.md） | 実体は `.agents/skills`（repo / `$HOME/.agents/skills` / `/etc/codex/skills` / 同梱）。config.toml は `[[skills.config]]` で enable/disable のみ | frontmatter の description で自動トリガ。※ config.toml の `[skills]` で SKILL.md 本体を管理するわけではない |
| hooks | `hooks.json` / inline `[hooks]` | SessionStart / PreToolUse / PermissionRequest / PostToolUse / PreCompact / PostCompact / UserPromptSubmit / SubagentStart / SubagentStop / Stop の 10 イベント。**`type=command` のみ実行**（prompt / agent は parse されるが skip） |
| MCP | `[mcp_servers]` | stdio / streamable HTTP、`enabled_tools`/`disabled_tools` の allow/denylist、`default_tools_approval_mode` |

### dotfiles 化ステータス（Issue #14 で更新）

- **AGENTS.md / seed（model・effort・features）**: dotfiles 化済み（`dot_codex/`）。
- **hooks**: dotfiles 化済み（`dot_codex/hooks/` の `block-codex-direct.py` / `cleanup.sh` /
  `notify.py` と `dot_codex/hooks.json.tmpl`）。`hooks.json` のマシン固有な絶対パスは
  `{{ .chezmoi.homeDir }}` で抽象化し、レンダリング結果が実機の `hooks.json` と一致することを検証済み。
  マシン固有のフックは、`chezmoi.toml` の `[data.codex.extraHooks]` で足せる。
  イベント名ごとに `command` と `timeout`（省略時 5）を並べる。書き方は `.chezmoi.toml.tmpl` のコメント例を見る。
- **skills**: 収録済み（`dot_agents/skills/`）。Claude 側 skills の丸ごとコピーはやめ、Codex 単体で
  意味を持つ 3 個（codex-account / db / terraform-apply-recovery）だけを選び、Codex 向けの短い
  description に書き直して置く。GPT-6 Astra 向けの公式推奨「スキルは少なく、description は
  『いつ使う / 何を解く / いつ使わない』だけ」に従った（2026-09-08）。
- **MCP**: config.toml 本体は管理外（`node_repl` は Codex.app 生成の絶対パス・SHA256・app バージョン
  を含みマシン固有）。ポータブルに移植したいサーバー（chrome-devtools / playwright）だけを
  `config.seed.toml` のコメントサンプルとして残し、新マシンで config.toml へ手で反映する。

## 領域別分担（Codex ⇔ Claude）

得手不得手は領域で分かれる（Issue #14 の deep-research。ベンチは短サイクルで順位が動くため
着手時に再確認する）。判定の正本は `task-delegation` スキルの「領域別の得手不得手」節。

- **Codex 優位（T2 委譲に寄せる）**: 自律ターミナル実行 / Web リサーチ / 音声入出力 / 画像生成（gpt-image 系）。
- **Claude 優位（統括セッション側で扱う）**: ComputerUse（PC 操作）/ ブラウザエージェント操作 / 図表・ビジョン読解 / 対話・設計議論・ADR。
- **拮抗**: コーディング精度（SWE-Bench 系は未決着）→ 通常の Tier 判定に従う。

### 2026-07 再検証メモ（Issue #14）

領域別の**優劣の向きはおおむね維持**。ただし主語となるモデル世代が更新され、一部で差が縮小した:

- **モデル世代の更新**: 比較の主語は「Opus 4.8 / GPT-5.5」ではなく「Fable 5 / Mythos 5（Claude 側、6/9）
  ⇔ GPT-5.6 Sol/Terra/Luna（OpenAI 側、7/9）」で考える。分担表はモデル非依存で書いてあるため骨子は不変。
- **差の縮小（要注意）**: 自律ターミナル実行・Web リサーチの Codex/GPT 優位は継続だが差が縮小（Terminal-Bench
  で Claude 側が 83 台へ上昇）。拮抗に近づいた可能性があり、委譲の費用対効果は着手時に再確認する。
- **ブラウザエージェント**: 旧「Claude 明確優位」は scaffold 込み評価が主流化して判定困難になった。
  base モデル単体の優劣は断定しない。
- **音声入出力**: GPT が成熟で優位だが、Fable 5 に native 音声出力の主張あり（SEO ブログ発、一次情報未確認）。
  音声を重視する委譲判断の前に Anthropic 公式で裏取りする。
- **数値の性質**: 領域別スコアの多くは vendor 自己申告 + SEO ブログ再掲で確定順位ではない。「向き」として扱う。

## モデル選択（GPT-5.6 系）

2026-07-09 に GPT-5.6 が登場し、Codex で `sol` / `terra` / `luna` の 3 モデルが使える。
**ChatGPT サブスク認証（`auth_mode = chatgpt`）でも 3 モデルすべて使える**ことを 2026-07-14 に
実挙動で確認し、2026-09-08 に Codex CLI 0.153.4 で再確認した。

- **既定は `gpt-5.6-terra`**（バランス型）。委譲パスの常用モデル。
- **`gpt-5.6-sol`**（旗艦）は既定にしない。やり直しが高くつく作業だけ、都度 `--model gpt-5.6-sol` で指定する（判定基準の定義は `codex-routing.md`）。
- **`gpt-5.6-luna`**（高速・安価）は軽い機械的作業向け。
- 消費の目安は「`gpt-5.6-sol` は `gpt-5.6-terra` の約 2 倍、`gpt-5.6-luna` は約 10 分の 1」。固定比率は置かない（入力と出力で比が変わるため）。単価の実数と基準日は `codex-routing.md` の「消費の目安」を参照。
- モデル ID は **フル ID で指定する**。Codex プラグインのエイリアスは `spark` → `gpt-5.3-codex-spark` の 1 つだけ。
- OpenAI API では `gpt-5.6` が `gpt-5.6-sol` を指すエイリアスとして存在する。Codex プラグインは 5.6 系のエイリアスを解釈しないため、混同しない。
- 依頼内容ごとのモデルと effort の選び方は `~/.claude/skills/task-delegation/references/codex-routing.md`（ルーティング表）が正本。

### effort の対応範囲

モデル自身が対応する effort と、Codex プラグイン経由で指定できる effort は一致しない。プラグイン経由で使えるのは `none` / `minimal` / `low` / `medium` / `high` / `xhigh` の 6 段で、対話 UI の `max` / `ultra` は指定できない。

| モデル | モデル自身の対応範囲 | 実際に指定できる範囲 |
|---|---|---|
| `gpt-5.6-sol` | `low`〜`ultra` | `low`〜`xhigh` |
| `gpt-5.6-terra` | `low`〜`ultra` | `low`〜`xhigh` |
| `gpt-5.6-luna` | `low`〜`max` | `low`〜`xhigh` |
| `gpt-5.3-codex-spark` | `low`〜`xhigh` | `low`〜`xhigh` |
| `gpt-6-astra` | `low`〜`max` | `low`〜`xhigh` |

右の列は、モデルとプラグインの両方が受け付ける範囲である。`none` と `minimal` はプラグインの検証を通るが、モデル一覧に記載が無いため範囲から外してある。

出典は実機の `~/.codex/models_cache.json`（利用可能モデルの一覧。Codex CLI 0.153.4・2026-09-08 取得。モデル一覧には `gpt-6-astra` が加わった）と、Codex プラグインの `scripts/codex-companion.mjs` 内の `VALID_REASONING_EFFORTS`。

### 履歴の訂正（重要）

リリース初日（2026-07-09）は「`gpt-5.6-sol` は ChatGPT アカウントでは非対応」という 400 エラーが
あった（GitHub Issue #31905、not planned クローズ）。これはロールアウト初日の挙動で、
**Codex.app を build 26.707.72221 に更新後は sol もサブスク認証で通る**。旧メモの「サブスクで
sol 不可」は現在は誤り。過去に ChatGPT 認証で 400 になった `gpt-5` / `gpt-5.3-codex` の記録は、
あくまでそれらのモデル固有の話であり、5.6 系には当てはまらない。

### モデル固定箇所の一覧（現行: 2026-09-09 時点）

新マシンへ反映するときは、この表の値を使う。次の節の 2026-07-14 の表は履歴で、値は古い。

| 場所 | 現在の pin | 追従方針 |
|---|---|---|
| `config.toml` / `config.seed.toml` の `model` / `model_reasoning_effort` | `gpt-6-astra` / `medium` | 委譲パスの既定。ここで消費を調整 |
| `config.seed.toml` の `[agents] enabled` | `false` | サブエージェントを無効化（理由は「reasoning effort 制御マップ」の 2026-09-09 の段落） |
| self-review `scripts/codex-review.sh` | `-c model=`（default `gpt-5.6-terra`、`CODEX_REVIEW_MODEL` で上書き可）、effort `high` 固定 | 2026-07-14 から変更なし |
| peer-review `scripts/codex-review.sh` | `-c model=`（default `gpt-5.6-terra`、`CODEX_REVIEW_MODEL` で上書き可）、effort は既定 `high`（diff 2,000 行超で `medium`） | 0.153.4 からモデル未指定時の組み込み既定が `gpt-6-astra` になったため明示（2026-09-08） |
| review-doc / review-adr `scripts/codex-review.sh` | model 未指定 + `--ignore-user-config` | codex 組み込み既定に追従（0.153.4 以降は `gpt-6-astra`。`--full-auto` は 0.147.0 で削除されたため外した） |
| codex-imagegen | `gpt-image-2`（画像モデル） | テキストモデルとは別領域。対象外 |

### モデル固定箇所の一覧（履歴: 2026-09-04 時点）

以下は 2026-09-04 時点の記録で、現行値ではない。

| 場所 | 現在の pin | 追従方針 |
|---|---|---|
| `config.toml` / `config.seed.toml` の `model` / `model_reasoning_effort` | `gpt-5.6-terra` / `medium` | 指定漏れ時の保険 |
| self-review `scripts/codex-review.sh` | `-c model=`（default `gpt-5.6-terra`、`CODEX_REVIEW_MODEL` で上書き可） | `--output-schema` 順守を実挙動で確認済み（2026-07-14）。terra を既定として使用 |
| peer-review `scripts/codex-review.sh` | `-c model=` で明示（既定 `gpt-5.6-terra`。環境変数 `CODEX_REVIEW_MODEL` で上書き） | 0.153.4 からモデル未指定時の Codex 組み込み既定が `gpt-6-astra` になったため |
| codex-imagegen | `gpt-image-2`（画像モデル） | テキストモデルとは別領域。対象外 |

- 実機の `~/.codex/config.toml` は `gpt-5.6-sol` / `high` へずれていた。2026-09-04 に seed の値（`gpt-5.6-terra` / `medium`）へ戻した。
- Claude Code は委譲時にモデルと effort を毎回明示する。よって `config.toml` の値は指定漏れ時の保険と位置づける。

### CLI を更新したときの注意

- Codex CLI 0.147.0 で `codex exec --full-auto` は削除された。代替は `--sandbox workspace-write` であり、review-doc と review-adr のスクリプトからは外した。
- Codex CLI 0.150.0 から、`[projects]` で信頼していないディレクトリでは、そのリポジトリの `AGENTS.md` を読まない。新しいリポジトリへ委譲する前に、`config.toml` の `[projects]` に登録されているかを確認する。
- Codex プラグインは Claude Code セッションごとに `codex app-server` を常駐させる。CLI を更新しても、更新前に起動したセッションは古いバイナリを使い続けるため、更新後は Claude Code セッションを立ち上げ直す。

### GPT-6 Astra 向けの整理（2026-09-08）

- Astra を明示して使うときは、`~/.codex/config.toml` の `[profiles.astra]`（model = `gpt-6-astra`、effort = `medium`）を選び、対話 CLI では `codex --profile astra` で起動する。Claude Code の Codex プラグインはプロファイルを使わないため、`--model gpt-6-astra --effort medium` を渡す。
- `[features]` の `context_management = { experimental_mode = true }` を、対話セッションの試行として有効にした。この設定は Astra 以外のモデルには効かない。
- スキル一覧（skills catalog）を 109 件から 63 件に減らした。config.toml で `enabled = false` にしたプラグインは次の 2 群。重複: mationinc 側の scrum-penguin / tameny-base、claude-plugins-official の skill-creator。アプリ系: documents / pdf / spreadsheets / presentations / template-creator / sites / visualize。Google Drive 連携プラグインは `[plugins]` の無効化が効かなかったため、`[[skills.config]]` で 5 スキルを個別に無効化した。この結果、一覧内の各スキル説明は 72 文字で切り詰められなくなり、最長 180 文字まで全文が載る。
- メモリ機能（`[memories] use_memories`）の効果を、同じプロンプト・同じ作業ディレクトリで計測した。初回入力は有効時 27,748 トークン、無効時 24,459 トークン。差は 3,289 トークン（約 12%）で、メモリの指示文は 13,697 文字。対話セッションでの利点を優先し、メモリ機能は有効のままにする。
- Astra は完了条件が無いと途中で止まる、または必要以上に続ける。委譲プロンプトの「完了条件」は必須とする（task-delegation スキルの v8）。
- 2026-09-09 にサブエージェント（spawn_agent / send_message / wait_agent 等）を無効化した。設定は `[features] multi_agent = false` と `[agents] enabled = false` の 2 つである。公式の設定リファレンスに載っている 2 キーを使い、`multi_agent_v2 = false` は v2 固定モデルで無視されるため使わない。無効化後のスレッドではサブエージェント用ツールの説明が消え、初回入力は 27,757 トークンから 24,908 トークンに減った。サブエージェントが要る作業は、Claude Code 側の Agent で並列化する。

## reasoning effort 制御マップ

`model_reasoning_effort` は **呼び出しパスによって config.toml を尊重するか無視するかが分かれる**。effort を変えても効かない／意図せず重い、という混乱を避けるための制御マップ。

### config.toml を尊重するパス

- **委譲パス**（task-delegation の T2 default 委譲、`/codex:rescue`）: codex-companion → `codex app-server` 経由。`app-server.mjs` の `spawn("codex", ["app-server"])` に `--ignore-user-config` が **付かない** ため config.toml を **尊重する**。companion は `--effort` 未指定時 `effort: null` を渡し、app-server が config.toml の default（現状 `medium`）にフォールバックする。**ここがレート消費の本丸**（実行量が多い）。

### config.toml を無視するパス

- **review 系スキル**（peer-review の `codex-review.sh`、self-review の `codex exec`）: `--ignore-user-config` を付けるため config.toml を **無視する**。effort を狙った値にするには `-c model_reasoning_effort=<x>` の **明示指定が必須**（`-c` は CLI 明示なので `--ignore-user-config` があっても効く）。既定は質優先で `high`。ただし **diff が大きいときはスクリプトが自動で `medium` へ落とす**（下記のレート予算ガード）。

### レート予算ガード（review 系、2026-07-28 導入）

大きな diff を `high` で流すと、1 回で数百万トークンを消費する。これを避けるため、両スクリプトが変更行数を見て effort を切り替える。

| スキル | 行数の測り方 | 閾値の環境変数 | 既定 |
|---|---|---|---|
| self-review | stdin の diff を `wc -l` | `SELF_REVIEW_DIFF_LIMIT` | 2000 行 |
| peer-review | `gh pr view` の additions + deletions | `PEER_REVIEW_DIFF_LIMIT` | 2000 行 |

`CODEX_REVIEW_EFFORT` を設定すると自動判定を止めて値を固定できる（両スキル共通）。

2026-09-08 に、既定モデルを GPT-6 Astra、reasoning effort を medium に変更した。Astra の公式既定 Effort は medium である。手元の実測（2026-09-06〜09-08）では、Astra の high はキャッシュ対象外の入力トークン数が gpt-5.6-sol 系の約 3.4 倍だった（1 セッションあたり）。Fast モードは消費が標準の 2.5 倍になるため、`[features]` の `fast_mode = false` で明示的にオフにしてある。high 以上は、複雑な設計や、失敗した作業を再評価するときだけ、都度指定する。

2026-09-09 にサブエージェントを無効化した。設定は `[agents] enabled = false`（公式 Subagents ドキュメント https://learn.chatgpt.com/docs/agent-configuration/subagents の正式キー）と、補助として `[features]` の `multi_agent = false` / `multi_agent_v2 = false` である。背景として、モデル定義（`~/.codex/models_cache.json`）で gpt-6-astra は `multi_agent_version = v2` かつ `multi_agent_reasoning_effort = xhigh` を持ち、親を medium にしても子は xhigh で動く。2026-09-08 の実測では、Astra の子セッションが親の約 3 倍の非キャッシュ入力を使った。`[features]` の旗だけではモデル定義に上書きされる報告（GitHub Issue #31097、0.148.0 時点）があるため、`[agents] enabled` を主にした。有効性はセッションログの `turn_context.multi_agent_version` が `disabled` になることで確認する。

## Claude Code の auto mode からの委譲と、連携ツールの事前承認

Claude Code の Codex プラグイン（`codex-companion.mjs`）は Codex を `approval_policy = never` で起動する。承認が要るツールは自動で承認されるのではなく拒否される。連携ツール（Slack / Google Drive など）を委譲先の Codex に使わせるには、`config.toml` でツール単位に事前承認する。

```toml
# Slack（slack@openai-curated プラグイン）。app id は ~/.codex/cache/codex_apps_tools/*.json の
# connector_id、<tool> は同じファイルの tool.name（MCP 名。"slack." の接頭辞付き）。
# 接頭辞なしの slack_send_message_draft では照合されず拒否された（2026-09-29 実測）。
[apps.asdk_app_69a1d78e929881919bba0dbda1f6436d.tools."slack.slack_send_message_draft"]
approval_mode = "approve"   # 2026-09-29 下書き保存。同日 18:2x に Claude Code からの委譲で保存できることを確認
[apps.asdk_app_69a1d78e929881919bba0dbda1f6436d.tools."slack.slack_send_message"]
approval_mode = "approve"   # 2026-09-29 送信（ユーザー判断）。予約送信・編集・削除・リアクションは対象外
```

`approval_mode` の値は `auto` / `prompt` / `writes` / `approve`。公式の設定リファレンスは `writes`（読み取り専用でないツールだけ確認する）しか説明していないが、同梱プラグイン `codex-app-tools/.mcp.json` が既定を `approve`、投稿系のツールだけ `prompt` にしている構成から、`approve` が「事前承認（確認なしで実行）」、`prompt` が「毎回確認」と読める。

Claude Code 側では auto mode の判定が、この委譲を "Create Unsafe Agents" や "Auto-Mode Bypass" として止めることがある。`~/.config/chezmoi/chezmoi.toml` の `[data.claude.autoMode]` に、Codex のサンドボックスと事前承認の仕組みを `environment` で説明し、`allow` で委譲と Slack の書き込みを許可している。詳細は `~/.claude/docs/auto-mode.md`。

`config.toml` は chezmoi の管理外（上の「config.toml を丸ごと追跡しない理由」）なので、変更したら `.bak` を残し、この節にも書く。

## 実務上の含意

- Codex のレートが急増したら、まず**委譲時に `gpt-5.6-sol` や `high` 以上を選んだ回数**を疑う。Claude Code はモデルと effort を毎回明示するため、消費を決めるのはルーティング表（`codex-routing.md`）の判定である。次に `config.toml` の値（`xhigh` だと最重）を確認する。ここが効くのは明示指定を忘れた呼び出しと、Codex を直接使う対話セッションである。seed の値も合わせて更新する。
- review 系の effort を変えたいときに config.toml をいじっても効かない。該当スクリプトの `-c model_reasoning_effort=` を直接編集するか、`CODEX_REVIEW_EFFORT` を設定する。
- 運用方針は「委譲はルーティング表に従う、レビュー系は既定 high・巨大 diff だけ medium へ自動降格」のメリハリ（2026-06-04 導入 = dotfiles PR #7、2026-07-28 にレート予算ガードを追加、2026-09-04 に委譲側をルーティング表基準へ変更）。実装は `~/.claude/skills/peer-review/scripts/codex-review.sh` と `~/.claude/skills/self-review/scripts/codex-review.sh` のインラインコメント参照。
- **週間上限は Codex Cloud の PR レビューとローカル委譲が同じ枠を共有する**。消費の実測手順は `~/.claude/skills/task-delegation/SKILL.md` の「レート予算の規律」節を参照。
- `401 Unauthorized: Missing bearer or basic authentication in header` は上限ではなく**ログイン切れ**である。`~/.codex/auth.json` の有無で切り分ける（詳細は `codex-account` スキルの「認証が切れているときの見分け方」節）。

## 関連

- `~/.claude/skills/task-delegation/SKILL.md` — T2 Codex 委譲の判定（委譲パスの effort はここ経由）。委譲体系の正本
- `~/.claude/skills/task-delegation/references/codex-routing.md` — Claude Code から Codex へ委譲するときのモデルと effort のルーティング表
- `~/.codex/AGENTS.md`（`dot_codex/AGENTS.md`）— Codex 側の委譲実行グローバル指針
- `~/.codex/config.seed.toml` — ポータブル設定の seed
