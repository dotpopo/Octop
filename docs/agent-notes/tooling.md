# Tooling and reuse

Which tool answers which question, cheapest first, and what each one leaves behind.
Read this before exploring, and before writing a check that already exists.

## 1. The ladder

Stop at the first rung that answers the question.

| Rung | Tool | Answers | Cost |
|---|---|---|---|
| 1 | `codegraph query/source/impact` | Who calls X, what breaks if X changes, where a symbol lives | one query |
| 2 | `graphify query/path` | Which modules belong together, a path between two subsystems | one query |
| 3 | `Grep` on a known directory | Exact string, error text, config key | one call |
| 4 | `Read` a located file | Implementation detail at a known line | one call |
| 5 | `pytest` / `vitest` | Does the rule hold after a change | seconds |
| 6 | `scripts/smoke_chat.py` | Does one real turn work end to end | ~10s |
| 7 | `scripts/check_ui_artifact.py` | Is the served bundle the code I just wrote | instant |
| 8 | ego browser | What the user actually sees, measured | 1–2 min |
| 9 | Bombadil | What happens in state sequences nobody wrote a case for | 1 min+ |
| 10 | box-simular | A Linux-only runtime (Bombadil, a native binary) | minutes |
| 11 | `anysearch` | External docs, versions, upstream behaviour | one call |
| 12 | `craft-anything` / `rea` | A shipped binary or Electron bundle | minutes |

Rules that matter more than the table:

- **Query before reading.** A 44k-node index answers "who calls `ThreadMemberRepo`" in one call; reading the tree costs a hundred. Use `codegraph` for structure, `graphify` for neighbourhoods.
- **A behavioural question deserves a runtime probe, not three reads.** "Does the turn work" is answered by `smoke_chat.py`, not by tracing middleware.
- **Reading is not verification.** The ladder is ordered by evidence strength as much as cost; rungs 5–9 observe the artifact, rungs 1–4 only describe it.
- **Bulk goes to a subagent.** A 200-file survey belongs in an `Explore` agent; the main thread keeps the summary.

## 2. Reuse registry

Every entry is a durable artifact that already answers a question. Check here before building a new one.

| Artifact | Question it answers | Refresh when |
|---|---|---|
| `scripts/check_standards.py` | Are repo invariants intact (manifests, slugs, locale trees, banned paths) | a new invariant appears |
| `scripts/smoke_chat.py` | Does a real chat turn still work | WS protocol changes |
| `scripts/check_ui_artifact.py` | Does the served bundle contain my change | never |
| `dashboard/bombadil/specification.ts` | White screen, 404 fallthrough, overflow across random actions | a UI rule is added |
| `dashboard/bombadil/specification.auth.ts` | The same, on the authenticated pages | token flow changes |
| `tests/unit/db/schema_version.py` | What schema version is current | never; it derives |
| `docs/agent-notes/local-dev.md` | How to run a second instance without touching the live one | a new environment trap |
| `docs/agent-notes/patterns.md` | Subsystem facts: i18n, migrations, timezone, imports | that subsystem changes |
| `docs/agent-notes/bombadil.md` | How to run property tests, and their platform limits | Bombadil upgrade |

Two rules keep this list honest:

1. **A fact you looked up twice becomes an entry.** The second lookup is the signal.
2. **Every entry names its refresh trigger.** An artifact with no trigger ages into a lie. Delete it or date it.

## 3. Formalize once, reuse forever

Long-term speed comes from turning a repeated reasoning step into a structure that cannot be wrong, not from typing faster.

Invest in a formal artifact when any of these hold:

- the logic has **six or more states**, or transitions that depend on a guard;
- the same logic will be **touched three or more times** (three tickets, three agents, three releases);
- a **bug class has appeared twice** (illegal transition, duplicate insert, lost update).

Otherwise keep it boring. A two-state flag does not need a statechart.

### The pipeline

```
states + events + guards          (one page, in the issue or a doc)
  → transition table              (every (state, event) has a result or an explicit reject)
  → generated test                (iterate the table; assert reachability and no dead ends)
  → runtime assertion             (assert_transition on the write path)
  → property test                 (Bombadil or a model check, for sequences)
```

Generate the test from the table. Hand-writing both is how they drift.

What this buys, concretely:

- The table is the review artifact. A reviewer reads 30 lines instead of 600.
- Every new event forces a decision in one place, instead of a silent `else`.
- The test is exhaustive by construction, so "unreachable state" and "no way out" surface before production.
- The next agent reuses the table instead of re-deriving the lifecycle from call sites.

## 4. Skill routing

Two skill packs are installed: `mattpocock/skills` (engineering flow) and `pstack`
(poteto's discipline). Route by the shape of the work, not by habit. One row, then go.

| Phase | Trigger | Use | Artifact |
|---|---|---|---|
| Plan | Cross-session, several tickets, or the requirement still forks | `to-spec` → `to-tickets` (wider: `wayfinder`) | spec or tickets with blocking edges |
| Build | A ticket or spec exists | `implement` (add `tdd` only when a red-green loop is cheap) | runnable slice + commit |
| Debug | One fix attempt failed, or the symptom contradicts the code | `diagnosing-bugs`; a repeat of the same mistake → `correct` | reproduction, root cause, guard |
| State logic | ≥6 states, guards, or a third future touch | step table, then exhaustive sequences; `statechart` when actors interleave | table, diagram, generated test |
| Formal model | Two writers, retry races, data loss on interleaving | `create-formal-verification-skill`, then `maintain-formal-verification-skill` after merges | verify skill plus a sync commit |
| Design fork | Two options both defensible and the choice is expensive to reverse | `interrogate` | adversarial verdict |
| Review | Before merge | `code-review` | standards axis + spec axis |
| Ship | PR body or the final report | `pr`; poteto's writing rules | conclusion first, evidence attached |
| Close | Session end, or the same lesson twice | `retro` | a check or a rule, never a paragraph |
| Blocked | Build, network, or path denied | `windows-build-env-traps` | the deciding command |

`poteto-mode` is the default style, not a step: short sentences, evidence per claim, decide
reversible work without asking.

**Skip the flow** for a single file, a single function, one config line, or prose. Do the edit,
close it with one check. A process earns its cost only when it replaces more rework than it adds.
