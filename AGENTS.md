# AGENTS.md

Steering for coding agents. Deliberately short: it sits in every context window.

- Judgment rules, read at review: `CODING_STANDARDS.md`
- Subsystem detail (i18n, migrations, timezone, cross-platform tests), read while implementing: `docs/agent-notes/patterns.md`
- UI rules and property tests: `docs/UI-SPEC.md`, `docs/agent-notes/bombadil.md`
- Which tool answers which question, and what already exists to reuse: `docs/agent-notes/tooling.md`

## 1. How to operate

1. **Advance the task.** Do the thing you can determine: choose, move, fix, test, delete. Ask only for irreversible destruction or credentials you do not hold. A proposal that waits for approval is a defect, not caution.
2. **Name the data shape before the logic.** If a change would grow an existing `if/else` chain by one more branch, or add a second boolean that must stay in sync with the first, stop and model the domain instead.
3. **Smallest change that solves the problem.** Delete before adding. No abstraction with one caller, no config knob nobody asked for, no defensive branch for a state the boundary already rejected.
4. **Validate at boundaries.** CLI args, config, HTTP bodies, WebSocket frames and third-party payloads get parsed once, at the edge. Inside, trust the types.
5. **Every mutation must survive a rerun.** Answer: twice in a row? crashed halfway? does a rerun converge? If the answer depends on leftovers, add reconciliation.
6. **Verify the artifact, not the exit code.** Read the response, the trace, the rendered DOM, the row. "It compiles" and "the command returned 0" are not evidence.
7. **Advance in verifiable units.** One unit, one check, then the next. Do not build on a red unit.
8. **Encode repeated lessons as checks.** A rule you have written twice becomes a script, a lint, or a test, and the paragraph gets deleted.
9. **Close what the work exposes.** A dead API, a test against an old contract, a doc line the code contradicts: each is part of the task, not a question for the reader. Fix it, re-verify, and it never reaches the report. Detail: `CODING_STANDARDS.md` §10.1.

## 2. What this is

**Octop** — self-hosted AI assistant platform (multi-user, multi-agent).
One Python wheel: FastAPI backend + React dashboard + Click CLI.
No external queue. No required services beyond an LLM provider.

### Runtime libraries

Octop hosts four libraries. Put the change in the library that owns the behavior. This repo wires users, the control-plane database, HTTP, CLI, dashboard and cron.

| Change | Repository |
|--------|------------|
| Agent loop, tools, skills, backends, middleware; turn wiring for memory and `browser_use` | [octop-harness](https://github.com/TencentCloud/octop-harness) |
| IM protocol, media upload, group activation | [octop-gateway](https://github.com/TencentCloud/octop-gateway) |
| Memory capture, recall, ranking, schema, storage | [octop-memory](https://github.com/TencentCloud/octop-memory) |
| Chrome CDP, profiles, DOM, `browser_tool` | [octop-browser](https://github.com/TencentCloud/octop-browser) |
| Users, auth, threads, cron, experts, dashboard | this repo |

`data/portable/packages/**` is a shipped copy of those libraries. Read it. Never patch it.

## 3. Tech stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.12+ |
| Web | FastAPI + uvicorn |
| Async | asyncio, no threads except `run_in_executor` |
| Database | SQLite via sync `sqlite3` (WAL) or PostgreSQL via `psycopg` |
| Agent runtime | `octop-harness` |
| Frontend | React 18 + TypeScript + Vite |
| Python runner | `uv run …`, never bare `pytest` |

## 4. Package layout

```
src/octop/
  config.py     env-based OctopConfig
  launch.py     composition root: OctopServer + FastAPI + uvicorn
  i18n/         locale bundles + tr()
  infra/        domain core (agents, db, gateway, …)
  api/          HTTP adapters
  cli/          Click commands
  dashboard/    built SPA artifact, do NOT edit
dashboard/      frontend source
docs/           reference; docs/agent-notes/ for agent-facing detail
tests/          pytest (unit/, integration/)
```

## 5. Module boundaries

Dependencies flow inward: transport calls domain; domain never calls HTTP or CLI.
Per-folder ownership and the full import matrix: `docs/agent-notes/patterns.md#module-boundaries`.

| Layer | May import | Must not import |
|-------|------------|-----------------|
| `octop.config` | stdlib, pydantic | any `infra/`, `api/`, `cli/`, `launch.py` |
| `infra/utils/`, `infra/db/repos/` | stdlib, `db/_base` | any other `infra` package |
| `infra/` (domain) | `infra/utils/`, `infra/db/`, `octop.config`, peers | `api/`, `cli/`, `launch.py` |
| `api/` | `infra/`, `octop.config`, sibling `api/*` | `cli/`, `launch.py` |
| `cli/` | `infra/`, `launch.py`, sibling `cli/*` | `api/` |
| `dashboard/` | `dashboard/src/api` over HTTP | any Python package |

Only `launch.py` may import both `infra/server` and `api/app`.

## 6. Commands

```bash
make install-hooks        # once per clone
make all                  # format-all + lint + typecheck + test (ship bar)
make check-standards      # repo invariants a linter cannot express
uv run pytest -m "not live"
uv run pytest tests/unit -x -q
cd dashboard && npx tsc -b && npx vitest run
uv run python scripts/smoke_chat.py --port <port>   # one real chat turn over WS
make build-frontend       # dashboard/ → src/octop/dashboard/
```

Git hooks run `make all` plus a dashboard build on every commit. Do not bypass them to land a red suite. CI runs Linux and Windows; a POSIX-only assumption is a broken test.

## 7. Hard bans

- No reimplementation of the four runtime libraries under `src/octop/`.
- No `infra/` → `api/`, `cli/`, `launch.py`.
- No `api/` → `cli/`, `launch.py`; no `cli/` → `api/`.
- No `infra/db/repos/` → non-DB `infra`; no `infra/utils/` → non-utils `infra`.
- No domain rules in `api/routers/` or `cli/*_cmd.py`; no repo imports from routers, go through `server.services`.
- No legacy import paths (`octop.agents.*`, `octop.db.*`, `octop.channels.*`, `octop.users.*`, `octop.utils.*`).
- No editing `src/octop/dashboard/`; source lives in `dashboard/`.
- No blocking I/O inside async functions.

## 8. Where to look

| Question | Location |
|----------|----------|
| What is a Thread? | `infra/gateway/threads.py`, `infra/db/repos/threads.py` |
| How is a message processed? | `infra/gateway/processor.py` → harness |
| Agent lifecycle | `infra/agents/manager.py` |
| `octop run` boot | `launch.py`, `cli/run_cmd.py` |
| Auth / JWT | `api/deps.py`, `api/middleware/jwt_auth.py` |
| DB tables and migrations | `infra/db/migrations/`, `infra/db/repos/` |
| Workspace backend | `infra/backend/resolver.py`, `adapter.py` |
| Connectors and OAuth | `infra/connectors/`, `api/routers/connectors.py` |
| i18n, migrations, timezone, cross-platform tests | `docs/agent-notes/patterns.md` |
| Running a second instance locally | `docs/agent-notes/local-dev.md` |
| Coding standards (review) | `CODING_STANDARDS.md` |
| UI spec and property tests | `docs/UI-SPEC.md`, `docs/agent-notes/bombadil.md` |
| Code structure, callers, impact | `codegraph query`, `codegraph impact`; neighbourhoods via `graphify` |
| Tool ladder and reuse registry | `docs/agent-notes/tooling.md` |
| Verification tiers, and the formal-model rules | `docs/agent-notes/verification.md` |
| Expert collaboration | `docs/experts/`: design, start brief, contract |
| Branching and release | [§9](#9-change-workflow) and `CONTRIBUTING.md` |

## 9. Change workflow

1. **Locate the owner.** Which repo, which layer. If the behavior belongs to a runtime library, change it there.
2. **Reproduce or measure first.** A bug gets a failing check before the fix. A feature gets the shape it must satisfy.
3. **Build the smallest unit.** One seam, one commit, one check.
4. **Run the bar.** `make all`, or the target's commands directly when the shell has no make. Read the output, not the status code.
5. **Commit the sequence.** Failing check first, fix on top, where practical. Each commit lands on its own.
6. **Keep running.** A milestone is not a stopping point. Finish the unit, commit it, take the next open item from the task list, repeat. The list ends when the scope is done — and the scope is the task plus every defect it exposed. Evidence lives in the commit and the test output, so a report is a by-product, never a stage. Stop early only for irreversible destruction or a credential you do not hold.

### Branching

```
feature/* ──PR──► develop ──► release/x.y.z ──PR──► main ──tag v*──► publish
hotfix/* ──PR──► main (+ tag) and ──PR──► develop
```

`main` holds production and only `v*` tags on it ship. Feature PRs target `develop`. Release merges use a merge commit so `main` stays reconcilable. Never push `develop` straight to `main`. Detail in `CONTRIBUTING.md`, agent publish flow in `.cursor/skills/publish`.

## 10. Communication

- Chinese with the user. Cite code as `path:line`.
- Conclusion first, then the evidence. Complete sentences.
- Plain language: the reader acts on the result, they do not audit the route. A domain word stays only when it is shorter than the plain phrase.
- Every claim carries its evidence or its label: measured, inferred, guess.
- Say which command you ran and what it printed. Never present an unrun check as passed.
