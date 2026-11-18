"""Product-defined team templates.

A template is a ready-made team, not a new entity type. Summoning one creates
an ordinary ``kind=team`` agent through the existing create path, so the team
drawer can still edit it later. Slugs here refer to curated expert packages
in ``library/``; tests assert that every one resolves.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TeamTemplate:
    id: str
    label: dict[str, str]
    scene: str
    leader_slug: str
    member_slugs: tuple[str, ...]
    handoffs: tuple[tuple[str, str, str], ...]
    cost_tier: int
    source: str
    # What the user would type to start this team. Filled from the upstream
    # example's scenario so summoning a team leaves a ready-to-send brief in
    # the composer instead of an empty box.
    opening: str = ""
    # The host's operating plan: which member takes which part, in which
    # order, and what each one hands over. Without it the host improvises the
    # workflow every time, which is how a team ends up answering a question
    # five times instead of once.
    plan: str = ""

    def all_slugs(self) -> tuple[str, ...]:
        return (self.leader_slug, *self.member_slugs)

    def plan_text(self) -> str:
        """The host's operating plan, derived from the roster and handoffs.

        The drawer shows the order and the arrows, but a host that only sees a
        list of peers has to invent the workflow every time — which is how one
        question gets answered five times instead of once. The plan is the
        order plus what each member hands to the next.
        """
        order = [self.leader_slug, *self.member_slugs]
        outgoing: dict[str, list[str]] = {}
        for src, dst, artifact in self.handoffs:
            outgoing.setdefault(src, []).append(f"{dst}（{artifact}）")
        lines = ["派工顺序：" + " → ".join(order)]
        if outgoing:
            lines.append("")
            lines.append("每位的产出交给谁：")
            for src, dsts in outgoing.items():
                lines.append(f"- {src} → {'、'.join(dsts)}")
        return "\n".join(lines)

    def to_api(self) -> dict[str, object]:
        members = set(self.member_slugs)
        return {
            "id": self.id,
            "label": self.label,
            "scene": self.scene,
            "leader_slug": self.leader_slug,
            "member_slugs": list(self.member_slugs),
            # Only in-team handoffs: a template names a subset of a longer
            # workflow, and an arrow to someone who was not summoned is a
            # dependency the reader cannot act on.
            "handoffs": [
                {"from": src, "to": dst, "artifact": artifact}
                for src, dst, artifact in self.handoffs
                if src in members and dst in members
            ],
            "cost_tier": self.cost_tier,
            "source": self.source,
            "opening": self.opening,
            "plan": self.plan or self.plan_text(),
        }


TEMPLATES: tuple[TeamTemplate, ...] = (
    TeamTemplate(
        id="arch-review",
        label={"zh": "技术方案评审", "en": "Architecture review"},
        scene="定架构、找坑、定技术选型",
        leader_slug="software-architect",
        member_slugs=(
            "frontend-developer",
            "security-engineer",
            "evidence-collector",
            "reality-checker",
        ),
        handoffs=(
            ("software-architect", "frontend-developer", "架构决策与边界"),
            ("frontend-developer", "security-engineer", "实现方案与攻击面"),
            ("security-engineer", "evidence-collector", "风险清单"),
            ("evidence-collector", "reality-checker", "逐条验收结果"),
        ),
        cost_tier=2,
        source="strategy/playbooks/phase-1-strategy.md",
    ),
    TeamTemplate(
        id="mvp-launch",
        label={"zh": "从 0 到 MVP 上线", "en": "Zero to MVP"},
        scene="几周内做出能用的产品",
        leader_slug="project-manager-senior",
        member_slugs=(
            "ux-architect",
            "software-architect",
            "frontend-developer",
            "content-creator",
            "evidence-collector",
        ),
        handoffs=(
            ("project-manager-senior", "ux-architect", "任务拆解与范围"),
            ("ux-architect", "software-architect", "设计规范与布局"),
            ("software-architect", "frontend-developer", "模块边界与接口"),
            ("frontend-developer", "evidence-collector", "可运行功能"),
            ("evidence-collector", "content-creator", "验收通过的功能清单"),
        ),
        cost_tier=3,
        source="examples/workflow-startup-mvp.md",
        opening="我们要做一个 SaaS MVP（团队回顾工具），4 周内上线：能注册、有核心功能、有一个落地页。先拆范围再动手。",
    ),
    TeamTemplate(
        id="landing-sprint",
        label={"zh": "落地页冲刺", "en": "Landing page sprint"},
        scene="一天内出一个能转化的落地页",
        leader_slug="ux-architect",
        member_slugs=("frontend-developer", "content-creator", "evidence-collector"),
        handoffs=(
            ("content-creator", "ux-architect", "文案与信息层次"),
            ("ux-architect", "frontend-developer", "布局规范"),
            ("frontend-developer", "evidence-collector", "页面实现"),
        ),
        cost_tier=2,
        source="examples/workflow-landing-page.md",
        opening="给新产品做一个落地页，今天上线：要好看、能转化，先定信息层次再动手。",
    ),
    TeamTemplate(
        id="xhs-launch",
        label={"zh": "小红书起号", "en": "Xiaohongshu launch"},
        scene="账号冷启动与爆款选题",
        leader_slug="xiaohongshu-operator",
        member_slugs=(
            "content-creator",
            "product-manager",
            "financial-analyst",
        ),
        handoffs=(
            ("product-manager", "xiaohongshu-operator", "定位与人群"),
            ("xiaohongshu-operator", "content-creator", "选题清单"),
            ("content-creator", "financial-analyst", "投放与产出估算"),
        ),
        cost_tier=2,
        source="examples/workflow-xiaohongshu-launch.md",
        opening="新消费品牌在小红书做第一波种草，预算有限，2 周内从策略到执行到复盘。",
    ),
    TeamTemplate(
        id="pre-launch",
        label={"zh": "上线前加固", "en": "Pre-launch hardening"},
        scene="上线前的质量门禁",
        leader_slug="reality-checker",
        member_slugs=(
            "security-engineer",
            "evidence-collector",
            "frontend-developer",
        ),
        handoffs=(
            ("security-engineer", "frontend-developer", "漏洞与修复项"),
            ("frontend-developer", "evidence-collector", "修复后的构建"),
            ("evidence-collector", "reality-checker", "逐项验收证据"),
        ),
        cost_tier=2,
        source="strategy/playbooks/phase-4-hardening.md",
    ),
    TeamTemplate(
        id="long-form",
        label={"zh": "深度长文", "en": "Long-form writing"},
        scene="白皮书、深度报告、书章",
        leader_slug="research-synthesist",
        member_slugs=("content-creator", "reality-checker"),
        handoffs=(
            ("research-synthesist", "content-creator", "研究结论与引用"),
            ("content-creator", "reality-checker", "初稿与事实清单"),
        ),
        cost_tier=1,
        source="examples/workflow-book-chapter.md",
        opening="把一堆语音笔记和零散材料，写成一篇有主张的第一人称长文，保留我的语气。",
    ),
    TeamTemplate(
        id="exec-team",
        label={"zh": "高管决策团", "en": "Executive decision team"},
        scene="定战略、拍板、跨部门取舍",
        leader_slug="project-manager-senior",
        member_slugs=(
            "product-manager",
            "software-architect",
            "content-creator",
            "financial-analyst",
            "security-engineer",
        ),
        handoffs=(
            ("product-manager", "software-architect", "产品方向"),
            ("software-architect", "financial-analyst", "成本与可行性"),
            ("financial-analyst", "security-engineer", "风险敞口"),
            ("security-engineer", "content-creator", "对外口径"),
        ),
        cost_tier=3,
        source="company/",
    ),
    TeamTemplate(
        id="growth-review",
        label={"zh": "增长复盘", "en": "Growth review"},
        scene="看数据、找杠杆、定下一轮实验",
        leader_slug="product-manager",
        member_slugs=(
            "financial-analyst",
            "xiaohongshu-operator",
            "research-synthesist",
        ),
        handoffs=(
            ("financial-analyst", "product-manager", "指标与漏斗"),
            ("research-synthesist", "product-manager", "用户反馈综合"),
            ("product-manager", "xiaohongshu-operator", "下一轮实验"),
        ),
        cost_tier=2,
        source="strategy/playbooks/phase-6-operations.md",
    ),
    TeamTemplate(
        id="enterprise-delivery",
        label={"zh": "企业功能交付", "en": "Enterprise feature delivery"},
        scene="合规多、跨团队的功能：拆需求、定边界、过安全、留验收证据",
        leader_slug="project-manager-senior",
        member_slugs=(
            "software-architect",
            "frontend-developer",
            "security-engineer",
            "evidence-collector",
            "reality-checker",
        ),
        handoffs=(
            ("project-manager-senior", "software-architect", "需求与范围"),
            ("software-architect", "frontend-developer", "接口与边界"),
            ("frontend-developer", "security-engineer", "实现与攻击面"),
            ("security-engineer", "evidence-collector", "风险与合规清单"),
            ("evidence-collector", "reality-checker", "验收证据"),
        ),
        cost_tier=3,
        source="strategy/runbooks/scenario-enterprise-feature.md",
        opening="要交付一个合规要求多的企业功能，跨团队协作。先拆需求与范围，再过安全与合规，最后留齐验收证据。",
    ),
    TeamTemplate(
        id="incident-response",
        label={"zh": "故障响应", "en": "Incident response"},
        scene="线上出事：先止血定级，再定位根因，最后出复盘",
        leader_slug="ops-engineer",
        member_slugs=(
            "software-architect",
            "frontend-developer",
            "security-engineer",
            "evidence-collector",
            "reality-checker",
        ),
        handoffs=(
            ("ops-engineer", "software-architect", "现场与时间线"),
            ("software-architect", "frontend-developer", "可疑变更与调用链"),
            ("frontend-developer", "evidence-collector", "复现步骤与日志"),
            ("evidence-collector", "security-engineer", "数据与权限影响"),
            ("security-engineer", "reality-checker", "风险结论"),
        ),
        cost_tier=3,
        source="strategy/runbooks/scenario-incident-response.md",
        opening="线上出故障了：先定级止血，再定位根因，最后出复盘。",
    ),
)


def get_template(template_id: str) -> TeamTemplate | None:
    for template in TEMPLATES:
        if template.id == template_id:
            return template
    return None
