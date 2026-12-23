"""Zero-CLI first-run setup: Steam discovery, pure-Python catalog extraction, and local certs."""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import json
import os
import re
import shutil
import struct
import sys
import urllib.request
from pathlib import Path

SCHEMA_SHA256 = "d134bad77711cdb8a66fa82488eb6b08a23ee878159ba08a7a7c05317c3ed95b"
SCHEMA_URL = (
    "https://raw.githubusercontent.com/EgoEngineModding/Ego-Engine-Modding/"
    "1dfcde731d9fc4feef351c862471a002a58ea132/src/EgoDatabaseEditor/schema/schemaDirtRally.xml"
)
REQUIRED_CATALOG_FILES = (
    "selected-tables.json",
    "language.json",
    "rally-stages.csv",
    "cars.csv",
)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Return read-only application resource root (PyInstaller bundle or repo root)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[1]


def user_data_root() -> Path:
    """Return writable user state root (AppData when frozen, repo root from source)."""
    if is_frozen():
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        return base / "DR1Preservation"
    return resource_root()


def runtime_paths(data_root: Path | None = None) -> dict[str, Path]:
    """Resolve all runtime/config/resource paths for both source and standalone EXE runs."""
    res = resource_root()
    if data_root is None and not is_frozen():
        return {
            "resources": res,
            "data": res / "outputs/dirtforever/runtime/persistent",
            "catalog": res / "outputs/catalog-discovery/runtime",
            "certs": res / "outputs/dr1-certs",
            "registry": res / "outputs/dirtforever/runtime/issued-events.json",
            "logs": res / "outputs/dirtforever/runtime/controller",
            "captures": res / "outputs/dirtforever/runtime/launcher-captures",
            "delta_model": res / "outputs/delta-model/model-input.json",
            "delta_config_bundled": res / "outputs/delta-model/model-config.json",
            "delta_config": res / "outputs/delta-model/model-config.json",
            "schema": res / "outputs/catalog/schemaDirtRally.xml",
            "user_settings": res / "outputs/dirtforever/runtime/controller/user-settings.json",
        }
    base = Path(data_root).resolve() if data_root is not None else user_data_root()
    return {
        "resources": res,
        "data": base / "persistent",
        "catalog": base / "catalog",
        "certs": base / "certs",
        "registry": base / "issued-events.json",
        "logs": base / "logs",
        "captures": base / "logs/captures",
        "delta_model": res / "outputs/delta-model/model-input.json",
        "delta_config_bundled": res / "outputs/delta-model/model-config.json",
        "delta_config": base / "delta-model-config.json",
        "schema": res / "outputs/catalog/schemaDirtRally.xml",
        "user_settings": base / "user-settings.json",
    }


def load_user_settings(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_user_settings(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def normalize_game_dir(candidate: Path | str | None) -> Path | None:
    if not candidate:
        return None
    p = Path(candidate)
    if p.is_file() and p.name.lower() == "drt.exe":
        p = p.parent
    if (p / "drt.exe").is_file() and (p / "game.bin").is_file():
        return p.resolve()
    return None


def _steam_library_roots() -> list[Path]:
    roots: list[Path] = []
    steam_dirs: list[Path] = []
    if os.name == "nt":
        try:
            import winreg

            for hive, subkey, value in [
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
            ]:
                try:
                    with winreg.OpenKey(hive, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, value)
                        if val:
                            steam_dirs.append(Path(val))
                except OSError:
                    continue
        except ImportError:
            pass
    for default in (
        Path(r"C:\Program Files (x86)\Steam"),
        Path(r"C:\Program Files\Steam"),
    ):
        if default not in steam_dirs:
            steam_dirs.append(default)

    seen: set[str] = set()
    for steam in steam_dirs:
        if not steam.is_dir():
            continue
        for lib in [steam]:
            key = str(lib).lower()
            if key not in seen:
                seen.add(key)
                roots.append(lib)
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            try:
                text = vdf.read_text(encoding="utf-8", errors="ignore")
                for match in re.finditer(r'"path"\s+"([^"]+)"', text):
                    raw = match.group(1).replace("\\\\", "\\")
                    lib_path = Path(raw)
                    key = str(lib_path).lower()
                    if key not in seen and lib_path.is_dir():
                        seen.add(key)
                        roots.append(lib_path)
            except OSError:
                pass
    return roots


def find_steam_game(saved_path: Path | str | None = None) -> Path | None:
    """Locate the installed DiRT Rally directory from saved config or Steam libraries."""
    found = normalize_game_dir(saved_path)
    if found is not None:
        return found
    for lib in _steam_library_roots():
        found = normalize_game_dir(lib / "steamapps" / "common" / "DiRT Rally")
        if found is not None:
            return found
    return None


def _decrypt_nefs_entries(
    exe_bytes: bytes, archive_path: Path, plan: list[dict], out: Path
) -> None:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key_hex = exe_bytes[0xBF6420 + 36 : 0xBF6420 + 36 + 64].decode("ascii")
    key_bytes = bytes.fromhex(key_hex)
    allowed = {"database.bin", "database_1.bin", "database_patch.bin", "language_eng.lng"}
    with archive_path.open("rb") as archive:
        for item in plan:
            name = item["name"]
            if name not in allowed:
                raise ValueError(f"Unexpected extraction name: {name}")
            archive.seek(int(item["offset"]))
            buf = archive.read(int(item["stored"]))
            if len(buf) != int(item["stored"]):
                raise ValueError(f"Truncated archive while reading {name}")
            decryptor = Cipher(algorithms.AES(key_bytes), modes.ECB()).decryptor()
            plain = decryptor.update(buf) + decryptor.finalize()
            (out / name).write_bytes(plain[: int(item["size"])])


def catalog_ready(catalog_dir: Path) -> bool:
    return all((catalog_dir / name).is_file() for name in REQUIRED_CATALOG_FILES)


def ensure_catalog(game_dir: Path, catalog_dir: Path, schema_path: Path | None = None) -> Path:
    """Extract read-only DR1 catalog in pure Python if not already extracted."""
    catalog_dir = Path(catalog_dir).resolve()
    if catalog_ready(catalog_dir):
        return catalog_dir
    game = normalize_game_dir(game_dir)
    if game is None:
        raise FileNotFoundError(f"DiRT Rally installation not found at: {game_dir}")
    if catalog_dir == game or game in catalog_dir.parents:
        raise ValueError("Catalog output must be outside the game installation")

    res = resource_root()
    import importlib.util

    extractor_path = res / "tools/catalog/Extract_DR1Catalog.py"
    if extractor_path.is_file():
        spec = importlib.util.spec_from_file_location("dr1_catalog_extractor", extractor_path)
        extractor = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(extractor)
        EXE_SHA = extractor.EXE_SHA
        archive_plan = extractor.archive_plan
        parse_database = extractor.parse_database
        parse_language = extractor.parse_language
        write_csv = extractor.write_csv
    else:
        if str(res) not in sys.path:
            sys.path.insert(0, str(res))
        from tools.catalog.Extract_DR1Catalog import (
            EXE_SHA,
            archive_plan,
            parse_database,
            parse_language,
            write_csv,
        )

    exe_bytes = (game / "drt.exe").read_bytes()
    plan = archive_plan(exe_bytes, (game / "game.bin").stat().st_size)
    catalog_dir.mkdir(parents=True, exist_ok=True)

    cached = catalog_dir / "schema.xml"
    bundled = schema_path or (res / "outputs/catalog/schemaDirtRally.xml")
    if bundled and Path(bundled).is_file():
        schema = Path(bundled).read_bytes()
    elif cached.is_file():
        schema = cached.read_bytes()
    else:
        schema = urllib.request.urlopen(SCHEMA_URL, timeout=30).read()
    if hashlib.sha256(schema).hexdigest() != SCHEMA_SHA256:
        raise ValueError("Unexpected schema version/content")
    cached.write_bytes(schema)

    _decrypt_nefs_entries(exe_bytes, game / "game.bin", plan, catalog_dir)
    tables = parse_database((catalog_dir / "database.bin").read_bytes(), schema)
    language = parse_language((catalog_dir / "language_eng.lng").read_bytes())

    selected = [
        "track_model",
        "track",
        "vehicle",
        "vehicle_model",
        "vehicle_class",
        "manufacturer",
        "country",
        "track_model_conditions",
        "track_lighting_types",
        "weather_types",
        "rally_event_weather",
    ]
    (catalog_dir / "selected-tables.json").write_text(
        json.dumps({k: tables[k] for k in selected}, indent=2), encoding="utf-8"
    )

    def label(key: str) -> str:
        return language.get("db_" + key, language.get(key, key))

    stages = []
    for r in tables["track_model"]:
        if not r["enable_in_rally"]:
            continue
        route = "/".join(r[k] for k in ("folder_string", "file_string", "route_string"))
        stages.append(
            dict(
                name=label(r["name_string_id"]),
                track_model_id=r["id"],
                track_id=r["track_id"],
                country_raw_id=r["country_id"],
                region=r["region"],
                length_m=r["length"],
                asset_route=route,
                installed=(game / "tracks/locations" / route).is_dir(),
                name_key=r["name_string_id"],
                status="extracted; wire-country mapping not inferred",
            )
        )
    models = {r["id"]: r for r in tables["vehicle_model"]}
    makers = {r["id"]: r for r in tables["manufacturer"]}
    classes = {r["id"]: r for r in tables["vehicle_class"]}
    cars = []
    for r in tables["vehicle"]:
        m = models[r["vehicle_model_id"]]
        maker = makers[m["manufacturer_id"]]
        cars.append(
            dict(
                name=label(maker["name_string_id"]) + " " + label(m["full_name_string_id"]),
                vehicle_id=r["id"],
                class_id=r["vehicle_class_id"],
                class_name=label(classes[r["vehicle_class_id"]]["type_string_id"]),
                asset_code=r["file_string"],
                model_id=r["vehicle_model_id"],
                installed=(game / "cars/models" / r["file_string"]).is_dir(),
            )
        )
    write_csv(catalog_dir / "rally-stages.csv", stages)
    write_csv(catalog_dir / "cars.csv", cars)
    write_csv(
        catalog_dir / "classes.csv",
        [
            dict(
                name=label(r["type_string_id"]),
                id=r["id"],
                rally=r["enable_in_rally"],
                hillclimb=r["enable_in_hillclimb"],
                rallycross=r["enable_in_rallycross"],
            )
            for r in tables["vehicle_class"]
        ],
    )
    write_csv(catalog_dir / "conditions.csv", tables["track_model_conditions"])
    (catalog_dir / "language.json").write_text(
        json.dumps(language, ensure_ascii=False), encoding="utf-8"
    )
    (catalog_dir / "summary.json").write_text(
        json.dumps(
            {
                "exe_sha256": EXE_SHA,
                "schema_sha256": SCHEMA_SHA256,
                "rally_stages": len(stages),
                "cars": len(cars),
                "classes": len(tables["vehicle_class"]),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return catalog_dir


def _cert_still_valid(cert_path: Path, min_days: int = 7) -> bool:
    if not cert_path.is_file():
        return False
    try:
        from cryptography import x509

        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        now = dt.datetime.now(dt.timezone.utc)
        return (
            cert.not_valid_before_utc
            <= now
            < (cert.not_valid_after_utc - dt.timedelta(days=min_days))
        )
    except Exception:
        return False


def ensure_certificates(cert_dir: Path, reuse_dirtforever: bool = True) -> Path:
    """Ensure local DR1 TLS leaf + CA exist (reuses DirtForever CA if installed, else self-signed)."""
    cert_dir = Path(cert_dir).resolve()
    required = [
        cert_dir / n for n in ("server-cert.pem", "server-key.pem", "issuer.der", "issuer.pem")
    ]
    if all(p.is_file() for p in required) and _cert_still_valid(cert_dir / "server-cert.pem"):
        return cert_dir

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = dt.datetime.now(dt.timezone.utc)
    ca = None
    ca_key = None

    if reuse_dirtforever and os.environ.get("APPDATA"):
        df_dir = Path(os.environ["APPDATA"]) / "DirtForever" / "certs"
        df_cert = df_dir / "dr2server-cert.pem"
        df_key = df_dir / "dr2server-key.pem"
        if df_cert.is_file() and df_key.is_file() and _cert_still_valid(df_cert, min_days=1):
            try:
                loaded_ca = x509.load_pem_x509_certificate(df_cert.read_bytes())
                loaded_key = serialization.load_pem_private_key(df_key.read_bytes(), password=None)
                if loaded_ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
                    ca, ca_key = loaded_ca, loaded_key
            except Exception:
                ca, ca_key = None, None

    cert_dir.mkdir(parents=True, exist_ok=True)
    if ca is None or ca_key is None:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DiRT Preservation Local CA")])
        ca = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(False, False, False, False, False, True, True, False, False),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False
            )
            .sign(ca_key, hashes.SHA256())
        )
        (cert_dir / "ca-key.pem").write_bytes(
            ca_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )

    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (
        x509.CertificateBuilder()
        .subject_name(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "prod.egonet.codemasters.com")])
        )
        .issuer_name(ca.subject)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(max(now - dt.timedelta(minutes=5), ca.not_valid_before_utc))
        .not_valid_after(min(now + dt.timedelta(days=365), ca.not_valid_after_utc))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("prod.egonet.codemasters.com"),
                    x509.DNSName("localhost"),
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                    x509.IPAddress(ipaddress.ip_address("159.153.126.42")),
                ]
            ),
            critical=False,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.KeyUsage(True, False, True, False, False, False, False, False, False),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )

    (cert_dir / "server-cert.pem").write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    (cert_dir / "server-key.pem").write_bytes(
        leaf_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (cert_dir / "issuer.der").write_bytes(ca.public_bytes(serialization.Encoding.DER))
    (cert_dir / "issuer.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    return cert_dir


def ensure_writable_delta_config(bundled_path: Path, target_path: Path) -> Path:
    if target_path == bundled_path or target_path.is_file():
        return target_path
    if bundled_path.is_file():
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bundled_path, target_path)
    return target_path


def ensure_ready(
    game_dir: Path | str | None = None,
    data_root: Path | None = None,
    status_cb=None,
) -> dict[str, Path]:
    """Run all first-run setup steps idempotently and return resolved paths."""
    paths = runtime_paths(data_root)
    settings = load_user_settings(paths["user_settings"])
    game = find_steam_game(game_dir or settings.get("game_dir"))
    if game is None:
        raise FileNotFoundError(
            "Could not find DiRT Rally (drt.exe + game.bin). Select your game folder first."
        )
    paths["game_dir"] = game
    paths["game_exe"] = game / "drt.exe"
    if settings.get("game_dir") != str(game):
        settings["game_dir"] = str(game)
        save_user_settings(paths["user_settings"], settings)

    if not catalog_ready(paths["catalog"]):
        if status_cb:
            status_cb("Extracting game catalog (one-time setup)…")
        ensure_catalog(game, paths["catalog"], paths["schema"])

    if status_cb:
        status_cb("Checking local TLS certificates…")
    ensure_certificates(paths["certs"])
    ensure_writable_delta_config(paths["delta_config_bundled"], paths["delta_config"])
    paths["data"].mkdir(parents=True, exist_ok=True)
    paths["logs"].mkdir(parents=True, exist_ok=True)
    return paths
