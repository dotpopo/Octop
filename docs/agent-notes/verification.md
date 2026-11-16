# Verification

Four layers. Use the cheapest one that can falsify the claim. Every layer is a command,
not a document.

| Layer | Falsifies | Exists |
|---|---|---|
| 1. Step table | one wrong transition | `tests/unit/db/test_thread_members_fsm.py` |
| 2. Exhaustive sequences | a bad combination of legal steps | `tests/unit/db/test_thread_members_sequences.py`, 780 runs, 4s |
| 3. Property test | sequences nobody wrote a case for, through the real UI | `dashboard/bombadil/specification.ts` |
| 4. Model check | interleavings of concurrent actors | not installed: needs Java and mise |

Pick by the harm of a wrong state, not by taste. Layer 1 covers every branch you wrote on
purpose. Layer 2 covers the combinations. Layer 3 covers what a user can actually reach. Layer 4
earns its cost only when two actors can interleave, such as two writers, a retry, or a resume
racing a cancel. Roster writes are one transaction, so layer 4 adds nothing today; team rounds
are the case that will need it.

## Layer 2 shape

Enumerate the alphabet, not the states. `itertools.product(ALPHABET, repeat=n)` for n up to 4,
a fresh table per sequence, and invariants asserted after every step. 780 runs finish in four
seconds, so it runs on every change.

Prove it can fail before trusting it. Removing the cap check from `ThreadMemberRepo.summon`
turns the sequence test red in 4.6s; restoring it turns it green. A check never seen failing
proves nothing.

## Layer 4, when it arrives

`/create-formal-verification-skill` builds a project-local skill around one property: states,
events, guards, the code each maps to, the command, and a sync commit. `/statechart` reads a
TLA+ result and draws the state graph. `/maintain-formal-verification-skill` re-aligns the model
after merges that skipped it, and separates drift from a real bug.

The generated skill must state a property, a bound, and the code it covers. It must be seen
failing on a broken variant. Without those, it is a draft.

## Why this does not fight anti-entropy

Anti-entropy bans prose about the past. It does not ban executable artifacts. The distinction:

| Artifact | Allowed because | Rule |
|---|---|---|
| `.tla` spec | a checker reads it | one property per file; no changelog inside |
| Verify skill | an agent runs it | carries `sync_commit` metadata in frontmatter, not a comment |
| Generated diagram | regenerated from the model | gitignored; never hand-edited |
| Sequence test | fails when code drifts | one command, seconds to run |

Four rules keep it honest:

1. **One owner per fact.** Code owns the transitions; the spec owns the property. A conformance
   test asserts that every state and event name in the spec exists in code, so a rename breaks
   the build instead of silently detaching the model.
2. **Spec disagrees with code → the check fails.** Never reconcile with a comment, never weaken
   the property to pass.
3. **A verify skill dies with its code.** Covered symbols removed: delete the skill in the same
   change.
4. **Diagrams are outputs.** If a human edits a generated chart, the edit is lost on the next
   run, by design.

`sync_commit` is the one piece of history allowed anywhere near the standards, because a program
reads it and `/maintain-formal-verification-skill` needs it to diff covered code. Put it in the
skill's frontmatter. A comment saying "verified at abc123" is not allowed; frontmatter is.

## Cost

Layer 2 is 40 lines and 4 seconds. Layer 4 is a one-time toolchain install plus a model that has
to be re-derived whenever the lifecycle changes. Take layer 4 only for a lifecycle that will be
touched three or more times and whose interleavings can lose data.
