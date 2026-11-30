"""Correctness properties of .kiro/specs/wayback-mcp/design.md (Properties 1, 2 and 3)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from mcp.server.fastmcp.exceptions import ToolError

import wayback_mcp.server as server
from tests.archive_fake import FakeArchive, FakeCapture, FakeTime, make_client
from wayback_mcp.envelope import MAX_BYTES, MAX_ROWS, NOTE, envelope

ARCHIVE_HOST = "web.archive.org"


@pytest.fixture(autouse=True)
def _reset_client() -> Iterator[None]:
    yield
    server.set_client(None)


def _run_tools(archive: FakeArchive, attempted: list[str], calls: list) -> list[object]:
    """Run each tool call against a client on the fake archive; tool errors are fine, nothing else is."""
    client = make_client(archive, time=FakeTime(), on_request=lambda r: attempted.append(r.url.host))
    server.set_client(client)
    outputs: list[object] = []

    async def go() -> None:
        try:
            for fn, kwargs in calls:
                with contextlib.suppress(ToolError):
                    outputs.append(await fn(**kwargs))
        finally:
            await client.aclose()

    asyncio.run(go())
    return outputs


_hosts = st.one_of(
    st.sampled_from(["evil.test", "169.254.169.254", "localhost", "demo.example.com", "web.archive.org.evil.test"]),
    st.from_regex(r"[a-z][a-z0-9\-]{0,20}(\.[a-z]{2,6}){1,2}", fullmatch=True),
)
_urls = st.one_of(
    st.builds(
        lambda scheme, host, port, path, query: f"{scheme}://{host}{port}{path}{query}",
        st.sampled_from(["http", "https", "ftp", "file"]),
        _hosts,
        st.sampled_from(["", ":8080", ":22"]),
        st.from_regex(r"(/[A-Za-z0-9_.~-]{0,10}){0,4}", fullmatch=True),
        st.from_regex(r"(\?[a-z]{1,5}=[A-Za-z0-9]{0,10}){0,2}", fullmatch=True),
    ),
    st.text(max_size=60),
)
_stamps = st.one_of(
    st.from_regex(r"20[0-2][0-9](0[1-9]|1[0-2])(0[1-9]|1[0-9]|2[0-8])[0-2][0-9][0-5][0-9][0-5][0-9]", fullmatch=True),
    st.text(max_size=20),
)
_small = st.one_of(st.none(), st.integers(-5, 10_000))
_calls = st.one_of(
    st.fixed_dictionaries(
        {
            "domain": st.one_of(_hosts, _urls, st.text(max_size=40)),
            "scope": st.sampled_from(["host", "domain"]),
            "year_from": st.one_of(st.none(), st.integers(1990, 2030)),
            "year_to": st.one_of(st.none(), st.integers(1990, 2030)),
            "status": _small,
            "mimetype": st.one_of(st.none(), st.sampled_from(["text/html", "bad", "a/b"]), st.text(max_size=15)),
            "limit": st.integers(-1, 600),
        }
    ).map(lambda kw: (server.cdx_search, kw)),
    st.fixed_dictionaries({"url": _urls, "limit": st.integers(-1, 250)}).map(lambda kw: (server.list_snapshots, kw)),
    st.fixed_dictionaries({"url": _urls, "timestamp": _stamps, "max_kb": st.integers(0, 70)}).map(
        lambda kw: (server.snapshot_text, kw)
    ),
    st.fixed_dictionaries({"url": _urls}).map(lambda kw: (server.normalise_url, kw)),
)


async def _await(fn, **kwargs):  # normalise_url is a plain function
    result = fn(**kwargs)
    return await result if asyncio.iscoroutine(result) else result


def _wrap(call: tuple) -> tuple:
    fn, kwargs = call
    return (lambda **kw: _await(fn, **kw)), kwargs


@settings(max_examples=60, deadline=None)
@given(calls=st.lists(_calls, min_size=1, max_size=6), hostile=st.booleans())
def test_server_is_passive(calls: list, hostile: bool) -> None:
    """**Property 1: The server is passive**

    **Validates: Requirements 2.1, 2.2, 2.3**
    """
    base = "https://demo.example.com"
    archive = FakeArchive(
        [FakeCapture(f"{base}/a", "20230110101636", b"x"), FakeCapture(f"{base}/b?k=v", "20240301120000", b"y")],
        hostile=hostile,
    )
    attempted: list[str] = []
    _run_tools(archive, attempted, [_wrap(c) for c in calls])

    # every request the client attempted, and every one that reached the transport, targets the archive
    assert set(attempted) <= {ARCHIVE_HOST}
    assert archive.hosts_requested() <= {ARCHIVE_HOST}


def test_server_module_imports_no_probing_code() -> None:
    """Requirements 2.1, 2.2: the server never imports netguard, ownership or prober."""
    import ast

    tree = ast.parse(Path(server.__file__).read_text())
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
            imported += [f"{node.module}.{a.name}" for a in node.names]
    for name in imported:
        assert not re.search(r"netguard|ownership|prober", name), name


_secret = st.from_regex(r"[a-z0-9]{12,24}", fullmatch=True).map(lambda v: f"zq{v}")
_param = st.sampled_from(["token", "id", "q", "session", "redirect"])


@settings(max_examples=60, deadline=None)
@given(
    rows=st.lists(
        st.tuples(
            st.from_regex(r"/[a-z]{1,8}", fullmatch=True),
            st.lists(st.tuples(_param, _secret), min_size=1, max_size=3),
        ),
        min_size=1,
        max_size=8,
    )
)
def test_no_query_values_leave_the_server(rows: list) -> None:
    """**Property 2: No query values leave the server**

    **Validates: Requirements 1.2**
    """
    captures = []
    secrets: set[str] = set()
    for i, (path, params) in enumerate(rows):
        query = "&".join(f"{n}={v}" for n, v in params)
        secrets |= {v for _, v in params}
        captures.append(FakeCapture(f"https://demo.example.com{path}?{query}", f"2023010110{i:04d}", b"x"))
    archive = FakeArchive(captures, hostile=True)  # list_snapshots gets every row whatever it asks for

    calls = [
        (server.cdx_search, {"domain": "demo.example.com"}),
        (server.cdx_search, {"domain": "demo.example.com", "scope": "domain"}),
        (server.list_snapshots, {"url": "https://demo.example.com/x"}),
    ]
    outputs = _run_tools(archive, [], calls)
    assert len(outputs) == 3
    assert any(o["data"] for o in outputs)  # something was listed, so the check is not vacuous
    text = json.dumps(outputs, ensure_ascii=False)
    for secret in secrets:
        assert secret not in text

_text = st.text(max_size=3000)
_row = st.one_of(
    _text,
    st.integers(),
    st.fixed_dictionaries({"url": _text, "status": st.integers(100, 599)}),
)
_rows = st.one_of(
    st.lists(_row, max_size=1200),
    st.lists(st.integers(), min_size=MAX_ROWS, max_size=MAX_ROWS + 50),
    st.lists(_text, min_size=1, max_size=100),
)
_scalar = st.one_of(st.none(), st.booleans(), st.integers(), st.text(max_size=100))
_data = st.one_of(
    _rows,
    st.text(max_size=200_000),
    st.dictionaries(st.sampled_from(["rows", "text", "note", "count"]), st.one_of(_rows, _text, _scalar), max_size=4),
)


def _size(value: object) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))


def _row_counts(data: object) -> list[int]:
    if isinstance(data, list):
        return [len(data)]
    if isinstance(data, dict):
        return [len(v) for v in data.values() if isinstance(v, list)]
    return []


@settings(max_examples=100, deadline=None)
@given(data=_data, truncated=st.booleans())
def test_every_result_is_enveloped_and_bounded(data: object, truncated: bool) -> None:
    """**Property 3: Every result is enveloped and bounded**

    **Validates: Requirements 3.1, 3.2**
    """
    original_size = _size(
        {"untrusted_archived_content": True, "note": NOTE, "truncated": truncated, "data": data}
    )
    original_rows = _row_counts(data)

    result = envelope(data, truncated)

    # 3.1: enveloped
    assert result["untrusted_archived_content"] is True
    assert result["note"]
    assert set(result) == {"untrusted_archived_content", "note", "truncated", "data"}

    # 3.2: bounded
    assert _size(result) <= MAX_BYTES
    assert all(n <= MAX_ROWS for n in _row_counts(result["data"]))

    # truncated is set correctly
    exceeded = original_size > MAX_BYTES or any(n > MAX_ROWS for n in original_rows)
    if exceeded:
        assert result["truncated"] is True
    else:
        assert result["truncated"] is truncated
        assert result["data"] == data  # nothing cut, nothing changed
    if truncated:
        assert result["truncated"] is True


def test_envelope_cuts_501_rows_to_500() -> None:
    result = envelope(list(range(501)))
    assert len(result["data"]) == MAX_ROWS
    assert result["truncated"] is True


def test_envelope_small_result_untouched() -> None:
    result = envelope([1, 2, 3])
    assert result["data"] == [1, 2, 3]
    assert result["truncated"] is False


@pytest.fixture(scope="module")
def migrated_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A temporary migrated SQLite file with a few runs and endpoints, closed (WAL checkpointed) before use."""
    from necropolis.db import connect

    path = tmp_path_factory.mktemp("mcp-db") / "necropolis.db"
    conn = connect(path)
    for i, host in enumerate(["demo.example.com", "api.demo.example.com", "other.test"]):
        run_id = f"run{i}"
        conn.execute(
            "INSERT INTO exhume_runs "
            "(id, host, scope, status, capped, dating, rejected, scripts, started_at, finished_at) "
            "VALUES (?, ?, 'host', 'complete', 0, 'x', '{}', '{}', ?, ?)",
            (run_id, host, f"2024-01-0{i + 1}T00:00:00Z", f"2024-01-0{i + 1}T00:01:00Z"),
        )
        for j in range(3):
            template = f"/api/v{j}/users/{{id}}"
            conn.execute(
                "INSERT INTO endpoints (run_id, key_json, host, path_template, crypt, kind, zombie_candidate, record) "
                "VALUES (?, ?, ?, ?, 'api', 'api', NULL, ?)",
                (run_id, f"[{j}]", host, template, json.dumps({"host": host, "path_template": template})),
            )
    conn.commit()
    conn.close()
    return path


_history_hosts = st.one_of(
    st.sampled_from(["demo.example.com", "api.demo.example.com", "other.test", "missing.example", "bad host!", ""]),
    st.text(max_size=30),
)
_history_calls = st.fixed_dictionaries(
    {
        "domain": _history_hosts,
        "template": st.one_of(st.none(), st.sampled_from(["/api/v0/users/{id}", "/nope"]), st.text(max_size=30)),
        "limit": st.integers(-1, 600),
    }
)


@settings(max_examples=60, deadline=None)
@given(calls=st.lists(_history_calls, min_size=1, max_size=6))
def test_database_is_never_modified(migrated_db: Path, calls: list) -> None:
    """**Property 4: The database is never modified**

    **Validates: Requirements 4.1**
    """
    import hashlib

    def digest() -> str:
        return hashlib.sha256(migrated_db.read_bytes()).hexdigest()

    before = digest()
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("NECROPOLIS_DB_PATH", str(migrated_db))
        for kwargs in calls:
            # invalid arguments are rejected, still must not touch the file
            with contextlib.suppress(ToolError):
                server.endpoint_history(**kwargs)
    assert digest() == before


def test_endpoint_history_reads_the_seeded_db(migrated_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards Property 4 against passing vacuously: the tool does read rows from the temporary DB."""
    monkeypatch.setenv("NECROPOLIS_DB_PATH", str(migrated_db))
    result = server.endpoint_history("demo.example.com")
    assert len(result["data"]["endpoints"]) == 6  # demo.example.com and api.demo.example.com
