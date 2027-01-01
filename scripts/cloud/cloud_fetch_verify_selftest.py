#!/usr/bin/env python3
"""cloud_fetch_verify_selftest.py -- loopback self-test for cloud_fetch_verify.

Split out of cloud_fetch_verify.py to keep that module inside the 500-line
scripts budget. No external network: a 127.0.0.1 mock answers A-path endpoints
(200 / 401 / 404 / 500), serves presigned objects and a real .tar.gz bundle,
and records every request path so the "never ?key=" claim is asserted against
what the server actually saw.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cloud_fetch_verify import api_case, run


class _MockHandler(BaseHTTPRequestHandler):
    key = "ktest"
    seen = []
    objects = {}

    def log_message(self, *args):  # silence
        pass

    def _authorized(self):
        return self.headers.get("X-API-Key") == self.key

    def _reply(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        _MockHandler.seen.append(self.path)
        path = self.path
        if "?" in path:
            return self._reply(400, b'{"detail":"query string not allowed"}')
        if path in ("/api/v1/health", "/api/v1/engines"):
            if not self._authorized():
                return self._reply(401, b'{"detail":"api key required"}')
            return self._reply(200, b'{"status":"ok"}')
        if path == "/api/v1/boom":
            if not self._authorized():
                return self._reply(401, b'{"detail":"api key required"}')
            return self._reply(500, b'{"detail":"internal error"}')
        if path.startswith("/api/v1/tasks/t1/result"):
            if not self._authorized():
                return self._reply(401, b'{"detail":"api key required"}')
            return self._reply(200, b'{"task_id":"t1","status":"completed"}')
        if path.startswith("/api/v1/tasks/t1/proofpack"):
            if not self._authorized():
                return self._reply(401, b'{"detail":"api key required"}')
            return self._reply(200, b"PK-mock-proofpack-bytes", "application/octet-stream")
        if path in _MockHandler.objects:
            return self._reply(200, _MockHandler.objects[path], "application/octet-stream")
        if path.startswith("/api/v1/tasks/"):
            return self._reply(404, b'{"detail":"task not found"}')
        self._reply(404, b'{"detail":"not found"}')


def _bundle_bytes(entries):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in entries.items():
            info = tarfile.TarInfo("./" + name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _manifest_for(entries):
    return {"files": [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()}
                      for n, d in entries.items()]}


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
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    check("mock server up", thread.is_alive())

    tmp = tempfile.mkdtemp(prefix="cfv_selftest_")

    # force-deterministic: the SDK may be genuinely installed on this machine;
    # the self-test must never reach the real COS service
    cos_env_keys = ["COS_BUCKET", "COS_REGION", "COS_SECRET_ID", "COS_SECRET_KEY",
                    "COS_TOKEN", "COS_PREFIX"]
    cos_env_saved = {k: os.environ.pop(k, None) for k in cos_env_keys}

    def run_cli(api_key_env_value, task_id="t1", manifest=None, out=None,
                cos_url=None, cos_dir=None, cos_archive=None, cos_bundle_key=""):
        out = out or tempfile.mkdtemp(prefix="cfv_out_", dir=tmp)
        ns = argparse.Namespace(api_base=base, api_key_env="_CFV_KEY", task_id=task_id,
                                out_dir=out, manifest=manifest, cos_url=cos_url,
                                cos_dir=cos_dir, cos_archive=cos_archive,
                                cos_bundle_key=cos_bundle_key)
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

    def write_manifest(name, manifest):
        path = os.path.join(tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)
        return path

    # 1) with key -> all A cases PASS, exit 0
    code, out1 = run_cli("ktest")
    r1 = json.load(open(os.path.join(out1, "fetch_readings.json"), encoding="utf-8"))
    check("with-key PASS (exit 0)", code == 0 and r1["verdict"] == "PASS" and all(
        c["verdict"] == "PASS" for c in r1["cases"]))
    check("no query string reached the server (never ?key=)",
          _MockHandler.seen and all("?" not in p for p in _MockHandler.seen))
    # 2) without key -> AUTH-DENIED attributed, exit 8 (NOT BLOCKED)
    code, out2 = run_cli(None)
    r2 = json.load(open(os.path.join(out2, "fetch_readings.json"), encoding="utf-8"))
    check("401 -> AUTH-DENIED (exit 8)", code == 8 and r2["verdict"] == "AUTH-DENIED"
          and all(c["verdict"] == "AUTH-DENIED" for c in r2["cases"]))
    # 3) unknown task -> 404 -> FAIL, exit 1
    code, out3 = run_cli("ktest", task_id="t9")
    r3 = json.load(open(os.path.join(out3, "fetch_readings.json"), encoding="utf-8"))
    check("404 -> FAIL (exit 1)", code == 1 and r3["verdict"] == "FAIL" and any(
        c["verdict"] == "FAIL" for c in r3["cases"]))
    # 4) manifest hash mismatch -> reconciliation FAIL -> exit 1
    mpath = write_manifest("manifest_bad.json",
                           {"files": [{"name": "result.json", "size": 999, "sha256": "deadbeef"}]})
    code, out4 = run_cli("ktest", manifest=mpath)
    r4 = json.load(open(os.path.join(out4, "fetch_readings.json"), encoding="utf-8"))
    check("hash mismatch -> FAIL", code == 1 and r4["verdict"] == "FAIL" and any(
        c["id"] == "R:result.json" and c["verdict"] == "FAIL" for c in r4["cases"]))
    # 5) B-NOT-OBTAINED reachable (no SDK creds / urls / archive) -> listed NOT-OBTAINED
    manifest2 = {"files": [{"name": "carry.log", "size": 1, "sha256": ""}]}
    mpath2 = write_manifest("manifest2.json", manifest2)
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
    code6, _ = run_cli("ktest", manifest=mpath2, cos_dir=cosdir)
    check("cos-dir reconciliation PASS (exit 0)", code6 == 0)

    # --- P1-4: 401 is not masked by a missing COS bundle; 5xx is a FAIL ---
    nested = {"S0/fixture1_run1/result.json": b"nested-bytes"}
    mpath3 = write_manifest("manifest3.json", _manifest_for(nested))
    code7, out7 = run_cli(None, manifest=mpath3)
    r7 = json.load(open(os.path.join(out7, "fetch_readings.json"), encoding="utf-8"))
    check("401 + manifest -> AUTH-DENIED (exit 8, not BLOCKED)",
          code7 == 8 and r7["verdict"] == "AUTH-DENIED")
    boom = api_case(base, "/api/v1/boom", {"X-API-Key": "ktest"}, None, "A-boom")
    check("500 -> FAIL (server error, not transport block)", boom["verdict"] == "FAIL")

    # --- P1-6 / fetch robustness: nested presigned per-file + dirs created ---
    _MockHandler.objects["/obj/S0/fixture1_run1/result.json"] = nested["S0/fixture1_run1/result.json"]
    upath = os.path.join(tmp, "urls_nested.json")
    with open(upath, "w", encoding="utf-8") as fh:
        json.dump({"S0/fixture1_run1/result.json": base + "/obj/S0/fixture1_run1/result.json"}, fh)
    code8, out8 = run_cli("ktest", manifest=mpath3, cos_url=upath)
    r8 = json.load(open(os.path.join(out8, "fetch_readings.json"), encoding="utf-8"))
    check("nested presigned per-file: dirs created + reconcile PASS (exit 0)",
          code8 == 0 and os.path.isfile(os.path.join(out8, "S0", "fixture1_run1", "result.json"))
          and r8["verdict"] == "PASS")

    # --- P1-6: suite tarball bundle (local archive and presigned .tar.gz entry) ---
    bundle = _bundle_bytes(nested)
    bundle_path = os.path.join(tmp, "suite_bundle.tar.gz")
    with open(bundle_path, "wb") as fh:
        fh.write(bundle)
    code9, out9 = run_cli("ktest", manifest=mpath3, cos_archive=bundle_path)
    r9 = json.load(open(os.path.join(out9, "fetch_readings.json"), encoding="utf-8"))
    check("tarball bundle (--cos-archive) -> reconcile PASS (exit 0)",
          code9 == 0 and r9["verdict"] == "PASS" and os.path.isfile(
              os.path.join(out9, "S0", "fixture1_run1", "result.json")))
    _MockHandler.objects["/obj/suite_bundle.tar.gz"] = bundle
    bpath = os.path.join(tmp, "urls_bundle.json")
    with open(bpath, "w", encoding="utf-8") as fh:
        json.dump({"suite_bundle.tar.gz": base + "/obj/suite_bundle.tar.gz"}, fh)
    code10, out10 = run_cli("ktest", manifest=mpath3, cos_url=bpath)
    r10 = json.load(open(os.path.join(out10, "fetch_readings.json"), encoding="utf-8"))
    check("tarball bundle via presigned .tar.gz entry -> PASS (exit 0)",
          code10 == 0 and r10["verdict"] == "PASS")

    # --- P1-6: a link that obtained nothing is NOT-OBTAINED, never a vacuous PASS ---
    zpath = os.path.join(tmp, "urls_nomatch.json")
    with open(zpath, "w", encoding="utf-8") as fh:
        json.dump({"unrelated.txt": base + "/api/v1/health"}, fh)
    code11, out11 = run_cli("ktest", manifest=mpath3, cos_url=zpath)
    r11 = json.load(open(os.path.join(out11, "fetch_readings.json"), encoding="utf-8"))
    b11 = [c for c in r11["cases"] if c["id"] == "B-presigned"]
    check("presigned with zero matching names -> NOT-OBTAINED (no vacuous PASS)",
          code11 == 7 and b11 and b11[0]["verdict"] == "NOT-OBTAINED")
    epath = os.path.join(tmp, "urls_missing_obj.json")
    with open(epath, "w", encoding="utf-8") as fh:
        json.dump({"S0/fixture1_run1/result.json": base + "/obj/missing.bin"}, fh)
    code12, out12 = run_cli("ktest", manifest=mpath3, cos_url=epath)
    r12 = json.load(open(os.path.join(out12, "fetch_readings.json"), encoding="utf-8"))
    b12 = [c for c in r12["cases"] if c["id"] == "B-presigned"]
    check("presigned object missing -> NOT-OBTAINED (transport, not FAIL)",
          code12 == 7 and b12 and b12[0]["verdict"] == "NOT-OBTAINED")

    # --- unsafe manifest path is rejected, not joined ---
    mpath4 = write_manifest("manifest_unsafe.json",
                            {"files": [{"name": "../escape.txt", "size": 1, "sha256": ""}]})
    code13, out13 = run_cli("ktest", manifest=mpath4)
    r13 = json.load(open(os.path.join(out13, "fetch_readings.json"), encoding="utf-8"))
    check("unsafe manifest path -> FAIL",
          code13 == 1 and any(c["id"].startswith("R:") and c["verdict"] == "FAIL"
                              for c in r13["cases"]))

    for k, v in cos_env_saved.items():
        if v is not None:
            os.environ[k] = v
    server.shutdown()
    print("[fetch][SELFTEST] %d/%d passed" % (ok, total))
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(self_test())
