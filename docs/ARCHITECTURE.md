# Architecture and DiRT Forever adaptation

This project extends the included [DiRT Forever](https://github.com/winrid/dirtforever) snapshot with a separate DR1 adapter. It reuses the EgoNet codec and HTTP capture infrastructure; it does not replace DR2 with DR1 assumptions.

## Request flow

```text
Game -> local routing/certificate helper -> DR1Handler (HTTP)
     -> RpcDispatcher -> domain modules / local state
     <- RpcResponse <- native EgoNet bytes

Browser -> admin.py -> Publisher -> immutable events and league schedules
Background maintenance -> Publisher -> successor queue
```

`RpcDispatcher` has no request/socket dependency. It returns bytes, status, headers and optional capture metadata. `DR1Handler` sends that response using upstream HTTP infrastructure. Unknown methods return 501; they are not indiscriminately acknowledged.

## Where to find things

| Location | Responsibility |
|---|---|
| `outputs/dirtforever/dr2server/` | Included upstream codec, HTTP and DR2 implementation |
| `outputs/dirtforever/dr1server/server.py` | DR1 application state, transport adapter and standalone service entry point |
| `dr1server/dispatcher.py` | DR1 RPC dispatch; comparable to upstream dispatcher responsibilities |
| `dr1server/constants.py` | Game modes, slots, protocol identifiers and option bits |
| `dr1server/events.py`, `catalog.py`, `conditions.py` | Native schema validation and database/wire namespace conversion |
| `dr1server/result_store.py`, `leaderboard.py`, `submissions.py` | Stored finishes and native leaderboard/upload responses |
| `dr1server/issued.py`, `rotation.py`, `replenish.py` | Durable definitions, UTC windows and successor generation |
| `dr1server/rewards.py` | Reward calculation and durable offer ledger |
| `dr1server/leagues.py`, `league_standings.py` | Membership, season lifecycle and points |
| `dr1server/league_portal.py` | Separate legacy create/join achievement-test portal |
| `dr1server/admin.py` | Local dashboard HTTP routes and write-token checks |
| `dr1/persistent.py` | Publisher, locking and persistent service orchestration |
| `web/dr1/` | Dashboard HTML, CSS and browser JavaScript; no production build step |
| `tools/preparation/`, `tools/catalog/`, `tools/maintenance/` | Actual preparation/extraction/maintenance implementations |
| `tools/check.py` | Developer checks |
| `work/` | Existing tests and specialized investigation utilities |
| Root launcher/controller/generator commands | Public entry points; shared application code lives under `dr1/` |

Rows abbreviated as `dr1server/` live under `outputs/dirtforever/`. The legacy `outputs/` source location is retained to preserve paths; it includes maintained source as well as ignored generated state.

## Changes required for DR1

- DR1 uses `/RP11/STEAM/1.0/`, GameId 10 and its own login/follow-up RPCs.
- Its extra certificate issuer check needs the guarded game-process compatibility hook and local certificate setup.
- Event restrictions, reward nesting, season responses and integer widths differ from DR2. Explicit validated dictionaries and EgoNet wrappers preserve the recovered DR1 wire format.
- Six event slots, native stage/car IDs, conditions and service options need DR1-specific definitions.
- Delta responses and the optional Single Event hook restore native target comparison; calibration targets are estimates, not historical RaceNet averages.
- Local result storage, simulated leaderboard support, rewards/wagers, league fixtures and persistent event generation provide the offline experience.

Native PvP was verified to work without this server. Early-access entitlement is not restored. Current identity is single-player/local, not authenticated shared multiplayer identity.

## Invariants to preserve

1. Issued event IDs are immutable. Retain old definitions for saved-game requests and late settlement.
2. Commit definitions to the registry before advertising schedule entries. Publication and maintenance use shared locks; process-local locks alone are insufficient for preparation scripts.
3. Preserve the first real finish and handle duplicate uploads idempotently.
4. Reward offers are recorded at most once; no verified client receipt acknowledgement exists. A crash can lose delivery, so do not claim exactly-once payout.
5. Wager settlement adds the native stake return; additional credits must not duplicate it.
6. Event restart bits and stage service bits are different fields. Ownership must survive disabling restarts.
7. Completed league membership must remain visible for native season-completion recognition. When current-season standings contain no classified finishers, return the registered local member with zero points: an empty table makes the native league screen retry. This presentation fallback never writes a stage result or awards points.

## Coding conventions and remaining integration work

Use conventional Python formatting (Black, line length 100 for maintained DR1 files), relative package imports and short comments explaining native constraints. Retain useful evidence references. Protocol dictionaries keep native field names. Constants are plain integers because validators intentionally reject other types; wire wrappers belong at encoding boundaries.

Root/path bootstrapping, extracted catalogue dependencies and Windows-specific launch hooks remain obstacles to a drop-in upstream package. Public hosting needs durable shared storage and real authentication. Do not merge DR1 dictionaries into DR2 models simply because field names look similar.
