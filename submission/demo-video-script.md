# Demo video script (target 2:40, hard limit 3:00)

Voice-over is about 330 words at a calm pace (about 130 words per minute). Read it aloud once with a timer before recording.

**Only use the demo domain** `lantern-lane.onrender.com` (the fictional shop). No other site appears on screen.

## Before you record

- [ ] Record from the **laptop**, running the app locally (`cd backend && uv run uvicorn --factory necropolis.api:create_app --port 8000`). A live search finishes in 15 to 70 s there. The hosted app can be throttled by the archive.
- [ ] Run one live search first, so the archive responses are cached and the on-camera run is quick. Do the real run on camera anyway, and speed up the wait in editing (label it "sped up").
- [ ] Tabs ready: (1) `http://127.0.0.1:8000/`, (2) the demo shop `https://lantern-lane.onrender.com/` (wake it up beforehand: it takes about a minute), (3) Kiro with the repo open on `.kiro/specs/exhumer/tasks.md`, (4) the Wayback Machine page for the shop (optional).
- [ ] Browser zoom 125 percent. Close other tabs, hide bookmarks, turn off notifications.
- [ ] Do **not** show the Render dashboard, your email, tokens or the terminal history.

## Script

### 0:00 to 0:15. The hook

**Screen:** the demo shop (Lantern Lane) front page, then a quick cut to the graveyard page.

**Voice:** "Every company has APIs it forgot. An old version, removed from the website but never turned off. Attackers find them in web archives. The question is: can you find them first?"

### 0:15 to 0:40. The problem, in one picture

**Screen:** the Wayback Machine calendar for the shop (or a simple two-line slide: "v1 front end, 10 Nov" and "v2 front end, 15 Nov").

**Voice:** "This is Lantern Lane, a fictional shop I built for this demo. In November its website called a v1 API. Then it moved to v2. The website forgot v1. The server may not have. The Internet Archive remembers both. That mismatch is a zombie API, number nine on the OWASP API Top 10."

### 0:40 to 1:30. Exhume (the main flow)

**Screen:** the graveyard page. Type `lantern-lane.onrender.com`, click **Start a search**. Show the progress card (phase, pages, captures, endpoints). Cut or speed up the wait. The result appears.

**Voice:** "Necropolis starts with a passive search. It asks the Internet Archive for every address this domain ever had, and it reads the archived JavaScript for API paths. It never touches the target. Just the archive, one request a second."

**Screen:** the result. Point at the crypts (v1, v2), then the tombstones, then the stats ("zombie candidates").

**Voice:** "Eight API endpoints. The v2 crypt is what the site uses today. The v1 crypt holds five endpoints the current website no longer mentions: users, orders, status, legacy export, and a debug trace. Those are the zombie candidates."

**Screen:** drag the timeline slider, then switch to the table view.

**Voice:** "The timeline replays the site's history. The table gives the same facts as text, with first and last seen dates, so nothing depends on colour."

### 1:30 to 1:50. Honest limits and the safety design

**Screen:** the banner on a partial result (if you have one), or the README safety section.

**Voice:** "This version is passive on purpose. It says what the archive shows, not what still answers. Checking that needs proof you own the domain, and that part is specified but not built yet. And when the archive throttles the server, the page says so and offers a recorded run, instead of pretending."

### 1:50 to 2:30. Built with Kiro

**Screen:** Kiro. Show, in this order, about 8 seconds each: `.kiro/steering/safety.md`, a spec (`exhumer`: requirements, design, tasks), the property tests running green, the hook, and `wayback-mcp` listed in the MCP panel.

**Voice:** "I built this with Kiro. Steering files hold the safety rules, like never contacting the target, so every task starts from them. Each feature is a spec, with requirements, design and tasks. The tests come from the specs' correctness properties, and I broke the code on purpose to check they fail. A hook runs the linter on every save. And I wrote a custom MCP server, wayback-mcp, so Kiro itself can search the archive."

**Screen:** the Gravedigger agent: show `reports/gravedigger-2026-12-01.md` (the Zombie candidates table), or a short clip of `kiro-cli chat --agent gravedigger`.

**Voice:** "A Gravedigger agent uses that server for a weekly sweep and writes a report. It can use that server and write reports, and nothing else."

### 2:30 to 2:40. Close

**Screen:** the graveyard page, then the repo URL and the live demo URL as text.

**Voice:** "Necropolis. Find the endpoints your company forgot to bury. Try it at the link below."

## Rules for what you say

- Say "zombie **candidates**", never "zombies", for archive-only results. The archive cannot prove an endpoint still answers.
- Do not say or show autopsy, burial plans, ownership proof or active checks as working. They are specs only.
- The Gravedigger ran in Kiro CLI and produced `reports/gravedigger-2026-12-01.md`. Say it writes a report of what changed in the archive; do not say it checks whether endpoints still answer.
- The Kiro segment must show **Kiro**. Work done in Claude Code is in `KIRO_LOG.md`; do not present it as Kiro work.

## If something fails while recording

| Problem | Fix |
|---|---|
| The live search is slow or partial | Retry once. If it still fails, click **Try the demo graveyard** and say "this is a recorded run of the same search". |
| The shop is asleep | Open it a minute before and keep the tab. |
| Over 3:00 | Cut the 1:30 to 1:50 limits segment to one sentence, and trim the Wayback tab. |

## Edit checklist

- [ ] Total length under 3:00 (check the exported file, not the timeline).
- [ ] Captions on, and the text on screen readable at 720p.
- [ ] "Sped up" label on any cut wait.
- [ ] The shop URL and repo URL on screen at the end.
- [ ] No other person's site, no secrets, no personal details visible.
