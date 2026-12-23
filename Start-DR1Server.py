"""Run the persistent local dashboard, event queue and DR1 game endpoint."""

import argparse
from pathlib import Path
from dr1.persistent import serve
from dr1.setup import catalog_ready, ensure_ready, runtime_paths


def build_parser():
    paths = runtime_paths()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=paths["data"])
    p.add_argument("--source", type=Path, default=paths["catalog"])
    p.add_argument("--certificates", type=Path, default=paths["certs"])
    p.add_argument("--registry", type=Path, default=paths["registry"], help=argparse.SUPPRESS)
    p.add_argument("--stop-file", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument(
        "--delta-model",
        type=Path,
        default=paths["delta_model"],
        help="Prebuilt delta model geometry/class input JSON",
    )
    p.add_argument(
        "--delta-config",
        type=Path,
        default=paths["delta_config"],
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
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    paths = runtime_paths()
    if args.source == paths["catalog"] and args.certificates == paths["certs"]:
        if not catalog_ready(args.source) or not (args.certificates / "server-cert.pem").is_file():
            ensure_ready(status_cb=lambda msg: print(msg, flush=True))
    serve(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
