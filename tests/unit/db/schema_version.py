"""Latest applied schema version, derived from the migration files.

Tests that assert "the database is fully migrated" must ask this instead of
writing a number. A pinned literal turns every new migration into a red test
that says nothing about the change being tested, and a permanently red suite
hides the failures that do matter.
"""

from __future__ import annotations

import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[3] / "src/octop/infra/db/migrations"


def latest_schema_version() -> int:
    versions = [
        int(match.group(1))
        for path in MIGRATIONS.iterdir()
        if (match := re.match(r"^(\d{3})_.*\.sql$", path.name))
        and not path.name.endswith(".pg.sql")
    ]
    return max(versions)


LATEST_SCHEMA_VERSION = latest_schema_version()
