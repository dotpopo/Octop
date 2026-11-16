# Coding standards

Read this at review, or when a decision needs judgment. Mechanical rules live in
`make check-standards` and the test suite; when a rule below becomes mechanical, add the
check and delete the sentence.

Each section names the failure it prevents and the test that settles it.

## 1. Model the domain

Encode the domain in a structure instead of scattering it across conditionals. A shape that
matches the domain makes invalid states unrepresentable and deletes branches.

- State machine over phase booleans. `thread_members.status` is `active | removed`, not two flags.
- Registry or table over an `if/elif` chain keyed on a string. `TEAM_TEMPLATES`, `INTENTS`, `ICON_BY_DEPT`.
- Discriminated union over "dict with a `kind` we hope for".
- Reducer or command model over ad-hoc mutation in three call sites.

Test: can an invalid state be constructed in code or in the table? If yes, the shape is wrong.

Do not force abstraction. If the current shape is local, obvious, and unlikely to grow, leave it.

## 2. Boundary discipline

Validate once, at the edge. CLI args, `config.json`, HTTP bodies, WebSocket frames, expert
`manifest.json`, third-party API responses. Parse into typed values there, then trust them.

- Routers validate HTTP and map errors. They do not re-check what `infra/` guarantees.
- No `if x is None` five frames deep because the boundary already rejected None.
- No transport, storage, or wire type re-exported through a public module surface.
- Business logic is a pure function the shell calls. If a test needs FastAPI to exercise a rule,
  the rule is in the wrong place.

Test: is this data crossing a boundary right now? If not, the validation is redundant.

## 3. Types and illegal states

- Python: `mypy --strict` is the bar for `src/octop`. `Any` at a boundary is fine, `Any` in domain
  logic is a design smell.
- TypeScript: no `any` in new code; `unknown` plus a parse function at the edge.
- Prefer a `Literal` or an enum over a bare `str` for a closed set (`status`, `role`, `mode`).
- A function that can fail returns a typed failure, not `None` plus a log line.

## 4. Idempotent operations

Every mutating operation answers three questions.

1. What happens if this runs twice in a row?
2. What happens if the previous run crashed at every possible point?
3. Does a rerun converge to the same end state?

Repo applications:

- `UPDATE … WHERE status = 'active'` and read `rowcount`, instead of check-then-insert.
- Revive an existing row rather than inserting a second one (`UNIQUE(thread_id, agent_id)`).
- Cap checks run inside the same transaction as the write.
- Importers key on slug and overwrite that directory; a partial run leaves valid packages.
- Write to a temporary path, then rename into place.
- Leftovers must be judgeable by content, not by creation order.

Test: run the operation twice, then once after `kill -9` in the middle. Compare end state.

## 5. Separate state before serializing it

Concurrent actors that write the same file, row, or key are a design bug, not a locking problem.

- One writer per agent at a time. A second writer waits or is rejected; it does not merge.
- Thread roster, room state, and rounds are control-plane rows, never files in a workspace.
- Prefer deriving a value over storing it twice. Two copies must be reconciled forever.
- If two paths must share data, give it one owner and pass the id.

## 6. Reader load

A new reader must answer "where does X come from" and "what can change X" in under 30 seconds.

- Collapse wrappers with one caller. Collapse adapters that repeat the same signature.
- Prefer returns over mutations, locals over fields, fields over module state.
- Name an invariant once, at its boundary. Consumers reference it, they do not restate it.
- A comment earns its place only for a non-obvious *why* the code cannot show. No phase narration.

Test: trace one value from request to storage. Count the hops and the mutable state held.

## 7. Subtract before you add

- Smallest diff that solves the problem. No abstraction with one caller, no knob nobody asked for.
- Delete the old path in the same change that migrates the last caller. No dual-write left behind.
- No compatibility shim for an internal API with no external consumers.
- Unrequested features are out of scope, even when they are cheap.

Test: name the caller that needs the new layer. If there is one, inline it.

## 8. Fix the root cause

- Reproduce before fixing. The symptom is where a wrong state became visible.
- Ask "why" until the answer is a wrong decision in code, not a consequence of one.
- Decide whether the triggering state is legitimate. If it can legally exist, handle it where it
  broke. If it must never exist, find what produced it; a guard hides the bug.
- Fix the pattern, not the instance. Grep for every site with the same fault.
- A workaround that needs a paragraph of justification is wrong code. Fix the code.

Two fixes that share one premise and both failed means the premise is wrong. Write the premise
down, design an observation that distinguishes it, run that before a third fix.

Stuck? Instrument. Read the actual state. Do not guess.

## 9. Prove it works

Verify the artifact, not a proxy.

| Claim | Evidence |
|---|---|
| API behaves | the response body you read |
| Chat works | `scripts/smoke_chat.py`, exit 0 plus the reply text |
| UI renders | screenshot plus a measured value (width, count, class) |
| UI renders your change | `python scripts/check_ui_artifact.py --marker <string>` |
| Migration applied | `SELECT version FROM _schema_version` |
| Import worked | `GET /api/experts` includes the new ids |
| Nothing else broke | the test output you read |

- "It compiles", "the command returned 0", and "the file exists" are not evidence.
- When a check contradicts expectation, suspect the observation first. `[class*="rosterOption"]`
  also matched `rosterOptionName`; the duplicated rows were a selector bug.
- Script the check when it will be run twice. Keep the output where a reviewer can rerun it.
- Report the command and what it printed. Never present an unrun check as passed.

## 10. Verifiable units and delivery

- One unit, one check, then the next. Do not build on a red unit.
- Order commits so the sequence argues for itself: failing check first, fix on top, where practical.
- A change that cannot be checked is not ready; split it until it can.
- No per-task report. Evidence lives in the commit and the test output, and acceptance happens once.
  Speak mid-run only for a blocked premise or a conflicting decision.

## 11. Guard the context window

- Steering files hold pointers, not tutorials. Detail lives in `docs/agent-notes/`.
- Bulk reading goes to a subagent; the main thread keeps the summary.
- Do not re-read a file you already have in context. Do not paste whole files into a reply.
- Cap a phase: N files, one subsystem, one question. Stop when the phase is green.

## 12. Encode lessons in structure

A rule written twice becomes a check.

- Repeated review comment → add a lint, a test, or a script, then delete the sentence.
- Repeated manual step → write the script; the script is the artifact a reviewer reruns.
- A gotcha the environment keeps producing → document it once in `docs/agent-notes/`, and add the
  assertion that catches it.
- `make check-standards` is where repo invariants that no linter expresses live.

## 13. Numbers need a limiter

Before reporting a speedup, a regression, a latency, or a coverage number: name what bounds it,
and rule out that you measured something else (cache, skipped work, a no-op path, noise).

- Write down the result that would change a decision, and the noise floor, before running.
- Report run count and spread. A single run is an anecdote.
- "Twice as fast" needs an answer to "why not four times".

## 14. Do not block on the human

Reversible work proceeds. Decide, act, report.

Pause only for irreversible actions: force-push, dropping data, deploying, messaging a customer,
or a fork in the product that no experiment can settle.

A question you could answer by running something is not the human's question.

## 15. Repo invariants

- `data/portable/packages/**` is shipped. Read it, never patch it.
- Control-plane tables, harness checkpoints, and agent memory do not share storage.
- `thread_members` is per-conversation. `roster` means team members; do not reuse the word.
- Expert packages: `manifest.json` + `SOUL.md` + `IDENTITY.md` with
  `id / label / description / welcome_message / icon_name / color / scene / prompt_files / quick_prompts`.
- Importers read source repos only; attribution stays in `THIRD_PARTY_NOTICES.md`.
- Two locale files, same key tree: `src/octop/i18n/{zh,en}.json` and `dashboard/src/locales/{zh,en}.json`.

## 16. Guardrails

- A rule without an execution point is a wish. Every new check gets a line in CI or the
  pre-commit hook **in the same commit**. `make all` alone does not run in CI; CI calls
  `lint`, `typecheck`, `test` separately, so a new target needs its own step.
- The baseline stays green. A suite with known reds cannot report a new red. Fix the stale
  assertion or delete it; never add a skip to get quiet.
- Derived expectations beat literals. Read the migration list instead of writing a version
  number; read the catalog instead of writing a slug list.
- Prove freshness before verifying. A build that exits 0 can still serve an older chunk.
- Path bans are read from the staged file list, so `git add -f` does not bypass them.

## 17. Tool economy

- Query before reading. `codegraph` answers callers and impact; `graphify` answers neighbourhoods. Reading the tree to find a symbol is the slow path.
- A behavioural question gets a runtime probe. "Does the turn work" is `scripts/smoke_chat.py`, not a middleware trace.
- Check the reuse registry before building an artifact. Every artifact names its refresh trigger; a stale one gets dated or deleted, not trusted.
- Formalize at six or more states, three or more future touches, or the second bug of the same class. Generate the test from the transition table; hand-writing both guarantees drift.
- Skills are tools. `retro`, `diagnosing-bugs`, `statechart`, `code-review`, `to-spec` exist so the work does not get re-derived.

Full ladder and registry: `docs/agent-notes/tooling.md`.

## 18. Pointers

- Steering: `AGENTS.md`
- Subsystem detail: `docs/agent-notes/patterns.md`
- UI rules and properties: `docs/UI-SPEC.md`, `docs/agent-notes/bombadil.md`
- Tool ladder, reuse registry, formalization: `docs/agent-notes/tooling.md`
