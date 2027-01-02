#!/usr/bin/env python3
"""cos_put_verify.py -- COS upload with a cloud-side ETag-vs-MD5 check (design v4 section 3.1 / 7.2).

The cloud-side COS key is PutObject-only (smoke S8: download fails, delete ->
AccessDenied), so "upload then read back" is impossible on the host. The
producer therefore proves the upload with the PutObject response itself: for
a single-part PUT the ETag is the content MD5 (Tencent COS docs, ETag of
simple uploads), compared here against the local MD5. The consumer still
verifies every member by sha256 against manifest.json (W7 29/29 flow).
Read-back is NOT attempted.

Path 1 (SDK): qcloud_cos (ships with coscmd in the venv) through
   cloud_fetch_verify.load_cos_sdk() (same sys.prefix rule against borrowed
   modules). Credentials: COS_BUCKET / COS_REGION / COS_SECRET_ID /
   COS_SECRET_KEY / COS_TOKEN env, else coscmd's own config file (~/.cos.conf
   or --cos-conf; [common] bucket / region / secret_id / secret_key / token /
   appid / endpoint). An SDK error (AccessDenied ...) is recorded as failed --
   NOT retried through coscmd (same credentials, same outcome).
Path 2 (fallback, only when the SDK module or its credentials are unavailable):
   ``coscmd upload <local> <key>`` with coscmd's own config -> uploaded but
   status=unverified-etag (sha256/size recorded, no ETag to compare).
Neither available, or no --prefix -> B-NOT-OBTAINED (never faked, never PASS).

Outputs (same dir, written by --out / --note):
  upload_verify.json  {status, via, prefix, files:[{file, cos_key, size, sha256_local, md5_local,
                      etag, match, status, error}], generated_at, elapsed_seconds}
  cos_upload.txt      legacy key=value note kept for existing readers:
                      status=ok|unverified-etag|upload-failed|B-NOT-OBTAINED, object=<key> per file,
                      reason=<...> when not ok.
Secrets never reach either file or stdout; the SDK logger is held at WARNING.

Exit: 0 all uploaded (ok or unverified-etag), 1 any failed / ETag mismatch,
7 B-NOT-OBTAINED, 2 config. --self-test: mock SDK client + stub coscmd on
PATH (cos_put_verify_selftest.py), no network.
"""
from __future__ import annotations

import argparse
import configparser
import datetime as _dt
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time

from cloud_fetch_verify import load_cos_sdk

STATUS_OK = "ok"
STATUS_UNVERIFIED = "unverified-etag"
STATUS_FAILED = "upload-failed"
STATUS_NOT_OBTAINED = "B-NOT-OBTAINED"
EXIT = {STATUS_OK: 0, STATUS_UNVERIFIED: 0, STATUS_FAILED: 1, STATUS_NOT_OBTAINED: 7}
SCRUB_HEX = re.compile(r"\b[0-9a-fA-F]{32,64}\b")
SCRUB_AKID = re.compile(r"\bAKID[A-Za-z0-9]{10,}\b")


def scrub(text):
    """Mask key-like tokens in anything copied from a tool's output."""
    return SCRUB_AKID.sub("<redacted>", SCRUB_HEX.sub("<redacted-hex>", str(text)))


def file_digests(path, chunk=1 << 20):
    md5, sha = hashlib.md5(), hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            md5.update(block)
            sha.update(block)
            size += len(block)
    return size, md5.hexdigest(), sha.hexdigest()


def load_cos_conf(conf_path=""):
    """coscmd config [common] -> {bucket, region, secret_id, secret_key, token, endpoint}; None if unreadable."""
    path = conf_path or os.path.expanduser("~/.cos.conf")
    if not os.path.isfile(path):
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error:
        return None
    if not parser.has_section("common"):
        return None
    sec = {k: (v or "").strip().strip('"').strip("'") for k, v in parser.items("common")}
    out = {k: sec.get(k, "") for k in ("bucket", "region", "secret_id", "secret_key", "token", "endpoint")}
    appid = sec.get("appid", "")
    if appid and out["bucket"] and not re.search(r"-\d+$", out["bucket"]):
        out["bucket"] += "-" + appid
    return out


def resolve_cos_conf(conf_path="", env=None):
    """env (COS_*) first, then the coscmd config file; empty string when absent."""
    env = os.environ if env is None else env
    conf = load_cos_conf(conf_path) or {}

    def pick(key, env_name):
        return env.get(env_name, "") or conf.get(key, "")

    return {"bucket": pick("bucket", "COS_BUCKET"), "region": pick("region", "COS_REGION"),
            "secret_id": pick("secret_id", "COS_SECRET_ID"),
            "secret_key": pick("secret_key", "COS_SECRET_KEY"),
            "token": pick("token", "COS_TOKEN"), "endpoint": conf.get("endpoint", "")}


def sdk_credentials_complete(cfg):
    return bool(cfg["bucket"] and cfg["region"] and cfg["secret_id"] and cfg["secret_key"])


def sdk_put(local, key, cfg, sdk=None):
    """PutObject via qcloud_cos. Returns (etag | None, error | None, unavailable: bool).

    unavailable=True means "fall back to coscmd" (no module / no credentials);
    any other error is a real failure and is returned as-is."""
    if sdk is None:
        sdk, status = load_cos_sdk()
        if sdk is None:
            return None, "sdk unavailable: %s" % status, True
    if not sdk_credentials_complete(cfg):
        return None, "sdk credentials incomplete (bucket/region/secret_id/secret_key)", True
    logging.getLogger("qcloud_cos").setLevel(logging.WARNING)
    try:
        client = sdk.CosS3Client(sdk.CosConfig(Region=cfg["region"], SecretId=cfg["secret_id"],
                                               SecretKey=cfg["secret_key"], Token=cfg["token"] or None,
                                               Endpoint=cfg["endpoint"] or None, Scheme="https"))
        with open(local, "rb") as fh:
            resp = client.put_object(Bucket=cfg["bucket"], Body=fh, Key=key)
        return (resp or {}).get("ETag"), None, False
    except Exception as exc:
        return None, "sdk error: %s: %s" % (type(exc).__name__, scrub(str(exc))[:200]), False


def coscmd_put(local, key, conf_path=""):
    """Fallback upload through the coscmd CLI (its own config). Returns (ok, error)."""
    exe = shutil.which("coscmd")
    if not exe:
        return False, "coscmd not on PATH"
    cmd = [exe] + (["-c", conf_path] if conf_path else []) + ["upload", local, key]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=900, errors="replace")
    except Exception as exc:
        return False, "coscmd %s: %s" % (type(exc).__name__, str(exc)[:120])
    if p.returncode != 0:
        return False, "coscmd rc=%d: %s" % (p.returncode, scrub((p.stderr or p.stdout).strip())[-200:])
    return True, None


def upload_file(local, key, cfg, conf_path="", sdk=None):
    """One file through SDK -> coscmd. Never raises for an expected condition."""
    rec = {"file": os.path.basename(local), "cos_key": key, "status": "not-obtained",
           "size": None, "sha256_local": None, "md5_local": None, "etag": None, "match": None, "error": None}
    if not os.path.isfile(local):
        rec.update(status="failed", error="local file missing")
        return rec, "sdk"
    rec["size"], rec["md5_local"], rec["sha256_local"] = file_digests(local)
    etag, err, unavailable = sdk_put(local, key, cfg, sdk)
    if err is None:
        etag_clean = (etag or "").strip('"').lower()
        rec["etag"] = etag_clean or None
        if "-" in etag_clean:
            rec.update(status="unverified-etag", error="multipart ETag (md5-N) is not a content MD5")
        else:
            rec["match"] = etag_clean == rec["md5_local"]
            rec["status"] = "verified" if rec["match"] else "etag-mismatch"
        return rec, "qcloud_cos SDK"
    if unavailable:
        if not shutil.which("coscmd"):
            rec.update(status="not-obtained", error="no upload tool: %s; coscmd not on PATH" % err)
            return rec, "none"
        ok, cerr = coscmd_put(local, key, conf_path)
        rec.update(status="unverified-etag" if ok else "failed", error=cerr)
        if ok:
            rec["error"] = "via coscmd (no ETag surfaced): %s" % err
        return rec, "coscmd"
    rec.update(status="failed", error=err)
    return rec, "qcloud_cos SDK"


def aggregate(records):
    """Overall status from per-file statuses (worst wins)."""
    states = {r["status"] for r in records}
    if not records or states == {"not-obtained"}:
        return STATUS_NOT_OBTAINED
    if states & {"failed", "etag-mismatch"}:
        return STATUS_FAILED
    if "unverified-etag" in states:
        return STATUS_UNVERIFIED
    return STATUS_OK


def write_note(path, status, records, reason=""):
    lines = ["status=%s" % status]
    lines += ["object=%s" % r["cos_key"] for r in records if r["status"] in ("verified", "unverified-etag")]
    if status != STATUS_OK:
        lines.append("reason=%s" % (reason or ", ".join(
            "%s: %s" % (r["file"], r["error"]) for r in records if r["error"]) or status))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def run(args, sdk=None):
    t0 = time.time()
    files = [os.path.abspath(f) for f in args.files]
    for f in files:
        if not os.path.isfile(f):
            print("file not found: %s" % f, file=sys.stderr)
            return 2
    if not args.prefix:
        print("--prefix (or COS_PREFIX) is required: evidence must land under the authorized prefix",
              file=sys.stderr)
        return 2
    cfg = resolve_cos_conf(args.cos_conf)
    prefix = args.prefix.strip("/")
    records, vias = [], []
    for local in files:
        rec, via = upload_file(local, "%s/%s" % (prefix, os.path.basename(local)), cfg, args.cos_conf, sdk)
        records.append(rec)
        vias.append(via)
    status = aggregate(records)
    report = {"status": status, "via": sorted(set(vias)), "prefix": prefix, "files": records,
              "sdk_credentials_present": sdk_credentials_complete(cfg),
              "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
              "elapsed_seconds": round(time.time() - t0, 1),
              "note": "ETag = content MD5 only for single-part PUT; consumer still verifies members by sha256 "
                      "against manifest.json (no read-back from the host, smoke S8)"}
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    if args.note:
        write_note(args.note, status, records)
    print(json.dumps({k: report[k] for k in ("status", "via", "elapsed_seconds")}
                     | {"files": [{"file": r["file"], "status": r["status"], "match": r["match"]} for r in records]}))
    return EXIT[status]


def main(argv=None):
    ap = argparse.ArgumentParser(description="COS PutObject with ETag-vs-MD5 verification (no read-back)")
    ap.add_argument("files", nargs="*", help="local files to upload (key = <prefix>/<basename>)")
    ap.add_argument("--prefix", default=os.environ.get("COS_PREFIX", ""),
                    help="COS key prefix (or COS_PREFIX env)")
    ap.add_argument("--out", default="", help="upload_verify.json path")
    ap.add_argument("--note", default="", help="legacy cos_upload.txt path")
    ap.add_argument("--cos-conf", default="", help="coscmd config file (default ~/.cos.conf)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        from cos_put_verify_selftest import self_test
        return self_test()
    if not args.files:
        ap.error("at least one file is required (or use --self-test)")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
