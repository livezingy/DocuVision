/* global getComputedStyle */
const { test, expect } = require('./helpers/coverage');
const { installProApiMocks } = require('./helpers/mock-pro-api');
const { gotoApp } = require('./helpers/app-boot');
const { sampleImagePath } = require('./helpers/e2e-fixtures');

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
