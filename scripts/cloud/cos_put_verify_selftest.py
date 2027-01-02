#!/usr/bin/env python3
"""cos_put_verify_selftest.py -- mock SDK client + stub coscmd; no network.

Split from cos_put_verify.py to keep that module inside the 500-line scripts
budget. The fake qcloud_cos module computes a real content MD5 for the ETag
(so the comparison path is exercised end to end); the stub ``coscmd`` records
its argv so the fallback is proven to upload the right key. Runs on Linux
(shell stub) and Windows (.cmd stub; shutil.which honours PATHEXT).

Hermetic from the host (2027-01-02, cloud R2 17/19): HOME / USERPROFILE point
at the scratch dir for the whole run, so an operator's ~/.cos.conf cannot fill
in the credentials that case 6 deliberately removes; the "no tool" PATH drops
every directory that ships a coscmd -- matched by the file, not by the
directory name, because the real CLI lives in <venv>/bin|Scripts.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import types

import cos_put_verify as cpv

SECRET_ID = "AKIDZ1a2b3c4d5e6f7g8h9"
SECRET_KEY = "SECRETKEYVALUE0123456789"


class FakeClient:
    calls = []
    mode = "ok"

    def __init__(self, cfg):
        self.cfg = cfg

    def put_object(self, Bucket, Body, Key):
        data = Body.read()
        FakeClient.calls.append((Bucket, Key, len(data)))
        md5 = hashlib.md5(data).hexdigest()
        if FakeClient.mode == "raise":
            raise RuntimeError("[403] AccessDenied: bucket policy")
        if FakeClient.mode == "mismatch":
            return {"ETag": '"%s"' % ("0" * 32)}
        if FakeClient.mode == "multipart":
            return {"ETag": '"%s-3"' % md5}
        return {"ETag": '"%s"' % md5}


FakeSDK = types.SimpleNamespace(CosConfig=lambda **kw: kw, CosS3Client=lambda cfg: FakeClient(cfg))
ENV = {"COS_BUCKET": "bucket-1250000000", "COS_REGION": "ap-test",
       "COS_SECRET_ID": SECRET_ID, "COS_SECRET_KEY": SECRET_KEY}


def _write_stub(bin_dir, log):
    os.makedirs(bin_dir, exist_ok=True)
    sh = os.path.join(bin_dir, "coscmd")
    with open(sh, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('#!/bin/sh\necho "$@" >> "%s"\nexit ${STUB_RC:-0}\n' % log.replace("\\", "/"))
    os.chmod(sh, os.stat(sh).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    with open(os.path.join(bin_dir, "coscmd.cmd"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('@echo off\r\necho %%*>> "%s"\r\nif defined STUB_RC (exit /b %%STUB_RC%%) else (exit /b 0)\r\n'
                 % log)


def _has_coscmd(path_dir):
    """True when a PATH directory ships a coscmd launcher (real CLI or stub); mirrors shutil.which."""
    names = ["coscmd"] + (["coscmd" + e for e in os.environ.get("PATHEXT", "").split(os.pathsep) if e]
                          if os.name == "nt" else [])
    return any(os.path.isfile(os.path.join(path_dir, n)) for n in names)


def path_without_coscmd(path):
    """PATH minus every directory that ships a coscmd. Matched by the file, not the directory name:
    the real CLI lives in <venv>/bin|Scripts, whose name does not contain "coscmd" (cloud R2 17/19)."""
    return os.pathsep.join(p for p in path.split(os.pathsep) if p and not _has_coscmd(p))


def self_test():
    ok = total = 0

    def check(label, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("[put][SELFTEST-FAIL] %s" % label)

    root = tempfile.mkdtemp(prefix="cput_selftest_")
    saved_env = {k: os.environ.pop(k, None) for k in list(ENV) + ["COS_TOKEN", "COS_PREFIX"]}
    saved_path, saved_loader = os.environ.get("PATH"), cpv.load_cos_sdk
    # Host isolation: resolve_cos_conf expands ~ against HOME / USERPROFILE, so the operator's
    # ~/.cos.conf must not be reachable while the self-test runs (restored in finally).
    saved_home = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
    os.environ["HOME"] = os.environ["USERPROFILE"] = root
    try:
        os.environ.update(ENV)
        bin_dir = os.path.join(root, "bin")
        stub_log = os.path.join(root, "coscmd.log")
        _write_stub(bin_dir, stub_log)
        with_stub = bin_dir + os.pathsep + (saved_path or "")
        without_stub = path_without_coscmd(saved_path or "")
        f1, f2 = os.path.join(root, "suite.tar.gz"), os.path.join(root, "ui_default_off.png")
        for path, body in ((f1, b"tar-bytes-" * 1000), (f2, b"png-bytes")):
            with open(path, "wb") as fh:
                fh.write(body)
        md5_1 = hashlib.md5(b"tar-bytes-" * 1000).hexdigest()

        def go(files=(f1, f2), prefix="p063/w7", sdk=FakeSDK, loader=saved_loader, path=with_stub,
              name="v", env=None, stub_rc=None):
            out_dir = os.path.join(root, name)
            os.makedirs(out_dir, exist_ok=True)
            ns = argparse.Namespace(files=list(files), prefix=prefix, out=os.path.join(out_dir, "upload_verify.json"),
                                    note=os.path.join(out_dir, "cos_upload.txt"), cos_conf="")
            cpv.load_cos_sdk = loader
            os.environ["PATH"] = path
            for k, v in (env or {}).items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            os.environ.pop("STUB_RC", None)
            if stub_rc is not None:
                os.environ["STUB_RC"] = str(stub_rc)
            if os.path.exists(stub_log):
                os.remove(stub_log)
            FakeClient.calls.clear()
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    rc = cpv.run(ns, sdk=sdk) if sdk is not None else cpv.run(ns)
            finally:
                os.environ.update(ENV)
                os.environ["PATH"] = with_stub
            rep = json.load(open(ns.out, encoding="utf-8")) if os.path.isfile(ns.out) else {}
            note = open(ns.note, encoding="utf-8").read() if os.path.isfile(ns.note) else ""
            stub_calls = open(stub_log, encoding="utf-8").read().splitlines() if os.path.exists(stub_log) else []
            return rc, rep, note, stub_calls, buf.getvalue()

        no_sdk = lambda: (None, "sdk import failed: ImportError")  # noqa: E731

        # 1) SDK path: ETag == MD5 -> ok, coscmd never touched, secrets absent
        rc, rep, note, calls, stdout = go()
        check("SDK ok -> exit 0, status ok, via SDK, both verified",
              rc == 0 and rep["status"] == "ok" and rep["via"] == ["qcloud_cos SDK"]
              and [f["status"] for f in rep["files"]] == ["verified", "verified"]
              and all(f["match"] is True for f in rep["files"]))
        check("SDK ok: cos_key = <prefix>/<basename>, md5_local == content md5, size recorded",
              rep["files"][0]["cos_key"] == "p063/w7/suite.tar.gz"
              and rep["files"][0]["md5_local"] == md5_1 and rep["files"][0]["size"] == 10000
              and rep["files"][0]["etag"] == md5_1)
        check("SDK ok: coscmd fallback NOT used", calls == [])
        check("legacy note: status=ok + one object= line per file",
              note.splitlines() == ["status=ok", "object=p063/w7/suite.tar.gz", "object=p063/w7/ui_default_off.png"])
        blob = json.dumps(rep) + note + stdout
        check("secrets never in outputs/stdout", SECRET_ID not in blob and SECRET_KEY not in blob
              and "1250000000" not in blob)
        # 2) ETag mismatch -> upload-failed (exit 1)
        FakeClient.mode = "mismatch"
        rc, rep, note, calls, _ = go(name="mismatch")
        check("ETag mismatch -> exit 1, upload-failed, etag-mismatch, coscmd NOT used",
              rc == 1 and rep["status"] == "upload-failed" and rep["files"][0]["status"] == "etag-mismatch"
              and rep["files"][0]["match"] is False and calls == [] and note.startswith("status=upload-failed")
              and "reason=" in note)
        # 3) SDK error (AccessDenied) -> failed, not retried through coscmd
        FakeClient.mode = "raise"
        rc, rep, note, calls, _ = go(name="raise")
        check("SDK AccessDenied -> exit 1, failed with scrubbed error, no coscmd retry",
              rc == 1 and rep["files"][0]["status"] == "failed" and "AccessDenied" in rep["files"][0]["error"]
              and calls == [])
        # 4) multipart-style ETag is not comparable -> unverified, not mismatch
        FakeClient.mode = "multipart"
        rc, rep, _, _, _ = go(name="multipart")
        check("multipart ETag -> unverified-etag (exit 0), match=None",
              rc == 0 and rep["status"] == "unverified-etag" and rep["files"][0]["match"] is None)
        FakeClient.mode = "ok"
        # 5) SDK module unavailable -> coscmd fallback with the right key
        rc, rep, note, calls, _ = go(sdk=None, loader=no_sdk, name="fallback")
        check("SDK unavailable -> coscmd fallback: exit 0, unverified-etag, upload <local> <prefix>/<name>",
              rc == 0 and rep["status"] == "unverified-etag" and rep["via"] == ["coscmd"]
              and len(calls) == 2 and calls[0] == "upload %s p063/w7/suite.tar.gz" % f1
              and note.startswith("status=unverified-etag") and "reason=" in note)
        # 6) SDK present but credentials incomplete -> fallback too
        rc, rep, _, calls, _ = go(env={"COS_SECRET_KEY": None}, name="nocreds")
        check("SDK credentials incomplete -> coscmd fallback", rc == 0 and rep["via"] == ["coscmd"] and len(calls) == 2
              and rep["sdk_credentials_present"] is False)
        # 7) neither SDK nor coscmd -> B-NOT-OBTAINED (exit 7)
        rc, rep, note, _, _ = go(sdk=None, loader=no_sdk, path=without_stub, name="notool")
        check("no SDK + no coscmd -> exit 7, B-NOT-OBTAINED, reason line",
              rc == 7 and rep["status"] == "B-NOT-OBTAINED" and note.startswith("status=B-NOT-OBTAINED")
              and "reason=" in note)
        # 8) coscmd itself fails -> upload-failed (exit 1), stderr scrubbed
        rc, rep, note, calls, _ = go(sdk=None, loader=no_sdk, stub_rc=5, name="cmdfail")
        check("coscmd rc=5 -> exit 1, upload-failed, error carries rc",
              rc == 1 and rep["status"] == "upload-failed" and "coscmd rc=5" in rep["files"][0]["error"])
        # 9) config errors: no prefix / missing file -> exit 2, nothing uploaded
        rc, rep, _, calls, _ = go(prefix="", sdk=None, loader=no_sdk, name="noprefix")
        check("no prefix -> exit 2 (config), no upload", rc == 2 and rep == {} and calls == [])
        rc, rep, _, calls, _ = go(files=(os.path.join(root, "nope.bin"),), name="missing")
        check("missing local file -> exit 2 (config), no upload", rc == 2 and rep == {} and calls == [])
        # 10) mixed: one verified + one coscmd -> unverified-etag overall
        rc, rep, _, _, _ = go(name="mixed", loader=lambda: (FakeSDK, "ok"))
        check("aggregate precedence sanity", cpv.aggregate([
            {"status": "verified"}, {"status": "unverified-etag"}]) == "unverified-etag"
            and cpv.aggregate([{"status": "verified"}]) == "ok"
            and cpv.aggregate([{"status": "verified"}, {"status": "etag-mismatch"}]) == "upload-failed"
            and cpv.aggregate([{"status": "not-obtained"}]) == "B-NOT-OBTAINED"
            and cpv.aggregate([]) == "B-NOT-OBTAINED")
        # 11) coscmd config parsing: [common] with/without appid, env wins over file
        conf = os.path.join(root, "cos.conf")
        with open(conf, "w", encoding="utf-8") as fh:
            fh.write("[common]\nsecret_id = %s\nsecret_key = %s\nbucket = configure-bucket\nappid = 1250000000\n"
                     "region = ap-chengdu\ntoken = tok-1\n" % (SECRET_ID, SECRET_KEY))
        parsed = cpv.load_cos_conf(conf)
        check("load_cos_conf: appid joined to bucket, token/region read",
              parsed["bucket"] == "configure-bucket-1250000000" and parsed["token"] == "tok-1"
              and parsed["region"] == "ap-chengdu")
        merged = cpv.resolve_cos_conf(conf, env={"COS_BUCKET": "env-bucket-1"})
        check("resolve_cos_conf: env overrides file, file fills the rest",
              merged["bucket"] == "env-bucket-1" and merged["secret_id"] == SECRET_ID
              and merged["region"] == "ap-chengdu")
        check("load_cos_conf: missing file -> None", cpv.load_cos_conf(os.path.join(root, "none.conf")) is None)
        check("scrub: hex + AKID masked", "<redacted-hex>" in cpv.scrub(md5_1) and "<redacted>" in cpv.scrub(SECRET_ID))
    finally:
        cpv.load_cos_sdk = saved_loader
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if saved_path is not None:
            os.environ["PATH"] = saved_path
        for k, v in saved_home.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(root, ignore_errors=True)
    print("[put][SELFTEST] %d/%d passed" % (ok, total))
    return 0 if ok == total else 1


if __name__ == "__main__":
    raise SystemExit(self_test())
