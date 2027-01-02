#!/usr/bin/env node
// cloud_ui_verify.mjs -- T4 UI real-chain check (default-off zero rendering, P-063 G5).
// Promoted from TEMP/p1/ui_g5_check.mjs (2027-01-01) with parameterization.
//
// Usage (local machine with frontend/node_modules playwright; needs a live backend):
//   node scripts/cloud/cloud_ui_verify.mjs --base-url https://<host> \
//        --api-key-env DOCUVISION_TRIAL_API_KEY --out-dir <dir> --expect default-off
//
// Auth: the key is read from the env var named by --api-key-env and injected
// into localStorage ("docuvision_trial_key", per frontend/shared/trial-key.js)
// via addInitScript BEFORE navigation, so the app's own fetch wrapper attaches
// the X-API-Key header. The ?key= query form is NEVER used and the key is
// never logged, never written to files.
//
// Frozen assertions (P-063 G5, handoff 2026-12-31 section 12.1; calibrated
// 2027-01-02 per Ying decision, spec p063.json G5 provenance / smoke 5.1-6):
//   results rendered (precondition: "Processing Results" + FIELDS present, so
//     the zero-counters below cannot pass on an empty page)
//   .verification-chip[data-verdict] == 0
//   verification section/selector count == 0
//   "verification" word occurrences in body text == 0
//   console errors == 0, same-origin failed network requests == 0
//   all /api/v1/* responses 200 AND required call set superset of
//     {health, document/profile, analyze, tasks/{id}/result}
//     (the frozen "exactly 7" was a one-off count: health polling varies with
//     latency; smoke retry showed 9 calls all 200 yet FAIL. Count is kept in
//     readings as an observation, not an assertion.)
//   third-party render-blocking resources (fonts.googleapis.com /
//     fonts.gstatic.com) are route+fulfilled with an empty stylesheet so an
//     offline/intranet host cannot pollute the console/network assertions
//     (design doc v4 §13 legacy #1 test-side; product-side font decision is
//     separate and pending)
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

function parseArgs(argv) {
  const args = { expect: 'default-off', apiKeyEnv: 'DOCUVISION_TRIAL_API_KEY' };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--base-url') args.baseUrl = argv[++i];
    else if (a === '--api-key-env') args.apiKeyEnv = argv[++i];
    else if (a === '--out-dir') args.outDir = argv[++i];
    else if (a === '--expect') args.expect = argv[++i];
    else if (a === '--file') args.file = argv[++i];
    else if (a === '--playwright') args.playwright = argv[++i];
    else throw new Error(`unknown arg: ${a}`);
  }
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

page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', (e) => consoleErrors.push(`PAGEERROR: ${e.message}`));
page.on('requestfailed', (r) => failedRequests.push(`${r.method()} ${r.url()} ${r.failure()?.errorText}`));
page.on('response', (r) => {
  if (r.url().includes('/api/v1/')) {
    apiResponses.push({ status: r.status(), method: r.request().method(),
                        path: r.url().split('/api/v1')[1] });
  }
});

// third-party render-blocking resources: fulfill with an empty stylesheet so
// they complete successfully (no console error / no failed request) even on
// hosts without public internet access (smoke 5.1-6b evidence, 2027-01-02)
for (const re of [/fonts\.googleapis\.com/, /fonts\.gstatic\.com/]) {
  await page.route(re, (route) =>
    route.fulfill({ status: 200, contentType: 'text/css', body: '' }));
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

  // calibrated G5 criteria (spec p063.json provenance, Ying 2027-01-02):
  // all /api/v1/* 200 + required call set; count recorded as observation.
  const REQUIRED_API = [/\/health$/, /\/document\/profile$/, /\/analyze$/,
                        /\/tasks\/[^/]+\/result$/];
  const apiAll200 = apiResponses.length > 0 && apiResponses.every((r) => r.status === 200);
  const requiredApiPresent = REQUIRED_API.every((re) =>
    apiResponses.some((r) => re.test(r.path || '')));
  const authDenied = apiResponses.some((r) => r.status === 401 || r.status === 403);
  // same-origin failed requests only: third-party failures (any non-page-origin
  // host not covered by the fonts route) are recorded as an observation, not a
  // product-defect assertion
  let pageOrigin = '';
  try { pageOrigin = new URL(args.baseUrl).origin; } catch { /* keep '' */ }
  const appFailed = failedRequests.filter((line) => {
    const url = line.split(' ')[1] || '';
    try { return new URL(url).origin === pageOrigin; } catch { return true; }
  });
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
  await page.screenshot({ path: resolve(args.outDir, 'ui_default_off.png'), fullPage: true });

  let verdict = 'PASS';
  if (authDenied) verdict = 'AUTH-DENIED';
  else if (!Object.values(assertions).every(Boolean)) verdict = 'FAIL';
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
