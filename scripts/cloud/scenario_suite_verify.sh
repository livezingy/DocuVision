#!/usr/bin/env bash
# =============================================================================
# scenario_suite_verify.sh -- unified multi-scenario cloud orchestrator (T2)
#
# Source of truth: scripts/cloud/scenario_specs/p063.json (frozen criteria) +
# scripts/cloud/README.md (section "统一场景总控 T2"). Skeleton per
# docs/R&D/runs/cloud-test-orchestration-20261231.md section 3 (local only):
# per scenario: stop_server -> start_server(env -u/env_set) -> wait_up ->
# run -> collect -> judge -> stop_server; fail fast on FAIL (judge exit 1) only -
# BLOCKED (judge exit 7, artifacts missing) is recorded as NOT-OBTAINED and the
# next scenario still runs; keep the scene, no retry. Each fixture executes
# `runs` repetitions -> fixture<j>_run<r>/ as declared in the spec.
#
# Usage (Cloud Studio GPU / Linux, from scripts/cloud/):
#   bash scenario_suite_verify.sh                       # pinned via spec
#   EXPECTED_HEAD=f94a387 bash scenario_suite_verify.sh # override pin
#   bash scenario_suite_verify.sh --self-test           # local mock self-test
#   SCENARIO_DRY=1 bash scenario_suite_verify.sh        # print plan, execute nothing
#
# Version pin (decision (a), 2027-01-01): STRICT_HEAD=1 no longer means
# "HEAD == literal"; it means scope_guard == clean, i.e.
#   1) git diff --stat <EXPECTED_HEAD> -- backend packages  -> empty
#   2) git status --porcelain -- backend packages           -> empty
#      (untracked leftovers do NOT show in diff - they must be caught here,
#       user directive 2027-01-01)
# The FULL dirty list (git status --porcelain) is recorded into the summary
# and manifest regardless; dirt outside the guarded paths does not stop the
# suite (framework scripts/docs/TEMP are expected to be dirty on this branch).
#
# Key handling: X-API-Key header only, never ?key=. Key is read from the
# DOCUVISION_TRIAL_API_KEY env var; it is never logged or written to files.
# Artifacts: <OUT>/<run_id>/<HEAD>/<scenario>/... + manifest.json + summary.txt
# + tar.gz; optional COS_UPLOAD=1 (coscmd; skip + B-NOT-OBTAINED if absent).
# Never powers off the machine (10-min heartbeat is the operator's concern).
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
POLL_SEC="${POLL_SEC:-1800}"
RUN_UI="${RUN_UI:-0}"
COS_UPLOAD="${COS_UPLOAD:-0}"
SCENARIO_DRY="${SCENARIO_DRY:-0}"
GUARD_PATHS="backend packages"
START_CMD="${START_CMD:-}"
PID_FILE="$SCRIPT_DIR/.scenario_suite_server_pid"

log() { echo "[suite] $*"; }
die() { echo "[suite][FATAL] $*" >&2; exit 1; }
# Provisional python for the --self-test path; re-resolved AFTER venv activation
# (a PATH captured pre-activation would pin START_CMD to the system interpreter).
PY="$(command -v python3 || command -v python)" || die "python not found"
# MSYS/git-bash path normalization (no-op on Linux): give Windows Python / NTFS
# tools a mixed form (D:/...) instead of the POSIX form (/d/...)
if command -v cygpath >/dev/null 2>&1; then
  SCRIPT_DIR="$(cygpath -m "$SCRIPT_DIR")"
  SPEC="$(cygpath -m "$SPEC")"
fi

# ---- scope_guard (shared with --self-test) ----------------------------------
# Returns 0 = clean. Guards tracked diffs AND untracked leftovers under the
# guarded paths; prints a one-line reading for the summary.
scope_guard_check() {  # $1 = base head; GUARD_PATHS = space-separated paths
  local base="$1" path_args="" p out
  for p in $GUARD_PATHS; do path_args="$path_args '$p'"; done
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
    -h|--help) sed -n '2,35p' "$0"; exit 0 ;;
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
  # spec parse: S2 disabled scenario present; null-path fixture handled
  total=$((total + 1))
  if "$PY" - "$SPEC" <<'PYEOF'
import json, sys
spec = json.load(open(sys.argv[1], encoding="utf-8"))
names = [s["name"] for s in spec["scenarios"]]
assert "S2-golden-ratchet" in names and "S3-ui-default-off" in names
s2 = next(s for s in spec["scenarios"] if s["name"] == "S2-golden-ratchet")
assert s2.get("enabled") is False and s2.get("skip_reason")
s1 = next(s for s in spec["scenarios"] if s["name"] == "S1-flag-on-fixtures")
assert any(f.get("path") is None for f in s1["fixtures"])   # rotated: NOT-OBTAINED by design
assert spec["scope_guard"]["paths"] == ["backend", "packages"]
PYEOF
  then ok=$((ok + 1)); else echo "[suite][SELFTEST-FAIL] spec parse" >&2; fi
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
BASE_URL="http://127.0.0.1:$PORT"
AUTH_ARGS=()
[ -n "$API_KEY" ] && AUTH_ARGS=(-H "X-API-Key: $API_KEY")
AUTH=("${AUTH_ARGS[@]+${AUTH_ARGS[@]}}")   # safe expansion under set -u when empty

# ---- server lifecycle ----------------------------------------------------------
stop_server() {
  if [ -f "$PID_FILE" ]; then
    local pid; pid="$(cat "$PID_FILE")"
    kill "$pid" 2>/dev/null; sleep 2; kill -9 "$pid" 2>/dev/null
    rm -f "$PID_FILE"
  fi
  pkill -f "uvicorn app.main:app" 2>/dev/null && sleep 2
  return 0
}
trap stop_server EXIT

wait_up() {
  for _ in $(seq 1 120); do
    code="$(curl -s -o /dev/null -w '%{http_code}' "${AUTH[@]}" "$BASE_URL/api/v1/health" 2>/dev/null || true)"
    case "$code" in 200|401) log "server responding (health=$code; 401 = auth-required, NOT down)"; return 0 ;; esac
    sleep 2
  done
  return 1
}

start_server() {  # $1=scenario_dir
  stop_server
  local env_cmd=(env)
  local u
  for u in $UNSET_LIST; do env_cmd+=(-u "$u"); done
  local kv
  while IFS=$'\t' read -r k v; do
    [ -n "${k:-}" ] && env_cmd+=("$k=$v")
  done < "$SET_LIST"
  ( cd "$REPO_DIR/backend" && nohup "${env_cmd[@]}" $START_CMD > "$1/server.log" 2>&1 \
      & echo $! > "$PID_FILE" )
  wait_up || die "server not responding in 240s (tail: $(tail -5 "$1/server.log"))"
}

analyze_submit() {  # $1=fixture(abs) $2=doc_type $3=run_dir ; echoes task_id, rc!=0 on failure
  # NOTE: this runs inside $( ) - `die`/`exit` here would only kill the subshell
  # and let the caller continue with an empty task_id; the caller checks rc and
  # aborts in the main shell. Raw response + HTTP status are kept as evidence.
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
    [ "$status" = "401" ] && echo "[suite][analyze] HTTP 401 = auth problem (check DOCUVISION_TRIAL_API_KEY), not a service outage" >&2
    return 1
  fi
  echo "$task_id"
}

analyze_collect() {  # $1=task_id $2=run_dir
  local status="" deadline=$((SECONDS + POLL_SEC))
  while [ "$SECONDS" -lt "$deadline" ]; do
    status="$(curl -s "${AUTH[@]}" "$BASE_URL/api/v1/tasks/$1" \
      | "$PY" -c "import sys,json;print(json.load(sys.stdin).get('status',''))" 2>/dev/null || true)"
    case "$status" in completed|succeeded) break ;; failed|cancelled)
      die "task $1 ended with status=$status (scene kept in $2)" ;; esac
    sleep 5
  done
  [ "$status" = "completed" ] || [ "$status" = "succeeded" ] || die "poll timeout for task $1"
  curl -s "${AUTH[@]}" "$BASE_URL/api/v1/tasks/$1/result" > "$2/result.json"
  curl -s "${AUTH[@]}" "$BASE_URL/api/v1/tasks/$1/proofpack" > "$2/proofpack.zip"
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

# ---- 3) execute scenarios serially ---------------------------------------------
declare -A SCENARIO_VERDICT
SUITE_EXIT=0

while IFS=$'\t' read -r tag name kind enabled runs; do
  [ "$tag" = "SC" ] || continue
  SDIR="$OUT_DIR/$name"; mkdir -p "$SDIR"
  log "=== scenario $name (kind=$kind enabled=$enabled) ==="
  if [ "$enabled" != "1" ]; then
    echo "SKIPPED-T0 (disabled in spec)" > "$SDIR/skip_note.txt"
    log "disabled in spec -> judge reports SKIPPED-T0"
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
    log "DRY: stop_server; start_server(env -u:$UNSET_LIST + $(paste -sd, "$SET_LIST")) @ $SDIR"
    continue
  fi
  SC_START=$SECONDS
  if [ "$kind" = "analyze" ]; then
    start_server "$SDIR"
    while IFS=$'\t' read -r tag3 sname idx fpath dtype fclass; do
      [ "$tag3" = "FX" ] && [ "$sname" = "$name" ] || continue
      if [ "$fpath" = "-" ]; then
        echo "fixture not provided ($fclass) -> NOT-OBTAINED by design" > "$SDIR/.fx${idx}_missing"
        log "fixture $idx ($fclass) absent -> judge will report NOT-OBTAINED for its checks"
        continue
      fi
      [ -f "$REPO_DIR/$fpath" ] || die "fixture missing: $REPO_DIR/$fpath"
      for r in $(seq 1 "$runs"); do
        RDIR="$SDIR/fixture${idx}_run${r}"; mkdir -p "$RDIR"
        task_id="$(analyze_submit "$REPO_DIR/$fpath" "$dtype" "$RDIR")" \
          || die "analyze submit failed for fixture $idx run $r/$runs (see [suite][analyze] above; scene kept in $SDIR)"
        log "fixture $idx ($fclass) run $r/$runs task_id=$task_id"
        analyze_collect "$task_id" "$RDIR"
      done
    done < "$PLAN_FILE"
    stop_server
  elif [ "$kind" = "pytest" ]; then
    ( cd "$REPO_DIR/backend" && timeout "$SCENARIO_TIMEOUT" \
        env -u KIE_VERIFICATION_ENABLED -u DOCUVISION_KIE_VERIFICATION_ENABLED \
        $("$PY" -c "import json;s=[x for x in json.load(open('$SPEC',encoding='utf-8'))['scenarios'] if x['name']=='$name'][0];print(s['cmd'])") \
        > "$SDIR/pytest_output.txt" 2>&1 )
    echo "$?" > "$SDIR/pytest_rc.txt"
  elif [ "$kind" = "ui" ]; then
    if [ "$RUN_UI" = "1" ] && command -v node >/dev/null 2>&1; then
      node "$SCRIPT_DIR/cloud_ui_verify.mjs" --base-url "$BASE_URL" \
        --api-key-env DOCUVISION_TRIAL_API_KEY --out-dir "$SDIR" --expect default-off
    else
      echo "delegated: run cloud_ui_verify.mjs locally (RUN_UI=1 needs node+playwright)" > "$SDIR/DELEGATED"
      log "UI leg delegated to operator (RUN_UI=0)"
    fi
  else
    die "unknown scenario kind: $kind"
  fi
  ELAPSED=$((SECONDS - SC_START))
  [ "$ELAPSED" -le "$SCENARIO_TIMEOUT" ] || { log "scenario exceeded SCENARIO_TIMEOUT=${SCENARIO_TIMEOUT}s"; }
  log "judge -> $name"
  JUDGE_OUT="$("$PY" "$SCRIPT_DIR/scenario_judge.py" --spec "$SPEC" --scenario "$name" \
    --dir "$SDIR" --run-id "$RUN_ID" --head "$HEAD_NOW" \
    --expected-head "$EXPECTED_HEAD" --strict-head "$STRICT_HEAD" \
    --scope-guard "$GUARD_READING" --out "$SDIR/readings.json")"
  JRC=$?
  SCENARIO_VERDICT["$name"]="$(printf '%s' "$JUDGE_OUT" | "$PY" -c "import sys,json;print(json.load(sys.stdin)['verdict'])" 2>/dev/null || echo UNKNOWN)"
  log "scenario $name verdict=${SCENARIO_VERDICT[$name]} (judge exit=$JRC, ${ELAPSED}s)"
  if [ "$JRC" = "1" ]; then
    log "FAIL-FAST: FAIL verdict, scene kept in $SDIR; no retry, no criteria relaxation"
    SUITE_EXIT=1
    break
  elif [ "$JRC" = "7" ]; then
    log "BLOCKED (exit 7): missing artifacts recorded as NOT-OBTAINED, not faked; continuing (fail-fast is for FAIL only)"
    [ "$SUITE_EXIT" = "0" ] && SUITE_EXIT=7
  elif [ "$JRC" != "0" ]; then
    log "unexpected judge exit $JRC; stopping"
    SUITE_EXIT=$JRC
    break
  fi
done < "$PLAN_FILE"

# ---- 4) manifest + summary + tar (+ optional COS upload) ------------------------
MANIFEST="$OUT_DIR/manifest.json"
"$PY" - "$OUT_DIR" "$MANIFEST" "$HEAD_NOW" "$EXPECTED_HEAD" "$GUARD_READING" <<'PYEOF'
import hashlib, json, os, sys
root, out, head, expected, guard = sys.argv[1:6]
files = []
for base, _dirs, names in os.walk(root):
    for n in names:
        if n in ("manifest.json",) or n.endswith(".tar.gz"):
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
SUMMARY="$OUT_DIR/summary.txt"
{
  echo "scenario suite (T2) machine summary"
  echo "run_id=$RUN_ID HEAD=$HEAD_NOW EXPECTED_HEAD=$EXPECTED_HEAD STRICT_HEAD=$STRICT_HEAD $GUARD_READING"
  echo "date=$(date -Iseconds) api_key_set=$([ -n "$API_KEY" ] && echo yes || echo no)"
  echo "--- scenario verdicts ---"
  for k in "${!SCENARIO_VERDICT[@]}"; do echo "$k=${SCENARIO_VERDICT[$k]}"; done | sort
  echo "--- full dirty snapshot (non-fatal, informational) ---"
  printf '%s\n' "$FULL_DIRTY" | sed 's/^/  /'
  echo "--- plan ---"; cat "$PLAN_FILE"
} > "$SUMMARY"
if [ "$SCENARIO_DRY" = "1" ]; then
  log "DRY run complete: plan + summary written, nothing executed"
  exit 0
fi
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
if [ "$COS_UPLOAD" = "1" ]; then
  if command -v coscmd >/dev/null 2>&1 && [ -n "${COS_PREFIX:-}" ]; then
    coscmd upload "$OUT_DIR/$TARBALL" "$COS_PREFIX/$TARBALL" \
      && log "COS upload ok: $COS_PREFIX/$TARBALL" \
      || { log "COS upload FAILED -> B-NOT-OBTAINED (do not fake)"; echo "COS_UPLOAD=B-NOT-OBTAINED" >> "$SUMMARY"; }
  else
    log "coscmd or COS_PREFIX missing -> B-NOT-OBTAINED (recorded, not faked)"
    echo "COS_UPLOAD=B-NOT-OBTAINED" >> "$SUMMARY"
  fi
fi
log "=== suite done (SUITE_EXIT=$SUITE_EXIT) ==="
exit "$SUITE_EXIT"
