# DiRT Rally 1 Preservation

Local RaceNet compatibility server for **DiRT Rally (2015)**, built on [DiRT Forever](https://github.com/winrid/dirtforever). Restores rotating Daily/Weekly/Monthly/Special events, local leaderboards, rewards, wagers, custom league seasons (with a browser GUI), and WR-calibrated Single Event Deltas for all 72 Rally stages + Pikes Peak.

## Requirements

- Windows, Steam, and DiRT Rally (1.x Steam build)
- Python 3.11+
- [DiRT Forever](https://github.com/winrid/dirtforever) installed once (provides the local CA at `%APPDATA%\DirtForever\certs\dr2server-cert.pem`)

## 1. One-time setup

From the repo folder in PowerShell:

```powershell
python -m pip install -r requirements.txt
python tools/catalog/Extract_DR1Catalog.py
python outputs/prepare-dr1-certificate.py
```

*(If DiRT Rally is not in `C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally`, pass `--game "D:\Path\To\DiRT Rally"` to `Extract_DR1Catalog.py`.)*

## 2. Start the server & play

Open the desktop controller app:

```powershell
python DR1-Server-Control.py
```

Or build a double-clickable Windows `.exe` once (`dist/DR1-Server/DR1-Server.exe`):

```powershell
python -m pip install pyinstaller
python tools/packaging/Build-DR1ServerControl.py
```

From the **DiRT Preservation Server** window:
1. The local server starts automatically in the background.
2. Click **Open dashboard** (`http://127.0.0.1:8765/`) to view active Online Events and create/publish custom League seasons in the browser GUI.
3. Click **Start game** to launch DiRT Rally through Steam connected to your local server.

## Tips & options

- **Single Event Delta difficulty** (defaults to **WR +3.0%** across all 84 stages): edit `wr_calibration.wr_offset_percent` in `outputs/delta-model/model-config.json` and restart the server (or run `python Start-DR1Server.py --delta-wr-offset 5.0`).
- **Command-line launch (no desktop app):** run `python Start-DR1Server.py` in one terminal and `python Start-DR1.py --persistent-server` in another (add `--game "D:\Path\To\DiRT Rally"` if using a custom Steam library).

## Docs

[Setup & troubleshooting](docs/SETUP.md) · [Events, leagues & delta config](docs/CONFIGURATION.md) · [Architecture](docs/ARCHITECTURE.md) · [Testing](docs/TESTING.md) · [Tool commands](docs/TOOLS.md)

Based on [DiRT Forever](https://github.com/winrid/dirtforever) (`docs/provenance/EXPORT-MANIFEST.json`); upstream code retains its original attribution with no new license assigned.
