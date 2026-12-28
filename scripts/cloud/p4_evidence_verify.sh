#!/usr/bin/env bash
# =============================================================================
# p4_evidence_verify.sh - P-KIE-P4 (W1/W2/W3) Cloud-side one-shot evidence
#
# Source of truth:
#   runs/kie-presentation/pack-p4-wiring-v1.md (git-hash-object 11f47738102b11f5...)
#   runs/kie-presentation/steps/p4-execution-trace-agente-2026-12-25.md (§5 command list;
#     errata re-pushed @ c9f51659: auth is X-API-Key per backend/app/core/trial_auth.py;
#     this script implements the corrected form)
# Skeleton: scripts/cloud/cloud_r003_r004_verify.sh (self-contained probe / verdict / tar)
# Discipline: scripts/cloud/README.md + kernel testing.md / constraints.md
#
# Usage (Cloud Studio GPU / Linux, backend already started, from scripts/cloud/):
#   bash p4_evidence_verify.sh                       # 契约单测 + proofpack live（需后端）
#   RUN_SHEETS=1 GOOGLE_CRED=/path/sa.json GOOGLE_SHEET_ID=<id> bash p4_evidence_verify.sh
#                                                    # 追加 W3 Sheets 真写入（幂等两跑）
#   RUN_KIE_SHEETS=1 GOOGLE_CRED=/path/sa.json GOOGLE_SHEET_ID=<id> bash p4_evidence_verify.sh
#                                                    # 追加 P-061 KIE 行腿：invoice + receipt 真链推送 x2，
#                                                    # 回读 KIE_<DocType>（AC1-AC4/AC8）+ 回传两份完整 result.json
#   RUN_SHEETS_409=1 bash p4_evidence_verify.sh      # 未配置 409 腿（后端须无凭据重启）
#   MAKE_PERTURBED=1 bash p4_evidence_verify.sh      # 生成合成 perturbed 收据 PNG（UI-EN-04 手工用）
#   RUN_PROOFPACK=0 bash p4_evidence_verify.sh       # 只跑契约单测（无需 GPU/后端）
#   bash p4_evidence_verify.sh --self-test           # 本机判定逻辑 mock 自测（无 GPU/依赖）
#   EXPECTED_HEAD=f0f882b STRICT_HEAD=1 bash p4_evidence_verify.sh   # 正式轮次钉版
#
# Hard boundaries (no forced-pass):
#   - UI trial 截图（弹层/toast/高亮 8 张）无法自动化：脚本只生成手工核对清单，不伪装 PASS。
#   - Sheets 未配置 409 腿需要后端在无凭据状态下重启：同一后端无法两态切换，未跑 = UNRUN。
#   - UI-EN-04 的 flagged 分支需要守恒不成立的输入：脚本只生成 synthetic 收据（标注 synthetic），
#     是否被 OCR/KIE 判为 flagged 由真实链路决定，脚本不裁决。
#   - 凭据/key 只经环境变量；不进日志、不进 manifest、不进响应留存（cred_leak 布尔核验）。
#   - 脚本只落盘 + 打包 + 回传清单，不 push（git push / bus 红线）。
#
# Artifacts in OUT_DIR (carry-back payload, packed into p4_artifacts_<HEAD>_<ts>.tar.gz):
#   p4_env.txt / p4_rc.tsv / p4_summary.txt / p4_verdict_draft.md / p4_return_manifest.md
#   p4_contract.txt（RUN_CONTRACT=1）/ p4_probe.py / p4_*.log
#   p4_result_<sample>.json / p4_proofpack.zip / p4_proofpack_headers.txt
#   p4_proofpack_check.txt / p4_manifest.json / p4_report.html（RUN_PROOFPACK=1）
#   p4_result_mapping.json / p4_sheets_push1.json / p4_sheets_push2.json / p4_sheets_check.txt（RUN_SHEETS=1）
#   p4_sheets_409.txt（RUN_SHEETS_409=1）/ p4_perturbed_receipt.png + readme（MAKE_PERTURBED=1）
#   p4_kie_sheets_check.txt / p4_kie_sheets_push{1,2}_{invoice,receipt}.json /
#   p4_result_kie_{invoice,receipt}.json（RUN_KIE_SHEETS=1，P-061：完整 result.json = 本地回放夹具真源）
#   p4_ui_manual_checklist.md（始终生成：UI trial 手工核对清单）
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-p4}"
VENV_DIR="${VENV_DIR-$HOME/docuvision_env}"   # set VENV_DIR= to skip activation
REPO_DIR="${REPO_DIR:-}"
OUT_DIR="${OUT_DIR:-}"                        # empty = $REPO_DIR/test_data/local/p4_cloud
BRANCH="${BRANCH:-}"
EXPECTED_HEAD="${EXPECTED_HEAD:-f0f882b}"     # P-KIE-P4 final head (PR #142); ancestor mode default
STRICT_HEAD="${STRICT_HEAD:-0}"
AUTO_FF="${AUTO_FF:-0}"
BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8000}"
API_KEY="${API_KEY:-${DOCUVISION_TRIAL_API_KEY:-}}"   # X-API-Key value; empty = open backend
RUN_CONTRACT="${RUN_CONTRACT:-1}"             # 1 = P4-related pytest (mock, no GPU needed)
RUN_PROOFPACK="${RUN_PROOFPACK:-1}"           # 1 = W2 live: analyze image -> download proofpack
RUN_SHEETS="${RUN_SHEETS:-0}"                 # 1 = W3 live: sheets-push x2 idempotent (needs cred)
RUN_SHEETS_409="${RUN_SHEETS_409:-0}"         # 1 = unconfigured 409 leg (backend WITHOUT credentials)
MAKE_PERTURBED="${MAKE_PERTURBED:-0}"         # 1 = synthetic perturbed receipt PNG (manual UI use)
GOOGLE_CRED="${GOOGLE_CRED:-}"                # Google SA JSON path (never logged / packed)
GOOGLE_SHEET_ID="${GOOGLE_SHEET_ID:-}"        # target spreadsheet id (passed in request body)
SAMPLE_IMAGE="${SAMPLE_IMAGE:-test_data/testfiles/receipts/receipt_sample_01.jpg}"
SAMPLE_DOC_TYPE="${SAMPLE_DOC_TYPE:-receipt}"
SAMPLE_MAPPING="${SAMPLE_MAPPING:-test_data/testfiles/invoices/invoice_line_items_sample.pdf}"
MAPPING_DOC_TYPE="${MAPPING_DOC_TYPE:-invoice}"
TABLE_TEMPLATE="${TABLE_TEMPLATE:-invoice_line_items}"
RUN_KIE_SHEETS="${RUN_KIE_SHEETS:-0}"         # 1 = P-061 live: KIE invoice+receipt -> KIE_<DocType> x2 (needs cred + GPU KIE)
KIE_INVOICE_SAMPLE="${KIE_INVOICE_SAMPLE:-test_data/testfiles/invoices/sample-invoice.png}"
KIE_RECEIPT_SAMPLE="${KIE_RECEIPT_SAMPLE:-test_data/testfiles/receipts/receipt_sample_01.jpg}"
WORKSHEET="${WORKSHEET:-}"                    # empty = MappedRows-p4-e2e-<ts> (isolated worksheet)
POLL_SEC="${POLL_SEC:-1800}"                  # analyze completion polling window (seconds)
POLL_INTERVAL="${POLL_INTERVAL:-5}"
CONTRACT_TESTS="${CONTRACT_TESTS:-tests/test_p4_export_endpoints.py tests/test_proof_pack_cli.py tests/test_batch_export_service.py tests/test_route_inventory.py tests/test_route_contract_freeze.py tests/test_openapi_snapshot_full.py}"

log() { echo "[p4] $*"; }
die() { echo "[p4][FATAL] $*" >&2; exit 2; }

# ---- Verdict: single bash-only source of truth (shared with --self-test) -----
# Args: rc_file missing proofpack_state sheets_state sheets409_state [kiesheets_state]
#   states: OK | UNRUN | FAIL
# Criteria fixed in advance:
#   EVIDENCE_READY = all steps rc==0 AND no required evidence missing
#     AND proofpack OK-or-UNRUN AND sheets OK-or-UNRUN AND sheets409 OK-or-UNRUN
#     AND kiesheets OK-or-UNRUN (P-061 leg; UNRUN when not enabled)
#   BLOCKED(7) = any rc!=0 / missing evidence / any enabled leg FAIL
judge_verdict() {
  local rc_file="$1" missing="$2" proofpack_state="$3" sheets_state="$4" sheets409_state="$5"
  local kiesheets_state="${6:-UNRUN}"
  local fails=0 reason="" verdict="EVIDENCE_READY" step side rc
  while IFS=$'\t' read -r step side rc; do
    [ -z "${step:-}" ] && continue
    if [ "${rc:-}" != "0" ]; then
      fails=$((fails + 1)); reason="${reason} ${step}/${side}=rc${rc}"
    fi
  done < "$rc_file"
  [ "$fails" -eq 0 ] || verdict="BLOCKED(7)"
  [ "$missing" -gt 0 ] && { verdict="BLOCKED(7)"; reason="${reason} MISSING_EVIDENCE(${missing})"; }
  [ "$proofpack_state" = "FAIL" ] && { verdict="BLOCKED(7)"; reason="${reason} PROOFPACK_FAIL"; }
  [ "$sheets_state" = "FAIL" ] && { verdict="BLOCKED(7)"; reason="${reason} SHEETS_FAIL"; }
  [ "$sheets409_state" = "FAIL" ] && { verdict="BLOCKED(7)"; reason="${reason} SHEETS409_FAIL"; }
  [ "$kiesheets_state" = "FAIL" ] && { verdict="BLOCKED(7)"; reason="${reason} KIESHEETS_FAIL"; }
  if [ -z "$reason" ]; then
    reason="contract green; proofpack=${proofpack_state} sheets=${sheets_state} sheets409=${sheets409_state} kiesheets=${kiesheets_state} (UNRUN = 环境/凭据未备，如实申报，非本脚本强行通过)"
  fi
  echo "VERDICT=${verdict}"
  echo "REASON=${reason# }"
}

# ---- --self-test --------------------------------------------------------------
SELF_TEST=0
for arg in "$@"; do
  case "$arg" in
    --self-test) SELF_TEST=1 ;;
    -h|--help) sed -n '2,49p' "$0"; exit 0 ;;
    *) die "unknown arg: $arg (only --self-test / --help)" ;;
  esac
done
if [ "$SELF_TEST" = "1" ]; then
  bash -n "$0" || die "bash -n failed"
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  ok=0; total=0
  assert_verdict() {
    total=$((total + 1))
    printf '%b' "$3" > "$TMP/rc.tsv"
    out="$(judge_verdict "$TMP/rc.tsv" "$4" "$5" "$6" "$7" "${8:-UNRUN}")"
    if printf '%s' "$out" | grep -qF "$1" && printf '%s' "$out" | grep -qF "$2"; then
      ok=$((ok + 1))
    else
      echo "[p4][SELFTEST-FAIL] expect VERDICT~$1 REASON~$2, got: $out" >&2
    fi
  }
  assert_verdict "EVIDENCE_READY" "proofpack=UNRUN" "" 0 UNRUN UNRUN UNRUN
  assert_verdict "EVIDENCE_READY" "sheets=OK" "" 0 OK OK UNRUN
  assert_verdict "EVIDENCE_READY" "sheets409=OK" "" 0 UNRUN UNRUN OK
  assert_verdict "EVIDENCE_READY" "kiesheets=OK" "" 0 UNRUN UNRUN UNRUN OK
  assert_verdict "BLOCKED(7)" "rc1" "proofpack\tstdout\t1\n" 0 UNRUN UNRUN UNRUN
  assert_verdict "BLOCKED(7)" "MISSING_EVIDENCE" "" 2 UNRUN UNRUN UNRUN
  assert_verdict "BLOCKED(7)" "SHEETS_FAIL" "" 0 UNRUN FAIL UNRUN
  assert_verdict "BLOCKED(7)" "PROOFPACK_FAIL" "" 0 FAIL UNRUN UNRUN
  assert_verdict "BLOCKED(7)" "SHEETS409_FAIL" "" 0 UNRUN UNRUN FAIL
  assert_verdict "BLOCKED(7)" "KIESHEETS_FAIL" "" 0 UNRUN UNRUN UNRUN FAIL
  echo "[p4][SELFTEST] ${ok}/${total} passed"
  [ "$ok" -eq "$total" ] || exit 1
  exit 0
fi

record() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$RC_FILE"; log "  $1/$2 rc=$3"; }

# ---- 0) venv -----------------------------------------------------------------
if [ -n "$VENV_DIR" ]; then
  [ -f "$VENV_DIR/bin/activate" ] || die "venv not found: $VENV_DIR/bin/activate (set VENV_DIR= to skip)"
  # shellcheck disable=SC1091
  source "$VENV_DIR/bin/activate"
  log "venv activated: $VENV_DIR"
fi
PY="$(command -v python3 || command -v python)" || die "python not found"
log "PY=$PY ($("$PY" -V 2>&1))"

# ---- 1) repo locate ----------------------------------------------------------
if [ -z "$REPO_DIR" ]; then
  d="$SCRIPT_DIR"
  while [ "$d" != "/" ]; do
    [ -f "$d/backend/app/main.py" ] && REPO_DIR="$d" && break
    d="$(dirname "$d")"
  done
fi
[ -n "$REPO_DIR" ] || die "repo not found; set REPO_DIR=/path/to/DocuVision"
[ -f "$REPO_DIR/backend/requirements.txt" ] || die "REPO_DIR does not look like DocuVision: $REPO_DIR"
log "REPO_DIR=$REPO_DIR"
[ -n "$OUT_DIR" ] || OUT_DIR="$REPO_DIR/test_data/local/p4_cloud"
mkdir -p "$OUT_DIR" || die "cannot create OUT_DIR=$OUT_DIR"
log "OUT_DIR=$OUT_DIR"
RC_FILE="$OUT_DIR/${PREFIX}_rc.tsv"; : > "$RC_FILE"
PROBE="$OUT_DIR/${PREFIX}_probe.py"

# ---- 2) version check (detached-HEAD safe, no auto-ff) ----------------------
cd "$REPO_DIR" || die "cannot cd $REPO_DIR"
CUR_BRANCH="$(git symbolic-ref -q --short HEAD 2>/dev/null || true)"
[ "$BRANCH" = "HEAD" ] && BRANCH=""
[ -n "$BRANCH" ] || BRANCH="$CUR_BRANCH"
RUN_REF="${CUR_BRANCH:-detached}"
if [ -n "$BRANCH" ]; then
  if git fetch origin "$BRANCH" 2>/dev/null; then
    log "synced origin/$BRANCH (refs only)"
  elif [ "$AUTO_FF" = "1" ]; then
    die "git fetch failed with AUTO_FF=1"
  else
    log "WARN: git fetch failed (offline / no remote branch); local checkout is the measured version"
  fi
else
  log "WARN: detached HEAD - skip fetch/ff"
fi
HEAD_NOW="$(git rev-parse --short HEAD)"
if [ -n "$EXPECTED_HEAD" ]; then
  git cat-file -e "${EXPECTED_HEAD}^{commit}" 2>/dev/null \
    || die "EXPECTED_HEAD=$EXPECTED_HEAD missing locally (shallow clone?). Fix: git fetch --unshallow origin main"
  if [ "$STRICT_HEAD" = "1" ]; then
    [ "$HEAD_NOW" = "$EXPECTED_HEAD" ] || die "version mismatch (strict): expected $EXPECTED_HEAD got $HEAD_NOW"
  elif git merge-base --is-ancestor "$EXPECTED_HEAD" HEAD; then
    log "version OK (ancestor): $EXPECTED_HEAD merged into $HEAD_NOW"
  else
    die "version mismatch: $EXPECTED_HEAD not ancestor of $HEAD_NOW
  diag: git merge-base $EXPECTED_HEAD HEAD ; git log --oneline $EXPECTED_HEAD..HEAD -5
  fix: git fetch --unshallow origin main && git checkout --detach $EXPECTED_HEAD
  Do NOT set EXPECTED_HEAD= to force-run (kernel: version mismatch = stop)"
  fi
else
  log "WARN: EXPECTED_HEAD not pinned - comparability at your own risk (formal round MUST pin)"
fi
log "HEAD=$HEAD_NOW ref=$RUN_REF"
[ -f "$REPO_DIR/$SAMPLE_IMAGE" ] || die "sample image missing: $REPO_DIR/$SAMPLE_IMAGE"
[ -f "$REPO_DIR/$SAMPLE_MAPPING" ] || die "mapping sample missing: $REPO_DIR/$SAMPLE_MAPPING"

# ---- 3) self-contained Python probe (artifact: reproducible) ----------------
cat > "$PROBE" <<'PYEOF'
#!/usr/bin/env python3
"""P-KIE-P4 Cloud probe. Self-contained; generated by p4_evidence_verify.sh.

Subcommands: env | proofpack | sheets | kiesheets | sheets409 | perturbed
(kiesheets = P-061 KIE rows: invoice + receipt real-chain push, AC1-AC4 + AC8 readings)
All output is ASCII text. Readings are evidence; verdict belongs to agentD / Ying.
Auth: X-API-Key header only (backend/app/core/trial_auth.py); Authorization/Bearer
is NOT accepted by this backend.
"""
import json
import os
import sys
import time
import uuid

CMD = sys.argv[1] if len(sys.argv) > 1 else ""
OUT = sys.argv[2] if len(sys.argv) > 2 else "."
REPO = sys.argv[3] if len(sys.argv) > 3 else "."

POLL_SEC = int(os.environ.get("P4_POLL_SEC", "1800"))
POLL_INTERVAL = int(os.environ.get("P4_POLL_INTERVAL", "5"))


def _w(name, lines):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write("\n".join(str(x) for x in lines) + "\n")


def _base():
    return os.environ.get("P4_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def _hdr(name, headers):
    for k, v in headers.items():
        if k.lower() == name.lower():
            return v
    return ""


def _req(url, method="GET", headers=None, data=None, timeout=60):
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers.items())
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers.items())
    except Exception as e:
        return -1, str(e).encode("utf-8", "replace"), {}


def _auth_headers(json_ct=False):
    h = {}
    key = os.environ.get("P4_API_KEY", "")
    if key:
        h["X-API-Key"] = key
    if json_ct:
        h["Content-Type"] = "application/json"
    return h


def _multipart(fields, file_field, file_path):
    body_boundary = "----p4probe%s" % uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                     % (body_boundary, k, v))
    parts.append('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\n'
                 'Content-Type: application/octet-stream\r\n\r\n'
                 % (body_boundary, file_field, os.path.basename(file_path)))
    with open(file_path, "rb") as f:
        raw = f.read()
    body = ("".join(parts)).encode("utf-8") + raw + ("\r\n--%s--\r\n" % body_boundary).encode("utf-8")
    return body, "multipart/form-data; boundary=%s" % body_boundary


def _backend_up(lines):
    status, _, _ = _req(_base() + "/health", timeout=10)
    lines.append("backend_health=%s" % status)
    return status == 200


def _analyze(sample_rel, fields, lines):
    """POST analyze + poll to completion. Returns (task_id, result_dict) or (None, None)."""
    path = os.path.join(REPO, sample_rel)
    body, ct = _multipart(fields, "file", path)
    status, raw, _ = _req(_base() + "/api/v1/analyze", method="POST",
                          headers=dict(_auth_headers(), **{"Content-Type": ct}),
                          data=body, timeout=120)
    lines.append("analyze_http=%s" % status)
    if status != 200:
        lines.append("analyze_body=%s" % raw.decode("utf-8", "replace")[:200])
        return None, None
    task_id = json.loads(raw.decode("utf-8", "replace")).get("task_id", "")
    lines.append("task_id=%s" % task_id)
    if not task_id:
        return None, None
    deadline = time.time() + POLL_SEC
    while time.time() < deadline:
        s, raw2, _ = _req(_base() + "/api/v1/tasks/%s" % task_id, headers=_auth_headers(), timeout=30)
        st = ""
        if s == 200:
            st = json.loads(raw2.decode("utf-8", "replace")).get("status", "")
        if st in ("succeeded", "completed"):
            break
        if st in ("failed", "cancelled"):
            lines.append("analyze_status=%s" % st)
            return task_id, None
        time.sleep(POLL_INTERVAL)
    else:
        lines.append("analyze_status=TIMEOUT after %ss" % POLL_SEC)
        return task_id, None
    lines.append("analyze_status=%s" % st)
    s, raw3, _ = _req(_base() + "/api/v1/tasks/%s/result" % task_id, headers=_auth_headers(), timeout=60)
    if s != 200:
        lines.append("result_http=%s" % s)
        return task_id, None
    result = json.loads(raw3.decode("utf-8", "replace"))
    return task_id, result


def _cred_scan(*bodies):
    blob = " ".join(bodies).lower()
    hits = [t for t in ("private_key", "private", "BEGIN PRIVATE", "client_secret") if t.lower() in blob]
    return hits


def cmd_env():
    import importlib.metadata as md
    lines = ["P-KIE-P4 Cloud env / version evidence", "python=%s" % sys.version.split()[0], ""]
    for n in ("gspread", "google-auth", "Pillow", "reportlab", "paddleocr", "paddlex", "paddlepaddle-gpu"):
        try:
            lines.append("%s=%s" % (n, md.version(n)))
        except Exception:
            lines.append("%s=MISSING" % n)
    try:
        import subprocess
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=20)
        lines.append("nvidia_smi=%s" % (r.stdout.strip() if r.returncode == 0 else "ERR"))
    except Exception as e:
        lines.append("nvidia_smi=ERR:%s" % str(e)[:80])
    _w("p4_env.txt", lines)
    print("ENV_DONE")
    return 0


def cmd_proofpack():
    """W2 live: analyze image sample -> GET proofpack -> contract assertions."""
    sample_rel = os.environ.get("P4_SAMPLE_IMAGE", "test_data/testfiles/receipts/receipt_sample_01.jpg")
    doc_type = os.environ.get("P4_SAMPLE_DOC_TYPE", "receipt")
    sample_path = os.path.join(REPO, sample_rel)
    ext = os.path.splitext(sample_path)[1].lower()
    lines = ["P-KIE-P4 W2 proofpack live evidence (image branch)", "sample=%s doc_type=%s" % (sample_rel, doc_type)]
    if not _backend_up(lines):
        lines.append("PROOFPACK=UNRUN (backend not reachable)")
        _w("p4_proofpack_check.txt", lines)
        print("PROOFPACK=UNRUN")
        return 0
    task_id, result = _analyze(sample_rel, {
        "enable_kie": "1", "enable_layout": "1", "enable_table": "1",
        "document_type": doc_type,
    }, lines)
    if result is None:
        lines.append("PROOFPACK=FAIL (analyze did not complete)")
        _w("p4_proofpack_check.txt", lines)
        print("PROOFPACK=FAIL")
        return 0
    if isinstance(result, dict):
        with open(os.path.join(OUT, "p4_result_%s.json" % os.path.basename(sample_path)), "w",
                  encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)

    status, zbytes, headers = _req(_base() + "/api/v1/tasks/%s/proofpack" % task_id,
                                   headers=_auth_headers(), timeout=180)
    lines.append("proofpack_http=%s" % status)
    with open(os.path.join(OUT, "p4_proofpack_headers.txt"), "w", encoding="utf-8") as f:
        for k, v in headers.items():
            f.write("%s: %s\n" % (k, v))
    ok = status == 200
    if ok:
        with open(os.path.join(OUT, "p4_proofpack.zip"), "wb") as f:
            f.write(zbytes)
        ct = _hdr("Content-Type", headers)
        cd = _hdr("Content-Disposition", headers)
        lines.append("content_type=%s" % ct)
        lines.append("content_disposition=%s" % cd[:160])
        ok = ok and "zip" in ct.lower() and "_proofpack.zip" in cd
        import io
        import zipfile
        expected = {"annotated.pdf", "report.html", "report.json", "manifest.json", "original" + ext}
        with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
            names = set(zf.namelist())
            lines.append("zip_entries=%s" % ",".join(sorted(zf.namelist())))
            ok = ok and names == expected
            with open(sample_path, "rb") as f:
                ok = ok and zf.read("original" + ext) == f.read()
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            report = json.loads(zf.read("report.json").decode("utf-8"))
            html = zf.read("report.html").decode("utf-8", "replace")
        with open(os.path.join(OUT, "p4_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)
        with open(os.path.join(OUT, "p4_report.html"), "w", encoding="utf-8") as f:
            f.write(html)
        lines.append("manifest_input_kind=%s" % manifest.get("input_kind"))
        lines.append("manifest_degraded=%s" % json.dumps(manifest.get("degraded")))
        lines.append("manifest_doc_type=%s" % manifest.get("doc_type"))
        lines.append("manifest_task_id_match=%s" % (manifest.get("task_id") == task_id))
        ok = ok and manifest.get("input_kind") == "image"
        ok = ok and manifest.get("degraded") == ["annotated.pdf"]
        ok = ok and manifest.get("task_id") == task_id
        kf = report.get("kie_fields")
        vc = report.get("validation_conservation")
        km = report.get("kie_meta")
        lines.append("report_kie_fields=%s" % (len(kf) if isinstance(kf, list) else type(kf).__name__))
        lines.append("report_validation_conservation=%s"
                     % (len(vc) if isinstance(vc, list) else type(vc).__name__))
        lines.append("report_kie_meta_keys=%s" % (",".join(sorted(km)) if isinstance(km, dict) else "MISSING"))
        ok = ok and isinstance(kf, list) and len(kf) > 0
        ok = ok and isinstance(vc, list) and len(vc) > 0
        ok = ok and isinstance(km, dict) and len(km) > 0
        html_ok = ("KIE fields" in html) and ("Validation conservation" in html) and ("Image input" in html)
        lines.append("report_html_sections=%s" % html_ok)
        ok = ok and html_ok
    else:
        lines.append("proofpack_body=%s" % zbytes.decode("utf-8", "replace")[:200])
    # negative: unknown task -> 404
    nstatus, nraw, _ = _req(_base() + "/api/v1/tasks/p4-no-such-task/proofpack",
                            headers=_auth_headers(), timeout=30)
    lines.append("negative_404_http=%s (expect 404)" % nstatus)
    ok = ok and nstatus == 404
    lines.append("PROOFPACK=OK" if ok else "PROOFPACK=FAIL")
    _w("p4_proofpack_check.txt", lines)
    print("PROOFPACK=%s" % ("OK" if ok else "FAIL"))
    return 0


def cmd_sheets():
    """W3 live: mapping analyze -> sheets-push x2 (idempotent upsert) -> row-count assertion."""
    sample_rel = os.environ.get("P4_SAMPLE_MAPPING",
                                "test_data/testfiles/invoices/invoice_line_items_sample.pdf")
    doc_type = os.environ.get("P4_MAPPING_DOC_TYPE", "invoice")
    template = os.environ.get("P4_TABLE_TEMPLATE", "invoice_line_items")
    cred = os.environ.get("P4_GOOGLE_CRED", "")
    sheet_id = os.environ.get("P4_GOOGLE_SHEET_ID", "")
    ws_name = os.environ.get("P4_WORKSHEET", "") or ("MappedRows-p4-e2e-%d" % int(time.time()))
    lines = ["P-KIE-P4 W3 sheets-push live evidence (idempotent x2)",
             "sample=%s template=%s" % (sample_rel, template)]
    if not cred or not os.path.isfile(cred):
        lines.append("UNRUN: P4_GOOGLE_CRED missing")
        _w("p4_sheets_check.txt", lines)
        print("SHEETS=UNRUN")
        return 0
    if not sheet_id:
        lines.append("UNRUN: P4_GOOGLE_SHEET_ID missing")
        _w("p4_sheets_check.txt", lines)
        print("SHEETS=UNRUN")
        return 0
    if not _backend_up(lines):
        lines.append("SHEETS=UNRUN (backend not reachable)")
        _w("p4_sheets_check.txt", lines)
        print("SHEETS=UNRUN")
        return 0
    task_id, result = _analyze(sample_rel, {
        "enable_layout": "1", "enable_table": "1", "enable_kie": "0",
        "document_type": doc_type, "table_template": template,
    }, lines)
    if result is None:
        lines.append("SHEETS=FAIL (analyze did not complete)")
        _w("p4_sheets_check.txt", lines)
        print("SHEETS=FAIL")
        return 0
    with open(os.path.join(OUT, "p4_result_mapping.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    mapped = result.get("mapped_table_rows") if isinstance(result, dict) else None
    n_rows = len(mapped) if isinstance(mapped, list) else 0
    lines.append("mapping_rows=%d" % n_rows)
    if n_rows == 0:
        lines.append("SHEETS=UNRUN (sample produced no mapped_table_rows)")
        _w("p4_sheets_check.txt", lines)
        print("SHEETS=UNRUN")
        return 0
    payload = json.dumps({"spreadsheet_id": sheet_id, "worksheet": ws_name}).encode("utf-8")
    responses = []
    for run_no in (1, 2):
        status, raw, _ = _req(_base() + "/api/v1/tasks/%s/sheets-push" % task_id, method="POST",
                              headers=_auth_headers(json_ct=True), data=payload, timeout=180)
        body = raw.decode("utf-8", "replace")
        with open(os.path.join(OUT, "p4_sheets_push%d.json" % run_no), "w", encoding="utf-8") as f:
            f.write("http=%s\n%s\n" % (status, body))
        lines.append("push%d_http=%s body=%s" % (run_no, status, body[:220]))
        responses.append(body)
        if status != 200:
            lines.append("SHEETS=FAIL (push%d http %s)" % (run_no, status))
            _w("p4_sheets_check.txt", lines)
            print("SHEETS=FAIL")
            return 0
        try:
            responses[-1] = json.loads(body)
        except Exception:
            pass
    b1, b2 = responses
    ok = isinstance(b1, dict) and isinstance(b2, dict)
    ok = ok and b1.get("appended", 0) > 0 and b1.get("replaced_tasks", 0) == 0
    ok = ok and b2.get("replaced_tasks", 0) >= 1
    ok = ok and b1.get("spreadsheet_url", "").startswith("https://docs.google.com/spreadsheets/d/")
    rows1 = rows2 = -1
    try:
        import gspread
        sh = gspread.service_account(filename=cred).open_by_key(sheet_id)
        ws = sh.worksheet(ws_name)
        rows1 = len(ws.get_all_values())
        # re-push via the endpoint once more, then re-read (endpoint-level idempotency)
        status, raw, _ = _req(_base() + "/api/v1/tasks/%s/sheets-push" % task_id, method="POST",
                              headers=_auth_headers(json_ct=True), data=payload, timeout=180)
        rows2 = len(ws.get_all_values())
        lines.append("rows_after_push2=%d rows_after_push3=%d (expect equal)" % (rows1, rows2))
        ok = ok and rows2 == rows1
    except Exception as e:
        lines.append("rows_read=ERR %s: %s" % (type(e).__name__, str(e)[:160]))
        ok = False
    leaks = _cred_scan(json.dumps(b1), json.dumps(b2))
    lines.append("cred_leak=%s" % (",".join(leaks) if leaks else "false"))
    ok = ok and not leaks
    lines.append("SHEETS=OK" if ok else "SHEETS=FAIL")
    _w("p4_sheets_check.txt", lines)
    print("SHEETS=%s" % ("OK" if ok else "FAIL"))
    return 0


def _kie_expected_cols(doc_type):
    """P-061 AC2 'no hardcoding' on the Cloud side too: read the scalar-column
    count straight from the repo's KIE config (items / output_format dropped)."""
    try:
        import yaml
        cfg = os.path.join(REPO, "backend", "app", "services", "kie", "kie_configs", "%s.yaml" % doc_type)
        with open(cfg, "r", encoding="utf-8") as f:
            schema = (yaml.safe_load(f) or {}).get("schema") or {}
        return len([k for k in schema if k not in ("items", "output_format")])
    except Exception as e:
        return -1


def cmd_kiesheets():
    """P-061 live: KIE analyze (invoice + receipt) -> sheets-push x2 (no explicit
    worksheet -> KIE_<DocType>) -> read the real tabs back. Carries the full
    *_result.json per sample back as the local replay fixtures (pack §2.4)."""
    cred = os.environ.get("P4_GOOGLE_CRED", "")
    sheet_id = os.environ.get("P4_GOOGLE_SHEET_ID", "")
    samples = [
        ("invoice", os.environ.get("P4_KIE_INVOICE_SAMPLE", "test_data/testfiles/invoices/sample-invoice.png")),
        ("receipt", os.environ.get("P4_KIE_RECEIPT_SAMPLE", "test_data/testfiles/receipts/receipt_sample_01.jpg")),
    ]
    lines = ["P-061 KIE sheets-push live evidence (AC1-AC4 + AC8; idempotent x2 per sample)"]
    if not cred or not os.path.isfile(cred):
        lines.append("UNRUN: P4_GOOGLE_CRED missing")
        _w("p4_kie_sheets_check.txt", lines)
        print("KIESHEETS=UNRUN")
        return 0
    if not sheet_id:
        lines.append("UNRUN: P4_GOOGLE_SHEET_ID missing")
        _w("p4_kie_sheets_check.txt", lines)
        print("KIESHEETS=UNRUN")
        return 0
    if not _backend_up(lines):
        lines.append("KIESHEETS=UNRUN (backend not reachable)")
        _w("p4_kie_sheets_check.txt", lines)
        print("KIESHEETS=UNRUN")
        return 0
    payload = json.dumps({"spreadsheet_id": sheet_id}).encode("utf-8")
    url = _base() + "/api/v1/tasks/%s/sheets-push"
    readings = {}
    for doc_type, sample_rel in samples:
        lines.append("[%s] sample=%s" % (doc_type, sample_rel))
        task_id, result = _analyze(sample_rel, {
            "enable_layout": "1", "enable_table": "1", "enable_kie": "1", "document_type": doc_type,
        }, lines)
        if result is None:
            lines.append("[%s] KIESHEETS=FAIL (analyze did not complete)" % doc_type)
            readings[doc_type] = False
            continue
        with open(os.path.join(OUT, "p4_result_kie_%s.json" % doc_type), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)  # full result.json = local replay fixture
        fields = result.get("kie_fields") if isinstance(result, dict) else None
        meta = result.get("kie_meta") if isinstance(result.get("kie_meta"), dict) else {}
        lines.append("[%s] kie_fields=%d resolved_document_type=%s" % (
            doc_type, len(fields) if isinstance(fields, dict) else 0, meta.get("resolved_document_type")))
        bodies = []
        for run_no in (1, 2):
            status, raw, _ = _req(url % task_id, method="POST", headers=_auth_headers(json_ct=True),
                                  data=payload, timeout=180)
            body = raw.decode("utf-8", "replace")
            with open(os.path.join(OUT, "p4_kie_sheets_push%d_%s.json" % (run_no, doc_type)), "w",
                      encoding="utf-8") as f:
                f.write("http=%s\n%s\n" % (status, body))
            lines.append("[%s] push%d_http=%s body=%s" % (doc_type, run_no, status, body[:300]))
            if status != 200:
                lines.append("[%s] KIESHEETS=FAIL (push%d http %s)" % (doc_type, run_no, status))
                break
            try:
                bodies.append(json.loads(body))
            except Exception:
                bodies.append({})
        if len(bodies) < 2:
            readings[doc_type] = False
            continue
        b1, b2 = bodies
        tab = "KIE_" + doc_type[:1].upper() + doc_type[1:]
        ws_list = b1.get("worksheets") if isinstance(b1.get("worksheets"), list) else []
        ac1 = any(isinstance(w, dict) and w.get("worksheet") == tab and int(w.get("appended") or 0) >= 1
                  for w in ws_list)
        ok = b1.get("skipped") is None and b2.get("skipped") is None
        try:
            import gspread
            sh = gspread.service_account(filename=cred).open_by_key(sheet_id)
            ws = sh.worksheet(tab)
            vals = ws.get_all_values()
            header = vals[0] if vals else []
            rows2 = len(vals) - 1
            dict_cells = sum(1 for r in vals[1:] for c in r if c.strip().startswith(("{", "[")))
            try:
                li_rows = len(sh.worksheet("LineItems").get_all_values()) - 1
            except Exception:
                li_rows = 0  # no LineItems tab = document carried no line items
            status, _, _ = _req(url % task_id, method="POST", headers=_auth_headers(json_ct=True),
                                data=payload, timeout=180)
            rows3 = len(ws.get_all_values()) - 1
            expected = _kie_expected_cols(doc_type)
            ac1 = ac1 and rows2 >= 1
            ac2 = expected > 0 and len(header) == 2 + expected and header[:2] == ["task_id", "file_name"]
            ac3 = ok and int(b2.get("replaced_tasks") or 0) >= 1 and rows2 >= 1 and rows3 == rows2 and status == 200
            ac8 = dict_cells == 0
            lines.append("[%s] AC1 %s: KIE_%s rows=%d (push1 worksheets=%s)" % (
                doc_type, "PASS" if ac1 else "FAIL", doc_type.capitalize(), rows2, json.dumps(ws_list)))
            lines.append("[%s] AC2 %s: header cols=%d, schema scalar cols=%d (+2 identity)" % (
                doc_type, "PASS" if ac2 else "FAIL", len(header), expected))
            lines.append("[%s] AC3 %s: push2 replaced_tasks=%s, rows push2=%d push3=%d" % (
                doc_type, "PASS" if ac3 else "FAIL", b2.get("replaced_tasks"), rows2, rows3))
            lines.append("[%s] AC8 %s: dict-literal cells=%d, LineItems rows=%d" % (
                doc_type, "PASS" if ac8 else "FAIL", dict_cells, li_rows))
            ok = ac1 and ac2 and ac3 and ac8
        except Exception as e:
            lines.append("[%s] sheet read-back ERR %s: %s" % (doc_type, type(e).__name__, str(e)[:160]))
            ok = False
        leaks = _cred_scan(json.dumps(b1), json.dumps(b2))
        lines.append("[%s] cred_leak=%s" % (doc_type, ",".join(leaks) if leaks else "false"))
        readings[doc_type] = ok and not leaks
    lines.append("AC4 %s: receipt leg %s" % (
        "PASS" if readings.get("receipt") else "FAIL",
        ">=1 row in KIE_Receipt" if readings.get("receipt") else "did not prove >=1 row in KIE_Receipt"))
    ok_all = all(readings.get(d) for d, _ in samples)
    lines.append("KIESHEETS=OK" if ok_all else "KIESHEETS=FAIL")
    _w("p4_kie_sheets_check.txt", lines)
    print("KIESHEETS=%s" % ("OK" if ok_all else "FAIL"))
    return 0


def cmd_sheets409():
    """Unconfigured 409 leg: backend must be running WITHOUT credentials/spreadsheet env."""
    lines = ["P-KIE-P4 W3 unconfigured-leg evidence (expect 409 not-configured)"]
    if not _backend_up(lines):
        lines.append("SHEETS409=UNRUN (backend not reachable)")
        _w("p4_sheets_409.txt", lines)
        print("SHEETS409=UNRUN")
        return 0
    # any completed task id works; use a fake one -> 404 comes first, so probe a real-ish
    # path via payload-less push on a fake task: 404 "Task not found" also proves routing,
    # but the not-configured assertion needs a completed task; use last completed if any.
    status, raw, _ = _req(_base() + "/api/v1/tasks/p4-409-probe/sheets-push", method="POST",
                          headers=_auth_headers(json_ct=True), data=b"{}", timeout=60)
    body = raw.decode("utf-8", "replace")
    lines.append("probe_http=%s body=%s" % (status, body[:220]))
    if status == 404:
        lines.append("SHEETS409=UNRUN (no completed task available; run proofpack leg first on "
                     "this same unconfigured backend, then re-run RUN_SHEETS_409=1 with its task id)")
        _w("p4_sheets_409.txt", lines)
        print("SHEETS409=UNRUN")
        return 0
    ok = status == 409 and "not configured" in body
    lines.append("SHEETS409=OK" if ok else "SHEETS409=FAIL")
    _w("p4_sheets_409.txt", lines)
    print("SHEETS409=%s" % ("OK" if ok else "FAIL"))
    return 0


def cmd_perturbed():
    """Generate a synthetic conservation-failing receipt PNG for MANUAL UI-EN-04 use."""
    lines = ["synthetic perturbed receipt (TOTAL=999 vs SUBTOTAL+TAX=100) - MANUAL UI upload only"]
    try:
        from PIL import Image, ImageDraw
    except Exception as e:
        lines.append("UNRUN: PIL missing (%s)" % type(e).__name__)
        _w("p4_perturbed_readme.txt", lines)
        print("PERTURBED=UNRUN")
        return 0
    img = Image.new("RGB", (900, 520), "white")
    d = ImageDraw.Draw(img)
    rows = [
        (40, "CONTOSO RETAIL"),
        (80, "DATE 2026-12-25"),
        (140, "ITEM A            $40.00"),
        (180, "ITEM B            $49.00"),
        (240, "SUBTOTAL          $89.00"),
        (280, "TAX               $11.00"),
        (340, "TOTAL             $999.00"),
    ]
    for y, text in rows:
        d.text((60, y), text, fill="black")
    out_png = os.path.join(OUT, "p4_perturbed_receipt.png")
    img.save(out_png)
    lines.append("saved=%s" % out_png)
    lines.append("synthetic=true (test fixture; NOT a real document)")
    lines.append("expected flagged equation: total == subtotal + tax (999 vs 100) -> Review List (1 flagged)")
    lines.append("if OCR/KIE does not flag it, record UI-EN-04 as NOT-TRIGGERED (never fake PASS)")
    _w("p4_perturbed_readme.txt", lines)
    print("PERTURBED=DONE")
    return 0


DISPATCH = {"env": cmd_env, "proofpack": cmd_proofpack, "sheets": cmd_sheets, "kiesheets": cmd_kiesheets,
            "sheets409": cmd_sheets409, "perturbed": cmd_perturbed}
if CMD not in DISPATCH:
    print("UNKNOWN_CMD=%s" % CMD, file=sys.stderr)
    sys.exit(2)
sys.exit(DISPATCH[CMD]())
PYEOF
log "probe written: $PROBE"
"$PY" -m py_compile "$PROBE" || die "probe py_compile failed"

# ---- 4) env evidence ---------------------------------------------------------
log "=== 4 env evidence ==="
"$PY" "$PROBE" env "$OUT_DIR" "$REPO_DIR" > "$OUT_DIR/${PREFIX}_env.log" 2>&1
record env stdout $?

# ---- 5) P4 contract tests (pytest, mock - no GPU) ----------------------------
CONTRACT_TXT="$OUT_DIR/${PREFIX}_contract.txt"
if [ "$RUN_CONTRACT" = "1" ]; then
  log "=== 5 P4 contract tests ==="
  {
    echo "P-KIE-P4 contract tests (endpoints / proofpack CLI / sheets rows / route faces)"
    echo "[cmd] cd backend && PYTHONPATH=. pytest -q $CONTRACT_TESTS"
  } > "$CONTRACT_TXT"
  ( cd "$REPO_DIR/backend" && PYTHONPATH=. "$PY" -m pytest -q $CONTRACT_TESTS ) >> "$CONTRACT_TXT" 2>&1
  record p4_contract stdout $?
else
  echo "# P4 contract tests skipped (RUN_CONTRACT=0)" > "$CONTRACT_TXT"
  record p4_contract skipped 0
fi

# ---- 6) W2 proofpack live (conditional: backend reachable) --------------------
PROOFPACK_STATE="UNRUN"
if [ "$RUN_PROOFPACK" = "1" ]; then
  log "=== 6 W2 proofpack live (requires GPU backend) ==="
  P4_BASE_URL="$BACKEND_URL" P4_API_KEY="$API_KEY" P4_SAMPLE_IMAGE="$SAMPLE_IMAGE" \
    P4_SAMPLE_DOC_TYPE="$SAMPLE_DOC_TYPE" P4_POLL_SEC="$POLL_SEC" P4_POLL_INTERVAL="$POLL_INTERVAL" \
    "$PY" "$PROBE" proofpack "$OUT_DIR" "$REPO_DIR" > "$OUT_DIR/${PREFIX}_proofpack.log" 2>&1
  record proofpack stdout $?
  if grep -q "PROOFPACK=OK" "$OUT_DIR/${PREFIX}_proofpack_check.txt" 2>/dev/null; then
    PROOFPACK_STATE="OK"
  elif grep -q "PROOFPACK=FAIL" "$OUT_DIR/${PREFIX}_proofpack_check.txt" 2>/dev/null; then
    PROOFPACK_STATE="FAIL"
  fi
  log "proofpack_state=$PROOFPACK_STATE"
else
  echo "# W2 proofpack live skipped (RUN_PROOFPACK=0)" > "$OUT_DIR/${PREFIX}_proofpack_check.txt"
  record proofpack skipped 0
fi

# ---- 7) W3 sheets live (conditional: Google cred) -----------------------------
SHEETS_STATE="UNRUN"
if [ "$RUN_SHEETS" = "1" ]; then
  log "=== 7 W3 sheets live (requires Google service account) ==="
  P4_BASE_URL="$BACKEND_URL" P4_API_KEY="$API_KEY" \
    P4_GOOGLE_CRED="$GOOGLE_CRED" P4_GOOGLE_SHEET_ID="$GOOGLE_SHEET_ID" \
    P4_SAMPLE_MAPPING="$SAMPLE_MAPPING" P4_MAPPING_DOC_TYPE="$MAPPING_DOC_TYPE" \
    P4_TABLE_TEMPLATE="$TABLE_TEMPLATE" P4_WORKSHEET="$WORKSHEET" \
    P4_POLL_SEC="$POLL_SEC" P4_POLL_INTERVAL="$POLL_INTERVAL" \
    "$PY" "$PROBE" sheets "$OUT_DIR" "$REPO_DIR" > "$OUT_DIR/${PREFIX}_sheets.log" 2>&1
  record sheets stdout $?
  if grep -q "SHEETS=OK" "$OUT_DIR/${PREFIX}_sheets_check.txt" 2>/dev/null; then
    SHEETS_STATE="OK"
  elif grep -q "SHEETS=FAIL" "$OUT_DIR/${PREFIX}_sheets_check.txt" 2>/dev/null; then
    SHEETS_STATE="FAIL"
  fi
  log "sheets_state=$SHEETS_STATE"
else
  echo "# W3 sheets live skipped (RUN_SHEETS=0; 需 GOOGLE_CRED + GOOGLE_SHEET_ID)" \
    > "$OUT_DIR/${PREFIX}_sheets_check.txt"
  record sheets skipped 0
fi

# ---- 8) W3 unconfigured 409 leg (conditional: backend WITHOUT credentials) ----
SHEETS409_STATE="UNRUN"
if [ "$RUN_SHEETS_409" = "1" ]; then
  log "=== 8 W3 unconfigured 409 leg (backend must run without credentials) ==="
  P4_BASE_URL="$BACKEND_URL" P4_API_KEY="$API_KEY" \
    "$PY" "$PROBE" sheets409 "$OUT_DIR" "$REPO_DIR" > "$OUT_DIR/${PREFIX}_sheets409.log" 2>&1
  record sheets409 stdout $?
  if grep -q "SHEETS409=OK" "$OUT_DIR/${PREFIX}_sheets_409.txt" 2>/dev/null; then
    SHEETS409_STATE="OK"
  elif grep -q "SHEETS409=FAIL" "$OUT_DIR/${PREFIX}_sheets_409.txt" 2>/dev/null; then
    SHEETS409_STATE="FAIL"
  fi
  log "sheets409_state=$SHEETS409_STATE"
else
  echo "# W3 unconfigured 409 leg skipped (RUN_SHEETS_409=0; 需无凭据后端)" \
    > "$OUT_DIR/${PREFIX}_sheets_409.txt"
  record sheets409 skipped 0
fi

# ---- 8b) P-061 KIE sheets live (conditional: Google cred + GPU KIE) ------------
KIESHEETS_STATE="UNRUN"
if [ "$RUN_KIE_SHEETS" = "1" ]; then
  log "=== 8b P-061 KIE sheets live (invoice + receipt real chain; requires Google cred + KIE) ==="
  P4_BASE_URL="$BACKEND_URL" P4_API_KEY="$API_KEY" \
    P4_GOOGLE_CRED="$GOOGLE_CRED" P4_GOOGLE_SHEET_ID="$GOOGLE_SHEET_ID" \
    P4_KIE_INVOICE_SAMPLE="$KIE_INVOICE_SAMPLE" P4_KIE_RECEIPT_SAMPLE="$KIE_RECEIPT_SAMPLE" \
    P4_POLL_SEC="$POLL_SEC" P4_POLL_INTERVAL="$POLL_INTERVAL" \
    "$PY" "$PROBE" kiesheets "$OUT_DIR" "$REPO_DIR" > "$OUT_DIR/${PREFIX}_kie_sheets.log" 2>&1
  record kiesheets stdout $?
  if grep -q "KIESHEETS=OK" "$OUT_DIR/${PREFIX}_kie_sheets_check.txt" 2>/dev/null; then
    KIESHEETS_STATE="OK"
  elif grep -q "KIESHEETS=FAIL" "$OUT_DIR/${PREFIX}_kie_sheets_check.txt" 2>/dev/null; then
    KIESHEETS_STATE="FAIL"
  fi
  log "kiesheets_state=$KIESHEETS_STATE"
else
  echo "# P-061 KIE sheets live skipped (RUN_KIE_SHEETS=0; 需 GOOGLE_CRED + GOOGLE_SHEET_ID + GPU KIE)" \
    > "$OUT_DIR/${PREFIX}_kie_sheets_check.txt"
  record kiesheets skipped 0
fi

# ---- 9) synthetic perturbed receipt (optional, manual UI use) -----------------
if [ "$MAKE_PERTURBED" = "1" ]; then
  log "=== 9 synthetic perturbed receipt (manual UI-EN-04 fixture) ==="
  "$PY" "$PROBE" perturbed "$OUT_DIR" "$REPO_DIR" > "$OUT_DIR/${PREFIX}_perturbed.log" 2>&1
  record perturbed stdout $?
else
  echo "# perturbed fixture skipped (MAKE_PERTURBED=0)" > "$OUT_DIR/${PREFIX}_perturbed.log"
  record perturbed skipped 0
fi

# ---- 10) UI manual checklist (always generated) -------------------------------
CHECKLIST="$OUT_DIR/${PREFIX}_ui_manual_checklist.md"
{
  echo "# P-KIE-P4 UI trial 手工核对清单（脚本不可自动化面；逐项人工核）"
  echo
  echo "> 入口 \`$BACKEND_URL/frontend/index.html\`（设 key 则加 \`?key=\`）；截图命名 01_*.png .. 08_*.png"
  echo
  for item in \
    "01 增强结果页三按钮与 VALIDATION 渲染（receipt_sample_01.jpg / sample-invoice.png）" \
    "02 Review List 弹层：条目数 === 按钮 flagged 计数、只读（无输入控件）、规则+lhs/rhs+note（用 p4_perturbed_receipt.png 或其它 flagged>0 真实样本）" \
    "03 点弹层条目后 VALIDATION 对应行滚动高亮约 2s（弹层不自动关）" \
    "04 三通道关闭：遮罩点击 / 关闭钮 / Esc" \
    "05 Export Proof Pack 点击下载 <doc_type>_<task_id>_proofpack.zip + toast 'Proof Pack downloaded'" \
    "06 Push to Google Sheets 成功 toast 'Pushed N row(s) to Google Sheets'（已配置后端）" \
    "07 Push to Google Sheets 失败 toast 含 'not configured' 且不自动重试（未配置后端，与 RUN_SHEETS_409=1 同轮）" \
    "08 非增强 layout 结果页三按钮不出现、无 console 报错（invoice_sample_01.pdf，KIE 关）" \
    "09 P-061：KIE 任务推送后绿色 toast 'Pushed N rows to Google Sheets'，表格出现 KIE_<DocType> 页签（有明细时另有 LineItems）" \
    "10 P-061 AC5：琥珀色 'No rows pushed: <reason>' 仅当 KIE 任务无可写行（document_type=auto 未解析 / fields 空 / raw_output-only）；layout-only 任务三按钮本就不出现（见 08），不适用本项——若无法构造无可写行 KIE 任务，如实记 NOT-TRIGGERED（分支由单测 export-actions 13/13 覆盖）"; do
    echo "- [ ] $item"
  done
  echo
  echo "> flagged>0 无法自动保证：合成收据若未被 OCR/KIE 判 flagged，如实记 NOT-TRIGGERED（该分支由单测+e2e mock 覆盖）。"
} > "$CHECKLIST"

# ---- 11) judge + summary + verdict draft + return manifest + tar -------------
log "=== 11 judge + artifacts ==="
REQUIRED=("${PREFIX}_env.txt" "${PREFIX}_rc.tsv" "${PREFIX}_ui_manual_checklist.md"
          "${PREFIX}_proofpack_check.txt" "${PREFIX}_sheets_check.txt" "${PREFIX}_sheets_409.txt"
          "${PREFIX}_kie_sheets_check.txt")
MISSING=0
for f in "${REQUIRED[@]}"; do
  [ -s "$OUT_DIR/$f" ] || { MISSING=$((MISSING + 1)); log "WARN: missing evidence $f"; }
done
[ "$RUN_PROOFPACK" = "1" ] && [ ! -s "$OUT_DIR/${PREFIX}_proofpack.zip" ] && MISSING=$((MISSING + 1))
[ "$RUN_SHEETS" = "1" ] && [ ! -s "$OUT_DIR/${PREFIX}_sheets_push2.json" ] && MISSING=$((MISSING + 1))
if [ "$RUN_KIE_SHEETS" = "1" ]; then
  for f in "${PREFIX}_result_kie_invoice.json" "${PREFIX}_result_kie_receipt.json" \
           "${PREFIX}_kie_sheets_push2_invoice.json" "${PREFIX}_kie_sheets_push2_receipt.json"; do
    [ -s "$OUT_DIR/$f" ] || { MISSING=$((MISSING + 1)); log "WARN: missing evidence $f"; }
  done
fi

JUDGE_OUT="$(judge_verdict "$RC_FILE" "$MISSING" "$PROOFPACK_STATE" "$SHEETS_STATE" "$SHEETS409_STATE" "$KIESHEETS_STATE")"
VERDICT="$(printf '%s\n' "$JUDGE_OUT" | sed -n 's/^VERDICT=//p')"
REASON="$(printf '%s\n' "$JUDGE_OUT" | sed -n 's/^REASON=//p')"

SUMMARY="$OUT_DIR/${PREFIX}_summary.txt"
{
  echo "P-KIE-P4 (W1/W2/W3) Cloud - machine summary (primary carry-back item)"
  echo "HEAD=$HEAD_NOW ref=$RUN_REF date=$(date -Iseconds)"
  echo "EXPECTED_HEAD=${EXPECTED_HEAD:-<unpinned>} STRICT_HEAD=$STRICT_HEAD"
  echo "BACKEND_URL=$BACKEND_URL api_key_set=$([ -n "$API_KEY" ] && echo yes || echo no)"
  echo "--- env ---"; grep -E '^(gspread|google-auth|Pillow|reportlab|paddleocr|nvidia_smi)=' \
    "$OUT_DIR/${PREFIX}_env.txt" 2>/dev/null || echo "(env missing)"
  echo "--- contract tail ---"; tail -8 "$CONTRACT_TXT" 2>/dev/null || true
  echo "--- proofpack ---"; cat "$OUT_DIR/${PREFIX}_proofpack_check.txt" 2>/dev/null || true
  echo "--- sheets ---"; cat "$OUT_DIR/${PREFIX}_sheets_check.txt" 2>/dev/null || true
  echo "--- sheets409 ---"; cat "$OUT_DIR/${PREFIX}_sheets_409.txt" 2>/dev/null || true
  echo "--- kie_sheets (P-061) ---"; cat "$OUT_DIR/${PREFIX}_kie_sheets_check.txt" 2>/dev/null || true
  echo "--- rc (step/side/rc) ---"; cat "$RC_FILE"
  echo "--- judge (does NOT replace agentD review / Ying verdict) ---"
  printf '%s\n' "$JUDGE_OUT"
} > "$SUMMARY"

DRAFT="$OUT_DIR/${PREFIX}_verdict_draft.md"
{
  echo "# P-KIE-P4 Cloud evidence verdict DRAFT (generated; paste readings verbatim)"
  echo
  echo "> Sign-off: Ying (Cloud Studio GPU) -> return runs/kie-presentation/steps/ -> agentD review"
  echo "> Anchor: baseline=${EXPECTED_HEAD:-unpinned} measured HEAD=$HEAD_NOW ref=$RUN_REF date=$(date -I)"
  echo "> Machine verdict: **$VERDICT** ($REASON)"
  echo "> Machine verdict is NOT a gate: UNRUN 是环境/凭据未备，非本脚本强行通过；"
  echo "> UI-EN-04/05/06 verdict 分列，不混 P-059。"
  echo
  echo "## 1 contract (endpoints / proofpack CLI / sheets rows / route faces)"
  echo '```'; cat "$OUT_DIR/${PREFIX}_contract.txt" 2>/dev/null || echo "(missing)"; echo '```'
  echo
  echo "## 2 W2 proofpack live"
  echo "- [ ] proofpack_state=$PROOFPACK_STATE（UNRUN = 后端未起，见 ${PREFIX}_proofpack_check.txt）"
  echo '```'; cat "$OUT_DIR/${PREFIX}_proofpack_check.txt" 2>/dev/null || echo "(missing)"; echo '```'
  echo
  echo "## 3 W3 sheets live (幂等两跑 + 行数守恒)"
  echo "- [ ] sheets_state=$SHEETS_STATE（UNRUN = 凭据/映射行未备，见 ${PREFIX}_sheets_check.txt）"
  echo '```'; cat "$OUT_DIR/${PREFIX}_sheets_check.txt" 2>/dev/null || echo "(missing)"; echo '```'
  echo
  echo "## 4 W3 unconfigured 409"
  echo "- [ ] sheets409_state=$SHEETS409_STATE（需无凭据后端重启后单独跑 RUN_SHEETS_409=1）"
  echo '```'; cat "$OUT_DIR/${PREFIX}_sheets_409.txt" 2>/dev/null || echo "(missing)"; echo '```'
  echo
  echo "## 4b P-061 KIE sheets live（AC1-AC4 / AC8；KIE_Invoice + KIE_Receipt 真链推送）"
  echo "- [ ] kiesheets_state=$KIESHEETS_STATE（UNRUN = 凭据/GPU KIE 未备，见 ${PREFIX}_kie_sheets_check.txt）"
  echo "- [ ] 回传两份完整 result.json 作本地回放夹具：${PREFIX}_result_kie_invoice.json / ${PREFIX}_result_kie_receipt.json"
  echo '```'; cat "$OUT_DIR/${PREFIX}_kie_sheets_check.txt" 2>/dev/null || echo "(missing)"; echo '```'
  echo
  echo "## 5 UI trial（手工，见 ${PREFIX}_ui_manual_checklist.md）"
  echo "- [ ] UI-EN-04 弹层（flagged 分支；合成收据若未触发如实记 NOT-TRIGGERED）"
  echo "- [ ] UI-EN-05 proofpack 下载 toast + zip"
  echo "- [ ] UI-EN-06 Sheets 成功/未配置 toast"
  echo
  echo "## 6 gate decision (agentD fills after review)"
  echo "- [ ] EVIDENCE_READY -> register readings; UNRUN 项按 backlog 走后续轮次"
  echo "- [ ] BLOCKED(7) -> stop + report to Ying, no self-heal branch"
  echo "- reviewer / date: ____"
} > "$DRAFT"

MANIFEST="$OUT_DIR/${PREFIX}_return_manifest.md"
TARBALL="${PREFIX}_artifacts_${HEAD_NOW}_$(date +%Y%m%d_%H%M%S).tar.gz"
{
  echo "# P-KIE-P4 Cloud - data to carry back (manual push-back; script never auto-pushes)"
  echo
  echo "> No bus-push on Cloud Linux (kit = PowerShell, local host only). git push = red line."
  echo "> Machine verdict: **$VERDICT** ($REASON) HEAD=$HEAD_NOW $(date -Iseconds)"
  echo
  echo "## 1 one-shot commands (Cloud Studio)"
  echo '```bash'
  echo "bash p4_evidence_verify.sh                          # 契约 + proofpack live"
  echo "RUN_SHEETS=1 GOOGLE_CRED=/path/sa.json GOOGLE_SHEET_ID=<id> \\"
  echo "  bash p4_evidence_verify.sh                        # 追加 Sheets 幂等两跑"
  echo "RUN_SHEETS_409=1 bash p4_evidence_verify.sh         # 无凭据后端上补 409 腿"
  echo "RUN_KIE_SHEETS=1 GOOGLE_CRED=/path/sa.json GOOGLE_SHEET_ID=<id> \\"
  echo "  bash p4_evidence_verify.sh                        # P-061：KIE invoice+receipt 真链推送 + result.json 回传"
  echo "MAKE_PERTURBED=1 bash p4_evidence_verify.sh         # 生成合成 perturbed 收据（UI 手工用）"
  echo "bash p4_evidence_verify.sh --self-test              # 判定逻辑自测"
  echo '```'
  echo
  echo "## 2 required carry-back data (inside tarball)"
  echo "| File | Purpose | Priority |"
  echo "|---|---|---|"
  echo "| \`$TARBALL\` | full artifact bundle | REQUIRED |"
  echo "| \`${PREFIX}_summary.txt\` | machine summary | REQUIRED (primary) |"
  echo "| \`${PREFIX}_verdict_draft.md\` | Ying sign-off template | REQUIRED |"
  echo "| \`${PREFIX}_proofpack.zip\` + headers + check + manifest + report.html | W2 证据 | REQUIRED if present |"
  echo "| \`${PREFIX}_result_*.json\` | 原始任务 envelope | REQUIRED if present |"
  echo "| \`${PREFIX}_sheets_push1/2.json\` + \`${PREFIX}_sheets_check.txt\` | W3 幂等证据 | REQUIRED if present |"
  echo "| \`${PREFIX}_sheets_409.txt\` | 未配置腿证据 | REQUIRED if present |"
  echo "| \`${PREFIX}_kie_sheets_check.txt\` + \`${PREFIX}_kie_sheets_push1/2_{invoice,receipt}.json\` | P-061 KIE 行证据（AC1-AC4/AC8 读数） | REQUIRED if RUN_KIE_SHEETS=1 |"
  echo "| \`${PREFIX}_result_kie_{invoice,receipt}.json\` | 完整 result.json = 本地回放夹具真源（禁合成反推） | REQUIRED if RUN_KIE_SHEETS=1 |"
  echo "| \`${PREFIX}_ui_manual_checklist.md\` + 截图 8 张 | UI trial（截图在包外人工补） | REQUIRED |"
  echo "| \`${PREFIX}_perturbed_receipt.png\` | 合成夹具（synthetic=true） | if MAKE_PERTURBED=1 |"
  echo "| \`${PREFIX}_rc.tsv\` / \`${PREFIX}_probe.py\` / \`${PREFIX}_*.log\` | 可复现证据 | recommended |"
  echo
  echo "## 3 push-back target (local PowerShell, NOT on Cloud)"
  echo '```powershell'
  echo "& 'D:\\3_PROJECTS\\eWorkers\\agent-bus\\tools\\bus-transfer\\bus-push.ps1' \\"
  echo "  -File '<local>/p4-cloud-verdict.md' -Path 'runs/kie-presentation/steps/p4-trial-evidence-agente-2026-12-25.md' \\"
  echo "  -Prefix agentE -Msg 'P-KIE-P4 cloud trial evidence'"
  echo '```'
  echo "> tar.gz / zip / png / json 不经 bus 推（kit md-only）；读数并入 verdict .md 后推 bus，二进制走 Cloud 附件/持久路径。"
  echo
  echo "## 4 discipline"
  echo "- 凭据/key 不进包、不进日志；\`cred_leak\` 布尔已核验。"
  echo "- 本机无 GPU 不宣称云端已验证；读数解包核验后登记。"
  echo "- UNRUN 如实申报；缺证 = BLOCKED(7)，never forced pass。"
} > "$MANIFEST"

PACK_FILES=("${PREFIX}_summary.txt" "${PREFIX}_verdict_draft.md" "${PREFIX}_return_manifest.md"
            "${PREFIX}_ui_manual_checklist.md" "${PREFIX}_rc.tsv" "${PREFIX}_env.txt" "${PREFIX}_probe.py")
for f in "${PREFIX}_contract.txt" "${PREFIX}_proofpack_check.txt" "${PREFIX}_proofpack.zip" \
         "${PREFIX}_proofpack_headers.txt" "${PREFIX}_manifest.json" "${PREFIX}_report.html" \
         "${PREFIX}_result_mapping.json" "${PREFIX}_sheets_check.txt" \
         "${PREFIX}_sheets_push1.json" "${PREFIX}_sheets_push2.json" "${PREFIX}_sheets_409.txt" \
         "${PREFIX}_kie_sheets_check.txt" "${PREFIX}_kie_sheets_push1_invoice.json" \
         "${PREFIX}_kie_sheets_push2_invoice.json" "${PREFIX}_kie_sheets_push1_receipt.json" \
         "${PREFIX}_kie_sheets_push2_receipt.json" "${PREFIX}_kie_sheets.log" \
         "${PREFIX}_perturbed_receipt.png" "${PREFIX}_perturbed_readme.txt" \
         "${PREFIX}_env.log" "${PREFIX}_proofpack.log" "${PREFIX}_sheets.log" \
         "${PREFIX}_sheets409.log" "${PREFIX}_perturbed.log"; do
  [ -f "$OUT_DIR/$f" ] && PACK_FILES+=("$f")
done
for f in "$OUT_DIR"/${PREFIX}_result_*.json; do
  [ -f "$f" ] && PACK_FILES+=("$(basename "$f")")
done
( cd "$OUT_DIR" && tar -czf "$TARBALL" "${PACK_FILES[@]}" ) || die "tar failed"
log "artifacts packed: $OUT_DIR/$TARBALL"

log "=== done; carry back per ${PREFIX}_return_manifest.md ==="
printf '%s\n' "$JUDGE_OUT"
if [ "$VERDICT" = "EVIDENCE_READY" ]; then
  log "evidence ready (UNRUN 项按 backlog 走后续 Cloud 轮次，非本脚本强行通过)"
  exit 0
fi
log "=== STOP: BLOCKED(7) - report to Ying, no self-heal ==="
exit 7
