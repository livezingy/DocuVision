#!/usr/bin/env python3
"""cloud_triage_selftest.py -- synthetic W7-run4-shaped scene for cloud_triage.

Split from cloud_triage.py to keep that module inside the 500-line scripts
budget. Builds a temp git repo with a suite OUT_DIR that mirrors the W7 run4
scene (suite_20270102_000102): the rotated fixture's task failed with
"Processing failed: name 'cv2' is not defined" and the server.log carries the
traceback through orchestration/envelope_builder_helpers._apply_inverse_rotation
(W7 record section 6). No network, no GPU (``--no-probe``).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

from cloud_triage import extract_tracebacks, redact, run

PIN = "0b2f3e6"
LEAK = "a3f9c1d2e4b6a8c0d2e4f6a8b0c2d4e6f8a0b2c4d6e8f0a2"  # 48 hex, key-shaped (fake)


def _git(repo, *args):
    subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.email=t@t", "-c", "user.name=t",
                    "-C", repo, *args], check=True, capture_output=True)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _wjson(path, obj):
    _write(path, json.dumps(obj, indent=1))


SERVER_LOG = """INFO:     Started server process [32916]
INFO:     Application startup complete.
INFO:     127.0.0.1:51000 - "POST /api/v1/analyze HTTP/1.1" 200 OK
2027-01-02 00:01:30.123 | ERROR    | app.orchestration.envelope_builder:build_envelope:244 - envelope build failed
Traceback (most recent call last):
  File "/repo/DocuVision/backend/app/orchestration/envelope_builder.py", line 244, in build_envelope
    polygon_view = _apply_inverse_rotation(
  File "/repo/DocuVision/backend/app/orchestration/envelope_builder_helpers.py", line 120, in _apply_inverse_rotation
    if cv2 is None:
NameError: name 'cv2' is not defined
DEBUG: upstream headers={'X-API-Key': '%s'}
DEBUG: resume token cached as %s
INFO:     127.0.0.1:51000 - "GET /api/v1/tasks/7f0c/result HTTP/1.1" 200 OK
""" % (LEAK, LEAK)


def _build_scene(root):
    repo = os.path.join(root, "repo")
    os.makedirs(os.path.join(repo, "backend", "app", "orchestration"))
    os.makedirs(os.path.join(repo, "packages", "docuvision-core"))
    _write(os.path.join(repo, "backend", "app", "orchestration", "mod.py"), "x = 1\n")
    _write(os.path.join(repo, "packages", "docuvision-core", "lib.py"), "y = 2\n")
    subprocess.run(["git", "init", "-q", repo], check=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    head = subprocess.run(["git", "-C", repo, "rev-parse", "--short", "HEAD"],
                          check=True, capture_output=True, text=True).stdout.strip()
    out = os.path.join(repo, "test_data", "local", "scenario_suite", "suite_20270102_000102")
    _write(os.path.join(out, "summary.txt"),
           "scenario suite (T2) machine summary\nrun_id=suite_20270102_000102 HEAD=%s EXPECTED_HEAD=%s "
           "scope_guard=CLEAN\napi_key_set=ephemeral\n--- scenario verdicts (plan order) ---\n"
           "S0-default-off-double-run=PASS\nS1-flag-on-fixtures=ABORTED (rc=1)\n"
           "elapsed_seconds:S0-default-off-double-run=155\n" % (head, head))
    _write(os.path.join(out, "plan.tsv"), "SC\tS0-default-off-double-run\tanalyze\t1\t2\n")
    _wjson(os.path.join(out, "manifest.json"), {"expected_head": head, "files": []})
    s0 = os.path.join(out, "S0-default-off-double-run")
    _write(os.path.join(s0, "server.log"), "INFO:     Application startup complete.\n")
    _wjson(os.path.join(s0, "readings.json"), {"scenario": "S0-default-off-double-run", "verdict": "PASS",
                                              "cases": [{"id": "G1-pair", "verdict": "PASS", "expected": "e",
                                                         "actual": "e"}]})
    for r in (1, 2):
        d = os.path.join(s0, "fixture1_run%d" % r)
        _wjson(os.path.join(d, "task_status.json"), {"status": "completed", "progress": 100})
        _write(os.path.join(d, "result.json"), "{}")
    s1 = os.path.join(out, "S1-flag-on-fixtures")
    _write(os.path.join(s1, "server.log"), SERVER_LOG)
    _wjson(os.path.join(s1, "readings.json"), {"scenario": "S1-flag-on-fixtures", "verdict": "BLOCKED",
                                              "expected_head": head,
                                              "cases": [{"id": "S1-rotated-fail-closed", "verdict": "NOT-OBTAINED",
                                                         "expected": "membership", "actual": "no run dir",
                                                         "note": "fixture run aborted"}]})
    _wjson(os.path.join(s1, "fixture1_run1", "task_status.json"), {"status": "completed", "progress": 100})
    _wjson(os.path.join(s1, "fixture4_run1", "task_status.json"),
           {"status": "failed", "progress": 75, "message": "Processing failed: name 'cv2' is not defined"})
    _wjson(os.path.join(s1, "fixture4_run1", "analyze_submit.json"), {"task_id": "7f0c"})
    return repo, out, head


def self_test():
    ok = total = 0

    def check(label, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("[triage][SELFTEST-FAIL] %s" % label)

    root = tempfile.mkdtemp(prefix="ctriage_selftest_")
    try:
        repo, out, head = _build_scene(root)

        def triage(out_dir=out, **over):
            ns = argparse.Namespace(dir=out_dir, out="", repo_dir="", expected_head="", context=15,
                                    no_probe=True)
            for k, v in over.items():
                setattr(ns, k, v)
            rc = run(ns)
            with open(os.path.join(out_dir, "triage.json"), encoding="utf-8") as fh:
                return rc, json.load(fh), open(os.path.join(out_dir, "triage.md"), encoding="utf-8").read()

        # 1) clean tree: the W7 cv2 NameError is extracted from BOTH the log and the task message
        rc, rep, md = triage(repo_dir=repo)
        codes = [(h["code"], h["scenario"]) for h in rep["hints"]]
        check("exit 0 + files written", rc == 0 and "triage" in md)
        check("hint missing-import for S1 (traceback + task message -> 2 hits)",
              codes.count(("missing-import", "S1-flag-on-fixtures")) == 2)
        check("traceback extracted: NameError raised in envelope_builder_helpers (innermost backend frame)",
              len(rep["tracebacks"]) == 1 and rep["tracebacks"][0]["exc_type"] == "NameError"
              and "envelope_builder_helpers.py" in rep["tracebacks"][0]["raise_frame"]
              and "envelope_builder.py" in rep["tracebacks"][0]["entry_frame"]
              and "name 'cv2' is not defined" in rep["tracebacks"][0]["exc_line"])
        check("traceback excerpt carries +/-15 context (redacted)",
              0 < len(rep["tracebacks"][0]["excerpt"]) <= 15 + 9 + 15)
        t4 = [t for t in rep["task_states"] if t["run"] == "fixture4_run1"][0]
        check("task end state: fixture4_run1 failed @75 with message",
              t4["status"] == "failed" and t4["progress"] == 75 and "cv2" in t4["message"])
        check("verdicts: S1 ABORTED surfaced + NOT-OBTAINED case listed",
              any("S1-flag-on-fixtures=ABORTED" in v for v in rep["verdicts"]["summary_verdicts"])
              and any(c["case"] == "S1-rotated-fail-closed" and c["verdict"] == "NOT-OBTAINED"
                      for c in rep["verdicts"]["non_pass_cases"]))
        check("aborted hint from summary", ("aborted", "S1-flag-on-fixtures") in codes)
        check("scope_guard CLEAN with empty pin_diff vs manifest expected_head",
              rep["scope_guard"]["status"] == "CLEAN" and rep["scope_guard"]["expected_head"] == head
              and rep["scope_guard"]["pin_diff"]["stat"] == "")
        check("scope_guard is the last computed section (3.5-2)",
              list(rep.keys())[-3:] == ["scope_guard", "hints", "note"])
        check("fingerprint git head == repo HEAD, packages probed without import",
              rep["fingerprint"]["git_head"] == head and isinstance(rep["fingerprint"]["packages"], dict))
        check("gpu skipped under --no-probe", rep["gpu"].get("skipped") == "--no-probe")
        blob = json.dumps(rep) + md
        check("leaked key never reaches triage output (redaction)",
              LEAK not in blob and "<redacted>" in blob and "<redacted-hex>" in blob)

        # 2) tracked dirt under a guarded path -> DIRTY_DIFF + scope-dirty hint
        mod = os.path.join(repo, "backend", "app", "orchestration", "mod.py")
        with open(mod, "a", encoding="utf-8") as fh:
            fh.write("x = 2\n")
        rc, rep, _ = triage(repo_dir=repo)
        check("tracked diff -> DIRTY_DIFF + scope-dirty hint",
              rc == 0 and rep["scope_guard"]["status"] == "DIRTY"
              and rep["scope_guard"]["reason"].startswith("DIRTY_DIFF")
              and any(h["code"] == "scope-dirty" for h in rep["hints"]))
        _git(repo, "checkout", "-q", "--", "backend")   # same autocrlf=false as the commit (Windows)
        # 3) untracked leftover under a guarded path -> DIRTY_PORCELAIN
        _write(os.path.join(repo, "backend", "app", "stale.pyc"), "junk")
        _, rep, _ = triage(repo_dir=repo)
        check("untracked leftover -> DIRTY_PORCELAIN",
              rep["scope_guard"]["status"] == "DIRTY"
              and rep["scope_guard"]["reason"].startswith("DIRTY_PORCELAIN")
              and "stale.pyc" in rep["scope_guard"]["porcelain"])
        os.remove(os.path.join(repo, "backend", "app", "stale.pyc"))
        # 4) --expected-head pin diff non-empty when the pin predates the commit
        _, rep, _ = triage(repo_dir=repo, expected_head="0000000")
        check("pin not resolvable -> pin_diff error recorded, porcelain still CLEAN",
              rep["scope_guard"]["pin_diff"]["error"] and rep["scope_guard"]["status"] == "CLEAN")
        # 5) no repo at all -> UNKNOWN, still written (never crashes on a pulled bundle)
        _, rep, _ = triage(repo_dir=os.path.join(root, "nope"))
        check("repo missing -> scope_guard UNKNOWN, exit path intact", rep["scope_guard"]["status"] == "UNKNOWN")

        # 6) message-only scene (no traceback in the log) still yields the NameError clue
        s9 = os.path.join(out, "S9-msg-only")
        _write(os.path.join(s9, "server.log"), "INFO:     Application startup complete.\n")
        _wjson(os.path.join(s9, "fixture1_run1", "task_status.json"),
               {"status": "failed", "progress": 75, "message": "Processing failed: name 'cv2' is not defined"})
        _, rep, _ = triage(repo_dir=repo)
        msg_hint = [h for h in rep["hints"] if h["code"] == "missing-import" and h["scenario"] == "S9-msg-only"]
        check("NameError from task message alone (no traceback) -> missing-import hint",
              len(msg_hint) == 1 and msg_hint[0]["source"].endswith("task_status.json"))

        # 7) UI + pytest evidence and their hints
        s3 = os.path.join(out, "S3-ui-default-off")
        _wjson(os.path.join(s3, "ui_g5_readings.json"),
               {"verdict": "BLOCKED", "error": "TimeoutError: Navigation timeout 60000ms exceeded",
                "assertions": {"completedWithoutError": False}, "api_call_count": 0})
        _write(os.path.join(s3, "ui_stdout.txt"), "WAIT_NOTE: Timeout 240000ms exceeded\nUI_G5: {}\n")
        _wjson(os.path.join(s3, "ui_g5_readings.json"),
               {"verdict": "FAIL", "api_call_count": 6, "browser_version": "1208",
                "assertions": {"resultsRendered": False, "zeroVerificationChips": True,
                               "apiRequiredCallsPresent": False},
                "console_errors": ["Failed to load resource ERR_TIMED_OUT %s" % LEAK]})
        s2 = os.path.join(out, "S2-golden")
        _write(os.path.join(s2, "pytest_rc.txt"), "1\n")
        _write(os.path.join(s2, "pytest_output.txt"), "FAILED tests/test_a.py::test_x - assert 1 == 2\n1 failed, 9 passed\n")
        _, rep, _ = triage(repo_dir=repo)
        ui_codes = sorted(h["code"] for h in rep["hints"] if h["scenario"] == "S3-ui-default-off")
        check("UI: wait-timeout + api-set-missing hints from false assertions",
              ui_codes == ["ui-api-set-missing", "ui-wait-timeout"])
        ui_row = [u for u in rep["ui"] if u["scenario"] == "S3-ui-default-off"][0]
        check("UI: browser_version + WAIT_NOTE captured, console error redacted",
              ui_row["browser_version"] == "1208" and ui_row["wait_note"]
              and LEAK not in json.dumps(ui_row) and "<redacted-hex>" in json.dumps(ui_row))
        check("pytest rc=1 -> pytest-failed hint with FAILED line",
              any(h["code"] == "pytest-failed" and "test_x" in h["detail"] for h in rep["hints"]))

        # 8) pure helpers
        chained = ("Traceback (most recent call last):\n  File \"a.py\", line 1, in f\n    g()\n"
                   "ValueError: boom\n\nTraceback (most recent call last):\n  File \"/r/backend/app/x.py\", line 2, in h\n"
                   "    raise\nImportError: no module\nafter")
        blocks = extract_tracebacks(chained, context=0)
        check("extract_tracebacks: two blocks, types and innermost raise frame",
              [b["exc_type"] for b in blocks] == ["ValueError", "ImportError"]
              and "/r/backend/app/x.py" in blocks[1]["raise_frame"]
              and blocks[0]["raise_frame"] == "File \"a.py\", line 1, in f"
              and blocks[0]["entry_frame"] == "File \"a.py\", line 1, in f")
        check("extract_tracebacks: no traceback -> []", extract_tracebacks("plain log\n", 3) == [])
        line, changed = redact("h={'X-API-Key': '%s'} API_KEY=abc123 AKIDZ1a2b3c4d5e6f7 sha=%s" % (LEAK, LEAK[:16]))
        check("redact: header / env / secret-id masked, 16-hex sha prefix kept",
              changed and LEAK not in line and "abc123" not in line and "AKIDZ1" not in line and LEAK[:16] in line)
        check("redact: non-secret line untouched", redact("INFO: 200 OK")[1] is False)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("[triage][SELFTEST] %d/%d passed" % (ok, total))
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(self_test())
