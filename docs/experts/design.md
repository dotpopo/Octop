# 专家功能技术设计与开发实施交接文档 v3.0
## ——召唤专家 · 专家团（模板化 + 智能组队）· 会话名册

## 0. 文档信息

| 项 | 内容 |
|---|---|
| 项目 | Octop（`D:/2026/Octop/Octop`） |
| 分支 | `local/expert-collab`（基于 `main @ 2256f4b2`，不与上游同步） |
| 规则 | `contract.md`（同目录，冲突时以它为准） |
| 读者 | Coding Agent，只看本文档与代码即可开工 |
| 证据 | WorkBuddy `app.asar` 六个模块；本机代码路径已逐条核对；外部仓 DS-Bot / OpenMausBot / ZCode |

## 1. 结论摘要：本次要补的到底是什么

v1.0 的工程判断基本成立（复用创建链路、复用 teams 房间、名册独立表、轮次落 `thread_messages`）。它缺的是**用户视角**：一个第一次用 Octop 的人，怎么发现专家、怎么把专家拉进当前对话、拉进来之后看见什么、失败时知道怎么办。

WorkBuddy 在这件事上做对的核心不是功能多，而是**把"多智能体"这个复杂概念压缩成了一个动词 + 一个可见状态**：

- 动词：**召唤**（summon）。点专家、点专家团，都是"召唤"。用户不需要理解"团队房间/派工/派生线程"。
- 状态：**输入框里的一枚 chip**。召唤完成后，专家就"站"在输入框里，随时可撤下。

因此 v2.0 的优先级排序是：**交互与文案 > 数据表 > 调度算法**。调度（v1.0 的 `rounds.py`）仍然要做，但它对小白是不可见的，先把可见的部分做对。

---

## 2. WorkBuddy 的"添加专家 / 专家团"设计逆向

### 2.1 入口分层：4 个主动入口 + 1 个 AI 主动

| 层 | 位置 | 设计要点 | 证据 |
|---|---|---|---|
| L1 输入框「+」 | 会话输入框左侧加号 | 菜单分两组，第二组为 **`模式 / 专家 / 技能 / 连接器`**——专家与技能、连接器**同级**，暗示"专家是一种可插拔能力"，不是另一个物种 | `renderer/assets/wb-input-add-CbEGJ6V7.js`：`{id:'mode'},{id:'experts'},{id:'skills'},{id:'connectors'}` |
| L2 专家面板 | 同一「+」内联展开 | 搜索框 + 列表（**置顶/取消置顶**）+ 底部 **「召唤更多专家」**→ 跳专家中心；空态/搜索中/搜索不可用/加载失败 四态分开 | 同上：`input.wbAdd.experts.{pin,unpin,summonMore,empty,noResult,searching,searchUnavailable,loadFailed}` |
| L3 专家中心 | 侧栏独立页 | tab：**专家中心 / 我的专家**；分类 tab + 搜索 + **专家排行榜**（"基于使用频率与好评率"）；卡片按钮 **「立即召唤」** | `expertCenter.*` 全套文案（`summon/summoning/summonSuccess/leaderboard.*`） |
| L4 会话内浮层 | 聊天页浮动列 | **分页头像列**（上一页/下一页 + `N/M`），是"房间里有谁"的常驻可视化 | `colleagues-panel-Dv1qgga1.js`：`colleagues-chat-float__expert-list` / `expert-pager-status` |
| L5 AI 主动 | 工具执行中 | 工具调用时弹「**推荐专家**」卡，一键召唤，带 `正在召唤{name}…` 过渡态与失败兜底 | `tool.pluginRecommendation.{title.expert,toast.summoningExpert,error.expertSummonFailed,summary.appliedExpert}` |

> 对 Octop 的启示：**入口不必多，但要分级**。L1（`+` 菜单里的"专家"）是 90% 用户会走的路，必须一步到位；L3（专家中心）承担"逛"和"管理"；L4 承担"我在哪个房间、有谁"的持续可见性。**L5 先不做**（依赖工具推荐链路，成本高收益慢），列入 v2.1。

### 2.2 选择器：多选网格 + 双维度 tab + 底部确认

`renderer/assets/expert-picker-Cdi5txEu.js`（16 KB）+ `expert-picker-BPrk_BAK.css`（8 KB）给出完整结构：

```
.ec-picker-overlay      遮罩，24px 内边距，居中
.ec-picker-panel        54px 固定 header + 滚动 body + 固定 footer
  .ec-picker-header     「选择专家」+ 关闭
  .ec-picker-tabs-row   .ec-picker-tabs（行业分类）  .ec-picker-source-tabs（来源：本地/市场）
  .ec-picker-filters    搜索框
  .ec-picker-body       卡片网格（无限滚动：load-more + sentinel）
  .ec-picker-footer     「已选 {count} 位」   [取消] [确认]
```

关键实现细节（都是"顺手但决定体验"的）：

| 细节 | 实现 | 为什么重要 |
|---|---|---|
| 确认按钮在未选时**置灰** | `disabled: w.size===0 && (r?.length??0)===0` | 不让用户点了没反应 |
| 已选数量常驻 footer | `picker.selectedCount = 已选 {count} 位` | 多选场景的"我选了几个"心智锚点 |
| 本地 + 市场结果**合并去重**后统一渲染 | `filterLocalExpertsForPicker` / `matchesKeyword` / `getSearchableText` | 用户不关心数据来自哪，只关心"搜得到" |
| 无限滚动而非分页 | `ec-picker-load-more-sentinel` + `waitForNextPaint()` | 避免长列表卡顿与翻页心智 |
| 详情按需拉取 | `shouldFetchMarketDetail` | 列表页不背详情请求 |

### 2.3 添加之后：输入框里的 chip 与三条"别自作聪明"规则

| 规则 | 证据 | 说明 |
|---|---|---|
| 召唤后输入框出现 **chip**（头像 + 名字 + ×） | `wb-status-chips-BufHiGHw.js`；`input.expertChip.clear = 取消选中专家 {name}` | "已召唤"必须可见、可撤销 |
| 切换专家时 chip **不闪空** | `isExpertSelectionDisplayable(e)` 不成立时沿用上一个可显示值（`i.current`） | 加载间隙不出现空 chip，避免"我的专家没了"的错觉 |
| 已选专家时**禁用快速问答模式**并说明原因 | `chatInput.mode.quick.disabled.expert = 当前已选择专家，暂不支持快速问答模式` | 互斥能力要**说出原因**，不是静默禁用 |
| 专家自带**推荐提示词**，但不覆盖用户输入 | `expert.promptOverwrite.dialog.{title,content}`：`检测到输入框已有内容，是否使用该专家推荐的默认提示词覆盖当前提示词？` | 默认帮用户写好第一句，但**决定权还给用户** |
| 切换专家团**会开新对话**，提前告知 | `expert.teamSwitch.dialog`：`当前对话正在使用专家团协作，切换到其他专家需要开启新对话。` | 上下文丢失类操作必须先讲清后果 |

### 2.4 专家团：同一动词 + 角色分层 + 一次性成本知情

| 设计 | 证据 |
|---|---|
| 专家团与专家、企业智能体并列为一个 tab | `colleagues.createDialog.hireExpert.tab.{expert,team,enterprise}`；`unifiedMarket.tab.experts` |
| 团队卡有 **`专家团` badge + `主理人` + `团队成员` + `使用技能`** 四要素 | `expertCenter.{teamBadge,teamLeaderBadge,teamMembers,teamSkills}` |
| 召唤团队 = 同一个「召唤」动作 | `summonTeamWithName = 召唤{name}`（与 `summonExpertWithName` 同构） |
| **首次召唤团队前一次性知情** | `expertCenter.teamSummonConfirmDialogTitle = "专家团"使用提示`<br>`…Content = "专家团"可能会调用多位"专家"协同执行任务，积分消耗通常为"专家"的数倍。`<br>`…Confirm = 悉知并继续使用` |
| 团队不可用时给确定空态 | `expertCenter.teamComingSoon = 暂无专家团` |

> **对 Octop 必须做本土化改写**：Octop 是自托管，没有"积分"。成本提示要换成 Octop 真实成本：**并行调用多位专家 → 更多 token 与更长耗时，且可能触发多次工具审批**。照搬"积分"是错的。

### 2.5 失败与空态：文案矩阵（这部分最见功力）

`collab.config.expertsDrawer.toast.*` 把一次"添加专家"的所有失败路径都单独写了一句人话：

| 场景 | 文案 |
|---|---|
| 权限不足 | 抱歉，您当前没有权限进行该操作 |
| 登录过期 | 登录已过期，请重新登录后重试 |
| 参数错 | 请求参数有误，请刷新页面后重试 |
| 限流 | 操作过于频繁，请稍后重试 |
| 服务端 | 服务器异常，请稍后重试 |
| 网络 | 网络连接异常，请检查网络后重试 |
| 专家已下架 | 专家不可用或已下架 |
| 市场不可用 | 专家市场暂不可用，请稍后重试 |
| 重复添加 | 选取的专家已添加到项目中 |
| **部分失败** | 以下专家添加失败：{names} |
| **部分文件被跳过** | 以下专家部分文件被跳过：{names} |

空态一律给**下一步**，不只说"没有"：

- `还没有添加专家`
- `暂无使用记录` → `去专家中心召唤你的第一个专家吧`
- `没有找到与「{keyword}」匹配的专家，试试其他关键词`
- `暂无详细能力介绍` / `暂未配置技能`（详情页分块空态）

### 2.6 可复用的 8 条设计原则（本次落地的判据）

1. **一个动词**：召唤。不要"接入/添加/引入/召唤"混用。
2. **能力同级**：专家与技能、连接器在同一菜单层级，不做成独立产品入口。
3. **多选 + 确认**：批量场景给"已选 N + 确认"，不给逐个点。
4. **状态可见可撤**：召唤后立刻在输入框可见，且一个 × 就能撤。
5. **过渡不闪空**：异步切换时保留上一稳定值。
6. **默认帮我写，但不替我做主**：推荐提示词只在空输入框自动填，有内容必弹确认。
7. **贵的能力先说价**：专家团首次使用给一次性知情；上下文丢失类操作（换团队开新对话）提前说。
8. **失败说人话 + 给下一步**：每类错误一句独立文案；部分成功列名单；空态指路。

### 2.7 证据可复现路径（供复核，不要求复跑）

| 目标 | 路径（`app.asar` 内） | 提取方式 |
|---|---|---|
| 「+」菜单分组 | `renderer/assets/wb-input-add-CbEGJ6V7.js`（77 KB） | asar 头 JSON 取 `offset/size`（offset 是**字符串**；数据段起点 = `8 + u32@4`） |
| 多选网格选择器 | `renderer/assets/expert-picker-Cdi5txEu.js` + `.css` | 同上 |
| 已选 chip | `renderer/assets/wb-status-chips-BufHiGHw.js` | 同上 |
| 召唤 API（含推荐提示词） | `renderer/assets/contexts-Sj4KeG90.js`（7 MB，搜 `summonExpert`） | `summonExpert(id, …, {id, defaultInitPrompt:{zh,en}})` |
| 团队成本知情 / 切换开新对话 | `renderer/assets/main-content-core-BhuhZhuq.js`（312 KB） | 搜 `teamSummonConfirmDialogTitle` |
| 分页成员条 | `renderer/assets/colleagues-panel-Dv1qgga1.js`（191 KB） | 搜 `expertRail` |
| 全部中文文案 | `renderer/assets/zh-cn-d6gazmYf.js`（1.16 MB） | 值为反引号 + `\uXXXX` 转义，共 12017 键，其中 expert 相关 236 键 |
| 内置推荐专家 | `resources/builtin-expert-recommendations/curated-experts.json`（20 KB，unpacked） | 直接读 |

> 备注：`WorkBuddyAI.exe`（204 MB）是 Electron 壳，专家逻辑**不在 exe 里**，全在 `app.asar`。用 REA / Craft Anything 分析 exe 的 native 层对本次任务是无效路径，正确路径是 asar 内的 JS 模块。

---

## 3. Octop 现状核对（2026-11-16 实测）

### 3.1 现有能力

| 能力 | 证据 | 对方案的影响 |
|---|---|---|
| 专家页已有三 tab：`my / teams / market` | `dashboard/src/pages/Experts/index.tsx:76` `type TabKey = "my" \| "teams" \| "market"`；`:140` 支持 `?create=team` 深链 | **专家团不是从零建**，直接改造 `TeamDrawer` |
| 团队成员选择器已实现（搜索 + 多选 + 选中置前） | `pages/Experts/components/TeamMemberPicker.tsx`（177 行，`isPickableExpert` / `selectedRosterIds`） | 多选交互的**现成范式**，会话名册应复用同一套视觉 |
| 团队抽屉已实现 | `pages/Experts/components/TeamDrawer.tsx`（692 行） | 团队创建/编辑不必新写 |
| 聊天内专家选择器已实现 | `pages/Chat/components/ExpertPickerPopover.tsx`（202 行）：`SearchablePickerPanel` + 连接来源分组 + 隐藏/显示 + 底部"管理专家"→ `/experts` | **这是本次要升级的主体**：现状是"搜索+单点切换"，缺分类/多选/确认/置顶/召唤语义 |
| `+` 菜单与紧凑选择器已存在 | `ChatInputActionsRow.tsx`（`openCompactPicker` / `renderPickerBody` / `composerMore`） | 「专家」入口直接挂进现有 plus menu，不新造菜单 |
| @ 菜单已存在且含 agents/subagents/files 三类 | `MentionPickerMenu.tsx`（246 行，`MentionPick.kind`） | 会话名册并入 `agents` 数据源，不新造组件 |
| 团队会话已有"发言人"标识 | `TeamChatBadge.tsx`；`MessageBubble.teamSpeaker.test.tsx`（109 行）、`TurnProcessBlocks.teamSpeaker.test.tsx`（94 行）、`chat.teamHostHover = 主持人` | 现状是 **host 转述 + 署名**；REQ-004 要做的是"成员直发上墙"，属于**改造投影层**而非新建 |

### 3.2 路径核对

| 符号 | 位置 |
|---|---|
| `src/octop/infra/agents/manager.py:865` `create()` / `:426` `AgentCreateSpec` | ✅ 成立（实测 `:865 async def create(`、`:425 class AgentCreateSpec`，差 1 行） |
| `src/octop/infra/agents/teams/team_manager.py:2213 / :2230` allowlist 合并点 | ✅ 成立 |
| `src/octop/infra/agents/teams/service.py:71` `_user_may_use_member` | ✅ 成立 |
| `src/octop/api/routers/experts.py:1011` `POST /agents/from-expert/{expert_id}` | ✅ 成立 |
| `src/octop/api/routers/teams.py` 团队 API | ✅ 成立（文件 docstring 即 `create, list, update roster`） |
| 迁移编号从 `029` 起 | ✅ 成立（现有最大 `028_conversation_shares`） |
| `octop_harness/teams/util.py:45/72`、`octop_harness/middleware/peer.py:184` | ⚠️ **行号全部成立，但源码不在 git 仓库内**：实际路径 `D:\2026\Octop\data\portable\packages\octop_harness`（实测 `peer.py:184 self._tools_by_mode = {mode: build_team_tools(...)}`、`util.py:45 parse_team_peers`、`util.py:72 derive_peer_thread_id`）。该目录**不是 git 仓库**，是随包分发的依赖 → 可读、**不可改**（改动会在升级时被覆盖）。见 §8 R6 |

### 3.4 外部参考复核

| 引用 | 结果 |
|---|---|
| DS-Bot `ds-bot/src/host/groups.js:40-69` IDLE_BODY 守卫 | ✅ 成立：`:40 IDLE_ACK_WORDS`、`:55 IDLE_BODY`、`:67` 判定 |
| DS-Bot `ROOM_DELTA_MAX = 24` | ✅ 成立（`:36`，`:79` 增量窗口） |
| OpenMausBot `server/host/room-sessions.ts` | ✅ 存在 |
| ZCode "生命周期事件为源" | ✅ 仓库存在（`DESIGN.md` / `CONTEXT.md`），沿用其结论 |

---

### 3.5 新增资源盘点：agency-agents / agency-agents-zh

两个仓库都是 MIT，后者是前者的中文分叉（上游基线 `4e3ac3c`，2026-10-20）。**实测（逐文件读 frontmatter）：313 位角色、22 个部门**。它们不是"提示词合集"，而是一套带编队方法论的完整角色库。

部门分布（用于首批策展配比）：`engineering 75 / specialized 64 / marketing 44 / gis 13 / security 12 / design 11 / testing 10 / sales 9 / finance 9 / support 7 / project-management 7 / paid-media 7 / company 7 / academic 7 / spatial-computing 6 / product 6 / game-development 6 / supply-chain 5 / healthcare 3 / legal 2 / hr 2 / research 1`。

| 资产 | 位置 | 规模 | 本次用途 |
|---|---|---|---|
| 角色定义（中文） | `agency-agents-zh/<division>/*.md` | **313 个**（frontmatter 齐备） | 专家库冷启动：导入为 Octop 专家包（§4.8-①） |
| 角色定义（英文） | `agency-agents/<division>/*.md` | 261 个 | 补 `label.en` / `description.en` |
| 部门元数据 | `agency-agents/divisions.json` | 18 部门（label + Lucide icon + hex 色） | 专家中心分类 tab 的图标与配色（§4.8-②） |
| 中文部门划分 | `agency-agents-zh/CATALOG.md` | 22 部门（中文名 + emoji + 计数） | 分类 tab 的中文名与 emoji |
| **编队纲领** | `strategy/nexus-strategy.md` | 15 章 | **专家团组队算法**：7 阶段 × 成员 × 交接 × 质量门禁（§4.6） |
| **交接依赖图** | `nexus-strategy.md` §10.1/§10.2 | 9×9 字符矩阵（`●`=产出被消费）+ 12 组关键交接对（含"频率"列） | **选人的硬约束**：谁必须先于谁（§4.6.2） |
| **阶段剧本** | `strategy/playbooks/phase-0..6.md` | 7 份，各标人数与守门人 | 预置编队模板的来源（§4.6.1） |
| **示例工作流** | `examples/workflow-*.md` | **5 份**（landing-page / startup-mvp / book-chapter / xiaohongshu-launch / with-memory） | 预置编队模板 + 团队的"第一句话"（§4.8-④） |
| 激活提示词 | `strategy/coordination/agent-activation-prompts.md` | — | 成员被召唤时的 system 注入模板（§4.8-⑤） |
| 交接模板 | `strategy/coordination/handoff-templates.md` | — | 群聊里成员间 @ 交接的卡片格式（§4.8-⑤） |
| C 级高管 | `company/*.md` | 7 位 | 「高管决策团」模板 |
| 评估样例 | `evals/` | — | v2.1 不做，留作后续"专家能力自测" |

**转换器可行性（新增证据）**：`scripts/convert.sh` 已内置 **20 个目标**，其中**包含 `workbuddy`**（8 处引用），但**没有 `octop`**。每个 `convert_x` 只读 `name/description/emoji/color` + 正文，分发处是一个 `case`（`:731-749`）。→ 加 `octop` 转换器 = 写一个函数 + 加一行 case，**方案可行且与上游同构**。

**角色定义格式（契约）**：YAML frontmatter 必含 `name / description / color / emoji`，可选 `vibe`；正文按 `## 🧠 Identity & Memory` / `## 🎯 Core Mission` / 交付物分节。`scripts/lint-agents.sh` 就是这套契约的校验器，`scripts/convert.sh` 有 20 种目标工具的转换器——**照它的模式加一个 `octop` 转换器即可**。

**许可证**：两个仓库均 MIT，zh 版为双版权（原英文版 `Michael Sitarzewski` + 中文 `jnMetaCode`）。导入内容必须保留 `LICENSE` 与双版权声明，见 §8 R11。

---

## 4. 优化后的交互设计

### 4.1 术语表（全文统一，代码与文案都用这套）

| 概念 | 采用词 | 不用 | 理由 |
|---|---|---|---|
| 把专家拉进当前对话 | **召唤** | 接入 / 添加 / 引入 | 一个动词覆盖专家与专家团，且带"它来了"的画面感 |
| 把专家移出当前对话 | **撤下** | 剔除 / 移除 / 删除 | 与"召唤"对仗，且不暗示删除实体 |
| 会话内的专家集合 | **会话名册** | 常驻名册 / roster | 避开 `roster` 的既有含义 |
| 多位专家协同的实体 | **专家团**（负责人叫**主理人**） | 团队 / team room / host | 与现有 `kind=team` 兼容，UI 只说专家团 |
| 一次性生成新专家 | **生成专家** | 克隆 / 繁衍 | 保留 v1.0 说法 |

### 4.2 四个界面状态的完整定义（这是 v1.0 完全没有的部分）

**S1 未召唤态（默认）**
- 输入框左侧 `+` 菜单中"专家"项常显，右侧显示当前已召唤数量（0 时不显示）。
- 会话顶部/侧栏不出现名册条（避免空条占位）。
- 首次使用引导：输入框 placeholder 轮播中包含一句 `召唤一位专家帮你，或直接说需求`。

**S2 召唤中（异步）**
- 点击卡片后立即关闭选择器，在输入框上方插入 **skeleton chip**（头像位灰块 + "召唤中…"）。
- 失败则 chip 原地变红 + 一行原因 + 「重试」按钮，**不弹 toast 就消失**。
- 成功则 chip 就地替换为真实头像与名字（**同一位置、不闪烁**，对应 WorkBuddy 的 `isExpertSelectionDisplayable` 保底策略）。

**S3 已召唤态**
- 输入框内 chip：`[头像] 名字 ×`，`×` 的 aria-label 为 `撤下专家 {name}`。
- 若专家带推荐提示词且输入框为空 → 自动填入并以**浅色占位样式**显示（用户一打字即视为用户内容）。
- 若输入框**非空** → 不自动填，弹确认：`使用「{name}」推荐的提示词？检测到输入框已有内容，选择使用将替换当前内容。` `[保留我的] [使用推荐]`
- 已召唤专家时，模式选择器中的"快速问答"置灰，tooltip 说明原因（不静默禁用）。

**S4 已召唤专家团**
- chip 变为**组 chip**：`[团队头像] 名称 · N 位专家 ×`，hover 展开成员头像列表（主理人在首位并有 `主理人` 标）。
- 首次召唤时先弹一次性知情（见 §4.3），确认后才进入 S2。
- 在专家团会话中改选单个专家 → 弹 `当前对话正在使用专家团协作，切换为单专家需要开启新对话。` `[开新对话] [留在此对话]`。

### 4.3 专家团成本知情（Octop 本土化文案）

```
标题：使用「专家团」前请确认
正文：专家团会同时调用多位专家协作，通常意味着更多 token 消耗与更长等待时间，
      也可能在一次任务中触发多次工具审批。
      你可以在任务进行中随时撤下不需要的成员。
按钮：[取消] [了解，继续召唤]
勾选项：不再提示（本设备）
```

要点：**一次性**（勾选后记住，存 localStorage 按 userId 隔离，不落库）、**说真实成本**（token/时间/审批，不说积分）、**给退路**（随时可撤成员）。

### 4.4 选择器的三个视图（替代 v1.0 的单列表）

| 视图 | 何时用 | 内容 | 复用 |
|---|---|---|---|
| V1 内联面板 | `+` 菜单点"专家" | 搜索 + 我的专家列表（置顶优先）+ 底部「去专家中心」 | 升级现有 `ExpertPickerPopover` |
| V2 全量选择器 | 「去专家中心」/批量场景 | 分类 tab + 来源 tab（我的/共享/市场）+ 搜索 + **多选网格** + footer `已选 N 位 / 取消 / 确认` | 新建 `ExpertSummonDialog`，布局照 `ec-picker` |
| V3 名册条 | 已召唤后常驻 | 横向头像条（超过 N 个出现翻页 `1/3`），点击可撤下/查看 | 新建 `SessionMemberRail`，行为照 `colleagues-chat-float__expert-list` |

选择器状态必须覆盖：`loading` / `empty`（无专家，给"去创建"）/ `searching` / `noResult`（回显关键词）/ `loadFailed`（可重试）/ `partialUnavailable`（部分来源不可用，其余照常可选）。

### 4.5 失败文案矩阵（Octop 落地版）

| 错误码 | 用户看到的文案 | 是否可重试 |
|---|---|---|
| `ROSTER_FULL` | 一个会话最多召唤 {max} 位专家，先撤下一位再试 | 否 |
| `ROSTER_DUPLICATE` | {name} 已在当前会话中 | 否（幂等，不报错只提示） |
| `AGENT_NOT_FOUND` / `EXPERT_UNAVAILABLE` | 该专家不可用或已被删除 | 否 |
| `PERMISSION_DENIED` | 你没有权限召唤这位专家（可能未共享给你） | 否 |
| `QUOTA_EXCEEDED` | 今天已生成 {n} 个专家，明天再来（或联系管理员调整） | 否 |
| `NAME_TAKEN` | 已有同名专家「{name}」，换一个名字：建议「{suggestion}」 | 是（改名后重试） |
| `CREATE_FAILED` | 专家创建失败，已回滚，未产生半成品。{reason} | 是 |
| `TEAM_SWITCH_REQUIRES_NEW_CHAT` | 专家团与单专家不能共用同一对话，需开启新对话 | 是（引导开新对话） |
| 网络/服务端/限流 | 网络连接异常… / 服务器异常… / 操作过于频繁… | 是 |
| 部分成功 | 已召唤 {ok} 位；以下失败：{names} | 是（仅重试失败项） |

**规则**：一个 toast 只讲一件事；部分成功必须列名单；所有可重试错误必须带按钮。

---

### 4.6 专家团不再从零建（v2.1 核心增量）

**问题**：v2.0 的建团路径是「新建团队 → 从空名册里逐个勾选成员 → 起名 → 保存」。对小白来说这里有三个卡点：不知道**该选几个**、不知道**该选谁**、不知道**选完怎么用**。WorkBuddy 用"预置团 + 成本知情"缓解了第一个，但选人仍是黑箱。

**解法**：把"选人"这件事从用户手里拿走，改成**三条路径**，用户永远不必面对空名册。

```
L0 预置编队   →  点一张模板卡，团就建好了（0 决策）
L1 一句话组队 →  描述你要做的事，系统出团队草稿卡（1 句话）
L2 从现有团衍生 → 另存为 / 加一个角色 / 换主理人（增量修改）
```

#### 4.6.1 L0：8 个预置编队（0 决策建团）

直接由 agency 的示例工作流与阶段剧本派生，**每个模板的成员都有出处**，不是拍脑袋配的。

| 模板 ID | 展示名 | 主理人 | 成员 | 适用场景 | 成本档 | 出处 |
|---|---|---|---|---|---|---|
| `exec-team` | 高管决策团 | 首席执行官 | 技术/产品/营销/财务/运营负责人 + 幕僚长 | 定战略、拍板、跨部门取舍 | ★★★ | `company/` 7 位 |
| `mvp-launch` | 从 0 到 MVP 上线 | 高级项目经理 | UX 研究 / 后端架构 / 前端开发 / 增长 / 现实检验 | 4 周内做出能用的产品 | ★★★ | `workflow-startup-mvp.md` |
| `landing-sprint` | 落地页冲刺 | 品牌守护者 | UX 架构 / 前端开发 / 文案 / 证据收集 | 一天内出一个能转化的落地页 | ★★ | `workflow-landing-page.md` |
| `xhs-launch` | 小红书起号 | 小红书运营 | 内容策略 / 视觉设计 / 数据分析 / 投放 | 账号冷启动、爆款选题 | ★★ | `workflow-xiaohongshu-launch.md` |
| `arch-review` | 技术方案评审 | 软件架构师 | 安全工程师 / 测试 / DBA / 运维 | 评审架构、找坑、定技术选型 | ★★ | `playbooks/phase-1-strategy.md` |
| `pre-launch` | 上线前加固 | 智能体编排者 | 安全 / 测试 / 证据收集 / 运维 | 上线前的质量门禁 | ★★ | `playbooks/phase-4-hardening.md` |
| `long-form` | 长文写作 | 总编辑 | 研究者 / 叙事学家 / 事实核查 | 深度长文、报告、书章 | ★ | `workflow-book-chapter.md` |
| `spatial-delivery` | 空间数据交付 | GIS 专家 | 制图 / 空间分析 / 三维可视化 | 地图、空间分析、GIS 可视化 | ★★ | `gis/` + `workflow-spatial-discovery.md` |

**模板卡设计**（专家团 tab 首屏，横向 2 列网格）：

```
┌─────────────────────────────────────┐
│ [头像叠层 4 个]        从 0 到 MVP   │
│ 高级项目经理 主理 · 共 6 位           │
│ 4 周内做出能用的产品                  │
│ 预计：token ★★★ · 约 20–40 轮        │
│              [看看成员] [召唤这个团]  │
└─────────────────────────────────────┘
```

- **「看看成员」**展开抽屉：每位成员一行（头像 + 名字 + 一句"他负责什么 → 交给谁"），可点单个撤下再召唤（编辑态只在召唤前）。
- **「召唤这个团」**直接进 S2（召唤中）→ S4（已召唤专家团），**不经过建团表单**。
- 模板建出的团是**普通团队**（`kind=team`），后续可在 `/experts?tab=teams` 里改；不引入"模板实例"这种新概念。

#### 4.6.2 L1：一句话组队（1 句话 + 一次确认）

入口：专家团 tab 顶部输入条 `描述你要做的事，我来组队`，或输入框 `+` → 专家 → 底部 `不知道选谁？说说你要做什么`。

**组队算法（v2.1 修正版：意图表，不做语义检索）**

> **实测结论（2026-11-16，在真实 313 个角色上跑过两版原型）**
> 第一版用「中文 bigram 相似度 + 部门关键词」从全量角色里检索，10 条真实需求里 1 条完全无命中（"SaaS 落地页"），且输出荒谬人选：React 性能优化配出"移动应用开发者"，小红书增长配出"趣味注入师"，PG 安全审计配出"嵌入式固件工程师"。根因是中文短查询与角色描述的二字符重合度信噪比太低。
> 第二版改成**意图表 + 策展角色目录**，同样 10 条需求：命中有据、团队规模 1–3、0 个角色解析失败。**因此本功能不使用向量检索或相似度排序来选人。**

三级匹配，逐级降级，每级都能说出理由：

```
输入 q

① 意图命中（主路径，覆盖约 80% 请求）
   INTENTS 表：14 条意图 × 关键词表 × 预定义团队骨架
   命中即产出：意图名 + 触发词 + 角色序列（每人带"负责什么 → 交给谁"）
   例："SaaS 落地页" → 落地页意图 → UX 架构师 → 前端开发者 → 内容创作者

② 部门降级（意图未命中）
   部门关键词命中最多者 → 取该部门策展目录前 2 位
   1 位即够时直接建议单人

③ 无命中
   不出团，回一句"没听明白要做什么"，给 3 个示例需求让用户点
```

**INTENTS 表是产品资产，不是代码逻辑**。落 `teams/intents.py`，每条含 `id / label / keywords[] / roles[(slug, duty, handoff)]`。新增意图只加一行，不改算法。

| 意图 | 触发词（节选） | 团队骨架 |
|---|---|---|
| 落地页 / 官网 | 落地页、官网、产品页 | UX 架构师 → 前端开发者 → 内容创作者 |
| 从 0 做产品 | 从零、做一个应用、mvp | 高级项目经理 → 软件架构师 → 后端架构师 → 前端开发者 → 证据收集者 |
| 竞品 / 市场研究 | 竞品、定价策略、调研 | 产品经理 → 研究综合专家 → 财务分析师 |
| 社媒增长 | 小红书、抖音、涨粉、选题 | 小红书运营 → 内容创作者 → 视觉叙事师 |
| 性能优化 | 性能、首屏、卡顿 | 前端开发者 → 性能基准师 |
| 融资材料 | 融资、bp、路演 | 财务预测分析师 → 投资研究员 → CEO |
| 文案润色 | 改文案、润色、更口语 | **单人**：内容创作者 |
| 数据库安全审计 | 安全审计、渗透、越权 | 安全架构师 → 数据库优化师 → 合规审计师 |
| 知识库 / 智能客服 | 知识库、客服、rag | RAG 管线工程师 → 客服响应者 → 产品经理 |
| 代码审查 / 重构 | review、重构、技术债 | 代码审查员 → 软件架构师 |
| 深度长文 / 报告 | 白皮书、深度文章、综述 | 研究综合专家 → 内容创作者 → 现实检验者 |
| 数据分析 / 报表 | 看板、指标、转化率 | 数据分析师 → 产品经理 |
| 小程序 / 移动端 | 小程序、app、安卓 | 高级项目经理 → 小程序开发者 → 证据收集者 |

**规模规则**：意图表里声明的人数就是团队人数，**不追求 5 人**（实测 10 条需求里 7 条只需 2–3 人）。5 只是硬上限。

**「换一个人」**：在该角色所属部门内给 3 个候选（部门策展目录顺序），不重跑意图匹配。

**为什么这不等于"又一套模板"**：L0 的模板是**成品团**（点一下就成），有名字、有成本档、成员固定；L1 的意图表是**成团规则**（根据你说的话拼一个团），带意图判定与理由，成员可逐个替换。两者共用同一份角色目录与交接说明。

**输出：团队草稿卡**（不是直接建团，必须确认）：

```
┌──────────────────────────────────────────────────┐
│ 我建议这个团 · 4 位                                │
│ 高级项目经理（主理） 负责拆解与收口                 │
│ ├ UX 架构师        产出设计规范 → 交给前端开发者    │
│ ├ 前端开发者       按规范实现 → 交给证据收集者      │
│ └ 证据收集者       逐条验收 → 判定通过/不通过       │
│                                                    │
│ 为什么这样配：设计产出需要工程消费，缺一环就断链     │
│ 预计：token ★★ · 约 10–20 轮                       │
│              [换一个人] [就这样，召唤]              │
└──────────────────────────────────────────────────┘
```

- **每一行都带"→ 交给谁"**，这是小白唯一需要理解的编排知识，也是"这个团不是随便凑的"的证明。
- **「换一个人」**只换该行，弹出同部门候选（3 个），不重开整卡。
- 确认后：`TeamDraft` → 建团（复用 `AgentManager.create` 的 team 分支）→ 自动召唤进当前会话（S4）。

#### 4.6.3 L2：从现有团衍生（增量修改）

| 动作 | 入口 | 行为 |
|---|---|---|
| 另存为新团 | 团详情页 `⋯` | 复制成员与主理人，提示"改个名字就是新团" |
| 加一个角色 | 团内聊天输入 `再加一个做数据埋点的` | 走 L1 的单角色版本：只输出 1–2 位候选 + 一句理由，确认即加 |
| 换主理人 | 成员行 `设为主理人` | 校验：主理人必须是 `project-management` 或 `specialized` 编排类角色，否则提示"这个角色更适合当成员" |

#### 4.6.4 边界：什么时候不该用专家团

团不是越多越好。三条硬边界（都要在 UI 上说出来）：

1. **单点任务不建团**：需求只命中 1 个部门时，直接召唤 1 位专家，草稿卡提示"这件事一位专家就够了"。
2. **规模上限 5**：L1 最多 5 人；L0 模板里 `exec-team` 是 6 人（唯一例外，因为它是"决策"场景，不需要逐人发言）。
3. **成本必须先讲**：L0/L1 进 S2 之前都弹 §4.3 的成本知情（首次），文案里把档位换成真实数字（模板卡上的 `★★` 对应"约 N 轮 / 预计 M 分钟"）。

**与现有手工建团的关系（避免两套并行）**：

| 场景 | 规则 |
|---|---|
| 用户从 `/experts?tab=teams` 手工建团 | 完全照旧，不改 `TeamDrawer` 的流程；新功能只是多两个入口 |
| 模板/组队建出的团 | 就是普通团队（`kind=team`），可被 `TeamDrawer` 编辑、可加成员、可删除；**不引入"模板团"类型** |
| 团队里出现导出/分享 | 沿用现有团队分享，不因来源不同而不同 |
| 模板 ID 的记录 | 只作为草稿上的 `template_id` 用于统计；团本身不存模板 id（避免"模板升级要不要同步"的死结） |

**本版明确不做（防扩散）**：专家市场发布链路、IM 渠道专属 UI、专家间计费、团队模板的可视化编辑器、向量检索选人、专家能力自测（evals）。

### 4.7 状态机与不变式（v2.1 新增，实现的判据）

这个功能里散落着 **8 个隐式状态机**。它们现在只存在于字符串常量、布尔组合和前端 `useState` 里，是本功能最容易出 bug 的地方（重复召唤、轮次重入、草稿卡重复确认、撤下正在发言的成员）。

**处理原则（Model the Domain）**：每个状态机都落成**显式转移表**，集中在两处，禁止在业务代码里散写 `if status == "x"`：
- 后端 `src/octop/infra/agents/teams/fsm.py`：转移表 + `assert_transition(machine, src, event, dst)`
- 前端 `dashboard/src/pages/Chat/state/fsm.ts`：同构转移表 + reducer

两张表必须与本节一致；`tests/unit/agents/test_fsm.py` 断言"每张表对所有 (state, event) 组合都有明确结果（转移或显式拒绝）"，防止新增状态时漏分支。

**当前状态（2026-11-16 修正）**：M1/M3/M4/M5/M6/M7/M8 **只有设计，没有代码**——上一轮写过的 `teams/fsm.py` 已随整分支回退（`git reset --hard 2256f4b2`）。本轮按此节重新落地，并用 `statechart` 技能做一次 TLA+ 校验后再写 Python。M2 属前端，随 reducer 落地。

#### 4.8.1 总览

| # | 状态机 | 持久介质 | 生命周期 | 关键不变式 |
|---|---|---|---|---|
| M1 | 草稿（专家 / 团队共用） | `expert_draft.status` | 分钟级 | 只有 `drafted` 可确认；`created` 终态不可回退 |
| M2 | 召唤请求（UI） | 无（内存） | 秒级 | 同一专家同时最多一个在途请求 |
| M3 | 名册成员 | `thread_members.status` | 会话级 | 一行一生；active 数 ≤ `ROSTER_MAX` |
| M4 | 房间模式 | `thread_room_state.mode` | 会话级 | `discussion` 需 ≥2 个 active 成员 |
| M5 | 群聊轮次 | `room_round.status` | 单轮 | 同会话同时最多一个 `open` |
| M6 | 单成员发言 | `room_round.speakers_json[].status` | 一轮内 | `done` 后不可回 `speaking` |
| M7 | 成本知情 | `thread_room_state.team_ack_at` + localStorage | 设备级 | 每设备每团队类型一次 |
| M8 | 导入作业 | 无（脚本进程） | 一次性 | slug 幂等；单条失败不中断整批 |

#### 4.8.2 M1 草稿（`expert` / `team` 共用，`kind` 区分）

状态：`drafted` → `confirming` → `created` ｜ `confirming` → `create_failed` → `drafted`（重试）｜ `drafted` → `void`

| 事件 | 从 | 到 | 守卫 |
|---|---|---|---|
| `submit` | drafted | confirming | `spec_json` 通过 schema 校验；配额未超 |
| `create_ok` | confirming | created | 回填 `agent_id` |
| `create_err` | confirming | create_failed | 写 `error_text` |
| `retry` | create_failed | drafted | 允许改 spec 后重提 |
| `void` | drafted / create_failed | void | 终态；不留 agent 行 |

**非法转移（必须显式拒绝）**：`created → *`（终态）、`confirming → drafted`（无 `create_err` 时）、`void → *`。
**幂等**：同一 `draft_id` 并发 `submit` 只允许一个成功（`UPDATE ... WHERE status='drafted'` 返回行数判定，不先查后写）。

#### 4.8.3 M2 召唤请求（前端）

状态：`idle` → `requesting` → `ok` ｜ `failed` → `requesting`（重试）

- **不变式**：同一 `agent_id` 同时只有一个在途请求（`Map<agentId, Promise>` 去重）；`ok` 后仍保留 1.5s 让 chip 完成动画再清空。
- **不做**：不做超时自动重试（会与用户手动重试叠加，产生两次召唤）。失败必须由用户点重试。
- **落地**：`SummonController`（前端单例），不用 React state 表达在途状态，避免 re-render 竞态。

#### 4.8.4 M3 名册成员（`thread_members`）

状态：`absent`（无行）→ `active` → `removed` → `active`（复活）

| 事件 | 从 | 到 | 守卫 |
|---|---|---|---|
| `summon` | absent | active | active 数 < `ROSTER_MAX`；agent 存在且可见 |
| `summon` | removed | active | 同上（同行复活，刷新 `updated_at`） |
| `summon` | active | active | **幂等**：不报错，返回 200 + `already=true` |
| `remove` | active | removed | 若该成员有 `speaking` 的发言，等本轮 closed 再生效（见 M6） |
| `remove` | removed | removed | 幂等 204 |

**不变式**：`UNIQUE(thread_id, agent_id)` 保证一行一生；`ROSTER_MAX` 计数只算 `active`；复活必须走 UPDATE 不能 INSERT（否则撞唯一键）。
**并发**：两个管理员同时召唤到上限 → 以唯一约束 + `COUNT` 在同一事务内判定，超限者返回 `ROSTER_FULL`。

#### 4.8.5 M4 房间模式

状态：`dispatch`（唯一模式）

| 事件 | 从 | 到 | 守卫 |
|---|---|---|---|

**不变式**：模式切换不改变已完成轮次；`dispatch` 是默认值，名册为空时行为与现状完全等价（保证 R4 回归）。

#### 4.8.6 M5/M6 结论卡与执行记录

团队回答的默认形态是**一条结论**,不是 N 条发言。小白要的是「这件事怎么办」,
不是「五个人轮流说了一遍」。

- 主理人接单:拆解任务、决定调用谁、能并行就并行。
- 成员产出写进**执行记录**,不进入主对话流。
- 主理人输出**一条结论消息**:`结论 / 依据(谁给的) / 分歧 / 下一步`。
- 用户默认只读这一条,需要过程时展开「N 位专家的执行记录」。
- `roundtable`(旁听)是显式开关,逐条显示成员消息,默认关闭。

分歧不隐藏:结论里的「分歧」段列出未达成一致的点与各自理由。隐藏分歧比依次发言更糟。

轮次状态:`open` → `closed` → `summarized` ｜ `open` → `aborted`
发言状态(`speakers_json[]`):`pending` → `speaking` → `done` ｜ `pending` → `skipped` ｜ `speaking` → `late`

| 事件 | 对象 | 从 | 到 | 守卫 |
|---|---|---|---|---|
| `open_round` | M5 | 无 | open | 该 thread 无 open 轮次 |
| `speaker_start` | M6 | pending | speaking | 成员在 active 名册且不忙 |
| `speaker_done` | M6 | speaking | done | 产出已写执行记录 |
| `speaker_skip` | M6 | pending | skipped | 空转守卫命中或成员忙 |
| `speaker_late` | M6 | speaking | late | 本轮 closed 后才返回 |
| `close_round` | M5 | open | closed | 无 pending;仍在 speaking 的转 late |
| `attach_summary` | M5 | closed | summarized | 主理人结论消息已写进 `thread_messages` |
| `abort_round` | M5 | open | aborted | 用户中断或会话删除 |

**不变式**：
1. 同会话同时最多一个 `open`（DB 部分唯一索引 `WHERE status='open'`）。
2. `speakers_json` 的顺序在一轮内不可变。
3. `done` / `skipped` / `late` 都是终态。
4. **`verdict` 模式下 `closed` 的轮次必须有结论消息**；缺结论的轮次在 UI 上算未完成，不能当作成功。
5. 中途撤下的成员只允许走 `late`，不允许再 `speaker_start`。

**当前形态**：一次会诊调用。主理人拿到成员名单与职责，一次生成四段结论（`build_verdict_prompt`）。

跑起来之后，这条不变式靠 `teams/verdict.py` 的 `VerdictBook` 维持：

| 环节 | 行为 |
|---|---|
| 派活 | 主理人每派一位成员，`note_dispatch` 把成员加进本轮（同一成员重复派活只算一次） |
| 收答案 | 成员回复先按原路进房间（成员自己的气泡保留），`note_answer` 只记录；**不再**逐位触发主理人复述 |
| 触发结论 | 所有被派活的成员都答完，且房间静默 `QUIET_SECONDS = 6s`；主理人若还在跑（可能要派下一位），先等它空闲，等到新派活就放弃本次结论 |
| 任务文本 | 用房间里用户的原问题，不用主理人给第一位成员改写的子任务——结论要回答用户问的那件事 |
| 缺人 | 成员失败时把失败原因带进「依据」，并要求主理人仍用已有信息回答，只有全员无产出才允许说「无法形成结论」 |
| 出结论 | `build_prompt` 一次性交给主理人：四段结构 + 每位成员原文，落成一条 `team_wrapup` 消息 |
| 失效 | 15 分钟内没答完的轮次直接作废，不拿半队答案凑结论 |

`roundtable`（旁听）不走这条路：成员逐条说话，不生成结论。

前端按结构而不是按标记认结论卡：`team_wrapup` 消息若能解析出「结论 / 依据 / 分歧 / 下一步」至少两段（含结论），渲染成卡片（`TeamVerdictCard`）；解析不出就照常当正文。普通 wrap-up 里顺口提一句"结论"不会被误判成卡片。

#### 4.8.7 M7 成本知情

设备态：`unseen` → `acknowledged`（localStorage，按 `userId:teamType` 键）
服务端：`team_ack_at` 只记录首次确认时间，**不参与展示判断**（否则换设备会重复弹或漏弹）。

- 弹窗触发条件：`teamType === 'team' && deviceState === 'unseen'`。
- 确认与取消都写 `acknowledged`（不反复骚扰）；服务端只在确认时写 `team_ack_at`。

#### 4.8.8 M8 导入作业

状态：`scan` → `convert` → `write` → `done` ｜ `partial` ｜ `failed`

- 幂等键：专家 `slug`。重复执行覆盖同 slug 目录，不产生重复包。
- `partial`：单条转换失败不中断整批，最后输出 `{ok: n, failed: [{slug, reason}]}`。
- **不写运行时表**，不要求服务重启；导入后由现有 `catalog.discover` 自动发现。

#### 4.8.9 与既有状态机的关系

`chatStore.ts` 里已有 turn 生命周期（`turnSplit` / `reconcileTurnActive` / `streamError` 等一堆测试）。**本功能不碰它**：轮次是"一个用户消息触发多次 assistant turn"的上层概念，通过 `round_id` 关联消息即可，不改 turn 语义。



### 4.8 用这两个仓库优化其他交互细节

| # | 细节 | 资源 | 落地做法 |
|---|---|---|---|
| ① | 专家库冷启动（当前只有 11 个内置专家） | 328 位角色定义 | 写一次性导入器 `scripts/import_agency_agents.py`（**不参与运行时**），输出到 `src/octop/infra/agents/experts/library/<slug>/`（`manifest.json` + `SOUL.md` + `IDENTITY.md`）。映射见 §5.5。**分两批**：首批 60 位（22 部门各 2–3 位代表 + 8 个模板团全员），其余按使用数据补——一次进 328 位会让选择器从"可选"变成"要挑" |
| ② | 专家中心分类 tab（现在只有 market 一个平面列表） | `divisions.json` + CATALOG 的 22 个中文部名 + emoji | tab 直接用「工程 / 设计 / 营销 / 产品 / 项目管理 …」，每个 tab 带 emoji 与部门色；不自己发明分类 |
| ③ | 专家卡片副标题（现在用 description，太长） | frontmatter `vibe` | 卡片主标题 = `name`，副标题 = `vibe`（一句话人格），description 进详情页。小白判断"要不要他"看的是 vibe |
| ④ | 推荐提示词（v2.0 REQ-104） | 每个角色的 `## 🎯 Core Mission` 前 3 条 | 导入时自动生成 3 个 `quick_prompts`，不用人工写；团队模板的"第一句话"取自 `examples/workflow-*.md` 的 Step 1 |
| ⑤ | 成员召唤时的 system 注入 / 成员间交接 | `coordination/agent-activation-prompts.md`、`handoff-templates.md` | 召唤成员时把激活提示词拼进 system；群聊里成员交接用统一卡片格式（`[交接] 从 → 给 / 工件 / 验收标准`） |
| ⑥ | 专家头像兜底（icon_name 缺失时是灰方块） | frontmatter `emoji` | 渲染优先级：`icon_url` > `icon_name` > `emoji` > 部门首字 |
| ⑦ | 团队"下一步做什么"（建完团用户会愣住） | `examples/workflow-*.md` 的分步脚本 | 团建好后，输入框预填 Step 1 的指令（走 v2.0 的推荐提示词机制，团队级） |

**不做**：`evals/`（专家能力自测）、`integrations/`（20 种工具的转换产物）、`strategy/` 全文入库。前两个与本功能无关，第三个只取 §10 的矩阵与 playbooks 的成员表。

---

### 4.9 跨项目可复用不变式（v3.0 新增，全部带出处）

这些是别人已经踩过坑后写进代码的硬约束，直接借，别重新发明。

| # | 不变式 | 出处 | 本功能落点 |
|---|---|---|---|
| 1 | 房间成员 **2–6 人**、轮次 ≤3、单轮消息 ≤10 | `repos/hermes-agent/gateway/hosted_room_discussion.py:27-30` | L1 团队上限 5；`exec-team` 6 人是唯一例外，与上游 6 人上限一致 |
| 2 | 成员状态机 `idle|executing|waiting|parked|done|failed|unfinished` | `hosted_room_discussion.py:277-295`、ZCode `dynamic-workflow-run-roster.port.ts:55-64` | 我们的 `pending/speaking/done/skipped/late` 是其子集；**不要再造新词** |
| 3 | 主理人路由：未点名消息先给 Lead；**Lead 选出的人不在名单内 → 只唤醒 Lead 自己，绝不广播** | `hosted_room_lead.py:1-16` | M5/M6 守卫：`speaker_start` 前校验成员在本轮 active 名单，否则退化为只叫主理人 |
| 4 | 房间上限 12、模式 `everyone`/`admin`、发言顺序「admin 先」 | `repos/DS-Bot/ds-bot/src/host/constants.js:56,59`、`groups.js:1-15` | `ROSTER_MAX=10` 有依据；`dispatch`≈`admin`、`discussion`≈`everyone` 指参与范围，呈现仍是一张结论卡 |
| 5 | 交接面板的 `N of M` 计数与列表行**同源计算** | `repos/OpenBot/app/src/lib/agents/handoff-roster.ts:44-50` | footer「已选 N 位」必须由同一 `selected[]` 派生，不许另存计数 |
| 6 | 三种「停」分开表述：`Settled — nobody had more to say` / `Reached the round limit` / 消息上限 | `group-chat-locales.ts` 的 `cycleSettled/cycleBounded/cycleMessageCap` | 轮次收尾文案三条：`本轮讨论收敛` / `已达轮次上限` / `本轮消息已达上限`，不复用「已结束」 |
| 7 | 截断要说明并给替代：`[Reply truncated. Ask the Bot to share the full result as a file.]` | `hosted_room_discussion.py:33` | 群聊长回复截断时提示「已截断，可让该成员把完整结果写成文件」 |
| 8 | 空态分三层：没有 / 搜不到 / 还没建 | `group-chat-locales.ts:67-69` | §4.4 选择器状态：`empty` / `noResult` / `noExpertsYet` 三套文案，不合并 |
| 9 | 名单不可变要一句话说清：`Members are set when the group is created.` | `canonical-group-locales.ts` 的 `membersFixed` | 专家团会话中成员固定时，名册条右侧标注「成员在召唤时确定，可在会话内撤下」 |
| 10 | 选人失败要让用户知道后果：`Couldn't choose who answers, so everyone will` | `canonical-group-locales.ts` 的 `routedFallback` | L1 组队降级到「部门推荐」时，草稿卡首行写明「没完全听懂，按 {部门} 给了初稿，可换人」 |

**对 §4.6.1 模板的修正依据**：L0 的 8 个模板成员不再是"拍脑袋配"，而是按 `playbooks/phase-0..6.md` 的实名成员表与 `nexus-strategy.md` §10.2 的 12 组交接对来配。例如 `mvp-launch` 的成员直接取自 `workflow-startup-mvp.md:9-19`（Sprint 排序师 → UX 研究员 → 后端架构师 → 前端开发者 + 快速原型师 → 中点现实检验 → 增长黑客 → 终检），主理人取 `project-management` 系。

---

## 5. 数据与接口（在 v1.0 基础上修订）

### 5.1 表结构（迁移从 029 起，SQLite/PG 成对）

**`029_thread_members.sql` / `.pg.sql`** —— 会话名册（原 `thread_roster`，改名避冲突）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | INTEGER PK | 自增 | |
| member_id | TEXT | UNIQUE NOT NULL | 公开 ULID |
| thread_id | TEXT | NOT NULL | 会话 id |
| agent_id | TEXT | NOT NULL | 专家 id（`kind=team` 时是团队 id） |
| role | TEXT | NOT NULL DEFAULT 'member' | `member` / `leader`（团队主理人） |
| status | TEXT | NOT NULL DEFAULT 'active' | `active` / `removed` |
| source | TEXT | NOT NULL | `user` / `host` / `expert` |
| **pinned_at** | INTEGER | NULL | **新增**：置顶时间（对应 WorkBuddy 的 pin/unpin） |
| **last_seen_seq** | INTEGER | NOT NULL DEFAULT 0 | **新增**：增量投递水位（替代 v1.0 只存"上次看过"的模糊表述） |
| added_by | TEXT | NULL | 操作者 user_id |
| created_at / updated_at | INTEGER | NOT NULL | `now_ts()` |

- 唯一：`UNIQUE(thread_id, agent_id)`（一行一生，撤下→removed，再召唤→同行复活）
- 索引：`idx_thread_members_thread(thread_id, status)`、`idx_thread_members_pin(thread_id, pinned_at)`

**`030_expert_draft.sql` / `.pg.sql`** —— 生成草稿（字段在 v1.0 基础上补 2 个）

`spec_json` 追加：**`default_init_prompt`**（推荐提示词）、**`icon`/`color`**（v1.0 已有 icon，补齐 color）。其余不变。

**`031_thread_room_state.sql`** —— 房间模式（新增，替代 v1.0 把 mode 塞进 config_json 的做法）

| 字段 | 类型 | 说明 |
|---|---|---|
| thread_id | TEXT PK | |
| mode | TEXT NOT NULL DEFAULT 'dispatch' | 只有 `dispatch`：主理人派工，结论覆盖被派工的成员 |
| team_ack_at | INTEGER NULL | 专家团成本知情确认时间（服务端留痕，前端另有本地记忆） |
| updated_at | INTEGER NOT NULL | |

**`032_room_round.sql`** —— 群聊轮次（**修正 v1.0/v2.0 的错误前提**）

> **事实核对（2026-11-16）**：`thread_messages` 的实际结构是
> `(id, thread_id, seq, message_id, role, message_json, created_at)`（`010_thread_message_projection.sql:7-17`），
> **没有 metadata 列**。所以"轮次状态落 thread_messages 元数据"这条方案不成立——
> 要么塞进 `message_json`（不可查询、改消息即丢），要么独立建表。

采用独立建表。轮次是有独立生命周期的领域对象（`planned → speaking → closed`），塞进消息 JSON 会让"当前谁在答""这轮有几个人还没说"这类查询变成全表反序列化。

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| round_id | TEXT | UNIQUE NOT NULL，ULID |
| thread_id | TEXT | NOT NULL |
| mode | TEXT | NOT NULL：`dispatch` |
| trigger_message_id | TEXT | NOT NULL：引发本轮的用户消息 |
| speakers_json | TEXT | NOT NULL：`[{agent_id, order, status}]`，status ∈ `pending/speaking/done/skipped/late` |
| presentation | TEXT | NOT NULL DEFAULT 'verdict'：`verdict`（一条结论）/ `roundtable`（旁听，逐条） |
| status | TEXT | NOT NULL DEFAULT 'open'：`open` / `closed` / `summarized` / `aborted` |
| summary_message_id | TEXT | NULL：主理人的结论消息；缺它就是未完成 |
| opened_at / closed_at | INTEGER | |

- 唯一：`UNIQUE(thread_id, round_id)`；索引 `idx_room_round_open(thread_id, status)`。
- **单开轮次不变式**：同一 `thread_id` 同时最多一个 `status='open'` 的轮次（服务层加锁，DB 层用部分唯一索引兜底）。

### 5.2 API（路由文件 `threads_members.py`，替换 v1.0 的 `threads_roster.py`）

| 方法/路径 | 说明 |
|---|---|
| `GET /api/threads/{id}/members` | 名册（含 `pinned_at`、`role`、`status`） |
| `POST /api/threads/{id}/members` | 召唤单个：`{agent_id, source?}`；幂等（已 active 返回 200） |
| `POST /api/threads/{id}/members:batch` | **新增**：批量召唤 `{agent_ids[]}` → `{added[], skipped[], failed[{id,code}]}`（对应多选确认流） |
| `PATCH /api/threads/{id}/members/{agent_id}` | **新增**：`{pinned?: boolean}` 置顶/取消置顶 |
| `DELETE /api/threads/{id}/members/{agent_id}` | 撤下（软删） |
| `GET/PUT /api/threads/{id}/room-state` | 房间模式读写（含专家团知情留痕） |
| `POST /api/experts/drafts` / `…/confirm` / `DELETE` | 同 v1.0 |

WS 事件：`members.updated`、`member.pin.updated`、`room.state.updated`、`expert_draft.updated`、`room.round`。

### 5.3 推荐提示词的下发

`GET /api/agents` 返回项新增可选 `default_init_prompt`（来源：`manifest.json` 的 `default_init_prompt` 字段，缺省 null）。前端只在 S3 空输入框场景使用，不写入消息历史。

---

### 5.4 团队模板与团队草稿（v2.1 新增）

**模板不做成表**：8 个模板是**代码内常量**（`src/octop/infra/agents/teams/templates.py`），因为它们是产品定义、不随用户变化，进库反而要写迁移和权限。结构：

```python
@dataclass(frozen=True)
class TeamTemplate:
    id: str                     # mvp-launch
    label: dict[str, str]       # {zh, en}
    scene: str                  # 一句话适用场景
    leader_slug: str            # 主理人专家 slug
    member_slugs: tuple[str, ...]
    handoffs: tuple[tuple[str, str, str], ...]  # (from, to, 工件)
    cost_tier: int              # 1..3，映射到"约 N 轮"
    source: str                 # 出处，如 "examples/workflow-startup-mvp.md"
```

**团队草稿**：扩展现有 `030_expert_draft` 表，加一列即可，不新建表：

| 字段 | 变更 | 说明 |
|---|---|---|
| `kind` | **新增** `TEXT NOT NULL DEFAULT 'expert'` | `expert` / `team` |
| `spec_json` | team 时结构不同 | `{name, leader_slug, member_slugs[], handoffs[], reason, cost_tier, template_id?}` |
| 其余 | 不变 | `status/agent_id/error_text` 语义复用 |

- team 草稿 confirm 时：走 team 创建分支（`teams.py` 现有 create + roster 写入），成功后回填 `agent_id`（团队 id）。
- `template_id` 非空表示来自 L0；为空表示 L1 现场组队（便于后续统计"哪个模板真被用"）。

### 5.5 导入映射（agency md → Octop 专家包）

| Octop 字段 | 来源 | 转换规则 |
|---|---|---|
| `id` | 文件名 | 去部门前缀：`engineering-software-architect` → `software-architect`；冲突加部门后缀 |
| `label.zh` | frontmatter `name` | 直接取（zh 版已是中文名） |
| `label.en` | 英文仓同名文件 `name` | 找不到则回填中文 |
| `description.zh` | frontmatter `description` | 直接取 |
| `welcome_message.zh` | frontmatter `vibe` | 直接取；缺失则用 description 首句 |
| `icon_name` | 部门 | 部门 → octop icon 映射表（如 工程→`code`、设计→`pen-tool`、营销→`megaphone`）；`emoji` 存 `icon_emoji` 作兜底 |
| `color` | frontmatter `color`（颜色名）或部门色 | 颜色名 → hex 表（`cyan→#06b6d4`…）；缺失用 `divisions.json` 部门 hex |
| `scene` | 部门 | 直接映射到 octop 现有 scene 枚举（`tech/business/…`） |
| `prompt_files` | 正文 | 固定 `[SOUL.md, IDENTITY.md]`；`## 🧠 Identity & Memory` → IDENTITY.md，`## 🎯 Core Mission` 及之后 → SOUL.md |
| `quick_prompts` | `## 🎯 Core Mission` 前 3 条子标题 | 标题 → `title`，子条 → `prompt`；`description` 取子条原文前 40 字 |

**导入器约束**：只读源仓库、只写 `library/`；输出可重复执行（同 id 覆盖）；每条转换写一行日志；**不修改 agency 仓库任何文件**。

---

### 5.6 权限矩阵（v2.1 补充）

| 动作 | 会话属主 | 管理员 | 普通成员 | 说明 |
|---|---|---|---|---|
| 召唤单个专家 | ✅ | ✅ | ⚠️ 仅限非私有专家 | 复用 `_user_may_use_member`（`service.py:71`） |
| 批量召唤 | ✅ | ✅ | ⚠️ 同上，逐个校验，部分失败列名单 | |
| 撤下专家 | ✅ | ✅ | ❌ | 与"只有属主能改房间"一致 |
| 置顶 / 取消置顶 | ✅ | ✅ | ❌ | 置顶是共享视图 |
| 切换房间模式 | ✅ | ✅ | ❌ | |
| 生成专家 / 建团 | ✅ | ✅ | ✅（受配额） | 生成的是自己的专家 |
| 确认 / 作废草稿 | ✅ | ✅ | ✅（仅自己创建的） | 按 `created_by` 判定 |

**越权一律 403 + `PERMISSION_DENIED`**，不返回"该资源存在但无权"以外的信息（不泄露专家是否存在）。

### 5.7 灰度、可观测与回滚（v2.1 补充）

**灰度开关**（沿用现有 `tool_catalog` 的按 agent 灰度思路，新增 3 个服务端 flag）：

| Flag | 默认 | 作用 | 关闭时的行为 |
|---|---|---|---|
| `expert_summon_enabled` | off | 召唤 / 名册 / chip 全部 UI 入口 | 与升级前完全一致（`/experts` 三 tab 不变，输入框无专家项） |
| `expert_team_templates_enabled` | off | L0 模板卡 + L1 组队 | 专家团 tab 仍是原来的手动建团 |
| `expert_create_tool_enabled` | off | `create_expert` 工具注入 | 专家不能生成专家 |

**三条硬要求**：
1. 三个 flag 全 off 时，`git diff` 允许新增文件，但**不允许改变任何现有行为**（§7 TEST-117 断言）。
2. flag 读取走服务端配置，前端通过 `GET /api/features` 拿，**不在前端硬编码**。
3. 回滚 = 关 flag，**不依赖回滚数据库**（新表保留，空表等价于未启用）。

**埋点（先只埋这 6 个，避免过度设计）**：

| 事件 | 关键字段 | 用来回答 |
|---|---|---|
| `expert.summon` | `source`(inline/dialog/rail/template/ai)、`agent_id`、`latency_ms`、`ok` | 用户从哪进？哪条路失效？ |
| `team.compose` | `intent_id`、`kind`(intent/division/none)、`size`、`accepted` | **意图命中率**与接受率——决定要不要补意图 |
| `team.compose_edit` | `intent_id`、`swapped_role` | 用户最常换掉哪个角色 → 该角色配错了 |
| `round.tick` | `mode`、`speakers`、`done`、`skipped`、`late`、`aborted` | 空转、迟到、轮次夭折的比例 |
| `member.remove` | `during_round`(bool) | 撤下与发言的冲突频率 |
| `draft.outcome` | `kind`(expert/team)、`status`(created/failed/void)、`error_code` | 生成链路成功率 |

**看板阈值（先定，避免上线后拍脑袋）**：
- `team.compose` 的 `kind=none` 比例 > 20% → 意图表不够，补意图。
- `compose.accepted` < 60% → 组队质量差，看 `compose_edit` 找高频被换角色。
- `round.tick.aborted` > 15% → 空转守卫或 busy 判定有问题。



### 5.8 专家库检索与在线创建（v3.1）

导入成包只解决"有 300 多位角色"，不解决"我怎么找到合适的那一位"。整库包进 `library/` 会让启动扫描 300 个目录、每个都要一份 workspace，成本与收益不成比例。做法是**只索引、不安装**：

**`033_expert_library.sql` / `.pg.sql`** —— 一位角色一行

| 字段 | 类型 | 说明 |
|---|---|---|
| `entry_id` | TEXT PK | `部门/slug`，如 `engineering/engineering-frontend-developer` |
| `department_key` / `department_zh` / `department_en` | TEXT | 部门三件套，用于筛选与展示 |
| `label_zh` / `label_en` / `summary_zh` / `summary_en` | TEXT | 列表卡与详情用；upstream 只有中文时 `en` 回填中文 |
| `search_text` | TEXT | 预拼的小写检索串（名称 + 简介 + 部门 + slug），避免每次查询拼字符串 |
| `body` | TEXT | 人格正文；建专家时按五段拆分：身份/使命/规则/风格进 `SOUL.md`，工作流程与成功指标进 `AGENTS.md`，技术交付物与代码示例进工作区技能 `skills/deliverables/SKILL.md`（有名称与描述，按需加载） |
| `emoji` | TEXT | 列表头像兜底 |
| `updated_at` | INTEGER | |

- 索引 `idx_expert_library_department(department_key)`；共 317 位、24 个部门。
- **数据来源**：`scripts/build_expert_library.py` 从 `agency-agents-zh` 生成 `library_index.json`（含 digest）。服务启动时 `seed_library` 比对 digest，变了才整批 upsert，没变只读一个 key。
- **排序在 Python 里做**：全表几百行，`LIKE` 无法给中文排序；评分梯队固定为「完全等于 label/slug -> label 包含 -> 简介包含 -> 部门命中 -> 字符全含」，每个 token 都得命中，命中不到就是空页 + 真实总数（页面显示"0 of 317"而不是"没结果"）。
- `examples/` 不索引：那里是工作流说明，不是角色。

**API**

| 方法/路径 | 说明 |
|---|---|
| `GET /api/experts/library?q=&department=&limit=&offset=` | 分页检索，`limit` 上限 100 |
| `GET /api/experts/library/departments` | 部门 + 计数，用于筛选器 |
| `GET /api/experts/library/{entry_id:path}` | 详情，形状对齐内置专家（`file_contents` / `welcome_message` / `quick_prompts`），创建抽屉直接复用 |
| `POST /api/agents/from-library/{entry_id:path}` | 建专家：写 `SOUL.md` + `AGENTS.md` + 技能 `skills/deliverables/SKILL.md` + `IDENTITY.md`；`template_name` 记为 `library:<entry_id>`，列表能标"已创建"。代码示例不入每轮记忆，避免全量注入 |

**`034_user_team_template.sql`** —— 我的模板（用户自己的编队）

| 字段 | 类型 | 说明 |
|---|---|---|
| `template_id` | TEXT PK | `utpl_<ulid>` |
| `user_id` | INTEGER | 归属 |
| `name` | TEXT | 同名即覆盖（同一个人不会需要两个同名团） |
| `reason` | TEXT | 一句话适用场景 |
| `roles_json` | TEXT | 有序角色数组，`handoff_to` 一起存 |
| `created_at` / `updated_at` | INTEGER | 列表按更新时间倒序 |

- 上限 30 个/人；最少 2 位、最多 6 位；保存时逐个 slug 校验存在于 catalog（否则等到召唤才炸）。
- 内置模板仍是代码常量：它们随产品发版，不该混进用户数据。

**组队延迟**：`POST /api/teams/compose/stream`（SSE）先推规则草稿（毫秒级），模型结果到了再推 `refined`。前端在用户没动过草稿时才替换，动过就保留用户的手改；同一 (agent, 文案) 的模型结果缓存 10 分钟。

**专家锻造台（`expert-forge` 连接器）**：网关适配器，三个工具 `search_experts` / `get_expert` / `create_expert`，让任何专家在对话里检索角色库并直接为用户建专家。凭据留空即可——适配器从本机 `secrets` 表铸一个短期 token 走 loopback HTTP，跟用户在界面上点一遍走的是同一套鉴权。安装时勾上「默认开启」（`default_open`）就对所有专家生效，不需要逐个挂载。见 `docs/connectors.md`。

**列表状态**：`agents.template_name` 记 `library:<entry_id>`，专家库据此把已建的标成「已创建 · 打开」（点进去是那个专家，不会建出第二个）。

---

## 6. 任务拆解（修订版）
| Task | 名称 | 内容 | 依赖 | 验证要点（内部用，不是汇报触发点） |
|---|---|---|---|---|
| **T-000** | **护栏先行** | ①`scripts/smoke_chat.py`（WS 发一条消息，120s 内收到助手回复与 turn 结束帧）；②`tests/unit/agents/test_harness_bridge_arity.py`（`inspect.signature` 校验补丁适配器只转发已声明参数）；③`tests/unit/agents/test_skill_dir_parity.py`（同一 spec，`package_skill_dirs` 与 `configured_skill_dirs` 结论一致；`virtual_mode` 不挂宿主目录） | — | 三条命令真实跑通并留输出；此后每次改动前后都跑 |
| T-001 | 前置核实 | ①确认 `data\portable\packages\octop_harness` 副本与运行时依赖是否同一份；②确认 `SearchablePickerPanel` / plus menu 挂载点；③确认 `chatStore.ts` 的 turn 语义边界（轮次不得侵入）。`thread_messages` 无 metadata 列已核实（见 §5.1），无需再查 | T-000 | 一页核实记录，含 3 个结论 + 代码位置 |
| T-002 | DB 迁移 | 029/030/031 成对迁移 + `migrate.py` 幂等 + 版本断言 bump | 001 | `uv run pytest tests/unit/db` 过 |
| T-003 | 会话名册服务 | `ThreadMemberService`：增删查、幂等复活、置顶、批量、`peer_allowlist_for()` | 002 | unit 过 |
| T-004 | 房间模式服务 | `RoomStateService` + 专家团知情留痕 | 002 | unit 过 |
| T-005 | 结论卡轮次 | `rounds.py`：主理人接单、成员执行、`close` 后必须 `attach_summary`；空转守卫；busy 判定 | — | unit 过（含缺结论、空转、忙人） |
| T-006 | 专家生成服务 | `experts/forge.py`：draft→create、配额、回滚、审计；`default_init_prompt` 落库 | 002 | unit 过 |
| T-007 | 召唤工具 | `summon_expert` / `create_expert` 工具注入（默认关闭 + 审批） | 006 | 测试 agent 可调通 |
| T-008 | REST + 错误码 | §5.2 全部端点；9 个错误码四处同步 | 003,004,006 | api 测试过 |
| T-009 | 输入框 chip（S2/S3） | `SummonedExpertChip`：召唤中/成功/失败三态、不闪空、`×` 撤下、推荐提示词填充与确认 | 008 | vitest + 手测 |
| T-010 | 选择器升级（V1/V2） | `ExpertPickerPopover` 加置顶与分类；新增 `ExpertSummonDialog`（多选网格 + 已选 N + 确认） | 008 | vitest + 手测 |
| T-010b | 组团方式交给用户 | 组团对话框加「意图配对 / 智能组队」切换：默认关键词表（毫秒级），用户切到智能组队才搜 300+ 位专家库并让模型挑人（`smart_composer.py`） | 008 | vitest + 手测 |
| T-011 | 名册条（V3/S4） | `SessionMemberRail`：横向头像条 + 翻页 + 团队组 chip + hover 成员 | 008 | vitest + 手测 |
| T-012 | 专家团知情与切换守卫 | 成本确认弹窗（一次记忆）+ 团队↔单专家切换开新对话 | 011 | 手测（含"不再提示"） |
| T-013 | 执行记录与结论卡 | 成员产出进执行记录（折叠）；主理人一条结论消息；旁听模式显式开启 | 005 | 手测：一轮只多一条主消息 |
| T-014 | 回归与集成 | 生成→召唤→群聊→撤下全链路；旧团队房间/单专家/IM 回归 | 全部 | §7 全绿 |
| **T-015** | **agency 导入器 + 首批入库** | `scripts/import_agency_agents.py`（一次性，按 §5.5 映射）；首批 60 位（22 部门各 2–3 + 8 个模板团全员）写入 `library/` | — | 导入 60 个包；`GET /api/experts` 数量正确；抽样 5 位能在会话中正常人格化 |
| **T-016** | **部门分类与卡片信息层次** | 专家中心/选择器加部门 tab（emoji + 部门色）；卡片副标题改 `vibe`；头像兜底 `emoji` | T-015, T-010 | vitest + 手测（分类切换、空部门、emoji 兜底） |
| **T-017** | **预置编队模板库（L0）** | `teams/templates.py` 8 个常量（§4.6.1）+ 模板卡 UI（成员叠层/成本档/看看成员/召唤这个团） | T-011, T-015 | 8 个模板都能一键建团并进 S4；成员与出处一致 |
| **T-018** | **一句话组队器（L1）** | `teams/composer.py`：部门命中 → 交接补全 → 角色精选 → 主理人与规模；产出团队草稿卡数据 | T-017 | unit：给定 10 条真实需求，输出团规模 3–5 且成员部门分布合理（含"只命中 1 部门时建议单人"用例） |
| **T-019** | **团队草稿卡与建团** | 草稿卡 UI（含"→ 交给谁"、换一个人、成本档）+ `kind=team` 落库 + confirm 走 team 创建分支 | T-018, T-008 | 手测：一句话→草稿→换人→确认→进 S4 全链路 |
| **T-020** | **状态机模块 + 灰度 + 埋点** | `teams/fsm.py` 8 个转移表 + `assert_transition`；`/api/features` 三个 flag；§5.7 的 6 个埋点 | T-003, T-005 | fsm 单测全绿；flag 全关时回归 diff 为空 |

依赖图：`001 → 002 → {003,004,006} → 008 → {009,010,011} → 012`；`005 → 013`；`006 → 007`；`015 → 016`；`{011,015} → 017 → 018 → 019`；全部 → `014`。
**可并行的两条线**：后端线（002→003/004/006→007/008）与内容线（015→016→017→018→019）互不阻塞，015 可第一天就开工。

#### 6.1 已存在的能力

- 名册链路：`thread_members`（schema v29）、`ThreadMemberRepo`、`/api/threads/{id}/members` 四个端点、`ChatRosterChips`（召唤 / 置顶 / 撤下）。状态转移由 `tests/unit/db/test_thread_members_fsm.py` 固定。名册同时是运行时输入：`TeamService.peer_allowlist_for()` 把它变成请求级 `team_peers`，并在本轮说明里点名，召唤到的专家才会被真正调用（`tests/unit/agents/test_roster_peers.py`）。
- 角色库：`library/` 收录 12 位策展角色，`scripts/import_agency_agents.py` 可重跑。
- 编队模板：`infra/agents/teams/templates.py` 八个常量，`GET /api/teams/templates` 返回它们。

## 7. 测试计划（在 v1.0 的 16 条上补交互用例）

保留 v1.0 TEST-001…016，新增：

| 测试 | 目的 | 步骤 | 预期 |
|---|---|---|---|
| TEST-101 | 多选召唤 | 选择器勾 3 位 → 确认 | footer 显示「已选 3 位」；确认后 3 个 chip 依次就地替换（不闪空） |
| TEST-102 | 未选置灰 | 打开选择器不选 | 确认按钮 disabled，无报错 |
| TEST-103 | 部分成功 | 3 位中 1 位已下架 | 提示「已召唤 2 位；以下失败：X」，且可只重试 X |
| TEST-104 | 推荐提示词不覆盖 | 输入框已有文字时召唤带推荐词的专家 | 弹确认；选「保留我的」后输入框内容不变 |
| TEST-105 | 推荐提示词自动填 | 输入框为空时召唤 | 提示词以占位样式填入，用户输入首字后视为用户内容 |
| TEST-106 | 专家团成本知情 | 首次召唤专家团 | 弹窗一次；勾选"不再提示"后第二次不弹；文案无"积分"字样 |
| TEST-107 | 团队切换守卫 | 专家团会话中改选单专家 | 弹"需开启新对话"，选"留在此对话"后原状态不变 |
| TEST-108 | 撤下幂等 | 对已撤下专家再撤 | 204/幂等，不报 500 |
| TEST-109 | 置顶排序 | 置顶 A 后重进会话 | A 在列表首位，`pinned_at` 持久 |
| TEST-110 | 名册上限 | 已 10 位再召唤 | `ROSTER_FULL` 文案含上限数字与操作建议 |
| TEST-111 | 模板一键建团 | 点「从 0 到 MVP 上线」→ 召唤 | 建出 6 人团、主理人为高级项目经理、直接进 S4，无建团表单 |
| TEST-112 | 模板成员可解释 | 模板卡「看看成员」 | 每位成员有一行"负责什么 → 交给谁"，与模板常量一致 |
| TEST-113 | 一句话组队（正常） | 输入"做个能上线的 SaaS 落地页" | 出草稿卡：3–5 位、含主理人、每行有交接目标、有成本档 |
| TEST-114 | 一句话组队（单部门） | 输入"帮我改这段文案" | 提示"一位专家就够了"，不强行建团 |
| TEST-115 | 草稿换人 | 草稿卡点某行「换一个人」 | 只换该行，其余不变；新候选来自同部门 |
| TEST-116 | 导入包可用性 | 取 5 个导入的专家包 | `manifest.json` 字段齐全；会话中人格/交付物符合原角色定义；`vibe` 出现在卡片副标题 |
| **TEST-117** | **flag 全关零行为变化** | 三个 flag 全 off | 走一遍现有主流程（单专家对话 / 旧团队房间 / `/experts` 三 tab） | 与升级前 diff 为空；新入口不出现 |
| **TEST-118** | **状态机表全覆盖** | 读 `fsm.py` | 对 8 个状态机枚举 `(state × event)` 全组合 | 每个组合都有"转移"或"显式拒绝"，无 `KeyError`/静默通过 |
| **TEST-119** | **并发不变式** | 两个管理员并发 | 并发召唤到上限；同会话并发开两轮 | 只一个成功；超限返回 `ROSTER_FULL`；无两个 open 轮次 |
| **TEST-120** | **文案与键位** | 全量 i18n | 扫描新增键 | 中英齐全；`zh` 文案无"积分"；无硬编码中文落在组件里 |

---

## 8. 风险与开放问题

| 编号 | 风险/问题 | 影响 | 对策 |
|---|---|---|---|
| R1 | 多专家并发发言炸 token | 成本失控 | 增量视图（`last_seen_seq`）+ 同时在答上限 2 |
| R2 | 空转刷屏 | 体验崩坏 | IDLE_BODY 守卫 + 单轮发言上限（成员数+2） |
| R3 | 专家生成失控 | 实例膨胀 | 配额 + 工具审批双闸 + 审计 |
| R4 | 旧团队房间行为漂移 | 回归失败 | 默认 `dispatch`；名册空 = 现状；TEST-014 |
| R5 | `TeamJobTracker` 重启失忆（`teams/jobs.py` 进程内） | busy 误判 | 未知即不阻塞；迟到发言 @ 提问者兜底 |
| **R6** | **`octop_harness` 是仓库外依赖（`data\portable\packages\`，非 git）** | **就地改会被升级覆盖，且仓库看不到变更** | 只读参考；扩展全部落在 `src/octop/`（`team_dispatch.py` 装饰链、`team_manager` 投影、服务层）。需改 harness 行为时走上游同步，不在本地打补丁 |
| **R7** | **`roster` 命名冲突** | 代码语义混淆 | 统一 `thread_members` / `ThreadMemberService` |
| **R8** | 术语改动波及既有 i18n（`chat.teamBadge` 等） | 回归 | **只加不改**：新增 `chat.summon*` 键，旧键保留 |
| **R9** | 照搬 WorkBuddy 的"积分"文案 | 与现实不符 | 成本文案必须用 token/耗时/审批（§4.3） |
| **R10** | 选择器多选与现有 `SearchablePickerPanel` 单点交互冲突 | 组件分叉 | 保留 V1 单点（内联），V2 新建 `ExpertSummonDialog`，不改造共用组件 |
| **R11** | **导入 agency 内容涉及许可证合规** | 法律风险 | 两个仓库均 MIT（zh 为双版权：`Michael Sitarzewski` + `jnMetaCode`）。导入时在 `library/` 同级放 `THIRD_PARTY_NOTICES.md` 保留原始 LICENSE 与版权行；`manifest.json` 加 `source_repo` / `source_path` / `license` 三字段便于追溯 |
| **R12** | 328 位全量入库会让选择器过载 | 体验倒退 | 首批 60 位（§4.8-①）；其余按使用数据补；选择器默认只显示"我的专家 + 最近召唤 + 当前模板相关"，全量走专家中心 |
| **R13** | 一句话组队误判（把简单需求配成大团） | 成本浪费 | 单部门命中即建议单人（TEST-114）；草稿卡必须展示成本档；用户可「换一个人」降到 1 人 |
| **R14** | 部门映射表需要人工维护（22 部门 × icon/scene） | 维护成本 | 映射表进 `templates.py` 常量，导入器读同一份；新增部门时只在常量加一行 |

**待确认（非阻塞）**：A1 名册上限默认 10；A2 每日生成配额 10/用户；A3 讨论模式 host 默认不发言只收口；A4 推荐提示词是否允许用户编辑后保存为专家默认值。

---

## 9. 需求追踪表

| 需求 | 设计章节 | 任务 | 测试 |
|---|---|---|---|
| REQ-001 生成专家 | §4.2 S3、§5.3 | T-006/007/009 | TEST-001/002/104/105 |
| REQ-002 参数完整 | §5.1 `spec_json` | T-006 | TEST-001 |
| REQ-003 安全配额 | §4.5 文案矩阵 | T-006/008 | TEST-003/004/005 |
| REQ-004 多专家上墙 | §3.1（现状 host 转述） | T-013 | TEST-006 |
| REQ-005 调度规则 | §5.2、T-005 | T-005/013 | TEST-007/008/009 |
| REQ-006 会话名册 | §4.2 S3、§5.1 029 | T-002/003/008/009 | TEST-010/011/012/108/110 |
| REQ-011 组团方式由用户选 | §4.4 组团入口 | T-010b | TEST-121/122 |
| REQ-007 名册联动 | §4.4 V3、@ 菜单 | T-010/011 | TEST-013/109 |
| REQ-008 兼容 | §8 R4/R8 | T-014 | TEST-014/016 |
| **REQ-101 入口分层** | §2.1、§4.4 | T-010 | TEST-101/102 |
| **REQ-102 多选确认** | §2.2、§4.4 V2 | T-010 | TEST-101/102/103 |
| **REQ-103 chip 可见可撤** | §2.3、§4.2 S2/S3 | T-009 | TEST-101/108 |
| **REQ-104 推荐提示词** | §2.3、§5.3 | T-006/009 | TEST-104/105 |
| **REQ-105 专家团成本知情** | §2.4、§4.3 | T-012 | TEST-106 |
| **REQ-106 失败文案矩阵** | §2.5、§4.5 | T-008/009 | TEST-103/110 |
| **REQ-107 术语统一** | §4.1 | 全部前端 | 人工走查 |
| **REQ-108 专家团不从零建（模板）** | §4.6.1 | T-017 | TEST-111/112 |
| **REQ-109 专家团不从零建（一句话组队）** | §4.6.2 | T-018/019 | TEST-113/114/115 |
| **REQ-110 专家库可用（冷启动）** | §4.8-①、§5.5 | T-015 | TEST-116 |
| **REQ-111 分类与卡片信息层次** | §4.8-②③⑥ | T-016 | 人工走查 + vitest |
| **REQ-112 团队可解释** | §4.6.2（交接目标）、§4.6.4 | T-018 | TEST-112/113 |

---

## 10. 给执行 Agent 的开工指令

> 你是本项目的开发执行者。分支已就绪：**`local/expert-collab`**（从 `main` 切出，含 `2256f4b2` goal 修复）。本功能是**本地定制**，不与上游同步，直接在此分支开发。
> 1. 读本文档 §0–§9，重点读 §3.3（三处判断修正）、§4.6（专家团不从零建）与 §4.8（资源化优化）。
> 2. **先做 T-001**：核实 harness 副本版本一致性、`thread_messages` 元数据列名、`SearchablePickerPanel` 现有 props、plus menu 挂载点。这四项任一不成立，按代码事实修正文档后继续推进。
> 3. 两条线并行推进：
>    - 后端线 `T-002 → {003,004,006} → 007/008 → {009,010,011} → 012`，`005 → 013`；
>    - 内容线 `T-015 → 016 → 017 → 018 → 019`（T-015 导入器可第一天开工，不依赖后端）。
>    最后 `T-014` 收口。
> 4. 硬约束：
>    - 术语只用 §4.1 的表（召唤 / 撤下 / 会话名册 / 专家团 / 主理人 / 生成专家）。
>    - 文案不许出现"积分"；成本只说 token / 耗时 / 审批。
>    - 新增 i18n 键只加不改，旧键（`chat.teamBadge` 等）保留。
>    - 表名用 `thread_members`，禁止再用 `thread_roster`。
>    - 不绕过 `AgentManager.create`；不新造审批系统；不在前端拼消息流。
>    - **不改 `octop_harness` 任何文件**（仓库外依赖，升级即覆盖）。
>    - **不改 `agency-agents` / `agency-agents-zh` 源仓库**；导入器只读、只写 `library/`。
>    - 导入内容必须留 LICENSE 与双版权声明（§8 R11）。
> 5. 按依赖顺序连续推进，直到任务表清空。里程碑、绿灯、评审都不是停止点；测试在关键检查点与最终回归统一跑。
> 6. 任务表清空时交付：代码清单（文件+摘要）、测试原文、交互走查记录（S1→S4 各一次 + 一条失败路径）。

---
