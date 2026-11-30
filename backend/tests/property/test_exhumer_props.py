"""Correctness properties of .kiro/specs/exhumer/design.md.

Property 1: Exhumer is passive (this file).
Properties 2-6: to be added in subsequent tasks.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from necropolis.archive import ArchiveClient, ArchiveHostViolation
from necropolis.archive.client import ARCHIVE_HOST
from necropolis.exhumer.models import Target
from necropolis.exhumer.run import ExhumeJob, run_exhume
from tests.archive_fake import FakeTime

# ---------------------------------------------------------------------------
# Shared Hypothesis strategies
# ---------------------------------------------------------------------------

_LOWER_ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"
_LETTERS = "abcdefghijklmnopqrstuvwxyz"
_labels = st.text(_LOWER_ALNUM + "-", min_size=1, max_size=12).filter(lambda s: s[0] != "-" and s[-1] != "-")


@st.composite
def _hostile_domains(draw: st.DrawFn) -> str:
    """A valid registrable domain that is NOT web.archive.org.

    Uses .com, .net, .org and .io: all on the Public Suffix List so the normaliser accepts them,
    but none of them is web.archive.org.
    """
    tld = draw(st.sampled_from(["com", "net", "org", "io"]))
    label = draw(_labels)
    candidate = f"{label}.{tld}"
    if candidate == "archive.org":  # archive.org is not web.archive.org, but skip it to be clear
        return "hostile-domain.com"
    return candidate


@st.composite
def _hostile_url(draw: st.DrawFn) -> str:
    """An absolute https URL on a non-archive registrable domain."""
    domain = draw(_hostile_domains())
    path_parts = draw(st.lists(st.text(_LOWER_ALNUM + "-", min_size=1, max_size=10), min_size=1, max_size=4))
    path = "/api/" + "/".join(path_parts)
    return f"https://{domain}{path}"


@st.composite
def _hostile_js_body(draw: st.DrawFn) -> str:
    """A JS snippet containing absolute URLs on arbitrary non-archive hosts, fetch() context.

    The miner only keeps paths whose registrable domain matches the target, so this tests
    that none of these "hostile" URLs trigger real HTTP requests.
    """
    urls = draw(st.lists(_hostile_url(), min_size=1, max_size=10))
    lines = []
    for url in urls:
        style = draw(st.sampled_from(["fetch", "axios", "get", "post", "url"]))
        if style == "fetch":
            lines.append(f'fetch("{url}")')
        elif style == "axios":
            lines.append(f'axios.get("{url}")')
        elif style == "get":
            lines.append(f'client.get("{url}")')
        elif style == "post":
            lines.append(f'client.post("{url}")')
        else:
            lines.append(f'url: "{url}"')
        # Also embed as a template literal with an interpolation (Req 4.4)
        lines.append(f"fetch(`{url}/${{userId}}/data`)")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Recording transport for the passivity test
# ---------------------------------------------------------------------------

HEADER = ["timestamp", "original", "mimetype", "statuscode"]

# The target domain used for the entire test: a real registrable domain that the
# normaliser accepts and that the fake archive can answer for.
_TARGET_HOST = "shop.example.com"
_TARGET = Target(host=_TARGET_HOST, registrable_domain="example.com", scope="host")


def _cdx_response(rows: list[list[str]], resume_key: str | None = None) -> httpx.Response:
    """A minimal CDX JSON response, gzip-compressed, optionally with a resume key."""
    data: list[list[str]] = [HEADER, *rows]
    if resume_key is not None:
        data += [[], [resume_key]]
    body = gzip.compress(json.dumps(data).encode())
    return httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(body))


def _snapshot_response(body: bytes) -> httpx.Response:
    from email.utils import format_datetime

    when = datetime(2023, 1, 10, 10, 16, 36, tzinfo=UTC)
    headers = {
        "Content-Type": "application/javascript",
        "Memento-Datetime": format_datetime(when, usegmt=True),
    }
    return httpx.Response(200, headers=headers, stream=httpx.ByteStream(body))


class RecordingTransport(httpx.AsyncBaseTransport):
    """Answers every CDX and snapshot request with minimal synthetic data, and records every URL seen.

    The JS body injected into snapshot responses is configurable so hostile external URLs can be tested.
    """

    def __init__(self, js_body: str = "") -> None:
        self.requested_urls: list[str] = []
        self._js_body = js_body.encode("utf-8")

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        # Record the full URL *before* any filtering - we want to prove the guard fires before this.
        self.requested_urls.append(str(request.url))
        path = request.url.path

        if path == "/cdx/search/cdx":
            # Return one minimal CDX row (a script on the target host) so the pipeline
            # advances into the JS-mining phase where hostile URLs would be constructed.
            ts = "20230110101636"
            script_url = f"https://{_TARGET_HOST}/static/app.js"
            return _cdx_response([[ts, script_url, "application/javascript", "200"]])

        if path.startswith("/web/") and "id_" in path:
            return _snapshot_response(self._js_body)

        # Root-page fetch: return a minimal HTML page with no <script> tags so the
        # frontend phase completes quickly without spawning more snapshot requests.
        if (path.startswith("/web/") and path.endswith("id_/")) or "/web/-3" in path:
            return httpx.Response(200, stream=httpx.ByteStream(b""))

        # CDX query for the newest root page (negative limit)
        # Return empty so the frontend phase skips gracefully.
        return _cdx_response([])

    async def aclose(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Property 1: Exhumer is passive
# Validates: Requirements 3.4; safety rule 1
# ---------------------------------------------------------------------------


# Feature: exhumer, Property 1: Exhumer is passive
# Validates: Req exhumer:3.4; safety rule 1
@given(js_body=_hostile_js_body())
@settings(suppress_health_check=[HealthCheck.too_slow])
def test_every_request_goes_to_the_archive_only(js_body: str) -> None:
    """For any generated CDX data and JS bodies (including absolute URLs to arbitrary hosts),
    every request the exhumer makes goes to web.archive.org and nowhere else.

    **Validates: Requirements 3.4**
    """
    asyncio.run(_run_passivity_check(js_body))


async def _run_passivity_check(js_body: str) -> None:
    transport = RecordingTransport(js_body=js_body)
    fake_time = FakeTime()

    client = ArchiveClient(
        transport=transport,
        rps=1.0,
        sleep=fake_time.sleep,
        clock=fake_time.clock,
    )
    job = ExhumeJob(
        target=_TARGET,
        client=client,
        heartbeat_s=9999.0,  # suppress heartbeat tasks from slowing the test
    )
    async with client:
        await run_exhume(job)

    # Every URL the transport recorded must be on web.archive.org.
    for raw_url in transport.requested_urls:
        host = urlsplit(raw_url).hostname or ""
        assert host == ARCHIVE_HOST, (
            f"Exhumer sent a request to {host!r} instead of {ARCHIVE_HOST!r}.\n"
            f"Full URL: {raw_url}\n"
            f"JS body that triggered it:\n{js_body[:500]}"
        )


# ---------------------------------------------------------------------------
# Unit test: the transport guard raises ArchiveHostViolation for every non-archive host
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/",
        "https://evil.com/api/v1/users",
        "http://web.archive.org/web/20230101000000id_/https://example.com/",  # http, not https
        "https://web.archive.org.evil.com/",
        "https://127.0.0.1/",
        "https://archive.org/",
    ],
)
def test_transport_guard_raises_for_non_archive_hosts(url: str) -> None:
    """The _ArchiveOnly transport refuses requests to any host other than web.archive.org."""
    from necropolis.archive.client import _ArchiveOnly

    inner_requests: list[httpx.Request] = []

    async def _run() -> None:
        guard = _ArchiveOnly(httpx.MockTransport(lambda r: inner_requests.append(r) or httpx.Response(200)))
        with pytest.raises(ArchiveHostViolation):
            await guard.handle_async_request(httpx.Request("GET", url))

    asyncio.run(_run())
    # The guard must have blocked the request before it reached the inner transport.
    assert inner_requests == [], f"Request for {url!r} leaked past the host guard"


def test_transport_guard_allows_archive_host() -> None:
    """The _ArchiveOnly transport forwards requests to web.archive.org."""
    from necropolis.archive.client import _ArchiveOnly

    sent: list[httpx.Request] = []

    async def _run() -> None:
        guard = _ArchiveOnly(
            httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200, stream=httpx.ByteStream(b"ok")))
        )
        response = await guard.handle_async_request(
            httpx.Request("GET", f"https://{ARCHIVE_HOST}/cdx/search/cdx?url=example.com")
        )
        assert response.status_code == 200

    asyncio.run(_run())
    assert len(sent) == 1


# ---------------------------------------------------------------------------
# Properties 2-6 (design.md "Correctness Properties"). Written 2026-11-30 with Claude Code, not in Kiro.
# ---------------------------------------------------------------------------

from datetime import timedelta  # noqa: E402

from necropolis.exhumer.aggregate import aggregate  # noqa: E402
from necropolis.exhumer.captures import cdx_captures  # noqa: E402
from necropolis.exhumer.miner import mine_js  # noqa: E402
from necropolis.exhumer.models import Capture, FrontendRef  # noqa: E402
from necropolis.exhumer.scripts import ScriptCandidate, pick_scripts  # noqa: E402
from necropolis.normaliser import EndpointKey, Normalised, normalise, registrable_domain  # noqa: E402
from tests.archive_fake import FakeArchive, FakeCapture, make_client  # noqa: E402

SHOP = "https://shop.example.com"
URL_POOL = [
    f"{SHOP}/api/v1/users/1",
    f"{SHOP}/api/v1/users/2",
    f"{SHOP}/api/v1/status",
    f"{SHOP}/api/v2/orders",
    f"{SHOP}/api/v2/session",
    f"{SHOP}/static/app.js",
    f"{SHOP}/static/style.css",
]
EPOCH = datetime(2020, 1, 1, tzinfo=UTC)
instants = st.integers(0, 2000).map(lambda days: EPOCH + timedelta(days=days))


def _endpoint(url: str) -> Normalised:
    result = normalise(url, mimetype="application/json")
    assert isinstance(result, Normalised)
    return result


@st.composite
def captures_st(draw: st.DrawFn) -> Capture:
    first = draw(instants)
    return Capture(
        endpoint=_endpoint(draw(st.sampled_from(URL_POOL))),
        first_seen=first,
        last_seen=first + timedelta(days=draw(st.integers(0, 400))),
        count=draw(st.integers(1, 50)),
        status=draw(st.sampled_from([200, 301, 404, None])),
        mimetype=draw(st.sampled_from(["application/json", "text/html", None])),
    )


@st.composite
def refs_st(draw: st.DrawFn) -> FrontendRef:
    script = _endpoint(f"{SHOP}/static/app.js")
    return FrontendRef(
        endpoint=_endpoint(draw(st.sampled_from(URL_POOL))), script_key=script.key, seen_at=draw(instants)
    )


observations = st.tuples(st.lists(captures_st(), max_size=12), st.lists(refs_st(), max_size=8))


@given(observations, st.randoms(use_true_random=False))
def test_property_3_dating_is_order_independent_and_correct(
    data: tuple[list[Capture], list[FrontendRef]], rnd: object
) -> None:
    captures, refs = data
    shuffled_c, shuffled_r = list(captures), list(refs)
    rnd.shuffle(shuffled_c)  # type: ignore[attr-defined]
    rnd.shuffle(shuffled_r)  # type: ignore[attr-defined]
    records = aggregate(captures, refs)
    assert records == aggregate(shuffled_c, shuffled_r)
    for record in records:
        mine = [c for c in captures if c.endpoint.key == record.key]
        mine_refs = [r for r in refs if r.endpoint.key == record.key]
        assert record.first_seen == min([c.first_seen for c in mine] + [r.seen_at for r in mine_refs])
        assert record.last_seen == max([c.last_seen for c in mine] + [r.seen_at for r in mine_refs])
        assert record.capture_count == sum(c.count for c in mine)


@given(observations, observations)
def test_property_4_more_history_never_shrinks_the_inventory(
    a: tuple[list[Capture], list[FrontendRef]], b: tuple[list[Capture], list[FrontendRef]]
) -> None:
    before = {record.key: record for record in aggregate(*a)}
    after = {record.key: record for record in aggregate(a[0] + b[0], a[1] + b[1])}
    assert before.keys() <= after.keys()
    for key, record in before.items():
        assert after[key].first_seen <= record.first_seen
        assert after[key].last_seen >= record.last_seen


OFF_SITE_HOSTS = [
    "cdn.example.org",
    "evil-example.com",
    "example.com.attacker.net",
    "other-site.net",
    "shop.example.org",
]


@given(
    st.lists(
        st.tuples(st.sampled_from(["shop.example.com", "api.example.com", *OFF_SITE_HOSTS]), st.integers(0, 9)),
        max_size=20,
    )
)
def test_property_5_js_mining_stays_on_the_targets_site(urls: list[tuple[str, int]]) -> None:
    target = Target(host="shop.example.com", registrable_domain="example.com")
    text = "\n".join(f'fetch("https://{host}/api/v1/items/{n}");' for host, n in urls)
    for endpoint in mine_js(text, "https://shop.example.com/static/app.js", target):
        assert registrable_domain(endpoint.key.host) == target.registrable_domain


def _candidate(key_path: str, when: datetime, *, current: bool = False) -> ScriptCandidate:
    key = EndpointKey(host="shop.example.com", port=None, path_template=key_path, crypt="unversioned")
    return ScriptCandidate(
        key=key,
        timestamp=when,
        url=f"https://shop.example.com{key_path}",
        url_sha256=hashlib.sha256(key_path.encode()).hexdigest(),
        base_host="shop.example.com",
        current=current,
    )


@given(
    st.lists(st.tuples(st.integers(0, 120), instants, st.booleans()), min_size=0, max_size=300),
    st.integers(1, 60),
)
def test_property_6_script_limits_hold(items: list[tuple[int, datetime, bool]], limit: int) -> None:
    candidates = [_candidate(f"/static/s{n}.js", when, current=cur) for n, when, cur in items]
    picked = pick_scripts(candidates, limit)
    assert len(picked) <= limit
    assert len({(c.key, c.timestamp) for c in picked}) == len(picked)
    if len(picked) < limit:  # nothing was dropped for room: each script's newest and oldest are in
        by_key: dict[EndpointKey, list[datetime]] = {}
        for c in candidates:
            by_key.setdefault(c.key, []).append(c.timestamp)
        got = {(c.key, c.timestamp) for c in picked}
        for key, times in by_key.items():
            assert (key, max(times)) in got
            assert (key, min(times)) in got


def test_property_6_a_gzip_bomb_is_cut_at_two_mebibytes() -> None:
    """The fake serves a 40 MiB body gzip-compressed (about 40 KB on the wire); the client stops at 2 MiB decoded."""
    from necropolis.archive import SNAPSHOT_MAX_BYTES

    url = f"{SHOP}/static/bomb.js"
    archive = FakeArchive([FakeCapture(url, "20240101000000", b"a" * (40 * 1024 * 1024), "application/javascript")])
    client = make_client(archive)
    snapshot = asyncio.run(client.snapshot(datetime(2024, 1, 1, tzinfo=UTC), url))
    assert len(snapshot.body) <= SNAPSHOT_MAX_BYTES == 2 * 1024 * 1024


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.integers(1, 40), st.integers(1, 12), st.integers(1, 60))
def test_property_2_paging_collects_every_row_exactly_once(rows: int, page_size: int, cap: int) -> None:
    target = Target(host="shop.example.com", registrable_domain="example.com")
    history = [
        FakeCapture(f"{SHOP}/api/v1/item{n:03d}", "20240101000000", b"{}", "application/json") for n in range(rows)
    ]
    archive = FakeArchive(history, page_size=page_size)
    client = make_client(archive)

    async def collect() -> list[str]:
        return [row.original async for row in cdx_captures(client, target, cap=cap)]

    got = asyncio.run(collect())
    expected = [c.url for c in archive.captures][:cap]
    assert got == expected  # each row once, in order, stopping at the cap
    assert len(set(got)) == len(got)
