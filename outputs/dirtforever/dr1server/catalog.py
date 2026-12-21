"""Offline DR1 evidence catalogue. Never infers wire IDs from asset names."""

import argparse
import json
from pathlib import Path, PurePosixPath

DEFAULT = Path(__file__).resolve().parents[1] / "data/dr1/catalog.json"


def _id(value):
    return type(value) is int and 0 <= value < 2**31


def validate(document):
    if document.get("schema_version") != 1:
        raise ValueError("Unsupported catalogue schema")
    for collection in ("stages", "vehicles", "classes"):
        rows = document.get(collection)
        if not isinstance(rows, list):
            raise ValueError(f"{collection} must be a list")
        keys = set()
        for row in rows:
            key = row.get("key")
            if not isinstance(key, str) or not key or key in keys:
                raise ValueError(f"{collection}: missing/duplicate key")
            keys.add(key)
            if not isinstance(row.get("evidence"), list) or not row["evidence"]:
                raise ValueError(f"{key}: evidence required")
    for stage in document["stages"]:
        route = PurePosixPath(stage["asset_route"])
        if (
            route.is_absolute()
            or ".." in route.parts
            or "\\" in stage["asset_route"]
            or ":" in stage["asset_route"]
        ):
            raise ValueError("asset_route must be a safe relative POSIX path")
        if stage["discipline"] != "rally":
            raise ValueError("Initial verified catalogue supports rally only")
        if not _id(stage["track_model_id"]) or not _id(stage["country_db_id"]):
            raise ValueError("Invalid stage IDs")
        if type(stage["section_count"]) is not int or not 1 <= stage["section_count"] <= 10:
            raise ValueError("Invalid section count")
        seen = set()
        for condition in stage["conditions"]:
            fields = (
                "event_weather_id",
                "event_time_of_day_id",
                "delta_weather_id",
                "delta_lighting_id",
            )
            if any(not _id(condition[k]) for k in fields):
                raise ValueError("Invalid condition IDs")
            identity = tuple(condition[k] for k in fields)
            if identity in seen:
                raise ValueError("Duplicate condition")
            seen.add(identity)
    class_keys = {c["key"] for c in document["classes"]}
    for row in document["classes"] + document["vehicles"]:
        if row.get("restriction_status") not in ("unverified", "verified"):
            raise ValueError("Invalid restriction status")
        restriction_id = row.get("restriction_id")
        if restriction_id is not None and not _id(restriction_id):
            raise ValueError("Invalid restriction ID")
        if row["restriction_status"] == "verified" and restriction_id is None:
            raise ValueError("Verified restriction needs its own ID")
    for row in document["classes"]:
        if not _id(row["delta_class_id"]):
            raise ValueError("Invalid delta class ID")
    for row in document["vehicles"]:
        if row["class_key"] not in class_keys or not _id(row["submission_vehicle_id"]):
            raise ValueError("Unknown vehicle class or invalid submission ID")
    return document


def load(path=DEFAULT):
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def restriction(catalog, kind, key):
    """Compile only separately verified catalogue restriction IDs."""
    collections = {
        "single_vehicle": ("vehicles", "VehicleIDs"),
        "vehicle_class": ("classes", "VehicleClassIDs"),
    }
    if kind not in collections:
        raise ValueError("Unknown restriction kind")
    collection, field = collections[kind]
    row = next((r for r in catalog[collection] if r["key"] == key), None)
    if row is None or row["restriction_status"] != "verified":
        raise ValueError(f"Restriction mapping not verified: {kind}/{key}")
    return {
        "VehicleIDs": [row["restriction_id"]] if field == "VehicleIDs" else [],
        "VehicleClassIDs": [row["restriction_id"]] if field == "VehicleClassIDs" else [],
    }


def inventory(game_root):
    """Folder names only; no game contents, user data or guessed track names."""
    root = Path(game_root)
    locations = root / "tracks/locations"
    cars = root / "cars/models"
    if not locations.is_dir() or not cars.is_dir():
        raise ValueError("Expected DR1 tracks/locations and cars/models directories")
    return {
        "asset_routes": sorted(
            p.relative_to(locations).as_posix() for p in locations.glob("*/*/route_*") if p.is_dir()
        ),
        "vehicle_asset_codes": sorted(p.name for p in cars.iterdir() if p.is_dir()),
    }


def audit(catalog, installed=None):
    report = {
        "verified_stage_count": len(catalog["stages"]),
        "verified_condition_count": sum(len(s["conditions"]) for s in catalog["stages"]),
        "restriction_blockers": [
            f'{kind}/{r["key"]}'
            for kind in ("vehicles", "classes")
            for r in catalog[kind]
            if r["restriction_status"] != "verified"
        ],
        "scope": "rally only; discovered asset routes are not automatically eligible",
    }
    if installed is not None:
        known = {s["asset_route"] for s in catalog["stages"]}
        found = set(installed["asset_routes"])
        report.update(
            installed_asset_route_count=len(found),
            installed_vehicle_asset_count=len(installed["vehicle_asset_codes"]),
            missing_verified_routes=sorted(known - found),
            unmapped_asset_routes=sorted(found - known),
        )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT)
    parser.add_argument("--game-root", type=Path)
    args = parser.parse_args()
    try:
        document = load(args.catalog)
        print(
            json.dumps(
                audit(document, inventory(args.game_root) if args.game_root else None), indent=2
            )
        )
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"Catalogue audit failed: {exc}\n")


if __name__ == "__main__":
    main()
