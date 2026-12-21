"""Verified native identifiers, kept separate from database row namespaces."""

GAME_ID = 10
RPC_PATH = "/RP11/STEAM/1.0/"
PROTOCOL_VERSION = 11  # drt.exe 0x008b3570, version getter vtable slot +0x0c.


# Plain integers are intentional: validators require type(value) is int and
# the EgoNet encoder chooses explicit wrappers at the response boundary.
MODE_RALLY = 27
MODE_RALLYCROSS = 28
MODE_HILLCLIMB = 31

SLOT_DAILY = 0
SLOT_WEEKLY = 1
SLOT_MONTHLY = 2
SLOT_SPECIAL = 3
SLOT_DAILY_SECOND = 4
SLOT_WEEKLY_SECOND = 5

OPTION_EVENT_RESTART = 1
OPTION_STAGE_RESTART = 2
OPTION_REQUIRE_OWNED_CAR = 4
RESTART_OPTIONS = OPTION_EVENT_RESTART | OPTION_STAGE_RESTART
# A separate native field: never clear these bits when disabling event restarts.
STAGE_SERVICE_OPTIONS = 3


COMPETITION_STANDARD = 0
COMPETITION_WAGER = 2
