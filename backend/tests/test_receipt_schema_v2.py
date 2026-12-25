"""P-KIE-P1 B2: receipt.yaml v2 schema / prompt / output_format assertions.

Pack: runs/kie-presentation/pack-phase123-v2.md (df77c1d1);
spec source: runs/kie-presentation/input/spec-v1.1.md (a36839c3).
items restructure: description/quantity/total_price (unit_price and amount
removed -- Azure prebuilt-receipt alignment), optional item_date; top-level
+2 transaction_type / salesperson.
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
    / "receipt.yaml"
)

_NEW_TOP_FIELDS = ["transaction_type", "salesperson"]


def _load_config() -> dict:
    with open(_CONFIG, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _schema_json(config: dict) -> str:
    return json.dumps(config["schema"], ensure_ascii=False, indent=2)


def test_b2_schema_top_plus2_items_three_columns() -> None:
    schema = _load_config()["schema"]
    for name in _NEW_TOP_FIELDS:
        assert name in schema
    keys = list(schema.keys())
    assert keys.index("transaction_type") > keys.index("currency")
    assert keys.index("salesperson") < keys.index("items")

    items = schema["items"]
    assert isinstance(items, list) and len(items) == 1
    row = items[0]
    assert set(row.keys()) == {"description", "quantity", "total_price", "item_date"}
    assert row["description"] == "商品/服务描述"
    assert row["quantity"] == "数量"
    assert "total_price" in row
    # unit_price / amount removed (misalignment root cause)
    assert "unit_price" not in row
    assert "amount" not in row


def test_b2_prompt_rule8_line_enumeration_total_price() -> None:
    prompt = _load_config()["prompt_template"]
    assert "商品明细（items）逐行枚举全部可见行，一行不漏" in prompt
    assert '并在该行输出 "low_confidence": true' in prompt
    assert "items 使用 total_price（该行合计金额）" in prompt
    assert "可另输出 unit_price 但 presence 标 uncertain" in prompt
    assert "行内 item_date 仅票面明确出现时填" in prompt
    # v1 omission wording must be gone
    assert "看不清的行省略" not in prompt


def test_b2_prompt_low_freq_note_and_rules_10_11() -> None:
    prompt = _load_config()["prompt_template"]
    # P11a (pack-p2b-v1 §0.5 Q1): line 9 rewritten -- the word-face ban
    # replaces the old low-frequency not_present instruction, which was the
    # pollution root cause (prompt itself commanding placeholder values).
    assert "禁止填 not_present、none、N/A、unknown 等任何占位词面" in prompt
    assert "payment_method / suggested_tip_percent 为低频字段" not in prompt
    # P11b: transaction_type pinned to the English enum set (agentD ruling
    # 2026-12-23: retail / grocery / meal / gas_station / transport / other).
    # The enum lives in the schema row, which flows into the prompt via the
    # {{ schema_json }} placeholder.
    schema = _load_config()["schema"]
    assert schema["transaction_type"] == (
        "交易类型，从票面内容推断分类，输出英文规范枚举：retail / grocery / meal / gas_station / transport / other"
    )
    assert "字段存在性（presence）" in prompt
    assert '"presence": "not_present"' in prompt
    assert '"presence": "uncertain"' in prompt
    assert '"presence": "present"' in prompt
    assert "items 每行同样可带 presence/low_confidence" in prompt
    assert "字段置信度" in prompt
    assert "0-1" in prompt


def test_b2_schema_json_output_format_structure() -> None:
    parsed = json.loads(_schema_json(_load_config()))
    of = parsed["output_format"]
    rn = of["receipt_number"]
    assert rn["value"] == "<票面原样字符串>"
    assert rn["confidence"] == 0.95
    assert rn["presence"] == "present"
    row = of["items"][0]
    assert row["description"]["value"] == "<商品/服务描述>"
    assert row["quantity"]["value"] == "1"
    # top-level field descriptions unchanged
    assert parsed["receipt_number"] == "收据编号"
    assert parsed["total"] == "总金额"
    # unit_price absent from schema template
    assert "unit_price" not in parsed


def test_b2_prompt_rule8_column_lock() -> None:
    prompt = _load_config()["prompt_template"]
    assert "先数票面 items 的数据行数" in prompt
    assert "不要增删列" in prompt
    assert "不得结束 JSON" in prompt
    # tail reinforcement (P-059 §2.2b) must echo rule 8
    assert "再次强调：items 每行必须含全部列键" in prompt


def test_b2_output_format_items_schema_columns_demo() -> None:
    parsed = json.loads(_schema_json(_load_config()))
    row = parsed["output_format"]["items"][0]
    assert set(row.keys()) == {"description", "quantity", "total_price", "item_date"}


def test_b2_get_prompt_smoke() -> None:
    from app.services.kie.KieManager import KieManager

    mgr = KieManager(None, None)
    prompt = mgr.get_prompt("receipt")
    assert "output_format" in prompt
    assert "字段存在性（presence）" in prompt
