/**
 * Mock Pro API routes for UI E2E (no GPU / no live analyze required).
 */

const { TINY_PDF_BYTES, TINY_PNG_BYTES, buildStoredZip } = require('./e2e-fixtures');

const API_PREFIX = '**/api/v1';

function jsonResponse(body, status = 200) {
  return {
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  };
}

/**
 * Real-shape quality payloads (v1.9 S1 / P-007). Field names and values mirror
 * backend/app/models/api_models.py defaults + document_pipeline_orchestrator.py writes:
 * `kie_confidence_source` is non-empty only on attempted && succeeded; kie_stage is
 * "" / "completed" / "runtime_error" / "skipped_doc_type" (the backend never produces
 * the legacy 'skipped' the old mock used, which kept the quality panel hidden forever).
 */
function buildQuality(options = {}) {
  switch (options.qualityPreset) {
    case 'kie_ok':
      return {
        kie_attempted: true,
        kie_stage: 'completed',
        kie_confidence_source: 'qwen2.5-vl',
        kie_confidence_avg: 0.873,
        kie_fields_count: 12,
        kie_production_hit: true,
        kie_production_reason: '',
        kie_error_message: '',
      };
    case 'kie_failed':
      return {
        kie_attempted: true,
        kie_stage: 'runtime_error',
        kie_confidence_source: '',
        kie_confidence_avg: 0.0,
        kie_fields_count: 0,
        kie_production_hit: false,
        kie_production_reason: '',
        kie_error_message: 'KIE engine failed: runtime error',
      };
    default:
      // layout / backfill: KIE never attempted (non-KIE run).
      return {
        kie_attempted: false,
        kie_stage: '',
        kie_confidence_source: '',
        kie_confidence_avg: 0.0,
        kie_fields_count: 0,
        kie_production_hit: false,
        kie_production_reason: '',
        kie_error_message: '',
      };
  }
}

/**
 * Minimal real-shape enhanced invoice result (fields_v2 schema_version:2).
 * Mirrors the P3 trial envelope: 3 scalar top-level fields (2 present with
 * confidence=null, 1 not_present), 2 line-item rows, 2 passing conservation
 * equations, and bbox.regions polygons for the F3 field overlay layer.
 */
function mockEnhancedInvoice() {
  const region = (x1, y1, x2, y2) => ({
    pageNumber: 1,
    polygon: [x1, y1, x2, y1, x2, y2, x1, y2],
  });
  const field = (value, presence = 'present', regions = null) => ({
    value,
    confidence: null,
    presence,
    bbox: regions ? { regions } : null,
  });
  const lineRow = (description, quantity, amount) => ({
    description: { value: description, confidence: 0.9, presence: 'present' },
    quantity: { value: quantity, confidence: 0.9, presence: 'present' },
    unit: { value: 'hours', confidence: null, presence: 'present' },
    unit_price: { value: '30.00', confidence: null, presence: 'present' },
    tax: { value: '6.00', confidence: null, presence: 'present' },
    amount: { value: amount, confidence: null, presence: 'present' },
  });
  return {
    document_info: { pages: 1, file_name: 'sample-invoice.png' },
    layout: { total_pages: 1 },
    text_blocks: [{ content: 'INV-100', page: 1 }],
    // Two detected tables: p1_e7 is the line-items table consumed by
    // fields_v2.fields.items; p1_e8 is header metadata surfaced by Package A.
    tables: [
      {
        id: 'p1_e7',
        data: [
          ['DATE', 'ITEM CODE', 'DESCRIPTION', 'QTY', 'UM', 'PRICE', 'TAX', 'AMOUNT'],
          ['3/4/2021', 'A123', 'Consulting Services', '2', 'hours', '$30.00', '$6.00', '$60.00'],
          ['3/5/2021', 'B456', 'Document Fee', '3', '', '$10.00', '$3.00', '$30.00'],
        ],
      },
      {
        id: 'p1_e8',
        data: [
          ['SALESPERSON', 'P.O.NUMBER', 'REQUISITIONER', 'SHIPPED VIA', 'F.O.B.POINT', 'TERMS'],
          ['', 'PO-3333', '', '', '', ''],
        ],
      },
    ],
    kie_validation_conservation: [
      { equation: 'subtotal == sum(items.amount)', lhs: 100.0, rhs: 100.0, passed: true },
      { equation: 'len(items) == sum_items_count', lhs: 2, rhs: 2, passed: true },
    ],
    view: {
      fields: {},
      fields_v2: {
        schema_version: 2,
        doc_type: 'invoice',
        fields: {
          invoice_number: field('INV-100', 'present', [region(10, 10, 120, 30)]),
          seller_tax_id: field('', 'not_present'),
          total: field('110.00', 'present', [region(10, 60, 90, 80)]),
          items: {
            value: [lineRow('Consulting Services', '2', '60.00'), lineRow('Document Fee', '3', '30.00')],
            confidence: null,
            presence: 'present',
            bbox: null,
          },
        },
      },
    },
    quality: {
      ...buildQuality({ qualityPreset: 'kie_ok' }),
      kie_items_count: 2,
    },
  };
}

function mockEnhancedReceiptPerturbed() {
  const base = mockEnhancedInvoice();
  const field = (value, presence = 'present') => ({
    value,
    confidence: null,
    presence,
    bbox: null,
  });
  return {
    ...base,
    document_info: { pages: 1, file_name: 'sample-receipt.png' },
    kie_validation_conservation: [
      { equation: 'subtotal == sum(items.amount)', lhs: 90.0, rhs: 90.0, passed: true },
      { equation: 'total == subtotal + tax', lhs: 999.0, rhs: 99.0, passed: false },
    ],
    view: {
      fields: {},
      fields_v2: {
        schema_version: 2,
        doc_type: 'receipt',
        fields: {
          merchant_name: field('Corner Cafe', 'present'),
          receipt_number: field('R-2042', 'present'),
          subtotal: field('90.00', 'present'),
          tax: field('9.00', 'present'),
          total: field('999.00', 'present'),
          items: {
            value: base.view.fields_v2.fields.items.value,
            confidence: null,
            presence: 'present',
            bbox: null,
          },
        },
      },
    },
  };
}

function mockResult(pageCount, options = {}) {
  if (options.qualityPreset === 'enhanced_invoice') {
    return mockEnhancedInvoice();
  }
  if (options.qualityPreset === 'enhanced_receipt_perturbed') {
    return mockEnhancedReceiptPerturbed();
  }
  const base = {
    document_info: { pages: pageCount, file_name: 'sample.pdf' },
    layout: { total_pages: pageCount },
    text_blocks: [{ content: 'Hello world', page: 1 }],
    tables: [],
    view: { fields: {} },
    quality: buildQuality(options),
  };

  if (options.useMappedResult) {
    const template = options.tableTemplate || 'bank_statement';
    return {
      ...base,
      table_template: template,
      mapped_table_rows: [
        {
          template,
          page: 1,
          row_index: 0,
          transaction_date: '2026-01-15',
          description: 'Wire transfer',
          amount: '-250.00',
          balance: '1,250.00',
        },
      ],
    };
  }

  if (options.qualityPreset === 'backfill') {
    // Non-KIE run with selective text-layer backfill: quality panel must show
    // Tables + Backfill but no KIE lines (P-007 e2e case).
    return {
      ...base,
      view: { fields: {}, tables: Array.from({ length: 16 }, () => ({})) },
      quality: {
        ...base.quality,
        table_backfill: {
          enabled: true,
          cells_candidates: 588,
          cells_backfilled: 89,
          backfill_rate: 0.15136054421768708,
        },
      },
    };
  }

  return base;
}

function mockHealthPayload(apiVersion = '1.4.0') {
  return {
    status: 'ok',
    api_version: apiVersion,
    layout: { ready: true },
    table: { ready: true, strategy: 'layout_first' },
    kie: { model_loaded: false },
  };
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {object} [options]
 * @param {number} [options.pageCount]
 * @param {boolean} [options.useMappedResult]
 * @param {string} [options.tableTemplate]
 * @param {string} [options.documentProfileType] pdf_digital | pdf_scan | image
 * @param {string} [options.suggestedDocumentType] classifier hint shown as non-binding UI suggestion (default 'auto' = hidden)
 * @param {number} [options.classificationConfidence] 0-1 confidence for the suggestion (default 0 = hidden)
 * @param {string} [options.apiVersion]
 * @param {string} [options.qualityPreset] backfill | kie_ok | kie_failed | enhanced_invoice (default = non-KIE run)
 */
async function installProApiMocks(page, options = {}) {
  const pageCount = options.pageCount ?? 1;
  const tasks = new Map();
  const apiVersion = options.apiVersion ?? '1.4.0';
  const documentProfileType = options.documentProfileType ?? 'pdf_digital';
  const suggestedDocumentType = options.suggestedDocumentType ?? 'auto';
  const classificationConfidence = options.classificationConfidence ?? 0;

  await page.route(/\/api\/v1\/health$/i, async (route) => {
    await route.fulfill(jsonResponse(mockHealthPayload(apiVersion)));
  });
  await page.route(/\/health$/i, async (route) => {
    await route.fulfill(jsonResponse(mockHealthPayload(apiVersion)));
  });

  await page.route(`${API_PREFIX}/engines`, async (route) => {
    await route.fulfill(
      jsonResponse({
        layout: ['ppstructure'],
        ocr: ['paddleocr'],
        table: ['layout_first'],
      }),
    );
  });

  await page.route(/http:\/\/(127\.0\.0\.1|localhost):8000\/?(\?.*)?$/, async (route) => {
    if (route.request().method() !== 'GET') {
      await route.continue();
      return;
    }
    await route.fulfill(jsonResponse({ name: 'DocuVision', version: apiVersion }));
  });

  await page.route(`${API_PREFIX}/document/profile`, async (route) => {
    await route.fulfill(
      jsonResponse({
        detected_file_type: documentProfileType,
        suggested_routing: documentProfileType === 'pdf_digital' ? 'docuvision_core' : 'ppstructure',
        suggested_document_type: suggestedDocumentType,
        classification_confidence: classificationConfidence,
        file_name: 'sample.pdf',
      }),
    );
  });

  await page.route(`${API_PREFIX}/upload`, async (route) => {
    const taskId = `task-${tasks.size + 1}`;
    tasks.set(taskId, { status: 'uploaded', page_count: pageCount });
    await route.fulfill(
      jsonResponse({
        task_id: taskId,
        page_count: pageCount,
        file_name: 'sample.pdf',
      }),
    );
  });

  await page.route(`${API_PREFIX}/analyze`, async (route) => {
    const taskId = `analyze-${Date.now()}`;
    tasks.set(taskId, { status: 'completed' });
    await route.fulfill(jsonResponse({ task_id: taskId, status: 'processing' }));
  });

  await page.routeWebSocket(`${API_PREFIX}/tasks/**/ws**`, (ws) => {
    const completed = JSON.stringify({
      type: 'completed',
      message: 'Processing completed',
      progress: 100,
    });
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      ws.send(completed);
      ws.close();
    };

    ws.onMessage((message) => {
      if (message === 'ping') {
        ws.send('pong');
        return;
      }
      finish();
    });

    setTimeout(finish, 0);
  });

  await page.route(/\/api\/v1\/tasks\//, async (route) => {
    const url = route.request().url();
    if (url.includes('/proofpack')) {
      const taskId = url.split('/tasks/')[1]?.split('/')[0] || 'task-1';
      const zip = buildStoredZip([
        { name: 'original.png', data: TINY_PNG_BYTES },
        { name: 'annotated.pdf', data: Buffer.from('%PDF-1.4 degraded image proof pack') },
        { name: 'report.html', data: '<html><body><h1>Proof report</h1></body></html>' },
        {
          name: 'report.json',
          data: JSON.stringify({ kie_meta: { doc_type: 'invoice' }, kie_fields: [], validation_conservation: [] }, null, 2),
        },
        {
          name: 'manifest.json',
          data: JSON.stringify({
            generator: 'docuvision',
            task_id: taskId,
            input_kind: 'image',
            degraded: { image: true },
            entries: ['original.png', 'annotated.pdf', 'report.html', 'report.json', 'manifest.json'],
          }, null, 2),
        },
      ]);
      await route.fulfill({
        status: 200,
        contentType: 'application/zip',
        headers: {
          'Content-Disposition': `attachment; filename="invoice_${taskId}_proofpack.zip"`,
          'Access-Control-Expose-Headers': 'Content-Disposition',
          'Access-Control-Allow-Origin': '*',
        },
        body: zip,
      });
      return;
    }
    if (url.includes('/sheets-push')) {
      const taskId = url.split('/tasks/')[1]?.split('/')[0] || 'task-1';
      await route.fulfill(jsonResponse({
        task_id: taskId,
        spreadsheet_id: 'mock-sheet-id',
        worksheet: 'DocuVision',
        appended: 2,
        replaced_tasks: 0,
        skipped: null,
        spreadsheet_url: 'https://docs.google.com/spreadsheets/d/mock-sheet-id',
      }));
      return;
    }
    if (url.includes('/result')) {
      await route.fulfill(jsonResponse(mockResult(pageCount, options)));
      return;
    }
    if (url.includes('/blocks')) {
      await route.fulfill(jsonResponse({ blocks: [] }));
      return;
    }
    if (url.includes('/page-image/')) {
      const png = Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
        'base64',
      );
      await route.fulfill({
        status: 200,
        contentType: 'image/png',
        body: png,
      });
      return;
    }
    if (url.includes('/cancel')) {
      await route.fulfill(jsonResponse({ status: 'cancelled' }));
      return;
    }
    const taskId = url.split('/tasks/')[1]?.split('/')[0] || 'task-1';
    const state = tasks.get(taskId) || { status: 'completed' };
    await route.fulfill(
      jsonResponse({
        task_id: taskId,
        status: state.status,
        progress: 100,
        message: 'Done',
      }),
    );
  });

  await page.route(`${API_PREFIX}/pdf-tools/merge`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/pdf',
      body: TINY_PDF_BYTES,
    });
  });

  await page.route(`${API_PREFIX}/pdf-tools/metadata`, async (route) => {
    await route.fulfill(
      jsonResponse({
        title: 'Mock bank statement',
        page_count: 2,
        pages: 2,
        author: 'DocuVision E2E',
      }),
    );
  });

  await page.route(`${API_PREFIX}/pdf-tools/split`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/pdf',
      body: TINY_PDF_BYTES,
    });
  });
}

module.exports = { installProApiMocks, jsonResponse, API_PREFIX, mockResult, mockHealthPayload };
