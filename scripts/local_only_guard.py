#!/usr/bin/env python3
"""Local-only untracked invariant (hygiene-2026).

Decision points moved to local-only storage must stay OUT of the public tree.
A later ``git add -f`` that re-tracks them would pass the full-comparison branch
(a consistent re-add), so assert against the git index directly. Bounded
subprocess: fixed argv, no shell, no user input.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

LOCAL_ONLY_DIRS = ("docs/agent-ops/", ".cursor/rules/", ".codebuddy/rules/", ".zcode/rules/")
LOCAL_ONLY_FILES = ("AGENTS.md",)


def check_local_only_untracked(repo_root: Path) -> list[dict]:
    issues: list[dict] = []
    try:
        tracked = subprocess.run(
            ["git", "ls-files"], capture_output=True, text=True, check=True,
            cwd=repo_root,
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError) as exc:
        return [{"check": "local-only", "level": "ERROR", "path": "(git index)",
                 "msg": f"cannot verify local-only untracked invariant: {exc}"}]
    for prefix in LOCAL_ONLY_DIRS:
        hits = [p for p in tracked if p.startswith(prefix)]
        if hits:
            issues.append({"check": "local-only", "level": "ERROR", "path": hits[0],
                           "msg": (f"tracked path violates local-only decision ({prefix}): "
                                   f"untrack it (git rm --cached) or restore the exemption")})
    for filename in LOCAL_ONLY_FILES:
        if filename in tracked:
            issues.append({"check": "local-only", "level": "ERROR", "path": filename,
                           "msg": "tracked file violates local-only decision; "
                                  "untrack it (git rm --cached)"})
    return issues
