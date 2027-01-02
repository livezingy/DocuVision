#!/usr/bin/env python3
"""cloud_triage.py -- failure-scene extraction + scope_guard recheck (design v4 section 3.1 / 7.2).

Runs AFTER the judge and BEFORE the tar (triage.md/.json travel inside the
bundle); also standalone on a pulled-down bundle (``--dir``). Goal: "failure ->
root-cause clue" without a human round-trip (W7 run4 needed one for the cv2
NameError). A triage is a first-clue extract, never a verdict (3.5-3).

Hard boundaries (design section 3.5): never reads API keys or any *KEY* /
*TOKEN* / *SECRET* / *PASSWORD* env var (the fingerprint never touches
os.environ); never modifies the tree (only triage.json/.md are written under
--out); every captured line passes redact() so a leaked key cannot leak on.

Sections (same order in .json and .md; scope_guard is computed LAST, 3.5-2):
  verdicts     summary.txt scenario lines + every non-PASS case in readings.json
  tracebacks   "Traceback (most recent call last)" blocks in every *.log: exception line,
               innermost backend frame (raise_frame), entry frame, count; +/- context in .md
  task_states  fixture<j>_run<r>/task_status.json {status, progress, message} + artifact presence
  gpu          nvidia-smi query (best effort; --no-probe skips external commands)
  fingerprint  python / platform / git HEAD / node / package versions (importlib.metadata)
  pin_diff     git diff --stat <expected_head> -- backend packages (empty = clean)
  scope_guard  diff + porcelain over the guarded paths -> CLEAN | DIRTY | UNKNOWN
  hints        rule-based first clues (NameError -> missing import, failed task, criteria FAIL,
               auth, UI wait timeout, pytest rc, dirty scope ...)

Exit: 0 written; 2 config (dir missing). --self-test builds a synthetic W7-run4-shaped scene in a temp git repo.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

GUARD_PATHS = ("backend", "packages")
TRACE_HEAD = "Traceback (most recent call last)"
MAX_TRACE_LINES = 200
SECRET_ENV_RE = re.compile(r"(?i)\b([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*)=(\S+)")
HEX_SECRET_RE = re.compile(r"\b[0-9a-fA-F]{40,64}\b")
# "X-API-Key: v", "X-API-Key=v", "'X-API-Key': 'v'", '"X-API-Key": "v"' (dict/log repr forms)
HEADER_KEY_RE = re.compile(r"(?i)(x-api-key['\"]?\s*[:=]\s*['\"]?)([A-Za-z0-9_\-.]{8,})")
SECRET_ID_RE = re.compile(r"\bAKID[A-Za-z0-9]{10,}\b")
# a failed-task message carries the exception TEXT, not the type (W7 run4: "name 'cv2' is not defined")
NAME_ERROR_RE = re.compile(r"NameError|name '[^']+' is not defined")


def redact(line):
    """Mask key-like material in a captured line; returns (line, was_redacted)."""
    out = SECRET_ENV_RE.sub(lambda m: m.group(1) + "=<redacted>", line)
    out = HEADER_KEY_RE.sub(lambda m: m.group(1) + "<redacted>", out)
    out = HEX_SECRET_RE.sub("<redacted-hex>", out)
    out = SECRET_ID_RE.sub("<redacted-secret-id>", out)
    return out, out != line


def _read_text(path, limit=4 << 20):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # unreadable / not JSON -> caller treats as missing
        return None


def _git(repo, *args, timeout=20):
    if not repo:
        return None, "no repo"
    try:
        p = subprocess.run(["git", "-c", "core.autocrlf=false", "-C", repo, *args],
                           capture_output=True, text=True, timeout=timeout, errors="replace")
        return p.stdout.strip(), None if p.returncode == 0 else "git rc=%d" % p.returncode
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, str(exc)[:80])


def _probe(cmd, timeout=15):
    """External read-only probe (nvidia-smi / node --version); never raises."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return p.stdout.strip() if p.returncode == 0 else "rc=%d" % p.returncode
    except Exception as exc:
        return "unavailable: %s" % type(exc).__name__


# ---------- scene discovery ----------

def _is_scenario_dir(path):
    if not path.is_dir():
        return False
    markers = ("server.log", "readings.json", "env.set", "DELEGATED", "skip_note.txt",
               "ui_g5_readings.json", "ui_stdout.txt", "pytest_output.txt", "pytest_rc.txt")
    return any((path / n).exists() for n in markers) or \
        any(p.is_dir() and p.name.startswith("fixture") for p in path.iterdir())


def discover(root):
    """Return (run_id, {scenario: Path}). A single scenario dir is accepted as a one-scenario suite."""
    root = root.resolve()
    if _is_scenario_dir(root):
        return root.name, {root.name: root}
    scenes = {p.name: p for p in sorted(root.iterdir()) if _is_scenario_dir(p)}
    return root.name, scenes


# ---------- sections ----------

def collect_verdicts(root, scenes):
    summary = _read_text(root / "summary.txt")
    meta = ("run_id=", "date=", "head=", "expected_head=", "strict_head=", "scope_guard=",
            "api_key_set=", "elapsed_seconds=", "fail_fast=", "estimate_", "tarball=")
    lines = [ln.strip() for ln in summary.splitlines()
             if re.match(r"^[A-Za-z0-9_.-]+=", ln.strip()) and not ln.strip().startswith(meta)]
    out = {"summary_verdicts": lines, "non_pass_cases": []}
    for name, sdir in scenes.items():
        frag = _read_json(sdir / "readings.json")
        if not isinstance(frag, dict):
            out["non_pass_cases"].append({"scenario": name, "case": "*",
                                          "verdict": "NOT-OBTAINED", "detail": "readings.json missing/unreadable"})
            continue
        for c in frag.get("cases", []):
            if c.get("verdict") != "PASS":
                detail, _r = redact(json.dumps(c.get("actual"), ensure_ascii=False)[:400])
                out["non_pass_cases"].append({"scenario": name, "case": c.get("id"),
                                              "verdict": c.get("verdict"), "expected": c.get("expected"),
                                              "detail": detail,
                                              "note": c.get("note")})
    return out


def extract_tracebacks(log_text, context=0):
    """Traceback blocks -> [{exc_type, exc_line, raise_frame, entry_frame, frame_count, line, excerpt}].

    A block runs from a ``Traceback (most recent call last)`` line through the
    indented frame lines to the first non-indented, non-empty line (the
    exception line). Chained ``During handling ...`` / ``The above exception``
    lines are kept inside the block. ``raise_frame`` is the INNERMOST frame
    under backend/ (where it broke, library frames skipped); ``entry_frame``
    is the outermost. Every emitted line is redacted."""
    lines = log_text.splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        if TRACE_HEAD in lines[i]:
            start = i
            frames, exc_line, j = [], "", i
            while j < len(lines) and j - start < MAX_TRACE_LINES:
                ln = lines[j]
                if j > start and ln and not ln[0].isspace() and TRACE_HEAD not in ln \
                        and not ln.startswith(("During handling", "The above exception",
                                               "Direct cause", "Next exception")):
                    exc_line = ln
                    break
                if "File \"" in ln:
                    frames.append(ln.strip())
                j += 1
            exc_line = exc_line or (lines[j] if j < len(lines) else "")
            is_backend = lambda f: "/backend/" in f or "\\backend\\" in f  # noqa: E731
            backend_frames = [f for f in frames if is_backend(f)]
            raise_frame = (backend_frames or frames)[-1] if (backend_frames or frames) else ""
            lo, hi = max(0, start - context), min(len(lines), j + 1 + context)
            excerpt = [redact(ln)[0] for ln in lines[lo:hi]]
            blocks.append({"exc_type": exc_line.split(":", 1)[0].strip() or "Unknown",
                           "exc_line": redact(exc_line)[0],
                           "raise_frame": redact(raise_frame)[0],
                           "entry_frame": redact(frames[0])[0] if frames else "",
                           "frame_count": len(frames),
                           "line": start + 1,
                           "excerpt": excerpt if context else []})
            i = j + 1
        else:
            i += 1
    return blocks


def collect_tracebacks(scenes, context):
    out = []
    for name, sdir in scenes.items():
        for log in sorted(sdir.glob("*.log")):
            text = _read_text(log)
            if TRACE_HEAD not in text:
                continue
            for b in extract_tracebacks(text, context):
                out.append({"scenario": name, "file": log.name, **b})
    return out


def collect_task_states(scenes):
    out = []
    for name, sdir in scenes.items():
        for run_dir in sorted(p for p in sdir.iterdir() if p.is_dir() and p.name.startswith("fixture")):
            st = _read_json(run_dir / "task_status.json")
            rec = {"scenario": name, "run": run_dir.name,
                   "status": (st or {}).get("status"), "progress": (st or {}).get("progress"),
                   "message": None,
                   "result_json": (run_dir / "result.json").is_file(),
                   "proofpack_zip": (run_dir / "proofpack.zip").is_file()}
            msg = (st or {}).get("message") or (st or {}).get("error")
            if msg:
                rec["message"], _ = redact(str(msg)[:300])
            out.append(rec)
    return out


def collect_fingerprint(repo, probe=True):
    import importlib.metadata as md
    fp = {"python": platform.python_version(), "platform": platform.platform(),
          "implementation": platform.python_implementation()}
    head, err = _git(repo, "rev-parse", "--short", "HEAD")
    fp["git_head"] = head or "unknown"
    branch, _ = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    fp["git_branch"] = branch or "unknown"
    if probe:
        fp["node"] = _probe(["node", "--version"], timeout=10)
    pkgs = {}
    for dist in ("paddleocr", "paddlex", "paddlepaddle-gpu", "paddlepaddle", "torch",
                 "fastapi", "uvicorn", "playwright", "cos-python-sdk-v5", "coscmd"):
        try:
            pkgs[dist] = md.version(dist)
        except md.PackageNotFoundError:
            pkgs[dist] = None
        except Exception:
            pkgs[dist] = "error"
    fp["packages"] = pkgs
    return fp


def collect_gpu(probe=True):
    if not probe:
        return {"skipped": "--no-probe"}
    smi = shutil.which("nvidia-smi")
    if not smi:
        return {"available": False, "note": "nvidia-smi not on PATH"}
    return {"available": True, "query": _probe(
        [smi, "--query-gpu=name,memory.total,memory.used,utilization.gpu,driver_version",
         "--format=csv,noheader"], timeout=10)}


def scope_guard(repo, expected_head=""):
    """Same rule as scenario_suite_verify.sh scope_guard_check, computed LAST."""
    out = {"paths": list(GUARD_PATHS), "expected_head": expected_head or None,
           "pin_diff": None, "status": "UNKNOWN", "reason": None}
    if not repo:
        out["reason"] = "no git repo (use --repo-dir)"
        return out
    if expected_head:
        diff, err = _git(repo, "diff", "--stat", expected_head, "--", *GUARD_PATHS)
        out["pin_diff"] = {"head": expected_head, "stat": diff or "", "error": err}
    diff, err = _git(repo, "diff", "--stat", "--", *GUARD_PATHS)
    porcelain, err2 = _git(repo, "status", "--porcelain", "--", *GUARD_PATHS)
    if err or err2:
        out["reason"] = err or err2
    elif diff:
        out.update(status="DIRTY", reason="DIRTY_DIFF (tracked changes under guarded paths)", diff_stat=diff[:2000])
    elif porcelain:
        out.update(status="DIRTY", reason="DIRTY_PORCELAIN (untracked leftovers under guarded paths)",
                   porcelain=porcelain[:2000])
    else:
        out["status"] = "CLEAN"
    return out


def derive_hints(verdicts, tracebacks, task_states, guard):
    hints = []
    for t in tracebacks:
        src = "%s:%s" % (t["file"], t["line"])
        if t["exc_type"] in ("NameError", "UnboundLocalError"):
            hints.append({"code": "missing-import", "scenario": t["scenario"],
                          "detail": "%s -- a name referenced but not imported (W7 pattern: split-out "
                                    "helper missing its guarded import); raised at: %s" % (t["exc_line"], t["raise_frame"]),
                          "source": src})
        elif t["exc_type"] in ("ImportError", "ModuleNotFoundError"):
            hints.append({"code": "dependency-missing", "scenario": t["scenario"],
                          "detail": t["exc_line"], "source": src})
        elif "CUDA" in t["exc_line"] or "out of memory" in t["exc_line"].lower():
            hints.append({"code": "gpu-error", "scenario": t["scenario"],
                          "detail": t["exc_line"], "source": src})
        else:
            hints.append({"code": "exception", "scenario": t["scenario"], "detail": t["exc_line"],
                          "source": src})
    for r in task_states:
        if r["status"] in ("failed", "cancelled"):
            msg = r.get("message") or ""
            code = "missing-import" if NAME_ERROR_RE.search(msg) else "task-failed"
            hints.append({"code": code, "scenario": r["scenario"],
                          "detail": "%s: %s %s" % (r["run"], r["status"], msg),
                          "source": "%s/%s/task_status.json" % (r["scenario"], r["run"])})
    for c in verdicts["non_pass_cases"]:
        if c["verdict"] == "FAIL":
            hints.append({"code": "criteria-fail", "scenario": c["scenario"],
                          "detail": "%s expected=%s actual=%s" % (c["case"], c.get("expected"), c.get("detail")),
                          "source": "%s/readings.json" % c["scenario"]})
        elif "auth" in str(c.get("note", "")).lower() or c["verdict"] == "AUTH-DENIED":
            hints.append({"code": "auth-denied", "scenario": c["scenario"], "detail": str(c.get("note")),
                          "source": "%s/readings.json" % c["scenario"]})
    for line in verdicts["summary_verdicts"]:
        if "AUTH-DENIED" in line or "rc=8" in line:
            hints.append({"code": "auth-denied", "scenario": line.split("=", 1)[0],
                          "detail": "401/403 somewhere in the chain: missing/wrong key, NOT a service outage",
                          "source": "summary.txt"})
        elif "ABORTED" in line:
            hints.append({"code": "aborted", "scenario": line.split("=", 1)[0],
                          "detail": line + " -- setup/transport abort (see server.log tail)",
                          "source": "summary.txt"})
    if guard.get("status") == "DIRTY":
        hints.append({"code": "scope-dirty", "scenario": "*",
                      "detail": "%s -- readings are NOT pinned evidence for %s" % (
                          guard.get("reason"), guard.get("expected_head")), "source": "scope_guard"})
    return hints


# ---------- extra per-kind evidence (UI / pytest) ----------

def collect_ui(scenes):
    out = []
    for name, sdir in scenes.items():
        rd = _read_json(sdir / "ui_g5_readings.json")
        if not isinstance(rd, dict):
            continue
        bad = {k: v for k, v in (rd.get("assertions") or {}).items() if v is not True}
        out.append({"scenario": name, "verdict": rd.get("verdict"), "false_assertions": bad,
                    "error": rd.get("error"), "api_call_count": rd.get("api_call_count"),
                    "browser_version": rd.get("browser_version"),
                    "console_errors": [redact(e)[0] for e in (rd.get("console_errors") or [])[:10]],
                    "wait_note": [redact(ln)[0] for ln in _read_text(sdir / "ui_stdout.txt").splitlines()
                                  if "WAIT_NOTE" in ln][:3]})
    return out


def collect_pytest(scenes):
    out = []
    for name, sdir in scenes.items():
        rc = _read_text(sdir / "pytest_rc.txt").strip()
        if not rc and not (sdir / "pytest_output.txt").is_file():
            continue
        lines = _read_text(sdir / "pytest_output.txt").splitlines()
        tail = [redact(ln)[0] for ln in lines[-30:]]
        fails = [redact(ln)[0] for ln in lines if ln.startswith(("FAILED", "ERROR"))][:20]
        out.append({"scenario": name, "rc": rc or None, "failed_lines": fails, "tail": tail})
    return out


def derive_ui_pytest_hints(ui_rows, pytest_rows):
    hints = []
    for u in ui_rows:
        if u["verdict"] == "BLOCKED":
            hints.append({"code": "ui-blocked", "scenario": u["scenario"],
                          "detail": str(u.get("error")), "source": "ui_g5_readings.json"})
        if u["false_assertions"].get("resultsRendered") is False:
            hints.append({"code": "ui-wait-timeout", "scenario": u["scenario"],
                          "detail": "results never rendered within the waitForFunction budget "
                                    "(cold KIE load? backend error? check WAIT_NOTE / server.log)",
                          "source": "ui_g5_readings.json"})
        if u["false_assertions"].get("apiRequiredCallsPresent") is False:
            hints.append({"code": "ui-api-set-missing", "scenario": u["scenario"],
                          "detail": "required /api/v1/* call set incomplete (analyze submitted? task result polled?)",
                          "source": "ui_g5_readings.json"})
    for p in pytest_rows:
        if p["rc"] not in (None, "0"):
            hints.append({"code": "pytest-failed", "scenario": p["scenario"],
                          "detail": "rc=%s %s" % (p["rc"], "; ".join(p["failed_lines"][:3]) or "see tail"),
                          "source": "pytest_output.txt"})
    return hints


# ---------- driver ----------

def _find_repo(root, explicit):
    if explicit:
        return os.path.abspath(explicit)
    top, err = _git(str(root), "rev-parse", "--show-toplevel")
    if top:
        return top
    top, err = _git(os.getcwd(), "rev-parse", "--show-toplevel")
    return top or None


def _expected_head(root, explicit):
    if explicit:
        return explicit
    for src in ("manifest.json",):
        m = _read_json(root / src)
        if isinstance(m, dict) and m.get("expected_head"):
            return m["expected_head"]
    m = re.search(r"EXPECTED_HEAD=(\S+)", _read_text(root / "summary.txt"))
    if m:
        return m.group(1)
    for rd in root.glob("*/readings.json"):
        frag = _read_json(rd)
        if isinstance(frag, dict) and frag.get("expected_head"):
            return frag["expected_head"]
    return ""


def run(args):
    root = os.path.abspath(args.dir)
    if not os.path.isdir(root):
        print("dir not found: %s" % root, file=sys.stderr)
        return 2
    rootp = Path(root)
    run_id, scenes = discover(rootp)
    repo = _find_repo(rootp, args.repo_dir)
    expected = _expected_head(rootp, args.expected_head)
    verdicts = collect_verdicts(rootp, scenes)
    tracebacks = collect_tracebacks(scenes, args.context)
    task_states = collect_task_states(scenes)
    gpu = collect_gpu(probe=not args.no_probe)
    fingerprint = collect_fingerprint(repo, probe=not args.no_probe)
    guard = scope_guard(repo, expected)                       # LAST (3.5-2)
    ui_rows, pytest_rows = collect_ui(scenes), collect_pytest(scenes)
    hints = derive_hints(verdicts, tracebacks, task_states, guard) + derive_ui_pytest_hints(ui_rows, pytest_rows)
    report = {"run_id": run_id, "dir": root, "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
              "repo": repo, "scenarios": sorted(scenes), "verdicts": verdicts,
              "tracebacks": tracebacks, "task_states": task_states, "ui": ui_rows, "pytest": pytest_rows,
              "gpu": gpu, "fingerprint": fingerprint, "scope_guard": guard, "hints": hints,
              "note": "triage is a first-clue extract, not a verdict (design 3.5-3); judging stays local"}
    out_dir = Path(args.out) if args.out else rootp
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "triage.json", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    with open(out_dir / "triage.md", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(report))
    print(json.dumps({"run_id": run_id, "scenarios": sorted(scenes), "tracebacks": len(tracebacks),
                      "hints": [h["code"] for h in hints], "scope_guard": guard["status"],
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


def render_md(rep):
    L = ["# triage -- %s" % rep["run_id"], "",
         "> first-clue extract only; the verdict lives in readings.json / summary.txt (judging stays local)", ""]
    L += ["## hints (%d)" % len(rep["hints"]), ""]
    for h in rep["hints"]:
        L.append("- **%s** `%s` -- %s  _(%s)_" % (h["code"], h["scenario"], h["detail"], h["source"]))
    if not rep["hints"]:
        L.append("- none: no failed task, no traceback, no non-PASS case, scope clean")
    L += ["", "## verdicts", "", "```"] + ["  " + v for v in rep["verdicts"]["summary_verdicts"]] + ["```", ""]
    for c in rep["verdicts"]["non_pass_cases"]:
        L.append("- `%s` / %s -> **%s** expected=%s actual=%s%s" % (
            c["scenario"], c["case"], c["verdict"], c.get("expected"), c.get("detail"),
            (" note=%s" % c["note"]) if c.get("note") else ""))
    L += ["", "## task states", ""]
    for r in rep["task_states"]:
        flag = "" if r["status"] in ("completed", "succeeded") else " **<-- not completed**"
        L.append("- `%s`/%s status=%s progress=%s result.json=%s proofpack.zip=%s%s%s" % (
            r["scenario"], r["run"], r["status"], r["progress"], r["result_json"], r["proofpack_zip"],
            (" message=%s" % r["message"]) if r.get("message") else "", flag))
    L += ["", "## tracebacks (%d)" % len(rep["tracebacks"]), ""]
    for t in rep["tracebacks"]:
        L += ["### `%s` %s:%s -- %s (frames=%d)" % (t["scenario"], t["file"], t["line"], t["exc_line"], t["frame_count"]),
              "", "```", *t["excerpt"], "```", ""]
    for u in rep["ui"]:
        L += ["## ui `%s` -> %s" % (u["scenario"], u["verdict"]), "",
              "- false assertions: `%s`" % json.dumps(u["false_assertions"]),
              "- api_call_count=%s browser=%s" % (u["api_call_count"], u["browser_version"])]
        if u["error"]:
            L.append("- error: %s" % u["error"])
        L += ["- wait_note: %s" % u["wait_note"], "- console_errors: %s" % u["console_errors"], ""]
    for p in rep["pytest"]:
        L += ["## pytest `%s` rc=%s" % (p["scenario"], p["rc"]), "", "```", *p["tail"], "```", ""]
    L += ["## gpu", "", "```", json.dumps(rep["gpu"], ensure_ascii=False), "```", "", "## fingerprint", "",
          "```", json.dumps(rep["fingerprint"], ensure_ascii=False, indent=1), "```", "",
          "## scope_guard (recheck, last)", "", "```", json.dumps(rep["scope_guard"], ensure_ascii=False, indent=1),
          "```", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="failure-scene triage + scope_guard recheck")
    ap.add_argument("--dir", help="suite OUT_DIR (or a single scenario dir)")
    ap.add_argument("--out", default="", help="output dir for triage.json/.md (default: --dir)")
    ap.add_argument("--repo-dir", default="", help="git repo for the guard (default: discovered from --dir)")
    ap.add_argument("--expected-head", default="", help="pin for the diff (default: manifest/summary/readings)")
    ap.add_argument("--context", type=int, default=15, help="lines of context around each traceback")
    ap.add_argument("--no-probe", action="store_true", help="skip nvidia-smi / node probes")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        from cloud_triage_selftest import self_test
        return self_test()
    if not args.dir:
        ap.error("--dir is required (or use --self-test)")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
