# Expert collaboration contract

> Rules, not a record. Design: `design.md` in this directory.
> Conflict resolves here. A rule that can become a check deletes this sentence.

## 1. 不可谈判

1. **依赖只读**：`data/portable/packages/**`（含 `octop_harness`）只读，改动落在 `src/octop/` 与 `dashboard/`。
2. **冒烟先行**：碰聊天链路前后各跑一次冒烟门，红着不提交。
3. **空名册等价**：会话没有名册成员时，行为与未接入名册一致。判据是同一组响应快照相同（时间戳与随机 id 除外）。
4. **单写者**：一轮对话一条写入路径。新表只做旁路读取与独立记录，不接管 turn 语义。
5. **一屏验收**：每个可见元素有 ego 截图与实测值，低于 9 分回到实现。
6. **团队默认一条结论**：成员产出进执行记录，主对话只多主理人的一条结论；缺结论的轮次不算完成。
7. **形态跟着证据走**：一处只写一种形态。发现不合适就替换它，不保留「目标 / 现状」两套说法，也不写过渡计划。
8. **不足即修**：做事过程中发现的缺陷（死接口、过时断言、文档与代码不符）属于本次范围，修完再验再报，不留给读者做决定。判据见 `CODING_STANDARDS.md` §10.1。

## 2. 拒绝重复的失败

| 规则 | 检查 |
|---|---|
| 适配第三方签名时只转发它声明的参数 | `tests/unit/gateway/test_hitl_stream_compat.py::test_project_chunk_adapter_supports_both_harness_arities` + 聊天冒烟 |
| 两条技能目录解析路径对同一 spec 给出同一结论，`virtual_mode` 不挂宿主目录 | 重建专家链路时补对等测试 |
| 期望值从源头推导，不写字面量 | `tests/unit/db/schema_version.py`；`tests/unit/db` 全绿 |
| 每个阶段以可运行切片收口：四条命令全绿 + 截图清单 | §3 的四条命令 + §4 的截图 |
| 安装技能先读 install 段，落点 `~/.workbuddy-ai/skills/` | 手册记录出处 |

## 3. 验收命令

```bash
curl -s --noproxy '*' http://127.0.0.1:8089/api/health | grep -q '"ok":true'
uv run python scripts/smoke_chat.py --port 8089 --db <开发库> --prompt "回复 ok" --timeout 120
uv run pytest -n auto -m "not live and not slow"
cd dashboard && npx vitest run
```

聊天走 WebSocket（`api/routers/chat/ws.py`）。脚本从控制面库读 `secrets.jwt` 铸 token，不需要密码。测 8089 开发实例，不要打 8088。

## 4. 一屏验收

| 编号 | 场景 | 判据 |
|---|---|---|
| V1 | 未召唤 | 输入框上方只有「召唤专家」入口，无名册 chip |
| V2 | 召唤中 | 骨架 chip 就地替换为真实 chip，无空窗 |
| V3 | 已召唤 | chip 含头像、名称、置顶、`×`；刷新后仍在；撤下后消失 |
| V4 | 专家团 | 组 chip 显示 `名称 · N 位`，hover 有主理人标记 |
| V5 | 失败 | 文案与错误码对应，可重试项有按钮 |
| V6 | 部分成功 | 列出失败名单 |
| V7 | 空态 | 区分无专家、搜不到、还没建 |
| V8 | 搜索无结果 | 回显关键词并给下一步 |
| V9 | 团队回答 | 主对话只多一条结论，含结论 / 依据 / 分歧 / 下一步；执行记录可展开 |

V1–V9 全部适用：一项一张截图，路径写进提交说明。

## 5. 口径

- 术语：召唤 / 撤下 / 会话名册 / 专家团 / 主理人 / 生成专家。
- 成本只说 token、耗时、审批次数。不出现积分、金额、套餐。
- 表名 `thread_members`；`roster` 只指团队成员。
- 专家包：`manifest.json` 的 `id / label / description / welcome_message / icon_name / color / scene / prompt_files / quick_prompts`。

## 6. Octop 红线

| 红线 | 约束 |
|---|---|
| 单进程无队列 | 轮次调度用进程内 asyncio，不引入 Redis、Celery、独立 worker |
| 默认 SQLite | 迁移成对 `.sql` / `.pg.sql`，不建 extension，不假设 PG |
| 三层存储分离 | 名册、房间、轮次进控制面；不写 memory，不碰知识库文件 |
| 行级所有权 | 召唤校验 `agents.user_id` 或 admin，不建 per-user runtime |
| 成本按 token | 成本档换算成轮次、预计分钟、审批次数 |
| 单活跃写入者 | 同一会话最多一个 open 轮次；撤下发言中的成员等本轮结束 |
