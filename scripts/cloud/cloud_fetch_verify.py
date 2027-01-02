#!/usr/bin/env python3
"""cloud_fetch_verify.py -- local dual-path evidence fetch + reconciliation (T2 step 8).

Path A (API): GET /api/v1/health, /api/v1/engines, /api/v1/tasks/<id>/result,
/api/v1/tasks/<id>/proofpack with an ``X-API-Key`` request header (key read
from an environment variable only; ``?key=`` query form is NEVER used).
HTTP 401/403 is attributed as its own verdict AUTH-DENIED (exit 8) -- it must
not be mixed into BLOCKED, which would look like "service down" (user directive
2027-01-01); 404 and 5xx -> FAIL (server-side defect); other non-200 and
transport errors -> BLOCKED.

Path B (COS): the suite uploads ONE tarball (suite_*.tar.gz), so the supported
shapes are a bundle (``--cos-bundle-key`` / ``--cos-url`` entry ending in
.tar.gz / ``--cos-archive``/``--cos-dir`` pointing at the tarball or at a
manifest-shaped directory) and, for completeness, per-name objects. The
``qcloud_cos`` SDK is tried first -- AFTER import its ``__file__`` must resolve
inside ``sys.prefix`` (borrowed global-PYTHONPATH copy = unusable, env_audit
caliber). Transport/credential/permission errors degrade to NOT-OBTAINED,
never FAIL, and a link that obtained nothing is never reported as PASS.

Reconciliation (step 9): every ``manifest.json`` entry {name,size,sha256} is
resolved from Path B (SDK / presigned / bundle / dir): missing -> NOT-OBTAINED,
hash or size mismatch -> FAIL, unsafe or extra names -> reported. Path A files
are an independent live sample (flat names, fresh task) and are intentionally
NOT part of manifest reconciliation.

Pointer-first (design v4 section 7.1 / 10-B, 2027-01-02): ``--pointer-only`` narrows
Path B AND reconciliation to the pointer set (manifest / summary / plan / readings /
env.set / triage / upload_verify / shutdown / estimate / SUITE_DONE / ui readings /
pytest rc / markers + up to 3 png, ui_*.png first), so the default fetch is <1MB;
the full bundle stays available on demand without the flag. ``--api-base`` becomes
optional when an archive/dir is given (the A path is a live sample, not needed to
reconcile a bundle). ``--tarball-sha256 <hex>`` pins the expected sha256 of the suite
tarball (producer side): mismatch -> FAIL before any extraction; the observed tarball
sha256 + size are always recorded in notes.

Exit codes: PASS=0 FAIL=1 BLOCKED=7 AUTH-DENIED=8. Precedence:
FAIL > AUTH-DENIED > BLOCKED/NOT-OBTAINED > PASS. Readings: fetch_readings.json.

Self-test (loopback http.server, no external network):
    python scripts/cloud/cloud_fetch_verify.py --self-test
(delegates to cloud_fetch_verify_selftest.py to stay inside the 500-line budget)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tarfile

try:
    import requests
except ImportError:  # pragma: no cover - requests is expected on this machine
    requests = None

EXIT = {"PASS": 0, "FAIL": 1, "BLOCKED": 7, "AUTH-DENIED": 8}
KEY_ENV_DEFAULT = "DOCUVISION_TRIAL_API_KEY"
POINTER_NAMES = frozenset((
    "manifest.json", "summary.txt", "plan.tsv", "readings.json", "env.set", "triage.md", "triage.json",
    "upload_verify.json", "shutdown.json", "estimate.json", "SUITE_DONE", "ui_g5_readings.json",
    "ui_stdout.txt", "pytest_rc.txt", "skip_note.txt", "DELEGATED", "cos_upload.txt"))
POINTER_MAX_PNG = 3


def pointer_subset(names):
    """Pointer set (by basename) + at most POINTER_MAX_PNG screenshots. ui_*.png (the ones
    triage / the evidence index reference) outrank bulk pngs so the cap keeps them."""
    names = sorted(n for n in names if n)
    pngs = sorted((n for n in names if n.lower().endswith(".png")),
                  key=lambda n: (0 if n.rsplit("/", 1)[-1].startswith("ui_") else 1, n))[:POINTER_MAX_PNG]
    return {n for n in names if n.rsplit("/", 1)[-1] in POINTER_NAMES} | set(pngs)


def _case(cid, expected, actual, verdict, note=None):
    case = {"id": cid, "expected": expected, "actual": actual, "verdict": verdict}
    return case if not note else {**case, "note": note}


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_rel(name):
    """Normalize a manifest/tar name to a POSIX relative path; None if unsafe."""
    if not name or not isinstance(name, str):
        return None
    norm = name.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm or norm.startswith("/") or ":" in norm.split("/")[0]:
        return None
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return None
    return "/".join(parts) or None


def _local_path(root, rel):
    return os.path.join(root, *rel.split("/"))


def _extract_bundle(tar_path, dest, want):
    """Extract only manifest-named files from a .tar.gz suite bundle."""
    got = set()
    with tarfile.open(tar_path, "r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            rel = _safe_rel(member.name)
            if rel is None or rel not in want:
                continue
            src = tf.extractfile(member)
            if src is None:
                continue
            target = _local_path(dest, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with src, open(target, "wb") as fh:
                fh.write(src.read())
            got.add(rel)
    return got


def _tarball_case(path, expected, notes):
    """Record tarball sha256/size in notes; with a pinned --tarball-sha256 return a PASS/FAIL case."""
    sha, size = _sha256(path), os.path.getsize(path)
    notes.append("tarball_sha256=%s tarball_size=%d" % (sha, size))
    if not expected:
        return None
    ok = sha == expected.strip().lower()
    return _case("B-tarball-sha256", "sha256 == --tarball-sha256", {"sha256": sha[:16], "size": size},
                 "PASS" if ok else "FAIL", note="producer-side pin (upload_verify.json sha256_local / cos_upload.txt)")


# ---------- path A: API fetch ----------

def api_case(base, endpoint, headers, out_path, case_id):
    """GET one API endpoint.
    401/403 -> AUTH-DENIED; 404/5xx -> FAIL; other non-200 / transport -> BLOCKED."""
    url = base.rstrip("/") + endpoint
    try:
        resp = requests.get(url, headers=headers, timeout=60)
        status, body = resp.status_code, resp.content
    except Exception as exc:  # connection refused / DNS / timeout
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}, "BLOCKED")
    if status in (401, 403):
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"http": status, "hint": "missing/wrong X-API-Key - check %s; "
                      "this is an auth problem, NOT a service outage" % KEY_ENV_DEFAULT},
                     "AUTH-DENIED")
    if status == 404:
        return _case(case_id, "HTTP 200 from %s" % endpoint, {"http": 404}, "FAIL")
    if status >= 500:
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"http": status, "body": body[:160].decode("utf-8", "replace"),
                      "hint": "server error (service defect), not a transport block"}, "FAIL")
    if status != 200:
        return _case(case_id, "HTTP 200 from %s" % endpoint,
                     {"http": status, "body": body[:160].decode("utf-8", "replace")}, "BLOCKED")
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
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


# ---------- path B: COS fetch (SDK -> presigned -> bundle/dir -> NOT-OBTAINED) ----------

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
    try:
        inside = os.path.commonpath([mod_file, prefix]) == prefix
    except ValueError:  # different drives on Windows
        inside = False
    if not inside:
        return None, "BORROWED module outside sys.prefix (%s) - unusable" % mod_file
    return qcloud_cos, "ok (%s)" % mod_file


def _b_case(cid, obtained, want, via, error=""):
    """A B-link that obtained nothing (or only part) is NOT-OBTAINED, never PASS."""
    missing = sorted(want - obtained)
    if want and not missing:
        return _case(cid, "all manifest objects obtained",
                     {"via": via, "obtained": len(want)}, "PASS")
    actual = {"via": via, "missing": missing}
    if error:
        actual["error"] = error[:160]
    return _case(cid, "all manifest objects obtained", actual, "NOT-OBTAINED")


def _download_url(url, timeout=120):
    resp = requests.get(url, timeout=timeout)
    return resp.status_code, resp.content


def cos_fetch(manifest, out_dir, cos_url_map=None, archive=None, notes=None, bundle_key="",
              want=None, tar_sha=""):
    """Path B degrade chain, additive. Returns (cases, obtained: set[str]).

    ``want`` narrows the fetch to a name set (pointer-first); default = every manifest name.
    ``tar_sha`` = pinned sha256 of the suite tarball (checked wherever the tarball lands)."""
    cases, obtained = [], set()
    if want is None:
        want = {n for n in (_safe_rel(f.get("name", ""))
                            for f in (manifest or {}).get("files", [])) if n}
    sdk, sdk_status = load_cos_sdk()
    if notes is not None:
        notes.append("cos_sdk=%s" % sdk_status)
        notes.append("cos_bundle_key=%s" % (bundle_key or "-"))
    bucket = os.environ.get("COS_BUCKET", "")
    region = os.environ.get("COS_REGION", "")
    secret_id = os.environ.get("COS_SECRET_ID", "")
    secret_key = os.environ.get("COS_SECRET_KEY", "")
    prefix = os.environ.get("COS_PREFIX", "")
    if sdk is not None and bucket and region and secret_id and secret_key:
        err = ""
        try:
            from qcloud_cos import CosConfig, CosS3Client
            client = CosS3Client(CosConfig(Region=region, SecretId=secret_id, SecretKey=secret_key,
                                           Token=os.environ.get("COS_TOKEN", "")))
            if bundle_key:
                tmp = os.path.join(out_dir, "_bundle.tar.gz")
                client.get_object(Bucket=bucket, Key=bundle_key.lstrip("/"), FilePath=tmp)
                tc = _tarball_case(tmp, tar_sha, notes)
                if tc:
                    cases.append(tc)
                obtained |= _extract_bundle(tmp, out_dir, want)
                os.remove(tmp)
            else:
                for name in sorted(want):
                    local = _local_path(out_dir, name)
                    os.makedirs(os.path.dirname(local), exist_ok=True)
                    client.get_object(Bucket=bucket, Key=(prefix + name).lstrip("/"), FilePath=local)
                    obtained.add(name)
        except Exception as exc:
            err = "%s: %s" % (type(exc).__name__, str(exc)[:120])
        cases.append(_b_case("B-cos-sdk", obtained, want, "qcloud_cos SDK", err))
        if want and obtained >= want:
            return cases, obtained
    if cos_url_map:
        errs = []
        try:
            with open(cos_url_map, encoding="utf-8") as fh:
                url_for = json.load(fh)
        except Exception as exc:
            url_for = {}
            errs.append("url map unreadable: %s" % type(exc).__name__)
        bundles = [(k, v) for k, v in url_for.items()
                   if str(k).lower().endswith((".tar.gz", ".tgz"))]
        per = {}
        for k, v in url_for.items():
            rel = _safe_rel(k)
            if rel and rel in want:
                per[rel] = v
        for name, url in sorted(per.items()):
            try:
                status, content = _download_url(url)
                if status != 200:
                    errs.append("%s: http %s" % (name, status))
                    continue
                local = _local_path(out_dir, name)
                os.makedirs(os.path.dirname(local), exist_ok=True)
                with open(local, "wb") as fh:
                    fh.write(content)
                obtained.add(name)
            except Exception as exc:
                errs.append("%s: %s" % (name, type(exc).__name__))
        for _key, url in bundles:
            try:
                status, content = _download_url(url)
                if status != 200:
                    errs.append("bundle: http %s" % status)
                    continue
                tmp = os.path.join(out_dir, "_bundle.tar.gz")
                with open(tmp, "wb") as fh:
                    fh.write(content)
                tc = _tarball_case(tmp, tar_sha, notes)
                if tc:
                    cases.append(tc)
                obtained |= _extract_bundle(tmp, out_dir, want)
                os.remove(tmp)
            except Exception as exc:
                errs.append("bundle: %s" % type(exc).__name__)
        cases.append(_b_case("B-presigned", obtained, want, "presigned URLs", "; ".join(errs)))
        if want and obtained >= want:
            return cases, obtained
    if archive:
        if os.path.isdir(archive):
            for name in sorted(want):
                if os.path.isfile(_local_path(archive, name)):
                    obtained.add(name)
            cases.append(_b_case("B-cos-dir", obtained, want, "local dir archive"))
        elif os.path.isfile(archive) and str(archive).lower().endswith((".tar.gz", ".tgz")):
            err = ""
            tc = _tarball_case(archive, tar_sha, notes)
            if tc:
                cases.append(tc)
            try:
                obtained |= _extract_bundle(archive, out_dir, want)
            except Exception as exc:
                err = "%s: %s" % (type(exc).__name__, str(exc)[:120])
            cases.append(_b_case("B-cos-archive", obtained, want, "local tarball bundle", err))
        else:
            cases.append(_case("B-cos-archive", "readable archive (dir or .tar.gz)",
                               "not found / unsupported: %s" % archive, "NOT-OBTAINED"))
        if want and obtained >= want:
            return cases, obtained
    if not cases:
        cases.append(_case("B-cos-fetch", "COS retrieval (bundle or per-file)",
                           {"result": "B-NOT-OBTAINED",
                            "hint": "cos-python-sdk-v5 + COS_* env with --cos-bundle-key "
                                    "<suite_*.tar.gz>, or --cos-url map with a .tar.gz entry, "
                                    "or --cos-archive / --cos-dir"},
                           "NOT-OBTAINED"))
    return cases, obtained


# ---------- reconciliation (step 9) ----------

def reconcile(manifest, out_dir, obtained, cos_dir=None, want=None):
    """manifest.json {files:[{name,size,sha256}]} vs B-fetched local files.
    Path A files are an independent live sample and not manifest-shaped, so
    they land in extras (informational), never in the per-entry reconciliation.
    ``want`` (pointer-first) skips non-pointer entries with one informational case."""
    cases = []
    entries = (manifest or {}).get("files", [])
    if not entries:
        return [_case("R-manifest", "manifest entries exist", "no entries / no manifest",
                      "NOT-OBTAINED")]
    local_names = set()
    for root, _dirs, files in os.walk(out_dir):
        for fn in files:
            local_names.add(os.path.relpath(os.path.join(root, fn), out_dir).replace(os.sep, "/"))
    manifest_names = set()
    skipped = []
    for entry in entries:
        raw = entry.get("name", "")
        name = _safe_rel(raw)
        if name is None:
            cases.append(_case("R:%s" % raw, "safe relative manifest path",
                               "unsafe / empty path", "FAIL"))
            continue
        manifest_names.add(name)
        if want is not None and name not in want:
            skipped.append(name)
            continue
        expect_sha, expect_size = entry.get("sha256", ""), entry.get("size")
        local = _local_path(out_dir, name)
        if not os.path.isfile(local) and cos_dir and os.path.isdir(cos_dir):
            cand = _local_path(cos_dir, name)
            if os.path.isfile(cand):
                local = cand
        if os.path.isfile(local):
            actual_sha, actual_size = _sha256(local), os.path.getsize(local)
            ok = (not expect_sha or actual_sha.startswith(expect_sha)) and (
                expect_size is None or int(expect_size) == actual_size)
            cases.append(_case("R:%s" % name, "sha256/size match manifest",
                               {"sha256": actual_sha[:16], "size": actual_size,
                                "expect_size": expect_size},
                               "PASS" if ok else "FAIL"))
        elif name in obtained:
            cases.append(_case("R:%s" % name, "local copy present",
                               "listed obtained but file missing", "FAIL"))
        else:
            cases.append(_case("R:%s" % name, "local copy present",
                               "missing (not fetched via B)", "NOT-OBTAINED"))
    extras = sorted(n for n in local_names if n not in manifest_names
                    and n != "fetch_readings.json")
    if extras:
        cases.append(_case("R-extras", "no unexpected local files", extras, "PASS",
                           note="informational only"))
    if skipped:
        cases.append(_case("R-pointer-only", "non-pointer manifest entries not requested",
                           {"skipped": len(skipped), "sample": skipped[:5]}, "PASS",
                           note="informational only (pointer-first fetch)"))
    return cases


# ---------- driver ----------

def finalize(cases, notes, out_dir):
    """Precedence FAIL > AUTH-DENIED > BLOCKED/NOT-OBTAINED > PASS: a 401 must
    not be masked by a missing COS bundle (or vice versa)."""
    verdict = "PASS"
    if any(c["verdict"] == "FAIL" for c in cases):
        verdict = "FAIL"
    elif any(c["verdict"] == "AUTH-DENIED" for c in cases):
        verdict = "AUTH-DENIED"
    elif any(c["verdict"] in ("BLOCKED", "NOT-OBTAINED") for c in cases):
        verdict = "BLOCKED"
    readings = {"cases": cases, "notes": notes, "verdict": verdict}
    with open(os.path.join(out_dir, "fetch_readings.json"), "w", encoding="utf-8") as fh:
        json.dump(readings, fh, ensure_ascii=False, indent=2)
    print(json.dumps(readings, ensure_ascii=False, indent=2))
    return EXIT[verdict]


def run(args):
    pointer_only = bool(getattr(args, "pointer_only", False))
    tar_sha = getattr(args, "tarball_sha256", "") or ""
    if requests is None and args.api_base:
        print("requests is required for path A (pip install requests)", file=sys.stderr)
        return EXIT["BLOCKED"]
    os.makedirs(args.out_dir, exist_ok=True)
    api_key = os.environ.get(args.api_key_env, "")
    notes = ["api_key_env=%s set=%s" % (args.api_key_env, bool(api_key)),
             "query_key_used=false (X-API-Key header only, never ?key=)"]
    if args.api_base:
        cases = fetch_api(args.api_base, api_key, args.task_id, args.out_dir)
    else:
        cases = [_case("A-path", "live API sample (--api-base)",
                       "not requested: bundle reconciliation only", "SKIPPED-T0")]
        notes.append("api_base=- -> A path skipped (pointer-first / offline reconciliation)")
    if pointer_only:
        notes.append("pointer_only=true: non-pointer manifest entries are neither fetched nor reconciled")
    if tar_sha:
        notes.append("tarball_sha256_pinned=%s" % tar_sha.strip().lower()[:16])
    manifest = None
    if args.manifest and os.path.isfile(args.manifest):
        with open(args.manifest, encoding="utf-8") as fh:
            manifest = json.load(fh)
    if manifest is not None:
        names = (_safe_rel(f.get("name", "")) for f in manifest.get("files", []))
        want = pointer_subset(names) if pointer_only else None
        archive = getattr(args, "cos_archive", "") or args.cos_dir or ""
        b_cases, obtained = cos_fetch(manifest, args.out_dir, args.cos_url, archive, notes,
                                      getattr(args, "cos_bundle_key", "") or "", want=want, tar_sha=tar_sha)
        cases += b_cases + reconcile(manifest, args.out_dir, obtained, args.cos_dir or None, want=want)
    else:
        notes.append("manifest=%s -> reconciliation skipped (A-path only)" % (args.manifest or "-"))
    return finalize(cases, notes, args.out_dir)


def main(argv=None):
    ap = argparse.ArgumentParser(description="dual-path evidence fetch + reconciliation")
    ap.add_argument("--api-base", help="e.g. https://<host>; optional with --cos-archive/--cos-dir (A path then SKIPPED-T0)")
    ap.add_argument("--api-key-env", default=KEY_ENV_DEFAULT,
                    help="env var carrying the trial key (header only, never ?key=)")
    ap.add_argument("--task-id", default="", help="completed task id for result/proofpack")
    ap.add_argument("--out-dir", default="", help="local output directory")
    ap.add_argument("--manifest", default="", help="manifest.json from the cloud bundle")
    ap.add_argument("--cos-url", default="", help="JSON file {name: presigned_url}; a key "
                    "ending in .tar.gz is treated as the suite bundle")
    ap.add_argument("--cos-dir", default="", help="local archive dir OR .tar.gz bundle")
    ap.add_argument("--cos-archive", default="", help="local .tar.gz bundle (suite tarball)")
    ap.add_argument("--cos-bundle-key", default="", help="COS object key of the suite tarball "
                    "(e.g. 'suite_*.tar.gz'); used with the SDK")
    ap.add_argument("--pointer-only", action="store_true",
                    help="fetch/reconcile only the pointer set (+ up to %d png); full bundle on demand" % POINTER_MAX_PNG)
    ap.add_argument("--tarball-sha256", default="",
                    help="expected sha256 of the suite tarball (producer side); mismatch = FAIL")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        from cloud_fetch_verify_selftest import self_test
        return self_test()
    if not args.out_dir:
        ap.error("--out-dir is required (or use --self-test)")
    if not args.api_base and not (args.cos_archive or args.cos_dir):
        ap.error("--api-base is required unless --cos-archive or --cos-dir is given")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
