# Zombie API Necropolis

*Find the API endpoints your company forgot to bury.*

Kiroween 2026, **Resurrection** category.

- Live demo: https://necropolis-h0m8.onrender.com/ (recorded run, always works: https://necropolis-h0m8.onrender.com/#demo)
- Demo shop searched in the video: https://lantern-lane.onrender.com/ (fictional, built for this project)
- Code: https://github.com/TrendCatcher2/necropolis (MIT)
- Video: **[add the link before submitting]**

## The problem

Teams ship a new API version, move the website to it, and forget the old one. The old endpoints can keep answering on
the server long after nothing in the product uses them. These are zombie APIs. They are **API9: Improper Inventory
Management** in the OWASP API Security Top 10 (2023). The team has no list of what it used to expose, but attackers
can rebuild that list from public web archives, so they often find these endpoints first.

## What Necropolis does

Necropolis resurrects a domain's forgotten past from the Internet Archive and shows which endpoints exist only in
that past.

1. **Exhume (passive).** It queries the Wayback Machine's CDX index for every archived URL of the domain, reads the
   archived JavaScript for API paths, and normalises everything into endpoint templates such as
   `/api/v1/users/{id}`. It dates each one: first seen, last seen, and last seen in the front end.
2. **The graveyard page.** One crypt per API version, one tombstone per endpoint, a timeline you can replay, and a
   table view with the same facts as text. An endpoint that the old front end used and the current one no longer
   mentions is a **zombie candidate**.
3. **Safe by design.** The only host it contacts is `web.archive.org`, at most one request a second. It never
   contacts the target. Query values are removed from every URL it returns. Archived text is treated as untrusted and
   never injected as HTML.

On the demo shop (Lantern Lane), a real run against the live archive finds 8 API endpoints (13 archived paths in all, with the pages and assets): the 3 v2 endpoints the
current site uses, and 5 v1 endpoints that only the old front end named (`/api/v1/users/{id}`, `status`, `orders`,
`legacy-export`, `debug/trace`). The saved result is in `submission/live-run-2026-12-01.json`.

### What is built, and what is not

| Part | State |
|---|---|
| Exhume: archive client, CDX search, JS mining, normaliser, dating | Built, tested |
| Results API (FastAPI) with progress over SSE, and the graveyard page | Built, tested |
| `wayback-mcp`, a custom MCP server with 5 tools | Built, tested |
| Demo shop with a v1 zombie API | Built, deployed |
| Ownership proof, active probing, autopsy, burial-plan generator | **Specified in Kiro specs, not built** |

So the product today answers "what did this domain expose in the past, and what does the current site no longer
mention?". It does **not** yet prove that those endpoints still answer. That needs proof of ownership first, and the
spec for it is written. This is a deliberate scope cut for the deadline, and it is stated in the README, on the page and
in the video.

## Why it fits "Resurrection"

The product digs up what the web forgot. In the demo, the shop's v1 front end was archived and then replaced by v2,
while the v1 API kept running. That old API is the zombie, and the archive is where Necropolis finds it.

## How we used Kiro

The Kiro files are all at the repo root in `/.kiro` and are not gitignored.

- **Steering** (`.kiro/steering/`): `product`, `safety`, `structure`, `tech` and `testing`, always included. The safety
  file holds the non-negotiable rules (passive by default, no contact with the target, no stored response bodies), so
  every spec and task starts from them.
- **Specs** (`.kiro/specs/`): seven, each with requirements, design and tasks. Three were implemented from their tasks:
  `endpoint-normaliser`, `exhumer` and `wayback-mcp`. Four are specifications only: `raise-the-dead`, `autopsy`,
  `burial-plan` and `graveyard-ui`.
- **Property-based tests.** The specs list correctness properties, and the tests (Hypothesis) come from them. Several
  were checked by planting bugs on purpose and confirming the property fails. For example, the passive-only property
  fails when the exhumer is made to probe a target, with or without its network guard.
- **Agent hook** (`.kiro/hooks/ruff-lint-on-save.json`): runs `ruff check --fix` on every saved Python file under
  `backend/`. The first draft used "Ask Kiro", which would spend credits on every save, so it became a plain command
  hook.
- **Custom MCP server** (`wayback-mcp`, registered in `.kiro/settings/mcp.json`): `cdx_search`, `list_snapshots`,
  `snapshot_text`, `normalise_url` and a read-only `endpoint_history`. Every result is wrapped in an "untrusted
  archived content" envelope with size caps. Kiro's own agents can use it to search the archive while they work.
- **Custom agent** (`.kiro/agents/gravedigger.json`): a weekly passive sweep that reads past results, re-checks the
  archive, and writes a report under `reports/`. Its tools are limited to `wayback-mcp` and file read and write, with
  shell and web denied. Kiro CLI loaded it and ran a sweep of the demo domain; the example report is
  `reports/gravedigger-2026-12-01.md`. In that run the agent said it had no shell access and wrote only under
  `reports/`.

### Kiro and Claude Code: who did what

`KIRO_LOG.md` records every session and names the surface. We split the work like this, and we want it stated
plainly, because a lot of the code was written with Claude Code, not in Kiro.

| Work | Done with |
|---|---|
| First drafts of the steering files and all seven specs | Claude Code |
| Demo shop, endpoint normaliser (240 tests), archive layer, exhumer core | Claude Code |
| Spec review of the exhumer: a task-by-task gap list | **Kiro** (Plan agent) |
| Exhumer property test for passivity (task 5.2) | **Kiro** (Start task) |
| Ruff-on-save hook, and the lint fixes in the exhumer tests | **Kiro** |
| `wayback-mcp` tasks 1 to 3: the server, its tools and Properties 1 to 4 | **Kiro** (spec task agents) |
| Other exhumer properties and the full-run test | Claude Code |
| Results API, graveyard page, Docker and Render setup | Claude Code |
| MCP smoke test, README, this write-up, the Gravedigger agent file | Claude Code |
| Running the Gravedigger agent and its example report | **Kiro** (CLI) |

What Kiro caught or did well: the Plan agent's gap list became the build order for the exhumer; the spec task agents
found that `mcp` 2.x renamed `FastMCP` and pinned `mcp<2`; Kiro also found and fixed all five ruff findings when asked
for two. What went wrong: a Kiro sub-agent returned an invented version of a file, and Kiro noticed and discarded it;
a Kiro permission rule blocked writes under `.kiro/settings/`, so that one file was written from outside Kiro.

## Challenges

- **The spec was wrong in places, and building found it.** The demo shop exposed two spec bugs (HEAD responses have no
  body, so body-based risk signals could never fire; a "30 days" definition of the current front end would have
  counted v1 as current). The normaliser exposed two more (the endpoint key split one endpoint into several; `.test`
  is not a public suffix). All four are fixed in the specs.
- **Gzip and the archive.** Raw archived copies keep their original `Content-Encoding`, so a naive check read garbage.
  Decoding is now required, and the size cap applies to the decoded bytes, which also blocks gzip bombs.
- **The archive throttles cloud servers.** A live search from the hosted app can end as a partial result, because the
  Internet Archive rate-limits shared cloud addresses. While testing this we also found that the "please wait" note
  vanished after one second and made a throttled run look frozen. The page now keeps it on screen, and on a partial
  result it explains the throttling and offers the recorded demo. The same search from a laptop finishes in 15 to 70
  seconds.

## What we learned

- Property tests are only as good as their generators. The first normaliser implementation passed all seven
  properties, so we planted 17 bugs on purpose; one property missed a bug until its generator also produced
  percent-encoded dot segments.
- Let the linter or a hook produce the findings list, not a plan's count: the read-only Plan agent listed 2 of the
  5 ruff findings.
- Honest scope beats a bigger demo. Everything shown in the video exists and is tested (526 tests, ruff and mypy
  clean).

## What's next

1. **Ownership proof and the probe gate**, so a user can verify a domain and Necropolis can check which candidates
   still answer (the `raise-the-dead` spec).
2. **Autopsy**: risk signals and a plain-language cause of death for each zombie.
3. **Burial plan**: generate a Kiro spec to retire, protect or redirect each zombie, then re-probe so the zombie lies
   down.

## Built with

Python 3.12, FastAPI, httpx, SQLite, Pydantic, tldextract, Hypothesis, the official MCP SDK, uv, ruff, mypy; plain
HTML, JavaScript and SVG for the page; Docker and Render for hosting; Kiro and Claude Code for development.
