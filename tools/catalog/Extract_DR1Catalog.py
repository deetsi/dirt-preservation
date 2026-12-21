"""Read-only, build-pinned DR1 inventory. Raw files/output stay in ignored runtime/."""

import argparse, csv, hashlib, json, struct, subprocess, urllib.request
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
import sys

sys.path.insert(0, str(ROOT))
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally")
EXE_SHA = "0b0650f67045e360053fbe61f2f9619c48d7d81f19bb7358ae46438bb7624ed8"
SCHEMA_URL = "https://raw.githubusercontent.com/EgoEngineModding/Ego-Engine-Modding/1dfcde731d9fc4feef351c862471a002a58ea132/src/EgoDatabaseEditor/schema/schemaDirtRally.xml"


def cstring(data, offset):
    if not 0 <= offset < len(data):
        raise ValueError("String offset outside file")
    end = data.index(b"\0", offset)
    return data[offset:end].decode("utf-8")


def archive_plan(exe, archive_size):
    if hashlib.sha256(exe).hexdigest() != EXE_SHA:
        raise ValueError("Unsupported drt.exe build")
    h = 0xBF6420
    if exe[h : h + 4] != b"NeFS":
        raise ValueError("Missing NeFS header")
    _, version, count = struct.unpack_from("<III", exe, h + 100)
    if version != 0x10600:
        raise ValueError("Unsupported archive version")
    volumes, _, blocklo, _, entry, _, shared, _, names, blocks, volume, _ = struct.unpack_from(
        "<4H8I", exe, h + 128
    )
    if volumes != 1:
        raise ValueError("Expected single-volume archive")
    wanted = {"database.bin", "database_1.bin", "database_patch.bin", "language_eng.lng"}
    result = []
    for i in range(count):
        start, si, first, _ = struct.unpack_from("<QIII", exe, h + entry + i * 20)
        _, _, no, size, _ = struct.unpack_from("<5I", exe, h + shared + si * 20)
        name = cstring(exe, h + names + no)
        if name not in wanted:
            continue
        previous = 0
        for j in range((size + (blocklo << 15) - 1) // (blocklo << 15)):
            end, transform, _ = struct.unpack_from("<IHH", exe, h + blocks + (first + j) * 8)
            if transform != 4 or end <= previous or (end - previous) % 16:
                raise ValueError("Unsupported archive block transform")
            previous = end
        if not size <= previous <= size + 4096 or start + previous > archive_size:
            raise ValueError("Invalid file extent")
        result.append(dict(name=name, offset=start, size=size, stored=previous))
    if {x["name"] for x in result} != wanted or len(result) != len(wanted):
        raise ValueError("Missing/duplicate archive entries")
    return result


def parse_database(data, schema):
    if data[:4] == b"PBDN":
        if data[4:8] != bytes(4):
            raise ValueError("Unsupported patch flags")
        data = b"SBDN" + data[8:]
    xml = ET.fromstring(schema)
    tables = [t for t in xml if t.tag != "schemaVersion"]
    if data[:4] != b"SBDN" or struct.unpack_from("<I", data, 4)[0] != int(
        xml.find("schemaVersion").get("version")
    ):
        raise ValueError("Database/schema mismatch")
    offset = 12
    for t in tables:
        n = struct.unpack_from("<I", data, offset)[0]
        offset += n * (len(t.findall("field")) + 1) * 4 + 8
        if offset > len(data):
            raise ValueError("Table extends outside database")
    strings = offset + 4
    pos = 8
    result = {}
    for t in tables:
        if struct.unpack_from("<H", data, pos + 2)[0] != 0x2A2B:
            raise ValueError("Invalid table marker")
        n = struct.unpack_from("<I", data, pos + 4)[0]
        pos += 8
        rows = []
        for _ in range(n):
            if struct.unpack_from("<H", data, pos)[0] != 0x2A2D:
                raise ValueError("Invalid row marker")
            pos += 4
            row = {}
            for f in t.findall("field"):
                typ = f.get("type")
                v = struct.unpack_from("<f" if typ == "float" else "<i", data, pos)[0]
                pos += 4
                if typ == "string":
                    v = cstring(data, strings + v)
                elif typ == "bool":
                    if v not in (0, 1):
                        raise ValueError("Invalid boolean")
                    v = bool(v)
                row[f.get("name")] = v
            rows.append(row)
        result[t.get("name")] = rows
    return result


def parse_language(data):
    # Section structure documented by EgoEngineLibrary/Language; SIDA has a count word.
    sections = {}
    pos = 8
    while pos < len(data):
        tag = data[pos : pos + 4]
        size = struct.unpack_from(">I", data, pos + 4)[0]
        pos += 8
        if tag == b"SIDA":
            count = struct.unpack_from(">I", data, pos)[0]
            pos += 4
            if size != count * 8:
                raise ValueError("Language entry count mismatch")
        if pos + size > len(data):
            raise ValueError("Truncated language section")
        sections[tag] = data[pos : pos + size]
        pos += size
    a, keys, values = (sections[k] for k in (b"SIDA", b"SIDB", b"LNGB"))
    return {cstring(keys, k): cstring(values, v) for k, v in struct.iter_unpack(">II", a)}


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game", type=Path, default=GAME)
    p.add_argument("--output", type=Path, default=ROOT / "outputs/catalog-discovery/runtime")
    p.add_argument("--schema", type=Path)
    a = p.parse_args()
    game = a.game.resolve()
    out = a.output.resolve()
    if out == game or game in out.parents:
        raise ValueError("Output must be outside game installation")
    plan = archive_plan((game / "drt.exe").read_bytes(), (game / "game.bin").stat().st_size)
    out.mkdir(parents=True, exist_ok=True)
    cached = out / "schema.xml"
    schema = (
        a.schema.read_bytes()
        if a.schema
        else (
            cached.read_bytes()
            if cached.is_file()
            else urllib.request.urlopen(SCHEMA_URL, timeout=30).read()
        )
    )
    if (
        hashlib.sha256(schema).hexdigest()
        != "d134bad77711cdb8a66fa82488eb6b08a23ee878159ba08a7a7c05317c3ed95b"
    ):
        raise ValueError("Unexpected schema version/content")
    (out / "schema.xml").write_bytes(schema)
    (out / "extraction-plan.json").write_text(json.dumps(plan))
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-File",
            str(ROOT / "work/extract-dr1-db.ps1"),
            "-ExePath",
            str(game / "drt.exe"),
            "-ArchivePath",
            str(game / "game.bin"),
            "-PlanPath",
            str(out / "extraction-plan.json"),
            "-OutputDirectory",
            str(out),
        ],
        check=True,
    )
    tables = parse_database((out / "database.bin").read_bytes(), schema)
    language = parse_language((out / "language_eng.lng").read_bytes())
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
    (out / "selected-tables.json").write_text(
        json.dumps({k: tables[k] for k in selected}, indent=2), encoding="utf-8"
    )

    def label(key):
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
    write_csv(out / "rally-stages.csv", stages)
    write_csv(out / "cars.csv", cars)
    write_csv(
        out / "classes.csv",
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
    write_csv(out / "conditions.csv", tables["track_model_conditions"])
    patches = {}
    for name in ("database_1.bin", "database_patch.bin"):
        try:
            patches[name] = {
                k: v for k, v in parse_database((out / name).read_bytes(), schema).items() if v
            }
        except (ValueError, struct.error, IndexError) as e:
            patches[name] = {"parse_error": str(e)}
    (out / "patches.json").write_text(json.dumps(patches, indent=2))
    (out / "language.json").write_text(json.dumps(language, ensure_ascii=False), encoding="utf-8")
    summary = dict(
        exe_sha256=EXE_SHA,
        schema_url=SCHEMA_URL,
        schema_sha256=hashlib.sha256(schema).hexdigest(),
        tables=len(tables),
        rows=sum(map(len, tables.values())),
        rally_stages=len(stages),
        cars=len(cars),
        classes=len(tables["vehicle_class"]),
        conditions=len(tables["track_model_conditions"]),
        uninstalled_routes=[r["asset_route"] for r in stages if not r["installed"]],
        status="Base database extracted; inspect patches before promoting to active catalogue",
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    print("Output:", out)


if __name__ == "__main__":
    main()
