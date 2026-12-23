# DiRT Rally 1 Preservation

Local RaceNet compatibility server for **DiRT Rally (2015)**, built on [DiRT Forever](https://github.com/winrid/dirtforever). Restores rotating Daily/Weekly/Monthly/Special events, local leaderboards, rewards, wagers, custom league seasons (with a browser GUI), and WR-calibrated Single Event Deltas for all 72 Rally stages + Pikes Peak.

## Quick start (Windows EXE — no Python needed)

1. Download **`DR1-Server.exe`** from [Releases](https://github.com/deetsi/dirt-preservation/releases) and double-click it.
   *(Windows SmartScreen may warn because the EXE is unsigned — click **More info → Run anyway**.)*
2. On first run it automatically detects your Steam DiRT Rally install (or lets you pick the folder), extracts the game catalog, sets up a local TLS certificate, and starts the server with a fresh 6-event lineup.
3. Click **Open dashboard** (`http://127.0.0.1:8765/`) to browse/reroll Online Events, build custom League seasons, or tune Single Event Delta difficulty live (defaults to **WR +3.0%**).
4. Click **Start game** to launch DiRT Rally through Steam connected to your local server.

## Run from source / build the EXE

Requires Windows, Steam + DiRT Rally (1.x), and Python 3.11+:

```powershell
python -m pip install -r requirements.txt
python DR1-Server-Control.py
```

To build the standalone `dist\DR1-Server.exe` yourself:

```powershell
python -m pip install pyinstaller
python tools/packaging/Build-DR1ServerControl.py
```

## Docs

[Setup & troubleshooting](docs/SETUP.md) · [Events, leagues & delta config](docs/CONFIGURATION.md) · [Architecture](docs/ARCHITECTURE.md) · [Testing](docs/TESTING.md) · [Tool commands](docs/TOOLS.md)

Based on [DiRT Forever](https://github.com/winrid/dirtforever) (`docs/provenance/EXPORT-MANIFEST.json`); upstream code retains its original attribution with no new license assigned.
