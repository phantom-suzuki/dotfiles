#!/usr/bin/env python3
"""Stop hook: 直前の応答が英語で書かれていたら差し戻し、日本語で書き直させる。

ユーザー向けの文は日本語で書く決まり（~/.claude/CLAUDE.md の 1 行目）を、仕組みで守る。
2026-10-07 に、英語の通知やツールの結果を受けた直後の応答が英語になり、1 日に 5 回指摘された。
文章の決まりと memory だけでは止まらなかったので、このフックで止める。

判定: コード・URL・パス・引用を除いた本文で、平仮名の数と英単語の数を比べる。
日本語の文は助詞や語尾に平仮名を必ず含む。英語の文は、日本語の語を引用していても平仮名が少ない。
英単語が MIN_WORDS 語以上あり、平仮名が英単語の RATIO 倍に満たないときに差し戻す。

  check-language.py                 Stop フックとして動く（標準入力に Claude Code の JSON）
  check-language.py --test <file>   ファイルの本文を判定し、結果だけを出す（しきい値の確認用）
"""
import json
import pathlib
import re
import sys

MIN_WORDS = 8
RATIO = 0.6

FENCE = re.compile(r"```.*?```", re.S)
INLINE_CODE = re.compile(r"`[^`\n]*`")
QUOTE_LINE = re.compile(r"^\s*>.*$", re.M)
URL = re.compile(r"https?://\S+")
LINK_TARGET = re.compile(r"\]\([^)]*\)")
PATH_LIKE = re.compile(r"[~./][\w./-]*[\w/-]")
ASCII_WORD = re.compile(r"[A-Za-z][A-Za-z'-]+")
HIRAGANA = re.compile(r"[ぁ-ゖ]")

TAIL_STEPS = (4 * 1024 * 1024, 32 * 1024 * 1024)


def read_tail(path, tail_bytes):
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
        for line in reversed(read_tail(transcript, tail_bytes)):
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


def strip_noise(text):
    """コード・引用・リンク先・URL・パスを落とす。識別子やコマンドの英字は数えない。"""
    for pattern in (FENCE, INLINE_CODE, QUOTE_LINE, LINK_TARGET, URL, PATH_LIKE):
        text = pattern.sub(" ", text)
    return text


def judge(text):
    """(英語か, 英単語の数, 平仮名の数) を返す。"""
    body = strip_noise(text)
    words = len(ASCII_WORD.findall(body))
    hira = len(HIRAGANA.findall(body))
    return words >= MIN_WORDS and hira < words * RATIO, words, hira


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--test":
        english, words, hira = judge(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
        print(f"{'english' if english else 'japanese'} words={words} hiragana={hira}")
        return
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
    if not text:
        sys.exit(0)
    english, words, hira = judge(text)
    if not english:
        sys.exit(0)
    # 差し戻しは終了コード 2 と stderr で行う（check-jargon.py と同じ）。
    sys.stderr.write(
        f"直前の応答が英語で書かれています（英単語 {words} 語、平仮名 {hira} 字）。"
        "ユーザー向けの文は日本語で書く決まりです（~/.claude/CLAUDE.md の 1 行目）。"
        "同じ内容を日本語で書き直して、ユーザーへもう一度伝えてください。"
        "英語のまま残してよいのは、コード識別子・コマンド・IT の標準用語だけです。\n"
    )
    sys.exit(2)


if __name__ == "__main__":
    main()
