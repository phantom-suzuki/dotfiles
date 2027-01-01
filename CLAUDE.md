# dotfiles — chezmoi ソースディレクトリ

このリポジトリは chezmoi で管理する dotfiles のソースディレクトリ。
ここでの編集が `chezmoi apply` で `~/` 配下に展開される。

## chezmoi 命名規約

| プレフィックス | 意味 | 例 |
|--------------|------|-----|
| `dot_` | `.` で始まるファイル/ディレクトリ | `dot_config/` → `~/.config/` |
| `private_dot_` | パーミッション 0700 のドットディレクトリ | `private_dot_claude/` → `~/.claude/` |
| `executable_` | 実行権限を付与 | `executable_statusline.sh` → `statusline.sh` (chmod +x) |
| `symlink_` | シンボリックリンク | `symlink_dot_zlogin` → `~/.zlogin` (symlink) |
| `.tmpl` サフィックス | Go template として処理 | `dot_gitconfig.tmpl` → `~/.gitconfig` |

## テンプレートファイル

Go template 構文（`{{ .variable }}`）を使用するファイル:

| ソース | ターゲット | 変数 |
|--------|-----------|------|
| `dot_gitconfig.tmpl` | `~/.gitconfig` | `{{ .name }}`, `{{ .email }}` |
| `dot_zshrc.tmpl` | `~/.zshrc` | なし（将来のマシン分岐用に `.tmpl` 維持） |
| `.chezmoi.toml.tmpl` | `~/.config/chezmoi/chezmoi.toml` | `promptStringOnce` で初回入力 |
| `private_dot_claude/settings.json.tmpl` | `~/.claude/settings.json` | `data.claude.*`（省略時は default 値。下表参照） |
| `run_once_install-packages.sh.tmpl` | (実行のみ) | `{{ .chezmoi.sourceDir }}` |

変数は `~/.config/chezmoi/chezmoi.toml` で定義:

```toml
[data]
    name = "phantom-suzuki"
    email = "you@example.com"
```

### Claude Code settings の上書き変数（`data.claude.*`）

`private_dot_claude/settings.json.tmpl`（`~/.claude/settings.json` を生成する chezmoi テンプレート）のマシン固有・個人固有になり得る値は、`data.claude.*` で上書きできる。`[data.claude]` を書かなければ**現行 main の設定と同一の JSON** が生成される（後方互換）。任意キー（effortLevel / disable1m / autoCompactWindow）は未定義ならキー自体を出力しない。なお 1M 無効化・effort=medium 固定を default にする案（PR #32）は不採用のため、default には採用していない（判断記録は Issue #22）。

| 変数 | 意味 | default |
|------|------|---------|
| `data.claude.model` | モデル名 | `claude-opus-5-5[1m]`（2026-09-25 に変更） |
| `data.claude.effortLevel` | reasoning effort | 未設定（キー非出力 = ハーネス既定） |
| `data.claude.modelSettings` | モデルごとの effort | Fable 5.1 は `high`、Opus 5 は `medium`（Opus 5.5 は未設定 = ハーネス既定） |
| `data.claude.defaultMode` | 許可モードの既定 | `auto`（2026-09-25 に `acceptEdits` から変更） |
| `data.claude.autoMode` | auto mode の判定ルール（environment / allow / soft_deny） | 未設定（キー非出力）。値はマシンごとに chezmoi.toml へ書く。書き方は `private_dot_claude/docs/auto-mode.md`。リポジトリの settings からは読まれない |
| `data.claude.mcpServers` | （効かない）settings.json の `mcpServers` は Claude Code に読まれない（2026-10-09 に `claude mcp list` で確認） | 空のままにする。全セッション共通の MCP は `claude mcp add -s user` で `~/.claude.json` に登録する。Playwright MCP は 2026-10-09 から user スコープ（`npm i -g @playwright/mcp` を node で直接起動・1 セッション約 60MB） |
| `data.pocTriage.repo` | PoC フィードバック突き合わせの対象リポジトリ（ホームからの相対パス）。`~/.local/bin/poc-feedback-triage` が参照する | 未設定（スクリプトは何もしない）。スキル本体は対象リポジトリの `.claude/skills/poc-feedback-triage/` にある |
| `data.harness`（節そのもの） | harness（無人の仕事の起動と点検のツール。正本は autonomous-harness リポジトリ）を使うパソコンに、`[data.harness]` の 1 行を書く。書くと、ツールを取り込み、設定のファイルを作り、適用のたびに定期実行を同期する（`harness sync`）。同梱の仕事（発言の取り込みなど）は、どのパソコンでも同じ相対パスにあるので、場所を書く必要は無い | 未設定（ツールを取り込まない。設定のファイルとリンクは管理の外に置き、手で置いたものも消さない） |
| `data.harness.enabled` | `false` にして適用すると、harness が作った定期実行を全部外す（やめるときは、こうしてから節を消す） | `true` |
| `data.harness.extraDefinitions` | そのパソコンだけで動かす仕事の定義（`*.job.json`）の場所の一覧。`~` から書く。ワイルドカードも書ける | 空（同梱の仕事だけ） |
| `data.harness.launchdPrefix` | harness が作る定期実行のラベルの接頭辞。ラベルは `<接頭辞>.<仕事の名前>` になる | `com.h-suzuki` |
| `data.harness.checkSchedule` | 点検（`harness check --notify`）の予定。`Hour = 9` `Minute = 0` のように書く | 毎日 9:00 |
| `data.claude.disable1m` | 1M コンテキスト無効化（`"1"`=無効 / `"0"`=有効） | 未設定（キー非出力 = 1M 有効） |
| `data.claude.autoCompactWindow` | auto-compact のコンテキスト窓 | 未設定（キー非出力） |
| `data.claude.autoCompactPct` | auto-compact 発火閾値 % | `30`（1M 前提の値） |
| `data.claude.disableAutoCompact` | 自動 compact の停止（`"1"` で `DISABLE_AUTO_COMPACT` を出力。手動の `/compact` は使える） | 未設定（キー非出力 = 自動 compact 有効） |
| `data.claude.sandbox` | Bash サンドボックス一式（`enabled` / `excludedCommands` / `network` / `filesystem` を TOML のテーブルで） | 未設定（キー非出力 = サンドボックス無効）。許可ドメインや書き込み先がマシンごとに違うため |
| `data.claude.sessionEndCommand` | セッション終了時に実行するコマンド（会話ログの取り込みなど） | 未設定（`SessionEnd` フック非出力）。コマンドのパスがマシン固有のため |
| `data.claude.additionalDirectories` | 作業ディレクトリ外で常に読み書きを許す場所の配列 | 未設定（キー非出力） |
| `data.claude.agentPushNotifEnabled` | プッシュ通知（`true` で出力） | 未設定（キー非出力） |
| `data.claude.theme` | 配色テーマ（例: `"dark-ansi"`） | 未設定（キー非出力 = ハーネス既定） |

マシンごとに変えたいときは `~/.config/chezmoi/chezmoi.toml` の `[data.claude]` に値を書く（例は `.chezmoi.toml.tmpl` のコメント参照）:

```toml
[data.claude]
    effortLevel = "medium"
    disable1m = "1"
    autoCompactWindow = "200000"
    autoCompactPct = "65"
```

> **注意（1M と auto-compact の依存）**: `disable1m = "1"`（1M 無効 = 200k 運用）にする場合、`autoCompactWindow` / `autoCompactPct` も 200k 前提の値（例: 200000 / 65）へセットで合わせること。default の `autoCompactPct = 30` は 1M 有効前提の値。詳細は `settings.json.tmpl` 内の `{{/* */}}` コメントに記載。

## 外部リポジトリ

`.chezmoiexternal.toml` で管理:
- `~/.zprezto` — [sorin-ionescu/prezto](https://github.com/sorin-ionescu/prezto)（recursive clone）
- `~/.local/share/mac-performance-tuning` — Mac の負荷対策のツール（private。SSH で取る。1 週間ごとに pull）
- `~/.local/share/autonomous-harness` — 無人の仕事の起動と点検のツール（private。SSH で取る。1 週間ごとに pull）。`data.harness` を書いたパソコンだけが取り込む。すぐに更新したいときは `chezmoi apply -R`

## ファイル編集フロー

```bash
# 通常のファイル → ソースを直接編集して apply
vim dot_config/wezterm/appearance.lua
chezmoi apply

# テンプレートファイル → .tmpl を編集して apply
vim dot_gitconfig.tmpl
chezmoi apply

# 新規ファイル追加
chezmoi add ~/.config/some/new-config.toml
# → ソースに自動配置される

# 差分確認（apply 前に必ず実行）
chezmoi diff

# ドライラン
chezmoi apply --dry-run
```

## コミット規約

- Conventional Commits: `feat:` / `fix:` / `refactor:` / `chore:`
- 件名は英語、72文字以内
- 例: `feat: add telescope keymap for nvim`, `fix: correct starship worktree indicator`

## 管理対象外（.chezmoiignore）

`README.md`, `LICENSE`, `Brewfile`, `Brewfile.lock.json`, `CLAUDE.md` はデプロイ対象外。

## 注意事項

- **ターゲットファイル（`~/.config/...` 等）を直接編集しない** — 次回 `chezmoi apply` で上書きされる
- シンボリックリンクファイル（`symlink_dot_z*`）の中身はリンク先パスの文字列
- `private_dot_claude/settings.json` には認証トークンは含まれないが、パーミッション設定に注意
