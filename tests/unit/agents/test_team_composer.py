"""The one-sentence composer: intent hit, department fallback, or an honest miss."""

from __future__ import annotations

from pathlib import Path

import pytest

from octop.infra.agents.experts.catalog import ExpertCatalog
from octop.infra.agents.teams.composer import INTENTS, compose

LIBRARY = Path(__file__).resolve().parents[3] / "src/octop/infra/agents/experts/library"


@pytest.fixture(scope="module")
def catalog() -> ExpertCatalog:
    cat = ExpertCatalog(LIBRARY)
    cat.refresh()
    return cat


def test_landing_page_intent(catalog: ExpertCatalog) -> None:
    draft = compose("做个能上线的 SaaS 落地页", catalog)
    assert draft["kind"] == "intent"
    assert draft["intent_id"] == "landing"
    assert draft["size"] == 3


def test_single_role_is_not_a_team(catalog: ExpertCatalog) -> None:
    draft = compose("帮我改这段文案，更口语一点", catalog)
    assert draft["intent_id"] == "copy"
    assert draft["size"] == 1


def test_social_intent(catalog: ExpertCatalog) -> None:
    draft = compose("小红书账号冷启动，想起号", catalog)
    assert draft["intent_id"] == "social"


def test_department_fallback(catalog: ExpertCatalog) -> None:
    draft = compose("接口这边有点乱", catalog)
    assert draft["kind"] == "department"
    assert draft["size"] >= 1


def test_unknown_input_returns_none(catalog: ExpertCatalog) -> None:
    draft = compose("蓝色的大象在跳舞", catalog)
    assert draft["kind"] == "none"
    assert draft["roles"] == []


def test_every_intent_role_resolves(catalog: ExpertCatalog) -> None:
    for intent in INTENTS:
        for role in intent.roles:
            assert catalog.get(role.slug) is not None, (intent.id, role.slug)


def test_roles_carry_a_handoff(catalog: ExpertCatalog) -> None:
    draft = compose("从零做一个 MVP", catalog)
    for role in draft["roles"]:
        assert role["duty"]
        assert role["handoff"]
