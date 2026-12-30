#!/usr/bin/env python3
"""Local-only profile presence guard (hygiene-2026 follow-up, incident 2026-12-30).

The rules profile (agent-ops kernel + generated copies, AGENTS.md, the archived
roadmap docs and the trial guides) is intentionally untracked: git is blind to
it. A ``git checkout`` / ``git pull`` crossing the untrack boundary silently
deletes the working-tree copies (the files are not in the index, so no commit /
CI / git event can notice). This guard re-verifies the snapshot manifest after
such events and restores whatever went missing from the private archive.

Snapshot location resolution (first hit wins). The private archive path is
NEVER hardcoded in this tracked file (pointer discipline); it lives in a
gitignored local pointer or the environment:
  1. ``--snapshot PATH``
  2. env ``LOCAL_ONLY_SNAPSHOT``
  3. ``.local/local-only-snapshot.path`` (single line, absolute path)

Modes:
  --hook     post-checkout / post-merge: restore MISSING files, report drift;
             exit 0 unless the restore itself fails (hooks must never block)
  --check    verify only; exit 1 only when files are MISSING (actionable)
  --restore  restore missing files; exit 0 on success, 1 if incomplete
  --selftest offline selftest on throwaway directories

Semantics: the snapshot is a frozen manifest, so content drift is EXPECTED
(the kernel evolves between archive batches - re-archive to refresh the
manifest, never auto-reverted). Only absence is an incident: presence is the
invariant, content is not.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
POINTER_FILE = REPO_ROOT / ".local" / "local-only-snapshot.path"


def resolve_snapshot(explicit: str | None, pointer_file: Path = POINTER_FILE) -> Path | None:
    """Return the configured snapshot dir, or None when nothing resolves."""
    candidates = [explicit, os.environ.get("LOCAL_ONLY_SNAPSHOT")]
    if pointer_file.is_file():
        candidates.append(pointer_file.read_text(encoding="utf-8").strip())
    for cand in candidates:
        if cand:
            path = Path(cand).expanduser()
            if path.is_dir():
                return path
    return None


def parse_manifest(snapshot: Path) -> list[tuple[str, str]]:
    """Return (sha256, repo-relative path) pairs from the snapshot manifest.

    Tolerates CRLF, the sha256sum `` *`` binary-marker prefix and a ``./`` path
    prefix; blank lines are skipped."""
    entries: list[tuple[str, str]] = []
    for raw in (snapshot / "manifest.sha256").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        digest, _, rel = line.partition(" ")
        rel = rel.lstrip("*").strip()
        rel = rel[2:] if rel.startswith("./") else rel
        entries.append((digest, rel))
    return entries


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def survey(snapshot: Path, repo_root: Path) -> tuple[list[str], list[str]]:
    """Return (missing, drifted) repo-relative paths vs the snapshot manifest."""
    missing: list[str] = []
    drifted: list[str] = []
    for digest, rel in parse_manifest(snapshot):
        target = repo_root / rel
        if not target.is_file():
            missing.append(rel)
        elif _sha256(target) != digest:
            drifted.append(rel)
    return missing, drifted


def restore(snapshot: Path, rels: list[str], repo_root: Path) -> int:
    """Copy the named files from the snapshot into the repo tree."""
    count = 0
    for rel in rels:
        src = snapshot / rel
        dst = repo_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        count += 1
    return count


def run(mode: str, snapshot: Path, repo_root: Path = REPO_ROOT) -> int:
    missing, drifted = survey(snapshot, repo_root)
    total = len(parse_manifest(snapshot))
    if drifted:
        print(f"[local-only] {len(drifted)} file(s) drifted vs frozen snapshot "
              f"(expected between archive batches, not reverted): "
              f"{', '.join(drifted[:3])}" + (" ..." if len(drifted) > 3 else ""))
    if not missing:
        if not drifted:
            print(f"[local-only] profile {total}/{total} OK ({snapshot})")
        return 0
    preview = ", ".join(missing[:3]) + (" ..." if len(missing) > 3 else "")
    if mode == "check":
        print(f"[local-only] {len(missing)} of {total} MISSING: {preview}")
        print("[local-only] restore with: python scripts/local_only_presence.py --restore")
        return 1
    restore(snapshot, missing, repo_root)
    still_missing, _ = survey(snapshot, repo_root)
    if still_missing:
        print(f"[local-only] ERROR restore incomplete: {', '.join(still_missing[:3])}")
        return 1
    print(f"[local-only] restored {len(missing)} file(s) from {snapshot}: {preview}")
    return 0


def run_selftest() -> int:
    """Exercise parse/survey/restore/resolve on throwaway directories."""
    cases: list[tuple[str, bool]] = []

    def check(name: str, ok: bool) -> None:
        cases.append((name, ok))

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        snap = root / "snap"
        repo = root / "repo"
        (snap / "dir").mkdir(parents=True)
        (repo / "dir").mkdir(parents=True)
        (snap / "dir" / "a.md").write_bytes(b"alpha\r\n")
        (snap / "dir" / "b.md").write_bytes(b"beta")
        manifest = (hashlib.sha256(b"alpha\r\n").hexdigest() + " *./dir/a.md\r\n"
                    + hashlib.sha256(b"beta").hexdigest() + " ./dir/b.md\n")
        (snap / "manifest.sha256").write_text(manifest, encoding="utf-8")

        entries = parse_manifest(snap)
        check("manifest parses CRLF + ' *' + './' forms",
              entries == [(hashlib.sha256(b"alpha\r\n").hexdigest(), "dir/a.md"),
                          (hashlib.sha256(b"beta").hexdigest(), "dir/b.md")])

        # Nothing in repo yet -> both missing; a corrupt file counts as drifted.
        missing, drifted = survey(snap, repo)
        check("survey reports 2 missing", len(missing) == 2 and not drifted)
        (repo / "dir" / "a.md").write_bytes(b"CORRUPT")
        missing, drifted = survey(snap, repo)
        check("survey splits missing vs drifted",
              missing == ["dir/b.md"] and drifted == ["dir/a.md"])

        restored = restore(snap, missing + drifted, repo)
        missing, drifted = survey(snap, repo)
        check("restore heals the tree", restored == 2 and not missing and not drifted)

    pointer = Path(tempfile.mkdtemp()) / "pointer"
    pointer.write_text(str(Path(tempfile.mkdtemp())), encoding="utf-8")
    check("resolve via pointer file", resolve_snapshot(None, pointer) == Path(pointer.read_text()))
    check("resolve None when unset", resolve_snapshot(None, Path(tempfile.mkdtemp()) / "nope") is None)

    failed = [name for name, ok in cases if not ok]
    print(f"[SELFTEST] {len(cases) - len(failed)}/{len(cases)} checks passed")
    for name in failed:
        print(f"[SELFTEST] FAILED: {name}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hook", action="store_true",
                        help="post-checkout/post-merge mode: report + auto-restore, never blocks")
    parser.add_argument("--check", action="store_true", help="verify only, exit 1 on problems")
    parser.add_argument("--restore", action="store_true", help="verify + restore")
    parser.add_argument("--selftest", action="store_true", help="offline selftest")
    parser.add_argument("--snapshot", help="explicit snapshot dir (overrides pointer/env)")
    args = parser.parse_args()
    if args.selftest:
        return run_selftest()
    mode = "hook" if args.hook else "check" if args.check else "restore"
    snapshot = resolve_snapshot(args.snapshot)
    if snapshot is None:
        if mode == "hook":
            print("[local-only] no snapshot configured; register one in "
                  ".local/local-only-snapshot.path (see scripts/local_only_presence.py)")
            return 0
        print("[local-only] no snapshot configured; cannot verify profile presence")
        return 1
    return run(mode, snapshot)


if __name__ == "__main__":
    sys.exit(main())
