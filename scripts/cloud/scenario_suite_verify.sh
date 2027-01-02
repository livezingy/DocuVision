#!/usr/bin/env bash
# =============================================================================
# scenario_suite_verify.sh -- unified multi-scenario cloud orchestrator (T2)
#
# Source of truth: scripts/cloud/scenario_specs/p063.json (frozen criteria) +
# scripts/cloud/README.md (section "统一场景总控 T2"). Skeleton per
# docs/R&D/runs/cloud-test-orchestration-20261231.md section 3 (local only):
# per scenario: stop_server -> start_server(env -u/env_set) -> wait_up ->
# auth_preflight -> run -> collect -> judge -> stop_server; fail fast on FAIL
# (judge exit 1) only - BLOCKED (judge exit 7, artifacts missing) is recorded
# as NOT-OBTAINED and the next scenario still runs; keep the scene, no retry.
# Each fixture executes `runs` repetitions -> fixture<j>_run<r>/ as in the spec.
#
# Usage (Cloud Studio GPU / Linux, from scripts/cloud/):
#   bash scenario_suite_verify.sh                       # pinned via spec
#   EXPECTED_HEAD=2f1ed9e bash scenario_suite_verify.sh # override pin
#   RUN_UI=1 bash scenario_suite_verify.sh              # run the UI leg here too
#   bash scenario_suite_verify.sh --self-test           # local mock self-test
#   SCENARIO_DRY=1 bash scenario_suite_verify.sh        # print plan + estimate, execute nothing
#   SUITE_FAIL_FAST=0 bash scenario_suite_verify.sh     # optional: keep going after a FAIL
#                                                        # (default 1 = stop at the first FAIL)
#
# Exit codes: 0 PASS/SKIPPED, 1 FAIL or ABORTED (setup/transport), 7 BLOCKED
# (artifacts missing -> NOT-OBTAINED, never faked), 8 AUTH-DENIED (401/403 on
# the auth preflight or any analyze/collect/UI call: auth problem, not a
# service outage; user directive 2027-01-01).
#
# Timeouts: TASK_TIMEOUT (default 1800s) bounds one task's poll loop;
# SCENARIO_TIMEOUT (default 900s) is the hard per-scenario budget - poll loops
# are clamped to it and pytest/node run under `timeout`.
#
# Version pin (decision (a), 2027-01-01): STRICT_HEAD=1 means scope_guard ==
# clean: git diff --stat <EXPECTED_HEAD> -- backend packages AND git status
# --porcelain -- backend packages must both be empty (untracked leftovers do
# not show in diff). Full dirty list is recorded in summary/manifest anyway.
#
# Key handling (design v4 section 3.4 O3, smoke S7: the public gateway forwards
# to the loopback port, so the key is the ONLY guard): an explicit API_KEY /
# DOCUVISION_TRIAL_API_KEY is honoured; otherwise an EPHEMERAL key (48 hex) is
# generated per round, injected into the server process and the UI leg through
# their environment only, never logged, never written, gone with the processes.
# summary.txt records api_key_set=ephemeral|provided|none (never the value).
# X-API-Key header only, never ?key=.
#
# Round ergonomics (design v4 section 4): the container cannot power off, so
# the plan phase prints an ESTIMATE banner for the platform auto-shutdown timer
# (cloud_estimate.py -> estimate.json); per-scenario elapsed_seconds go into
# summary.txt so the next estimate can tighten from history. After the judge
# loop cloud_triage.py extracts the failure scene (triage.md/.json inside the
# bundle). The EXIT trap writes OUT_DIR/SUITE_DONE LAST, after tar + upload:
# present => the round reached its end; missing => the round was cut off.
#
# Artifacts: <OUT>/<scenario>/fixture<j>_run<r>/{result.json,proofpack.zip,
# analyze_submit.json} + plan.tsv + summary.txt + estimate.json + triage.md/.json
# + manifest.json (lists summary.txt) + suite_*.tar.gz + upload_verify.json /
# cos_upload.txt (COS_UPLOAD=1: tarball + up to COS_MAX_SCREENSHOTS png, via
# cos_put_verify.py = SDK ETag-vs-MD5 or coscmd fallback) + SUITE_DONE (post-exit).
# Never powers off the machine (the platform auto-shutdown timer is the operator's concern).
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SPEC="${SPEC:-$SCRIPT_DIR/scenario_specs/p063.json}"
VENV_DIR="${VENV_DIR-$HOME/docuvision_env}"
REPO_DIR="${REPO_DIR:-}"
OUT_DIR="${OUT_DIR:-}"
RUN_ID="${RUN_ID:-suite_$(date +%Y%m%d_%H%M%S)}"
EXPECTED_HEAD="${EXPECTED_HEAD:-}"
STRICT_HEAD="${STRICT_HEAD:-1}"
API_KEY="${API_KEY:-${DOCUVISION_TRIAL_API_KEY:-}}"
PORT="${PORT:-8000}"
SCENARIO_TIMEOUT="${SCENARIO_TIMEOUT:-900}"
TASK_TIMEOUT="${TASK_TIMEOUT:-1800}"
RUN_UI="${RUN_UI:-0}"
COS_UPLOAD="${COS_UPLOAD:-0}"
COS_PREFIX="${COS_PREFIX:-}"
COS_MAX_SCREENSHOTS="${COS_MAX_SCREENSHOTS:-3}"
SCENARIO_DRY="${SCENARIO_DRY:-0}"
SUITE_FAIL_FAST="${SUITE_FAIL_FAST:-1}"
SUITE_TRIAGE="${SUITE_TRIAGE:-1}"
EST_HISTORY="${EST_HISTORY:-}"
EST_TAR_MB="${EST_TAR_MB:-3}"
GUARD_PATHS="backend packages"
START_CMD="${START_CMD:-}"

log() { echo "[suite] $*"; }
die() { echo "[suite][FATAL] $*" >&2; exit 1; }
die_auth() { echo "[suite][FATAL][AUTH-DENIED] $*" >&2; exit 8; }
# Provisional python for the --self-test path; re-resolved AFTER venv activation
# (a PATH captured pre-activation would pin START_CMD to the system interpreter).
PY="$(command -v python3 || command -v python)" || die "python not found"
# MSYS/git-bash path normalization (no-op on Linux): give Windows Python / NTFS
# tools a mixed form (D:/...) instead of the POSIX form (/d/...)
if command -v cygpath >/dev/null 2>&1; then
  SCRIPT_DIR="$(cygpath -m "$SCRIPT_DIR")"
  SPEC="$(cygpath -m "$SPEC")"
fi

# 48 hex chars (24 bytes). openssl first (design wording), python secrets as the
# fallback because PY is always resolved; shared with --self-test.
gen_ephemeral_key() {
  if command -v openssl >/dev/null 2>&1; then openssl rand -hex 24
  else "$PY" -c "import secrets; print(secrets.token_hex(24))"; fi
}

# ---- scope_guard (shared with --self-test) ----------------------------------
# Returns 0 = clean. Guards tracked diffs AND untracked leftovers under the
# guarded paths; prints a one-line reading for the summary.
scope_guard_check() {  # $1 = base head; GUARD_PATHS = space-separated paths
  local base="$1" out
  out="$(git diff --stat "$base" -- $GUARD_PATHS 2>/dev/null)"
  if [ -n "$out" ]; then
    echo "scope_guard=DIRTY_DIFF"; git diff --stat "$base" -- $GUARD_PATHS | head -20 >&2
    return 1
  fi
  out="$(git status --porcelain -- $GUARD_PATHS 2>/dev/null)"
  if [ -n "$out" ]; then
    echo "scope_guard=DIRTY_PORCELAIN"; git status --porcelain -- $GUARD_PATHS | head -20 >&2
    return 1
  fi
  echo "scope_guard=CLEAN"
  return 0
}

# ---- --self-test --------------------------------------------------------------
SELF_TEST=0
for arg in "$@"; do
  case "$arg" in
    --self-test) SELF_TEST=1 ;;
    -h|--help) sed -n '2,/^set -uo pipefail/p' "$0" | head -n -1; exit 0 ;;
    *) die "unknown arg: $arg" ;;
  esac
done

if [ "$SELF_TEST" = "1" ]; then
  bash -n "$0" || die "bash -n failed"
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  ok=0; total=0
  assert_guard() {  # $1=label $2=expect-clean(0/1) $3=setup-cmds
    total=$((total + 1))
    ( cd "$TMP/repo" && eval "$3" ) >/dev/null 2>&1
    reading="$(cd "$TMP/repo" && scope_guard_check HEAD)"
    rc=$?
    if [ "$rc" = "$2" ]; then ok=$((ok + 1)); else
      echo "[suite][SELFTEST-FAIL] $label: rc=$rc reading=$reading" >&2
    fi
  }
  git init -q "$TMP/repo"
  ( cd "$TMP/repo" \
    && git -c user.email=t@t -c user.name=t commit --allow-empty -q -m init \
    && mkdir -p backend/app packages docs && echo x > backend/app/mod.py \
    && echo x > packages/lib.py && echo x > docs/note.md \
    && git add -A && git -c user.email=t@t -c user.name=t commit -q -m base )
  assert_guard "clean tree -> rc 0" 0 "true"
  assert_guard "tracked diff in backend -> rc 1" 1 "echo y >> backend/app/mod.py"
  assert_guard "untracked leftover in backend -> rc 1" 1 \
    "git checkout -q -- backend/app/mod.py && echo stale > backend/app/stale.pyc"
  assert_guard "untracked leftover in packages -> rc 1" 1 \
    "rm -f backend/app/stale.pyc && echo stale > packages/stale.tmp"
  assert_guard "dirt outside guard paths does not block -> rc 0" 0 \
    "rm -f packages/stale.tmp && echo y >> docs/note.md && echo z > TEMP_junk.txt"
  # spec parse: S2 disabled scenario present; rotated fixture SUPPLIED (49de1eb
  # supplied sample-invoice-rot180.png so the fail-closed gate is exercisable; the
  # earlier "path is None" assertion went stale -- red from 49de1eb to e5381c9).
  # Null-path handling is covered by the nested DRY spec below.
  total=$((total + 1))
  if "$PY" - "$SPEC" <<'PYEOF'
import json, sys
spec = json.load(open(sys.argv[1], encoding="utf-8"))
names = [s["name"] for s in spec["scenarios"]]
assert "S2-golden-ratchet" in names and "S3-ui-default-off" in names
s2 = next(s for s in spec["scenarios"] if s["name"] == "S2-golden-ratchet")
assert s2.get("enabled") is False and s2.get("skip_reason")
s1 = next(s for s in spec["scenarios"] if s["name"] == "S1-flag-on-fixtures")
rot = [f for f in s1["fixtures"] if f.get("fixture_class") == "rotated"]
assert rot and rot[0].get("path")   # rotated gate exercisable (fixture supplied 2027-01-01)
assert spec["scope_guard"]["paths"] == ["backend", "packages"]
PYEOF
  then ok=$((ok + 1)); else echo "[suite][SELFTEST-FAIL] spec parse" >&2; fi
  # ephemeral key (design v4 O3): 48 hex, fresh per call
  total=$((total + 1))
  k1="$(gen_ephemeral_key)"; k2="$(gen_ephemeral_key)"
  if [[ "$k1" =~ ^[0-9a-f]{48}$ && "$k2" =~ ^[0-9a-f]{48}$ && "$k1" != "$k2" ]]; then
    ok=$((ok + 1))
  else
    echo "[suite][SELFTEST-FAIL] ephemeral key shape/entropy" >&2
  fi
  # spec templates (design v4 7.2): four files, every one parses, carries _guide,
  # and every enabled scenario carries est_seconds (section 6.2 rule 6)
  total=$((total + 1))
  if "$PY" - "$SCRIPT_DIR/scenario_specs/_templates" <<'PYEOF'
import json, os, sys
d = sys.argv[1]
names = sorted(n for n in os.listdir(d) if n.endswith(".json"))
assert names == ["analyze.json", "pytest.json", "suite.json", "ui.json"], names
kinds = set()
for n in names:
    spec = json.load(open(os.path.join(d, n), encoding="utf-8"))
    assert "_guide" in spec, n
    scs = spec["scenarios"] if "scenarios" in spec else [spec]
    for sc in scs:
        kinds.add(sc["kind"])
        assert sc.get("name") and sc.get("kind") in ("analyze", "ui", "pytest"), (n, sc)
        if sc.get("enabled", True):
            assert isinstance(sc.get("est_seconds"), int) and sc["est_seconds"] > 0, (n, sc["name"])
assert kinds == {"analyze", "ui", "pytest"}, kinds
PYEOF
  then ok=$((ok + 1)); else echo "[suite][SELFTEST-FAIL] spec templates" >&2; fi
  # nested DRY run against a temp repo: plan.tsv must be LF-only (a CR on the
  # last column broke `runs`) and summary.txt must carry a verdict line for
  # EVERY scenario (disabled one included); the DRY path must also write the
  # SUITE_DONE sentinel (exit=0) and estimate.json + the ESTIMATE banner
  total=$((total + 1))
  mkdir -p "$TMP/repo/backend/app"
  echo x > "$TMP/repo/backend/app/main.py"
  ( cd "$TMP/repo" && git add -A && git -c user.email=t@t -c user.name=t commit -q -m main )
  pin="$( cd "$TMP/repo" && git rev-parse --short HEAD )"
  cat > "$TMP/spec.json" <<SPECEOF
{"pinned_head": "$pin", "scope_guard": {"paths": ["backend", "packages"]},
 "scenarios": [
   {"name": "S0", "kind": "analyze", "enabled": true, "runs": 2,
    "fixtures": [{"path": null, "document_type": "invoice", "fixture_class": "rotated"}]},
   {"name": "S2-off", "kind": "pytest", "enabled": false, "skip_reason": "SKIPPED-T0 smoke"}]}
SPECEOF
  if VENV_DIR= REPO_DIR="$TMP/repo" SPEC="$TMP/spec.json" OUT_DIR="$TMP/dry" RUN_ID=selftest_dry \
      API_KEY= DOCUVISION_TRIAL_API_KEY= SCENARIO_DRY=1 bash "$0" >"$TMP/dry.log" 2>&1; then
    if "$PY" - "$TMP/dry/plan.tsv" "$TMP/dry/summary.txt" "$TMP/dry/SUITE_DONE" \
              "$TMP/dry/estimate.json" "$TMP/dry.log" <<'PYEOF'
import json, sys
raw = open(sys.argv[1], "rb").read()
assert b"\r" not in raw, "CR found in plan.tsv"
rows = [ln.split("\t") for ln in raw.decode("utf-8").splitlines()]
sc = [r for r in rows if r[0] == "SC"]
assert any(r[1] == "S0" and r[4] == "2" for r in sc), "runs column missing"
assert any(r[:3] == ["FX", "S0", "1"] and r[3] == "-" for r in rows), "null-path fixture must map to '-'"
summ = open(sys.argv[2], encoding="utf-8").read()
assert "S0=NOT-RUN (dry run)" in summ, "S0 verdict line missing"
assert "S2-off=SKIPPED-T0" in summ, "disabled scenario verdict line missing"
assert "api_key_set=none (dry run)" in summ and "fail_fast=1" in summ, "summary must record key source + fail_fast"
done = open(sys.argv[3], encoding="utf-8").read()
assert "run_id=selftest_dry" in done and "exit=0" in done and "tarball=none" in done, "SUITE_DONE shape"
est = json.load(open(sys.argv[4], encoding="utf-8"))
by = {s["name"]: s for s in est["scenarios"]}
assert by["S0"]["est_seconds"] == 60, "null-path analyze -> startup only (60s)"
assert by["S2-off"]["est_seconds"] == 0 and by["S2-off"]["source"] == "disabled"
assert est["recommended_timer_minutes"] % 5 == 0 and est["recommended_timer_minutes"] >= 15, "timer rounding"
assert "ESTIMATE:" in open(sys.argv[5], encoding="utf-8", errors="replace").read(), "banner not printed"
assert "api_key=none (dry run)" in open(sys.argv[5], encoding="utf-8", errors="replace").read(), "key source log line"
PYEOF
    then ok=$((ok + 1)); else echo "[suite][SELFTEST-FAIL] plan/summary contract" >&2; fi
  else
    echo "[suite][SELFTEST-FAIL] nested DRY run failed (see $TMP/dry.log)" >&2
  fi
  echo "[suite][SELFTEST] $ok/$total passed"
  [ "$ok" -eq "$total" ] || exit 1
  exit 0
fi

# ---- 0) venv + repo -----------------------------------------------------------
if [ -n "$VENV_DIR" ] && [ -f "$VENV_DIR/bin/activate" ]; then
  # shellcheck disable=SC1091
  source "$VENV_DIR/bin/activate"
  log "venv activated: $VENV_DIR"
  PY="$(command -v python3 || command -v python)" || die "python not found after venv activation"
  log "PY=$PY (resolved after venv activation)"
fi
if [ -z "$REPO_DIR" ]; then
  d="$SCRIPT_DIR"
  while [ "$d" != "/" ]; do
    [ -f "$d/backend/app/main.py" ] && REPO_DIR="$d" && break
    d="$(dirname "$d")"
  done
fi
[ -n "$REPO_DIR" ] || die "repo not found; set REPO_DIR=/path/to/DocuVision"
[ -f "$SPEC" ] || die "spec not found: $SPEC"
cd "$REPO_DIR" || die "cannot cd $REPO_DIR"
[ -n "$START_CMD" ] || START_CMD="$PY -m uvicorn app.main:app --host 0.0.0.0 --port $PORT"
[ -n "$OUT_DIR" ] || OUT_DIR="$REPO_DIR/test_data/local/scenario_suite/$RUN_ID"
mkdir -p "$OUT_DIR" || die "cannot create OUT_DIR=$OUT_DIR"
if command -v cygpath >/dev/null 2>&1; then
  REPO_DIR="$(cygpath -m "$REPO_DIR")"
  OUT_DIR="$(cygpath -m "$OUT_DIR")"
fi
PID_FILE="$OUT_DIR/.server.pid"

# ---- 1) version pin (scope_guard mode) ----------------------------------------
HEAD_NOW="$(git rev-parse --short HEAD)"
[ -n "$EXPECTED_HEAD" ] || EXPECTED_HEAD="$("$PY" -c "import json;print(json.load(open('$SPEC',encoding='utf-8'))['pinned_head'])")"
[ -n "$EXPECTED_HEAD" ] || die "EXPECTED_HEAD empty and spec has no pinned_head"
git cat-file -e "${EXPECTED_HEAD}^{commit}" 2>/dev/null \
  || die "EXPECTED_HEAD=$EXPECTED_HEAD not present locally (shallow clone? git fetch --unshallow)"
GUARD_READING="$(scope_guard_check "$EXPECTED_HEAD")" || {
  log "$GUARD_READING"
  die "scope_guard dirty (diff or untracked leftovers under $GUARD_PATHS).
  fix: git checkout -- <paths>; remove untracked leftovers; NEVER set EXPECTED_HEAD= to bypass"
}
log "HEAD=$HEAD_NOW EXPECTED_HEAD=$EXPECTED_HEAD STRICT_HEAD=$STRICT_HEAD $GUARD_READING"
FULL_DIRTY="$(git status --porcelain)"
[ -n "$FULL_DIRTY" ] && log "full dirty snapshot recorded ($(printf '%s\n' "$FULL_DIRTY" | wc -l) entries; non-guard dirt is non-fatal)"
# ---- 1b) API key: ephemeral by default (design v4 section 3.4 O3) -----------------
# Explicit API_KEY / DOCUVISION_TRIAL_API_KEY wins; otherwise a fresh key per
# round. Only the SOURCE is ever recorded (summary api_key_set=..., log line).
if [ -n "$API_KEY" ]; then API_KEY_SOURCE="provided"
elif [ "$SCENARIO_DRY" = "1" ]; then API_KEY_SOURCE="none (dry run)"
else API_KEY="$(gen_ephemeral_key)"; API_KEY_SOURCE="ephemeral"; fi
log "api_key=$API_KEY_SOURCE"
BASE_URL="http://127.0.0.1:$PORT"
AUTH_ARGS=()
[ -n "$API_KEY" ] && AUTH_ARGS=(-H "X-API-Key: $API_KEY")
AUTH=("${AUTH_ARGS[@]+${AUTH_ARGS[@]}}")   # safe expansion under set -u when empty

# ---- server lifecycle ----------------------------------------------------------
stop_server() {  # $1="force" also reaps orphan uvicorn processes (before start)
  if [ -f "$PID_FILE" ]; then
    local pid; pid="$(cat "$PID_FILE")"
    kill "$pid" 2>/dev/null; sleep 2; kill -9 "$pid" 2>/dev/null
    rm -f "$PID_FILE"
  fi
  if [ "${1:-}" = "force" ]; then
    pkill -f "uvicorn app.main:app" 2>/dev/null && sleep 2
  fi
  return 0
}
write_suite_done() {  # $1 = exit code captured by the trap; written LAST (after tar + upload)
  [ -n "${OUT_DIR:-}" ] && [ -d "$OUT_DIR" ] || return 0
  printf 'run_id=%s\nexit=%s\nts=%s\ntarball=%s\napi_key=%s\n' \
    "${RUN_ID:-}" "${1:-1}" "$(date -Iseconds)" "${TARBALL:-none}" "${API_KEY_SOURCE:-unknown}" \
    > "$OUT_DIR/SUITE_DONE"
}
trap 'rc=$?; stop_server; write_suite_done "$rc"' EXIT

wait_up() {
  local code
  for _ in $(seq 1 120); do
    code="$(curl -s -o /dev/null -w '%{http_code}' "${AUTH[@]}" "$BASE_URL/api/v1/health" 2>/dev/null || true)"
    case "$code" in 200|401) log "server responding (health=$code; 401 = auth-required, NOT down)"; return 0 ;; esac
    sleep 2
  done
  return 1
}

start_server() {  # $1=scenario_dir ; returns 0 up / 1 not up (caller records ABORTED)
  stop_server force
  local env_cmd=(env) u k v
  for u in $UNSET_LIST; do env_cmd+=(-u "$u"); done
  while IFS=$'\t' read -r k v; do
    [ -n "${k:-}" ] && env_cmd+=("$k=$v")
  done < "$SET_LIST"
  # the key reaches the server through its environment (TrialAuthMiddleware reads
  # DOCUVISION_TRIAL_API_KEY, backend/app/core/config.py), never through argv
  # where `ps` could show it; the export lives in this subshell only
  ( export DOCUVISION_TRIAL_API_KEY="$API_KEY"
    cd "$REPO_DIR/backend" && nohup "${env_cmd[@]}" $START_CMD > "$1/server.log" 2>&1 \
      & echo $! > "$PID_FILE" )
  wait_up || { echo "[suite] server not responding in 240s (tail: $(tail -5 "$1/server.log"))" >&2; return 1; }
}

http_get() {  # $1=path $2=out_file ; echoes http code ("000" on transport failure)
  curl -s -o "$2" -w '%{http_code}' "${AUTH[@]}" "$BASE_URL$1" 2>/dev/null || true
}

auth_preflight() {  # 0 ok / 8 auth denied / 1 unexpected ; never trusts a 200-less probe
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' "${AUTH[@]}" "$BASE_URL/api/v1/engines" 2>/dev/null || true)"
  case "$code" in
    200) return 0 ;;
    401|403) echo "[suite][auth] preflight FAILED: /api/v1/engines -> HTTP $code (missing/wrong key; check DOCUVISION_TRIAL_API_KEY/API_KEY)" >&2; return 8 ;;
    *) echo "[suite][auth] preflight unexpected: /api/v1/engines -> HTTP ${code:-000}" >&2; return 1 ;;
  esac
}

analyze_submit() {  # $1=fixture(abs) $2=doc_type $3=run_dir ; echoes task_id
  # NOTE: runs inside $( ) - `die`/`exit` here would only kill the subshell and
  # let the caller continue with an empty task_id; the caller checks rc.
  # Raw response + HTTP status are kept as evidence (analyze_submit.json).
  local status task_id
  status="$(curl -s -o "$3/analyze_submit.json" -w '%{http_code}' \
    -X POST "$BASE_URL/api/v1/analyze" "${AUTH[@]}" \
    -F "file=@$1" -F "enable_kie=true" -F "enable_layout=true" -F "document_type=$2" || true)"
  task_id="$("$PY" -c "import json,sys
try:
    print(json.load(open(sys.argv[1], encoding='utf-8')).get('task_id',''))
except Exception:
    print('')" "$3/analyze_submit.json" 2>/dev/null || true)"
  if [ -z "$task_id" ]; then
    echo "[suite][analyze] submit failed: http=${status:-000} body=$(head -c 200 "$3/analyze_submit.json" 2>/dev/null)" >&2
    case "$status" in 401|403)
      echo "[suite][analyze] HTTP $status = auth problem (check DOCUVISION_TRIAL_API_KEY), not a service outage" >&2
      return 2 ;; esac
    return 1
  fi
  echo "$task_id"
}

_fetch_part() {  # $1=task $2=endpoint (result|proofpack) $3=dest ; 0 ok / 1 http error / 2 auth
  local code tmp="$3.tmp"
  code="$(http_get "/api/v1/tasks/$1/$2" "$tmp")"
  case "$code" in
    200) mv -f "$tmp" "$3"; return 0 ;;
    401|403) echo "[suite][collect] $2 fetch auth denied: http=$code" >&2; return 2 ;;
    *) echo "[suite][collect] $2 fetch failed: http=${code:-000} (body kept in $tmp; scene kept)" >&2; return 1 ;;
  esac
}

analyze_collect() {  # $1=task_id $2=run_dir ; 0 ok / 1 failed-or-timeout / 2 auth
  local status="" deadline code arc
  deadline=$((SECONDS + TASK_TIMEOUT))
  if [ -n "${SC_DEADLINE:-}" ] && [ "$SC_DEADLINE" -lt "$deadline" ]; then deadline="$SC_DEADLINE"; fi
  while [ "$SECONDS" -lt "$deadline" ]; do
    code="$(http_get "/api/v1/tasks/$1" "$2/task_status.json")"
    case "$code" in
      401|403) echo "[suite][collect] task poll auth denied: http=$code" >&2; return 2 ;;
      200) status="$("$PY" -c "import json,sys
try:
    print(json.load(open(sys.argv[1], encoding='utf-8')).get('status',''))
except Exception:
    print('')" "$2/task_status.json" 2>/dev/null || true)"
           case "$status" in completed|succeeded) break ;; failed|cancelled)
             echo "[suite][collect] task $1 ended with status=$status (scene kept in $2)" >&2
             return 1 ;; esac ;;
      *) : ;;
    esac
    sleep 5
  done
  if [ "$status" != "completed" ] && [ "$status" != "succeeded" ]; then
    echo "[suite][collect] poll timeout/limit for task $1 (scene kept in $2)" >&2
    return 1
  fi
  _fetch_part "$1" result "$2/result.json"; arc=$?
  [ "$arc" = "0" ] || return "$arc"
  _fetch_part "$1" proofpack "$2/proofpack.zip"; arc=$?
  [ "$arc" = "0" ] || return "$arc"
  return 0
}

run_analyze_scenario() {  # $1=name $2=SDIR $3=runs ; 0 ok / 1 abort / 8 auth
  local name="$1" sdir="$2" runs_n="$3" arc task_id
  start_server "$sdir" || return 1
  auth_preflight; arc=$?
  if [ "$arc" != "0" ]; then stop_server; return "$arc"; fi
  while IFS=$'\t' read -r tag3 sname idx fpath dtype fclass; do
    [ "$tag3" = "FX" ] && [ "$sname" = "$name" ] || continue
    if [ "$fpath" = "-" ]; then
      echo "fixture not provided ($fclass) -> NOT-OBTAINED by design" > "$sdir/.fx${idx}_missing"
      log "fixture $idx ($fclass) absent -> judge will report NOT-OBTAINED for its checks"
      continue
    fi
    if [ ! -f "$REPO_DIR/$fpath" ]; then
      echo "[suite] fixture missing: $REPO_DIR/$fpath" >&2; stop_server; return 1
    fi
    for r in $(seq 1 "$runs_n"); do
      RDIR="$sdir/fixture${idx}_run${r}"; mkdir -p "$RDIR"
      task_id="$(analyze_submit "$REPO_DIR/$fpath" "$dtype" "$RDIR")"; arc=$?
      if [ "$arc" != "0" ]; then
        stop_server; [ "$arc" = "2" ] && return 8; return 1
      fi
      log "fixture $idx ($fclass) run $r/$runs_n task_id=$task_id"
      analyze_collect "$task_id" "$RDIR"; arc=$?
      if [ "$arc" != "0" ]; then
        stop_server; [ "$arc" = "2" ] && return 8; return 1
      fi
    done
  done < "$PLAN_FILE"
  stop_server
  return 0
}

run_ui_scenario() {  # $1=SDIR ; 0 delegated/ran (judge decides) / 8 auth / 1 abort
  local sdir="$1" arc rc
  if [ "$RUN_UI" != "1" ] || ! command -v node >/dev/null 2>&1; then
    echo "delegated: run cloud_ui_verify.mjs locally (RUN_UI=1 needs node+playwright)" > "$sdir/DELEGATED"
    log "UI leg delegated to operator (RUN_UI=0 or node missing)"
    return 0
  fi
  start_server "$sdir" || return 1
  auth_preflight; arc=$?
  if [ "$arc" != "0" ]; then stop_server; return "$arc"; fi
  # backend has no root route: only the /frontend static directory is mounted
  # (backend/app/main.py:123-125), so the UI base-url must carry
  # /frontend/index.html (smoke record S6, 2027-01-02: root path -> #fileInput
  # timeout on a 404 JSON page)
  # node's stdout/stderr is kept in the scene (ui_stdout.txt) so the WAIT_NOTE
  # line survives for triage; the key travels by env only and the mjs never
  # logs it. pipefail is on, so PIPESTATUS[0] is the node/timeout status.
  env DOCUVISION_TRIAL_API_KEY="$API_KEY" timeout "$SCENARIO_TIMEOUT" \
    node "$SCRIPT_DIR/cloud_ui_verify.mjs" --base-url "$BASE_URL/frontend/index.html" \
      --api-key-env DOCUVISION_TRIAL_API_KEY --out-dir "$sdir" --expect default-off 2>&1 \
      | tee "$sdir/ui_stdout.txt"
  rc=${PIPESTATUS[0]}
  stop_server
  case "$rc" in
    0|1|7|124) return 0 ;;   # judge reads ui_g5_readings.json (124 = killed -> NOT-OBTAINED)
    8) return 8 ;;
    *) echo "[suite][ui] node exited $rc (config/launch failure)" >&2; return 1 ;;
  esac
}

# ---- 2) parse spec into a plan (python parses ONLY; judging lives in judge) ----
PLAN_FILE="$OUT_DIR/plan.tsv"
"$PY" - "$SPEC" "$PLAN_FILE" <<'PYEOF'
import json, sys
spec, out = json.load(open(sys.argv[1], encoding="utf-8")), sys.argv[2]
lines = []
for sc in spec["scenarios"]:
    name, kind = sc["name"], sc["kind"]
    enabled = "1" if sc.get("enabled", True) else "0"
    runs = sc.get("runs", 1)
    lines.append("SC\t%s\t%s\t%s\t%s" % (name, kind, enabled, runs))
    for var in sc.get("env_unset", []):
        lines.append("ENVU\t%s\t%s" % (name, var))
    for k, v in (sc.get("env_set") or {}).items():
        lines.append("ENVS\t%s\t%s\t%s" % (name, k, v))
    for i, fx in enumerate(sc.get("fixtures", []), start=1):
        lines.append("FX\t%s\t%d\t%s\t%s\t%s" % (
            name, i, fx.get("path") or "-", fx.get("document_type", "auto"),
            fx.get("fixture_class", "unclassified")))
# newline="\n" keeps the TSV LF-terminated on Windows too: text-mode CRLF left a
# trailing CR on the last column (runs="2\r" -> `seq` failed, env values broke).
open(out, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
PYEOF
[ -s "$PLAN_FILE" ] || die "spec plan generation failed"

# ---- 2b) duration estimate (design v4 section 4.2) --------------------------------
# spec est_seconds / kind defaults (+ optional history P90 from EST_HISTORY, a
# previous summary.txt) -> estimate.json + one banner line telling the operator
# what to set the platform auto-shutdown timer to. Non-fatal on failure.
ESTIMATE_FILE="$OUT_DIR/estimate.json"
ESTIMATE_OUT="$("$PY" "$SCRIPT_DIR/cloud_estimate.py" --spec "$SPEC" --out "$ESTIMATE_FILE" \
    ${EST_HISTORY:+--history "$EST_HISTORY"} --tar-mb "$EST_TAR_MB" --banner 2>&1)"; erc=$?
if [ "$erc" = "0" ]; then
  printf '%s\n' "$ESTIMATE_OUT" | grep '^ESTIMATE:' || log "estimate written to $ESTIMATE_FILE (banner line missing)"
else
  log "WARN: estimate failed (rc=$erc, non-fatal): $ESTIMATE_OUT"
fi

# ---- 3) execute scenarios serially ---------------------------------------------
declare -A SCENARIO_VERDICT=()
declare -A ELAPSED_BY=()
SCENARIO_ORDER=()
SUITE_EXIT=0
TARBALL=""

while IFS=$'\t' read -r tag name kind enabled runs; do
  [ "$tag" = "SC" ] || continue
  SCENARIO_ORDER+=("$name")
  SDIR="$OUT_DIR/$name"; mkdir -p "$SDIR"
  log "=== scenario $name (kind=$kind enabled=$enabled runs=$runs) ==="
  if [ "$enabled" != "1" ]; then
    echo "SKIPPED-T0 (disabled in spec)" > "$SDIR/skip_note.txt"
    SCENARIO_VERDICT["$name"]="SKIPPED-T0"
    log "disabled in spec -> SKIPPED-T0 recorded"
    continue
  fi
  UNSET_LIST=""; SET_LIST="$SDIR/env.set"; : > "$SET_LIST"
  while IFS=$'\t' read -r tag2 a2 b2 c2; do
    case "$tag2" in
      ENVU) [ "$a2" = "$name" ] && UNSET_LIST="$UNSET_LIST $b2" ;;
      ENVS) [ "$a2" = "$name" ] && printf '%s\t%s\n' "$b2" "$c2" >> "$SET_LIST" ;;
    esac
  done < "$PLAN_FILE"
  if [ "$SCENARIO_DRY" = "1" ]; then
    SCENARIO_VERDICT["$name"]="NOT-RUN (dry run)"
    log "DRY: stop_server; start_server(env -u:$UNSET_LIST + $(paste -sd, "$SET_LIST")) @ $SDIR"
    continue
  fi
  SC_START=$SECONDS
  SC_DEADLINE=$((SECONDS + SCENARIO_TIMEOUT))
  arc=0
  if [ "$kind" = "analyze" ]; then
    run_analyze_scenario "$name" "$SDIR" "$runs"; arc=$?
  elif [ "$kind" = "pytest" ]; then
    ( cd "$REPO_DIR/backend" && timeout "$SCENARIO_TIMEOUT" \
        env -u KIE_VERIFICATION_ENABLED -u DOCUVISION_KIE_VERIFICATION_ENABLED \
        $("$PY" -c "import json;s=[x for x in json.load(open('$SPEC',encoding='utf-8'))['scenarios'] if x['name']=='$name'][0];print(s['cmd'])") \
        > "$SDIR/pytest_output.txt" 2>&1 )
    echo "$?" > "$SDIR/pytest_rc.txt"
  elif [ "$kind" = "ui" ]; then
    run_ui_scenario "$SDIR"; arc=$?
  else
    die "unknown scenario kind: $kind"
  fi
  ELAPSED=$((SECONDS - SC_START))
  ELAPSED_BY["$name"]="$ELAPSED"   # -> summary elapsed_seconds:<name>=<n> (next round's estimate history)
  if [ "$arc" != "0" ]; then
    SCENARIO_VERDICT["$name"]="ABORTED (rc=$arc)"
    log "scenario $name ABORTED (rc=$arc, ${ELAPSED}s); scene kept in $SDIR"
    SUITE_EXIT=$([ "$arc" = "8" ] && echo 8 || echo 1)
    break
  fi
  if [ "$ELAPSED" -gt "$SCENARIO_TIMEOUT" ]; then
    log "note: scenario took ${ELAPSED}s > SCENARIO_TIMEOUT=${SCENARIO_TIMEOUT}s (poll loops/pytest/node were bounded individually)"
  fi
  log "judge -> $name"
  JUDGE_OUT="$("$PY" "$SCRIPT_DIR/scenario_judge.py" --spec "$SPEC" --scenario "$name" \
    --dir "$SDIR" --run-id "$RUN_ID" --head "$HEAD_NOW" \
    --expected-head "$EXPECTED_HEAD" --strict-head "$STRICT_HEAD" \
    --scope-guard "$GUARD_READING" --out "$SDIR/readings.json")"
  JRC=$?
  SCENARIO_VERDICT["$name"]="$(printf '%s' "$JUDGE_OUT" | "$PY" -c "import sys,json;print(json.load(sys.stdin)['verdict'])" 2>/dev/null || echo UNKNOWN)"
  log "scenario $name verdict=${SCENARIO_VERDICT[$name]} (judge exit=$JRC, ${ELAPSED}s)"
  if [ "$JRC" = "1" ]; then
    SUITE_EXIT=1
    if [ "$SUITE_FAIL_FAST" = "0" ]; then
      log "FAIL recorded (scene kept in $SDIR); SUITE_FAIL_FAST=0 -> continuing (no retry, no criteria relaxation)"
    else
      log "FAIL-FAST: FAIL verdict, scene kept in $SDIR; no retry, no criteria relaxation (SUITE_FAIL_FAST=0 keeps going)"
      break
    fi
  elif [ "$JRC" = "7" ]; then
    log "BLOCKED (exit 7): missing artifacts recorded as NOT-OBTAINED, not faked; continuing (fail-fast is for FAIL only)"
    if [ "$SUITE_EXIT" = "0" ]; then SUITE_EXIT=7; fi
  elif [ "$JRC" != "0" ]; then
    log "unexpected judge exit $JRC; stopping"
    SUITE_EXIT=$JRC
    break
  fi
done < "$PLAN_FILE"

# ---- 4) summary + triage + manifest + tar (+ optional COS upload) ---------------
SUMMARY="$OUT_DIR/summary.txt"
{
  echo "scenario suite (T2) machine summary"
  echo "run_id=$RUN_ID HEAD=$HEAD_NOW EXPECTED_HEAD=$EXPECTED_HEAD STRICT_HEAD=$STRICT_HEAD $GUARD_READING"
  echo "date=$(date -Iseconds) api_key_set=$API_KEY_SOURCE fail_fast=$SUITE_FAIL_FAST"
  if [ -s "$ESTIMATE_FILE" ]; then
    "$PY" -c "import json,sys;e=json.load(open(sys.argv[1],encoding='utf-8'));print('estimate_total_seconds=%d recommended_timer_minutes=%d'%(e['total_seconds'],e['recommended_timer_minutes']))" "$ESTIMATE_FILE"
  fi
  echo "--- scenario verdicts (plan order) ---"
  for k in "${SCENARIO_ORDER[@]}"; do
    echo "$k=${SCENARIO_VERDICT[$k]:-NOT-RUN (stopped earlier: fail-fast/abort)}"
  done
  echo "--- elapsed seconds per scenario (estimate history, design v4 section 4.2) ---"
  for k in "${SCENARIO_ORDER[@]}"; do
    [ -n "${ELAPSED_BY[$k]:-}" ] && echo "elapsed_seconds:$k=${ELAPSED_BY[$k]}"
  done
  echo "--- full dirty snapshot (non-fatal, informational) ---"
  printf '%s\n' "$FULL_DIRTY" | sed 's/^/  /'
  echo "--- plan ---"; cat "$PLAN_FILE"
} > "$SUMMARY"
if [ "$SCENARIO_DRY" = "1" ]; then
  log "DRY run complete: plan + estimate + summary written, nothing executed"
  exit 0
fi
# ---- 4b) triage (design v4 section 3.1): judge loop done, tar not yet built, so
# the extract travels inside the bundle. Best effort: a triage failure is logged
# and never masks SUITE_DONE / SUITE_EXIT. scope_guard is re-checked LAST inside.
if [ "$SUITE_TRIAGE" = "1" ]; then
  TRIAGE_OUT="$("$PY" "$SCRIPT_DIR/cloud_triage.py" --dir "$OUT_DIR" --repo-dir "$REPO_DIR" \
      --expected-head "$EXPECTED_HEAD" ${TRIAGE_CONTEXT:+--context "$TRIAGE_CONTEXT"} 2>&1)"; trc=$?
  if [ "$trc" = "0" ]; then log "triage -> $OUT_DIR/triage.md (+triage.json): $TRIAGE_OUT"
  else log "WARN: triage failed (rc=$trc, non-fatal): $TRIAGE_OUT"; fi
fi
MANIFEST="$OUT_DIR/manifest.json"
# manifest is built AFTER summary.txt + triage so both are covered by the sha list
"$PY" - "$OUT_DIR" "$MANIFEST" "$HEAD_NOW" "$EXPECTED_HEAD" "$GUARD_READING" <<'PYEOF'
import hashlib, json, os, sys
root, out, head, expected, guard = sys.argv[1:6]
files = []
for base, _dirs, names in os.walk(root):
    for n in names:
        if n in ("manifest.json", ".server.pid") or n.endswith(".tar.gz"):
            continue
        p = os.path.join(base, n)
        rel = os.path.relpath(p, root).replace(os.sep, "/")
        files.append({"name": rel, "size": os.path.getsize(p),
                      "sha256": hashlib.sha256(open(p, "rb").read()).hexdigest()})
files.sort(key=lambda f: f["name"])
json.dump({"head": head, "expected_head": expected, "scope_guard": guard,
           "files": files}, open(out, "w", encoding="utf-8"), indent=1)
print("manifest entries=%d" % len(files))
PYEOF
TARBALL="suite_${RUN_ID}_${HEAD_NOW}_$(date +%Y%m%d_%H%M%S).tar.gz"
# archive from OUTSIDE the tree with a RELATIVE archive name:
#  - inside the tree -> GNU tar exits 1 ("file changed as we read it"), masking SUITE_EXIT
#  - absolute Windows path ("C:/...") -> tar reads "C:" as a remote host (rsh)
TAR_TMPDIR="$(mktemp -d)" || die "cannot create tar temp dir"
( cd "$TAR_TMPDIR" && tar -czf "suite.tar.gz" -C "$OUT_DIR" --exclude="*.tar.gz" . ) \
  || die "tar failed"
mv "$TAR_TMPDIR/suite.tar.gz" "$OUT_DIR/$TARBALL" || die "cannot move tarball into $OUT_DIR"
rm -rf "$TAR_TMPDIR"
log "artifacts: $OUT_DIR ($TARBALL)"
COS_NOTE="$OUT_DIR/cos_upload.txt"
if [ "$COS_UPLOAD" = "1" ]; then
  # upload set = tarball + up to COS_MAX_SCREENSHOTS png (pointer-first, design
  # v4 7.1 / 10-B). cos_put_verify.py = SDK PutObject with ETag-vs-MD5, or the
  # coscmd fallback (unverified-etag), or B-NOT-OBTAINED when neither exists; it
  # writes upload_verify.json and the legacy cos_upload.txt (status=ok|
  # unverified-etag|upload-failed|B-NOT-OBTAINED + object= per file + reason=).
  UPLOAD_FILES=("$OUT_DIR/$TARBALL")
  while IFS= read -r png; do [ -n "$png" ] && UPLOAD_FILES+=("$png"); done \
    < <(find "$OUT_DIR" -maxdepth 2 -name '*.png' 2>/dev/null | sort | head -n "$COS_MAX_SCREENSHOTS")
  "$PY" "$SCRIPT_DIR/cos_put_verify.py" --prefix "$COS_PREFIX" --out "$OUT_DIR/upload_verify.json" \
      --note "$COS_NOTE" "${UPLOAD_FILES[@]}"; urc=$?
  case "$urc" in
    0) log "COS upload done: $COS_NOTE (status=ok means ETag==MD5 on every file; unverified-etag = coscmd fallback)" ;;
    7) log "COS upload NOT OBTAINED (no SDK, no coscmd, or no COS_PREFIX) -> recorded, not faked; evidence is NOT off the host" ;;
    *) log "COS upload FAILED (rc=$urc) -> recorded in $COS_NOTE; evidence may NOT be off the host" ;;
  esac
  log "COS outcome recorded in $COS_NOTE + upload_verify.json (post-tar, so not inside manifest.json)"
fi
log "=== suite done (SUITE_EXIT=$SUITE_EXIT) ==="
exit "$SUITE_EXIT"
