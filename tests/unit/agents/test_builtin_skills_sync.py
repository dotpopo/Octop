"""The built-in skills are rewritten on every boot unless we check first.

Two megabytes across a hundred files land in every agent's workspace, and the
content is identical each time. Writing it again is what made the boot loop
slow; comparing first turns the write into a read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from octop.infra.agents.builtin_skills import _drop_unchanged


class _Workspace:
    def __init__(self, existing: dict[str, bytes]) -> None:
        self.existing = existing
        self.written: list[tuple[str, bytes]] = []

    async def adownload_bytes(self, path: str) -> bytes | None:
        return self.existing.get(path)

    async def aupload_many(self, pairs: list[tuple[str, bytes]]) -> None:
        self.written.extend(pairs)
        for path, data in pairs:
            self.existing[path] = data


async def _run(existing: dict[str, bytes], uploads: list[tuple[str, bytes]]) -> _Workspace:
    ws = _Workspace(existing)
    stale = await _drop_unchanged(ws, uploads)
    if stale:
        await ws.aupload_many(stale)
    return ws


@pytest.mark.asyncio
async def test_identical_files_are_not_rewritten() -> None:
    ws = await _run({"a/SKILL.md": b"same"}, [("a/SKILL.md", b"same")])
    assert ws.written == []


@pytest.mark.asyncio
async def test_changed_files_are_rewritten() -> None:
    ws = await _run({"a/SKILL.md": b"old"}, [("a/SKILL.md", b"new")])
    assert ws.written == [("a/SKILL.md", b"new")]


@pytest.mark.asyncio
async def test_missing_files_are_written() -> None:
    ws = await _run({}, [("a/SKILL.md", b"new")])
    assert ws.written == [("a/SKILL.md", b"new")]


@pytest.mark.asyncio
async def test_a_read_failure_writes_the_file() -> None:
    class _Broken(_Workspace):
        async def adownload_bytes(self, path: str) -> bytes | None:
            raise RuntimeError("read failed")

    ws = _Broken({})
    stale = await _drop_unchanged(ws, [("a/SKILL.md", b"new")])
    assert stale == [("a/SKILL.md", b"new")]


@pytest.mark.asyncio
async def test_the_real_builtin_set_is_skipped_when_present() -> None:
    """The packaged skills, copied once, must not be copied again."""
    from octop.infra.agents.builtin_skills import sync_octop_builtin_skills

    class _Ws:
        def __init__(self) -> None:
            self.files: dict[str, bytes] = {}
            self.uploads = 0
            self.backend = None
            self.workspace_dir = Path("/ws")
            self.backend = None
            self.workspace_dir = Path("/ws")

        async def amkdir(self, path: str) -> None:
            return None

        def system_rel(self, path: str) -> str:
            return path

        async def adownload_bytes(self, path: str) -> bytes | None:
            return self.files.get(path)

        async def aupload_many(self, pairs: list[tuple[str, bytes]]) -> None:
            self.uploads += 1
            for path, data in pairs:
                self.files[path] = data

        async def aexists(self, path: str) -> bool:
            return path in self.files

        async def adelete(self, path: str) -> None:
            self.files.pop(path, None)

    ws = _Ws()
    first = await sync_octop_builtin_skills(ws)
    assert first
    assert ws.uploads == 1
    written = len(ws.files)

    second = await sync_octop_builtin_skills(ws)
    assert second == first
    assert ws.uploads == 1, "identical skills were written again"
    assert len(ws.files) == written
