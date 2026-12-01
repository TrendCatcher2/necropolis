"""The Gravedigger agent file keeps its promises (wayback-mcp requirements 5.2 and 5.3)."""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
AGENT = REPO / ".kiro" / "agents" / "gravedigger.json"


def load() -> dict:
    return json.loads(AGENT.read_text(encoding="utf-8"))


def test_tools_are_limited_to_read_write_and_wayback_mcp() -> None:
    assert load()["tools"] == ["read", "write", "@wayback-mcp"]  # no shell, no web, no other server


def test_shell_and_web_are_denied_and_writes_are_allowed_only_under_reports() -> None:
    rules = load()["permissions"]["rules"]
    denied = {r["capability"] for r in rules if r["effect"] == "deny"}
    assert {"shell", "web_fetch", "web_search"} <= denied
    writes = [r for r in rules if r["capability"] == "fs_write" and r["effect"] == "allow"]
    assert [r["match"] for r in writes] == [["reports/**"]]


def test_the_server_is_the_same_one_registered_for_kiro() -> None:
    settings = json.loads((REPO / ".kiro" / "settings" / "mcp.json").read_text(encoding="utf-8"))
    mcp = settings["mcpServers"]["wayback-mcp"]
    server = load()["mcpServers"]["wayback-mcp"]
    assert (server["command"], server["args"]) == (mcp["command"], mcp["args"])


def test_the_prompt_file_exists_and_forbids_probing() -> None:
    prompt = load()["prompt"]
    assert prompt.startswith("file://./")
    text = (AGENT.parent / prompt.removeprefix("file://./")).read_text(encoding="utf-8")
    assert "Passive only" in text
    assert "reports/gravedigger-" in text
