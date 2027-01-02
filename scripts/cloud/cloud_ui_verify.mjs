#!/usr/bin/env node
// cloud_ui_verify.mjs -- T4 UI real-chain check (default-off zero rendering, P-063 G5).
// Promoted from TEMP/p1/ui_g5_check.mjs (2027-01-01) with parameterization.
//
// Usage (local machine with frontend/node_modules playwright; needs a live backend):
//   node scripts/cloud/cloud_ui_verify.mjs --base-url https://<host>/frontend/index.html \
//        --api-key-env DOCUVISION_TRIAL_API_KEY --out-dir <dir> --expect default-off
//   node scripts/cloud/cloud_ui_verify.mjs --self-test     # synthetic readings, no browser
//
// Auth: the key is read from the env var named by --api-key-env and injected
// into localStorage ("docuvision_trial_key", per frontend/shared/trial-key.js)
// via addInitScript BEFORE navigation, so the app's own fetch wrapper attaches
// the X-API-Key header. The ?key= query form is NEVER used and the key is
// never logged, never written to files.
//
// Frozen assertions (P-063 G5, handoff 2026-12-31 section 12.1; calibrated
// 2027-01-02 per Ying decision, spec p063.json G5 provenance / smoke 5.1-6).
// The pure part lives in evaluateG5() so the criteria are unit-tested by
// --self-test against synthetic readings (no browser / backend needed):
//   results rendered (precondition: "Processing Results" + FIELDS present, so
//     the zero-counters below cannot pass on an empty page)
//   .verification-chip[data-verdict] == 0
//   verification section/selector count == 0
//   "verification" word occurrences in body text == 0
//   console errors == 0, APP-OWN failed network requests == 0
//     (app-own = same-origin as the page OR any /api/v1/* URL; third-party
//     failures are recorded as an observation, never a product-defect assertion)
//   all /api/v1/* responses 200 AND required call set superset of
//     {health, document/profile, analyze, tasks/{id}/result}
//     (the frozen "exactly 7" was a one-off count: health polling varies with
//     latency; smoke retry showed 9 calls all 200 yet FAIL. Count is kept in
//     readings as an observation, not an assertion.)
//   third-party font resources (fonts.googleapis.com / fonts.gstatic.com) are
//     route+fulfilled with an empty stylesheet (harness safety net, design v4
//     section 13 legacy #1 test-side D). Product-side option C (system font
//     stack, Google Fonts link removed from frontend/index.html) was decided
//     the same day, so third_party_route_fulfilled is EXPECTED to read 0; a
//     non-zero value means a third-party font request crept back in.
// Output: <out-dir>/ui_g5_readings.json + <out-dir>/ui_default_off.png.
// Verdicts: PASS | FAIL (a frozen assertion is false) | AUTH-DENIED (any
// /api/v1/* answered 401/403 - auth problem, not a product defect) | BLOCKED
// (the flow could not run: navigation timeout / backend unreachable).
// Exit: 0 PASS, 1 FAIL, 7 BLOCKED, 8 AUTH-DENIED, 2 CONFIG (args / playwright /
// fixture / empty key env). Readings are ALWAYS written, never faked.

import { createRequire } from 'module';
import { existsSync, mkdirSync, writeFileSync } from 'fs';
import { dirname, resolve } from 'path';
import { fileURLToPath } from 'url';

const scriptDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(scriptDir, '..', '..');

const REQUIRED_API = [/\/health$/, /\/document\/profile$/, /\/analyze$/,
                      /\/tasks\/[^/]+\/result$/];

// App-own request = same-origin with the page OR any /api/v1/* URL (the API
// may be served from another origin). An unparseable URL is counted as
// app-own (fail-closed: never silently drop a failure we cannot classify).
function isAppRequest(url, pageOrigin) {
  if (url.includes('/api/v1/')) return true;
  try { return new URL(url).origin === pageOrigin; } catch { return true; }
}

// Pure criteria evaluation over collected readings. Returns the assertion
// map, the verdict and the derived lists; no I/O.
export function evaluateG5({ summary, apiResponses, failedRequests, consoleErrors, pageOrigin }) {
  const apiAll200 = apiResponses.length > 0 && apiResponses.every((r) => r.status === 200);
  const requiredApiPresent = REQUIRED_API.every((re) =>
    apiResponses.some((r) => re.test(r.path || '')));
  const authDenied = apiResponses.some((r) => r.status === 401 || r.status === 403);
  const appFailed = failedRequests.filter((line) => isAppRequest(line.split(' ')[1] || '', pageOrigin));
  const assertions = {
    resultsRendered: summary.hasResults === true,
    zeroVerificationChips: summary.verificationChipCount === 0,
    zeroVerificationSections: summary.verificationSectionCount === 0,
    zeroVerificationWords: summary.verificationWordCount === 0,
    zeroConsoleErrors: consoleErrors.length === 0,
    zeroFailedRequests: appFailed.length === 0,
    apiAll200,
    apiRequiredCallsPresent: requiredApiPresent,
  };
  let verdict = 'PASS';
  if (authDenied) verdict = 'AUTH-DENIED';
  else if (!Object.values(assertions).every(Boolean)) verdict = 'FAIL';
  return { assertions, verdict, appFailed, authDenied };
}

function selfTest() {
  const origin = 'http://127.0.0.1:8000';
  const okSummary = { hasResults: true, verificationChipCount: 0, verificationSectionCount: 0,
                      verificationWordCount: 0 };
  const api = (...paths) => paths.map((p) => ({ status: 200, method: 'GET', path: p }));
  const FULL = ['/health', '/health', '/health', '/health', '/document/profile', '/analyze',
                '/tasks/bc372898-0000-0000-0000-000000000000/result', '/page-image/1', '/blocks'];
  const run = (over) => evaluateG5({ summary: okSummary, apiResponses: api(...FULL),
    failedRequests: [], consoleErrors: [], pageOrigin: origin, ...over });
  const cases = [
    ['smoke retry shape: 9 calls all 200 + required set -> PASS (count is observation)',
      run({}), 'PASS', (r) => r.assertions.apiRequiredCallsPresent === true],
    ['missing tasks/{id}/result -> FAIL', run({ apiResponses: api(...FULL.slice(0, 6)) }),
      'FAIL', (r) => r.assertions.apiRequiredCallsPresent === false],
    ['any 401 -> AUTH-DENIED (auth problem, not defect)',
      run({ apiResponses: [...api(...FULL), { status: 401, method: 'GET', path: '/health' }] }),
      'AUTH-DENIED', (r) => r.authDenied === true],
    ['third-party font failure is an observation, not an assertion',
      run({ failedRequests: ['GET https://fonts.gstatic.com/s/inter.woff2 net::ERR_TIMED_OUT'] }),
      'PASS', (r) => r.appFailed.length === 0],
    ['same-origin failed request -> FAIL',
      run({ failedRequests: [`GET ${origin}/frontend/styles.css net::ERR_FAILED`] }),
      'FAIL', (r) => r.assertions.zeroFailedRequests === false],
    ['cross-origin /api/v1/* failure counts as app-own -> FAIL',
      run({ failedRequests: ['GET https://api.example.com/api/v1/health net::ERR_FAILED'] }),
      'FAIL', (r) => r.appFailed.length === 1],
    ['empty results page fails the precondition (zero counters cannot pass vacuously)',
      run({ summary: { ...okSummary, hasResults: false } }),
      'FAIL', (r) => r.assertions.resultsRendered === false],
    ['zero API calls -> FAIL (no vacuous all-200)', run({ apiResponses: [] }), 'FAIL',
      (r) => r.assertions.apiAll200 === false],
    ['unparseable failed URL is counted (fail-closed)',
      run({ failedRequests: ['GET not-a-url x'] }), 'FAIL', (r) => r.appFailed.length === 1],
    ['console error -> FAIL', run({ consoleErrors: ['PAGEERROR: boom'] }), 'FAIL',
      (r) => r.assertions.zeroConsoleErrors === false],
  ];
  let passed = 0;
  for (const [label, r, want, extra] of cases) {
    if (r.verdict === want && extra(r)) passed += 1;
    else console.error(`[ui-verify][SELFTEST-FAIL] ${label}: verdict=${r.verdict} want=${want}`);
  }
  console.log(`[ui-verify][SELFTEST] ${passed}/${cases.length} passed`);
  return passed === cases.length ? 0 : 1;
}

function parseArgs(argv) {
  const args = { expect: 'default-off', apiKeyEnv: 'DOCUVISION_TRIAL_API_KEY', selfTest: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--base-url') args.baseUrl = argv[++i];
    else if (a === '--api-key-env') args.apiKeyEnv = argv[++i];
    else if (a === '--out-dir') args.outDir = argv[++i];
    else if (a === '--expect') args.expect = argv[++i];
    else if (a === '--file') args.file = argv[++i];
    else if (a === '--playwright') args.playwright = argv[++i];
    else if (a === '--self-test') args.selfTest = true;
    else throw new Error(`unknown arg: ${a}`);
  }
  if (args.selfTest) return args;
  if (!args.baseUrl || !args.outDir) {
    throw new Error('--base-url and --out-dir are required');
  }
  if (args.expect !== 'default-off') {
    throw new Error(`unsupported --expect '${args.expect}' (only 'default-off' is frozen)`);
  }
  return args;
}

function fail(msg, code = 2) {
  console.error(`[ui-verify][FATAL] ${msg}`);
  process.exit(code);
}

const args = (() => {
  try { return parseArgs(process.argv.slice(2)); }
  catch (e) { fail(e.message, 2); }
})();

if (args.selfTest) process.exit(selfTest());

const key = process.env[args.apiKeyEnv] || '';
if (!key) {
  fail(`env ${args.apiKeyEnv} is empty: the first round enables DOCUVISION_TRIAL_API_KEY; ` +
       'a key-less run would turn every /api/v1/* into 401 (auth problem, not service down)',
       8);
}

const playwrightCandidates = [
  args.playwright,
  resolve(repoRoot, 'frontend', 'node_modules', 'playwright'),
].filter(Boolean);
const playwrightPath = playwrightCandidates.find((p) => existsSync(p));
if (!playwrightPath) fail('playwright not found; pass --playwright <path> or install frontend deps');

const require = createRequire(import.meta.url);
const { chromium } = require(playwrightPath);
const fixture = resolve(repoRoot, args.file || 'test_data/testfiles/invoices/sample-invoice.png');
if (!existsSync(fixture)) fail(`fixture missing: ${fixture}`);
mkdirSync(args.outDir, { recursive: true });

const browser = await chromium.launch({ headless: true });
const browserVersion = browser.version();
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const consoleErrors = [];
const failedRequests = [];
const apiResponses = [];
let thirdPartyFulfilled = 0;

page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', (e) => consoleErrors.push(`PAGEERROR: ${e.message}`));
page.on('requestfailed', (r) => failedRequests.push(`${r.method()} ${r.url()} ${r.failure()?.errorText}`));
page.on('response', (r) => {
  if (r.url().includes('/api/v1/')) {
    apiResponses.push({ status: r.status(), method: r.request().method(),
                        path: r.url().split('/api/v1')[1] });
  }
});

// harness safety net: fulfill third-party font resources with an empty
// stylesheet so an intranet host cannot pollute the assertions (smoke 5.1-6b).
// Since product-side option C the page no longer references them; the counter
// in the readings proves that (expected 0).
for (const re of [/fonts\.googleapis\.com/, /fonts\.gstatic\.com/]) {
  await page.route(re, (route) => {
    thirdPartyFulfilled += 1;
    return route.fulfill({ status: 200, contentType: 'text/css', body: '' });
  });
}

try {
  // inject the trial key before any page script runs (trial-key.js reads it)
  await page.addInitScript((k) => {
    window.localStorage.setItem('docuvision_trial_key', k);
  }, key);

  await page.goto(args.baseUrl, { waitUntil: 'networkidle', timeout: 60000 });
  await page.setInputFiles('#fileInput', fixture);
  await page.getByRole('button', { name: 'Run Analysis' }).click();
  // Playwright signature is waitForFunction(fn, arg, options) -- the options
  // object was previously passed as `arg`, so the timeout silently stayed at
  // the 30s default and KIE cold-load (>30s) tripped resultsRendered:false
  // (smoke 5.1-6a evidence, 2027-01-02).
  await page.waitForFunction(() => {
    const t = document.body.innerText || '';
    return /processing results/i.test(t) && /summary/i.test(t) && !/processing queue\s*1/i.test(t);
  }, null, { timeout: 240000 }).catch((e) => console.log('WAIT_NOTE:', e.message));
  await page.waitForTimeout(3000);

  const summary = await page.evaluate(() => {
    const text = document.body.innerText || '';
    return {
      title: document.title,
      verificationChipCount: document.querySelectorAll('.verification-chip[data-verdict]').length,
      verificationSectionCount:
        document.querySelectorAll('[id*=verification], [class*=verification-section]').length,
      verificationWordCount: (text.match(/verification/gi) || []).length,
      queueText: (text.match(/Processing Queue \d+/) || [''])[0],
      hasResults: /Processing Results/.test(text) && /FIELDS/.test(text),
    };
  });

  let pageOrigin = '';
  try { pageOrigin = new URL(args.baseUrl).origin; } catch { /* keep '' */ }
  const { assertions, verdict, appFailed } = evaluateG5({
    summary, apiResponses, failedRequests, consoleErrors, pageOrigin });
  await page.screenshot({ path: resolve(args.outDir, 'ui_default_off.png'), fullPage: true });

  const readings = {
    base_url: args.baseUrl,
    expect: args.expect,
    fixture: fixture,
    api_key_env: args.apiKeyEnv,
    key_logged: false,
    query_key_used: false,
    browser_version: browserVersion,
    api_call_count: apiResponses.length,
    third_party_failed_requests: failedRequests.length - appFailed.length,
    third_party_route_fulfilled: thirdPartyFulfilled,
    summary,
    console_errors: consoleErrors,
    failed_requests: failedRequests,
    api_responses: apiResponses,
    assertions,
    verdict,
  };
  writeFileSync(resolve(args.outDir, 'ui_g5_readings.json'),
                JSON.stringify(readings, null, 2));
  console.log('UI_G5:', JSON.stringify(readings, null, 2));
  process.exitCode = verdict === 'PASS' ? 0 : (verdict === 'AUTH-DENIED' ? 8 : 1);
} catch (e) {
  // the flow could not run (backend unreachable / navigation timeout / runtime
  // error): honest BLOCKED readings, never a fabricated PASS and never blamed
  // on the frozen assertions
  const readings = {
    base_url: args.baseUrl,
    expect: args.expect,
    error: `${e.name}: ${e.message}`,
    api_responses: apiResponses,
    assertions: { completedWithoutError: false },
    verdict: 'BLOCKED',
  };
  writeFileSync(resolve(args.outDir, 'ui_g5_readings.json'),
                JSON.stringify(readings, null, 2));
  console.log('UI_G5:', JSON.stringify(readings, null, 2));
  process.exitCode = 7;
} finally {
  await browser.close();
}
