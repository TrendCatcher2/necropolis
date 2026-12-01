"""The wait note must survive the next heartbeat: the graveyard page replaces its message on every progress event."""

from __future__ import annotations

import pytest

from necropolis.exhumer import Target
from necropolis.exhumer import run as run_module
from necropolis.exhumer.run import ExhumeJob, _Run
from necropolis.jobs import JobBus
from tests.archive_fake import FakeArchive, make_client

TARGET = Target(host="shop.example.com", registrable_domain="example.com")


def test_wait_note_repeats_on_each_heartbeat_until_the_backoff_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(run_module.time, "monotonic", lambda: now[0])
    bus = JobBus()
    job = ExhumeJob(target=TARGET, client=make_client(FakeArchive([])), bus=bus)
    run = _Run(job)
    with bus.subscribe(job.id) as queue:
        run.on_wait(8.0, 429)
        run.progress()  # a heartbeat one moment later
        now[0] += 3.0
        run.progress()  # and one 3 s on
        now[0] += 6.0
        run.progress()  # the backoff is over
        events = [queue.get_nowait().data for _ in range(4)]

    assert [e.get("waiting_s") for e in events] == [8.0, 8.0, 5.0, None]
    assert "Retrying in 8 s" in str(events[1]["message"])
    assert "Retrying in 5 s" in str(events[2]["message"])
    assert "message" not in events[3]
