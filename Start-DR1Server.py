"""Run the persistent local dashboard, event queue and DR1 game endpoint."""

import argparse
from pathlib import Path
from dr1.persistent import ROOT, serve

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=ROOT / "outputs/dirtforever/runtime/persistent")
    p.add_argument("--source", type=Path, default=ROOT / "outputs/catalog-discovery/runtime")
    p.add_argument("--certificates", type=Path, default=ROOT / "outputs/dr1-certs")
    p.add_argument("--stop-file", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument(
        "--delta-model",
        type=Path,
        default=ROOT / "outputs/delta-model/model-input.json",
        help="Prebuilt delta model geometry/class input JSON",
    )
    p.add_argument(
        "--delta-config",
        type=Path,
        default=ROOT / "outputs/delta-model/model-config.json",
        help="Delta calibration config JSON (wr_calibration.wr_offset_percent)",
    )
    p.add_argument(
        "--delta-wr-offset",
        type=float,
        default=None,
        help="Override WR pace offset percent (e.g. 3.0 for 3%% slower than WR)",
    )
    p.add_argument(
        "--no-delta",
        action="store_true",
        help="Disable dynamic Single Event WR delta serving",
    )
    args = p.parse_args()
    serve(args)
