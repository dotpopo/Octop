"""One sentence in, a team draft out.

No embeddings and no similarity scoring: on short Chinese queries, character
overlap ranked the wrong roles (a React perf question pulled in a mobile
developer). A keyword table with a curated role order is predictable, and a
miss is visible as `kind="none"` instead of a plausible wrong answer.
"""

from __future__ import annotations

from dataclasses import dataclass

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


def compose(text: str, catalog: ExpertCatalog) -> dict[str, object]:
    """Return a draft. Never creates anything; the caller confirms first."""
    query = (text or "").strip().lower()
    labels = _labels(catalog)

    if not query:
        return {"kind": "none", "reason": "说说你要做什么，我来组队", "roles": [], "size": 0}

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
            "size": len(intent.roles),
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
                "size": len(roles),
            }

    return {
        "kind": "none",
        "reason": "没听明白要做什么，试试「做个落地页」「帮我改文案」",
        "roles": [],
        "size": 0,
    }
