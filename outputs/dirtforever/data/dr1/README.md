# First DR1 event test

Live milestone: user confirmed tile, car selection, stage loading and stage start all work. Finishing/result submission remains untested. PrototypeDeltaTiming.GetDeltaTime currently returns501 but did not block the reported start.

`test-event.json` is the active, readable configuration when the server is started with `--event-file data/dr1/test-event.json`. Restart the server after editing. `test-event.draft.json` preserves investigation notes and is not the active file.

Stage: Bidno Moorland (Sprint), Powys Wales, Midday / Cloudy. Verified IDs: model441, country2, time-of-day3, weather2, rally mode27, slot0.

This is an experimental catalogue/tile test. Metadata choices status0, competition type0, unlock-1, difficulty0 and absent times-1 require live validation. Expiry is 2030-01-01 UTC. MaxBHP0 matches the restrictions constructor; lists/rewards are empty. The file's testPolicy explains these choices. Entry, driving and results support are not yet established.

The loader validates required fields, numeric ranges, string size, list limits and single-stage counts, then adds the exact protocol types. Descriptive top-level fields are not transmitted. Without --event-file the catalogue stays empty. Unknown RPCs remain captured and return501 for investigation.

Validation: `python -m tests.check_dr1_event` and the four existing DR1 unittest modules. Live game acceptance pending.
