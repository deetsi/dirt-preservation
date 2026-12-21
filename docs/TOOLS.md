# Tool commands

Run these commands from the repository root. The former root preparation, extraction and maintenance wrappers have been removed; update saved commands to these paths.

## Everyday commands

- `python Start-DR1Server.py` starts the persistent server.
- `python Start-DR1.py --persistent-server` launches the game against it.
- `python DR1-Server-Control.py` opens the desktop controller.
- `python Generate-DR1Events.py --help` shows standalone generation options.

## Development tools

Use `--help` before preparing a test; some preparation commands publish new event IDs or offer a launch option.

| Tool | Command |
|---|---|
| Prepare_DR1DailyEntryTests | `python tools/preparation/Prepare_DR1DailyEntryTests.py --help` |
| Prepare_DR1DeltaCalibration | `python tools/preparation/Prepare_DR1DeltaCalibration.py --help` |
| Prepare_DR1ExpiryTest | `python tools/preparation/Prepare_DR1ExpiryTest.py --help` |
| Prepare_DR1Leaderboard | `python tools/preparation/Prepare_DR1Leaderboard.py --help` |
| Prepare_DR1LeagueTest | `python tools/preparation/Prepare_DR1LeagueTest.py --help` |
| Prepare_DR1Rotation | `python tools/preparation/Prepare_DR1Rotation.py --help` |
| Prepare_DR1StageTransferTests | `python tools/preparation/Prepare_DR1StageTransferTests.py --help` |
| Prepare_DR1TwoEventLeague | `python tools/preparation/Prepare_DR1TwoEventLeague.py --help` |
| Prepare_DR1Wager | `python tools/preparation/Prepare_DR1Wager.py --help` |
| Prepare_DR1WagerPayout | `python tools/preparation/Prepare_DR1WagerPayout.py --help` |
| Prepare_DR1WagerRewardTest | `python tools/preparation/Prepare_DR1WagerRewardTest.py --help` |
| Extract_DR1Catalog | `python tools/catalog/Extract_DR1Catalog.py --help` |
| Maintain_DR1Events | `python tools/maintenance/Maintain_DR1Events.py --help` |

- Build the controller: `python tools/packaging/Build-DR1ServerControl.py` (requires PyInstaller).
- Check the code: `python tools/check.py`.
- Delta model CLI: `python -m dr1.delta_model --help`.
- Legacy PowerShell diagnostics: `tools/diagnostics/`. Normal play uses the root launchers above.

Shared modules are in `dr1/`. The catalogue audit is in `outputs/catalog/`; snapshot provenance is in `docs/provenance/`. Runtime state and certificates have not moved.
