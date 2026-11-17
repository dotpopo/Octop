"""Control-plane access from a gateway adapter.

Two things are easy to get wrong here and both fail only at runtime: where the
control-plane database lives, and how the signing key is read out of it.
"""

from __future__ import annotations

import json

import pytest

from octop.infra.connectors.gateway.adapters import control_plane as cp


def test_sqlite_path_env_wins(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    db = tmp_path / "elsewhere.db"
    monkeypatch.setenv("OCTOP_DATABASE_SQLITE_PATH", str(db))
    assert cp._db_path() == db


def test_config_sqlite_path_is_used_when_env_is_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.delenv("OCTOP_DATABASE_SQLITE_PATH", raising=False)
    root = tmp_path / "home"
    root.mkdir()
    (root / "config.json").write_text(
        json.dumps({"database": {"sqlite_path": str(tmp_path / "configured.db")}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("OCTOP_HOME", str(root))
    assert cp._db_path() == tmp_path / "configured.db"


def test_default_is_the_home_database(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.delenv("OCTOP_DATABASE_SQLITE_PATH", raising=False)
    root = tmp_path / "home"
    root.mkdir()
    monkeypatch.setenv("OCTOP_HOME", str(root))
    assert cp._db_path() == root / "octop.db"


def test_operator_user_id_falls_back_to_admin() -> None:
    assert cp.operator_user_id({}) == cp.DEFAULT_USER_ID
    assert cp.operator_user_id({"user_id": "  "}) == cp.DEFAULT_USER_ID
    assert cp.operator_user_id({"user_id": "0"}) == cp.DEFAULT_USER_ID
    assert cp.operator_user_id({"user_id": "7"}) == 7


def test_text_trims_and_rejects_blank_required_values() -> None:
    assert cp.text("  hi  ", required=True, field="name") == "hi"
    with pytest.raises(ValueError):
        cp.text("   ", required=True, field="name")
    with pytest.raises(ValueError):
        cp.text("x" * 20, required=False, field="name", limit=10)
