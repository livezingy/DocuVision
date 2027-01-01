#!/usr/bin/env python3
"""scenario_judge.py -- mechanical judge for unified cloud scenario suites (T2 step 9).

Reads a scenario spec (scripts/cloud/scenario_specs/*.json) plus a suite
result directory, applies the frozen criteria (predates readings; never
relaxed post hoc), emits a ``readings.json`` fragment {"run_id",
"pinned_commit","scope_guard","scenario","head","expected_head","strict_head",
"cases","notes","verdict"}. Case = PASS|FAIL|NOT-OBTAINED|SKIPPED-T0;
scenario = PASS|FAIL|BLOCKED; exit PASS=0 FAIL=1 BLOCKED=7. Missing OR
unreadable artifacts are NOT-OBTAINED (never fabricated; a truncated download
or an API error body saved as result.json is a missing reading, not a criteria
FAIL).

Suite directory convention: fixture index j (1-based) x repetition r (1..runs)
-> ``<dir>/fixture<j>_run<r>/`` with ``result.json`` / ``proofpack.zip`` /
``server.log``; plus ``pytest_output.txt`` + ``pytest_rc.txt`` (kind=pytest)
and ``ui_g5_readings.json`` (kind=ui). A fixture with ``"path": null`` yields
no directory; checks bound to that fixture_class become NOT-OBTAINED.
Self-test: ``--self-test`` (delegates to ``scenario_judge_selftest.py`` so this
module stays inside the 500-line scripts budget).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import zipfile

EXIT = {"PASS": 0, "FAIL": 1, "BLOCKED": 7, "SKIPPED-T0": 0}
NOT_OBTAINED = "NOT-OBTAINED"
# Real backend shape (assign_verdict returns a NEW structure, never mutates the
# input): per-field verification lands ONLY in view.fields_v2.fields
# (governance.py writes view["fields_v2"]); result.kie_fields_v2 keeps the
# pre-verification tree. Fallback kept for legacy/synthetic shapes.
FIELDS_PATH = ("view", "fields_v2", "fields")
FIELDS_PATH_FALLBACK = ("kie_fields_v2", "fields")
READING_ERRORS = (ValueError, KeyError, UnicodeDecodeError, OSError, zipfile.BadZipFile)


# ---------- normalization (spec-driven; criteria frozen in the spec) ----------

def _prune(node, excl_keys, patterns):
    if isinstance(node, dict):
        for key in list(node):
            if key in excl_keys or any(re.fullmatch(p, key) for p in patterns):
                del node[key]
            else:
                _prune(node[key], excl_keys, patterns)
    elif isinstance(node, list):
        for item in node:
            _prune(item, excl_keys, patterns)
    return node


def normalized_sha(obj, norm_cfg):
    pruned = _prune(copy.deepcopy(obj), norm_cfg.get("exclude_leaf_keys", []),
                    norm_cfg.get("exclude_leaf_patterns", []))
    dump = norm_cfg.get("dump", {})
    text = json.dumps(pruned, ensure_ascii=dump.get("ensure_ascii", False),
                      sort_keys=dump.get("sort_keys", False), indent=dump.get("indent"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[: int(norm_cfg.get("sha256_prefix", 64))]


# ---------- artifact access ----------

def _run_dirs(scenario, scenario_dir):
    """{(fixture_index_1based, rep): (dir_name, fixture_class)} for real fixtures."""
    dirs = {}
    for j, fx in enumerate(scenario.get("fixtures", []), start=1):
        if not fx.get("path"):
            continue
        for r in range(1, (int(scenario.get("runs", 1)) or 1) + 1):
            dirs[(j, r)] = ("fixture%d_run%d" % (j, r), fx.get("fixture_class", "unclassified"))
    return dirs


def _dirs_for_class(run_dirs, fixture_class):
    return [d for d, cls in run_dirs.values() if cls == fixture_class]


def _artifact_obj(scenario_dir, artifact, run_dir):
    """artifact: "result" | "report" (inside proofpack.zip).

    Returns (obj, None) or (None, error). Missing and unreadable collapse into
    one honest outcome: the reading was not obtained.
    """
    name = "result.json" if artifact == "result" else "proofpack.zip"
    path = os.path.join(scenario_dir, run_dir, name)
    if not os.path.isfile(path):
        return None, "%s missing in %s" % (name, run_dir)
    try:
        if artifact == "result":
            with open(path, encoding="utf-8") as fh:
                return json.load(fh), None
        if artifact == "report":
            with zipfile.ZipFile(path) as zf:
                return json.loads(zf.read("report.json").decode("utf-8")), None
    except READING_ERRORS as exc:
        return None, "%s unreadable in %s: %s: %s" % (
            name, run_dir, type(exc).__name__, str(exc)[:60])
    raise ValueError("unknown artifact: %s" % artifact)


def _fields_of(result_obj):
    node = result_obj
    for key in FIELDS_PATH:
        node = node.get(key) if isinstance(node, dict) else None
    if not isinstance(node, dict):
        node = result_obj
        for key in FIELDS_PATH_FALLBACK:
            node = node.get(key) if isinstance(node, dict) else None
    if not isinstance(node, dict):
        return {}
    return {k: v for k, v in node.items() if k != "items"}


def _dig(obj, dotted):
    node = obj
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None, False
        node = node[part]
    return node, True


def _count_keys(obj, names):
    hits = {n: 0 for n in names}

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in hits:
                    hits[k] += 1
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(obj)
    return hits


def _field_stats(result_obj):
    """Per-field (name, source, verdict) from view.fields_v2.fields
    (fallback kie_fields_v2.fields)."""
    stats = []
    for name, field in _fields_of(result_obj).items():
        ver = field.get("verification") if isinstance(field, dict) else None
        if isinstance(ver, dict):
            stats.append((name, str(ver.get("source") or ""), str(ver.get("verdict") or "")))
        else:
            stats.append((name, "<missing>", "<missing>"))
    return stats


def _case(cid, expected, actual, verdict, note=None):
    case = {"id": cid, "expected": expected, "actual": actual, "verdict": verdict}
    return case if not note else {**case, "note": note}


# ---------- check implementations (each returns one case dict) ----------

def chk_pair_sha(spec, sdir, chk, run_dirs):
    """Pair equality per fixture: reps of the SAME fixture must normalize to
    the same sha (S0: 1 fixture x 2 reps; runs=1 makes a group trivially equal)."""
    norm = spec["normalization"][chk["artifact"]]
    groups, missing = {}, []
    for (j, _r), (d, _cls) in sorted(run_dirs.items()):
        obj, err = _artifact_obj(sdir, chk["artifact"], d)
        if obj is None:
            missing.append(err)
        else:
            groups.setdefault(j, []).append(normalized_sha(obj, norm))
    if missing:
        return _case(chk["id"], "pair normalized sha equal (per fixture)",
                     "missing/unreadable artifacts: %s" % missing, NOT_OBTAINED)
    expect = chk.get("expect_sha256")
    expected = "per-fixture pair equal%s" % (" == %s" % expect if expect else "")
    flat = [s for shas in groups.values() for s in shas]
    if any(len(set(shas)) != 1 for shas in groups.values()):
        return _case(chk["id"], expected, "shas differ within fixture: %s" % groups, "FAIL")
    if expect and any(not s.startswith(expect) for s in flat):
        return _case(chk["id"], expected, "per-fixture shas: %s" % groups, "FAIL")
    return _case(chk["id"], expected, "per-fixture shas: %s" % groups, "PASS")


def _for_each_result(sdir, chk, run_dirs):
    objs = []
    for run_dir in sorted({d for d, _ in run_dirs.values()}):
        obj, err = _artifact_obj(sdir, "result", run_dir)
        if obj is None:
            return None, err
        objs.append(obj)
    return objs, None


def chk_key(spec, sdir, chk, run_dirs, want_present):
    objs, err = _for_each_result(sdir, chk, run_dirs)
    if objs is None:
        return _case(chk["id"], "key %s in every run" % chk["path"], err, NOT_OBTAINED)
    expected = "key '%s' %s in every run" % (chk["path"], "present" if want_present else "absent")
    found = [_dig(o, chk["path"])[1] for o in objs]
    req = chk.get("requires_key")
    if req and want_present:
        # Scope the gate to runs that produce the prerequisite tree: runs
        # without it cannot carry the key by design (e.g. auto doc types
        # have no v2 schema -> governance skips the verification step,
        # governance.py:83-86; Ying decision 2027-01-01). No applicable
        # run at all -> the gate was never exercised -> NOT-OBTAINED.
        applicable = [_dig(o, req)[1] for o in objs]
        if not any(applicable):
            return _case(chk["id"], expected,
                         {"note": "no run produces '%s'" % req,
                          "applicable_per_run": applicable}, NOT_OBTAINED)
        ok = all(f for f, a in zip(found, applicable) if a)
        actual = {"found_per_run": found, "applicable_per_run": applicable}
    else:
        ok = all(found) if want_present else not any(found)
        actual = {"found_per_run": found}
    return _case(chk["id"], expected, actual, "PASS" if ok else "FAIL")


def chk_count_zero(spec, sdir, chk, run_dirs):
    objs, err = _for_each_result(sdir, chk, run_dirs)
    if objs is None:
        return _case(chk["id"], "all key counts == 0", err, NOT_OBTAINED)
    total = {n: 0 for n in chk["keys"]}
    for obj in objs:
        for k, v in _count_keys(obj, chk["keys"]).items():
            total[k] += v
    bad = {k: v for k, v in total.items() if v != 0}
    return _case(chk["id"], "counts == 0 for %s (all runs)" % chk["keys"], total,
                 "PASS" if not bad else "FAIL")


def chk_membership(spec, sdir, chk, run_dirs):
    dirs = _dirs_for_class(run_dirs, chk["fixture_class"])
    if not dirs:
        return _case(chk["id"], "sources in %s" % chk["allowed"],
                     "no run dirs for fixture_class '%s'" % chk["fixture_class"], NOT_OBTAINED)
    allowed, bad = set(chk["allowed"]), []
    for d in dirs:
        obj, err = _artifact_obj(sdir, "result", d)
        if obj is None:
            return _case(chk["id"], "sources in %s" % chk["allowed"], err, NOT_OBTAINED)
        bad += ["%s:%s=%s" % (os.path.basename(d), n, s)
                for n, s, _v in _field_stats(obj) if s not in allowed]
    actual = {"checked_dirs": [os.path.basename(d) for d in dirs], "violations": bad}
    return _case(chk["id"], "every field verification.source in %s" % chk["allowed"],
                 actual, "PASS" if not bad else "FAIL")


def chk_verdict_absent(spec, sdir, chk, run_dirs):
    dirs = _dirs_for_class(run_dirs, chk["fixture_class"])
    expected = "0 fields with verdict '%s'" % chk["verdict"]
    if not dirs:
        return _case(chk["id"], expected,
                     "no run dirs for fixture_class '%s'" % chk["fixture_class"], NOT_OBTAINED)
    hits = []
    for d in dirs:
        obj, err = _artifact_obj(sdir, "result", d)
        if obj is None:
            return _case(chk["id"], expected, err, NOT_OBTAINED)
        hits += ["%s:%s" % (os.path.basename(d), n)
                 for n, _s, v in _field_stats(obj) if v == chk["verdict"]]
    return _case(chk["id"], "%s in fixture_class '%s'" % (expected, chk["fixture_class"]),
                 {"violations": hits}, "PASS" if not hits else "FAIL")


def chk_source_any(spec, sdir, chk, run_dirs):
    dirs = _dirs_for_class(run_dirs, chk["fixture_class"])
    expected = ">= %s fields with source '%s'" % (chk["min_count"], chk["source"])
    if not dirs:
        return _case(chk["id"], expected,
                     "no run dirs for fixture_class '%s'" % chk["fixture_class"], NOT_OBTAINED)
    count, per_dir, missing = 0, {}, []
    for d in dirs:
        obj, err = _artifact_obj(sdir, "result", d)
        if obj is None:
            missing.append(err)
            continue
        n = sum(1 for _n, s, _v in _field_stats(obj) if s == chk["source"])
        per_dir[os.path.basename(d)] = n
        count += n
    if missing:
        return _case(chk["id"], expected,
                     "missing/unreadable artifacts: %s" % missing, NOT_OBTAINED)
    ok = count >= int(chk["min_count"])
    return _case(chk["id"], expected + " (aggregate)",
                 {"total": count, "per_dir": per_dir}, "PASS" if ok else "FAIL")


def chk_observation(spec, sdir, chk, run_dirs):
    """Record a reading without gating (never FAIL; observation only)."""
    total = 0
    for d, _cls in run_dirs.values():
        obj, _err = _artifact_obj(sdir, "result", d)
        if obj is not None:
            total += sum(1 for _n, _s, v in _field_stats(obj) if v == "verified_grounding")
    return _case(chk["id"], "observation only (not a gate)",
                 {"verified_grounding_total": total}, "PASS", note=chk.get("record", ""))


def chk_pytest(spec, sdir, chk, run_dirs):
    rc_path, out_path = (os.path.join(sdir, f) for f in ("pytest_rc.txt", "pytest_output.txt"))
    if not (os.path.isfile(rc_path) and os.path.isfile(out_path)):
        return _case(chk["id"], "pytest rc == 0", "pytest artifacts missing", NOT_OBTAINED)
    try:
        with open(rc_path, encoding="utf-8") as fh:
            rc = fh.read().strip()
        with open(out_path, encoding="utf-8") as fh:
            tail = fh.read().strip().splitlines()[-3:]
    except (UnicodeDecodeError, OSError) as exc:
        return _case(chk["id"], "pytest rc == 0",
                     "pytest artifacts unreadable: %s: %s" % (type(exc).__name__, str(exc)[:60]),
                     NOT_OBTAINED)
    return _case(chk["id"], "pytest rc == 0", {"rc": rc, "tail": tail},
                 "PASS" if rc == "0" else "FAIL")


def chk_ui(spec, sdir, chk, run_dirs):
    """UI readings: BLOCKED / AUTH-DENIED are NOT-OBTAINED (infrastructure or
    auth), never a criteria FAIL; false assertions are FAIL."""
    expected = "all ui assertions true (default-off)"
    if os.path.isfile(os.path.join(sdir, "DELEGATED")):
        return _case(chk["id"], expected,
                     "UI leg delegated to operator (local Playwright); marker DELEGATED",
                     "SKIPPED-T0")
    path = os.path.join(sdir, "ui_g5_readings.json")
    if not os.path.isfile(path):
        return _case(chk["id"], expected, "ui_g5_readings.json missing", NOT_OBTAINED)
    try:
        with open(path, encoding="utf-8") as fh:
            readings = json.load(fh)
    except READING_ERRORS as exc:
        return _case(chk["id"], expected,
                     "ui_g5_readings.json unreadable: %s: %s"
                     % (type(exc).__name__, str(exc)[:60]), NOT_OBTAINED)
    verdict = readings.get("verdict")
    if verdict in ("AUTH-DENIED", "BLOCKED"):
        note = ("AUTH-DENIED (401) - auth problem, not a service outage"
                if verdict == "AUTH-DENIED"
                else "UI leg blocked: %s" % readings.get("error", ""))
        return _case(chk["id"], expected,
                     {"verdict": verdict, "error": readings.get("error", "")},
                     NOT_OBTAINED, note=note)
    assertions = readings.get("assertions") or {}
    if not assertions:
        return _case(chk["id"], expected,
                     "no assertions recorded in ui_g5_readings.json", NOT_OBTAINED)
    bad = {k: v for k, v in assertions.items() if v is not True}
    return _case(chk["id"], expected, assertions, "PASS" if not bad else "FAIL")


CHECKS = {
    "pair_normalized_sha": chk_pair_sha,
    "key_absent": lambda s, d, c, r: chk_key(s, d, c, r, want_present=False),
    "key_present": lambda s, d, c, r: chk_key(s, d, c, r, want_present=True),
    "count_zero": chk_count_zero,
    "field_source_membership": chk_membership,
    "verdict_absent": chk_verdict_absent,
    "field_source_any": chk_source_any,
    "observation": chk_observation,
    "pytest_rc0": chk_pytest,
    "ui_default_off": chk_ui,
}


# ---------- scenario driver ----------

def _fragment(scenario_name, meta, spec, cases, notes, verdict):
    m = meta or {}
    head = spec.get("pinned_head", "")
    return {"run_id": m.get("run_id", ""), "pinned_commit": m.get("pinned_commit", head),
            "scope_guard": m.get("scope_guard", ""), "scenario": scenario_name,
            "head": m.get("head", ""), "expected_head": m.get("expected_head", head),
            "strict_head": m.get("strict_head", ""), "cases": cases, "notes": notes,
            "verdict": verdict}


def judge_scenario(spec, scenario_name, scenario_dir, meta=None):
    scenario = next((s for s in spec.get("scenarios", [])
                     if s.get("name") == scenario_name), None)
    if scenario is None:
        raise SystemExit("scenario '%s' not in spec" % scenario_name)
    if not scenario.get("enabled", True):
        return _fragment(scenario_name, meta, spec, [], [scenario.get(
            "skip_reason", "SKIPPED-T0")], "SKIPPED-T0")
    run_dirs = _run_dirs(scenario, scenario_dir)
    cases, notes = [], []
    for chk in scenario.get("expected", []):
        fn = CHECKS.get(chk.get("type"))
        if fn is None:
            notes.append("unknown check type '%s'" % chk.get("type"))
            cases.append(_case(chk.get("id", "?"), "known check type", chk.get("type"), "FAIL"))
        else:
            cases.append(fn(spec, scenario_dir, chk, run_dirs))
    verdict = "FAIL" if any(c["verdict"] == "FAIL" for c in cases) else (
        "BLOCKED" if any(c["verdict"] == NOT_OBTAINED for c in cases) else "PASS")
    if cases and all(c["verdict"] == "SKIPPED-T0" for c in cases):
        verdict = "SKIPPED-T0"
    return _fragment(scenario_name, meta, spec, cases, notes, verdict)


def main(argv=None):
    ap = argparse.ArgumentParser(description="scenario judge (frozen criteria)")
    ap.add_argument("--spec", help="path to scenario spec JSON")
    ap.add_argument("--scenario", help="scenario name inside the spec")
    ap.add_argument("--dir", help="scenario result directory (suite layout)")
    ap.add_argument("--out", help="write readings.json fragment here")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--head", default="")
    ap.add_argument("--expected-head", default="")
    ap.add_argument("--strict-head", default="")
    ap.add_argument("--scope-guard", default="", help="scope_guard reading string")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        from scenario_judge_selftest import self_test
        return self_test()
    for required in ("spec", "scenario", "dir"):
        if not getattr(args, required):
            ap.error("--%s is required (or use --self-test)" % required)
    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    meta = {"run_id": args.run_id, "head": args.head,
            "expected_head": args.expected_head or spec.get("pinned_head", ""),
            "strict_head": args.strict_head, "scope_guard": args.scope_guard}
    readings = judge_scenario(spec, args.scenario, args.dir, meta)
    text = json.dumps(readings, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return EXIT.get(readings.get("verdict", "BLOCKED"), 7)


if __name__ == "__main__":
    sys.exit(main())
