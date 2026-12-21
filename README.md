# DiRT Rally 1 Preservation

Local RaceNet compatibility server for **DiRT Rally (2015)**, built on [DiRT Forever](https://github.com/winrid/dirtforever). Restores rotating Daily/Weekly/Monthly/Special events, local leaderboards, rewards, wagers, custom league seasons, and WR-calibrated Single Event Deltas (all 72 Rally stages + Pikes Peak).

## Requirements

- Windows, Steam, and DiRT Rally (1.x Steam build)
- Python 3.11+
- [DiRT Forever](https://github.com/winrid/dirtforever) CA installed once (provides `%APPDATA%\DirtForever\certs\dr2server-cert.pem`)

## Quick start

```powershell
# 1. Install runtime dependencies
python -m pip install -r requirements.txt

# 2. One-time setup: extract game catalogue & create local server cert
python tools/catalog/Extract_DR1Catalog.py
python outputs/prepare-dr1-certificate.py

# 3. Start the persistent local server (dashboard at http://127.0.0.1:8765/)
python Start-DR1Server.py

# 4. In a second terminal, launch DiRT Rally against the local server
python Start-DR1.py --persistent-server
```

- **Custom Steam install path:** pass `--game "D:\Path\To\DiRT Rally"` to `Extract_DR1Catalog.py` and `Start-DR1.py`.
- **Single Event Delta difficulty:** defaults to **WR +3.0%** across all 84 stages. Override with `python Start-DR1Server.py --delta-wr-offset 5.0` or edit `wr_calibration.wr_offset_percent` in `outputs/delta-model/model-config.json`.
- **Optional GUI controller:** run `python DR1-Server-Control.py`.

## Docs

- [Setup & troubleshooting](docs/SETUP.md)
- [Events, leagues & delta configuration](docs/CONFIGURATION.md)
- [Architecture & DiRT Forever notes](docs/ARCHITECTURE.md)
- [Developer checks & testing](docs/TESTING.md) · [Tool commands](docs/TOOLS.md)

Based on [DiRT Forever](https://github.com/winrid/dirtforever) (`docs/provenance/EXPORT-MANIFEST.json`); upstream code retains its original attribution with no new license assigned.
