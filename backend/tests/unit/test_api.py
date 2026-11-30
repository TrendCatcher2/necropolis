"""The HTTP API: jobs, SSE, errors, the demo graveyard. The archive is the FakeArchive: no network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from necropolis.api import create_app
from tests.archive_fake import FakeArchive, make_client, shop_history


@pytest.fixture
def client(tmp_path: Path):  # type: ignore[no-untyped-def]
    archive = FakeArchive(shop_history(), page_size=3)
    app = create_app(db_path=tmp_path / "t.db", client_factory=lambda conn: make_client(archive))
    with TestClient(app) as c:
        c.archive = archive  # type: ignore[attr-defined]
        yield c


def sse_events(text: str) -> list[tuple[str, dict[str, object]]]:
    out = []
    for block in text.split("\n\n"):
        lines = [line for line in block.splitlines() if not line.startswith(":")]
        if len(lines) == 2:
            out.append((lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: "))))
    return out


def test_an_exhume_job_streams_progress_and_ends_with_the_result(client: TestClient) -> None:
    started = client.post("/api/exhume", json={"domain": "shop.example.com"})
    assert started.status_code == 202
    job_id = started.json()["job_id"]
    with client.stream("GET", f"/api/jobs/{job_id}/events") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        events = sse_events("".join(response.iter_text()))
    kinds = [kind for kind, _ in events]
    assert kinds[-1] == "done"
    assert "endpoint" in kinds
    final = events[-1][1]
    assert final["state"] == "done"
    zombies = {
        e["key"]["path_template"]  # type: ignore[index]
        for e in final["result"]["endpoints"]  # type: ignore[index]
        if e["zombie_candidate"]
    }
    assert "/api/v1/legacy-export" in zombies
    assert "/api/v2/session" not in zombies


def test_job_state_matches_after_the_stream(client: TestClient) -> None:
    job_id = client.post("/api/exhume", json={"domain": "shop.example.com"}).json()["job_id"]
    with client.stream("GET", f"/api/jobs/{job_id}/events") as response:
        "".join(response.iter_text())
    state = client.get(f"/api/jobs/{job_id}").json()
    assert state["state"] == "done"
    assert state["result"]["status"] == "complete"


@pytest.mark.parametrize(
    ("domain", "code"),
    [
        ("", "empty"),
        ("localhost", "localhost"),
        ("10.0.0.1", "ip_address"),
        ("co.uk", "public_suffix"),
        ("com", "single_label"),
    ],
)
def test_an_invalid_domain_is_a_422_with_a_plain_message(client: TestClient, domain: str, code: str) -> None:
    response = client.post("/api/exhume", json={"domain": domain})
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == code
    assert body["message"]
    assert client.archive.requests == []  # type: ignore[attr-defined]  # nothing was sent anywhere


def test_unknown_job_and_unknown_route_use_the_error_shape(client: TestClient) -> None:
    for url in ("/api/jobs/nope", "/api/nothing-here"):
        response = client.get(url)
        assert response.status_code == 404
        assert set(response.json()["error"]) == {"code", "message"}


def test_the_demo_graveyard_makes_no_request_to_the_archive(client: TestClient) -> None:
    body = client.get("/api/demo").json()
    assert body["demo"] is True
    assert body["result"]["status"] == "complete"
    assert any(e["zombie_candidate"] for e in body["result"]["endpoints"])
    assert client.archive.requests == []  # type: ignore[attr-defined]


def test_the_page_is_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "Necropolis" in response.text


def test_unknown_fields_are_refused(client: TestClient) -> None:
    assert client.post("/api/exhume", json={"domain": "shop.example.com", "extra": 1}).status_code == 422
