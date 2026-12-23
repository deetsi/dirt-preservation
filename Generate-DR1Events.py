"""Generate a balanced six-slot DR1 lineup; no running server is changed."""

import argparse
import copy
import csv
import json
import random
import sys
from pathlib import Path

ROOT = (
    Path(sys._MEIPASS)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
    else Path(__file__).resolve().parent
)
SERVER = ROOT / "outputs/dirtforever"
sys.path.insert(0, str(SERVER))
from dr1server.constants import (
    MODE_RALLY,
    MODE_RALLYCROSS,
    MODE_HILLCLIMB,
    RESTART_OPTIONS,
    OPTION_REQUIRE_OWNED_CAR,
    STAGE_SERVICE_OPTIONS,
    COMPETITION_WAGER,
)
from dr1server.events import load_event
from dr1server.issued import transaction
from dr1.event_timers import apply_timers

# Tuning knobs: edit these together with the documented native stage-count limits.
WEEKLY_STAGE_RANGE = (2, 6)
MONTHLY_RALLY_COUNT = 3
MONTHLY_STAGES_PER_RALLY = (3, 6)
SERVICE_INTERVALS = (1, 2, 3)
HARDCORE_LINEUP_CHANCE = 0.10  # Chance of ONE Hardcore event, not per event.
HARDCORE_SERVICE_INTERVAL = 0  # 0 = no repairs; 3 = sparse experimental service.
NORMAL_NIGHT_WEIGHT = 0.5
HARDCORE_NIGHT_WEIGHT = 4.0
NORMAL_STORM_WEIGHT = 0.25
HARDCORE_STORM_WEIGHT = 5.0


def build(
    seed,
    first_id,
    source,
    hardcore=False,
    experimental_weather=False,
    special_type="random",
    owners_car=None,
    experimental_specials=False,
):
    rng = random.Random(seed)
    tables = json.loads((source / "selected-tables.json").read_text(encoding="utf-8"))
    language = json.loads((source / "language.json").read_text(encoding="utf-8"))
    cars = list(csv.DictReader((source / "cars.csv").read_text(encoding="utf-8-sig").splitlines()))
    cars = [r for r in cars if r["installed"] == "True"]
    stages = list(
        csv.DictReader((source / "rally-stages.csv").read_text(encoding="utf-8-sig").splitlines())
    )
    stages = [r for r in stages if r["installed"] == "True"]
    countries = {r["id"]: r["name"] for r in tables["country"]}
    groups = {}
    for s in stages:
        groups.setdefault(int(s["country_raw_id"]), []).append(s)
    locations = list(groups)
    rng.shuffle(locations)
    if len(locations) < 6:
        raise ValueError("Six installed rally locations required")
    classes = [
        r
        for r in tables["vehicle_class"]
        if r["enable_in_rally"] and any(int(c["class_id"]) == r["id"] for c in cars)
    ]
    rng.shuffle(classes)
    if len(classes) < 5:
        raise ValueError("Five distinct rally classes required")
    template = json.loads((SERVER / "data/dr1/service-test.json").read_text())
    used = set()
    events = []
    summary = []
    if MONTHLY_RALLY_COUNT != 3:
        raise ValueError("This balance plan requires three Monthly rallies")
    if not (2 <= WEEKLY_STAGE_RANGE[0] <= WEEKLY_STAGE_RANGE[1] <= 12):
        raise ValueError("Weekly range must fit 2..12")
    if not (1 <= MONTHLY_STAGES_PER_RALLY[0] <= MONTHLY_STAGES_PER_RALLY[1] <= 8):
        raise ValueError("Monthly range must fit 24 stages across three rallies")
    hardcore_slot = (
        rng.choice([1, 5, 2]) if hardcore or rng.random() < HARDCORE_LINEUP_CHANCE else None
    )

    def count(bounds, is_hardcore):
        # Hardcore takes the upper end; ordinary events retain the complete range.
        return bounds[1] if is_hardcore else rng.randint(*bounds)

    monthly_locations = [locations[4], locations[5], locations[0]]
    plans = [
        (0, [locations[0]]),
        (4, [locations[1]]),
        (1, [locations[2]] * count(WEEKLY_STAGE_RANGE, hardcore_slot == 1)),
        (5, [locations[3]] * count(WEEKLY_STAGE_RANGE, hardcore_slot == 5)),
        (
            2,
            [
                c
                for c in monthly_locations
                for _ in range(count(MONTHLY_STAGES_PER_RALLY, hardcore_slot == 2))
            ],
        ),
    ]
    # Label-backed pairs; storm wire IDs are an explicit experimental opt-in.
    lighting = [("day", 2), ("day_alt", 3), ("wet", 4), ("night", 5)]
    names = {
        0: "Daily Discovery",
        4: "Daily Contrast",
        1: "Regional Weekly",
        5: "Regional Weekly II",
        2: "Three Rally Monthly",
        3: "Pikes Peak Special",
    }
    restriction_modes = [True, False, True, False, rng.choice([True, False])]
    rng.shuffle(restriction_modes)

    def conditions(family, last=None, is_hardcore=False):
        pairs = []
        for light, time in lighting:
            weather_choices = [("dry", 1), ("wet", 2)] + (
                [("heavy_rain", 4), ("heavy_snow", 6)] if experimental_weather else []
            )
            for weather, wid in weather_choices:
                lk = f"lng_track_lighting_{family}_{light}"
                wk = f"lng_track_condition_{family}_{light}_{weather}"
                if lk in language and wk in language:
                    pairs.append((wid, time, language[lk] + " / " + language[wk]))
        if not pairs:
            raise ValueError("No conservative condition pairs for " + family)
        alternatives = [p for p in pairs if p[:2] != last]
        pool = alternatives or pairs
        weights = []
        for wid, time, _ in pool:
            weight = 1.0
            if time == 5:
                weight *= HARDCORE_NIGHT_WEIGHT if is_hardcore else NORMAL_NIGHT_WEIGHT
            if wid in (4, 6):
                weight *= HARDCORE_STORM_WEIGHT if is_hardcore else NORMAL_STORM_WEIGHT
            weights.append(weight)
        return rng.choices(pool, weights=weights, k=1)[0]

    def event(slot, index, klass, single):
        e = copy.deepcopy(template)
        e["EventMeta"].update(
            EventId=first_id + index,
            EventType=slot,
            Name=names[slot],
            GameModeId=MODE_RALLY,
            EventRestart=False,
            StageRestart=False,
        )
        # Event-level bits 0/1 permit restarts; stage GameOptions controls services.
        e["EventMeta"]["GameOptions"] &= ~RESTART_OPTIONS
        e["Restrictions"]["VehicleIDs"] = []
        e["Restrictions"]["VehicleClassIDs"] = []
        choices = [c for c in cars if int(c["class_id"]) == klass["id"]]
        if single:
            car = rng.choice(choices)
            e["Restrictions"]["VehicleIDs"] = [int(car["vehicle_id"])]
            restriction = car["name"]
        else:
            e["Restrictions"]["VehicleClassIDs"] = [klass["id"]]
            restriction = (
                language.get("db_" + klass["type_string_id"], klass["type_string_id"]) + " class"
            )
        e["StageData"]["Stages"] = []
        e["notes"] = (
            "Generated balanced lineup; condition candidates require live checks. No calibrated delta targets."
        )
        e.pop("stagePlan", None)
        e["testPolicy"] = (
            "Variable service spacing is experimental; all-stage combined service settings confirmed. Fresh generation creates new IDs."
        )
        return e, restriction

    for index, (slot, route) in enumerate(plans):
        e, restriction = event(slot, index, classes[index], restriction_modes[index])
        details = []
        last = None
        is_hardcore = slot == hardcore_slot
        interval = HARDCORE_SERVICE_INTERVAL if is_hardcore else rng.choice(SERVICE_INTERVALS)
        if is_hardcore:
            e["EventMeta"]["Name"] = "Hardcore " + e["EventMeta"]["Name"]
        e["generation"] = {
            "hardcore": is_hardcore,
            "serviceInterval": interval,
            "servicePlacement": "before selected stage; boundary semantics pending live test",
            "experimentalStorms": experimental_weather,
        }
        details.append(
            "Repairs: "
            + ("NONE" if interval == 0 else f"every {interval} stage(s), experimental placement")
        )
        for n, country in enumerate(route, 1):
            options = [s for s in groups[country] if int(s["track_model_id"]) not in used]
            if not options:
                raise ValueError("Stage pool exhausted")
            s = rng.choice(options)
            sid = int(s["track_model_id"])
            used.add(sid)
            family = s["asset_route"].split("/")[1].split("_rally_")[0]
            wid, time, label = conditions(family, last, is_hardcore)
            last = (wid, time)
            stage = copy.deepcopy(template["StageData"]["Stages"][0])
            stage.update(
                StageId=n,
                TrackModelId=sid,
                WeatherId=wid,
                TimeOfDayId=time,
                GameOptions=STAGE_SERVICE_OPTIONS if interval and (n - 1) % interval == 0 else 0,
                HasServiceArea=bool(interval and (n - 1) % interval == 0),
            )
            e["StageData"]["Stages"].append(stage)
            details.append(f'{n}. {countries[country]} — {s["name"]} — {label}')
        e["StageData"].update(
            TotalStages=len(route),
            AvailableStages=len(route),
            CountryDBID=2 if len(set(route)) == 1 and route[0] == 4 else 9,
        )
        # Country header9 is the mixed-header pilot candidate. Stage location comes from track model.
        e["intendedStage"] = "; ".join(details)
        events.append(e)
        summary.append((e, restriction, details))
    supported = ["rally", "hillclimb", "owners", "rallycross", "wager"]
    if special_type == "random":
        special_type = rng.choice(supported)
    if special_type == "delta":
        raise ValueError(
            f"{special_type} Special not ready: native subtype and settlement/target routing need validation"
        )
    if owners_car and special_type != "owners":
        raise ValueError("--owners-car requires --special-type owners")
    if special_type not in ("rally", "hillclimb", "owners", "rallycross", "wager"):
        raise ValueError("Unknown Special type")
    if special_type == "hillclimb":
        pool = [
            r
            for r in tables["vehicle_class"]
            if r["enable_in_hillclimb"] and any(int(c["class_id"]) == r["id"] for c in cars)
        ]
        tracks = [
            r
            for r in tables["track_model"]
            if r["enable_in_hillclimb"] and r["file_string"] == "pikes_peak"
        ]
        klass = rng.choice(pool)
        mode = MODE_HILLCLIMB
        name = "Pikes Peak Special"
    elif special_type == "rallycross":
        pool = [
            r
            for r in tables["vehicle_class"]
            if r["enable_in_rallycross"] and any(int(c["class_id"]) == r["id"] for c in cars)
        ]
        tracks = [
            r
            for r in tables["track_model"]
            if r["enable_in_rallycross"] and not r.get("not_single_race")
        ]
        klass = rng.choice(pool)
        mode = MODE_RALLYCROSS
        name = "Rallycross Special Test"
    else:
        tracks = [r for r in tables["track_model"] if r["id"] == 441]
        klass = (
            next(r for r in classes if r["id"] == 77)
            if special_type == "owners"
            else rng.choice(classes)
        )
        mode = MODE_RALLY
        name = "Owners Club Special Test" if special_type == "owners" else "Rally Special"
    if not tracks:
        raise ValueError("No tracks for Special type")
    e, restriction = event(
        3, 5, klass, True if special_type == "owners" else rng.choice([True, False])
    )
    h = rng.choice(tracks)
    stage = copy.deepcopy(template["StageData"]["Stages"][0])
    stage.update(
        StageId=1,
        TrackModelId=h["id"],
        WeatherId=2 if mode == MODE_RALLY else 1,
        TimeOfDayId=3 if mode == MODE_RALLY else 2,
    )
    if mode == MODE_RALLYCROSS:
        stage.update(HeatLaps=4, SemiLaps=6, FinalLaps=6)
    if special_type == "owners":
        vehicle = {"impreza": 490, "c4": 487}.get(owners_car)
        if vehicle:
            e["Restrictions"]["VehicleIDs"] = [vehicle]
            e["Restrictions"]["VehicleClassIDs"] = []
            restriction = next(c["name"] for c in cars if int(c["vehicle_id"]) == vehicle)
        e["EventMeta"]["GameOptions"] |= OPTION_REQUIRE_OWNED_CAR
        restriction += " (must own; native gate confirmed)"
    if special_type == "wager":
        name = "Wager Challenge"
        e["EventMeta"]["EventCompType"] = COMPETITION_WAGER
        e["Restrictions"]["VehicleIDs"] = [490]
        e["Restrictions"]["VehicleClassIDs"] = []
        restriction = "Subaru Impreza 2001 (10,000–20,000 CR wager)"
        # Native5fff45..57 copies the first tier max/min into wager stake bounds.
        e["Rewards"]["TierRewards"] = [
            {"TierID": 0, "MinCredits": 10000, "MaxCredits": 20000, "RewardVehicleID": -1},
            {"TierID": 1, "MinCredits": 5000, "MaxCredits": 10000, "RewardVehicleID": -1},
            {"TierID": 2, "MinCredits": 0, "MaxCredits": 5000, "RewardVehicleID": -1},
        ]
        e["testPolicy"] = (
            "Native stake-based return; server supplies finishing tier with zero extra credits."
        )
    e["EventMeta"].update(GameModeId=mode, Name=name)
    e["StageData"].update(
        CountryDBID=2 if mode == MODE_RALLY else h["country_id"],
        TotalStages=1,
        AvailableStages=1,
        Stages=[stage],
    )
    e["generation"] = {
        "specialType": special_type,
        "status": (
            "ownership gate confirmed; settlement unverified"
            if special_type == "owners"
            else (
                "user-confirmed discipline"
                if special_type in ("rally", "hillclimb", "rallycross")
                else "experimental"
            )
        ),
        "ownershipOptionBit": 2 if special_type == "owners" else None,
    }
    if special_type == "wager":
        e["generation"].update(
            status="middle-tier payout verified", settlementPolicy="native-wager-v1"
        )
    title = language.get("db_" + h["name_string_id"], h["name_string_id"])
    details = [
        f"1. {title} - " + ("Midday / Cloudy" if mode == MODE_RALLY else "day/dry candidate")
    ]
    e["intendedStage"] = details[0]
    events.append(e)
    summary.append((e, restriction, details))
    return events, summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument(
        "--hardcore", action="store_true", help="Guarantee exactly one Hardcore Weekly or Monthly"
    )
    p.add_argument(
        "--experimental-weather",
        action="store_true",
        help="Include provisional rain4/snow6 IDs with matching location labels",
    )
    p.add_argument(
        "--special-type",
        choices=["random", "rally", "hillclimb", "owners", "rallycross", "wager", "delta"],
        default="random",
    )
    p.add_argument(
        "--owners-car",
        choices=["impreza", "c4"],
        help="Ownership A/B fixture; no purchase is performed",
    )
    p.add_argument(
        "--experimental-specials",
        action="store_true",
        help="Compatibility flag; all implemented Special types are now in normal rotation",
    )
    p.add_argument("--source", type=Path, default=ROOT / "outputs/catalog-discovery/runtime")
    args = p.parse_args()
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(2**32)
    registry = SERVER / "runtime/issued-events.json"
    with transaction(registry) as issued:
        first = max([99] + [int(k) for k in issued]) + 1
        events, summary = build(
            seed,
            first,
            args.source,
            args.hardcore,
            args.experimental_weather,
            args.special_type,
            args.owners_car,
            args.experimental_specials,
        )
        starts_at = apply_timers(events)
        destination = SERVER / "runtime/generated" / f"lineup-{first}-seed-{seed}"
        destination.mkdir(parents=True, exist_ok=False)
        paths = []
        for e in events:
            path = destination / f'event-{e["EventMeta"]["EventId"]}.json'
            path.write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            raw, _ = load_event(path)
            issued[str(e["EventMeta"]["EventId"])] = raw
            paths.append(str(path.resolve()))
        probe = destination / "reward-probe.json"
        probe.write_text(json.dumps({"calculated_events": []}) + "\n", encoding="utf-8")
        (destination / "manifest.json").write_text(
            json.dumps(
                {
                    "created_at_utc": starts_at,
                    "seed": seed,
                    "hardcore_requested": args.hardcore,
                    "experimental_weather": args.experimental_weather,
                    "event_files": paths,
                    "leaderboard_store": str(destination / "leaderboard.json"),
                    "reward_probe": str(probe),
                },
                indent=2,
            )
            + "\n"
        )
        lines = [
            f"# Generated lineup — seed {seed}",
            "",
            "Six coordinated events. Variable stage counts and evenly spaced service candidates; Hardcore has no repairs by default. No calibrated delta targets or automatic rotation. Hillclimb, service placement and new condition combinations need live validation.",
            "",
        ]
        for e, restriction, details in summary:
            lines += (
                [
                    f'## {e["EventMeta"]["Name"]} (ID {e["EventMeta"]["EventId"]}, slot {e["EventMeta"]["EventType"]})',
                    "",
                    restriction,
                    "Expires (UTC Unix seconds): " + str(e["EventMeta"]["ExpiryTime"]),
                    "",
                ]
                + details
                + [""]
            )
        (destination / "LINEUP.md").write_text("\n".join(lines), encoding="utf-8")
    print(destination / "LINEUP.md")
    print(
        'Launch: python "'
        + str(ROOT / "Start-DR1.py")
        + '" --generated "'
        + str(destination / "manifest.json")
        + '"'
    )


if __name__ == "__main__":
    main()
