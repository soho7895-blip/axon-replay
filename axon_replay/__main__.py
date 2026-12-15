"""Command line for local development and CI."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from .engine import analyze
from .trace import canonical, read_trace


def html_report(report: dict, trace: dict) -> str:
    template = files("axon_replay").joinpath("view.html").read_text(encoding="utf-8")
    payload = canonical({"report": report, "trace": trace}).decode()
    return template.replace("__REPLAY_DATA__", payload.replace("<", r"\u003c"))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="axon-replay", description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--baseline", required=True, type=int, metavar="MS")
    parser.add_argument("--candidate", required=True, type=int, metavar="MS")
    parser.add_argument("--limit-bp", type=int, default=500, help="maximum total variation in basis points")
    parser.add_argument("--check", action="store_true", help="exit 1 if the leader set changes or drift exceeds the limit")
    parser.add_argument("--json", type=Path, metavar="FILE")
    parser.add_argument("--html", type=Path, metavar="FILE")
    args = parser.parse_args(argv)
    try:
        paths = [p.resolve() for p in (args.trace, args.json, args.html) if p]
        if len(paths) != len(set(paths)):
            raise ValueError("trace and output files must have distinct paths")
        trace = read_trace(args.trace)
        report = analyze(trace, baseline_ms=args.baseline, candidate_ms=args.candidate,
                         limit_bp=args.limit_bp)
        if args.json:
            args.json.write_bytes(canonical(report) + b"\n")
        if args.html:
            args.html.write_bytes(html_report(report, trace).encode())
        decision = "PASS" if report["passed"] else "REVIEW"
        drift = report["drift"]
        distance = f"{drift:.3%}" if drift is not None else "undefined"
        print(f"{decision}  {args.baseline} -> {args.candidate} ms  |  "
              f"leaders {report['baseline_leaders']} -> {report['candidate_leaders']}  |  "
              f"weight drift {distance}  |  first pass {report['first_pass_ms']} ms")
        print(f"{report['attempts']} attempts  |  {report['source']}  |  sha256 {report['input_sha256']}")
        return int(args.check and not report["passed"])
    except (ValueError, OSError, RecursionError) as err:
        print(f"axon-replay: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
