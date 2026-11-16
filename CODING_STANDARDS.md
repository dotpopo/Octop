# Coding standards

Read this during review, not while exploring. It holds judgment calls and invariants.
Mechanical rules belong in a check. When a rule below becomes mechanical, add the check and delete the sentence.

## 1. Name the data shape before writing logic

Stateful work starts with the shape, not with `if` branches. A state that can be invalid
must be unrepresentable in the type or the table. Reach for a state machine, a registry,
a discriminated union, or a reducer before adding a second boolean that must stay in sync.

Do not force an abstraction. Boring local code is better than indirection that removes no branch.

## 2. Validate at the boundary, keep the middle pure

CLI args, config files, HTTP bodies, WebSocket frames, and third-party payloads are boundaries.
Parse them into typed values there. Trust those types everywhere else. No repeated nil checks
five calls deep because a boundary already validated.

Business logic stays out of framework wiring so it can be tested without the framework.
Transport and storage types do not leak through public module surfaces.

## 3. Every state change must be safe to repeat

Ask three questions before shipping a mutating operation.

1. What happens if this runs twice in a row?
2. What happens if the previous run crashed at every possible point?
3. Does a rerun converge to the same end state?

If the answer depends on leftover state, add reconciliation. Prefer `UPDATE ... WHERE status = ?`
over "check then insert". Write to a temporary path, then rename into place. Judge leftover
artifacts by content, not by creation order.

## 4. Count layers and hidden state

A new reader must answer "where does X come from" and "what can change X" in under 30 seconds.
Collapse wrappers with one caller. Collapse adapters that repeat the same signature. Prefer
returns over mutations, locals over fields, fields over module state.

Name an invariant once at its boundary. Do not restate it in every consumer.

## 5. Checks are the source of truth

Never claim a check ran because a command exited. Read its output.

| Check | Command | Catches |
|---|---|---|
| Chat round trip | `uv run python scripts/smoke_chat.py --port <port>` | Harness signature drift, dead WS path |
| Backend unit | `uv run pytest -m "not live"` | Domain and service regressions |
| Frontend unit | `cd dashboard && npx vitest run` | Component contract |
| Frontend build | `cd dashboard && npm run build` | Types and bundle |
| Expert roster API | real HTTP GET/POST/DELETE against `/api/threads/{id}/members` | Idempotency, cap, soft delete |
| Team templates | `uv run pytest tests/unit/agents/test_team_templates.py -q` | Slug drift after library edits |
| UI properties | Bombadil on a Linux box, see `docs/agent-notes/bombadil.md` | White screen, 404 fallthrough, overflow |

Direct observation beats proxies. If a check contradicts what you expect, suspect the
observation method before the system. A CSS-module class named `rosterOptionName` matches
`[class*="rosterOption"]`; the extra rows were a selector bug, not duplicate data.

## 6. Work cadence

Advance in small verifiable units. Each unit ends with a check you actually read. Do not build
on a red unit. Order commits so the sequence argues for itself: a failing check first, the fix
on top, where practical.

No per-task report. Verification evidence goes into the commit and the test output. Final
acceptance is delivered once. Say something mid-run only for a blocked premise or a decision
that conflicts with the spec. That is a blocker, not progress.

## 7. Repo-specific invariants

- `data/portable/packages/**` is a shipped dependency. Read it, never patch it.
- Control-plane tables, agent checkpoints, and agent memory do not share storage.
- `thread_members` is per-conversation. `roster` means team members; do not reuse the word.
- A summon is idempotent. Removing flips `status`; summoning revives the same row.
- Expert packages are `manifest.json` + `SOUL.md` + `IDENTITY.md`, with `id / label / description / welcome_message / icon_name / color / scene / prompt_files / quick_prompts`.
- Importers read source repos only. Attribution lives in `THIRD_PARTY_NOTICES.md`.

## 8. Pointers

- Product decisions and the interaction spec: `docs/专家/专家功能-技术设计与开发实施交接文档.md`
- Hard contracts and acceptance commands: `docs/专家/00-硬契约.md`
- Report cadence: `docs/专家/README.md`
- UI rules enforced by properties: `docs/UI-SPEC.md`
