"""FastMCP server over stdio. Tools are added in later tasks (2.x, 3.x); each result goes through `envelope`."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from necropolis.archive import (
    ArchiveClient,
    ArchiveError,
    ArchiveUnavailable,
    CdxQuery,
    CdxStats,
    SnapshotUnavailable,
    parse_timestamp,
)
from necropolis.normaliser import Rejected, normalise, redact_url
from wayback_mcp.envelope import MAX_BYTES, MAX_ROWS, NOTE, envelope

__all__ = ["MAX_BYTES", "MAX_ROWS", "NOTE", "envelope", "main", "mcp", "set_client"]

mcp = FastMCP("wayback-mcp")

CDX_MAX_LIMIT = 500
SNAPSHOTS_MAX_LIMIT = 200
SNAPSHOT_MAX_KB = 64

_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.\-]{0,251}[a-z0-9])?")
_MIME = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+\-]*/[a-z0-9*][a-z0-9!#$&^_.+\-]*")
_TEXT_TYPES = frozenset(
    {
        "application/json",
        "application/javascript",
        "application/x-javascript",
        "application/ecmascript",
        "application/xml",
        "application/xhtml+xml",
        "application/x-www-form-urlencoded",
        "application/yaml",
        "application/x-yaml",
        "application/graphql",
        "application/manifest+json",
        "application/ld+json",
        "application/rss+xml",
        "application/atom+xml",
        "application/soap+xml",
    }
)

_client: ArchiveClient | None = None


def set_client(client: ArchiveClient | None) -> None:
    """Use this `ArchiveClient` for all archive tools (tests inject one with a mock transport)."""
    global _client
    _client = client


def _get_client() -> ArchiveClient:
    global _client
    if _client is None:
        _client = ArchiveClient()  # the shared client: host restriction, rate limit, backoff
    return _client


def _check_limit(name: str, value: int, maximum: int) -> None:
    if isinstance(value, bool) or not 1 <= value <= maximum:
        raise ToolError(f"{name} must be 1-{maximum}")


def _check_year(name: str, value: int | None) -> None:
    if value is not None and (isinstance(value, bool) or not 1996 <= value <= 9999):
        raise ToolError(f"{name} must be a four-digit year from 1996")


def _is_text(content_type: str | None) -> bool:
    if not content_type:
        return False
    base = content_type.split(";", 1)[0].strip().lower()
    return base.startswith("text/") or base in _TEXT_TYPES or base.endswith(("+json", "+xml"))


def _row(row: Any) -> dict[str, Any]:
    return {
        "timestamp": row.timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "url": redact_url(row.original),  # parameter names only, never values (Requirement 1.2)
        "mimetype": row.mimetype,
        "status": row.status,
    }


async def _rows(query: CdxQuery, cap: int) -> tuple[list[dict[str, Any]], bool]:
    stats = CdxStats()
    try:
        rows = [_row(r) async for r in _get_client().cdx_rows(query, cap=cap, stats=stats)]
    except ArchiveUnavailable as exc:
        raise ToolError(f"the archive asked us to wait or is unavailable: {exc}") from exc
    except ArchiveError as exc:
        raise ToolError(f"archive error: {exc}") from exc
    return rows, stats.capped


@mcp.tool()
async def cdx_search(
    domain: str,
    scope: Literal["host", "domain"] = "host",
    year_from: int | None = None,
    year_to: int | None = None,
    status: int | None = None,
    mimetype: str | None = None,
    limit: int = 100,
) -> dict:
    """List archived URLs of a host or domain from the Wayback CDX index (query values removed)."""
    host = domain.strip().lower().rstrip(".")
    if not _HOST.fullmatch(host):
        raise ToolError("domain must be a bare host name such as demo.example")
    _check_limit("limit", limit, CDX_MAX_LIMIT)
    _check_year("year_from", year_from)
    _check_year("year_to", year_to)
    filters: list[str] = []
    if status is not None:
        if isinstance(status, bool) or not 100 <= status <= 599:
            raise ToolError("status must be 100-599")
        filters.append(f"statuscode:{status}")
    if mimetype is not None:
        mime = mimetype.strip().lower()
        if not _MIME.fullmatch(mime):
            raise ToolError("mimetype must look like type/subtype")
        filters.append(f"mimetype:{mime}")
    query = CdxQuery(
        url=host,
        match_type=scope,
        collapse_urlkey=True,
        filters=tuple(filters),
        limit=limit,
        from_year=year_from,
        to_year=year_to,
    )
    rows, capped = await _rows(query, limit)
    return envelope(rows, truncated=capped)


@mcp.tool()
async def list_snapshots(url: str, limit: int = 50) -> dict:
    """List capture timestamps of one URL in the Wayback Machine (the URL is only a lookup key)."""
    _check_limit("limit", limit, SNAPSHOTS_MAX_LIMIT)
    target = url.strip()
    if not target or any(c.isspace() for c in target):
        raise ToolError("url must be a non-empty URL without spaces")
    rows, capped = await _rows(CdxQuery(url=target, match_type="exact", limit=limit), limit)
    return envelope(rows, truncated=capped)


@mcp.tool()
async def snapshot_text(url: str, timestamp: str, max_kb: int = 32) -> dict:
    """Fetch the raw archived text of a URL near a timestamp (YYYYMMDDhhmmss). Text types only."""
    _check_limit("max_kb", max_kb, SNAPSHOT_MAX_KB)
    when = parse_timestamp(timestamp)
    if when is None:
        raise ToolError("timestamp must be 14 digits: YYYYMMDDhhmmss")
    target = url.strip()
    if not target or any(c.isspace() for c in target):
        raise ToolError("url must be a non-empty URL without spaces")
    limit_bytes = max_kb * 1024
    try:
        snap = await _get_client().snapshot(when, target, max_bytes=limit_bytes)
    except SnapshotUnavailable as exc:
        raise ToolError(f"snapshot unavailable: {exc.reason}") from exc
    except ArchiveUnavailable as exc:
        raise ToolError(f"the archive asked us to wait or is unavailable: {exc}") from exc
    except ArchiveError as exc:
        raise ToolError(f"archive error: {exc}") from exc
    if not _is_text(snap.content_type):
        raise ToolError(f"snapshot is not a text type ({snap.content_type or 'unknown'}); content not returned")
    text = snap.body[:limit_bytes].decode("utf-8", errors="replace")
    return envelope(
        {
            "url": snap.url,
            "timestamp": snap.timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "content_type": snap.content_type,
            "text": text,
        },
        truncated=snap.truncated,
    )


@mcp.tool()
def normalise_url(url: str) -> dict:
    """Return the endpoint key (host, port, path_template, crypt) of a URL, or why it was rejected. Pure; no network."""
    result = normalise(url)
    if isinstance(result, Rejected):
        return envelope({"rejected": result.reason})
    return envelope({"key": result.key.model_dump()})


HISTORY_MAX_LIMIT = 500
_NO_DB_NOTE = "run an exhume in the app first"
# Only these stored autopsy columns are ever returned (Requirement 4.2).
_AUTOPSY_COLUMNS = (
    "run_id",
    "host",
    "path_template",
    "crypt",
    "outcome",
    "status",
    "signals",
    "signal_names",
    "created_at",
)


def _db_path() -> Path:
    return Path(os.environ.get("NECROPOLIS_DB_PATH", "data/necropolis.db"))


def _open_ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


@mcp.tool()
def endpoint_history(domain: str, template: str | None = None, limit: int = 100) -> dict:
    """Return stored Necropolis endpoint records and autopsies for a host (and its subdomains) from the local DB."""
    host = domain.strip().lower().rstrip(".")
    if not _HOST.fullmatch(host):
        raise ToolError("domain must be a bare host name such as demo.example")
    _check_limit("limit", limit, HISTORY_MAX_LIMIT)
    path = _db_path()
    if not path.is_file():
        return envelope({"endpoints": [], "autopsies": [], "info": _NO_DB_NOTE})
    like = "%." + host.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    where = "(e.host = ? OR e.host LIKE ? ESCAPE '\\')"
    args: list[Any] = [host, like]
    if template is not None:
        where += " AND e.path_template = ?"
        args.append(template)
    try:
        conn = _open_ro(path)
    except sqlite3.Error:
        return envelope({"endpoints": [], "autopsies": [], "info": _NO_DB_NOTE})
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "endpoints" not in tables or "exhume_runs" not in tables:
            return envelope({"endpoints": [], "autopsies": [], "info": _NO_DB_NOTE})
        endpoints: list[dict[str, Any]] = []
        for r in conn.execute(
            "SELECT e.run_id, e.record, r.started_at FROM endpoints e JOIN exhume_runs r ON r.id = e.run_id "  # noqa: S608 - where clause built from fixed fragments, values bound with ?
            f"WHERE {where} ORDER BY r.started_at DESC, e.key_json LIMIT ?",
            [*args, limit + 1],
        ):
            try:
                record = json.loads(r["record"])
            except ValueError:
                continue
            endpoints.append({"run_id": r["run_id"], "run_started_at": r["started_at"], "record": record})
        autopsies: list[dict[str, Any]] = []
        if "autopsies" in tables:
            have = {r["name"] for r in conn.execute("PRAGMA table_info(autopsies)")}
            cols = [c for c in _AUTOPSY_COLUMNS if c in have]
            if cols and {"host"} <= have:
                col_sql = ", ".join(f'"{c}"' for c in cols)
                sql = (
                    f"SELECT {col_sql} FROM autopsies "  # noqa: S608 - columns from allow-list, values bound with ?
                    "WHERE (\"host\" = ? OR \"host\" LIKE ? ESCAPE '\\')"
                )
                a: list[Any] = [host, like]
                if template is not None and "path_template" in have:
                    sql += ' AND "path_template" = ?'
                    a.append(template)
                for r in conn.execute(sql + " LIMIT ?", [*a, limit + 1]):
                    autopsies.append({c: r[c] for c in cols})
    except sqlite3.Error as exc:
        raise ToolError("the Necropolis database could not be read") from exc
    finally:
        conn.close()
    cut = len(endpoints) > limit or len(autopsies) > limit
    return envelope({"endpoints": endpoints[:limit], "autopsies": autopsies[:limit]}, truncated=cut)


def main() -> None:
    mcp.run(transport="stdio")
