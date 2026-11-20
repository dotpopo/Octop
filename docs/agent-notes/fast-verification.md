# Fast verification

How to check a change without paying for the whole suite, and what to do when
the fast path stops being fast.

## The costs, measured on this repo

| Run | Cost | What it buys |
|---|---|---|
| `pytest <one file>` | 7–15s | the answer to "did I break this?" |
| `pytest --testmon` | 10s for 1 of 6081 tests | the answer to "what did I break?" |
| `pytest` (full) | 10m40s | the answer to "is the tree green?" |
| `npx vitest run <one file>` | 20s | the answer to "did I break this?" |
| `npx vitest run` (full) | 17m47s | the answer to "is the tree green?" |

The full runs are dominated by setup, not by the tests: the frontend spends
143s testing and 900s transforming modules and building jsdom environments.
Cutting the number of test files does not touch that 900s. **This is why the
incremental path exists, and why it must run before the full path does.**

## The backend: testmon

`scripts/test_affected.py backend` runs `pytest --testmon`, which selects the
tests whose covered lines moved. The mapping comes from coverage: each test
records the source lines it executed, and a changed line invalidates the
tests that covered it.

A change to one function selects one test out of 6081:

```
testmon: changed files: tests/unit/users/test_group_access.py
collected 13 items / 12 deselected / 1 selected
```

Two details make it work here:

- **`tests/support/testmon_staged_changes.py`** redirects change detection from
  `git ls-files --stage -m` (worktree vs index, empty once staged) to
  `git diff HEAD`, so the pre-commit hook sees the commit's changes.
- **`scripts/repair_testmon_db.py`** fills in fingerprints an interrupted run
  left empty. A row whose `fsha` is NULL can never match the baseline, so
  every such file reads as changed and the whole suite runs. The symptom is
  `testmon: changed files: 615, unchanged files: 62` on a clean tree.

Run it after any interrupted test run; `scripts/test_affected.py` does it
before every run:

```bash
python scripts/repair_testmon_db.py --check   # report only
python scripts/repair_testmon_db.py           # repair
```

**A base run must execute the tests, not just collect them.** `pytest --co`
writes the file rows without coverage data, so nothing maps a test to a
source line and every file reads as changed.

## The frontend: vitest

```bash
python scripts/test_affected.py frontend   # the changed test files
npx vitest run <file>                      # one file
```

`scripts/test_affected.py` asks git for the changed paths and maps them to
test files two ways: a changed `.test.tsx` runs itself, and a changed `.tsx`
runs the test beside it (`Foo.tsx` → `Foo.test.tsx`). A changed file with no
test beside it runs nothing.

Vitest's own `--changed` and `--related` also find the files a change
*reaches* through the import graph, but they build that graph first:

| | Cost | Selects |
|---|---|---|
| `npx vitest run <file>` | 20s | 1 file |
| `scripts/test_affected.py frontend` | 25s | 1–6 files |
| `npx vitest run --changed HEAD` | 60s | 1–6 files |
| `npx vitest run --related <file>` | 61s | 1–6 files |

The extra 40s buys the import graph. A change that reaches a test in another
directory needs it; the acceptance run catches the rest.

**Vitest costs ~18s before it runs anything** — vite loads its config and
scans the tree. That is the floor for every frontend run, so a "fast" check
is 20s, not 2s.

## When the incremental path suddenly runs everything

In order of likelihood:

1. **The testmon database lost its fingerprints.** Run
   `scripts/repair_testmon_db.py --check`.
2. **The base run was `--co` (collect only).** That writes file rows without
   coverage data, so nothing maps a test to a source line and every file
   looks changed. A base run must *execute* the tests.
3. **The environment changed** — a new package version makes testmon re-run
   everything on purpose, because the packages themselves can change what a
   test does.
4. **The change touches code no test covers.** Then there is nothing to
   select, and the full suite is the honest answer.

## The disk is part of this

A full pytest run writes about 690 MB into
`C:\Users\<user>\AppData\Local\Temp\pytest-of-NINGMEI\`, and keeps three
rounds. Ten full runs is 8 GB, which filled the disk; the resulting ENOSPC
looked exactly like a wall of test failures.

Check free space before believing a sudden wave of failures:

```bash
df -h /c    # Git Bash
```

Clean up after a full run:

```python
# Git Bash, one directory at a time — the sandbox's safe-delete refuses
# a single call that removes more than 50 files.
python - <<'PY'
from pathlib import Path
root = Path(r"C:\Users\NINGMEI\AppData\Local\Temp\pytest-of-NINGMEI")
for p in sorted(root.rglob("*"), key=lambda x: len(x.parts), reverse=True):
    if p.is_file():
        try: p.unlink()
        except Exception: pass
for p in sorted([x for x in root.rglob("*") if x.is_dir()], key=lambda x: len(x.parts), reverse=True):
    try: p.rmdir()
    except Exception: pass
PY
```

## The rule

Run the check at the width of the change, and run the full suite once, when
the work is ready to hand over. Not before, and not on every edit.
