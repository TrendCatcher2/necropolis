"""Exhumer task 5.3: a full run over the demo site's story (front end v1 in 2023, v2 since 2024, v1 API still up).

The archive is the hand-written FakeArchive on example.com hosts and the demo site's own files, so nothing here
touches the network. The expected zombies are the v1 endpoints the current front end no longer references.
"""

from __future__ import annotations

import asyncio

from necropolis.exhumer import Target
from necropolis.exhumer.models import ExhumeResult
from necropolis.exhumer.run import ExhumeJob, run_exhume
from tests.archive_fake import FakeArchive, make_client, shop_history

TARGET = Target(host="shop.example.com", registrable_domain="example.com")


def exhume(archive: FakeArchive) -> ExhumeResult:
    client = make_client(archive)

    async def go() -> ExhumeResult:
        async with client:
            return await run_exhume(ExhumeJob(target=TARGET, client=client, heartbeat_s=9999.0))

    return asyncio.run(go())


def test_full_run_finds_the_zombie_v1_endpoints() -> None:
    result = exhume(FakeArchive(shop_history(), page_size=3))
    assert result.status == "complete"
    assert result.failed_phase is None
    assert result.scripts.picked >= 2
    assert result.scripts.mined >= 2
    assert result.scripts.failed == 0
    api = {e.key.path_template: e for e in result.endpoints if e.kind == "api"}

    # Only the v1 front end named these, and the current (v2) front end does not: zombie candidates.
    v1 = ("/api/v1/users/{id}", "/api/v1/status", "/api/v1/orders", "/api/v1/legacy-export", "/api/v1/debug/trace")
    for template in v1:
        assert api[template].zombie_candidate is True, template
    # The live v2 API is referenced by the current front end: not zombies.
    for template in ("/api/v2/session", "/api/v2/users/{id}", "/api/v2/orders"):
        assert api[template].zombie_candidate is False, template


def test_dating_comes_from_the_archive_and_the_scripts() -> None:
    result = exhume(FakeArchive(shop_history()))
    by_template = {e.key.path_template: e for e in result.endpoints}
    status = by_template["/api/v1/status"]
    assert status.first_seen.year == 2023
    assert status.last_seen.year == 2024
    assert status.sources == ("cdx", "js")  # archived on its own and named in the v1 script
    assert by_template["/api/v1/legacy-export"].sources == ("js",)  # never archived: only the old front end knew it
    # A concrete literal keeps its path; only `${...}` templates have none (Req 5.3).
    assert by_template["/api/v1/legacy-export"].example_path == "/api/v1/legacy-export"


def test_a_run_is_repeatable() -> None:
    first = exhume(FakeArchive(shop_history(), page_size=2))
    second = exhume(FakeArchive(shop_history(), page_size=7))
    assert first.endpoints == second.endpoints  # paging must not change the inventory
