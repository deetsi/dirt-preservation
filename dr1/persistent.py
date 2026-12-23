"""Local persistent publisher. Game bridge and admin bind to loopback only."""

import copy
import csv
import importlib.util
import json
import secrets
import ssl
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from dr1.setup import resource_root

ROOT = resource_root()
SERVER = ROOT / "outputs/dirtforever"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))
from dr1server.constants import (
    MODE_RALLY,
    MODE_RALLYCROSS,
    MODE_HILLCLIMB,
    RESTART_OPTIONS,
    OPTION_REQUIRE_OWNED_CAR,
    STAGE_SERVICE_OPTIONS,
    COMPETITION_WAGER,
    SLOT_DAILY,
    SLOT_WEEKLY,
    SLOT_MONTHLY,
    SLOT_SPECIAL,
)
from dr1server.admin import create_admin_server
from dr1server.delta import validate_delta
from dr1server.events import load_event, SCHEMA
from dr1server.issued import transaction, remember
from dr1server.leagues import LeagueFixture
from dr1server.replenish import ensure_horizon
from dr1server.rotation import Rotation
from dr1server.server import create_probe, DR1Handler
from dr1.delta_model import HILLCLIMB_CLASS_IDS, RALLY_CLASS_IDS, load_wr_delta_model
from dr1.event_timers import expiry_for_slot

SLOT_LABELS = {
    0: "Daily 1",
    4: "Daily 2",
    1: "Weekly 1",
    5: "Weekly 2",
    2: "Monthly",
    3: "Special",
}
SLOT_ORDER = (0, 4, 1, 5, 2, 3)
DISCIPLINE_LABELS = {
    MODE_RALLY: "Rally",
    MODE_RALLYCROSS: "Rallycross",
    MODE_HILLCLIMB: "Hillclimb",
}


def build_delta_resolver(model_input_path, config_path=None, wr_offset_percent=None):
    """Build a dynamic Single Event WR delta resolver from the calibrated model."""
    model = load_wr_delta_model(model_input_path, config_path, wr_offset_percent)
    return make_resolver_from_model(model), {
        "enabled": True,
        "stages": model.stage_count,
        "wr_offset_percent": model.wr_offset_percent,
    }


def make_resolver_from_model(model):
    def resolve(match):
        track_id = match["TrackId"]
        class_id = match["VehicleClassId"]
        if not model.supports(track_id, class_id):
            return None
        estimate = model.estimate(
            track_id,
            class_id,
            weather_id=match["WeatherId"],
            lighting_id=match["LightingId"],
        )
        return validate_delta(
            {
                "Match": dict(match),
                "OverallTimeMs": estimate.overall_ms,
                "SplitTimesMs": estimate.protocol_split_times(),
            }
        )

    return resolve


def write_json(path, value):
    path = Path(path)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be an integer from {low} to {high}")
    return value


class Publisher:
    """Coordinate immutable schedules and league publication for one local player.

    The lock covers dashboard writes, game RPCs and queue maintenance. File
    transactions additionally serialize ID allocation with preparation scripts
    running in other processes. Neither lock makes this a multi-user service.
    """

    def __init__(self, root, source, registry=None):
        self.root = Path(root).resolve()
        self.source = Path(source).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.registry = (
            Path(registry).resolve()
            if registry is not None
            else SERVER / "runtime/issued-events.json"
        )
        self.rotation = self.root / "rotation.json"
        self.leagues = self.root / "leagues.json"
        self.settings_path = self.root / "settings.json"
        self.app = None
        self.last_error = None
        self.delta_model = None
        self.delta_config_path = None
        self.delta_info = {"enabled": False, "stages": 0, "wr_offset_percent": None}
        self.catalog = self.make_catalog()
        self._stages_by_id = {s["id"]: s for s in self.catalog["stages"]}
        self._cars_by_id = {c["id"]: c for c in self.catalog["cars"]}
        self._classes_by_id = {c["id"]: c for c in self.catalog["classes"]}
        self.template = json.loads((SERVER / "data/dr1/service-test.json").read_text())
        spec = importlib.util.spec_from_file_location(
            "persistent_generator", ROOT / "Generate-DR1Events.py"
        )
        self.generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.generator)

    def load_settings(self):
        defaults = {"new_player_friendly": False}
        if not self.settings_path.is_file():
            return defaults
        try:
            saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return defaults
        return {
            "new_player_friendly": bool(saved.get("new_player_friendly", False)),
        }

    def update_settings(self, patch):
        with self.lock:
            current = self.load_settings()
            if "new_player_friendly" in patch:
                if type(patch["new_player_friendly"]) is not bool:
                    raise ValueError("new_player_friendly must be Boolean")
                current["new_player_friendly"] = patch["new_player_friendly"]
            write_json(self.settings_path, current)
            return self.state()

    def attach_delta(self, model_input_path, config_path=None, wr_offset_percent=None):
        model = load_wr_delta_model(model_input_path, config_path, wr_offset_percent)
        self.delta_model = model
        self.delta_config_path = Path(config_path) if config_path is not None else None
        self.delta_info = {
            "enabled": True,
            "stages": model.stage_count,
            "wr_offset_percent": model.wr_offset_percent,
        }
        return make_resolver_from_model(model)

    def delta_catalog(self):
        with self.lock:
            if self.delta_model is None:
                return {"enabled": False, "wr_offset_percent": None, "classes": [], "stages": []}
            model = self.delta_model
            all_classes = [
                {
                    "id": cid,
                    "name": self._classes_by_id.get(cid, {}).get(
                        "name", model.classes[cid]["class_name"]
                    ),
                    "discipline": "rally" if cid in RALLY_CLASS_IDS else "hillclimb",
                }
                for cid in (*RALLY_CLASS_IDS, *HILLCLIMB_CLASS_IDS)
                if cid in model.classes
            ]
            rows = []
            for sid, st in sorted(
                model.stages.items(),
                key=lambda kv: (kv[1].get("discipline", ""), kv[1].get("region", 0), kv[0]),
            ):
                disc = st.get("discipline", "rally")
                cids = RALLY_CLASS_IDS if disc == "rally" else HILLCLIMB_CLASS_IDS
                targets = {}
                for cid in cids:
                    if model.supports(sid, cid):
                        targets[str(cid)] = model.estimate(
                            sid, cid, weather_id=0, lighting_id=0
                        ).overall_ms
                cat_stage = self._stages_by_id.get(sid, {})
                rows.append(
                    {
                        "id": sid,
                        "name": st["name"],
                        "location": cat_stage.get(
                            "location", "Pikes Peak" if disc == "hillclimb" else ""
                        ),
                        "surface": st["surface"],
                        "discipline": disc,
                        "length_m": round(st.get("asset_distance_m", 0)),
                        "targets_ms": targets,
                    }
                )
            return {
                "enabled": True,
                "wr_offset_percent": model.wr_offset_percent,
                "classes": all_classes,
                "stages": rows,
            }

    def update_delta_offset(self, wr_offset_percent):
        if isinstance(wr_offset_percent, bool) or not isinstance(wr_offset_percent, (int, float)):
            raise ValueError("wr_offset_percent must be a number")
        value = round(float(wr_offset_percent), 2)
        if not -25.0 <= value <= 50.0:
            raise ValueError("wr_offset_percent must be between -25 and 50")
        with self.lock:
            if self.delta_model is None:
                raise ValueError("Single Event WR delta serving is disabled")
            self.delta_model.wr_offset_percent = value
            self.delta_info = {
                "enabled": True,
                "stages": self.delta_model.stage_count,
                "wr_offset_percent": value,
            }
            if self.delta_config_path is not None and self.delta_config_path.is_file():
                try:
                    cfg = json.loads(self.delta_config_path.read_text(encoding="utf-8"))
                    if isinstance(cfg.get("wr_calibration"), dict):
                        cfg["wr_calibration"]["wr_offset_percent"] = value
                        write_json(self.delta_config_path, cfg)
                except OSError:
                    pass
            return self.delta_catalog()

    def make_catalog(self):
        tables = json.loads((self.source / "selected-tables.json").read_text(encoding="utf-8"))
        language = json.loads((self.source / "language.json").read_text(encoding="utf-8"))
        countries = {r["id"]: r["name"].replace("_", " ").title() for r in tables["country"]}
        stages = []
        for r in csv.DictReader(
            (self.source / "rally-stages.csv").read_text(encoding="utf-8-sig").splitlines()
        ):
            if r["installed"] != "True":
                continue
            family = r["asset_route"].split("/")[1].split("_rally_")[0]
            conditions = []
            for light, tid in [("day", 2), ("day_alt", 3), ("wet", 4), ("night", 5)]:
                for weather, wid in [("dry", 1), ("wet", 2)]:
                    a = f"lng_track_lighting_{family}_{light}"
                    b = f"lng_track_condition_{family}_{light}_{weather}"
                    if a in language and b in language:
                        conditions.append(
                            {
                                "time": tid,
                                "weather": wid,
                                "label": language[a] + " / " + language[b],
                            }
                        )
            stages.append(
                {
                    "id": int(r["track_model_id"]),
                    "name": r["name"].strip(),
                    "location": countries[int(r["country_raw_id"])],
                    "country": int(r["country_raw_id"]),
                    "mode": 27,
                    "conditions": conditions,
                }
            )
        for r in tables["track_model"]:
            mode = (
                31
                if r["enable_in_hillclimb"] and r["file_string"] == "pikes_peak"
                else 28 if r["enable_in_rallycross"] and not r["not_single_race"] else None
            )
            if mode:
                stages.append(
                    {
                        "id": r["id"],
                        "name": language.get("db_" + r["name_string_id"], r["name_string_id"]),
                        "location": countries.get(r["country_id"], "Unknown"),
                        "country": r["country_id"],
                        "mode": mode,
                        "conditions": [{"time": 2, "weather": 1, "label": "Day / Dry (candidate)"}],
                    }
                )
        classes = [
            {
                "id": r["id"],
                "name": language.get("db_" + r["type_string_id"], r["type_string_id"]),
                "modes": [
                    m
                    for key, m in [
                        ("enable_in_rally", 27),
                        ("enable_in_hillclimb", 31),
                        ("enable_in_rallycross", 28),
                    ]
                    if r[key]
                ],
            }
            for r in tables["vehicle_class"]
        ]
        cars = [
            {"id": int(r["vehicle_id"]), "name": r["name"], "class_id": int(r["class_id"])}
            for r in csv.DictReader(
                (self.source / "cars.csv").read_text(encoding="utf-8-sig").splitlines()
            )
            if r["installed"] == "True"
        ]
        # Wire TimeOfDayId uses track_lighting_condition, NOT the table row ID.
        times = [
            {
                "id": r["track_lighting_condition"],
                "label": r["lighting_id"].replace("_", " ").title(),
            }
            for r in tables["track_lighting_types"]
        ]
        weather = [
            {"id": r["id"], "label": r["weather_id"].replace("_", " ").title()}
            for r in tables["weather_types"]
        ]
        return {
            "stages": stages,
            "cars": cars,
            "classes": classes,
            "times": times,
            "weather": weather,
        }

    def initialize(self):
        with self.lock:
            if not self.rotation.exists():
                now = int(time.time())
                with transaction(self.registry) as issued:
                    first = max([99] + [int(k) for k in issued]) + 1
                    events, _ = self.build(secrets.randbits(32), first, self.source)
                    windows = []
                    for event in events:
                        event["EventMeta"]["ExpiryTime"] = expiry_for_slot(
                            event["EventMeta"]["EventType"],
                            datetime.fromtimestamp(now, timezone.utc),
                        )
                        path = self.root / f"event-{event['EventMeta']['EventId']}.json"
                        write_json(path, event)
                        raw, _ = load_event(path)
                        issued[str(raw["EventMeta"]["EventId"])] = raw
                        windows.append({"start": now, "event_file": path.name})
                write_json(
                    self.rotation,
                    {
                        "version": 1,
                        "windows": windows,
                        "replenish": {"source": str(self.source), "reserve": 3},
                    },
                )
            if not self.leagues.exists():
                write_json(
                    self.leagues,
                    {
                        "version": 3,
                        "leagues": [],
                        "created_at": int(time.time()),
                        "offline_standings": {"enabled": False},
                    },
                )
            if not (self.root / "rewards.json").exists():
                write_json(self.root / "rewards.json", {"calculated_events": []})
            self.maintain()

    def build(self, seed, first, source):
        settings = self.load_settings()
        special_type = "random"
        if settings.get("new_player_friendly"):
            import random as _random

            special_type = _random.Random(seed).choice(
                ["rally", "hillclimb", "rallycross", "wager"]
            )
        events, summary = self.generator.build(seed, first, source, special_type=special_type)
        tiers = json.loads((SERVER / "data/dr1/reward-policy.json").read_text())["tiers"]
        for event in events:
            if event["EventMeta"]["EventCompType"] != COMPETITION_WAGER:
                event["Rewards"]["TierRewards"] = copy.deepcopy(tiers)
        return events, summary

    def reroll(self, new_player_friendly=None):
        """Generate a fresh 6-slot active Online Event lineup with new immutable IDs."""
        with self.lock:
            if new_player_friendly is not None:
                if type(new_player_friendly) is not bool:
                    raise ValueError("new_player_friendly must be Boolean")
                self.update_settings({"new_player_friendly": new_player_friendly})
            now = int(time.time())
            with transaction(self.rotation) as rot_data, transaction(self.registry) as issued:
                first = (
                    max(
                        [99]
                        + [int(k) for k in issued]
                        + [
                            int(p.stem[6:])
                            for p in self.root.glob("event-*.json")
                            if p.stem[6:].isdigit()
                        ]
                    )
                    + 1
                )
                events, _ = self.build(secrets.randbits(32), first, self.source)
                windows = []
                for event in events:
                    event["EventMeta"]["ExpiryTime"] = expiry_for_slot(
                        event["EventMeta"]["EventType"],
                        datetime.fromtimestamp(now, timezone.utc),
                    )
                    path = self.root / f"event-{event['EventMeta']['EventId']}.json"
                    write_json(path, event)
                    raw, _ = load_event(path)
                    issued[str(raw["EventMeta"]["EventId"])] = raw
                    windows.append({"start": now, "event_file": path.name})
                rot_data["version"] = 1
                rot_data["windows"] = windows
                rot_data["replenish"] = {"source": str(self.source), "reserve": 3}
            self.maintain()
            return self.state()

    def maintain(self):
        with self.lock:
            try:
                ensure_horizon(
                    self.rotation,
                    int(time.time()),
                    self.registry,
                    builder=self.build,
                    expiry=expiry_for_slot,
                )
                if self.app:
                    rot = Rotation(self.rotation)
                    self.app.rotation = rot
                    self.app.issued_events.update(
                        {e["EventMeta"]["EventId"]: e for e in rot.events}
                    )
                    # Every published ordinary event uses the existing tier calculation.
                    self.app.reward_probe.calculated = [
                        e["EventMeta"]["EventId"]
                        for e in rot.events
                        if len(e["Rewards"]["TierRewards"]) == 3
                    ]
                self.last_error = None
            except Exception as exc:
                self.last_error = str(exc)
                raise

    def compile_event(self, spec, eid, end):
        """Validate a dashboard draft and build the native DR1 event shape.

        No IDs or files are committed here: a whole season must validate before
        publication begins. Keep event restart bits separate from stage service
        bits even though both native fields are named GameOptions.
        """
        mode = integer(spec.get("mode", MODE_RALLY), MODE_RALLY, MODE_HILLCLIMB, "mode")
        if mode not in (MODE_RALLY, MODE_RALLYCROSS, MODE_HILLCLIMB):
            raise ValueError("Unsupported discipline")
        rows = spec.get("stages", [])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 24:
            raise ValueError(
                "Use 1–24 stages per rally event; create more events for longer seasons"
            )
        if mode != MODE_RALLY and len(rows) != 1:
            raise ValueError("Hillclimb/Rallycross currently support one stage per event")
        e = {k: copy.deepcopy(self.template[k]) for k in SCHEMA}
        name = spec.get("name", "Custom Event")
        if not isinstance(name, str) or not name.strip() or len(name.encode("utf-8")) > 63:
            raise ValueError("Event name must be 1–63 UTF-8 bytes")
        restart = spec.get("allow_restarts", True)
        owned = spec.get("owned", False)
        if type(restart) is not bool or type(owned) is not bool:
            raise ValueError("Restart/ownership settings must be Boolean")
        slot = (
            SLOT_DAILY
            if len(rows) == 1 and mode != MODE_RALLYCROSS
            else (
                SLOT_SPECIAL
                if mode == MODE_RALLYCROSS
                else SLOT_WEEKLY if len(rows) <= 12 else SLOT_MONTHLY
            )
        )
        e["EventMeta"].update(
            EventId=eid,
            Name=name,
            GameModeId=mode,
            EventType=slot,
            ExpiryTime=end,
            EventRestart=restart,
            StageRestart=restart,
            GameOptions=(RESTART_OPTIONS if restart else 0)
            | (OPTION_REQUIRE_OWNED_CAR if owned else 0),
            EventCompType=0,
        )
        kind = spec.get("restriction_kind", "car")
        rid = integer(spec.get("restriction_id", 490), 1, 2**31 - 1, "restriction ID")
        classes = {r["id"]: r for r in self.catalog["classes"]}
        cars = {r["id"]: r for r in self.catalog["cars"]}
        if kind == "car":
            klass = classes.get(cars.get(rid, {}).get("class_id"))
        elif kind == "class":
            klass = classes.get(rid)
        else:
            raise ValueError("Restriction must be car or class")
        if not klass or mode not in klass["modes"]:
            raise ValueError("Car/class does not support this discipline")
        e["Restrictions"].update(
            VehicleIDs=[rid] if kind == "car" else [],
            VehicleClassIDs=[rid] if kind == "class" else [],
        )
        experimental = spec.get("experimental_conditions", False)
        if type(experimental) is not bool:
            raise ValueError("Experimental conditions must be Boolean")
        stages = []
        countries = []
        for i, row in enumerate(rows, 1):
            track = next((r for r in self.catalog["stages"] if r["id"] == row.get("track")), None)
            if not track or track["mode"] != mode:
                raise ValueError("Stage does not support event discipline")
            pair = (row.get("time"), row.get("weather"))
            if any(type(v) is not int for v in pair):
                raise ValueError("Condition IDs must be integers")
            if experimental:
                if pair[0] not in {r["id"] for r in self.catalog["times"]} or pair[1] not in {
                    r["id"] for r in self.catalog["weather"]
                }:
                    raise ValueError("Choose known lighting and weather IDs")
            elif pair not in {(r["time"], r["weather"]) for r in track["conditions"]}:
                raise ValueError("Choose a supported condition pair for this stage")
            service = row.get("service", True)
            if type(service) is not bool:
                raise ValueError("Service must be Boolean")
            stage = copy.deepcopy(self.template["StageData"]["Stages"][0])
            stage.update(
                StageId=i,
                TrackModelId=track["id"],
                TimeOfDayId=pair[0],
                WeatherId=pair[1],
                HasServiceArea=service,
                GameOptions=STAGE_SERVICE_OPTIONS if service else 0,
            )
            if mode == MODE_RALLYCROSS:
                for field in ["HeatLaps", "SemiLaps", "FinalLaps"]:
                    stage[field] = integer(spec.get(field, 4), 1, 20, field)
            target = integer(row.get("target_ms", 0), 0, 2**63 - 1, "target milliseconds")
            stage["StageBest"] = target
            stage["TargetTime"]["OverallTime"] = target
            stages.append(stage)
            countries.append(track["country"])
        e["StageData"].update(
            Stages=stages,
            TotalStages=len(stages),
            AvailableStages=len(stages),
            CountryDBID=(
                2
                if mode == MODE_RALLY and set(countries) == {4}
                else 9 if mode == MODE_RALLY else countries[0]
            ),
        )
        return e

    def publish(self, document):
        with self.lock:
            return self._publish(document)

    def _publish(self, document):
        # Validate the entire draft before allocating IDs or publishing files.
        name = document.get("name", "")
        if not isinstance(name, str) or not name.strip() or len(name.encode("utf-8")) > 100:
            raise ValueError("League name must be 1–100 UTF-8 bytes")
        specs = document.get("events", [])
        if not isinstance(specs, list) or not specs:
            raise ValueError("Add at least one event")
        # Request size bounds the season; native per-event limits stay explicit.
        now = int(time.time())
        end = now
        prepared = []
        for spec in specs:
            end += integer(spec.get("minutes", 1440), 5, 525600, "event duration") * 60
            prepared.append(self.compile_event(spec, 1, end))
        with self.lock, transaction(self.registry) as issued:
            first = max([99] + [int(k) for k in issued]) + 1
            data = json.loads(self.leagues.read_text(encoding="utf-8"))
            files = []
            for i, event in enumerate(prepared):
                event["EventMeta"]["EventId"] = first + i
                path = self.root / f"event-{first+i}.json"
                write_json(path, event)
                raw, _ = load_event(path)
                issued[str(first + i)] = raw
                files.append(path.name)
            row = {
                "league_id": first,
                "name": name,
                "owner": 1,
                "members": [1],
                "season": {"starts_at": now, "ends_at": end},
                "event_files": files,
            }
            data["leagues"].append(row)
            # Validate before publishing. Registry transaction commits on exit.
            staged = self.root / "leagues.pending.json"
            write_json(staged, data)
            LeagueFixture(staged)
        with self.lock:
            staged.replace(self.leagues)
            if self.app:
                league = LeagueFixture(self.leagues)
                self.app.issued_events.update(remember(self.registry, league.events))
                self.app.league = league
            return row

    def _describe_event(self, e, start, end, completed_ids):
        meta = e["EventMeta"]
        slot = meta["EventType"]
        mode = meta["GameModeId"]
        restrictions = e.get("Restrictions", {})
        veh_ids = restrictions.get("VehicleIDs") or []
        cls_ids = restrictions.get("VehicleClassIDs") or []
        if veh_ids:
            restriction = ", ".join(
                self._cars_by_id.get(vid, {}).get("name", f"Car #{vid}") for vid in veh_ids
            )
        elif cls_ids:
            restriction = ", ".join(
                self._classes_by_id.get(cid, {}).get("name", f"Class #{cid}") for cid in cls_ids
            )
        else:
            restriction = "Open"
        locations = []
        stage_list = []
        for s in e["StageData"]["Stages"]:
            info = self._stages_by_id.get(s["TrackModelId"], {})
            loc = info.get("location", "Unknown")
            if loc not in locations:
                locations.append(loc)
            stage_list.append(
                {
                    "name": info.get("name", f"Stage #{s['TrackModelId']}"),
                    "location": loc,
                    "service": bool(s.get("HasServiceArea")),
                }
            )
        return {
            "id": meta["EventId"],
            "name": meta["Name"],
            "slot": slot,
            "slot_label": SLOT_LABELS.get(slot, f"Slot {slot}"),
            "start": start,
            "end": end,
            "stages": e["StageData"]["TotalStages"],
            "mode": mode,
            "discipline": DISCIPLINE_LABELS.get(mode, f"Mode {mode}"),
            "locations": locations,
            "stage_list": stage_list,
            "restriction": restriction,
            "owned": bool(meta.get("GameOptions", 0) & OPTION_REQUIRE_OWNED_CAR),
            "wager": meta.get("EventCompType") == COMPETITION_WAGER,
            "hardcore": bool(
                e.get("generation", {}).get("hardcore") or "hardcore" in meta["Name"].lower()
            ),
            "completed": meta["EventId"] in completed_ids,
        }

    def _completed_event_ids(self):
        lb = self.root / "leaderboard.json"
        if not lb.is_file():
            return set()
        try:
            data = json.loads(lb.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        entries = data.get("events", data) if isinstance(data, dict) else {}
        return {int(k) for k, v in entries.items() if str(k).isdigit() and v}

    def state(self):
        with self.lock:
            now = int(time.time())
            rot = Rotation(self.rotation)
            completed = self._completed_event_ids()
            order_idx = {slot: i for i, slot in enumerate(SLOT_ORDER)}
            active = sorted(
                [
                    self._describe_event(e, start, end, completed)
                    for start, end, e in rot.windows
                    if start <= now < end
                ],
                key=lambda item: order_idx.get(item["slot"], 99),
            )
            next_by_slot = {}
            for start, end, e in rot.windows:
                if start > now:
                    slot = e["EventMeta"]["EventType"]
                    if slot not in next_by_slot or start < next_by_slot[slot][0]:
                        next_by_slot[slot] = (start, end, e)
            upcoming = [
                self._describe_event(e, start, end, completed)
                for slot in SLOT_ORDER
                if slot in next_by_slot
                for start, end, e in [next_by_slot[slot]]
            ]
            leagues = json.loads(self.leagues.read_text(encoding="utf-8"))["leagues"]
            enriched_leagues = []
            for row in leagues:
                season = row.get("season", {})
                starts_at = season.get("starts_at", 0)
                ends_at = season.get("ends_at", 0)
                enriched_leagues.append(
                    {
                        **row,
                        "active": starts_at <= now < ends_at,
                        "ended": now >= ends_at,
                        "event_count": len(row.get("event_files", [])),
                    }
                )
            return {
                "now": now,
                "queue_error": self.last_error,
                "data_directory": str(self.root),
                "active": active,
                "upcoming": upcoming,
                "queued": sum(start > now for start, end, e in rot.windows),
                "leagues": enriched_leagues,
                "delta": self.delta_info,
                "settings": self.load_settings(),
            }


def admin_server(publisher, port=8765):
    """Keep the original entry point for launcher and integration-test callers."""
    return create_admin_server(publisher, ROOT / "web/dr1/index.html", port)


def serve(args):
    publisher = Publisher(args.data, args.source, registry=getattr(args, "registry", None))
    # Acquire the listener before writing state; a second instance must fail early.
    admin = admin_server(publisher, args.port)
    bridge = None
    stop = threading.Event()
    threads = []
    try:
        publisher.initialize()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(
            args.certificates / "server-cert.pem", args.certificates / "server-key.pem"
        )
        delta_resolver = None
        delta_model_path = getattr(
            args, "delta_model", ROOT / "outputs/delta-model/model-input.json"
        )
        delta_config_path = getattr(
            args, "delta_config", ROOT / "outputs/delta-model/model-config.json"
        )
        delta_wr_offset = getattr(args, "delta_wr_offset", None)
        if not getattr(args, "no_delta", False) and delta_model_path and delta_model_path.is_file():
            delta_resolver = publisher.attach_delta(
                delta_model_path, delta_config_path, delta_wr_offset
            )
        bridge = create_probe(
            "127.0.0.1",
            8443,
            publisher.root / "captures",
            context,
            leaderboard_store=publisher.root / "leaderboard.json",
            rotation_file=publisher.rotation,
            reward_probe=publisher.root / "rewards.json",
            league_file=publisher.leagues,
            delta_resolver=delta_resolver,
        )
        publisher.app = bridge.app
        bridge.app.history_path = publisher.registry
        bridge.app.issued_events.update(remember(publisher.registry, bridge.app.league.events))

        def current_catalogue(now):
            try:
                publisher.maintain()
            except Exception as exc:
                print("Keeping published queue after maintenance failure:", exc, flush=True)
            return publisher.app.rotation.snapshot(now)

        bridge.app.rotating_catalogue = current_catalogue

        # Serialise game requests with dashboard publication and background maintenance.
        class LockedHandler(DR1Handler):
            def do_POST(self):
                with publisher.lock:
                    super().do_POST()

        bridge.RequestHandlerClass = LockedHandler
        publisher.maintain()

        def maintain():
            while not stop.wait(60):
                try:
                    publisher.maintain()
                except Exception as exc:
                    print("Queue maintenance failed:", exc, flush=True)

        for target in [bridge.serve_forever, admin.serve_forever, maintain]:
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            threads.append(thread)
        print(f"Dashboard: http://127.0.0.1:{admin.server_port}", flush=True)
        if publisher.delta_info["enabled"]:
            print(
                f"Single Event Delta: active ({publisher.delta_info['stages']} stages, "
                f"WR {publisher.delta_info['wr_offset_percent']:+.1f}%)",
                flush=True,
            )
        print(
            "Persistent DR1 server ready. Closing the game will not stop it. Ctrl+C stops this server.",
            flush=True,
        )
        while not stop.wait(1):
            if getattr(args, "stop_file", None) and args.stop_file.exists():
                break
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if threads:
            admin.shutdown()
            if bridge:
                bridge.shutdown()
        admin.server_close()
        if bridge:
            bridge.server_close()
        for thread in threads:
            thread.join(timeout=3)
