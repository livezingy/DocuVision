#!/usr/bin/env bash
# =============================================================================
# cloud_host_bootstrap.sh -- one-time host bootstrap for the in-cloud UI leg
# (T4, RUN_UI=1): frontend node deps + Playwright chromium, installed at USER
# scope only (frontend/node_modules + ~/.cache/ms-playwright). Nothing global,
# nothing system-level: this script NEVER runs `playwright install-deps` /
# `--with-deps` (apt = system configuration change = red line; it stops and
# reports instead).
#
# Usage (cloud host, from scripts/cloud/):
#   bash cloud_host_bootstrap.sh --check                  # report what is missing; installs nothing (0 ready / 1 missing)
#   bash cloud_host_bootstrap.sh --install                # npm ci + playwright install chromium (idempotent)
#   bash cloud_host_bootstrap.sh --probe [--base-url U] [--out P] [--api-key-env E]
#                                                        # headless launch; optional GET + screenshot
#   bash cloud_host_bootstrap.sh --self-test              # offline: arg parsing + --check against a fake repo
#   REPO_DIR=/path/to/DocuVision bash cloud_host_bootstrap.sh --check
#
# Authorization: chromium install authorized by Ying 2027-01-02. System libs are
# NOT authorized: if chromium fails to launch for missing shared libraries, the
# probe prints the error class and exits 1 -- do NOT run install-deps.
# Download host: if the Playwright CDN stalls from mainland China, retry with
#   PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright
# (documented Playwright env var; an external host -- operator's call).
# Record the resolved browser path in the smoke record and verify it survives a
# workspace restart (storage persists across stop/start, not across deletion).
# Exit: 0 ok/ready, 1 missing/failed, 2 usage.
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE=""
BASE_URL=""
OUT_PNG=""
API_KEY_ENV=""
MIN_NODE_MAJOR=18

usage() { sed -n '2,27p' "$0"; exit "${1:-0}"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --check|--install|--probe|--self-test)
      [ -z "$MODE" ] || usage 2; MODE="${1#--}"; shift ;;
    --base-url) BASE_URL="${2:-}"; shift 2 ;;
    --out) OUT_PNG="${2:-}"; shift 2 ;;
    --api-key-env) API_KEY_ENV="${2:-}"; shift 2 ;;
    -h|--help) usage 0 ;;
    *) echo "[bootstrap][FATAL] unknown arg: $1" >&2; usage 2 ;;
  esac
done
[ -n "$MODE" ] || usage 2
[ -z "$BASE_URL" ] && [ -z "$OUT_PNG" ] && [ -z "$API_KEY_ENV" ] || [ "$MODE" = "probe" ] \
  || { echo "[bootstrap][FATAL] --base-url/--out/--api-key-env only valid with --probe" >&2; exit 2; }

if [ -z "${REPO_DIR:-}" ]; then
  d="$SCRIPT_DIR"
  while [ "$d" != "/" ]; do
    [ -f "$d/backend/app/main.py" ] && REPO_DIR="$d" && break
    d="$(dirname "$d")"
  done
fi
[ -n "${REPO_DIR:-}" ] || { echo "[bootstrap][FATAL] repo not found; set REPO_DIR=/path/to/DocuVision" >&2; exit 1; }
FRONTEND="$REPO_DIR/frontend"
PW_PKG="$FRONTEND/node_modules/playwright"
BROWSERS_DIR="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"

log() { echo "[bootstrap] $*"; }

node_major() { command -v node >/dev/null 2>&1 || { echo 0; return; }; node -v 2>/dev/null | sed 's/^v//' | cut -d. -f1; }

# chromium_executable: prints the executable path playwright would use, or nothing
chromium_executable() {
  [ -f "$PW_PKG/package.json" ] || return 1
  ( cd "$FRONTEND" && node -e "
    const { chromium } = require('playwright');
    process.stdout.write(chromium.executablePath() || '');
  " 2>/dev/null )
}

# check: prints OK/MISSING per item; returns 0 ready / 1 missing
check() {
  local missing=0 major exe
  major="$(node_major)"
  if [ "$major" -ge "$MIN_NODE_MAJOR" ] 2>/dev/null; then log "node=$(node -v 2>/dev/null) OK"
  else log "node MISSING or < v$MIN_NODE_MAJOR (found: $(command -v node >/dev/null 2>&1 && node -v || echo none))"; missing=1; fi
  if command -v npm >/dev/null 2>&1; then log "npm=$(npm -v 2>/dev/null) OK"
  else log "npm MISSING"; missing=1; fi
  if [ -f "$FRONTEND/package-lock.json" ]; then log "lockfile OK"
  else log "lockfile MISSING ($FRONTEND/package-lock.json) -- npm ci needs it"; missing=1; fi
  if [ -f "$PW_PKG/package.json" ]; then log "playwright pkg OK ($(node -e 'process.stdout.write(require(process.argv[1]).version)' "$PW_PKG/package.json" 2>/dev/null))"
  else log "playwright pkg MISSING ($PW_PKG) -- needs --install (npm ci)"; missing=1; fi
  exe="$(chromium_executable)"
  if [ -n "$exe" ] && [ -f "$exe" ]; then log "chromium OK ($exe)"
  else log "chromium MISSING (expected under $BROWSERS_DIR) -- needs --install (playwright install chromium)"; missing=1; fi
  log "PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-<unset>} (default for this OS: $BROWSERS_DIR)"
  if [ "$missing" = "0" ]; then log "READY"; return 0; fi
  log "NOT READY: run --install"; return 1
}

install() {
  check || true
  log "npm ci in $FRONTEND (user scope, no global)..."
  if ! ( cd "$FRONTEND" && npm ci --no-audit --no-fund ); then
    log "[FATAL] npm ci failed; nothing system-level was touched"; return 1
  fi
  log "playwright install chromium (user cache $BROWSERS_DIR; system packages are never touched)..."
  if ! ( cd "$FRONTEND" && npx --no-install playwright install chromium ); then
    log "[FATAL] chromium download failed. If the CDN stalls, retry with:"
    log "        PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright bash $0 --install"
    return 1
  fi
  check
}

probe() {
  check || { log "[FATAL] not ready; run --check first"; return 1; }
  local key_env_line=""
  ( cd "$FRONTEND" && node - "$BASE_URL" "$OUT_PNG" "$API_KEY_ENV" <<'NODEEOF'
const { chromium } = require('playwright');
const [baseUrl, outPng, apiKeyEnv] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  if (apiKeyEnv && process.env[apiKeyEnv]) {
    await page.addInitScript((k) => window.localStorage.setItem('docuvision_trial_key', k), process.env[apiKeyEnv]);
  }
  if (baseUrl) {
    const resp = await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
    console.log(`[bootstrap] GET ${baseUrl} -> ${resp ? resp.status() : 'no-response'} title=${JSON.stringify(await page.title())}`);
    const target = outPng || '/tmp/cloud_bootstrap_probe.png';
    await page.screenshot({ path: target, fullPage: false });
    console.log(`[bootstrap] screenshot -> ${target}`);
  } else {
    await page.goto('about:blank');
    console.log('[bootstrap] about:blank OK');
  }
  console.log(`[bootstrap] chromium ${browser.version()} headless launch OK`);
  await browser.close();
})().catch((e) => {
  const msg = String(e && e.message || e);
  console.error('[bootstrap][FATAL] probe failed: ' + msg.split('\n')[0]);
  if (/error while loading shared libraries|cannot open shared object|Missing X server|Host system is missing/i.test(msg)) {
    console.error('[bootstrap] missing system libraries detected. STOP: do NOT run install-deps / --with-deps (system change = red line). Report to Ying.');
  }
  process.exit(1);
});
NODEEOF
  ) || return 1
}

self_test() {
  bash -n "$0" || { echo "[bootstrap][SELFTEST-FAIL] bash -n"; exit 1; }
  local ok=0 total=0
  # the EXIT trap outlives this function: keep the temp path in a global
  SELFTEST_TMP="$(mktemp -d)"; trap 'rm -rf "${SELFTEST_TMP:-}"' EXIT
  local tmp="$SELFTEST_TMP"
  # 1) usage: two modes -> 2
  total=$((total + 1)); bash "$0" --check --install >/dev/null 2>&1; [ $? -eq 2 ] && ok=$((ok + 1)) || echo "[bootstrap][SELFTEST-FAIL] double mode must exit 2"
  # 2) usage: --base-url without --probe -> 2
  total=$((total + 1)); bash "$0" --check --base-url http://x >/dev/null 2>&1; [ $? -eq 2 ] && ok=$((ok + 1)) || echo "[bootstrap][SELFTEST-FAIL] --base-url outside --probe must exit 2"
  # 3) --check against a fake repo without node deps -> exit 1 and reports MISSING
  total=$((total + 1))
  mkdir -p "$tmp/repo/backend/app" "$tmp/repo/frontend"; echo x > "$tmp/repo/backend/app/main.py"
  out="$(REPO_DIR="$tmp/repo" bash "$0" --check 2>&1)"; rc=$?
  if [ $rc -eq 1 ] && printf '%s' "$out" | grep -q "chromium MISSING" && printf '%s' "$out" | grep -q "NOT READY"; then ok=$((ok + 1))
  else echo "[bootstrap][SELFTEST-FAIL] fake repo --check: rc=$rc"; fi
  # 4) chromium_executable on a repo without playwright -> empty + rc 1 (override the globals)
  total=$((total + 1))
  ( PW_PKG="$tmp/repo/frontend/node_modules/playwright" FRONTEND="$tmp/repo/frontend"; chromium_executable >/dev/null 2>&1 ); [ $? -eq 1 ] && ok=$((ok + 1)) || echo "[bootstrap][SELFTEST-FAIL] chromium_executable must fail without playwright pkg"
  # 5) never --with-deps: the script text itself must not contain install-deps
  total=$((total + 1))
  if ! grep -q -E "install-deps|--with-deps" <(sed -n '/^install()/,/^}/p' "$0"); then ok=$((ok + 1))
  else echo "[bootstrap][SELFTEST-FAIL] install() must never invoke install-deps/--with-deps"; fi
  echo "[bootstrap][SELFTEST] $ok/$total passed"
  [ "$ok" -eq "$total" ] || exit 1
}

case "$MODE" in
  check) check ;;
  install) install ;;
  probe) probe ;;
  self-test) self_test ;;
esac
