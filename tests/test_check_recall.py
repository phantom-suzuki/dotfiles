#!/usr/bin/env python3
"""Regression tests for the check-recall Stop hook.

Run with:  python3 tests/test_check_recall.py

Loads the hook by file path (its filename is hyphenated and carries chezmoi's
`executable_` attribute prefix) and exercises `needs_recall()` against lines
taken from real responses and from eval runs (2027-01-01).
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK_PATH = os.path.join(
    HERE, "..", "private_dot_claude", "hooks", "executable_check-recall.py"
)

spec = importlib.util.spec_from_file_location("check_recall", HOOK_PATH)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

# Each case: (label, line, should_flag)
CASES = [
    # --- MUST FLAG: 数や総称だけで指していて、中身が並んでいない ---------------
    ("remaining N items", "B. 残る前提 5 件を先に決める", True),
    ("all N", "A. 4 件とも A 案で進める", True),
    ("all N, eval output", "B. いま 4 つとも決める", True),
    ("other N, eval output",
     "A. 「管理者の範囲」だけを今決め、ほかの 4 つは実装の途中で決める（推奨）", True),
    ("set name + number in the question", "[質問] 未決の 5 項目を、どの順で決めますか", True),
    # --- MUST PASS: 括弧の中に中身を並べている ---------------------------------
    ("enumerated with 、",
     "B. 残る前提を先に決める（Artifact の扱い、監視の数字のつなぎ方、デプロイの記録）", False),
    ("enumerated with ・",
     "[質問 2] 残りの 4 件（Artifact の扱い・監視の数字のつなぎ方・デプロイの記録・障害の通知）は、いつ決めますか",
     False),
    ("enumerated with spaced slash",
     "[質問 2] 残りの 4 項目（Artifact の扱い / 監視の数字のつなぎ方 / デプロイの記録 / 障害の通知）は、いつ決めますか",
     False),
    ("enumerated with spaced slash, ASCII parens",
     "[質問 2] 残り 4 つ(Artifact の扱い / 監視の数字のつなぎ方 / デプロイの記録 / 障害の通知)はどう進めますか",
     False),
    ("enumerated with full-width slash", "A. 2 件とも進める（認証／権限）", False),
    # --- MUST PASS: 数で指していない -------------------------------------------
    ("plain option", "A. 工程 3 まで進める（推奨）", False),
    ("names only", "B. 管理者の範囲と障害の通知を、今決める", False),
    # --- MUST FLAG: 括弧はあるが、列挙ではない ---------------------------------
    ("parens without enumeration", "B. 残り 4 件とも決める（推奨）", True),
    ("unspaced slash is not an enumeration", "B. 残り 4 件とも決める（A/B テストの後）", True),
]


def main():
    failures = []
    for label, line, should_flag in CASES:
        got = hook.needs_recall(line)
        if got != should_flag:
            failures.append(f"  - {label}: got={got} want={should_flag} line={line!r}")
    passed = len(CASES) - len(failures)
    if failures:
        print("FAILURES:")
        print("\n".join(failures))
    print(f"{passed}/{len(CASES)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
