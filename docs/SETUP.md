# Local setup

## Requirements

- Windows, Steam and the supported DiRT Rally executable build.
- Python 3.11 or newer, plus `python -m pip install -r requirements.txt` (`frida`, `cryptography`). Investigation tools additionally use `requirements-investigation.txt`.
- The local extracted catalogue under `outputs/catalog-discovery/runtime/`, created once with `python tools/catalog/Extract_DR1Catalog.py` (pass `--game <folder>` if installed outside the default Steam path).
- The locally prepared certificate/key pair under `outputs/dr1-certs/`, created once with `python outputs/prepare-dr1-certificate.py` (requires the installed [DiRT Forever](https://github.com/winrid/dirtforever) CA under `%APPDATA%\DirtForever\certs\`).

Certificates, game files, extracted assets and private runtime state are excluded from Git. Preparation and maintenance commands are listed in [Tools](TOOLS.md). Never commit private keys or raw authentication captures.

## Start the server and game independently

From the repository root:

```powershell
python Start-DR1Server.py
```

Open [the local dashboard](http://127.0.0.1:8765/). In another terminal:

```powershell
python Start-DR1.py --persistent-server
```

Pass `--game "D:\Path\To\DiRT Rally"` if your game is installed outside `C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally`. Use the launcher even when the server is already running: it starts the game-specific routing/certificate helper and enables the Single Event Community Delta menu option when the server has delta serving active. Closing the game stops that helper while leaving the server running. Ctrl+C in the server terminal stops the backend. The normal launcher without `--persistent-server` still owns a per-session server for prepared tests.

If PowerShell opens in System32, use full script paths or change directory first. Do not start two backends on port 8443.

## Optional desktop controller

`python DR1-Server-Control.py` opens the controller from source. Build the Windows executable with `python tools/packaging/Build-DR1ServerControl.py` after installing PyInstaller. Run `dist/DR1-Server/DR1-Server.exe` and keep the complete output folder together.

The controller starts an owned server, shows status, links to the dashboard and starts the game separately. Closing its window minimizes it; Quit stops its owned server. An independently started server is detected but not stopped by the controller. The packaged GUI still depends on the project files and installed Python. Its adjacent JSON config stores their locations.

The service runs while the process and PC remain awake. Windows autostart and cloud hosting are not installed. Both game HTTPS (8443) and dashboard HTTP (8765) bind to loopback.

## Updating and troubleshooting

Close the game, stop/start the backend, then refresh the browser after code changes. Restarting only the game leaves the old persistent backend code loaded. GUI changes require rebuilding the packaged controller; backend changes do not.

Controller logs: `outputs/dirtforever/runtime/controller/`. Game captures: `outputs/dirtforever/runtime/persistent/captures/`. The game can request old event IDs after a profile switch; retain issued-event history rather than deleting those IDs to dismiss an error.

## Backups

With the service stopped, back up `outputs/dirtforever/runtime/persistent/` together with `outputs/dirtforever/runtime/issued-events.json`. These contain schedules, published definitions, scores, leagues and reward-offer state. They are gitignored: pushing source does not back them up. Old preparation manifests and their results stay in their own runtime folders.
