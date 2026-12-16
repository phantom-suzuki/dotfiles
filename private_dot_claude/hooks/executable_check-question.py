#!/usr/bin/env python3
"""PreToolUse hook: AskUserQuestion の質問文を点検し、伝わらない形なら差し戻す。

質問ダイアログは本文と切り離して表示される。そのため質問文が単独で意味を持たないと、
ユーザーは何を聞かれているのか分からないまま選択を迫られる。実測（2026-09-19、直近 7 日）では
質問 1,219 件のうち 258 件（21%）が説明のない `#番号` を含み、66 件が `#番号` から始まっていた。

差し戻す条件は次の 7 つ。いずれも質問文（question）が対象で、選択肢は対象外にする。
選択肢は短い語句で書く規律（communication-style.md）があり、そこまで縛ると書けなくなるため。

  1. 番号だけの主語         : `#123` に説明が無い
  2. 冒頭が番号か指示語     : 「#7001 の進め方は」「このドラフトで」
  3. 記号で語をつなぐ       : `→` `⇒` `←`
  4. 内輪語                 : docs/glossary/jargon.md の検出パターン
  5. 短すぎる               : 全角 20 文字未満は対象が特定できていない
  6. 「の」の連続           : 名詞を「の」で 4 回以上つないだ句（docs/japanese-writing-guide.md 原則 4。
                             規律は 2 回までだが、固有名（サイト名・ページ名）を含む句を
                             誤って止めないよう、フックは 4 回以上だけ止める）
  7. 一文が長すぎる         : 「。」で切った 1 文が 70 字を超える（同 原則 1。目安は 50〜60 字）
  9. 詰め込み（2026-10-29）  : 合計 100 字超・3 文以上・括弧の入れ子か 2 組以上・コードの識別子や作業の記号
                             （R1 / P2 / AC）・「〇〇さんは」の主語。差し戻しに合わせて語を足した結果、
                             「構成案（Bug（#914）の AC 更新と、新規 7 件）を、〇〇さんは…」のような
                             読めない質問になった。足すのではなく description / preview へ移させる
  8. 承認する本文が質問に無い: 文案・本文・文面などの語を含む質問（＝「この本文でよいか」）
                             なのに、どの選択肢にも `preview` が無い。ダイアログは直前の通常テキストより
                             先に表示されることがあり、「先に見せた版のまま」では本文がユーザーに届かない
                             （2026-10-29 のユーザー指摘。毎回起きていた）。8 だけは選択肢も見る

差し戻しの理由はモデルへ返り、書き直して再度呼び出せる。ユーザーの操作は要らない。
点検した内容は ~/.claude/state/question-lint.jsonl に記録する。
"""
import sys
import os
import re
import json
import datetime
import pathlib

# jargon.md の表から「| 内輪語 | `パターン` | 標準語 | 補足 |」を取り出す
ROW = re.compile(r"^\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]*)\|\s*$")
BACKTICKED = re.compile(r"^`([^`]+)`$")

# [#123](URL) の形になっていない裸の番号。直後に括弧書きの説明があるものは許す。
BARE_NUMBER = re.compile(r"(?<![\[\w/#])#(\d{2,6})\b(?!\s*[）)])")
LINKED_NUMBER = re.compile(r"\[#\d{2,6}\]\(")
# 冒頭の主語が番号・指示語・丸数字だけの形。丸数字は先頭の通し番号として実際に使われている。
HEAD_BAD = re.compile(
    r"^[\s　]*(?:[（(]?[①-⑳㉑-㉟⑴-⒇][\-‐–—ー]?\d*[）)]?[\s　]*)?"
    r"(?:#\d|この|その|あの|上記|下記|これ|それ)"
)
ARROW = re.compile(r"[→⇒←↔]")
INLINE_CODE = re.compile(r"`[^`\n]*`")
URL = re.compile(r"https?://\S+")

MIN_LEN = 20  # 文字数の下限。これを下回る質問は対象が書かれていない
# 名詞を「の」で 3 回以上つないだ句。「管理画面のパーマリンクの欄の Bug の確かめ」の形は読めない
NO_CHAIN = re.compile(r"(?:[^\s、。「」（）()のがをはにでとへ]{1,12}の){4,}[^\s、。「」（）()の]")
MAX_SENTENCE = 70  # 1 文の字数の上限。公用文の目安は 50〜60 字。条件を足すのではなく description へ移す
MAX_TOTAL = 100  # 質問文全体の字数の上限（空白を除く）。超えたら背景・構成を description / preview へ移す
MAX_SENTENCES = 2  # 文の数の上限。3 文以上は背景を書き込んでいる印
# 括弧の入れ子（「Bug（#914）の AC 更新と、新規 7 件）」）か、括弧が 2 組以上。詰め込みの印
NESTED_PAREN = re.compile(r"[（(][^（()）]*[（(]")
PAREN_GROUP = re.compile(r"[（(][^（()）]*[）)]")
MAX_PARENS = 1
# コードの識別子（snake_case / camelCase / ドット区切り）と作業の記号（R1 / P2 / AC / Step 3 / D1110）。言葉で呼ぶ
# \b は日本語と英字の間に境界を作らないので、前後が英数字でないことを条件にする（「設定値のcurrent_index」も拾う）
CODE_IDENT = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Za-z]+(?:_[A-Za-z0-9]+)+|[a-z]+[A-Z][A-Za-z0-9]+|[a-z]+\.[a-z]+\.[A-Za-z0-9.]+)(?![A-Za-z0-9_])")
WORK_LABEL = re.compile(r"(?<![A-Za-z0-9])(?:[RPD][0-9]{1,4}|AC|Step\s?[0-9]+)(?![A-Za-z0-9])")
# 「誰が」を書かせない。決めるのはユーザー自身なので主語は要らない
USER_SUBJECT = re.compile(r"ユーザーさんは|あなたは")
# 「この本文でよいか」を聞いている質問の印。本文を指す名詞だけにする（送信・投稿・起票のような動作の語は、日程の質問も拾うので入れない）
APPROVAL_WORDS = re.compile(r"文案|本文|文章|文面|メッセージ|返信文|ドラフト|下書き")
MIN_PREVIEW = 1  # preview が空でなければ本文とみなす（「承知しました。」のような短い本文も全文で承認できるように）


def load_jargon(glossary):
    """jargon.md から (内輪語, コンパイル済みパターン, 標準語) を読む。"""
    out = []
    try:
        text = glossary.read_text(encoding="utf-8")
    except Exception:
        return out
    for line in text.splitlines():
        m = ROW.match(line)
        if not m:
            continue
        term, pat_cell, standard = (m.group(i).strip() for i in (1, 2, 3))
        b = BACKTICKED.match(pat_cell)
        if not b:
            continue
        pattern = b.group(1)
        if pattern in ("—", "-", ""):
            continue
        try:
            out.append((term, re.compile(pattern), standard))
        except re.error:
            continue
    return out


def strip_noise(text):
    """コードとリンク先 URL を落とす。この中の語は点検の対象にしない。"""
    text = INLINE_CODE.sub(" ", text)
    text = URL.sub(" ", text)
    return text


def check(question, jargon):
    """質問文 1 件を点検し、問題があれば理由の一覧を返す。"""
    problems = []
    body = strip_noise(question)
    stripped = question.strip()

    if len(stripped) < MIN_LEN:
        problems.append(
            f"質問文が {len(stripped)} 文字しかない。"
            "対象の名前・誰が・何を決めるかを入れて書き直す"
        )

    if HEAD_BAD.match(stripped):
        problems.append(
            "質問文が番号か指示語で始まっている。対象の名前を主語にする"
            "（例:「#7001 の進め方は」→「Percona Toolkit を導入する Issue（#7001）の進め方は」）"
        )

    bare = [m.group(0) for m in BARE_NUMBER.finditer(body)]
    if bare and not LINKED_NUMBER.search(body):
        problems.append(
            f"説明の無い番号がある: {' / '.join(dict.fromkeys(bare))}。"
            "「何を指すか（#123）」の形で名前を添える"
        )

    if ARROW.search(body):
        problems.append(
            "記号（→ など）で語をつないでいる。質問文は文にして書く"
        )

    # 英字の前後の半角空白は句の切れ目ではないので落としてから数える
    chains = [m.group(0) for m in NO_CHAIN.finditer(re.sub(r"[ \t]+", "", body))]
    if chains:
        problems.append(
            "名詞を「の」で 4 回以上つないでいる: "
            + " / ".join(dict.fromkeys(chains))
            + "。動詞句に開く（例:「欄の Bug の確かめの段 1」→「欄で起きる Bug を確かめる手順 1」）"
        )

    long_sentences = [
        sen for sen in re.split(r"[。？?！!]", body) if len(sen.strip()) > MAX_SENTENCE
    ]
    if long_sentences:
        problems.append(
            f"1 文が {MAX_SENTENCE} 字を超えている（{len(long_sentences)} 文）。"
            "条件や背景を削って description / preview へ移す"
        )

    total = len(re.sub(r"\s", "", body))
    if total > MAX_TOTAL:
        problems.append(
            f"質問文の合計が {total} 字で {MAX_TOTAL} 字を超えている。"
            "質問文は「何を決めるか」だけにし、構成・条件・番号は description / preview へ移す"
        )

    sentences = [s for s in re.split(r"[。？?！!]", body) if s.strip()]
    if len(sentences) > MAX_SENTENCES:
        problems.append(
            f"{len(sentences)} 文ある。質問文は 1〜2 文にし、背景は直前のテキストか description に書く"
        )

    if NESTED_PAREN.search(body) or len(PAREN_GROUP.findall(body)) > MAX_PARENS:
        problems.append(
            "括弧が入れ子か 2 組以上ある。番号や補足を括弧で詰め込まず、質問文からは外して description へ移す"
        )

    idents = [m.group(0) for m in CODE_IDENT.finditer(body)]
    labels = [m.group(0) for m in WORK_LABEL.finditer(body)]
    if idents or labels:
        problems.append(
            "コードの識別子や作業の記号が質問文にある: "
            + " / ".join(dict.fromkeys(idents + labels))
            + "。言葉で呼ぶ（例:「current_index」→「続きの区間の番号」、「AC」→「受入基準」、「R1」→「凍結からの続行」）"
        )

    if USER_SUBJECT.search(body):
        problems.append(
            "「〇〇さんは」のような主語は要らない。決めるのはユーザー自身なので、何を決めるかだけを書く"
        )

    hits = [(term, standard) for term, pat, standard in jargon if pat.search(body)]
    if hits:
        detail = " / ".join(
            "「" + term + "」は「" + standard + "」と書く"
            for term, standard in dict.fromkeys(hits)
        )
        problems.append("内輪語が混ざっている: " + detail)

    return problems


def record(data, findings, total):
    """点検の結果を記録する。失敗しても点検の結果には影響させない。

    問題が無かった回も記録する。差し戻しの割合を測れるようにするためと、
    このフックが実際に呼ばれているかを確かめられるようにするため。
    """
    try:
        state_dir = pathlib.Path.home() / ".claude" / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        rec = {
            "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "session_id": str(data.get("session_id") or ""),
            "cwd": data.get("cwd", os.getcwd()),
            "questions": total,
            "findings": findings,
        }
        with (state_dir / "question-lint.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def check_options(question, q):
    """承認する本文が質問の側に入っているかを見る（条件 8）。問題があれば理由を返す。"""
    if not APPROVAL_WORDS.search(question or ""):
        return []
    options = q.get("options") or []
    if not isinstance(options, list):
        return []
    has_preview = any(
        isinstance(o, dict) and isinstance(o.get("preview"), str) and len(o["preview"].strip()) >= MIN_PREVIEW
        for o in options
    )
    if has_preview:
        return []
    if q.get("multiSelect"):
        hint = "multiSelect では preview が使えないので、single-select にして推奨案の preview に本文の全文を入れる"
    else:
        hint = "推奨案の選択肢の preview に本文の全文（Markdown 可・複数行可）を入れる"
    return [
        "承認する本文（送信文・Issue / PR の本文・文案）が質問の中に無い。"
        "ダイアログは直前のテキストより先に出ることがあり、「先に見せた版のまま」では本文が届かない。"
        + hint
        + "。長すぎて収まらないときは要点を preview に入れ、全文は直前のテキストにコードブロックで出す"
    ]


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)  # 読めない入力では止めない

    if data.get("tool_name") != "AskUserQuestion":
        sys.exit(0)

    questions = (data.get("tool_input") or {}).get("questions") or []
    if not isinstance(questions, list) or not questions:
        sys.exit(0)

    glossary = pathlib.Path.home() / ".claude" / "docs" / "glossary" / "jargon.md"
    jargon = load_jargon(glossary)

    findings = []
    for i, q in enumerate(questions, 1):
        if not isinstance(q, dict):
            continue
        text = q.get("question", "") or ""
        problems = check(text, jargon) + check_options(text, q)
        if problems:
            findings.append({"index": i, "question": text, "problems": problems})

    record(data, findings, len(questions))

    if not findings:
        sys.exit(0)

    lines = [
        "質問文が読みにくい形です。質問ダイアログは本文と切り離して（ときに本文より先に）表示されるため、"
        "質問文は「何を決めるか」だけを平文の 1〜2 文（合計 100 字以内）で書き、"
        "背景・構成・条件・番号は選択肢の description / preview に移してください。"
        "差し戻しに合わせて語を足すと読めなくなります。足さずに削って移してください。"
        "下の指摘を直して AskUserQuestion を呼び直してください（ユーザーの操作は要りません）。",
        "",
    ]
    for f in findings:
        lines.append(f"質問 {f['index']}: {f['question']}")
        for p in f["problems"]:
            lines.append(f"  - {p}")
    lines += [
        "",
        "型: 対象の名前 ＋ 何を決めるか（1〜2 文）。「誰が」「なぜ今か」は書かない。"
        "良い例:「恒久対策の Epic は、どのマイルストーンに置きますか」。"
        "決まりは ~/.claude/rules/question-blocking.md、"
        "文の組み立ては ~/.claude/docs/japanese-writing-guide.md、"
        "用語は ~/.claude/docs/glossary/jargon.md を読んでください。",
    ]

    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "\n".join(lines),
        }
    }
    print(json.dumps(out, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
