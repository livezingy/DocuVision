#!/usr/bin/env python3
"""cloud_estimate.py -- suite duration estimate + auto-shutdown timer hint (design v4 §4.2).

The container has no power-off primitive (smoke S10), so the operator sets the
platform "auto-shutdown time" BEFORE the round; this tool tells them what to
set it to. Printed by scenario_suite_verify.sh at plan phase.

Sources (per scenario ``est = max(spec, history P90)``):
  1. spec: an explicit ``est_seconds`` wins; otherwise a default by kind:
       analyze = STARTUP 60s + first cold run 70s + 25s per further run, where
                 runs = sum over fixtures WITH a path of ``runs`` (a null-path
                 fixture is NOT-OBTAINED by design and costs nothing)
       ui      = 180s
       pytest  = 120s flat (the collection-based 0.5s/case rule is deferred:
                 the golden pytest scenario is T0-local, SKIPPED-T0 in the suite)
     disabled scenarios cost 0.
  2. history: a previous ``summary.txt`` with ``elapsed_seconds:<name>=<n>``
     lines (written by the suite since P1) -> nearest-rank P90 per scenario.
Margin: upload by tarball size at 2 MB/min (``--tar-mb``, default 3 from the
W7 2.8MB tarball) + a fixed 10 min.

Output ``estimate.json``: {scenarios:[{name,kind,enabled,est_seconds,source}],
total_seconds, upload_seconds, margin_seconds, estimated_minutes,
recommended_timer_minutes}. With ``--banner`` one line on stdout:
  ESTIMATE: ~N min (scenarios Ss + upload Us) | set the platform auto-shutdown timer >= M min
N = ceil((total + upload) / 60); M = N + 10 rounded UP to a multiple of 5.

Exit: 0 written, 2 config. ``--self-test`` runs synthetic specs (no network,
no GPU, temp dir only).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

STARTUP_S = 60
COLD_RUN_S = 70
WARM_RUN_S = 25
UI_S = 180
PYTEST_S = 120
UPLOAD_MB_PER_MIN = 2.0
MARGIN_S = 600
TIMER_EXTRA_MIN = 10
TIMER_STEP_MIN = 5


def _runnable_runs(scenario):
    """Total executions a scenario will really perform (path-bearing fixtures only)."""
    runs = int(scenario.get("runs", 1) or 1)
    return sum(runs for fx in scenario.get("fixtures", []) if fx.get("path"))


def kind_default(scenario):
    kind = scenario.get("kind")
    if kind == "analyze":
        n = _runnable_runs(scenario)
        return STARTUP_S + (COLD_RUN_S + WARM_RUN_S * (n - 1) if n else 0)
    if kind == "ui":
        return UI_S
    if kind == "pytest":
        return PYTEST_S
    return 0


def parse_history(text):
    """``elapsed_seconds:<name>=<n>`` lines -> {name: [seconds,...]} (order kept)."""
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("elapsed_seconds:"):
            continue
        body = line[len("elapsed_seconds:"):]
        name, _sep, raw = body.rpartition("=")
        try:
            out.setdefault(name.strip(), []).append(int(raw.strip()))
        except ValueError:
            continue
    return out


def p90(samples):
    """Nearest-rank P90 (n=1 -> the sample itself)."""
    s = sorted(samples)
    return s[max(0, math.ceil(0.9 * len(s)) - 1)]


def estimate(spec, history=None, tar_mb=3.0):
    hist = history or {}
    rows = []
    for sc in spec.get("scenarios", []):
        enabled = bool(sc.get("enabled", True))
        name = sc.get("name", "?")
        if not enabled:
            rows.append({"name": name, "kind": sc.get("kind"), "enabled": False,
                         "est_seconds": 0, "source": "disabled"})
            continue
        if "est_seconds" in sc:
            est, source = int(sc["est_seconds"]), "spec"
        else:
            est, source = kind_default(sc), "kind-default"
        samples = hist.get(name)
        if samples:
            hp = p90(samples)
            if hp > est:
                est, source = hp, "history-p90"
        rows.append({"name": name, "kind": sc.get("kind"), "enabled": True,
                     "est_seconds": est, "source": source,
                     "history_samples": len(samples or [])})
    total = sum(r["est_seconds"] for r in rows)
    upload = max(1, math.ceil(float(tar_mb) / UPLOAD_MB_PER_MIN)) * 60
    n_min = math.ceil((total + upload) / 60)
    m_min = int(math.ceil((n_min + TIMER_EXTRA_MIN) / TIMER_STEP_MIN) * TIMER_STEP_MIN)
    return {"scenarios": rows, "total_seconds": total, "upload_seconds": upload,
            "margin_seconds": MARGIN_S, "estimated_minutes": n_min,
            "recommended_timer_minutes": m_min, "tar_mb": float(tar_mb),
            "provenance": "design v4 section 4.2 (analyze 60+70+25/run, ui 180, pytest 120 flat; "
                          "upload 2MB/min; margin 10min; timer = N+10 rounded up to 5)"}


def banner(est):
    return ("ESTIMATE: ~%d min (scenarios %ds + upload %ds) | set the platform "
            "auto-shutdown timer >= %d min" % (est["estimated_minutes"], est["total_seconds"],
                                               est["upload_seconds"],
                                               est["recommended_timer_minutes"]))


def self_test():
    ok = total = 0

    def check(label, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("[estimate][SELFTEST-FAIL] %s" % label)

    spec = {"scenarios": [
        {"name": "S0", "kind": "analyze", "runs": 2,
         "fixtures": [{"path": "a.pdf"}]},
        {"name": "S1", "kind": "analyze", "runs": 1,
         "fixtures": [{"path": "a.pdf"}, {"path": None}, {"path": "b.png"}, {"path": "c.png"}]},
        {"name": "S2", "kind": "pytest", "enabled": False},
        {"name": "S3", "kind": "ui"},
        {"name": "S4", "kind": "ui", "est_seconds": 240},
        {"name": "S5", "kind": "analyze", "fixtures": [{"path": None}]},
        {"name": "S6", "kind": "pytest"},
    ]}
    est = estimate(spec, tar_mb=3.0)
    by = {r["name"]: r for r in est["scenarios"]}
    check("analyze runs=2 one fixture -> 60+70+25 = 155", by["S0"]["est_seconds"] == 155)
    check("analyze 3 path-bearing fixtures x1 -> 60+70+50 = 180 (null path costs 0)",
          by["S1"]["est_seconds"] == 180)
    check("disabled -> 0", by["S2"]["est_seconds"] == 0 and by["S2"]["source"] == "disabled")
    check("ui default 180", by["S3"]["est_seconds"] == 180)
    check("explicit est_seconds wins", by["S4"]["est_seconds"] == 240 and by["S4"]["source"] == "spec")
    check("analyze with only null-path fixtures -> startup only", by["S5"]["est_seconds"] == 60)
    check("pytest flat 120", by["S6"]["est_seconds"] == 120)
    total_exp = 155 + 180 + 0 + 180 + 240 + 60 + 120
    check("total = sum", est["total_seconds"] == total_exp)
    check("upload 3MB @2MB/min -> 120s", est["upload_seconds"] == 120)
    n_min = -(-(total_exp + 120) // 60)
    m_min = -(-(n_min + 10) // 5) * 5
    check("N/M arithmetic", est["estimated_minutes"] == n_min
          and est["recommended_timer_minutes"] == m_min)
    text = banner(est)
    check("banner carries N and M", ("~%d min" % n_min) in text and (">= %d min" % m_min) in text)
    # history P90: max(spec, p90) with nearest-rank
    hist = parse_history("scenario suite (T2) machine summary\r\nS0=PASS\r\n"
                         "elapsed_seconds:S0=100\r\nelapsed_seconds:S0=400\r\n"
                         "elapsed_seconds:S0=200\r\nelapsed_seconds:S0=bad\r\n"
                         "elapsed_seconds:S3=90\r\n")
    check("history parse: CRLF + junk tolerated", hist == {"S0": [100, 400, 200], "S3": [90]})
    est2 = estimate(spec, history=hist)
    by2 = {r["name"]: r for r in est2["scenarios"]}
    check("history p90 (400) > spec (155) -> 400 / history-p90",
          by2["S0"]["est_seconds"] == 400 and by2["S0"]["source"] == "history-p90"
          and by2["S0"]["history_samples"] == 3)
    check("history p90 (90) < spec (180) -> spec kept",
          by2["S3"]["est_seconds"] == 180 and by2["S3"]["source"] == "kind-default")
    check("p90 nearest rank", p90([1]) == 1 and p90(list(range(1, 11))) == 9)
    print("[estimate][SELFTEST] %d/%d passed" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="suite duration estimate (design v4 section 4.2)")
    ap.add_argument("--spec", help="scenario spec JSON")
    ap.add_argument("--out", default="", help="write estimate.json here")
    ap.add_argument("--history", default="", help="previous round summary.txt (elapsed_seconds lines)")
    ap.add_argument("--tar-mb", type=float, default=3.0, help="expected tarball size for the upload margin")
    ap.add_argument("--banner", action="store_true", help="print the one-line operator banner")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.spec:
        ap.error("--spec is required (or use --self-test)")
    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    history = None
    if args.history and os.path.isfile(args.history):
        with open(args.history, encoding="utf-8") as fh:
            history = parse_history(fh.read())
    est = estimate(spec, history=history, tar_mb=args.tar_mb)
    est["spec"] = os.path.basename(args.spec)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(est, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    print(json.dumps(est, ensure_ascii=False))
    if args.banner:
        print(banner(est))
    return 0


if __name__ == "__main__":
    sys.exit(main())
