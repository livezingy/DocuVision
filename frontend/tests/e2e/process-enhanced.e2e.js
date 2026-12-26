/* global getComputedStyle, window */
const fs = require('node:fs');
const { test, expect } = require('./helpers/coverage');
const { installProApiMocks } = require('./helpers/mock-pro-api');
const { gotoApp } = require('./helpers/app-boot');
const { sampleImagePath, zipEntryNames, TINY_PNG_BYTES } = require('./helpers/e2e-fixtures');

const INDEX_URL = process.env.PW_INDEX_URL || 'http://127.0.0.1:8000/frontend/index.html';

/**
 * P-KIE-P3 enhanced-domain e2e assertions (invoice/receipt fields_v2).
 * The P3 PR noted zero e2e coverage for the enhanced domain; these cases pin
 * the five-segment direct output, the sub-tab bar mode switch, the locate flash
 * (P12) and the clearResultsDisplay transient reset.
 */
test.describe('UI-EN Enhanced domain', () => {
  test.beforeEach(async ({ page }) => {
    await installProApiMocks(page, { qualityPreset: 'enhanced_invoice' });
    await gotoApp(page, INDEX_URL);
    await page.locator('#fileInput').setInputFiles(sampleImagePath());
    await expect(page.locator('#queueList .queue-item').first()).toHaveCount(1);
    await page.locator('#runAnalysisBtn').click();
    await expect(page.locator('#queueList .queue-item').first()).toHaveClass(/completed/, { timeout: 30000 });
  });

  test('UI-EN-01 enhanced invoice renders direct output without sub-tabs', async ({ page }) => {
    await expect(page.locator('.content-sub-tabs')).toBeHidden();
    await expect(page.locator('#contentFieldsView')).toHaveClass(/active/);
    await expect(page.locator('#kieV2Panels')).toBeVisible();

    const segments = [
      '#kieSummaryPanel',
      '#kieFieldsPanel',
      '#kieLineItemsPanel',
      '#kieValidationPanel',
      '#kieOtherTablesPanel',
      '#kieResultFooter',
    ];
    for (const selector of segments) {
      await expect(page.locator(selector)).toBeVisible();
    }
    const order = await page.locator('#kieV2Panels > .kie-panel, #kieV2Panels > .kie-result-footer').evaluateAll(
      (nodes) => nodes.map((node) => node.id),
    );
    expect(order).toEqual([
      'kieSummaryPanel', 'kieFieldsPanel', 'kieLineItemsPanel', 'kieValidationPanel',
      'kieOtherTablesPanel', 'kieResultFooter',
    ]);

    await expect(page.locator('#kieSummaryHost')).toContainText('2 present');
    await expect(page.locator('#kieSummaryHost')).toContainText('1 not present');
    await expect(page.locator('#kieSummaryHost')).toContainText('mean conf —');
    await expect(page.locator('#kieSummaryHost')).toContainText('3 fields');

    await expect(page.locator('#contentFieldsV2 .kie-field-card')).toHaveCount(3);
    await expect(page.locator('#contentFieldsV2 .kie-field-card[data-field-name="invoice_number"]'))
      .toContainText('Invoice Number');
    await expect(page.locator('#contentFieldsV2 .kie-field-card--not-present'))
      .toContainText('NOT PRESENT');

    await expect(page.locator('#contentLineItems .kie-line-items-table tbody tr')).toHaveCount(2);
    await expect(page.locator('#contentLineItems')).toContainText('Consulting Services');
    await expect(page.locator('#contentLineItems')).toContainText('Document Fee');
    await expect(page.locator('#contentValidation .kie-validation-row--pass')).toHaveCount(2);

    // Package A: additive collapsed section for the non-line-item detected table.
    const details = page.locator('#kieOtherTables .kie-other-tables-details');
    await expect(details).toHaveCount(1);
    await expect(details.locator('summary')).toHaveText('Other Detected Tables (1)');
    await expect(details).not.toHaveAttribute('open', '');
    const poCell = details.locator('td', { hasText: 'PO-3333' });
    await expect(poCell).toBeHidden();
    await details.locator('summary').click();
    await expect(poCell).toBeVisible();
    await expect(page.locator('#contentLineItems .kie-line-items-table tbody tr')).toHaveCount(2);
  });

  test('UI-EN-02 locate button flashes the preview field box', async ({ page }) => {
    const locate = page.locator('.kie-field-locate[data-locate-index="0"]');
    await expect(locate).toBeVisible();
    const rect = page.locator('.svg-field-annotation[data-element-index="0"]');
    await expect(rect).toHaveCount(1);

    await locate.click();
    await expect(rect).toHaveClass(/svg-field-flash/);
    const anim = await rect.evaluate((el) => {
      const style = getComputedStyle(el);
      return { name: style.animationName, duration: style.animationDuration, count: style.animationIterationCount };
    });
    expect(anim).toEqual({ name: 'svgFieldFlash', duration: '0.6s', count: '3' });
    await expect(page.locator('#contentFieldsV2 .kie-field-card[data-field-index="0"]'))
      .toHaveClass(/kie-field-card-active/);
  });

  test('UI-EN-03 clearResultsDisplay restores the sub-tab bar', async ({ page }) => {
    await expect(page.locator('.content-sub-tabs')).toBeHidden();
    await page.locator('#queueList .queue-item .queue-item-action').first().click();
    await expect(page.locator('.content-sub-tabs')).not.toHaveClass(/hidden/);
    await expect(page.locator('.content-sub-tabs')).toBeVisible();
  });
});

async function runEnhancedAnalysis(page, options) {
  const mock = await installProApiMocks(page, options);
  await gotoApp(page, INDEX_URL);
  await page.locator('#fileInput').setInputFiles(sampleImagePath());
  await expect(page.locator('#queueList .queue-item').first()).toHaveCount(1);
  await page.locator('#runAnalysisBtn').click();
  await expect(page.locator('#queueList .queue-item').first()).toHaveClass(/completed/, { timeout: 30000 });
  return mock;
}

/**
 * P-KIE-P4 (UI-EN-04/05/06): Review List modal, Proof Pack download and
 * Push to Google Sheets, driven by the mocked API (no live backend).
 */
test.describe('UI-EN Enhanced export & review list (P-KIE-P4)', () => {
  test('UI-EN-04 perturbed receipt Review List opens the flagged row and locates it', async ({ page }) => {
    await runEnhancedAnalysis(page, { qualityPreset: 'enhanced_receipt_perturbed' });

    const reviewBtn = page.locator('#btnReviewList');
    await expect(reviewBtn).toHaveClass(/kie-review-btn--warn/);
    await expect(reviewBtn).toContainText('1 flagged');
    await expect(reviewBtn).toBeEnabled();
    await expect(page.locator('#contentValidation .kie-validation-row--fail')).toHaveCount(1);

    await reviewBtn.click();
    const modal = page.locator('#reviewListModal');
    await expect(modal).toHaveClass(/active/);
    await expect(page.locator('#reviewListModalTitle')).toHaveText('Review List');
    const items = modal.locator('.review-list-item');
    await expect(items).toHaveCount(1);
    await expect(items.first()).toContainText('total == subtotal + tax');
    await expect(items.first()).toContainText('lhs: 999');
    await expect(items.first()).toContainText('rhs: 99');
    await expect(modal.locator('input, textarea, select')).toHaveCount(0);

    await items.first().click();
    await expect(page.locator('#contentValidation .kie-validation-row--fail'))
      .toHaveClass(/kie-validation-row--flash/);
    await page.keyboard.press('Escape');
    await expect(modal).not.toHaveClass(/active/);
  });

  test('UI-EN-05 Export Proof Pack downloads a zip with original, report and manifest', async ({ page }) => {
    await runEnhancedAnalysis(page, { qualityPreset: 'enhanced_invoice' });

    const btn = page.locator('#btnExportProofPack');
    await expect(btn).toBeEnabled();
    const downloadPromise = page.waitForEvent('download');
    await btn.click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/proofpack\.zip$/);

    const filePath = await download.path();
    const buf = fs.readFileSync(filePath);
    expect(buf.subarray(0, 4).toString('latin1')).toBe('PK\u0003\u0004');
    expect(zipEntryNames(buf)).toEqual(
      expect.arrayContaining(['original.png', 'report.json', 'manifest.json']),
    );
    expect(buf.includes(TINY_PNG_BYTES)).toBe(true);
    const text = buf.toString('utf8');
    expect(text).toContain('"kie_meta"');
    expect(text).toContain('"input_kind": "image"');
    await expect(page.locator('.notification.notification-success')).toContainText('Proof Pack downloaded');
    await expect(btn).toBeEnabled();
  });

  test('UI-EN-06 Push to Google Sheets reports success and the not-configured error', async ({ page }) => {
    await runEnhancedAnalysis(page, { qualityPreset: 'enhanced_invoice' });

    const btn = page.locator('#btnPushSheets');
    await expect(btn).toBeEnabled();
    await btn.click();
    await expect(page.locator('.notification.notification-success'))
      .toContainText('Pushed 2 rows to Google Sheets');
    await expect(btn).toBeEnabled();

    // Unconfigured leg: answer the 409 in-page (same status/body as the backend). A real
    // network 409 makes Chromium log "Failed to load resource" as a console.error, which
    // the runtime-error gate would flag; P-KIE-P4 keeps expected-errors.json empty.
    await page.evaluate(() => {
      const originalFetch = window.fetch.bind(window);
      window.fetch = async (input, init) => {
        const url = typeof input === 'string' ? input : input.url;
        if (url.includes('/sheets-push')) {
          return new Response(JSON.stringify({
            detail: 'Sheets export not configured: missing GOOGLE_SERVICE_ACCOUNT_FILE credentials',
          }), { status: 409, headers: { 'Content-Type': 'application/json' } });
        }
        return originalFetch(input, init);
      };
    });
    await btn.click();
    const errorNote = page.locator('.notification.notification-error');
    await expect(errorNote).toContainText('Push to Google Sheets failed');
    await expect(errorNote).toContainText('not configured');
    await expect(btn).toBeEnabled();
  });
});
