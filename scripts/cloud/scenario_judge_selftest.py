#!/usr/bin/env python3
"""scenario_judge_selftest.py -- synthetic self-test for scenario_judge.

Split out of scenario_judge.py to keep that module inside the 500-line
scripts budget (scripts/lint_file_size.py). No network / GPU / repo fixtures;
all cases are synthesized in a temp dir. Covers the healthy battery, the
missing/unreadable artifact paths (NOT-OBTAINED, never a criteria FAIL), the
ui readings verdict mapping and the disabled-scenario fragment schema.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
import zipfile

from scenario_judge import (
    EXIT,
    NOT_OBTAINED,
    _field_stats,
    _run_dirs,
    chk_count_zero,
    chk_key,
    chk_membership,
    chk_observation,
    chk_pair_sha,
    chk_source_any,
    chk_ui,
    chk_verdict_absent,
    judge_scenario,
    normalized_sha,
)


def self_test():
    tmp = tempfile.mkdtemp(prefix="sj_selftest_")
    ok = total = 0

    def check(label, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("[judge][SELFTEST-FAIL] %s" % label)

    def _n(excl, pats):
        return {"exclude_leaf_keys": excl, "exclude_leaf_patterns": pats,
                "dump": {"indent": 2, "sort_keys": True}, "sha256_prefix": 16}
    norm = {"report": _n(["generated_at", "processed_at", "task_id"], ["kie_[a-z]+(_[a-z]+)*_ms"]),
            "result": _n(["file_path", "image_url", "processed_at"],
                         ["kie_[a-z]+(_[a-z]+)*_ms", "processing_time_ms"])}
    spec = {"pinned_head": "deadbee", "normalization": norm, "scenarios": [{
        "name": "T", "kind": "analyze", "runs": 2,
        "fixtures": [{"path": "a.pdf", "fixture_class": "born-digital"},
                     {"path": "b.png", "fixture_class": "scanned"}],
        "expected": []}, {
        "name": "OFF", "kind": "pytest", "enabled": False, "skip_reason": "SKIPPED-T0: disabled"}]}

    def report(name, wall_ms, carrier):
        return {"header": {"task_id": name, "processed_at": "T-" + name},
                "footer": {"generated_at": "G-" + name},
                "kie_meta": {"kie_wall_ms": wall_ms},
                "kie_fields": {"carrier": carrier}}

    def write_run(j, r, report_obj, result_obj):
        d = os.path.join(tmp, "fixture%d_run%d" % (j, r))
        os.makedirs(d, exist_ok=True)
        with zipfile.ZipFile(os.path.join(d, "proofpack.zip"), "w") as zf:
            zf.writestr("report.json", json.dumps(report_obj))
        with open(os.path.join(d, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result_obj, fh)
        return d
    # normalization: excluded leaves ignored; one-byte content change detected
    r1, r2 = report("id-1", 111, "ACME"), report("id-2", 222, "ACME")
    check("norm pair equal", normalized_sha(r1, norm["report"])
          == normalized_sha(r2, norm["report"]))
    check("tamper detected", normalized_sha(r1, norm["report"])
          != normalized_sha(report("id-1", 111, "ACME."), norm["report"]))
    r3 = copy.deepcopy(r1)
    r3["kie_fields"]["carrier"] = "ACME2"
    check("content change detected", normalized_sha(r1, norm["report"]) != normalized_sha(r3, norm["report"]))

    # scenario dirs: 2 fixtures x 2 reps -> 4 dirs (mapping contract).
    # Real backend shape: verification lives in view.fields_v2.fields
    # (assign_verdict returns new structure, never mutates result.kie_fields_v2),
    # so born-digital fixture1 carries a bare kie_fields_v2 sibling.
    qg = {"verification": {"source": "quote_grounding", "verdict": "verified_grounding"}}
    pc = {"verification": {"source": "paddlex_rec", "verdict": "consistency_checked"}}
    d1 = write_run(1, 1, r1, {"view": {"fields_v2": {"fields": {"carrier": dict(qg)}}},
                              "kie_fields_v2": {"fields": {"carrier": {"value": "ACME"}}}})
    d2 = write_run(1, 2, r2, {"view": {"fields_v2": {"fields": {"carrier": dict(qg)}}},
                              "kie_fields_v2": {"fields": {"carrier": {"value": "ACME"}}}})
    d3 = write_run(2, 1, report("id-3", 5, "SCAN"), {"view": {"fields_v2": {"fields": {"total": dict(pc)}}}})
    d4 = write_run(2, 2, report("id-4", 6, "SCAN"), {"view": {"fields_v2": {"fields": {"total": dict(pc)}}}})
    check("run dirs exist", all(os.path.isdir(d) for d in (d1, d2, d3, d4)))
    stats = _field_stats({"view": {"fields_v2": {"fields": {"carrier": dict(qg)}}},
                          "kie_fields_v2": {"fields": {"carrier": {"value": "ACME"}}}})
    check("field stats read view path (not stale sibling)",
          stats == [("carrier", "quote_grounding", "verified_grounding")])

    sc = spec["scenarios"][0]
    run_dirs = _run_dirs(sc, tmp)
    pair = chk_pair_sha(spec, tmp, {"id": "p", "artifact": "report"}, run_dirs)
    pair_bad = chk_pair_sha(spec, tmp, {"id": "p", "artifact": "report",
                                        "expect_sha256": "0000000000000000"}, run_dirs)
    check("pair PASS + expect mismatch FAIL",
          pair["verdict"] == "PASS" and pair_bad["verdict"] == "FAIL")
    ka = chk_key(spec, tmp, {"id": "k", "artifact": "result", "path": "verification"}, run_dirs, want_present=False)
    kp = chk_key(spec, tmp, {"id": "k", "artifact": "result", "path": "view"}, run_dirs, want_present=True)
    check("key_absent/key_present PASS", ka["verdict"] == "PASS" and kp["verdict"] == "PASS")
    z_ok = chk_count_zero(spec, tmp, {"id": "z", "artifact": "result", "keys": ["rasterized_pages"]}, run_dirs)
    z_bad = chk_count_zero(spec, tmp, {"id": "z", "artifact": "result", "keys": ["verification"]}, run_dirs)
    check("count_zero PASS/FAIL", z_ok["verdict"] == "PASS" and z_bad["verdict"] == "FAIL")
    mem_ok = chk_membership(spec, tmp, {"id": "m", "fixture_class": "scanned", "allowed": ["paddlex_rec", "none"]}, run_dirs)
    mem_bad = chk_membership(spec, tmp, {"id": "m", "fixture_class": "scanned", "allowed": ["none"]}, run_dirs)
    rot = chk_membership(spec, tmp, {"id": "m", "fixture_class": "rotated", "allowed": ["none"]}, run_dirs)
    check("membership PASS/FAIL + missing class NOT-OBTAINED",
          mem_ok["verdict"] == "PASS" and mem_bad["verdict"] == "FAIL"
          and rot["verdict"] == NOT_OBTAINED)
    va_ok = chk_verdict_absent(spec, tmp, {"id": "v", "fixture_class": "scanned", "verdict": "verified_grounding"}, run_dirs)
    va_bad = chk_verdict_absent(spec, tmp, {"id": "v", "fixture_class": "born-digital", "verdict": "verified_grounding"}, run_dirs)
    check("verdict_absent PASS/FAIL",
          va_ok["verdict"] == "PASS" and va_bad["verdict"] == "FAIL")
    any_ok = chk_source_any(spec, tmp, {"id": "a", "fixture_class": "scanned", "source": "paddlex_rec", "min_count": 1}, run_dirs)
    any_bad = chk_source_any(spec, tmp, {"id": "a", "fixture_class": "born-digital", "source": "paddlex_rec", "min_count": 1}, run_dirs)
    check("source_any PASS/FAIL",
          any_ok["verdict"] == "PASS" and any_bad["verdict"] == "FAIL")
    obs = chk_observation(spec, tmp, {"id": "o", "record": "reading only"}, run_dirs)
    check("observation PASS + reading", obs["verdict"] == "PASS" and obs["actual"]["verified_grounding_total"] == 2)

    # missing artifact -> NOT-OBTAINED case -> scenario BLOCKED
    shutil.rmtree(d4)
    sc["expected"] = [{"id": "p", "type": "pair_normalized_sha", "artifact": "report"}]
    blocked = judge_scenario(spec, "T", tmp, meta={"run_id": "t"})
    check("missing artifact -> BLOCKED", blocked["verdict"] == "BLOCKED")
    check("exit mapping", EXIT["PASS"] == 0 and EXIT["FAIL"] == 1 and EXIT["BLOCKED"] == 7)

    # judge end-to-end on the healthy battery
    write_run(2, 2, report("id-4", 6, "SCAN"),
              {"kie_fields_v2": {"fields": {"total": dict(pc)}}})
    sc["expected"] = [
        {"id": "p", "type": "pair_normalized_sha", "artifact": "report"},
        {"id": "k", "type": "key_absent", "artifact": "result", "path": "verification"},
        {"id": "z", "type": "count_zero", "artifact": "result",
         "keys": ["rasterized_pages"]},
        {"id": "m", "type": "field_source_membership", "fixture_class": "scanned",
         "allowed": ["paddlex_rec", "none"]},
        {"id": "v", "type": "verdict_absent", "fixture_class": "scanned",
         "verdict": "verified_grounding"},
        {"id": "a", "type": "field_source_any", "fixture_class": "scanned",
         "source": "paddlex_rec", "min_count": 1},
        {"id": "o", "type": "observation"}]
    readings = judge_scenario(spec, "T", tmp, meta={"run_id": "t"})
    check("end-to-end PASS", readings["verdict"] == "PASS")
    check("readings schema keys", set(readings) >= {
        "run_id", "pinned_commit", "scope_guard", "scenario", "head",
        "expected_head", "strict_head", "cases", "notes", "verdict"})

    # --- unreadable artifacts are NOT-OBTAINED, never a criteria FAIL (P1-4) ---
    d = os.path.join(tmp, "fixture1_run1")
    with open(os.path.join(d, "proofpack.zip"), "wb") as fh:      # API error body, not a zip
        fh.write(b'{"detail":"Invalid or missing API key"}')
    with zipfile.ZipFile(os.path.join(tmp, "fixture1_run2", "proofpack.zip"), "w") as zf:
        zf.writestr("other.txt", "no report.json here")            # zip without report.json
    bad_report = chk_pair_sha(spec, tmp, {"id": "p", "artifact": "report"}, run_dirs)
    check("non-zip / zip-without-report -> NOT-OBTAINED",
          bad_report["verdict"] == NOT_OBTAINED and "unreadable" in str(bad_report["actual"]))
    with open(os.path.join(d, "result.json"), "w", encoding="utf-8") as fh:
        fh.write('{"detail":"Invalid or missing API key"}')        # 401/500 body, not a result
    err_body = chk_key(spec, tmp, {"id": "k", "artifact": "result", "path": "verification"},
                       run_dirs, want_present=True)
    check("error-body result.json -> FAIL (key truly absent, readable)",
          err_body["verdict"] == "FAIL")
    with open(os.path.join(d, "result.json"), "w", encoding="utf-8") as fh:
        fh.write("{truncated")                                      # malformed JSON
    broken = chk_key(spec, tmp, {"id": "k", "artifact": "result", "path": "verification"},
                     run_dirs, want_present=True)
    check("malformed result.json -> NOT-OBTAINED", broken["verdict"] == NOT_OBTAINED)
    shutil.rmtree(os.path.join(tmp, "fixture2_run1"))
    shutil.rmtree(os.path.join(tmp, "fixture2_run2"))
    miss_any = chk_source_any(spec, tmp, {"id": "a", "fixture_class": "scanned",
                                          "source": "paddlex_rec", "min_count": 1}, run_dirs)
    check("source_any missing result -> NOT-OBTAINED", miss_any["verdict"] == NOT_OBTAINED)

    # --- ui readings verdict mapping (P1-4) ---
    def ui_dir(name, payload):
        u = os.path.join(tmp, name)
        os.makedirs(u, exist_ok=True)
        with open(os.path.join(u, "ui_g5_readings.json"), "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        return u
    chk = {"id": "ui", "type": "ui_default_off"}
    ok_ui = chk_ui(spec, ui_dir("ui_ok", {"verdict": "PASS", "assertions": {"a": True}}), chk, {})
    fail_ui = chk_ui(spec, ui_dir("ui_fail", {"verdict": "FAIL", "assertions": {"a": False}}), chk, {})
    blocked_ui = chk_ui(spec, ui_dir("ui_blk", {"verdict": "BLOCKED", "error": "net::ERR_CONNECTION_REFUSED"}), chk, {})
    auth_ui = chk_ui(spec, ui_dir("ui_auth", {"verdict": "AUTH-DENIED", "assertions": {"a": False}}), chk, {})
    empty_ui = chk_ui(spec, ui_dir("ui_empty", {"verdict": "PASS", "assertions": {}}), chk, {})
    bad_json = os.path.join(tmp, "ui_bad")
    os.makedirs(bad_json, exist_ok=True)
    with open(os.path.join(bad_json, "ui_g5_readings.json"), "w", encoding="utf-8") as fh:
        fh.write("{not json")
    unreadable_ui = chk_ui(spec, bad_json, chk, {})
    check("ui PASS/FAIL mapping", ok_ui["verdict"] == "PASS" and fail_ui["verdict"] == "FAIL")
    check("ui BLOCKED/AUTH-DENIED -> NOT-OBTAINED",
          blocked_ui["verdict"] == NOT_OBTAINED and auth_ui["verdict"] == NOT_OBTAINED)
    check("ui empty assertions / unreadable -> NOT-OBTAINED",
          empty_ui["verdict"] == NOT_OBTAINED and unreadable_ui["verdict"] == NOT_OBTAINED)

    # --- requires_key scoping (S1 verification-summary amendment, Ying 2027-01-01) ---
    def _kd(name, obj):
        d = os.path.join(tmp, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(obj, fh)
        return d
    _kd("key_ok", {"view": {"fields_v2": {"fields": {}}}, "verification": {"enabled": True}})
    _kd("key_na", {"kie_fields_v2": {"fields": {}}})              # no fields_v2 -> not applicable
    _kd("key_missing", {"view": {"fields_v2": {"fields": {}}}})   # applicable but summary absent
    kchk = {"id": "k", "artifact": "result", "path": "verification",
            "requires_key": "view.fields_v2"}
    check("requires_key scoped PASS (non-applicable run exempt)",
          chk_key(spec, tmp, kchk, {(1, 1): ("key_ok", "c"), (1, 2): ("key_na", "c")},
                  want_present=True)["verdict"] == "PASS")
    check("requires_key FAIL on applicable run missing key",
          chk_key(spec, tmp, kchk, {(1, 1): ("key_ok", "c"), (1, 3): ("key_missing", "c")},
                  want_present=True)["verdict"] == "FAIL")
    check("requires_key no applicable run -> NOT-OBTAINED",
          chk_key(spec, tmp, kchk, {(1, 2): ("key_na", "c")}, want_present=True)
          ["verdict"] == NOT_OBTAINED)

    # --- disabled scenario: full fragment schema, SKIPPED-T0, exit 0 ---
    off = judge_scenario(spec, "OFF", tmp, meta={"run_id": "t"})
    check("disabled scenario SKIPPED-T0 + schema",
          off["verdict"] == "SKIPPED-T0" and set(off) >= {
              "run_id", "pinned_commit", "scope_guard", "scenario", "head",
              "expected_head", "strict_head", "cases", "notes", "verdict"})

    print("[judge][SELFTEST] %d/%d passed" % (ok, total))
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(self_test())
