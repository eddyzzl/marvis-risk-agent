"""Dictionary text is explicit metadata, never an explanation weight."""

import numpy as np
import pandas as pd
import pytest

from marvis.data.reason_dictionary import (
    ReasonDictionaryError,
    parse_reason_dictionary,
    validate_reason_dictionary,
)


def test_dictionary_preserves_names_and_explicit_reason_text():
    parsed = parse_reason_dictionary(pd.DataFrame({
        "特征名": ["申请人_收入", "missing_indicator"],
        "importance": ["0.5", 0.0],
        "含义": ["申请人收入", "材料完整性"],
        "原因码": ["INCOME", "MISSING"],
        "不利原因文案": ["已配置的收入风险原因", "已配置的材料风险原因"],
        "缺失原因文案": [None, "材料信息缺失"],
    }))
    assert list(parsed) == ["申请人_收入", "missing_indicator"]
    assert parsed["申请人_收入"]["reason_code"] == "INCOME"
    assert parsed["申请人_收入"]["reason_text_adverse"] == "已配置的收入风险原因"
    assert parsed["missing_indicator"]["reason_text_missing"] == "材料信息缺失"
    assert "importance" not in parsed["申请人_收入"]


@pytest.mark.parametrize("importance", [None, np.nan, np.inf, -np.inf, True, "", "large"])
def test_importance_must_be_present_finite_numeric(importance):
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_importance_invalid"):
        parse_reason_dictionary(pd.DataFrame({"feature": ["a"], "importance": [importance]}))


def test_importance_is_not_silently_optional_or_filled():
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_importance_required"):
        parse_reason_dictionary(pd.DataFrame({"feature": ["a"], "meaning": ["名称"]}))
    # Preserve the existing metadata parser's finite-number contract.
    assert "a" in parse_reason_dictionary(pd.DataFrame({"feature": ["a"], "importance": [-1.0]}))


@pytest.mark.parametrize("same_text", [False, True])
def test_duplicate_features_are_rejected_even_when_their_text_matches(same_text):
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_duplicate_feature"):
        parse_reason_dictionary(pd.DataFrame({
            "feature": ["a", "a"], "importance": [1, 2],
            "meaning": ["收入", "收入" if same_text else "负债"],
        }))


def test_conflicting_aliases_and_duplicate_headers_do_not_pick_one_silently():
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_ambiguous_column"):
        parse_reason_dictionary(pd.DataFrame({
            "feature": ["a"], "importance": [1], "meaning": ["收入"], "含义": ["负债"],
        }))
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_columns_invalid"):
        parse_reason_dictionary(pd.DataFrame([["a", 1]], columns=["feature", "feature"]))


def test_missing_meaning_remains_an_explicit_empty_mapping():
    mapping = parse_reason_dictionary(pd.DataFrame({"feature": ["a"], "importance": [1]}))
    assert mapping["a"]["meaning"] == mapping["a"]["reason_text_adverse"] == ""


def test_mapping_rejects_duplicate_codes_and_unknown_fields():
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_duplicate_code"):
        validate_reason_dictionary({"a": {"reason_code": "SAME"}, "b": {"reason_code": "SAME"}})
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_mapping_invalid"):
        validate_reason_dictionary({"a": {"made_up_threshold": "100"}})


@pytest.mark.parametrize("feature", [None, "", " ", 7, "a\0b"])
def test_invalid_feature_identity_is_not_stringified(feature):
    with pytest.raises(ReasonDictionaryError, match="reason_dictionary_feature_invalid"):
        parse_reason_dictionary(pd.DataFrame({"feature": [feature], "importance": [1]}))


def test_dictionary_does_not_execute_or_modify_user_text():
    text = '=HYPERLINK("https://example.invalid", "说明")'
    parsed = parse_reason_dictionary(pd.DataFrame({
        "feature": ["a"], "importance": [1], "reason_text_adverse": [text],
    }))
    assert parsed["a"]["reason_text_adverse"] == text  # Escape at export, not in evidence.
