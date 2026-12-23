# Local setup

## Standalone EXE (recommended)

Download `DR1-Server.exe` from GitHub Releases and double-click it — no Python or DiRT Forever installation is required.

On first run, `DR1-Server.exe` automatically:
1. Detects your Steam DiRT Rally folder across Steam libraries (or lets you select it via **Game folder…**).
2. Extracts the read-only game catalog (`selected-tables.json`, `language.json`, `rally-stages.csv`, `cars.csv`) directly in pure Python from `drt.exe` and `game.bin`.
3. Prepares the local TLS certificate pair (reuses DiRT Forever's CA if installed, otherwise generates a standalone local CA scoped strictly to redirected localhost EgoNet traffic).
4. Starts the persistent local server with 6 auto-generated Online Events, 18 queued successors, and 84-stage WR-calibrated Single Event Deltas.

Writable user data (catalog, certificates, schedules, leaderboards, custom leagues, delta config, and logs) is stored in `%LOCALAPPDATA%\DR1Preservation\`. Click **Data folder** or **Open logs** in the controller window to inspect it.

> **Unsigned EXE notice:** Because `DR1-Server.exe` is an unsigned PyInstaller bundle containing Frida runtime hooks, Windows SmartScreen or Defender may prompt on first run. If you prefer not to run a prebuilt binary, run from source below or build the EXE yourself.

## Running from source

Requirements:
- Windows, Steam, and the supported DiRT Rally 1.x Steam executable build.
- Python 3.11+ with `python -m pip install -r requirements.txt` (`frida`, `cryptography`).

Launch the desktop controller from the repository root:

```powershell
python DR1-Server-Control.py
```

Or run the server and game launcher from two terminals (first-run catalog extraction and certificate generation also run automatically on `Start-DR1Server.py`):

```powershell
python Start-DR1Server.py
```

Open [the local dashboard](http://127.0.0.1:8765/). In another terminal:

```powershell
python Start-DR1.py --persistent-server
```

`Start-DR1.py` auto-detects Steam libraries; pass `--game "D:\Path\To\DiRT Rally"` only if needed. Closing the game stops the capture/hook helper while leaving the persistent server running. Ctrl+C in the server terminal stops the backend.

## Building the standalone EXE

```powershell
python -m pip install -r requirements.txt pyinstaller
python tools/packaging/Build-DR1ServerControl.py
```

This creates a single self-contained `dist\DR1-Server.exe`. Pass `--onedir --zip` instead if you prefer an unpacked folder (`dist\DR1-Server\`) + `dist\DR1-Server-Portable.zip` for slightly faster startup.

## Troubleshooting & backups

- **Controller window:** Closing (`×`) minimizes to the taskbar; **Quit** stops a server started by the window. Both game HTTPS (8443) and dashboard HTTP (8765) bind strictly to loopback (`127.0.0.1`).
- **Logs:** In the standalone EXE, logs live in `%LOCALAPPDATA%\DR1Preservation\logs\`. From source, they live in `outputs/dirtforever/runtime/controller/`.
- **Backups:** With the server stopped, back up `%LOCALAPPDATA%\DR1Preservation\` (standalone EXE) or `outputs/dirtforever/runtime/persistent/` + `outputs/dirtforever/runtime/issued-events.json` (source). Retain `issued-events.json` rather than deleting old IDs so DiRT Rally can still resolve historical event results.
