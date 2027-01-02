"""Proof Pack report literal tables (v1.8.1 D6).

The two language tables (en / zh) of the one-page proof report, split out of
``proof_report.py`` verbatim when P-063 pushed that module over the 500-line
budget (2027-01-02) -- the same way ``proof_report_kie.py`` holds the KIE
tables (``KIE_LITERALS``) and sections. ``LITERALS`` is finalised at import
time by merging the KIE tables in; import it from here, never reach into
``proof_report`` for a private name.
"""

from __future__ import annotations

from typing import Dict

from app.services.proof_report_kie import KIE_LITERALS

PRIVACY_TEXT = "Processed in a private environment. Files deleted after delivery."

# Two literal tables (v1.8.1 D6) — no i18n framework for two languages.
LITERALS: Dict[str, Dict[str, str]] = {
    "en": {
        "title": "Document Proof Report",
        "pages": "Pages",
        "processed": "Processed at",
        "task": "Task",
        "engines": "Engines",
        "card_confirmed": "Verified cells (zero-error)",
        "card_backfilled": "Corrected cells",
        "card_mismatch": "Needs your review",
        "card_text_layer": "Text-layer trusted pages",
        "card_cell_conf": "Low-conf / unmeasured cells (preview cut {cut})",
        "tables_title": "Tables",
        "col_page": "Page",
        "col_table": "Table",
        "col_size": "Rows × Cols",
        "col_confirmed": "Verified",
        "col_backfilled": "Corrected",
        "col_mismatch": "Review",
        "col_coverage": "Verified coverage",
        "col_cell_conf": "Low / unmeasured",
        "review_title": "Cells we recommend you review",
        "review_note": "The two layers disagree; the OCR value was kept.",
        "demo_title": "Sample of corrected values (OCR → text layer)",
        "col_ocr": "OCR value",
        "col_new": "Corrected value",
        "col_reason": "Reason",
        "figures_title": "Figure exports",
        "verdicts_title": "Page text-layer verdicts",
        "annotation_title": "Annotation coverage",
        "footer_privacy": PRIVACY_TEXT,
        "no_aligned": "no aligned text-layer line",
        "coverage_none": "—",
        "truncated_note": "…and {n} more mismatches beyond the 50-entry cap (see mismatch_details_truncated in report.json)",
        "consistency_warning": "Note: per-table counts differ from document totals (legacy result file).",
        "doc_skipped": "This document was processed in a transformed coordinate space, so no annotation could be aligned to the original pages. Reason: {reason}",
        "annotated_pages": "{n} of {total} pages carry annotations",
        "skipped_pages": "skipped pages: {detail}",
        "grid_note": "Verified/corrected boxes are anchored to the printed characters themselves (exact). Values we could not confidently align are not drawn — they are listed in the review section and report.json.",
    },
    "zh": {
        "title": "文档核验报告",
        "pages": "页数",
        "processed": "处理时间",
        "task": "任务",
        "engines": "引擎",
        "card_confirmed": "已核对格（逐字零错）",
        "card_backfilled": "已修正格",
        "card_mismatch": "建议人工复核",
        "card_text_layer": "文本层可信页",
        "card_cell_conf": "低置信 / 未测量格（预览切点 {cut}）",
        "tables_title": "表格",
        "col_page": "页码",
        "col_table": "表",
        "col_size": "行 × 列",
        "col_confirmed": "已核对",
        "col_backfilled": "已修正",
        "col_mismatch": "待复核",
        "col_coverage": "核对覆盖率",
        "col_cell_conf": "低置信 / 未测量",
        "review_title": "建议人工复核的单元格",
        "review_note": "两个层不一致，已保留 OCR 原值。",
        "demo_title": "修正值抽样（OCR → 文本层）",
        "col_ocr": "OCR 原值",
        "col_new": "修正后值",
        "col_reason": "对齐原因",
        "figures_title": "图片导出",
        "verdicts_title": "页级文本层判定",
        "annotation_title": "标注覆盖",
        "footer_privacy": "在私有环境中处理，交付后删除文件。",
        "no_aligned": "未能对齐文本层",
        "coverage_none": "—",
        "truncated_note": "…另有 {n} 条不匹配超出 50 条上限（见 report.json 的 mismatch_details_truncated）",
        "consistency_warning": "注意：逐表计数与全文档总数不一致（旧版结果文件）。",
        "doc_skipped": "该文档在变换坐标系下处理，无法对齐原始页面标注。原因：{reason}",
        "annotated_pages": "{n} / {total} 页含标注",
        "skipped_pages": "跳过页：{detail}",
        "grid_note": "说明：已核对/已修正框直接锚定在页面印刷字符上（精确）；未能可信对齐的数值不画框，明细见复核清单与 report.json。",
    },
}

for _lang, _kie_literals in KIE_LITERALS.items():
    LITERALS[_lang].update(_kie_literals)
