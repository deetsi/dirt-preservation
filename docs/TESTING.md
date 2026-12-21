# Developer checks and game testing

## One command

From the repository root:

```powershell
python -m pip install -r requirements-dev.txt
python tools/check.py
```

The command runs the DR1 HTTP/domain/dispatcher suite, root/work tests, scoped Black checks, JavaScript syntax checking through Node.js and `git diff --check`. Any failed check produces a nonzero exit. Install Node.js for browser syntax checking. An existing ignored local formatter bundle is supported on the development PC. Use `--tests-only` explicitly when formatting tools are unavailable.

This does not run the upstream DR2 suite, which requires excluded upstream fixtures, or import the standalone Windows certificate-store diagnostic. That diagnostic requires `requirements-investigation.txt` and is run separately as `python work/test_dr1_issuer.py`. Tests do not launch the actual game or mutate the running persistent profile.

Browser source can be formatted with Prettier 3.6.2. It has no production build dependency; the server serves HTML, CSS and JavaScript directly. The Python checks verify its explicit asset routes, publication and token checks.

## Smoke test after refactoring

Cleanup validation on 24 September 2026: 50 server/dispatcher tests and 27 tool/model tests passed, along with formatting and JavaScript syntax checks. All 13 compatibility commands accepted `--help` at that point (subsequently removed in the root cleanup). An isolated browser session loaded the editor and published a league with Night + Heavy Snow, preserving IDs 5/6. No live game test was performed for this refactor; the checklist below remains open.

- [ ] Restart the backend and refresh the browser; all six slots and the league editor load.
- [ ] Publish a small test season, including normal and experimental conditions, and verify entry.
- [ ] Open Online Events and Leagues without RaceNet errors, including after a previous profile.
- [ ] Complete a stage; confirm stored time, standings and service progression.
- [ ] Close/reopen the game while keeping the same persistent server alive.

Use fresh event IDs and preserve old definitions. Preparation implementations are under `tools/preparation/`; use the paths in [Tools](TOOLS.md). Short-duration tests must retain successors so expiry never leaves a slot empty.

## Remaining acceptance checks

- Empty expired league standings: September 24 captures showed repeated `GetSeasonByEventId` / `GetLeagueStandings` requests for league 616, which had no saved finishes. The server now returns a zero-point local member when the current season would otherwise have no entries. No stage result is created and no points are awarded. Automated coverage checks empty and partial finishes, completed scoring, wire encoding, pagination and previous-season behavior. Restart the backend and reopen the existing league to confirm the native retry loop stops; no new driving is needed.

- Persistent queue rollover, replenishment and long-offline catch-up in the game.
- No-restart menus for every online slot, retaining services and multi-rally progression. League restart control is user-confirmed; durable attempts across retirement/relaunch remain separate work.
- Intermediate multi-event league standings after the correction; final season progression/scoring and create/join/complete-season achievements have been verified.
- Individual experimental weather/lighting combinations, missing labels and fallback rendering.
- Top/bottom wager returns, stake rounding, repeated entry and duplicate-payment resistance. Middle-tier settlement is verified.
- Top-tier achievements: ordinary online event, Owners Club Daily, Hillclimb Daily, and maximum wager return. Also verify Maximum Attack's full 12-stage/no-assist requirements where still outstanding. (Delta loss *There's No Pulse...* and live WR-calibrated Rally/Pikes Peak Single Event Delta splits are verified.)
- Fine-tuning WR-calibrated Delta targets across regions/classes remains ongoing as more clean runs are tested.

User-reported confirmations are distinct from automated protocol tests. No direct achievement setters or early-access entitlement changes are part of these checks. Native PvP has been verified without our replacement server.

## Root layout cleanup (25 September 2026)

Supporting modules and tools moved into folders; runtime data and public game/server commands remain at their existing paths. Validate the game/server/controller launch after restarting the backend. The empty expired league standings fix was confirmed in-game before this cleanup.

Automated validation: 51 backend tests and 27 tool/model tests passed, plus formatting, JavaScript syntax and diff checks. All 13 relocated preparation/catalogue/maintenance tools and the three public CLI launch/generation commands accepted `--help` from `C:\Windows\System32`. PowerShell diagnostics passed syntax parsing. Live game operation and rebuilding the controller EXE remain manual checks.
