"""Build a self-contained Windows standalone release EXE (no Python install needed)."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def _add_data_arg(source: Path, dest: str) -> str:
    return f"{source}{os.pathsep}{dest}"


def collect_data_args() -> list[str]:
    entries = [
        (ROOT / "web/dr1", "web/dr1"),
        (ROOT / "outputs/delta-model/model-input.json", "outputs/delta-model"),
        (ROOT / "outputs/delta-model/model-config.json", "outputs/delta-model"),
        (ROOT / "outputs/catalog/schemaDirtRally.xml", "outputs/catalog"),
        (ROOT / "outputs/dirtforever/data/dr1", "outputs/dirtforever/data/dr1"),
        (ROOT / "outputs/dirtforever/data/dr1", "data/dr1"),
        (ROOT / "outputs/capture-egonet.py", "outputs"),
        (ROOT / "tools/catalog/Extract_DR1Catalog.py", "tools/catalog"),
        (ROOT / "Generate-DR1Events.py", "."),
        (ROOT / "Start-DR1.py", "."),
        (ROOT / "Start-DR1Server.py", "."),
    ]
    for js in sorted((ROOT / "outputs").glob("*.js")):
        entries.append((js, "outputs"))

    args: list[str] = []
    for src, dst in entries:
        if not src.exists():
            raise FileNotFoundError(f"Required bundle asset missing: {src}")
        args += ["--add-data", _add_data_arg(src, dst)]
    return args


def collect_hidden_imports() -> list[str]:
    modules = [
        "frida",
        "frida._frida",
        "cryptography",
        "cryptography.x509",
        "cryptography.hazmat.backends.openssl",
        "cryptography.hazmat.primitives.asymmetric.rsa",
        "cryptography.hazmat.primitives.ciphers",
        "cryptography.hazmat.primitives.ciphers.algorithms",
        "cryptography.hazmat.primitives.ciphers.modes",
        "dr1",
        "dr1.delta_model",
        "dr1.event_timers",
        "dr1.persistent",
        "dr1.setup",
        "dr1server",
        "dr1server.admin",
        "dr1server.constants",
        "dr1server.delta",
        "dr1server.dispatcher",
        "dr1server.events",
        "dr1server.issued",
        "dr1server.league_standings",
        "dr1server.leagues",
        "dr1server.lifecycle",
        "dr1server.replenish",
        "dr1server.result_store",
        "dr1server.rewards",
        "dr1server.rotation",
        "dr1server.server",
        "dr2server",
        "dr2server.egonet",
        "dr2server.httpd",
    ]
    args: list[str] = []
    for mod in modules:
        args += ["--hidden-import", mod]
    return args


def build(onefile: bool = True, name: str = "DR1-Server", make_zip: bool = False) -> Path:
    env = os.environ.copy()
    local = ROOT / "work/runtime/packaging"
    if local.is_dir():
        env["PYTHONPATH"] = str(local) + os.pathsep + env.get("PYTHONPATH", "")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onefile" if onefile else "--onedir",
        "--name",
        name,
        "--paths",
        str(ROOT),
        "--paths",
        str(ROOT / "outputs/dirtforever"),
        "--collect-all",
        "frida",
        "--collect-submodules",
        "cryptography",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "work/runtime/ui-build"),
        "--specpath",
        str(ROOT / "work/runtime"),
    ]
    cmd += collect_hidden_imports()
    cmd += collect_data_args()
    cmd.append(str(ROOT / "DR1-Server-Control.py"))

    subprocess.run(cmd, env=env, cwd=ROOT, check=True)

    if onefile:
        output = ROOT / "dist" / f"{name}.exe"
        if not output.is_file():
            raise FileNotFoundError(f"Expected EXE was not produced: {output}")
        return output

    folder = ROOT / "dist" / name
    legacy_config = folder / "DR1-Server-Control.json"
    if legacy_config.exists():
        legacy_config.unlink()
    exe = folder / f"{name}.exe"
    if not exe.is_file():
        raise FileNotFoundError(f"Expected EXE was not produced: {exe}")
    if make_zip:
        archive = ROOT / "dist" / f"{name}-Portable.zip"
        if archive.exists():
            archive.unlink()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(folder.rglob("*")):
                if item.is_file():
                    zf.write(item, item.relative_to(folder.parent))
        print(archive)
    return exe


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--onefile",
        action="store_true",
        default=True,
        help="Build a single standalone EXE (default)",
    )
    mode.add_argument(
        "--onedir",
        action="store_true",
        help="Build an unpacked directory (faster startup, optionally zipped with --zip)",
    )
    parser.add_argument("--name", default="DR1-Server", help="Output executable base name")
    parser.add_argument(
        "--zip",
        action="store_true",
        help="When using --onedir, also build dist/<name>-Portable.zip",
    )
    args = parser.parse_args(argv)
    output = build(onefile=not args.onedir, name=args.name, make_zip=args.zip)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
