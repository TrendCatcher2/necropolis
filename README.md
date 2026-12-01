# Zombie API Necropolis

> The web forgot your old APIs. The Wayback Machine didn't, and neither do attackers.

Necropolis digs up every API endpoint a site has ever exposed, using only public web archives, and shows which ones
exist only in the past. Those are the candidates for **zombie APIs**: old versions that were removed from the front
end but may still answer on the server (OWASP API Security Top 10 2023, **API9: Improper Inventory Management**).

Built for Kiroween 2026, Resurrection category. MIT licensed.

## What works today

| Part | State |
|---|---|
| **Exhume** (passive): Wayback CDX search, archived JS mining, endpoint normalisation into templates, first/last-seen dating | Built and tested |
| **Results API** (FastAPI): start a run, poll, stream progress over SSE, cancel, recorded demo run | Built and tested |
| **Graveyard page**: crypts per API version, tombstones by state, timeline replay, table view, empty/partial/cancelled states | Built (single HTML file, no build step) |
| **`wayback-mcp`**: a custom MCP server with 5 tools, read-only | Built and tested |
| **Demo site** (Lantern Lane, a fictional shop with a v1 zombie API) | Built, deployable on Render |
| Ownership proof, active probing, autopsy, burial-plan generator | **Specified only** (`.kiro/specs/`), not implemented |

Nothing in this repo sends a request to a target site. The only outbound host is `web.archive.org`; active probes are
disabled in the deployed app (`NECROPOLIS_PROBES_DISABLED=1`).

## Live demo

- Demo video (2:38): https://youtu.be/OPS7aTX6Pgc
- Graveyard page: https://necropolis-h0m8.onrender.com/ (free Render tier: the first request can take about a minute)
- Recorded run, always works: https://necropolis-h0m8.onrender.com/#demo
- The demo shop being searched: https://lantern-lane.onrender.com/

**A live search from the hosted page may end as a partial result.** The Internet Archive rate-limits shared cloud
addresses, and the hosted server is one. When that happens the page says so and offers the recorded demo. The same
search run from a laptop finishes in 15 to 70 seconds; a saved example is in
[`submission/live-run-2026-12-01.json`](submission/live-run-2026-12-01.json).

## The demo

`demo-site/` is **Lantern Lane**, a fictional shop. Its v1 front end was archived by the Wayback Machine. Then the
site moved to v2, but the v1 API kept answering. A live run against the real archive for the demo domain found five
v1 endpoints that exist only in archived scripts and not in the current front end:
`/api/v1/users/{id}`, `/api/v1/status`, `/api/v1/orders`, `/api/v1/legacy-export`, `/api/v1/debug/trace`. The three v2 endpoints
are correctly not flagged. See `demo-site/README.md` for the full story.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```bash
cd backend
uv sync
uv run pytest -q                                              # 526 tests, no network
uv run uvicorn --factory necropolis.api:create_app --port 8000   # then open http://127.0.0.1:8000/
```

`GET /api/demo` returns a recorded run, so the page works with no network. `POST /api/exhume` runs a real passive
exhume against the Wayback Machine (about one request per second).

Docker: `backend/Dockerfile`. Deploy to Render with the Blueprint `render.yaml` (two services: `lantern-lane` and
`necropolis`).

## How Kiro was used

Everything Kiro-related lives in [`.kiro/`](.kiro) and is logged honestly in [`KIRO_LOG.md`](KIRO_LOG.md), including
which work was done in Claude Code instead.

- **Steering** (`.kiro/steering/`): product, safety, structure, tech and testing rules, always included.
- **Specs** (`.kiro/specs/`): seven specs with requirements, design and tasks. `endpoint-normaliser`, `exhumer`
  (core) and `wayback-mcp` were implemented from their tasks.
- **Hook** (`.kiro/hooks/ruff-lint-on-save.json`): ruff on every save.
- **MCP** (`.kiro/settings/mcp.json`): registers `wayback-mcp`, so Kiro can search the archive while it works.
- **Property-based tests**: Hypothesis properties come from each spec's correctness properties.

### `wayback-mcp` tools

| Tool | Purpose |
|---|---|
| `cdx_search` | Search the CDX index (capped at 500 rows) |
| `list_snapshots` | Capture timestamps for one URL |
| `snapshot_text` | Text of one archived capture (capped at 64 KiB) |
| `normalise_url` | URL to endpoint key and template; query values are dropped |
| `endpoint_history` | Read-only look at stored exhume results |

Run it by hand: `uv run --project backend python -m wayback_mcp`.

## Safety rules

- Passive by default; active checks only for domains the user proves they own (specified, not yet built).
- Query values are stripped from every URL the tools return, and response bodies are never stored.
- Archived content is treated as untrusted and shown with `textContent` only.
- No exploitation, fuzzing or credentials. Full rules: `.kiro/steering/safety.md`.

## Layout

```
backend/necropolis/   archive client, normaliser, exhumer, db, api (+ graveyard page)
backend/wayback_mcp/  the MCP server
backend/tests/        unit and property tests
demo-site/            Lantern Lane, the fictional demo shop
.kiro/                steering, specs, hooks, MCP settings
```
