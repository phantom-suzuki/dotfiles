#!/usr/bin/env python3
"""PostToolUse フック: `gh pr merge` の後に、マージしたブランチの worktree が残っていれば片付けを促す。

2026-11 に、16 リポジトリで 251 個の worktree が残り、内蔵ディスクの空きが 4 GB まで減った。
マージした直後が、その worktree を消してよいと分かる唯一の時点である。ここで促す。

このフックは促すだけで、何も消さない。消すのは Claude が変更の無いことを確かめてから行う。
取りこぼし（手動のマージ・中断したセッション）は、週 1 回の worktree-sweep が拾う。
"""
import json
import os
import re
import shlex
import subprocess
import sys

# 値を取るオプション。次のトークンを PR の指定と取り違えないために列挙する。
FLAGS_WITH_VALUE = {
    "-b", "--body", "-F", "--body-file", "-t", "--subject",
    "-A", "--author-email", "--match-head-commit", "-R", "--repo",
}
SEPARATORS = {"&&", "||", ";", "|", "&"}


def command_positions(tokens):
    """コマンド位置（先頭か、区切りの直後）にあるトークンの添字を返す。"""
    return [i for i, _ in enumerate(tokens) if i == 0 or tokens[i - 1] in SEPARATORS]


def parse_merge(command):
    """コマンド文字列から `gh pr merge` の PR 指定・--repo・直前の cd 先を取り出す。無ければ None を返す。

    `echo gh pr merge 123` のように引数の中にある `gh` は対象にしない（コマンド位置だけを見る）。
    `cd B && gh pr merge 123 && cd A` のように、マージの前に cd があればその先を返す。
    """
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return None
    cd_dir = None
    for i in command_positions(tokens):
        tok = tokens[i]
        if tok == "cd":
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            cd_dir = "~" if nxt is None or nxt in SEPARATORS else nxt
            continue
        if (tok == "gh" or tok.endswith("/gh")) and tokens[i + 1:i + 3] == ["pr", "merge"]:
            target, repo = None, None
            j = i + 3
            while j < len(tokens) and tokens[j] not in SEPARATORS:
                tok = tokens[j]
                if tok in ("-R", "--repo") and j + 1 < len(tokens):
                    repo = tokens[j + 1]
                    j += 2
                    continue
                if tok.startswith("--repo="):
                    repo = tok.split("=", 1)[1]
                elif tok in FLAGS_WITH_VALUE:
                    j += 2
                    continue
                elif not tok.startswith("-") and target is None:
                    target = tok
                j += 1
            return target, repo, cd_dir
    return None


def resolve_dir(cd_dir, cwd):
    """マージを実行したディレクトリを決める。cd が無ければフックの cwd。

    cd 先が変数を含む、または相対パスのときは特定できないので None を返す（別のディレクトリの
    同じ番号の PR を代用しない）。
    """
    if cd_dir is None:
        return cwd
    if "$" in cd_dir:
        return None
    path = os.path.expanduser(cd_dir)
    if not os.path.isabs(path) or not os.path.isdir(path):
        return None
    return path


def run(args, cwd):
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def repo_matches(pr_url, cwd):
    """PR のリポジトリと、cwd のローカルリポジトリが同じか。どちらか取れなければ False。"""
    m = re.match(r"https://github\.com/([^/]+/[^/]+)/pull/\d+", pr_url or "")
    out = run(["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"], cwd)
    if not m or not out:
        return False
    return m.group(1).lower() == out.strip().lower()


def find_worktree(cwd, branch):
    """branch をチェックアウトしている worktree のパスを返す。リポジトリ本体（先頭）は対象にしない。"""
    out = run(["git", "worktree", "list", "--porcelain"], cwd)
    if not out:
        return None
    blocks = [b for b in out.strip().split("\n\n") if b.strip()]
    for block in blocks[1:]:
        path = None
        for line in block.splitlines():
            if line.startswith("worktree "):
                path = line[len("worktree "):]
            elif line == f"branch refs/heads/{branch}":
                return path
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if data.get("tool_name") != "Bash":
        return
    command = (data.get("tool_input") or {}).get("command", "")
    if not re.search(r"\bgh\s+pr\s+merge\b", command):
        return
    parsed = parse_merge(command)
    if parsed is None:
        return
    target, repo, cd_dir = parsed
    cwd = resolve_dir(cd_dir, data.get("cwd") or None)
    if not cwd:
        return

    view = ["gh", "pr", "view"]
    if target:
        view.append(target)
    if repo:
        view += ["--repo", repo]
    view += ["--json", "state,headRefName,number,url"]
    out = run(view, cwd)
    if not out:
        return
    try:
        pr = json.loads(out)
    except ValueError:
        return
    # --auto を付けたマージなど、まだマージされていない場合は何も言わない
    if pr.get("state") != "MERGED":
        return
    # --repo で別のリポジトリをマージした場合は、cwd 側の worktree を取り違えないよう何もしない
    if not repo_matches(pr.get("url"), cwd):
        return

    path = find_worktree(cwd, pr.get("headRefName", ""))
    if not path:
        return

    message = (
        f"PR #{pr.get('number')} のブランチ {pr.get('headRefName')} の worktree が残っている: {path}\n"
        "この応答の中で片付ける。手順: (1) `git -C <path> status --porcelain` が空であることを確かめる。"
        " (2) 空なら、worktree の外から `git worktree remove <path>` を実行する（--force は使わない）。"
        " (3) 変更が残っている、または消せなかった場合は、消さずに理由をユーザーへ報告する。"
    )
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": message,
        }
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
