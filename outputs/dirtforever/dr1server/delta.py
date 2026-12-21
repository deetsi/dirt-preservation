"""Opt-in local delta fixture. This RPC cannot identify the caller's event/mode."""

import json
from pathlib import Path
from dr2server.egonet import Int64

MATCH_FIELDS = ("TrackId", "VehicleClassId", "WeatherId", "LightingId")


def load_delta(event_file, enabled=False):
    if not enabled:
        return None
    if event_file is None:
        raise ValueError("Delta serving requires an event file")
    document = json.loads(Path(event_file).read_text(encoding="utf-8"))
    config = document.get("Delta")
    if not isinstance(config, dict) or set(config) != {"Match", "OverallTimeMs", "SplitTimesMs"}:
        raise ValueError("Delta requires Match, OverallTimeMs and ten explicit SplitTimesMs")
    result = validate_delta(config)
    stage = document["StageData"]["Stages"][0]
    if result["match"]["TrackId"] != stage["TrackModelId"]:
        raise ValueError("Delta TrackId must match the configured stage model")
    return result


def validate_delta(config):
    if not isinstance(config, dict) or set(config) != {"Match", "OverallTimeMs", "SplitTimesMs"}:
        raise ValueError("Delta requires Match, OverallTimeMs and ten explicit SplitTimesMs")
    match = config["Match"]
    if (
        not isinstance(match, dict)
        or set(match) != set(MATCH_FIELDS)
        or any(type(match[k]) is not int or not 0 <= match[k] < 2**31 for k in MATCH_FIELDS)
    ):
        raise ValueError("Delta.Match must contain four nonnegative int32 IDs")
    overall, splits = config["OverallTimeMs"], config["SplitTimesMs"]
    if type(overall) is not int or not 0 < overall < 2**63:
        raise ValueError("Delta OverallTimeMs must be a positive int64")
    if (
        not isinstance(splits, list)
        or len(splits) != 10
        or any(type(v) is not int or not 0 <= v < 2**63 for v in splits)
    ):
        raise ValueError("Delta SplitTimesMs requires ten explicit nonnegative int64 values")
    # Never invent split locations, durations, or missing-value sentinels.
    return {
        "match": dict(match),
        "data": {
            "OverallTime": Int64(overall),
            **{f"Split{i+1}": Int64(v) for i, v in enumerate(splits)},
        },
    }


def delta_response(config, payload):
    if (
        not isinstance(payload, dict)
        or set(payload) != set(MATCH_FIELDS)
        or any(type(payload[k]) is not int for k in MATCH_FIELDS)
    ):
        return 400, None
    selected = select_delta(config, payload)
    if selected is None:
        return 501, None
    return 200, {"Data": selected["data"]}


def select_delta(config, match):
    if config is None:
        return None
    if "match" in config:  # Legacy fixture API remains supported.
        return config if match == config["match"] else None
    entry = config.get("entries", {}).get(tuple(match[k] for k in MATCH_FIELDS))
    if entry is not None:
        return entry
    resolver = config.get("resolver")
    if callable(resolver):
        return resolver(match)
    return None


def load_registry(registry_file=None, fallback=None, enabled=False):
    """Merge exact tuples; a registry may repeat the Daily fallback only identically."""
    if not enabled:
        return None
    entries = {}
    if registry_file is not None:
        document = json.loads(Path(registry_file).read_text(encoding="utf-8"))
        if (
            not isinstance(document, dict)
            or set(document) != {"schema_version", "deltas"}
            or type(document["schema_version"]) is not int
            or document["schema_version"] != 1
            or not isinstance(document["deltas"], list)
        ):
            raise ValueError("Delta registry requires schema_version1 and deltas list")
        for raw in document["deltas"]:
            entry = validate_delta(raw)
            key = tuple(entry["match"][k] for k in MATCH_FIELDS)
            if key in entries:
                raise ValueError(f"Duplicate delta tuple: {key}")
            entries[key] = entry
    if fallback is not None:
        for item in fallback if isinstance(fallback, list) else [fallback]:
            key = tuple(item["match"][k] for k in MATCH_FIELDS)
            if key in entries and (
                {k: v.value for k, v in entries[key]["data"].items()}
                != {k: v.value for k, v in item["data"].items()}
            ):
                raise ValueError(f"Registry conflicts with Daily fixture: {key}")
            entries[key] = item
    if not entries:
        raise ValueError("Enabled delta serving requires at least one configured tuple")
    return {"entries": entries}
