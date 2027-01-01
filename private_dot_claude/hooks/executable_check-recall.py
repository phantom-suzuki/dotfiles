#!/usr/bin/env python3
"""Stop hook: 直前の応答の [質問] に、中身を並べていない言い方が無いか点検する。

ユーザーは、前の応答や Artifact の中身を覚えていない前提で読む。「残る前提 5 件を先に決める」の
ような選択肢は、5 件の中身を思い出さないと選べない。決まりの正本は ~/.claude/rules/no-recall.md。

見るのは [質問] の行と、その後ろの選択肢の行（A. B. C. で始まる行）だけ。本文は誤検知が
多くなるので見ない。当たった行は ~/.claude/state/recall-hits.jsonl に記録し、応答を差し戻す。

2026-12-15 に、選択肢へ「残る前提 5 件」と書いて指摘を受けたことで追加した。文章の決まり
（番号に名前を添える、質問文は単独で読める形にする）だけでは止まらなかった。
"""
import sys
import os
import re
import json
import datetime
import pathlib

FENCE = re.compile(r"```.*?```", re.S)
INLINE_CODE = re.compile(r"`[^`\n]*`")
QUOTE_LINE = re.compile(r"^\s*>.*$", re.M)

QUESTION = re.compile(r"\[質問(?:\s*[0-9０-９]+)?\]")
# 選択肢の行: 「A. 」「- B. 」「C）」など
OPTION = re.compile(r"^\s*(?:[-*・]\s*)?[A-ZＡ-Ｚ][\.．:：、)）]\s*\S")

NUM = r"[0-9０-９]+"
UNIT = NUM + r"\s*(?:件|点|つ|個|項目)"
# 前に出たものを指す語 + 数
REF = re.compile(
    r"(?:残る|残り|残った|上記|上の|前述|先ほど|さきほど|前回|これら|それら|以上|ほか|他)"
    r"の?[^。、（(]{0,16}?" + UNIT
)
# 集合の名前 + 数（「論点 4 件」「前提 5 件」）
SET = re.compile(r"(?:論点|前提|課題|指摘|懸念|確認事項|未決|質問)[^。、（(]{0,8}?" + UNIT)
# 数 + まとめる語（「4 件とも」「3 点すべて」）
ALL = re.compile(UNIT + r"\s*(?:とも|すべて|全て|全部)")
# 括弧の中に 2 つ以上を並べていれば、中身を示していると見なす。
# 区切りは「、」「,」「・」「／」と、前後に空白のある「/」（例: A の扱い / B の扱い）。
ENUM = re.compile(r"[（(][^（）()]*(?:[、,・／]|\s/\s)[^（）()]*[）)]")

# transcript は 100MB を超えることがある。末尾だけ読む（check-jargon.py と同じ）
TAIL_STEPS = (4 * 1024 * 1024, 32 * 1024 * 1024)


def read_tail(path, tail_bytes):
    """ファイル末尾 tail_bytes 分の行を返す。先頭の欠けた行は捨てる。"""
    try:
        p = pathlib.Path(path)
        size = p.stat().st_size
        with p.open("rb") as f:
            if size > tail_bytes:
                f.seek(size - tail_bytes)
                f.readline()
            chunk = f.read()
    except Exception:
        return []
    return chunk.decode("utf-8", errors="ignore").splitlines()


def last_assistant_text(transcript):
    """transcript の最後の assistant メッセージから、ユーザー向けの本文だけを返す。"""
    for tail_bytes in TAIL_STEPS:
        text = _scan_lines(read_tail(transcript, tail_bytes))
        if text:
            return text
    return ""


def _scan_lines(lines):
    for line in reversed(lines):
        if '"assistant"' not in line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if rec.get("type") != "assistant":
            continue
        content = (rec.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        parts = [c.get("text", "") for c in content
                 if isinstance(c, dict) and c.get("type") == "text"]
        if parts:
            return "\n".join(parts)
    return ""


def question_lines(text):
    """[質問] の行と、その後ろにある選択肢の行を返す。"""
    text = FENCE.sub(" ", text)
    text = QUOTE_LINE.sub(" ", text)
    out = []
    seen = False
    for raw in text.splitlines():
        line = INLINE_CODE.sub(" ", raw).strip()
        if QUESTION.search(line):
            seen = True
            out.append(line)
        elif seen and OPTION.match(line):
            out.append(line)
    return out


def needs_recall(line):
    """中身を並べずに、数や総称で指している行なら True。"""
    if ENUM.search(line):
        return False
    return bool(REF.search(line) or SET.search(line) or ALL.search(line))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    # 差し戻しの連鎖を防ぐ。すでに 1 度差し戻したターンでは点検しない。
    if data.get("stop_hook_active"):
        sys.exit(0)

    transcript = data.get("transcript_path", "")
    if not transcript:
        sys.exit(0)

    text = last_assistant_text(transcript)
    if not text or "[質問" not in text:
        sys.exit(0)

    # この決まりやフックそのものを話題にした回は、例として悪い書き方が出るので数えない。
    if "check-recall" in text or "no-recall" in text:
        sys.exit(0)

    hits = [line for line in question_lines(text) if needs_recall(line)]
    if not hits:
        sys.exit(0)

    home = pathlib.Path.home()
    state_dir = home / ".claude" / "state"
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        rec = {
            "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "session_id": str(data.get("session_id") or ""),
            "cwd": data.get("cwd", os.getcwd()),
            "hits": hits,
        }
        with (state_dir / "recall-hits.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass

    # 差し戻しは終了コード 2 と stderr で行う（check-jargon.py と同じ）。
    detail = " / ".join("「" + h[:60] + "」" for h in hits[:3])
    sys.stderr.write(
        "直前の応答の [質問] に、中身を並べていない言い方があります: " + detail + "。"
        "ユーザーは前の応答や Artifact の中身を覚えていません。数や総称（残る N 件、論点 N 件、N 件とも）で"
        "指さず、括弧で中身を並べるか、中身そのものを書いて、質問をもう一度出してください。"
        "決まりは ~/.claude/rules/no-recall.md です。\n"
    )
    sys.exit(2)


if __name__ == "__main__":
    main()
