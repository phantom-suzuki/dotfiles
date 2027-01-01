# Codex のモデルと effort の選び方

この文書は、Claude Code が Codex を呼ぶときに使う、モデルと reasoning effort の選び方の正本です。
Claude Code は、Codex を呼ぶたびに、モデルと effort を明示します。

## 適用範囲

Codex を使うのは、Slack の調査と画像生成だけです（2027-01-01 の決定。委譲先の判定は `SKILL.md`）。

| 用途 | モデルと effort |
|---|---|
| Slack の閲覧・検索・過去メッセージの調査 | `gpt-5.6-terra` × `medium` を出発点にする。複数のチャンネルや長い期間をまたぐ、検索範囲が広い調査は `high` にする |
| 画像生成 | 選ばない。`gpt-image-2` を使う別の経路で、`codex-imagegen` スキルが担当する |
| ユーザーが「Codex でやって」と名指しで指示した作業 | `gpt-5.6-terra` × `medium` を出発点にする。失敗のやり直しが高くつく作業（設計を伴う実装、データ移行、認証・権限・課金まわりの変更、原因が分からないバグの調査）は `gpt-5.6-sol` × `high` にする |

`gpt-5.6-terra` を出発点に置くのは、サブスクの利用枠を守るための、この運用固有の判断です。OpenAI 公式は、effort は `medium` を出発点にし、課題が求める分だけ上げるよう勧めています。`xhigh` は既定にしません。

2027-01-01 に、実装の委譲に向けた内容（4 段のモデルの選び分け、effort の上げ下げの条件、消費の目安）を外しました。Git の履歴に残っています。

## モデルを指定するときの注意

- モデル ID はフル ID で指定します。Codex プラグインが解釈するエイリアスは `spark` の 1 つだけです。
- Codex で使う文脈の広さは、GPT-5.6 系が 272k です（API の長文脈設定はこれと別枠）。
- 前世代の `gpt-5.5` / `gpt-5.4` / `gpt-5.4-mini` は、再現性の検証で世代を固定したいとき以外は使いません。
- **GPT-6 Astra（`gpt-6-astra`）**は、2026-09-03 に公開された最上位モデルです。文脈は 1.05M トークンで、effort は `low`〜`max` に対応します。プラグイン経由では `xhigh` までです。単価は 100 万トークンあたり入力 10 ドル、出力 50 ドルで、`gpt-5.6-sol` の約 2.5 倍です。既定のルーティングには入れず、ユーザーが明示して指示したときだけ使います。

## 呼び出し方

Claude Code は毎回モデルと effort を明示します。Agent ツールで `subagent_type: "codex:codex-rescue"` を呼び、プロンプトの先頭に指定を置きます。

```
--model gpt-5.6-terra --effort medium --background
（ここから タスク / コンテキスト / 制約 / 完了条件 の本文）
```

対話から呼ぶ場合は、`/codex:rescue --model gpt-5.6-terra --effort medium <本文>` を使います。

**なぜ毎回明示するのか**: Codex プラグインは、ユーザーが明示しない限りモデルと effort を指定しません。未指定のまま走らせると、`~/.codex/config.toml` の既定値に落ちます。既定値は依頼内容を見ない固定値なので、重い依頼には足りず、軽い依頼には過剰になります。

`config.toml` の値は、指定漏れが起きたときの保険と位置づけます。

## 失敗したときの昇格

まず、失敗の原因を分けます。中断・権限エラー・ネットワーク不調のような環境の要因なら、モデルを上げずに原因を取り除き、同じ設定でもう一度試します。止まったときの手順は `~/.claude/docs/codex-monitoring.md` にあります。Codex の出力が力不足だったときだけ、次の表に従って上げます。

| 今の設定 | 次に試す設定 |
|---|---|
| `gpt-5.6-terra` × `medium` | `gpt-5.6-terra` × `high` |
| `gpt-5.6-terra` × `high` | `gpt-5.6-sol` × `high` |
| `gpt-5.6-sol` × `high` | Codex をやめて、自分で引き取る |

やり直すたびに、依頼文に足りなかった情報を足します。設定を上げるだけで、同じ依頼文を投げ直しません。

## 出典

- モデル一覧・各モデルの既定 effort・対応する effort の段・文脈長: 実機の `~/.codex/models_cache.json`（利用可能モデルの一覧。Codex CLI 0.153.4、2026-09-08 取得）
- プラグインが受け付ける effort とモデルのエイリアス: Codex プラグインの `scripts/codex-companion.mjs`（`VALID_REASONING_EFFORTS` と `MODEL_ALIASES`。v1.0.6。許容 effort は前版と同じ）
- 「モデルと effort はユーザーが明示しない限り指定しない」: 同プラグインの `agents/codex-rescue.md`
- `medium` を出発点にする推奨、effort 各段の使いどき、API での `gpt-5.6` が `gpt-5.6-sol` を指すこと: OpenAI Model guidance <https://developers.openai.com/api/docs/guides/latest-model>（2026-09-04 参照）
- `gpt-5.6-sol` と `gpt-5.6-terra` の位置づけ: GPT-5.6 の発表 <https://openai.com/index/gpt-5-6/>（2026-09-04 参照）
- GPT-6 Astra の位置づけと API モデル情報: OpenAI の発表 <https://openai.com/index/gpt-6-astra/>、API モデルページ <https://developers.openai.com/api/docs/models/gpt-6-astra>（2026-09-08 参照）
- API の単価（GPT-6 Astra と `gpt-5.6-sol` の比較）: OpenAI の料金表 <https://developers.openai.com/api/docs/pricing>（2026-09-04 参照）
