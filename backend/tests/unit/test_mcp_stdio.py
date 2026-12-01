"""Smoke test: `python -m wayback_mcp` starts over stdio and lists its five tools (wayback-mcp task 4.2)."""

from __future__ import annotations

import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EXPECTED = {"cdx_search", "list_snapshots", "snapshot_text", "normalise_url", "endpoint_history"}
BACKEND = Path(__file__).resolve().parents[2]


async def test_stdio_server_lists_tools_and_normalises(tmp_path: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "wayback_mcp"],
        cwd=BACKEND,
        env={"NECROPOLIS_DB_PATH": str(tmp_path / "none.db")},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert {t.name for t in tools.tools} == EXPECTED
        # Offline tool: no network is needed, and no query value may come back.
        result = await session.call_tool("normalise_url", {"url": "https://example.com/api/v1/users/42?token=SECRET"})
        assert not result.isError
        assert "SECRET" not in str(result.content)
