"""Build a Windows desktop launcher (project and existing Python remain external)."""

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    env = os.environ.copy()
    local = ROOT / "work/runtime/packaging"
    if local.is_dir():
        env["PYTHONPATH"] = str(local) + os.pathsep + env.get("PYTHONPATH", "")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--windowed",
            "--onedir",
            "--name",
            "DR1-Server",
            "--distpath",
            str(ROOT / "dist"),
            "--workpath",
            str(ROOT / "work/runtime/ui-build"),
            "--specpath",
            str(ROOT / "work/runtime"),
            str(ROOT / "DR1-Server-Control.py"),
        ],
        env=env,
        cwd=ROOT,
        check=True,
    )
    folder = ROOT / "dist/DR1-Server"
    (folder / "DR1-Server-Control.json").write_text(
        json.dumps({"project": str(ROOT), "python": sys.executable}, indent=2)
    )
    print(folder / "DR1-Server.exe")
