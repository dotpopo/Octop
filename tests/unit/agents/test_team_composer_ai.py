"""Model-composed teams, with the roster as the only source of ids."""

from __future__ import annotations

import asyncio
import json

import pytest
from langchain_core.messages import AIMessage

from octop.infra.agents.experts.catalog import ExpertCatalog, default_library_root
from octop.infra.agents.teams.composer import ComposeUnavailable, compose_ai


class _FakeLLM:
    def __init__(self, payload: dict | str) -> None:
        self._text = payload if isinstance(payload, str) else json.dumps(payload)

    async def ainvoke(self, messages):  # noqa: ANN001, ANN201
        return AIMessage(content=self._text)


class _BrokenLLM:
    async def ainvoke(self, messages):  # noqa: ANN001, ANN201
        raise RuntimeError("provider down")


@pytest.fixture
def catalog() -> ExpertCatalog:
    catalog = ExpertCatalog(default_library_root())
    catalog.refresh()
    return catalog


def _compose(catalog: ExpertCatalog, llm):
    return asyncio.run(compose_ai("做一个能上线的落地页", catalog, llm))


def test_valid_answer_keeps_the_lead_and_the_order(catalog: ExpertCatalog) -> None:
    draft = _compose(
        catalog,
        _FakeLLM(
            {
                "label": "落地页小队",
                "reason": "需要设计与实现",
                "leader": "ux-architect",
                "roles": [
                    {
                        "slug": "ux-architect",
                        "why": "先定结构",
                        "duty": "布局",
                        "handoff": "前端·线框",
                    },
                    {
                        "slug": "frontend-developer",
                        "why": "落地实现",
                        "duty": "页面",
                        "handoff": "内容·文案位",
                    },
                ],
            }
        ),
    )
    assert draft["leader"] == "ux-architect"
    assert [role["slug"] for role in draft["roles"]] == [
        "ux-architect",
        "frontend-developer",
    ]
    assert draft["roles"][0]["why"] == "先定结构"
    assert draft["kind"] == "intent"


def test_unknown_ids_are_dropped(catalog: ExpertCatalog) -> None:
    draft = _compose(
        catalog,
        _FakeLLM(
            {
                "leader": "made-up",
                "roles": [
                    {"slug": "made-up", "why": "x", "duty": "", "handoff": ""},
                    {"slug": "content-creator", "why": "文案", "duty": "", "handoff": ""},
                    {"slug": "reality-checker", "why": "核对", "duty": "", "handoff": ""},
                ],
            }
        ),
    )
    assert "made-up" not in {role["slug"] for role in draft["roles"]}
    assert draft["leader"] == "content-creator"


def test_a_single_valid_role_is_not_a_team(catalog: ExpertCatalog) -> None:
    with pytest.raises(ComposeUnavailable):
        _compose(
            catalog,
            _FakeLLM(
                {
                    "leader": "content-creator",
                    "roles": [
                        {"slug": "content-creator", "why": "文案"},
                        {"slug": "nobody", "why": "不存在"},
                    ],
                }
            ),
        )


def test_empty_request_is_refused(catalog: ExpertCatalog) -> None:
    with pytest.raises(ComposeUnavailable):
        asyncio.run(compose_ai("   ", catalog, _FakeLLM({"roles": []})))


def test_provider_failure_surfaces_for_the_fallback(catalog: ExpertCatalog) -> None:
    with pytest.raises(RuntimeError):
        _compose(catalog, _BrokenLLM())
