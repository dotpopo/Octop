"""Boot order: the instance owner's own agents come up first.

On a shared instance every user's agents are started, and the owner — the one
opening the dashboard — waits behind everyone else's. The order only changes
who is ready first; nothing about an agent's own startup changes.
"""

from __future__ import annotations

from typing import Any

import pytest

from octop.infra.agents.manager import AgentManager


class _Agent:
    def __init__(self, agent_id: str, user_id: int) -> None:
        self.agent_id = agent_id
        self.user_id = user_id
        self.last_state = "stopped"


class _AgentRepo:
    def __init__(self, rows: list[_Agent]) -> None:
        self.rows = rows

    def list_all(self, *, include_disabled: bool = True) -> list[_Agent]:
        return list(self.rows)


class _User:
    def __init__(self, user_id: int, role: str) -> None:
        self.id = user_id
        self.role = role


class _UserRepo:
    def __init__(self, users: list[_User]) -> None:
        self._users = users

    def list(self, *, include_disabled: bool = False) -> list[_User]:
        return list(self._users)


def _manager(rows: list[_Agent], users: list[_User]) -> AgentManager:
    manager = AgentManager.__new__(AgentManager)

    class _Repos:
        def __init__(self) -> None:
            self.agent_repo = _AgentRepo(rows)
            self.user_repo = _UserRepo(users)

    manager._repos = _Repos()  # type: ignore[attr-defined]
    return manager


def test_the_owner_comes_first() -> None:
    manager = _manager(
        [
            _Agent("other-1", 7),
            _Agent("own-1", 1),
            _Agent("other-2", 7),
            _Agent("own-2", 1),
        ],
        [_User(1, "admin"), _User(7, "user")],
    )
    assert [row.agent_id for row in manager._boot_order()] == [
        "own-1",
        "own-2",
        "other-1",
        "other-2",
    ]


def test_the_order_is_stable_without_an_admin() -> None:
    manager = _manager(
        [_Agent("a", 7), _Agent("b", 8)],
        [_User(7, "user"), _User(8, "user")],
    )
    assert [row.agent_id for row in manager._boot_order()] == ["a", "b"]


def test_the_lowest_admin_is_the_owner() -> None:
    """The owner is whoever created the instance, not whoever sorts first."""
    manager = _manager(
        [_Agent("other", 7), _Agent("own", 3)],
        [_User(7, "admin"), _User(3, "admin"), _User(9, "user")],
    )
    # User 3 is the owner (lowest admin id), so its agent boots first.
    assert [row.agent_id for row in manager._boot_order()] == ["own", "other"]


def test_a_broken_user_repo_does_not_break_the_boot() -> None:
    manager = _manager([_Agent("a", 7)], [_User(1, "admin")])

    class _Broken:
        def list(self, *, include_disabled: bool = False):
            raise RuntimeError("db gone")

    manager._repos.user_repo = _Broken()  # type: ignore[attr-defined]
    assert [row.agent_id for row in manager._boot_order()] == ["a"]
