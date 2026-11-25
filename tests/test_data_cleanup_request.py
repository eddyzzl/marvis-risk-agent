import pytest

from marvis.agent.dataset_transform import build_dataset_transform_request, detect_dataset_transform_intent
from marvis.data.workspace import DataSemanticMapping


def _build(text):
    return build_dataset_transform_request(text, columns=("channel", "key", "month", "amount"),
        business_names={"channel": "申请渠道", "key": "客户编号"}, semantic_mapping=DataSemanticMapping())


@pytest.mark.parametrize("text,method", [
    ("将申请渠道去除首尾空白", "strip"), ("将 channel 转换为小写", "lower"),
    ("把 channel 转为大写", "upper"), ("trim column channel", "strip"),
    ("lowercase columns channel", "lower"), ("uppercase columns channel", "upper"),
])
def test_explicit_text_request_compiles_to_fixed_method(text, method):
    assert detect_dataset_transform_intent(text)
    parsed = _build(text)
    assert parsed.request is not None, parsed.clarification
    assert parsed.operations == ({"op": "format_columns", "formats": [{"column": "channel", "method": method}]},)


@pytest.mark.parametrize("text", [
    "仅删除完全重复行，按 客户编号、month 检查并保留同键冲突",
    "remove exact duplicate rows, report conflicts by key, month without dropping conflicts",
])
def test_exact_dedup_requires_conflict_keys_and_preservation(text):
    assert detect_dataset_transform_intent(text)
    parsed = _build(text)
    assert parsed.request is not None, parsed.clarification
    assert parsed.operations == ({"op": "deduplicate_exact", "keys": ["key", "month"]},)


def test_text_cleanup_keeps_two_sequential_transforms_of_same_column():
    parsed = _build("将 channel 去除首尾空白；将 channel 转为大写；仅删除完全重复行，按 key 检查并保留同键冲突")
    assert parsed.request is not None, parsed.clarification
    assert [operation["op"] for operation in parsed.operations] == ["format_columns", "format_columns", "deduplicate_exact"]
    assert [operation["formats"][0]["method"] for operation in parsed.operations[:2]] == ["strip", "upper"]


@pytest.mark.parametrize("text", [
    "不要将 channel 转为大写", "将 channel 转为大写？", "如何将 channel 转为大写",
    "将 channel 转为小写；不要删除 amount", "将 channel 转为小写；删除 amount？",
    "将 channel、ghost 转为小写", "将 channel 转为小写并部署模型",
    "仅删除完全重复行", "仅删除完全重复行，按 key 检查并保留同键冲突并保留第一条",
    "不要仅删除完全重复行，按 key 检查并保留同键冲突",
])
def test_ambiguous_negative_and_mixed_requests_do_not_partially_compile(text):
    parsed = _build(text)
    assert parsed.request is None
    assert parsed.clarification
