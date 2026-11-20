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
these ends the run.

Ending a turn on "next I would..." or on a plan while items remain is a defect, not a checkpoint.

### 10.1 The scope is the task plus what it exposes

A dead API the UI never calls, a test asserting a contract the code left behind, a doc line the code
contradicts, a check that passes while the screen shows nothing: each is a defect the work surfaced,
and each is yours to close.

Close it in the same run — build, check, commit — before the report. Returning it as an open
question leaves the job half done and spends the reader's attention on a call you already know how
to make.

Outside the loop is only what the loop cannot reach: irreversible destruction, a credential the owner
holds, anything inside a shipped read-only package.

### 10.2 Decide, then say what you picked

When the right action is determinable and moves the task forward, take it. The useful answer to
"which one?" is "the better one", so make the call and name it.

- the library, pattern, file layout, or naming
- moving a file so tooling or CI can see it
- adding the missing test, fixing a red baseline, deleting dead code or a stale pointer
- installing a trusted dependency the task needs
- updating docs, prompts, or configuration to match what the code does
- refactoring the task itself requires

A wrong call you can revert costs less than a question that stalls the work.

### 10.3 The report

One report, when the loop ends. What changed, the evidence that it works, and what is genuinely out
of reach and why. The reader is deciding whether to trust the result, not auditing your steps.

- Plain language. A domain term earns its place by being shorter than the plain phrase, not by
  sounding precise.
- Conclusion first, then the evidence. Every claim carries its check: a response body, a test name, a
  measured value.
- No narration of the route you took, no "next I would".
- An honest gap beats a padded summary: "not done, because X" is a complete sentence.

## 11. Encode lessons in structure

- A rule written twice becomes a lint, a test, or a script.
- A repeated manual step becomes the script.
- `make check-standards` holds repo invariants no linter expresses.

## 12. Numbers need a limiter

Before reporting a speedup, latency, or coverage: name what bounds it, and rule out that you
measured something else. Write the decision before running. Report run count and spread.
"Twice as fast" needs an answer to "why not four times".

## 13. Repo invariants

- `data/portable/packages/**` is shipped. Read it, never patch it.
- Control-plane tables, harness checkpoints, and agent memory do not share storage.
- `thread_members` is per-conversation; `roster` means team members.
- Expert packages: `manifest.json` + `SOUL.md` + `IDENTITY.md` with
  `id / label / description / welcome_message / icon_name / color / scene / prompt_files / quick_prompts`.
- Importers read source repos only; attribution stays in `THIRD_PARTY_NOTICES.md`.
- Locale files keep one key tree: `src/octop/i18n/{zh,en}.json` and `dashboard/src/locales/{zh,en}.json`.

## 14. Anti-entropy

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

## 15. Tool economy

Context and calls are the same budget: both are spent once.

- Steering holds pointers, not tutorials. Detail lives in `docs/agent-notes/`.
- Bulk reading goes to a subagent; the main thread keeps the summary.
- Do not re-read what is already in context; do not paste whole files.
- Cap a phase: N files, one subsystem, one question.
- Query before reading. `codegraph` for callers and impact; `graphify` for neighbourhoods.
- A behavioural question gets a runtime probe, not a middleware trace.
- Check the reuse registry before building an artifact. Every artifact names its refresh trigger.
- Formalize at six or more states, three or more future touches, or the second bug of a class.
  Generate the test from the transition table; hand-writing both guarantees drift.
  Shape: `tests/unit/db/test_thread_members_fsm.py`.
- Verification tiers, cheapest first: step table, exhaustive sequences, property test, model check. Take the model check only when actors can interleave. Detail: `docs/agent-notes/verification.md`.
- **A red suite is a list, not an investigation.** Diagnose with the single file
  (`npx vitest run <file>`, ~10s); run the whole suite once, at the end, as the
  acceptance check. The full frontend suite spends 1062s of which 143s is the
  tests — the rest is module transform and jsdom setup, which yields nothing new
  while you edit.
- **When a suite is all red, classify before fixing**: product bug / test drifted
  from the code / environment missing. A drifted test is fixed by reading the
  commit that changed the behaviour, not by reading the code under test.
- **A timeout is not a bug.** A test that fails alone but passes in a full run
  needs a timeout budget, not an assertion change.
- Skills are tools. `retro`, `diagnosing-bugs`, `statechart`, `code-review`, `to-spec` exist so
  the work is not re-derived. Routing: `docs/agent-notes/tooling.md`.

## 16. Verify at the width of the change

Quality and speed are the same goal: a check that costs more than it can
find is a cost, not diligence. The whole suite is the *acceptance* check, not
the *working* check.

**The rule.** Every check runs at the width of what changed:

| Change | Check | Cost |
|---|---|---|
| one function | the one test file | 10s |
| one module | the files that import it | 30s |
| one subsystem | that subsystem's suite | 2min |
| the acceptance run | everything, once | 10–18min |

**Never** run the whole suite inside the change loop. A full run before the
work is done spends 18 minutes to learn something a 10-second check already
knew, and it learns it again on the next edit. The full suite runs when the
work is ready to hand over.

**The tools already exist.** Do not write a script for what a command does:

- Both: `python scripts/test_affected.py` (or `make test-affected-all`).
- Backend: `pytest --testmon` selects the tests whose covered lines moved.
  A change to one function selects one test out of 6081, in 12s.
- Frontend: `scripts/test_affected.py frontend` runs the changed test files,
  in 25s. Vitest costs ~18s before it runs anything, so 20s is the floor.
- One file, always available: `pytest <file>` and `npx vitest run <file>`.

**When the incremental path looks broken, fix the tool, not the habit.** A
suite that suddenly runs everything means the incremental state was damaged —
not that the code needs the whole suite. See `docs/agent-notes/fast-verification.md`.

**Resources are the user's.** A full run fills the temp directory with
gigabytes and can fill the disk; the disk filling looks exactly like a code
failure. Clean up after a full run, and check free space before believing a
sudden wall of failures.
