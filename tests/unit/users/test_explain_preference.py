"""Unit tests for the explain source preference.

An explanation is answered either by a model from the pool or by a
connector. The two are exclusive, so the answer never depends on which one
was configured last.
"""

from __future__ import annotations

import json

import pytest

from octop.infra.errors import ErrorCode, OctopError
from octop.infra.users.preferences import (
    PREFERENCES_KEY_EXPLAIN_CONNECTOR,
    PREFERENCES_KEY_EXPLAIN_MODEL,
    get_explain_connector_from_json,
    get_explain_model_from_json,
    get_explain_reasoning_from_json,
    merge_model_preferences_json,
)


def _data(raw: str | None) -> dict:
    return json.loads(raw) if raw else {}


def test_a_model_choice_is_stored() -> None:
    merged = merge_model_preferences_json(None, explain_model="intern/deepseek-v4.1-flash-1017")
    assert _data(merged)[PREFERENCES_KEY_EXPLAIN_MODEL] == "intern/deepseek-v4.1-flash-1017"


def test_a_connector_choice_is_stored() -> None:
    merged = merge_model_preferences_json(None, explain_connector="doubao-work")
    assert _data(merged)[PREFERENCES_KEY_EXPLAIN_CONNECTOR] == "doubao-work"


def test_choosing_a_model_clears_the_connector() -> None:
    merged = merge_model_preferences_json(None, explain_connector="doubao-work")
    merged = merge_model_preferences_json(merged, explain_model="intern/deepseek-v4.1-flash-1017")
    data = _data(merged)
    assert data[PREFERENCES_KEY_EXPLAIN_MODEL] == "intern/deepseek-v4.1-flash-1017"
    assert PREFERENCES_KEY_EXPLAIN_CONNECTOR not in data


def test_choosing_a_connector_clears_the_model() -> None:
    merged = merge_model_preferences_json(None, explain_model="intern/deepseek-v4.1-flash-1017")
    merged = merge_model_preferences_json(merged, explain_connector="doubao-work")
    data = _data(merged)
    assert data[PREFERENCES_KEY_EXPLAIN_CONNECTOR] == "doubao-work"
    assert PREFERENCES_KEY_EXPLAIN_MODEL not in data


def test_clearing_a_connector_leaves_the_model_alone() -> None:
    merged = merge_model_preferences_json(None, explain_model="intern/deepseek-v4.1-flash-1017")
    merged = merge_model_preferences_json(merged, explain_connector=None)
    data = _data(merged)
    assert PREFERENCES_KEY_EXPLAIN_CONNECTOR not in data
    assert data[PREFERENCES_KEY_EXPLAIN_MODEL] == "intern/deepseek-v4.1-flash-1017"


def test_an_invalid_model_is_refused() -> None:
    with pytest.raises(OctopError) as excinfo:
        merge_model_preferences_json(None, explain_model="not-a-ref")
    assert excinfo.value.code == ErrorCode.SLASH_BAD_ARGS


def test_an_empty_connector_is_refused() -> None:
    with pytest.raises(OctopError) as excinfo:
        merge_model_preferences_json(None, explain_connector="   ")
    assert excinfo.value.code == ErrorCode.SLASH_BAD_ARGS


def test_the_readers_report_what_was_stored() -> None:
    merged = merge_model_preferences_json(None, explain_connector="doubao-work")
    assert get_explain_connector_from_json(merged) == "doubao-work"
    assert get_explain_model_from_json(merged) is None

    merged = merge_model_preferences_json(merged, explain_model="intern/deepseek-v4.1-flash-1017")
    assert get_explain_model_from_json(merged) == "intern/deepseek-v4.1-flash-1017"
    assert get_explain_connector_from_json(merged) is None


def test_explain_reasoning_defaults_to_off() -> None:
    assert get_explain_reasoning_from_json(None) == "off"
    assert get_explain_reasoning_from_json("{}") == "off"


def test_explain_reasoning_accepts_low() -> None:
    merged = merge_model_preferences_json(None, explain_reasoning="low")
    assert get_explain_reasoning_from_json(merged) == "low"


def test_explain_reasoning_rejects_unknown_mode() -> None:
    with pytest.raises(OctopError) as excinfo:
        merge_model_preferences_json(None, explain_reasoning="high")
    assert excinfo.value.code == ErrorCode.SLASH_BAD_ARGS


def test_clearing_explain_reasoning_restores_the_default() -> None:
    merged = merge_model_preferences_json(None, explain_reasoning="low")
    merged = merge_model_preferences_json(merged, explain_reasoning=None)
    assert get_explain_reasoning_from_json(merged) == "off"
