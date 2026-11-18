"""Team templates must reference experts that actually exist."""

from __future__ import annotations

from pathlib import Path

from octop.infra.agents.experts.catalog import ExpertCatalog
from octop.infra.agents.teams.templates import TEMPLATES

LIBRARY = (
    Path(__file__).resolve().parents[3]
    / "src/octop/infra/agents/experts/library"
)


def test_every_template_slug_resolves() -> None:
    catalog = ExpertCatalog(LIBRARY)
    catalog.refresh()
    for template in TEMPLATES:
        for slug in template.all_slugs():
            assert catalog.get(slug) is not None, (template.id, slug)


def test_handoffs_only_reference_team_members() -> None:
    for template in TEMPLATES:
        allowed = set(template.all_slugs())
        for source, target, artifact in template.handoffs:
            assert source in allowed, (template.id, source)
            assert target in allowed, (template.id, target)
            assert artifact, template.id


def test_template_ids_are_unique_and_cost_is_bounded() -> None:
    ids = [template.id for template in TEMPLATES]
    assert len(ids) == len(set(ids))
    for template in TEMPLATES:
        assert 1 <= template.cost_tier <= 3
        # Every template names where it came from, so a wrong roster can be
        # traced back to the upstream playbook or runbook.
        assert template.source
        assert template.label["zh"] and template.label["en"]


def test_templates_expose_only_in_team_handoffs() -> None:
    """An arrow to an expert who was not summoned cannot be acted on."""
    for template in TEMPLATES:
        members = set(template.member_slugs)
        payload = template.to_api()
        for hop in payload["handoffs"]:
            assert hop["from"] in members, template.id
            assert hop["to"] in members, template.id
