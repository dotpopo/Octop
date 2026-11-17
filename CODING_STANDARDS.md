# Coding standards

Read at review, or when a decision needs judgment. Mechanical rules live in
`make check-standards` and the tests. When a rule becomes mechanical, add the check and delete
the sentence.

## 1. Model the domain

Encode the domain in a structure, not in scattered conditionals.

- State machine over phase booleans. `thread_members.status` is `active | removed`.
- Registry over an `if/elif` chain keyed on a string: `TEAM_TEMPLATES`, `ICON_BY_DEPT`.
- Discriminated union over "dict with a `kind` we hope for".
- Reducer over ad-hoc mutation in three call sites.

Test: can an invalid state be constructed in code or in the table? If yes, the shape is wrong.

Do not force abstraction. Local, obvious, unlikely to grow: leave it.

## 2. Boundary discipline

Validate once, at the edge. CLI args, `config.json`, HTTP bodies, WebSocket frames, expert
`manifest.json`, third-party responses. Parse into typed values there, trust them after.

- Routers validate HTTP and map errors; they do not re-check what `infra/` guarantees.
- No `if x is None` five frames deep because the boundary already rejected None.
- No transport, storage, or wire type re-exported through a public surface.
- Business logic is a pure function the shell calls.

Test: is this data crossing a boundary right now? If not, the validation is redundant.

## 3. Types and illegal states

- `mypy --strict` is the bar for `src/octop`. `Any` at a boundary is fine; `Any` in domain logic is a bug.
- TypeScript: no `any` in new code; `unknown` plus a parse function at the edge.
- `Literal` or enum over bare `str` for a closed set.
- A fallible function returns a typed failure, not `None` plus a log line.
- One value, one meaning. A `null` that stands for both "not chosen" and "not allowed" is two
  states: split it, and let the message name the cause the reader can act on. Rewording a
  merged state hides the defect.

## 4. Idempotent operations

Every mutation answers: twice in a row? crashed halfway? does a rerun converge?

- `UPDATE … WHERE status = 'active'` and read `rowcount`, not check-then-insert.
- Revive an existing row instead of inserting a second one.
- Cap checks run inside the write transaction.
- Importers key on slug and overwrite that directory.
- Write to a temporary path, rename into place.
- Leftovers are judged by content, not creation order.

Test: run it twice, then once after `kill -9` in the middle. Compare end state.

## 5. Separate state before serializing it

Concurrent writers to the same file, row, or key are a design bug, not a locking problem.

- One writer per agent at a time.
- Roster, room state, and rounds are control-plane rows, never workspace files.
- Derive a value instead of storing it twice.
- Shared data gets one owner and an id.

## 6. Reader load

A new reader answers "where does X come from" and "what can change X" in under 30 seconds.

- Collapse wrappers with one caller; collapse pass-through adapters.
- Returns over mutations, locals over fields, fields over module state.
- Name an invariant once, at its boundary.
- A comment earns its place only for a non-obvious why the code cannot show.

Test: trace one value from request to storage. Count hops and mutable state.

## 7. Subtract before you add

- Smallest diff. No abstraction with one caller, no knob nobody asked for.
- Delete the old path in the change that migrates the last caller.
- No compatibility shim for an internal API with no external consumers.
- Unrequested features are out of scope, however cheap.

Test: name the caller that needs the new layer. One caller means inline it.

## 8. Fix the root cause

- Reproduce before fixing.
- Ask why until the answer is a wrong decision in code, not a consequence of one.
- If the triggering state is legal, handle it where it broke. If it must never exist, find what produced it; a guard hides the bug.
- Fix the pattern, not the instance.
- A workaround needing a paragraph of justification is wrong code.

Two fixes sharing one premise and both failing means the premise is wrong. Write it down, design
an observation that distinguishes it, run that before a third fix.

## 9. Prove it works

| Claim | Evidence |
|---|---|
| API behaves | the response body |
| Chat works | `scripts/smoke_chat.py` output |
| UI renders | screenshot plus a measured value |
| UI renders your change | `scripts/check_ui_artifact.py --marker <string>` |
| Migration applied | `SELECT version FROM _schema_version` |
| Import worked | `GET /api/experts` includes the ids |
| Nothing else broke | the test output |

- "It compiles", "exit 0", "the file exists" are not evidence.
- When a check contradicts expectation, suspect the observation first.
- Script a check you will run twice; keep its output re-runnable.
- Never present an unrun check as passed.

## 10. Autonomous loop

The default state is running. One cycle: take the next open item, build the smallest unit, check it,
commit, repeat.

A run ends on exactly three conditions:

1. every item in the assigned scope is done and the checks are green;
2. the next action is irreversible destruction;
3. a credential only the owner holds is required.

Nothing else is an exit. A finished feature, a green suite, a passed review, a long turn: none of
these ends the run. A report is written when the loop ends, not as a stage inside it.

Ending a turn on "next I would..." or on a plan while items remain is a defect, not a checkpoint.

- One unit, one check, then the next. Do not build on a red unit.
- Order commits so the sequence argues: failing check first, fix on top.
- A change that cannot be checked is not ready; split it until it can.
- Evidence lives in the commit and the test output.

## 11. Guard the context window

- Steering holds pointers, not tutorials. Detail lives in `docs/agent-notes/`.
- Bulk reading goes to a subagent; the main thread keeps the summary.
- Do not re-read what is already in context; do not paste whole files.
- Cap a phase: N files, one subsystem, one question.

## 12. Encode lessons in structure

- A rule written twice becomes a lint, a test, or a script.
- A repeated manual step becomes the script.
- `make check-standards` holds repo invariants no linter expresses.

## 13. Numbers need a limiter

Before reporting a speedup, latency, or coverage: name what bounds it, and rule out that you
measured something else. Write the decision before running. Report run count and spread.
"Twice as fast" needs an answer to "why not four times".

## 14. Advance the task

If you can determine the right action and it moves the task forward, do it. Do not ask. Do not
offer it as an option. Do not wait for a second confirmation.

The default is action. Asking is the exception, and it has one trigger: the action is destructive
and irreversible, or it needs credentials only the owner holds. Dropping data, force-pushing
shared history, deploying to production, messaging a customer, spending money, using someone's
secret.

Everything else is yours to decide and execute:

- the library, pattern, file layout, or naming
- moving a file so tooling or CI can see it
- adding the missing test, fixing a red baseline, deleting dead code or a stale pointer
- installing a trusted dependency the task needs
- updating docs, prompts, or configuration to match what the code does
- refactoring that the task itself requires

When the best option is unclear, take the one with the strongest evidence, do it, and say what you
picked. A wrong call you can revert costs less than a question that stalls the work.

Test before asking: would the answer change what I do next? If no, the question is noise. If yes,
the answer is "do the better one", so do it.

## 15. Repo invariants

- `data/portable/packages/**` is shipped. Read it, never patch it.
- Control-plane tables, harness checkpoints, and agent memory do not share storage.
- `thread_members` is per-conversation; `roster` means team members.
- Expert packages: `manifest.json` + `SOUL.md` + `IDENTITY.md` with
  `id / label / description / welcome_message / icon_name / color / scene / prompt_files / quick_prompts`.
- Importers read source repos only; attribution stays in `THIRD_PARTY_NOTICES.md`.
- Locale files keep one key tree: `src/octop/i18n/{zh,en}.json` and `dashboard/src/locales/{zh,en}.json`.

## 16. Anti-entropy

Every task removes one thing. A stale doc line, a dead helper, a resolved TODO, a comment that
narrates what the code used to do.

- **Comments say what the code cannot show.** Never what changed, when, or which incident caused it. That history belongs in the commit and the test name.
- **A fixed bug becomes a test.** The sentence explaining the fix is deleted in the same commit.
- **A fact the index can answer is not written down.** Callers and impact: `codegraph`. Neighbourhoods: `graphify`. Behaviour: run it.
- **No status annotations anywhere.** No "已修", "过期", "改为", "未建". The rule holds now, or the line goes.
- **A pointer across repos is a defect.** If a rule must hold, the file lives where the check runs.
- **Docs state the rule; checks state the truth.** A doc that claims a check exists, or a command that cannot run, is fixed or deleted; never reconciled by prose.

`make check-standards` fails when a code comment, or one of the agent docs this repo owns,
carries history-style wording.

## 17. Tool economy

- Query before reading. `codegraph` for callers and impact; `graphify` for neighbourhoods.
- A behavioural question gets a runtime probe, not a middleware trace.
- Check the reuse registry before building an artifact. Every artifact names its refresh trigger.
- Formalize at six or more states, three or more future touches, or the second bug of a class.
  Generate the test from the transition table; hand-writing both guarantees drift.
  Shape: `tests/unit/db/test_thread_members_fsm.py`.
- Verification tiers, cheapest first: step table, exhaustive sequences, property test, model check. Take the model check only when actors can interleave. Detail: `docs/agent-notes/verification.md`.
- Skills are tools. `retro`, `diagnosing-bugs`, `statechart`, `code-review`, `to-spec` exist so
  the work is not re-derived. Routing: `docs/agent-notes/tooling.md`.

## 18. Pointers

- Steering: `AGENTS.md`
- Subsystem detail: `docs/agent-notes/patterns.md`
- Tool ladder and reuse registry: `docs/agent-notes/tooling.md`
- Local instance: `docs/agent-notes/local-dev.md`
- UI rules and properties: `docs/UI-SPEC.md`, `docs/agent-notes/bombadil.md`
