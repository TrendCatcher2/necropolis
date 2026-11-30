"""FastAPI app (tech.md "API conventions"): JSON under /api/, SSE for progress, errors as {"error": {...}}.

Archive search works for any domain and sends nothing to the target (safety.md). There are no active checks here:
ownership and the prober are separate modules that this app does not import.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict

from necropolis.archive import ArchiveCache, ArchiveClient
from necropolis.db import connect
from necropolis.exhumer import validate_target
from necropolis.exhumer.models import ExhumeResult, InvalidTarget, Scope, Target
from necropolis.exhumer.run import ExhumeJob, run_exhume
from necropolis.jobs import JobBus, JobEvent
from necropolis.settings import get_settings

HERE = Path(__file__).parent
MAX_RUNNING = 3  # exhume jobs at once: each one makes up to 1 request per second to the archive
KEEP_JOBS = 50
ClientFactory = Callable[[sqlite3.Connection], ArchiveClient]


class ExhumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str
    scope: Scope = "host"


@dataclass
class JobState:
    id: str
    target: Target
    job: ExhumeJob
    task: asyncio.Task[None] | None = None
    result: ExhumeResult | None = None
    error: str | None = None
    last_progress: dict[str, object] = field(default_factory=dict)
    found: list[dict[str, object]] = field(default_factory=list)  # endpoint events, for a late subscriber

    @property
    def state(self) -> Literal["running", "done", "error"]:
        if self.error is not None:
            return "error"
        return "done" if self.result is not None else "running"


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _default_client(conn: sqlite3.Connection) -> ArchiveClient:
    return ArchiveClient(cache=ArchiveCache(conn))


def create_app(*, db_path: Path | str | None = None, client_factory: ClientFactory = _default_client) -> FastAPI:
    bus = JobBus()
    jobs: OrderedDict[str, JobState] = OrderedDict()
    holder: dict[str, sqlite3.Connection] = {}

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        holder["conn"] = connect(db_path if db_path is not None else get_settings().db_path)  # in the loop's thread
        try:
            yield
        finally:
            for state in jobs.values():
                state.job.cancel.set()
            tasks = [state.task for state in jobs.values() if state.task is not None]
            await asyncio.gather(*tasks, return_exceptions=True)
            holder.pop("conn").close()

    app = FastAPI(title="Zombie API Necropolis", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.exception_handler(404)
    async def not_found(_: Request, __: Exception) -> JSONResponse:
        return error(404, "not_found", "There is nothing here.")

    @app.post("/api/exhume", status_code=202)
    async def start(body: ExhumeRequest) -> JSONResponse:
        target = validate_target(body.domain, scope=body.scope)
        if isinstance(target, InvalidTarget):
            return error(422, target.code, target.message)
        if sum(1 for j in jobs.values() if j.state == "running") >= MAX_RUNNING:
            return error(429, "too_many_jobs", "Several searches are running. Try again in a minute.")
        job = ExhumeJob(target=target, client=client_factory(holder["conn"]), db=holder["conn"], bus=bus)
        state = JobState(id=job.id, target=target, job=job)
        jobs[state.id] = state
        while len(jobs) > KEEP_JOBS:
            jobs.popitem(last=False)
        state.task = asyncio.create_task(_run(state, bus))
        return JSONResponse({"job_id": state.id}, status_code=202)

    @app.get("/api/jobs/{job_id}")
    async def job_state(job_id: str) -> JSONResponse:
        state = jobs.get(job_id)
        if state is None:
            return error(404, "unknown_job", "No such search. It may have expired.")
        return JSONResponse(_payload(state))

    @app.post("/api/jobs/{job_id}/cancel")
    async def cancel(job_id: str) -> JSONResponse:
        state = jobs.get(job_id)
        if state is None:
            return error(404, "unknown_job", "No such search. It may have expired.")
        state.job.cancel.set()
        return JSONResponse({"job_id": job_id, "cancelling": state.state == "running"})

    @app.get("/api/jobs/{job_id}/events")
    async def events(job_id: str) -> Response:
        state = jobs.get(job_id)
        if state is None:
            return error(404, "unknown_job", "No such search. It may have expired.")
        return StreamingResponse(
            _stream(state, bus),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/demo")
    async def demo() -> JSONResponse:
        """The recorded demo run (graveyard-ui Req 1.3): served from disk, no request to the archive or the target."""
        recorded = json.loads((HERE / "demo_result.json").read_text(encoding="utf-8"))
        return JSONResponse(
            {"job_id": "demo", "state": "done", "demo": True, "target": "lantern-lane.onrender.com", "result": recorded}
        )

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})

    return app


async def _run(state: JobState, bus: JobBus) -> None:
    with bus.subscribe(state.id) as queue:
        watcher = asyncio.create_task(_remember(state, queue))
        try:
            async with state.job.client:
                state.result = await run_exhume(state.job)
        except Exception:
            state.error = "The search stopped unexpectedly."
        finally:
            await asyncio.sleep(0)
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher


async def _remember(state: JobState, queue: asyncio.Queue[JobEvent]) -> None:
    while True:
        event = await queue.get()
        if event.type == "progress":
            state.last_progress = event.data
        elif event.type == "endpoint" and len(state.found) < 5000:
            state.found.append(event.data)


def _payload(state: JobState) -> dict[str, Any]:
    out: dict[str, Any] = {
        "job_id": state.id,
        "state": state.state,
        "target": state.target.host,
        "scope": state.target.scope,
        "progress": state.last_progress,
    }
    if state.result is not None:
        out["result"] = json.loads(state.result.model_dump_json())
    if state.error is not None:
        out["error"] = {"code": "job_failed", "message": state.error}
    return out


def _sse(kind: str, data: object) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def _stream(state: JobState, bus: JobBus) -> AsyncIterator[str]:
    """Replay what a late subscriber missed, then live events until the job is over (graveyard-ui Req 2.2)."""
    with bus.subscribe(state.id) as queue:
        if state.last_progress:
            yield _sse("progress", state.last_progress)
        for found in list(state.found):
            yield _sse("endpoint", found)
        while True:
            if state.state != "running" and queue.empty():
                yield _sse("done", _payload(state))
                return
            try:
                event = await asyncio.wait_for(queue.get(), timeout=1.0)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if event.type == "done":
                for _ in range(50):  # the job stores its result just after announcing it
                    if state.state != "running":
                        break
                    await asyncio.sleep(0.05)
                yield _sse("done", _payload(state))
                return
            yield _sse(event.type, event.data)
