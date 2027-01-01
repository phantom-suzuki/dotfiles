---
name: context-recall
description: 過去の自分の決定・判断の理由・好みを、手元の記録（~/.local/share/autonomous-harness/context）から引く。「前にどう決めたっけ」「なぜそうしたんだっけ」「以前の方針は」と聞かれたとき、または過去の決定を前提に作業を進めるときに使う。
---

# Skill: context-recall

本人が Claude Code に話した言葉と打合せは、`~/.local/share/autonomous-harness/context/`（手元だけの記録。スクリプトは autonomous-harness リポジトリで管理し、中身は Git に入れない）に毎日貯まる。過去の決定を思い出す必要があるときは、推測せずにここから引く。

## 記録の構成

| 場所 | 中身 |
|---|---|
| `summary/` | 1 日ごとの要約。節は「その日の作業 / 決めたこと / 判断の理由と好み / 宿題と保留」 |
| `raw/` | 本人の発言と打合せの原文。書き換えない |
| `judgment/approved.md` | 本人が承認した判断軸。判断軸として使ってよいのは、このファイルだけ |

## 手順

1. 要約から探す。語は 1〜2 個に絞る

   ```bash
   python3 ~/.local/share/autonomous-harness/context/tools/recall.py <語> [<語>] [--section 決めたこと] [--since YYYY-MM-DD]
   ```

2. 使う前に、見つかった日付の原文を確かめる。要約は AI が作ったもので、読み違いがありうる。表示は既定で 1 件 300 字までなので、`--width` で広げる

   ```bash
   python3 ~/.local/share/autonomous-harness/context/tools/recall.py <語> --raw --since <日付> --until <日付> --width 2000
   ```

3. 答えるときは日付を添え、「その時点の決定」として伝える。いまのコードや設定と食い違うときは、いまの状態を優先し、食い違いを伝える
4. 見つからなければ、語を言い換えて 2 回まで探す。それでも無ければ「記録に無い」と伝える。推測で埋めない

## 守ること

- 記録には、個人名や金額が含まれる。中身を Issue・PR・コミット・外部サービスへ書き写さない。作業に要る結論だけを使う
- `judgment/candidates.md`（判断軸の候補）は、承認前の候補。決まりとして扱わない
- `~/.local/share/autonomous-harness/context/` が無い環境では、記録が無いことを伝えて終える
