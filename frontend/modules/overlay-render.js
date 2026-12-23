/**
 * Document overlay rendering (v1.8.3 B3) - domain module (D10).
 *
 * The geometry half (normalizeAnnotationBbox / bboxFromPolygon / normalizeCoordSpace /
 * normalizeBboxToImageMatrix / remapBboxToImageSpace) used to live in utils/geometry.js
 * (B0b) and was retired in v1.9 S4: the module had no production importer left, so those
 * helpers no longer exist anywhere - the rendering half below is self-contained. It was
 * moved verbatim from app.js.
 *
 * Cross-domain deps are injected at boot because F3 forbids domain->domain imports:
 *   - D5 preview-paging: previewHelpers / resolveResultPageCount /
 *     syncPreviewPaginationControls / revokeCurrentPageImageUrl / getPdfPageImage /
 *     adjustDocumentSize  (injected from app.js now; B4 re-points the wiring to the
 *     preview-nav.js / preview-render.js exports - call sites stay untouched)
 *   - D8 pipeline: fetchTaskBlocks
 *   - D9 result-panels: updateContentText (E9)
 *   - D4 shell-init: initAnnotationInteractions (E10)
 * The module-scope "same-name binding" trick keeps every call site byte-identical;
 * app.js wires `initOverlayRender({ ... })` at module scope.
 */
import { API_BASE_URL } from './api-config.js';
import {
    currentPreviewPage, currentQueueItem, currentOriginalFileUrl, currentTaskId,
    currentPageImageUrl, lastRenderedAnalysisResult,
    setPreviewPage, setPageImageUrl, setLastRenderedAnalysisResult, setLastFetchedBlocks,
} from './preview-state.js';
import { escapeHtml } from './utils/dom.js';
import { formatAzureRoleLabel } from './utils/text.js';

const overlayLayerVisibility = {
    text: true,
    table: true,
    figure: true,
    header_footer: true,
    list: true,
    readingOrder: true,
    field: true,
};

let previewHelpers = function () { return {}; };
let resolveResultPageCount = function () { return 1; };
let syncPreviewPaginationControls = function () {};
let revokeCurrentPageImageUrl = function () {};
let getPdfPageImage = async function () { return null; };
let adjustDocumentSize = function () {};
let fetchTaskBlocks = async function () { return null; };
let updateContentText = function () {};
let initAnnotationInteractions = function () {};
// P16c (pack-p2b-v1): friendly label for the hover tooltip Field row (D9 export, injected).
let fieldLabelFor = function (name) { return String(name); };

/**
 * Wire the cross-domain dependencies (app.js assembly).
 */
export function initOverlayRender(deps = {}) {
    if (typeof deps.previewHelpers === 'function') previewHelpers = deps.previewHelpers;
    if (typeof deps.resolveResultPageCount === 'function') resolveResultPageCount = deps.resolveResultPageCount;
    if (typeof deps.syncPreviewPaginationControls === 'function') syncPreviewPaginationControls = deps.syncPreviewPaginationControls;
    if (typeof deps.revokeCurrentPageImageUrl === 'function') revokeCurrentPageImageUrl = deps.revokeCurrentPageImageUrl;
    if (typeof deps.getPdfPageImage === 'function') getPdfPageImage = deps.getPdfPageImage;
    if (typeof deps.adjustDocumentSize === 'function') adjustDocumentSize = deps.adjustDocumentSize;
    if (typeof deps.fetchTaskBlocks === 'function') fetchTaskBlocks = deps.fetchTaskBlocks;
    if (typeof deps.updateContentText === 'function') updateContentText = deps.updateContentText;
    if (typeof deps.initAnnotationInteractions === 'function') initAnnotationInteractions = deps.initAnnotationInteractions;
    if (typeof deps.fieldLabelFor === 'function') fieldLabelFor = deps.fieldLabelFor;
}

/**
 * Return SVG stroke/fill colors for a given block type.
 */
export function getSvgAnnotationColors(type) {
    const colorMap = {
        title:       { stroke: '#3b82f6', fill: 'rgba(59,130,246,0.10)' },
        subtitle:    { stroke: '#3b82f6', fill: 'rgba(59,130,246,0.10)' },
        heading:     { stroke: '#3b82f6', fill: 'rgba(59,130,246,0.10)' },
        paragraph:   { stroke: '#10b981', fill: 'rgba(16,185,129,0.08)' },
        text:        { stroke: '#10b981', fill: 'rgba(16,185,129,0.08)' },
        text_block:  { stroke: '#10b981', fill: 'rgba(16,185,129,0.08)' },
        table:       { stroke: '#f59e0b', fill: 'rgba(245,158,11,0.10)' },
        figure:      { stroke: '#ec4899', fill: 'rgba(236,72,153,0.10)' },
        image:       { stroke: '#ec4899', fill: 'rgba(236,72,153,0.10)' },
        header:      { stroke: '#8b5cf6', fill: 'rgba(139,92,246,0.08)' },
        page_header: { stroke: '#8b5cf6', fill: 'rgba(139,92,246,0.08)' },
        footer:      { stroke: '#6b7280', fill: 'rgba(107,114,128,0.08)' },
        page_footer: { stroke: '#6b7280', fill: 'rgba(107,114,128,0.08)' },
        list:        { stroke: '#06b6d4', fill: 'rgba(6,182,212,0.08)'  },
        list_item:   { stroke: '#06b6d4', fill: 'rgba(6,182,212,0.08)'  },
    };
    return colorMap[type] || { stroke: '#6b7280', fill: 'rgba(107,114,128,0.08)' };
}

export function getOverlayLayerType(type) {
    const normalized = String(type || '').toLowerCase();
    if (['table'].includes(normalized)) return 'table';
    if (['figure', 'image', 'chart', 'figure_title', 'figure_caption', 'table_caption', 'figure_table_chart_title'].includes(normalized)) return 'figure';
    if (['header', 'footer', 'page_header', 'page_footer'].includes(normalized)) return 'header_footer';
    if (['list', 'list_item'].includes(normalized)) return 'list';
    if (normalized === 'field') return 'field';
    return 'text';
}

export function shouldRenderOverlayType(type) {
    const layerType = getOverlayLayerType(type);
    return overlayLayerVisibility[layerType] !== false;
}

/** Backend page-image URL when a task exists, else the locally uploaded file URL. */
async function resolveOverlayImageUrl(page) {
    let imageUrl = currentOriginalFileUrl;
    if (currentTaskId) {
        try {
            // Always use backend page-image endpoint after analysis so the displayed
            // image stays in the same coordinate space as /blocks bboxes.
            revokeCurrentPageImageUrl();
            setPageImageUrl(await getPdfPageImage(currentTaskId, page));
            imageUrl = currentPageImageUrl;
        } catch (error) {
            console.error('Failed to get backend page image:', error);
            imageUrl = `${API_BASE_URL}/tasks/${currentTaskId}/page-image/${page}`;
        }
    }
    return imageUrl;
}

/** Image + empty SVG overlay markup that annotations are drawn into. */
function buildDocumentPreviewHtml(imageUrl) {
    return `
        <div class="document-preview-content">
            <div class="svg-annotation-wrapper">
                <img id="documentImage" src="${imageUrl || ''}"
                     style="display:block; max-width:100%; height:auto; border-radius:8px;"
                     alt="Document">
                <svg id="annotationSvgOverlay"
                     style="position:absolute;top:0;left:0;width:100%;height:100%;pointer-events:none;"
                     preserveAspectRatio="none"></svg>
                <div class="overlay-legend" aria-hidden="true"><span class="overlay-legend-item"><span class="overlay-legend-dot overlay-legend-dot--field"></span>Field</span><span class="overlay-legend-item"><span class="overlay-legend-dot overlay-legend-dot--items"></span>Line items</span></div>
            </div>
        </div>`;
}

/**
 * Reading-order badge (P0-C): drawn on top of a rect, never stealing its clicks.
 *
 * The /blocks endpoint surfaces reading_order from the envelope view layer; the badge
 * sits at the top-left of text/title regions so multi-column reading sequence is
 * visible. Figure/table boxes keep the number in the tooltip only (PaddleX often leaves
 * image block_order as None, so a badge would be a fallback counter). Gated by the
 * readingOrder overlay toggle; pointer-events stay disabled so rect clicks are never
 * stolen.
 */
function appendReadingOrderBadge(svg, svgNS, box, colors, type, readingOrder) {
    if (!(readingOrder > 0) || overlayLayerVisibility.readingOrder === false
        || getOverlayLayerType(type) !== 'text') return;

    const badgeFontSize = Math.max(12, Math.min(box.w, box.h) * 0.12);
    const label = document.createElementNS(svgNS, 'text');
    label.setAttribute('x', box.x1 + 4);
    label.setAttribute('y', box.y1 + badgeFontSize + 2);
    label.setAttribute('font-size', badgeFontSize);
    label.setAttribute('font-family', 'Inter, system-ui, sans-serif');
    label.setAttribute('font-weight', '700');
    label.setAttribute('fill', colors.stroke);
    label.setAttribute('stroke', '#ffffff');
    label.setAttribute('stroke-width', '0.4');
    label.setAttribute('paint-order', 'stroke');
    label.classList.add('svg-reading-order-badge');
    label.dataset.elementType = type;
    label.style.pointerEvents = 'none';
    label.textContent = String(readingOrder);
    svg.appendChild(label);
}

/** One annotation rect - geometry guard, type filter, tooltip and reading-order badge. */
function appendAnnotationRect(svg, block, idx) {
    const bbox = block.bbox || [];
    const x1 = Number(bbox[0] || 0);
    const y1 = Number(bbox[1] || 0);
    const x2 = Number(bbox[2] || 0);
    const y2 = Number(bbox[3] || 0);
    const w = Math.max(0, x2 - x1);
    const h = Math.max(0, y2 - y1);
    if (w <= 0 || h <= 0) return;

    const type = String(block.type || block.role || 'paragraph').toLowerCase();
    if (!shouldRenderOverlayType(type)) return;

    const colors = getSvgAnnotationColors(type);
    const role = formatAzureRoleLabel(type);
    const text = String(block.text || block.content || '');
    const displayContent = text.length > 100 ? text.substring(0, 100) + '...' : text;
    const rawConf = Number(block.confidence || 0);
    const confidencePercent = rawConf > 1 ? rawConf : rawConf * 100;
    const bboxStr = `${x1.toFixed(0)}, ${y1.toFixed(0)}, ${w.toFixed(0)} × ${h.toFixed(0)}`;

    const readingOrder = Number(block.reading_order);
    const hasReadingOrder = !isNaN(readingOrder) && readingOrder > 0;

    const tooltipData = { role, content: text, displayContent, bbox: bboxStr, confidence: confidencePercent, readingOrder: hasReadingOrder ? readingOrder : null };

    const svgNS = 'http://www.w3.org/2000/svg';
    const rect = document.createElementNS(svgNS, 'rect');
    rect.setAttribute('x', x1);
    rect.setAttribute('y', y1);
    rect.setAttribute('width', w);
    rect.setAttribute('height', h);
    rect.setAttribute('fill', colors.fill);
    rect.setAttribute('stroke', colors.stroke);
    rect.setAttribute('stroke-width', '2');
    rect.setAttribute('rx', '3');
    rect.classList.add('svg-annotation');
    rect.dataset.tooltipData = JSON.stringify(tooltipData);
    rect.dataset.elementType = type;
    rect.dataset.elementIndex = String(idx);
    rect.style.pointerEvents = 'auto';
    rect.style.cursor = 'pointer';
    svg.appendChild(rect);

    // Reading-order badge (P0-C). Drawn after the rect so it sits on top.
    appendReadingOrderBadge(svg, svgNS, { x1, y1, w, h }, colors, type, readingOrder);
}

const FIELD_ENHANCED_DOC_TYPES = ['invoice', 'receipt'];

/** F3 field layer applies to schema_version:2 fields_v2 of invoice/receipt only (A.6). */
function isEnhancedFieldsV2(fieldsV2) {
    if (!fieldsV2 || typeof fieldsV2 !== 'object') return false;
    if (Number(fieldsV2.schema_version) !== 2) return false;
    return FIELD_ENHANCED_DOC_TYPES.includes(String(fieldsV2.doc_type || '').toLowerCase());
}

/** A.3 field coloring: conf bands + uncertain dashed; not_present never draws.
 * P14 (pack-p2b-v1): conf checked on the RAW value -- the old Number() coercion
 * turned null into 0 (finite), leaving the gray branch unreachable (red boxes). */
export function getFieldAnnotationStyle(field) {
    const presence = String((field && field.presence) || 'present');
    if (presence === 'not_present') return null;
    if (presence === 'uncertain') return { stroke: '#f59e0b', fill: 'rgba(245,158,11,0.10)', dashed: true };
    const conf = field && field.confidence;
    if (!Number.isFinite(conf)) return { stroke: '#6b7280', fill: 'rgba(107,114,128,0.08)', dashed: false };
    if (conf >= 0.9) return { stroke: '#22c55e', fill: 'rgba(34,197,94,0.10)', dashed: false };
    if (conf >= 0.6) return { stroke: '#f59e0b', fill: 'rgba(245,158,11,0.10)', dashed: false };
    return { stroke: '#f43f5e', fill: 'rgba(244,63,94,0.10)', dashed: false };
}

/** Flat view polygon [x0,y0,x1,y1,...] (or [[x,y],...]) -> SVG rect box. */
function polygonToBox(polygon) {
    if (!Array.isArray(polygon) || polygon.length < 4) return null;
    const xs = [];
    const ys = [];
    if (Array.isArray(polygon[0])) {
        polygon.forEach((pt) => {
            if (Array.isArray(pt) && pt.length >= 2) { xs.push(Number(pt[0])); ys.push(Number(pt[1])); }
        });
    } else {
        for (let i = 0; i + 1 < polygon.length; i += 2) {
            xs.push(Number(polygon[i]));
            ys.push(Number(polygon[i + 1]));
        }
    }
    const validX = xs.filter(Number.isFinite);
    const validY = ys.filter(Number.isFinite);
    if (!validX.length || !validY.length) return null;
    const x1 = Math.min(...validX);
    const y1 = Math.min(...validY);
    const x2 = Math.max(...validX);
    const y2 = Math.max(...validY);
    if (x2 - x1 <= 0 || y2 - y1 <= 0) return null;
    return { x1, y1, w: x2 - x1, h: y2 - y1 };
}

/** One F3 field box built from a bbox.regions polygon. P16a (pack-p2b-v1):
 * the always-on `name: value` label is removed (Ying 12-23 ruling: information
 * goes to hover) -- the tooltip is the single channel, its Field row shows the
 * friendly label (P16c, via the injected fieldLabelFor). */
function appendFieldAnnotationRect(svg, name, field, idx, box, docType) {
    if (!shouldRenderOverlayType('field')) return;
    const style = getFieldAnnotationStyle(field);
    if (!style) return;
    const svgNS = 'http://www.w3.org/2000/svg';
    const rawValue = field && field.value != null ? field.value : '';
    const valueText = Array.isArray(rawValue) ? '' : String(rawValue);
    const conf = Number(field && field.confidence);
    const friendlyLabel = fieldLabelFor(name, docType, field);

    const rect = document.createElementNS(svgNS, 'rect');
    rect.setAttribute('x', box.x1);
    rect.setAttribute('y', box.y1);
    rect.setAttribute('width', box.w);
    rect.setAttribute('height', box.h);
    rect.setAttribute('fill', style.fill);
    rect.setAttribute('stroke', style.stroke);
    rect.setAttribute('stroke-width', '2');
    rect.setAttribute('rx', '3');
    if (style.dashed) rect.setAttribute('stroke-dasharray', '6 4');
    rect.classList.add('svg-annotation');
    rect.classList.add('svg-field-annotation');
    rect.dataset.elementType = 'field';
    rect.dataset.elementIndex = String(idx);
    rect.dataset.fieldName = String(name);
    rect.dataset.tooltipData = JSON.stringify({
        role: 'Field',
        // P16c: friendly name first (falls back to the raw name).
        fieldLabel: String(friendlyLabel || name),
        content: valueText,
        displayContent: valueText.length > 100 ? valueText.substring(0, 100) + '...' : valueText,
        bbox: `${box.x1.toFixed(0)}, ${box.y1.toFixed(0)}, ${box.w.toFixed(0)} × ${box.h.toFixed(0)}`,
        // P3 (pack-polish): real confidence (null -> tooltip '—', never a fake 0.0%) + three-state presence.
        confidence: Number.isFinite(conf) ? conf * 100 : null,
        presence: String((field && field.presence) || 'present'),
    });
    rect.style.pointerEvents = 'auto';
    rect.style.cursor = 'pointer';
    svg.appendChild(rect);
}

/**
 * F3 field layer: span channel draws nothing (plan b: page_text offsets have no
 * screen mapping); only bbox.regions[].polygon is drawn on its page.
 */
function renderFieldAnnotations(image, page, blocks) {
    const result = lastRenderedAnalysisResult;
    const view = (result && result.view) || {};
    const fieldsV2 = view.fields_v2;
    if (!isEnhancedFieldsV2(fieldsV2)) return;

    const svg = document.getElementById('annotationSvgOverlay');
    if (!svg) return;

    const imgW = Number(blocks && blocks.image_width) || Number(image && image.naturalWidth) || 1;
    const imgH = Number(blocks && blocks.image_height) || Number(image && image.naturalHeight) || 1;
    svg.setAttribute('viewBox', `0 0 ${imgW} ${imgH}`);

    const fields = (fieldsV2.fields && typeof fieldsV2.fields === 'object') ? fieldsV2.fields : {};
    const docType = String(fieldsV2.doc_type || '');
    const pageNumber = Number(page) || 1;
    Object.entries(fields).forEach(([name, field], idx) => {
        if (!field || typeof field !== 'object') return;
        if (Array.isArray(field.value)) return;
        const bbox = field.bbox;
        const regions = bbox && Array.isArray(bbox.regions) ? bbox.regions : [];
        regions.forEach((region) => {
            if (!region || Number(region.pageNumber || pageNumber) !== pageNumber) return;
            const box = polygonToBox(region.polygon);
            if (!box) return;
            appendFieldAnnotationRect(svg, name, field, idx, box, docType);
        });
    });

    // blocks-empty path returns before the trailing initAnnotationInteractions call;
    // bind here so field boxes stay clickable when no block payload exists.
    if (!blocks || !Array.isArray(blocks.blocks) || blocks.blocks.length === 0) {
        initAnnotationInteractions();
    }
}

/**
 * Fetch this page's blocks and draw the annotation overlay, then hand the
 * blocks to the text panel and re-bind the annotation interactions.
 */
async function renderAnnotationBlocks(image, page) {
    adjustDocumentSize();
    if (!currentTaskId) return;

    const blocks = await fetchTaskBlocks(currentTaskId, page);
    if (!blocks || !Array.isArray(blocks.blocks) || blocks.blocks.length === 0) {
        renderFieldAnnotations(image, page, blocks);
        return;
    }
    setLastFetchedBlocks(blocks);

    const svg = document.getElementById('annotationSvgOverlay');
    if (!svg) return;

    const imgW = Number(blocks.image_width) || image.naturalWidth || 1;
    const imgH = Number(blocks.image_height) || image.naturalHeight || 1;
    svg.setAttribute('viewBox', `0 0 ${imgW} ${imgH}`);

    blocks.blocks.forEach((block, idx) => {
        appendAnnotationRect(svg, block, idx);
    });

    renderFieldAnnotations(image, page, blocks);

    if (lastRenderedAnalysisResult) {
        updateContentText(lastRenderedAnalysisResult);
    }
    initAnnotationInteractions();
}

/**
 * Render document with annotations overlay
 */
export async function renderDocumentWithAnnotations(result, pageNum = currentPreviewPage) {
    const documentPage = document.getElementById('documentPage');
    if (!documentPage) return;

    setLastRenderedAnalysisResult(result);

    const totalPages = resolveResultPageCount(result, currentQueueItem);
    const page = previewHelpers().normalizePreviewPage
        ? previewHelpers().normalizePreviewPage(pageNum, totalPages)
        : Math.min(Math.max(1, pageNum), totalPages);
    setPreviewPage(page);
    syncPreviewPaginationControls(totalPages, page);
    setLastFetchedBlocks(null);

    const imageUrl = await resolveOverlayImageUrl(page);

    documentPage.innerHTML = buildDocumentPreviewHtml(imageUrl);

    const image = document.getElementById('documentImage');
    if (!image) return;

    const renderBlocks = () => renderAnnotationBlocks(image, page);

    if (image.complete && image.naturalWidth > 0) {
        await renderBlocks();
    } else {
        image.addEventListener('load', renderBlocks, { once: true });
    }
}

/**
 * Render text preview (fallback)
 */
export function renderTextPreview(result) {
    const documentPage = document.getElementById('documentPage');
    if (!documentPage) return;

    const docInfo = result.document_info || {};
    const fileName = docInfo.file_name || 'Document';
    const pages = docInfo.pages || result.layout?.total_pages || result.page_count || 1;

    // Get text content for preview (Analysis view)
    const textBlocks = result.text_blocks || [];
    const fullText = result.full_text || '';
    const layout = result.layout || {};
    const elements = layout.elements || [];

    // Try to get text from various sources
    let previewText = '';
    if (fullText) {
        previewText = fullText.substring(0, 2000); // Limit preview length
    } else if (textBlocks.length > 0) {
        previewText = textBlocks.slice(0, 10).map(b => b.text || '').join('\n\n').substring(0, 2000);
    } else if (elements.length > 0) {
        const textElements = elements.filter(el => el.text && el.type !== 'table').slice(0, 10);
        previewText = textElements.map(el => el.text).join('\n\n').substring(0, 2000);
    }

    // Create document preview with extracted text content (Analysis view)
    let html = '<div class="document-preview-content">';
    html += '<div class="preview-header-info" style="margin-bottom: 20px; padding-bottom: 15px; border-bottom: 1px solid #e5e7eb;">';
    html += `<h3 style="margin: 0 0 8px 0; color: #1f2937; font-size: 18px;">${escapeHtml(fileName)} (Text Preview)</h3>`;
    html += `<p style="margin: 0; color: #6b7280; font-size: 14px;">${pages} page${pages !== 1 ? 's' : ''} · Extracted Text</p>`;
    html += '</div>';

    if (previewText) {
        html += '<div class="preview-text-content" style="padding: 20px; background: #f9fafb; border-radius: 8px; max-height: 600px; overflow-y: auto;">';
        html += '<div style="white-space: pre-wrap; line-height: 1.6; color: #374151; font-size: 14px;">';
        html += escapeHtml(previewText);
        if ((fullText && fullText.length > 2000) || (textBlocks.length > 10) || (elements.length > 10)) {
            html += '<p style="margin-top: 15px; color: #6b7280; font-style: italic;">...</p>';
            html += '<p style="color: #6b7280; font-size: 12px;">(Preview truncated. Use the Text tab to view full content.)</p>';
        }
        html += '</div>';
        html += '</div>';
    } else {
        html += '<div class="preview-text-preview" style="padding: 40px; text-align: center; color: #6b7280;">';
        html += '<p>No text content available for preview</p>';
        html += '<p style="font-size: 14px; margin-top: 10px;">Use the tabs above to view structure, text, and tables</p>';
        html += '</div>';
    }

    html += '</div>';
    documentPage.innerHTML = html;
}

/**
 * Highlight corresponding item in results panel
 */
export function highlightResultItem(elementType, elementIndex) {
    // This would scroll to and highlight the corresponding item in the structure view
    // Implementation depends on structure view structure
    if (String(elementType) === 'field') {
        const idx = String(elementIndex);
        document.querySelectorAll('.kie-field-card[data-field-index]').forEach((card) => {
            const on = card.dataset.fieldIndex === idx;
            card.classList.toggle('kie-field-card-active', on);
            if (on && typeof card.scrollIntoView === 'function') {
                card.scrollIntoView({ block: 'nearest' });
            }
        });
        document.querySelectorAll('.svg-annotation').forEach((rect) => {
            const on = rect.dataset.elementType === 'field' && rect.dataset.elementIndex === idx;
            rect.classList.toggle('svg-annotation-active', on);
        });
    }
    console.log('Highlighting:', elementType, elementIndex);
}
