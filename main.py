#!/usr/bin/env python3
"""
main.py – Log Analyzer Tool entry point.

Usage:
    python main.py path/to/access.log
    python main.py path/to/access.log --top 20
    python main.py path/to/access.log --filter-ip 192.168.1.1
    python main.py path/to/access.log --filter-status 500
    python main.py path/to/access.log --sort-by slowest
"""

import sys
import os
import argparse

from log_analyzer.analyzer import LogAnalyzer, stream_file
from log_analyzer.reporter import print_report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="log_analyzer",
        description="Analyse server log files and produce useful insights.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py logs/access.log
  python main.py logs/access.log --top 20
  python main.py logs/access.log --filter-ip 10.0.0.1
  python main.py logs/access.log --filter-status 5xx
  python main.py logs/access.log --sort-by slowest
""",
    )

    p.add_argument(
        "logfile",
        metavar="FILE",
        help="Path to the log file to analyse.",
    )
    p.add_argument(
        "--top",
        metavar="N",
        type=int,
        default=10,
        help="Number of items to show in ranked lists (default: 10).",
    )
    p.add_argument(
        "--filter-ip",
        metavar="IP",
        default=None,
        help="Only include requests from this IP address.",
    )
    p.add_argument(
        "--filter-status",
        metavar="CODE",
        default=None,
        help=(
            "Only include requests with this status code or class "
            "(e.g. 200, 4xx, 5xx)."
        ),
    )
    p.add_argument(
        "--sort-by",
        choices=["count", "slowest"],
        default="count",
        help="Primary sort for the endpoint table: 'count' (default) or 'slowest'.",
    )
    p.add_argument(
        "--verbose",
        action="store_true",
        help="Print each malformed line to stderr.",
    )

    return p


def status_filter_fn(filter_arg: str):
    """
    Return a callable that accepts a status int (or None) and returns True
    if it should be included.

    Supports:
        "200"  – exact match
        "4xx"  – any 4xx code
        "5xx"  – any 5xx code
    """
    if filter_arg is None:
        return lambda _: True

    arg = filter_arg.strip().lower()

    if arg.endswith("xx"):
        try:
            bucket = int(arg[0]) * 100
        except ValueError:
            print(f"[warn] Unrecognised status filter '{filter_arg}'; ignoring.", file=sys.stderr)
            return lambda _: True
        return lambda s: s is not None and (s // 100) * 100 == bucket

    try:
        exact = int(arg)
    except ValueError:
        print(f"[warn] Unrecognised status filter '{filter_arg}'; ignoring.", file=sys.stderr)
        return lambda _: True

    return lambda s: s == exact


def main() -> int:
    args = build_parser().parse_args()

    # ── Validate input file ───────────────────────────────────────────────────
    if not os.path.exists(args.logfile):
        print(f"Error: file not found: {args.logfile}", file=sys.stderr)
        return 2

    if not os.path.isfile(args.logfile):
        print(f"Error: not a regular file: {args.logfile}", file=sys.stderr)
        return 2

    if os.path.getsize(args.logfile) == 0:
        print(f"Warning: file is empty: {args.logfile}", file=sys.stderr)
        return 0

    # ── Build filter functions ────────────────────────────────────────────────
    ip_filter = args.filter_ip           # str or None
    status_ok = status_filter_fn(args.filter_status)

    # ── Stream and analyse ────────────────────────────────────────────────────
    analyzer = LogAnalyzer()

    try:
        for raw_line, record, was_blank in stream_file(args.logfile):

            # Apply optional filters before feeding to the analyser.
            if record is not None:
                if ip_filter and record.get("ip") != ip_filter:
                    # Skip lines that don't match the IP filter; still count them
                    # as total lines but not in the filtered view.
                    analyzer.total_lines += 1
                    continue

                if not status_ok(record.get("status")):
                    analyzer.total_lines += 1
                    continue

            if args.verbose and record is None and not was_blank:
                print(f"[malformed] {raw_line!r}", file=sys.stderr)

            analyzer.feed(record, raw_line, was_blank=was_blank)

    except FileNotFoundError:
        print(f"Error: file disappeared during read: {args.logfile}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[interrupted] Partial results follow.", file=sys.stderr)

    # ── Produce report ────────────────────────────────────────────────────────
    summary = analyzer.summary(top_n=args.top)
    print_report(summary, filepath=args.logfile, top_n=args.top)

    return 0


if __name__ == "__main__":
    sys.exit(main())
