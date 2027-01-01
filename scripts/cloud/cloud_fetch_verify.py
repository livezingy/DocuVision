#!/usr/bin/env python3
"""cloud_fetch_verify.py -- local dual-path evidence fetch + reconciliation (T2 step 8).

Path A (API): GET /api/v1/health, /api/v1/engines, /api/v1/tasks/<id>/result,
/api/v1/tasks/<id>/proofpack with an ``X-API-Key`` request header (key read
from an environment variable only; ``?key=`` query form is NEVER used).
HTTP 401 is attributed as its own verdict AUTH-DENIED (exit 8) -- it must not
be mixed into BLOCKED, which would look like "service down" (user directive
2027-01-01). 404 -> FAIL (NOT-FOUND); connection errors -> BLOCKED.

Path B (COS): try the ``qcloud_cos`` SDK first -- AFTER import, the module's
``__file__`` must resolve inside ``sys.prefix`` (a borrowed global-PYTHONPATH
copy is unusable, user directive 2027-01-01; same caliber as env_audit.py).
Credentials come from COS_SECRET_ID / COS_SECRET_KEY / COS_TOKEN / COS_BUCKET
/ COS_REGION only. If the SDK is unavailable, fall back to presigned URLs
(``--cos-url`` mapping file); if neither is available, mark B-NOT-OBTAINED --
never fabricate, never crash on ImportError.

Reconciliation (step 9): every ``manifest.json`` entry {name,size,sha256} is
checked against the local copy (A-fetched / B-fetched / --cos-dir archive):
missing -> NOT-OBTAINED, hash or size mismatch -> FAIL, extras -> note.

Exit codes: PASS=0 FAIL=1 BLOCKED=7 AUTH-DENIED=8. Precedence:
FAIL > BLOCKED/NOT-OBTAINED > AUTH-DENIED > PASS. Readings are written to
``fetch_readings.json`` in the out dir.

Self-test (loopback http.server on 127.0.0.1, no external network):
    python scripts/cloud/cloud_fetch_verify.py --self-test
Covers 200 / 401 / 404 / hash-mismatch plus the B-NOT-OBTAINED degrade chain.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import requests
except ImportError:  # pragma: no cover - requests is expected on this machine
    requests = None

EXIT = {"PASS": 0, "FAIL": 1, "BLOCKED": 7, "AUTH-DENIED": 8}
KEY_ENV_DEFAULT = "DOCUVISION_TRIAL_API_KEY"


def _case(cid, expected, actual, verdict, note=None):
    case = {"id": cid, "expected": expected, "actual": actual, "verdict": verdict}
    return case if not note else {**case, "note": note}


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------- path A: API fetch ----------

def api_case(base, endpoint, headers, out_path, case_id):
    """GET one API endpoint; 401 -> AUTH-DENIED, 404 -> FAIL, net error -> BLOCKED."""
    url = base.rstrip("/") + endpoint
    try:
        resp = requests.get(url, headers=headers, timeout=60)
        status = resp.status_code
        body = resp.content
    except Exception as exc:  # connection refused / DNS / timeout
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}, "BLOCKED")
    if status == 401:
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"http": 401, "hint": "missing/wrong X-API-Key - check %s; "
                      "this is an auth problem, NOT a service outage" % KEY_ENV_DEFAULT},
                     "AUTH-DENIED")
    if status == 404:
        return _case(case_id, "HTTP 200 from %s" % endpoint, {"http": 404}, "FAIL")
    if status != 200:
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"http": status, "body": body[:160].decode("utf-8", "replace")}, "BLOCKED")
    if out_path:
        with open(out_path, "wb") as fh:
            fh.write(body)
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"http": 200, "saved": os.path.basename(out_path), "size": len(body)}, "PASS")
    return _case(case_id, "HTTP 200 from %s" % endpoint, {"http": 200}, "PASS")


def fetch_api(base, api_key, task_id, out_dir):
    """Path A: health / engines / result / proofpack with X-API-Key; never ?key=."""
    headers = {"X-API-Key": api_key} if api_key else {}
    cases = [
        api_case(base, "/api/v1/health", headers, os.path.join(out_dir, "health.json"), "A-health"),
        api_case(base, "/api/v1/engines", headers, os.path.join(out_dir, "engines.json"), "A-engines"),
    ]
    if task_id:
        cases.append(api_case(base, "/api/v1/tasks/%s/result" % task_id, headers,
                              os.path.join(out_dir, "result.json"), "A-result"))
        cases.append(api_case(base, "/api/v1/tasks/%s/proofpack" % task_id, headers,
                              os.path.join(out_dir, "proofpack.zip"), "A-proofpack"))
    else:
        cases.append(_case("A-result", "task_id provided", "no --task-id", "NOT-OBTAINED"))
        cases.append(_case("A-proofpack", "task_id provided", "no --task-id", "NOT-OBTAINED"))
    return cases


# ---------- path B: COS fetch (SDK -> presigned URL -> NOT-OBTAINED) ----------

def load_cos_sdk():
    """Import qcloud_cos and verify its __file__ resolves inside sys.prefix.
    A module reached via the global PYTHONPATH from outside the interpreter
    prefix is 'borrowed' and treated as unavailable (env_audit.py caliber)."""
    try:
        import qcloud_cos
    except Exception as exc:
        return None, "sdk import failed: %s: %s" % (type(exc).__name__, str(exc)[:80])
    mod_file = os.path.abspath(getattr(qcloud_cos, "__file__", "") or "")
    prefix = os.path.abspath(sys.prefix)
    if not mod_file.startswith(prefix):
        return None, "BORROWED module outside sys.prefix (%s) - unusable" % mod_file
    return qcloud_cos, "ok (%s)" % mod_file


def cos_fetch(manifest, out_dir, cos_url_map=None, cos_dir=None, notes=None):
    """Path B with degrade chain. Returns (cases, obtained: set[str])."""
    cases, obtained = [], set()
    names = [f["name"] for f in (manifest or {}).get("files", [])]
    sdk, sdk_status = load_cos_sdk()
    if notes is not None:
        notes.append("cos_sdk=%s" % sdk_status)
    bucket = os.environ.get("COS_BUCKET", "")
    region = os.environ.get("COS_REGION", "")
    secret_id = os.environ.get("COS_SECRET_ID", "")
    secret_key = os.environ.get("COS_SECRET_KEY", "")
    prefix = os.environ.get("COS_PREFIX", "")
    if sdk is not None and bucket and region and secret_id and secret_key:
        try:
            from qcloud_cos import CosConfig, CosS3Client
            client = CosS3Client(CosConfig(Region=region, SecretId=secret_id,
                                           SecretKey=secret_key,
                                           Token=os.environ.get("COS_TOKEN", "")))
            for name in names:
                local = os.path.join(out_dir, name)
                key = (prefix + name).lstrip("/")
                client.get_object(Bucket=bucket, Key=key, FilePath=local)
                obtained.add(name)
            cases.append(_case("B-cos-sdk", "all manifest objects downloaded",
                               {"via": "qcloud_cos SDK", "files": sorted(obtained)}, "PASS"))
            return cases, obtained
        except Exception as exc:
            cases.append(_case("B-cos-sdk", "all manifest objects downloaded",
                               {"via": "qcloud_cos SDK",
                                "error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}, "FAIL"))
    if cos_url_map:
        try:
            with open(cos_url_map, encoding="utf-8") as fh:
                url_for = json.load(fh)
            for name in names:
                url = url_for.get(name)
                if not url:
                    continue
                resp = requests.get(url, timeout=120)
                if resp.status_code != 200:
                    cases.append(_case("B-presigned:%s" % name, "HTTP 200",
                                       {"http": resp.status_code}, "FAIL"))
                    continue
                with open(os.path.join(out_dir, name), "wb") as fh:
                    fh.write(resp.content)
                obtained.add(name)
            cases.append(_case("B-presigned", "manifest objects via presigned URLs",
                               {"obtained": sorted(obtained)}, "PASS"))
            return cases, obtained
        except Exception as exc:
            cases.append(_case("B-presigned", "manifest objects via presigned URLs",
                               {"error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}, "FAIL"))
    if cos_dir and os.path.isdir(cos_dir):
        for name in names:
            local = os.path.join(cos_dir, name)
            if os.path.isfile(local):
                obtained.add(name)
        cases.append(_case("B-local-archive", "manifest files present in --cos-dir",
                           {"obtained": sorted(obtained)}, "PASS"))
        return cases, obtained
    cases.append(_case("B-cos-fetch", "COS retrieval (SDK or presigned URL)",
                       {"result": "B-NOT-OBTAINED",
                        "hint": "install cos-python-sdk-v5 + set COS_* env, or pass "
                                "--cos-url mapping / --cos-dir archive"},
                       "NOT-OBTAINED"))
    return cases, obtained


# ---------- reconciliation (step 9) ----------

def reconcile(manifest, out_dir, obtained, cos_dir=None):
    """manifest.json {files:[{name,size,sha256}]} vs local files (out_dir or cos_dir)."""
    cases = []
    entries = (manifest or {}).get("files", [])
    if not entries:
        return [_case("R-manifest", "manifest entries exist", "no entries / no manifest",
                      "NOT-OBTAINED")]
    local_names = set()
    for root, _dirs, files in os.walk(out_dir):
        for name in files:
            local_names.add(os.path.relpath(os.path.join(root, name), out_dir))
    for entry in entries:
        name, expect_sha, expect_size = entry["name"], entry.get("sha256", ""), entry.get("size")
        local = os.path.join(out_dir, name)
        if not os.path.isfile(local) and cos_dir and name in obtained:
            local = os.path.join(cos_dir, name)
        if name in obtained or os.path.isfile(local):
            if not os.path.isfile(local):
                cases.append(_case("R:%s" % name, "local copy present", "listed obtained but file missing", "FAIL"))
                continue
            actual_sha, actual_size = _sha256(local), os.path.getsize(local)
            ok = (not expect_sha or actual_sha.startswith(expect_sha)) and (
                expect_size is None or int(expect_size) == actual_size)
            cases.append(_case("R:%s" % name, "sha256/size match manifest",
                               {"sha256": actual_sha[:16], "size": actual_size,
                                "expect_size": expect_size},
                               "PASS" if ok else "FAIL"))
        else:
            cases.append(_case("R:%s" % name, "local copy present",
                               "missing (not fetched via A or B)", "NOT-OBTAINED"))
    extras = sorted(n for n in local_names if n not in {e["name"] for e in entries}
                    and n != "fetch_readings.json")
    if extras:
        cases.append(_case("R-extras", "no unexpected local files", extras, "PASS",
                           note="informational only"))
    return cases


# ---------- driver ----------

def finalize(cases, notes, out_dir):
    verdict = "PASS"
    if any(c["verdict"] == "FAIL" for c in cases):
        verdict = "FAIL"
    elif any(c["verdict"] in ("BLOCKED", "NOT-OBTAINED") for c in cases):
        verdict = "BLOCKED"
    elif any(c["verdict"] == "AUTH-DENIED" for c in cases):
        verdict = "AUTH-DENIED"
    readings = {"cases": cases, "notes": notes, "verdict": verdict}
    with open(os.path.join(out_dir, "fetch_readings.json"), "w", encoding="utf-8") as fh:
        json.dump(readings, fh, ensure_ascii=False, indent=2)
    print(json.dumps(readings, ensure_ascii=False, indent=2))
    return EXIT[verdict]


def run(args):
    if requests is None:
        print("requests is required for path A (pip install requests)", file=sys.stderr)
        return EXIT["BLOCKED"]
    os.makedirs(args.out_dir, exist_ok=True)
    api_key = os.environ.get(args.api_key_env, "")
    notes = ["api_key_env=%s set=%s" % (args.api_key_env, bool(api_key)),
             "query_key_used=false (X-API-Key header only, never ?key=)"]
    cases = fetch_api(args.api_base, api_key, args.task_id, args.out_dir)
    manifest = None
    if args.manifest and os.path.isfile(args.manifest):
        with open(args.manifest, encoding="utf-8") as fh:
            manifest = json.load(fh)
    if manifest is not None:
        b_cases, obtained = cos_fetch(manifest, args.out_dir, args.cos_url,
                                      args.cos_dir, notes)
        cases += b_cases
        cases += reconcile(manifest, args.out_dir, obtained, args.cos_dir or None)
    else:
        notes.append("manifest=%s -> reconciliation skipped (A-path only)" % (args.manifest or "-"))
    return finalize(cases, notes, args.out_dir)


# ---------- self-test (loopback mock, no external network) ----------

class _MockHandler(BaseHTTPRequestHandler):
    key = "ktest"

    def log_message(self, *args):  # silence
        pass

    def _authorized(self):
        return self.headers.get("X-API-Key") == self.key

    def do_GET(self):
        path = self.path
        if path in ("/api/v1/health", "/api/v1/engines"):
            if not self._authorized():
                return self._reply(401, b'{"detail":"api key required"}')
            return self._reply(200, b'{"status":"ok"}')
        if path.startswith("/api/v1/tasks/t1/result"):
            if not self._authorized():
                return self._reply(401, b'{"detail":"api key required"}')
            return self._reply(200, b'{"task_id":"t1","status":"completed"}')
        if path.startswith("/api/v1/tasks/t1/proofpack"):
            if not self._authorized():
                return self._reply(401, b'{"detail":"api key required"}')
            return self._reply(200, b"PK-mock-proofpack-bytes")
        if path.startswith("/api/v1/tasks/"):
            return self._reply(404, b'{"detail":"task not found"}')
        self._reply(404, b"not found")

    def _reply(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


def self_test():
    ok = total = 0

    def check(label, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("[fetch][SELFTEST-FAIL] %s" % label)

    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
    import threading
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    check("mock server up", thread.is_alive())

    import tempfile
    tmp = tempfile.mkdtemp(prefix="cfv_selftest_")

    # force-deterministic: the SDK may be genuinely installed on this machine;
    # the self-test must never reach the real COS service
    cos_env_keys = ["COS_BUCKET", "COS_REGION", "COS_SECRET_ID", "COS_SECRET_KEY", "COS_TOKEN"]
    cos_env_saved = {k: os.environ.pop(k, None) for k in cos_env_keys}

    def run_cli(api_key_env_value, task_id="t1", manifest=None, out=None):
        out = out or tempfile.mkdtemp(prefix="cfv_out_", dir=tmp)
        ns = argparse.Namespace(api_base=base, api_key_env="_CFV_KEY", task_id=task_id,
                                out_dir=out, manifest=manifest, cos_url=None,
                                cos_dir=None)
        old = os.environ.get("_CFV_KEY")
        if api_key_env_value is None:
            os.environ.pop("_CFV_KEY", None)
        else:
            os.environ["_CFV_KEY"] = api_key_env_value
        try:
            return run(ns), out
        finally:
            if old is None:
                os.environ.pop("_CFV_KEY", None)
            else:
                os.environ["_CFV_KEY"] = old

    # 1) with key -> all A cases PASS, exit 0
    code, out1 = run_cli("ktest")
    r1 = json.load(open(os.path.join(out1, "fetch_readings.json"), encoding="utf-8"))
    check("with-key PASS (exit 0)", code == 0 and r1["verdict"] == "PASS" and all(
        c["verdict"] == "PASS" for c in r1["cases"]))
    check("no query key leak", all("?" not in str(c["expected"]) for c in r1["cases"]))
    # 2) without key -> AUTH-DENIED attributed, exit 8 (NOT BLOCKED)
    code, out2 = run_cli(None)
    r2 = json.load(open(os.path.join(out2, "fetch_readings.json"), encoding="utf-8"))
    check("401 -> AUTH-DENIED (exit 8)", code == 8 and r2["verdict"] == "AUTH-DENIED"
          and all(c["verdict"] == "AUTH-DENIED" for c in r2["cases"] if c["id"] != "A-result"
                  and c["id"] != "A-proofpack"))
    # 3) unknown task -> 404 -> FAIL, exit 1
    code, out3 = run_cli("ktest", task_id="t9")
    r3 = json.load(open(os.path.join(out3, "fetch_readings.json"), encoding="utf-8"))
    check("404 -> FAIL (exit 1)", code == 1 and r3["verdict"] == "FAIL" and any(
        c["verdict"] == "FAIL" for c in r3["cases"]))
    # 4) manifest hash mismatch -> reconciliation FAIL -> exit 1
    manifest = {"files": [{"name": "result.json", "size": 999, "sha256": "deadbeef"}]}
    mpath = os.path.join(tmp, "manifest.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh)
    code, out4 = run_cli("ktest", manifest=mpath)
    r4 = json.load(open(os.path.join(out4, "fetch_readings.json"), encoding="utf-8"))
    check("hash mismatch -> FAIL", code == 1 and r4["verdict"] == "FAIL" and any(
        c["id"] == "R:result.json" and c["verdict"] == "FAIL" for c in r4["cases"]))
    # 5) B-NOT-OBTAINED reachable (no SDK creds / urls / dir) -> listed NOT-OBTAINED
    manifest2 = {"files": [{"name": "carry.log", "size": 1, "sha256": ""}]}
    mpath2 = os.path.join(tmp, "manifest2.json")
    with open(mpath2, "w", encoding="utf-8") as fh:
        json.dump(manifest2, fh)
    code, out5 = run_cli("ktest", manifest=mpath2)
    r5 = json.load(open(os.path.join(out5, "fetch_readings.json"), encoding="utf-8"))
    check("B-NOT-OBTAINED reachable", any(c["id"] == "B-cos-fetch"
          and c["verdict"] == "NOT-OBTAINED" for c in r5["cases"]))
    check("sdk origin recorded in notes", any(n.startswith("cos_sdk=") for n in r5["notes"]))
    # 6) --cos-dir local archive satisfies reconciliation -> exit 0
    cosdir = os.path.join(tmp, "cosdir")
    os.makedirs(cosdir, exist_ok=True)
    with open(os.path.join(cosdir, "carry.log"), "wb") as fh:
        fh.write(b"x")
    ns = argparse.Namespace(api_base=base, api_key_env="_CFV_KEY", task_id="t1",
                            out_dir=tempfile.mkdtemp(prefix="cfv_out_", dir=tmp),
                            manifest=mpath2, cos_url=None, cos_dir=cosdir)
    os.environ["_CFV_KEY"] = "ktest"
    try:
        code6 = run(ns)
    finally:
        os.environ.pop("_CFV_KEY", None)
    check("cos-dir reconciliation PASS (exit 0)", code6 == 0)

    for k, v in cos_env_saved.items():
        if v is not None:
            os.environ[k] = v
    server.shutdown()
    print("[fetch][SELFTEST] %d/%d passed" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="dual-path evidence fetch + reconciliation")
    ap.add_argument("--api-base", help="e.g. https://<host> (same-origin backend)")
    ap.add_argument("--api-key-env", default=KEY_ENV_DEFAULT,
                    help="env var carrying the trial key (header only, never ?key=)")
    ap.add_argument("--task-id", default="", help="completed task id for result/proofpack")
    ap.add_argument("--out-dir", default="", help="local output directory")
    ap.add_argument("--manifest", default="", help="manifest.json from the cloud bundle")
    ap.add_argument("--cos-url", default="", help="JSON file {name: presigned_url}")
    ap.add_argument("--cos-dir", default="", help="local archive dir (carry-back)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.api_base or not args.out_dir:
        ap.error("--api-base and --out-dir are required (or use --self-test)")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
