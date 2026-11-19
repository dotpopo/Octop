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


def test_unknown_input_still_yields_a_usable_draft(catalog: ExpertCatalog) -> None:
    """A request the tables miss must not come back empty.

    An empty draft is a dead end: the user asked for a team and got a blank
    card. The generalist pair is small enough to be edited and complete enough
    to answer anything.
    """
    draft = compose("蓝色的大象在跳舞", catalog)
    assert draft["kind"] == "fallback"
    assert draft["roles"]
    assert draft["leader"] == draft["roles"][0]["slug"]
    for role in draft["roles"]:
        assert catalog.get(role["slug"]) is not None


def test_common_requests_the_tables_miss_are_not_empty(catalog: ExpertCatalog) -> None:
    for query in ("帮我写个爬虫", "做个小游戏", "写个脚本", "生成一张海报"):
        draft = compose(query, catalog)
        assert draft["roles"], query


def test_every_draft_names_a_leader(catalog: ExpertCatalog) -> None:
    for query in ("做个落地页", "分析竞品", "写个爬虫", "优化数据库查询"):
        draft = compose(query, catalog)
        slugs = {role["slug"] for role in draft["roles"]}
        assert draft.get("leader") in slugs, query


def test_every_intent_role_resolves(catalog: ExpertCatalog) -> None:
    for intent in INTENTS:
        for role in intent.roles:
            assert catalog.get(role.slug) is not None, (intent.id, role.slug)


def test_roles_carry_a_handoff(catalog: ExpertCatalog) -> None:
    draft = compose("从零做一个 MVP", catalog)
    for role in draft["roles"]:
        assert role["duty"]
        assert role["handoff"]
