"""Run DR1 tests and style checks without launching the game or live server.

Usage: python tools/check.py [--tests-only]
Install requirements-dev.txt for formatting checks. Node.js checks browser syntax.
The standalone certificate diagnostic is intentionally not imported by discovery.
"""

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "outputs/dirtforever"
FORMATTED_ROOT_FILES = [
    "Generate-DR1Events.py",
    "Start-DR1.py",
    "Start-DR1Server.py",
    "DR1-Server-Control.py",
    "tools/packaging/Build-DR1ServerControl.py",
    "dr1/event_timers.py",
    "dr1/persistent.py",
    "dr1/setup.py",
]


def run(command, cwd=ROOT, env=None):
    print("\n> " + " ".join(map(str, command)), flush=True)
    return subprocess.run(command, cwd=cwd, env=env).returncode == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tests-only", action="store_true", help="Explicitly skip style checks")
    args = parser.parse_args()
    results = []
    results.append(
        run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_dr1*.py",
                "-q",
            ],
            SERVER,
        )
    )
    modules = [
        "work." + p.stem
        for p in sorted((ROOT / "work").glob("test_dr1*.py"))
        if p.stem != "test_dr1_issuer"
    ]
    modules.append("work.test_catalog_extractor")
    results.append(run([sys.executable, "-m", "unittest", *modules, "-q"]))
    print(
        "Certificate-store diagnostic is optional; run separately with investigation dependencies."
    )
    if not args.tests_only:
        env = os.environ.copy()
        bundled = ROOT / "work/runtime/quality-tools"
        if importlib.util.find_spec("black") is None and (bundled / "black").exists():
            env["PYTHONPATH"] = str(bundled) + os.pathsep + env.get("PYTHONPATH", "")
        results.append(
            run(
                [
                    sys.executable,
                    "-m",
                    "black",
                    "--check",
                    "--line-length",
                    "100",
                    "outputs/dirtforever/dr1server",
                    "tools",
                    *FORMATTED_ROOT_FILES,
                ],
                env=env,
            )
        )
        node = shutil.which("node")
        if node:
            results.append(run([node, "--check", "web/dr1/dashboard.js"]))
        else:
            print("Node.js is required for the browser syntax check.")
            results.append(False)
        if shutil.which("git"):
            results.append(run(["git", "diff", "--check"]))
    print(
        "\nAll requested checks passed." if all(results) else "\nChecks failed; see output above."
    )
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
