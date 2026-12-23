# Configuration reference

## Persistent backend

`Start-DR1Server.py` accepts:

| Flag | Default / purpose |
|---|---|
| `--data` | `outputs/dirtforever/runtime/persistent`; local schedules and results |
| `--source` | `outputs/catalog-discovery/runtime`; extracted catalogue |
| `--certificates` | `outputs/dr1-certs`; server certificate/key directory |
| `--port` | Dashboard port 8765; the game launcher/controller currently expect this default |
| `--delta-model` | `outputs/delta-model/model-input.json`; prebuilt 84-stage route geometry & class profiles |
| `--delta-config` | `outputs/delta-model/model-config.json`; WR calibration & `wr_offset_percent` default |
| `--delta-wr-offset` | Override WR pace offset percent (e.g. `3.0` = 3% slower than estimated WR pace) |
| `--no-delta` | Disable dynamic Single Event WR delta serving |

Game HTTPS uses port 8443.

## Single Event Deltas (WR-calibrated)

When `outputs/delta-model/model-input.json` is present (and `--no-delta` is not passed), the persistent server dynamically serves `PrototypeDeltaTiming.GetDeltaTime` and `SubmitTimingData` across all **72 Rally stages** (all 10 Rally classes) and all **12 Pikes Peak Hillclimb stages** (Tarmac, Mixed Surface, and Gravel × Classic Hillclimb & Modern classes), adjusting for weather and lighting conditions.

Targets are calibrated from 137 verified Speedrun.com DiRT Rally IGT runs and default to **WR +3.0%**. You can adjust the WR pace offset live from the **Single Event Deltas** tab in the dashboard (`http://127.0.0.1:8765/`) without restarting the server — changes take effect on the very next stage load and persist to your writable delta config (`%LOCALAPPDATA%\DR1Preservation\delta-model-config.json` in the standalone EXE, or `outputs/delta-model/model-config.json` from source). You can also override on launch with `--delta-wr-offset <percent>`. To rebuild geometry from your local game install, run `python -m dr1.delta_model --game "<DiRT Rally folder>"`.

## Online event generation

`python Generate-DR1Events.py --help` lists seed, Hardcore, experimental weather, Special subtype and Owners Club test overrides. It generates a coordinated six-slot lineup and prints a manifest launch command. `Start-DR1.py --generated <manifest>` runs a prepared profile; do not combine it with `--persistent-server`.

Defaults: two 24-hour Dailies, two seven-day Weeklies, one calendar-month Monthly and one 24-hour Special. Weeklies have 2–6 stages in one location; Monthlies have 3–6 stages per rally across three rallies. Tuning constants are near the top of `Generate-DR1Events.py`. Random choices balance classes and locations across the lineup. Service spacing and Hardcore variants are configurable there.

New online events disable event/stage restarts. Existing published events and queued successors retain their immutable settings. All supported Special types participate: rally, hillclimb, rallycross, Owners Club and wager. Restart controls do not establish durable attempt enforcement after retirement or quitting.

The persistent server checks reserve every 60 seconds and on catalogue reads, maintaining three future successors per slot. Refreshing the dashboard does not regenerate an active event. After a long absence it catches up instead of replaying every missed event.

From the **Online Events** tab in the dashboard, you can also click **Generate fresh lineup** to roll a brand-new set of 6 active events (issuing new immutable event IDs while preserving all prior IDs in `issued-events.json`), and toggle **New-player friendly (no owned-car lock)** to avoid generating Owners Club Special events that require already owning a specific car in Career garage.

## League editor

Use the **Custom Leagues** tab in the dashboard to build a season with consecutive events starting on publication, or click one of the **Quick random presets** (3-Stage Sprint, 6-Stage Rally, or 3-Country Season) to generate a complete draft in one click. Each rally event supports 1–24 stages in the adapter; larger native limits remain unverified. Hillclimb and Rallycross currently support one stage per event. Set duration, stages/locations (grouped by country, with `↑`/`↓` reordering), car or class, ownership, restarts, services, optional reference target time (`mm:ss.mmm`), and Rallycross lap counts. Publication is final; use another season for edits. Future start dates, reusing a league for another season and shared members are not implemented.

Normal weather choices are location-specific pairs. **Experimental weather / lighting** exposes independent selectors for all known presets; export/import preserves the opt-in. Unknown IDs remain rejected. Missing labels or fallback visuals are possible, and not every combination is verified. Disabling the option resets unsupported combinations to supported defaults.

The optional target is a stage reference in milliseconds; it does not enable the calibrated Single Event delta service. Simulated competitors are disabled in the persistent profile; prepared tests can seed them separately.

## Rewards and local state

The local reward policy uses ranked thirds with interpolation inside a tier; a sole finisher gets the top-tier maximum. This is a prototype policy, not recovered historical RaceNet balancing. Wagers use native stake-based returns. Results, schedules and reward ledgers are local JSON. League fixture version 3 supports the dashboard; versions 1/2 retain older test/portal compatibility.

The server binds to loopback and checks dashboard host/origin/token. It is not ready for public port forwarding or multi-user hosting. Keep Python for a future hosted publisher; shared storage, administration authentication and a client sync/cache layer are still needed.
