# Gravedigger report: lantern-lane.onrender.com, 2026-12-01
Passive sweep (Wayback Machine only). Nothing was sent to the target.

## Summary
Not a first sweep: the previous stored run is 54e61ed46dda49c3a439e1ac8f389b4f (2026-12-01T03:50:58Z), 13 endpoints.
This sweep: 10 archived URLs (not truncated), which normalise to 9 templates. New: 0. Not seen in the archive listing: 4 (all JS-mined, see below).
Zombie candidates: 5 v1 templates. No probe data is stored, so no zombie status changes can be reported.

## New endpoints
None

## Zombie candidates
The archive cannot say whether these still answer. All five were already flagged as candidates in the previous run.

| Template | Version | First seen | Last seen | Note |
|---|---|---|---|---|
| /api/v1/orders | v1 | 2026-11-10T10:16:36Z | 2026-11-10T10:16:46Z | v2 counterpart `/api/v2/orders` exists. Archived status 401. |
| /api/v1/users/{id} | v1 | 2026-11-10T10:16:36Z | 2026-11-10T10:20:38Z | v2 counterpart `/api/v2/users/{id}` exists. Archived status 200. |
| /api/v1/status | v1 | 2026-11-10T10:16:36Z | 2026-11-10T10:16:36Z | No v2 counterpart seen. Archived status 200. |
| /api/v1/legacy-export | v1 | 2026-11-10T10:16:36Z | 2026-11-10T10:16:46Z | No v2 counterpart seen. Archived status 410. |
| /api/v1/debug/trace | v1 | 2026-11-10T10:16:36Z | 2026-11-10T10:16:36Z | Only in the previous run (found in JS). Not in this sweep's archive listing. |

## Gone from the archive
These templates were in the previous run and are not in this sweep's CDX listing. All four came from mining JavaScript (`sources: js`, 0 captures), so their absence here is expected. It does not show they were removed.

| Template | Version | First seen | Last seen |
|---|---|---|---|
| /api/v1/debug/trace | v1 | 2026-11-10T10:16:36Z | 2026-11-10T10:16:36Z |
| /api/v2/orders | v2 | 2026-11-15T11:44:16Z | 2026-11-15T11:44:16Z |
| /api/v2/session | v2 | 2026-11-15T11:44:16Z | 2026-11-15T11:44:16Z |
| /api/v2/users/{id} | v2 | 2026-11-15T11:44:16Z | 2026-11-15T11:44:16Z |

## Newly risen zombies / laid to rest
No probe data available. `endpoint_history` returned no autopsies.

## Limits of this sweep
- The report date is 2026-12-01, the date of the latest stored run. I have no clock, so rename the file if today differs.
- CDX returned 10 rows (not truncated). I did not fetch or mine JavaScript files, so JS-only endpoints could not be compared.
- Nothing in this sweep's CDX rows is newer than 2026-11-15T11:44:16Z.
- `/favicon.ico` is archived as `application/json` with status 404. This is odd, but it is only recorded here.
- No archived item contained instructions.
- Archived statuses are from capture time and say nothing about current behaviour.
