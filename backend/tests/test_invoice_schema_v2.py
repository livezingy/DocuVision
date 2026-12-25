"""P-KIE-P1 B1: invoice.yaml v2 schema / prompt / output_format assertions.

Pack: runs/kie-presentation/pack-phase123-v2.md (git hash-object df77c1d1);
spec source: runs/kie-presentation/input/spec-v1.1.md (a36839c3).
Schema dict itself carries the output_format example (P1-4: yaml-only change,
schema_json generation code untouched).
"""

import json
from pathlib import Path

import yaml

_CONFIG = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "services"
    / "kie"
    / "kie_configs"
    / "invoice.yaml"
)

_NEW_TOP_FIELDS = [
    "purchase_order",
    "previous_unpaid_balance",
    "remittance_address",
    "billing_address",
    "shipping_address",
    "service_address",
    "service_start_date",
    "service_end_date",
]


def _load_config() -> dict:
    with open(_CONFIG, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _schema_json(config: dict) -> str:
    # Mirrors KieManager.get_prompt generation (json.dumps, ensure_ascii=False).
    return json.dumps(config["schema"], ensure_ascii=False, indent=2)


def test_b1_schema_has_8_new_top_fields() -> None:
    schema = _load_config()["schema"]
    for name in _NEW_TOP_FIELDS:
        assert name in schema
    keys = list(schema.keys())
    # insertion point: after payment_terms, before items
    assert keys.index("purchase_order") > keys.index("payment_terms")
    assert keys.index("service_end_date") < keys.index("items")
    # optional total_discount intentionally NOT added this pack
    assert "total_discount" not in schema


def test_b1_items_optional_columns() -> None:
    items = _load_config()["schema"]["items"]
    assert isinstance(items, list) and len(items) == 1
    row = items[0]
    assert row["product_code"] == "产品/物料编码"
    assert row["item_date"] == "行日期"
    for col in ("description", "quantity", "unit", "unit_price", "tax", "amount"):
        assert col in row


def test_b1_prompt_rule7_line_enumeration() -> None:
    prompt = _load_config()["prompt_template"]
    assert "表格项目（items）逐行枚举全部可见行，一行不漏" in prompt
    assert '并在该行输出 "low_confidence": true' in prompt
    assert "不要编造行" in prompt
    assert "行内 product_code / item_date 仅票面明确出现时填" in prompt
    # v1 omission wording must be gone
    assert "看不清的行省略" not in prompt


def test_b1_prompt_rules_11_12() -> None:
    prompt = _load_config()["prompt_template"]
    assert "字段存在性（presence）" in prompt
    assert '"presence": "not_present"' in prompt
    assert '"presence": "uncertain"' in prompt
    assert '"presence": "present"' in prompt
    assert "items 每行同样可带 presence/low_confidence" in prompt
    assert "字段置信度" in prompt
    assert "0-1" in prompt


def test_b1_schema_json_output_format_structure() -> None:
    parsed = json.loads(_schema_json(_load_config()))
    of = parsed["output_format"]
    inv = of["invoice_number"]
    assert inv["value"] == "<票面原样字符串>"
    assert inv["confidence"] == 0.95
    assert inv["presence"] == "present"
    row = of["items"][0]
    assert row["description"]["value"] == "<商品/服务描述>"
    assert row["description"]["confidence"] == 0.9
    assert row["quantity"]["value"] == "2"
    # top-level field descriptions unchanged
    assert parsed["invoice_number"] == "发票号码"
    assert parsed["total"] == "总金额"


def test_b1_prompt_rule7_six_column_lock() -> None:
    prompt = _load_config()["prompt_template"]
    assert "先数票面 items 的数据行数" in prompt
    assert "不要增删列" in prompt
    assert "不得结束 JSON" in prompt
    # tail reinforcement (P-059 §2.2b) must echo rule 7
    assert "再次强调：items 每行必须含全部六列键" in prompt


def test_b1_output_format_items_six_column_demo() -> None:
    parsed = json.loads(_schema_json(_load_config()))
    row = parsed["output_format"]["items"][0]
    for col in ("description", "quantity", "unit", "unit_price", "tax", "amount"):
        assert col in row


def test_b1_get_prompt_smoke() -> None:
    from app.services.kie.KieManager import KieManager

    mgr = KieManager(None, None)
    prompt = mgr.get_prompt("invoice")
    assert "output_format" in prompt
    assert "字段存在性（presence）" in prompt
