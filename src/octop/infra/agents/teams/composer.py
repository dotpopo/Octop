"""One sentence in, a team draft out.

No embeddings and no similarity scoring: on short Chinese queries, character
overlap ranked the wrong roles (a React perf question pulled in a mobile
developer). A keyword table with a curated role order is predictable, and a
miss is visible as `kind="none"` instead of a plausible wrong answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from octop.infra.agents.experts.catalog import ExpertCatalog


@dataclass(frozen=True)
class Role:
    slug: str
    duty: str
    handoff: str


@dataclass(frozen=True)
class Intent:
    id: str
    label: str
    keywords: tuple[str, ...]
    roles: tuple[Role, ...]


INTENTS: tuple[Intent, ...] = (
    Intent(
        "landing",
        "落地页",
        ("落地页", "官网", "产品页", "landing"),
        (
            Role("ux-architect", "定信息层次与布局", "布局规范"),
            Role("frontend-developer", "按规范实现页面", "可运行页面"),
            Role("content-creator", "写文案与转化钩子", "定稿文案"),
        ),
    ),
    Intent(
        "mvp",
        "从 0 做产品",
        ("从零", "做一个", "mvp", "开发一个"),
        (
            Role("project-manager-senior", "拆范围与收口", "任务清单"),
            Role("software-architect", "定模块边界", "接口与边界"),
            Role("frontend-developer", "实现界面", "可运行功能"),
            Role("evidence-collector", "逐条验收", "验收结论"),
        ),
    ),
    Intent(
        "research",
        "竞品与市场研究",
        ("竞品", "调研", "定价", "市场"),
        (
            Role("product-manager", "定研究问题", "问题清单"),
            Role("research-synthesist", "汇总证据", "结论与引用"),
            Role("financial-analyst", "算投入产出", "测算表"),
        ),
    ),
    Intent(
        "social",
        "社媒增长",
        ("小红书", "抖音", "涨粉", "选题", "社媒"),
        (
            Role("xiaohongshu-operator", "定账号策略", "选题清单"),
            Role("content-creator", "产出内容", "成稿"),
        ),
    ),
    Intent(
        "perf",
        "性能优化",
        ("性能", "首屏", "卡顿", "加载慢"),
        (
            Role("frontend-developer", "定位并修", "优化后的实现"),
            Role("evidence-collector", "量前后对比", "对比数据"),
        ),
    ),
    Intent(
        "fund",
        "融资材料",
        ("融资", "路演", "bp", "投资人"),
        (
            Role("financial-analyst", "搭模型", "财务模型"),
            Role("research-synthesist", "补市场证据", "市场章节"),
        ),
    ),
    Intent(
        "copy",
        "文案润色",
        ("润色", "改文案", "文案", "更口语"),
        (Role("content-creator", "改写并说明改动理由", "定稿"),),
    ),
    Intent(
        "security",
        "安全审计",
        ("安全审计", "渗透", "越权", "漏洞"),
        (
            Role("security-engineer", "找风险与利用路径", "风险清单"),
            Role("evidence-collector", "逐条复现", "复现记录"),
        ),
    ),
    Intent(
        "code-review",
        "代码审查",
        ("review", "审查", "重构", "技术债"),
        (
            Role("software-architect", "看边界与耦合", "结构性意见"),
            Role("frontend-developer", "看实现细节", "逐行意见"),
        ),
    ),
    Intent(
        "long-form",
        "深度长文",
        ("白皮书", "深度", "综述", "长文"),
        (
            Role("research-synthesist", "研究并组织论据", "论据与引用"),
            Role("content-creator", "成稿", "初稿"),
            Role("reality-checker", "核查事实", "核查结论"),
        ),
    ),
    Intent(
        "analytics",
        "数据分析",
        ("看板", "指标", "转化率", "报表"),
        (
            Role("financial-analyst", "算指标与口径", "指标定义"),
            Role("product-manager", "翻译成决策", "结论与建议"),
        ),
    ),
    Intent(
        "launch",
        "上线前加固",
        ("上线", "发布", "加固", "上线前"),
        (
            Role("reality-checker", "定验收标准", "验收清单"),
            Role("security-engineer", "查交付风险", "风险项"),
            Role("evidence-collector", "收证据", "证据包"),
        ),
    ),
    Intent(
        "design",
        "交互设计",
        ("设计", "原型", "交互", "布局"),
        (
            Role("ux-architect", "出信息架构与流程", "设计规范"),
            Role("product-manager", "定目标与范围", "范围说明"),
        ),
    ),
)

DEPARTMENTS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "工程",
        ("代码", "接口", "后端", "数据库", "部署"),
        ("software-architect", "frontend-developer"),
    ),
    ("设计", ("视觉", "配色", "图标", "体验"), ("ux-architect", "content-creator")),
    ("营销", ("推广", "投放", "增长", "品牌"), ("xiaohongshu-operator", "content-creator")),
    ("测试", ("测试", "用例", "回归", "质量"), ("evidence-collector", "reality-checker")),
    ("产品", ("需求", "功能", "排期", "优先级"), ("product-manager", "project-manager-senior")),
)


def _labels(catalog: ExpertCatalog) -> dict[str, str]:
    return {summary.id: summary.label_zh for summary in catalog.list_summaries()}


def _role_payload(role: Role, labels: dict[str, str]) -> dict[str, str]:
    return {
        "slug": role.slug,
        "label": labels.get(role.slug, role.slug),
        "duty": role.duty,
        "handoff": role.handoff,
    }


def _compose_rules(text: str, catalog: ExpertCatalog) -> dict[str, object]:
    """Return a draft. Never creates anything; the caller confirms first."""
    query = (text or "").strip().lower()
    labels = _labels(catalog)

    if not query:
        return {
            "kind": "none",
            "reason": "说说你要做什么，我来组队",
            "roles": [],
            "size": 0,
            "composed_by": "rules",
        }

    best: tuple[int, Intent] | None = None
    for intent in INTENTS:
        score = sum(len(keyword) for keyword in intent.keywords if keyword.lower() in query)
        if score and (best is None or score > best[0]):
            best = (score, intent)
    if best is not None:
        intent = best[1]
        return {
            "kind": "intent",
            "intent_id": intent.id,
            "label": intent.label,
            "reason": f"命中「{intent.label}」，按依赖顺序给出 {len(intent.roles)} 位",
            "roles": [_role_payload(role, labels) for role in intent.roles],
            # The first role is the one that frames the work and closes it.
            "leader": intent.roles[0].slug if intent.roles else "",
            "size": len(intent.roles),
            "composed_by": "rules",
        }

    for name, keywords, slugs in DEPARTMENTS:
        if any(keyword in query for keyword in keywords):
            roles = [
                Role(slug, f"{name}方向的主力", "交给下一位或收口")
                for slug in slugs
                if slug in labels
            ]
            return {
                "kind": "department",
                "label": name,
                "reason": f"没完全听懂，按「{name}」给了初稿，可以换人",
                "roles": [_role_payload(role, labels) for role in roles],
                "leader": roles[0].slug if roles else "",
                "size": len(roles),
                "composed_by": "rules",
            }

    return _compose_fallback(query, labels)


#: A generalist pair, used when nothing in the tables matches. A draft with no
#: members is a dead end for the user — they asked for a team and got nothing.
#: A senior project manager plus a reality checker is the smallest team that
#: can take any question and come back with something checked.
_FALLBACK_ROLES: tuple[tuple[str, str, str], ...] = (
    ("project-manager-senior", "先问清目标与范围", "任务清单"),
    ("reality-checker", "核查结论是否站得住", "核查结论"),
)


def _compose_fallback(query: str, labels: dict[str, str]) -> dict[str, object]:
    """A usable draft for a request the tables do not cover."""
    roles = [
        {
            "slug": slug,
            "label": labels.get(slug, slug),
            "duty": duty,
            "handoff": handoff,
        }
        for slug, duty, handoff in _FALLBACK_ROLES
        if slug in labels
    ]
    if not roles:
        roles = [
            {
                "slug": slug,
                "label": labels.get(slug, slug),
                "duty": duty,
                "handoff": handoff,
            }
            for slug, duty, handoff in _FALLBACK_ROLES
        ]
    return {
        "kind": "fallback",
        "intent_id": "fallback",
        "label": "通用会诊",
        "reason": "没完全听懂，先给一组通用搭档，你可以在草稿里换人",
        "roles": roles,
        "leader": roles[0]["slug"] if roles else "",
        "size": len(roles),
        "composed_by": "rules",
    }


def decorate_draft(draft: dict[str, object], catalog: ExpertCatalog) -> dict[str, object]:
    """Attach the roster and a couple of swaps per role.

    Swaps come from the same scene first: a landing-page team should offer
    another content role, not a database engineer.
    """
    summaries = catalog.list_summaries()
    labels = {summary.id: summary.label_zh for summary in summaries}
    scenes = {summary.id: (summary.scene or "") for summary in summaries}
    roles = draft.get("roles") or []
    chosen = {str(role.get("slug")) for role in roles if isinstance(role, dict)}
    decorated = []
    for role in roles:
        if not isinstance(role, dict):
            continue
        slug = str(role.get("slug") or "")
        same_scene = [
            summary.id
            for summary in summaries
            if summary.id not in chosen and scenes[summary.id] == scenes.get(slug)
        ]
        others = [
            summary.id
            for summary in summaries
            if summary.id not in chosen and summary.id not in same_scene
        ]
        decorated.append({**role, "alternatives": (same_scene + others)[:2]})
    return {
        **draft,
        "roles": decorated,
        "candidates": [
            {
                "slug": summary.id,
                "label": labels.get(summary.id, summary.id),
                "scene": scenes.get(summary.id, ""),
                "description": (summary.description_zh or "").strip()[:60],
            }
            for summary in summaries[:80]
        ],
    }


def compose(text: str, catalog: ExpertCatalog) -> dict[str, object]:
    """Keyword draft with the same shape the model path returns."""
    return decorate_draft(_compose_rules(text, catalog), catalog)


class ComposeUnavailable(Exception):
    """The model could not produce a usable team; the caller falls back."""


def _candidate_lines(catalog: ExpertCatalog, limit: int) -> tuple[str, set[str]]:
    rows = []
    ids: set[str] = set()
    for summary in catalog.list_summaries()[:limit]:
        ids.add(summary.id)
        description = (summary.description_zh or "").strip().replace("\n", " ")[:90]
        rows.append(f"- {summary.id} | {summary.label_zh} | {description}")
    return "\n".join(rows), ids


async def compose_ai(
    text: str,
    catalog: ExpertCatalog,
    llm: Any,
    *,
    timeout: float = 30.0,
) -> dict[str, object]:
    """Let the lead's model pick the team, with the roster as the only source.

    The model may only choose ids that exist, and a team needs at least two
    valid members; anything else raises so the caller can fall back to the
    keyword table instead of shipping a half-empty draft.
    """
    from langchain_core.messages import HumanMessage, SystemMessage

    from octop.infra.agents.experts.manifest_generator import parse_model_json
    from octop.infra.utils.llm_text import ainvoke_text

    query = (text or "").strip()
    if not query:
        raise ComposeUnavailable("empty request")
    roster, ids = _candidate_lines(catalog, 80)
    if len(ids) < 2:
        raise ComposeUnavailable("not enough experts")

    system = (
        "你在为一个对话组建专家团队。只能从给定候选里选择，禁止编造 id。\n"
        '返回 JSON：{"label": 团队名, "reason": 一句话说明为什么这样配, '
        '"leader": 候选 id, "roles": [{"slug": 候选 id, "why": 为什么需要这位, '
        '"duty": 负责什么, "handoff": 交给谁·产出什么, "handoff_to": 目标候选 id}]}\n'
        "人数 2-5，按依赖顺序排列，第一位是主理人。"
    )
    human = f"用户需求：{query}\n\n候选专家：\n{roster}"
    raw = await ainvoke_text(
        llm,
        [SystemMessage(content=system), HumanMessage(content=human)],
        timeout=timeout,
    )
    data = parse_model_json(raw)

    roles: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in data.get("roles") or []:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "").strip()
        if slug not in ids or slug in seen:
            continue
        seen.add(slug)
        label = next((s.label_zh for s in catalog.list_summaries() if s.id == slug), slug)
        target = str(item.get("handoff_to") or "").strip()
        roles.append(
            {
                "slug": slug,
                "label": label,
                "duty": str(item.get("duty") or "").strip()[:80],
                "handoff": str(item.get("handoff") or "").strip()[:80],
                "why": str(item.get("why") or "").strip()[:120],
                "handoff_to": target if target in ids else "",
            }
        )
        if len(roles) == 5:
            break
    if len(roles) < 2:
        raise ComposeUnavailable("fewer than two valid roles")

    leader = str(data.get("leader") or "").strip()
    if leader not in {role["slug"] for role in roles}:
        leader = roles[0]["slug"]
    return decorate_draft(
        {
            "kind": "intent",
            "intent_id": "ai",
            "composed_by": "ai",
            "label": str(data.get("label") or "推荐团队").strip()[:40],
            "reason": str(data.get("reason") or "").strip()[:160],
            "leader": leader,
            "roles": roles,
            "size": len(roles),
        },
        catalog,
    )
