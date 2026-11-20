"""Repair a pytest-testmon database that lost its file fingerprints.

testmon decides which tests to run by comparing, per file, the fingerprint it
recorded during the last run against the one it computes now. A row whose
``fsha`` is NULL can never match, so every file with a NULL fingerprint is
reported as changed and the whole suite runs — the exact opposite of what
testmon is for.

An interrupted run leaves such rows behind: the file was written to the
database before its fingerprint was stored, and the process died in between.
The symptom is ``testmon: changed files: 615, unchanged files: 62`` on a clean
tree, and a suite that never gets faster.

This fills the missing fingerprints from git: the blob sha of the file as it
is committed, which is what testmon itself computes for an unmodified file.
Files that differ from HEAD are left alone — for those the working-tree
content is the truth, and testmon's own staged-changes patch handles them.

Usage:
    python scripts/repair_testmon_db.py [--check]
"""

from __future__ import annotations

import argparse
import sqlite3
import subprocess
import sys
from pathlib import Path

DATA_FILE = Path(".testmondata")


def git_blob_shas() -> dict[str, str]:
    """The committed blob sha of every tracked file, keyed by repo-relative path."""
    result = subprocess.run(
        ["git", "ls-files", "--stage"],
        capture_output=True,
        text=True,
        check=True,
    )
    shas: dict[str, str] = {}
    for line in result.stdout.splitlines():
        try:
            _, blob_sha, rest = line.split(" ", 2)
            _, name = rest.split("\t", 1)
        except ValueError:
            continue
        shas[name] = blob_sha
    return shas


def changed_vs_head() -> set[str]:
    """Files whose working-tree content differs from HEAD."""
    result = subprocess.run(
        ["git", "diff", "--name-only", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return {line for line in result.stdout.splitlines() if line}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="report what would be repaired without writing",
    )
    args = parser.parse_args()

    if not DATA_FILE.is_file():
        print(f"{DATA_FILE} not found — testmon has no database yet; nothing to repair")
        return 0

    connection = sqlite3.connect(DATA_FILE)
    try:
        null_rows = connection.execute(
            "SELECT id, filename FROM file_fp WHERE fsha IS NULL"
        ).fetchall()
        if not null_rows:
            print(f"{DATA_FILE}: every file has a fingerprint — nothing to repair")
            return 0

        shas = git_blob_shas()
        dirty = changed_vs_head()
        repairable = [
            (row_id, name)
            for row_id, name in null_rows
            if name in shas and name not in dirty
        ]
        skipped = len(null_rows) - len(repairable)

        print(
            f"{DATA_FILE}: {len(null_rows)} file(s) without a fingerprint, "
            f"{len(repairable)} repairable, {skipped} left alone"
        )
        if args.check:
            for _row_id, name in repairable[:10]:
                print(f"  would fill: {name}")
            if len(repairable) > 10:
                print(f"  ... and {len(repairable) - 10} more")
            return 0

        connection.executemany(
            "UPDATE file_fp SET fsha = ? WHERE id = ?",
            [(shas[name], row_id) for row_id, name in repairable],
        )
        connection.commit()
        remaining = connection.execute(
            "SELECT COUNT(*) FROM file_fp WHERE fsha IS NULL"
        ).fetchone()[0]
        print(f"repaired {len(repairable)} fingerprint(s); {remaining} still empty")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main())
