#!/usr/bin/env python3
"""global CLAUDE.md の再肥大・剥離を止めるゲート（scripts/lint の claude-md-guard）。

2026-07 に常時ロードされる global CLAUDE.md が 5 週で 1.6KB→33.8KB に肥大し、
0 ベース再構成（PR #294 / #295）で ~10KB に戻した。このゲートはその再発防止で、
どれも「既に踏んだ失敗」への対処（rule of two 適合）:

1. サイズ上限 — 肥大の再演を PR で止める（超えたら削るか、機構/正典へ移す）。
2. 具体 model ID の pin 禁止 — `claude-opus-4-8` のような版付き ID を書くと
   世代交代で文書と実体がずれる（実際にずれた実績・台帳参照）。
3. 台帳同期 — CLAUDE.md に触る変更は docs/claude-md-ledger.md も同一 PR で
   触る（PR #274 が同一 PR 更新を落とした実績）。escape は commit footer
   `Ledger-unchanged: <理由>`。origin/main が引けない環境では skip
   （lint job は fetch-depth: 0 なので CI では常に引ける）。
4. glossary 同期 — CLAUDE.md か skills/ に触る変更は docs/glossary.md も
   同一 PR で触る（#274 と同じ日に PR #273 が glossary 追従を落とした実績 —
   台帳と対の散文ルールで、台帳側だけ機構化されて glossary 側が残っていた）。
   escape は commit footer `Glossary-unchanged: <理由>`。skip 条件は 3 と同じ。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLAUDE_MD = "chezmoi/private_dot_claude/CLAUDE.md"
LEDGER = "docs/claude-md-ledger.md"
GLOSSARY = "docs/glossary.md"
SKILLS_DIR = "chezmoi/private_dot_claude/skills/"
SETTINGS = "chezmoi/private_dot_claude/modify_settings.json"

# 2026-07-28: the zero-based rewrite landed at 10,180 bytes, and the limit
# added about 13% (11,500). 2026-12-02: 11,700, for the `bin` item of the
# Workflow section (projects t-021m). The user decided on 2026-12-01 (projects
# t-jyj1) that the item lives in this file, because a code repo's session
# reads no other board rule. 2026-12-03: 12,400, for the Weekly stop line of
# Model operations (projects t-m8aw). The rule answers four lockouts of the
# whole account in October and November, each in a session that could not see
# the only line then written down (glyph's memory); the user decided on
# 2026-12-02 that the rule lives in dotfiles. 2026-12-13: 12,600, for the Bash
# sandbox bullet of Tools (projects t-19ed). With the sandbox on, every
# session met the same commands failing inside it and typed them again
# outside (about 19 commands in one session); the bullet names them, so that
# the first call is the one that works. Raise the limit only in a PR
# that says what the addition is worth; a silent raise makes this gate
# meaningless.
SIZE_LIMIT_BYTES = 12_600

# 版付き model ID（alias の "opus[1m]" や素の "fable" は通る）。
MODEL_ID_RE = re.compile(r"claude-(?:opus|sonnet|haiku|fable)-[0-9][0-9a-z-]*")

LEDGER_ESCAPE_RE = re.compile(r"^Ledger-unchanged:", re.MULTILINE)
GLOSSARY_ESCAPE_RE = re.compile(r"^Glossary-unchanged:", re.MULTILINE)


def check_size(errors: list[str]) -> None:
    n = (ROOT / CLAUDE_MD).stat().st_size
    if n > SIZE_LIMIT_BYTES:
        errors.append(
            f"{CLAUDE_MD}: {n} bytes > {SIZE_LIMIT_BYTES} — 足した分だけ削るか、"
            "機構（hook/lint）や正典へ移す（肥大の再演を止めるゲート）"
        )


def check_model_pin(errors: list[str]) -> None:
    for rel in (CLAUDE_MD, SETTINGS):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for i, line in enumerate(text.splitlines(), 1):
            # modify_settings.json は実体が bash script で、コメントに「pin する
            # な」という負例の具体 ID が出る。効くのは実値だけなのでコメントは免除。
            if rel == SETTINGS and line.lstrip().startswith("#"):
                continue
            m = MODEL_ID_RE.search(line)
            if m:
                errors.append(
                    f"{rel}:{i}: 具体 model ID {m.group(0)!r} を書かない"
                    "（版なし alias を使う — 世代交代で文書と実体がずれた実績）"
                )


def git_lines(*args: str) -> list[str] | None:
    proc = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        return None
    return [ln for ln in proc.stdout.splitlines() if ln]


def check_ledger_sync(errors: list[str]) -> str | None:
    """CLAUDE.md に触る変更（commit 済み + working tree）は台帳も触ること。

    skip（None でなく理由文字列を返す）: origin/main が引けない場合のみ。
    """
    base = git_lines("merge-base", "origin/main", "HEAD")
    if base is None:
        return "origin/main が引けないため台帳同期チェックを skip"
    changed = git_lines("diff", "--name-only", base[0])
    if changed is None:
        return "git diff が失敗したため台帳同期チェックを skip"
    if CLAUDE_MD in changed and LEDGER not in changed:
        msgs = git_lines("log", "--format=%B", f"{base[0]}..HEAD") or []
        if not LEDGER_ESCAPE_RE.search("\n".join(msgs)):
            errors.append(
                f"{CLAUDE_MD} に触る変更が {LEDGER} を更新していない — 同一 PR で"
                "台帳の行（削除なら削除記録）を更新するか、footer "
                "`Ledger-unchanged: <理由>` を commit に書く"
            )
    return None


def touches_glossary_sources(changed: list[str]) -> bool:
    """glossary 追従義務のある source に触れているか（CLAUDE.md か skills/）。"""
    return CLAUDE_MD in changed or any(p.startswith(SKILLS_DIR) for p in changed)


def check_glossary_sync(errors: list[str]) -> str | None:
    """CLAUDE.md / skills に触る変更（commit 済み + 作業樹）は glossary も触ること。

    台帳同期（check_ledger_sync）と対のルール。#274 が台帳を落としたのと同じ日に
    #273 が glossary を落としており、台帳側だけ機構化されて glossary 側が散文の
    ままだった。skip 契約は台帳側と同一。
    """
    base = git_lines("merge-base", "origin/main", "HEAD")
    if base is None:
        return "origin/main が引けないため glossary 同期チェックを skip"
    changed = git_lines("diff", "--name-only", base[0])
    if changed is None:
        return "git diff が失敗したため glossary 同期チェックを skip"
    if touches_glossary_sources(changed) and GLOSSARY not in changed:
        msgs = git_lines("log", "--format=%B", f"{base[0]}..HEAD") or []
        if not GLOSSARY_ESCAPE_RE.search("\n".join(msgs)):
            errors.append(
                f"CLAUDE.md / skills に触る変更が {GLOSSARY} を更新していない — "
                "同一 PR で glossary の該当語を追従させるか、footer "
                "`Glossary-unchanged: <理由>` を commit に書く"
            )
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ci", action="store_true", help="GitHub annotations で出力")
    args = ap.parse_args()

    errors: list[str] = []
    check_size(errors)
    check_model_pin(errors)
    for skipped in (check_ledger_sync(errors), check_glossary_sync(errors)):
        if skipped:
            print(f"  note: {skipped}")

    for e in errors:
        print(f"::error ::{e}" if args.ci else f"  {e}")
    if not errors:
        n = (ROOT / CLAUDE_MD).stat().st_size
        print(f"  {CLAUDE_MD}: {n} bytes ≤ {SIZE_LIMIT_BYTES}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
