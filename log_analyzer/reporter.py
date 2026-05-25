"""
log_analyzer/reporter.py

Formats the summary dict produced by LogAnalyzer.summary() into
clean, readable terminal output.

Uses only the Python standard library (no third-party dependencies).
"""

import shutil
from typing import Optional

from .utils import format_ms, truncate

# Terminal width – fall back to 80 columns if undetectable.
_TERM_WIDTH = shutil.get_terminal_size(fallback=(80, 24)).columns


# ─── Public entry point ──────────────────────────────────────────────────────

def print_report(summary: dict, filepath: str, top_n: int = 10) -> None:
    """Print a formatted report to stdout."""
    _header(f" Log Analysis Report: {filepath} ")

    _print_line_counts(summary["line_counts"])
    _print_status_and_errors(summary)
    _print_method_dist(summary["method_distribution"])
    _print_rt_stats(summary.get("response_time_stats", {}))
    _print_top_endpoints(summary["top_endpoints"], top_n)
    _print_slowest_endpoints(summary["slowest_endpoints"], top_n)
    _print_top_ips(summary["top_ips"], top_n)
    _print_peak_minutes(summary.get("peak_traffic_minutes", []))

    _divider()


# ─── Section printers ────────────────────────────────────────────────────────

def _print_line_counts(counts: dict) -> None:
    _section("Line Summary")
    total = counts["total"]
    parsed = counts["parsed"]
    malformed = counts["malformed"]
    blank = counts["blank"]
    rate = counts["parse_rate_pct"]

    _row("Total lines",    str(total))
    _row("Parsed OK",      f"{parsed}  ({rate:.1f}%)")
    _row("Malformed/bad",  f"{malformed}")
    _row("  of which blank", str(blank))


def _print_status_and_errors(summary: dict) -> None:
    _section("HTTP Status Distribution")
    bd = summary["status_breakdown"]
    error_rate = summary["error_rate_pct"]

    for label, count in bd.items():
        total_status = sum(bd.values()) or 1
        pct = (count / total_status) * 100
        bar = _bar(count, total_status, width=20)
        _row(label, f"{count:>6}  {bar}  {pct:5.1f}%")

    print()
    _row("Error rate (4xx+5xx)", f"{error_rate:.2f}%")


def _print_method_dist(methods: dict) -> None:
    if not methods:
        return
    _section("HTTP Method Distribution")
    total = sum(methods.values()) or 1
    for method, count in methods.items():
        pct = (count / total) * 100
        bar = _bar(count, total, width=20)
        _row(f"  {method:<8}", f"{count:>6}  {bar}  {pct:5.1f}%")


def _print_rt_stats(stats: dict) -> None:
    if not stats:
        return
    _section("Response Time Statistics")
    _row("Samples",  str(stats["count"]))
    _row("Min",      format_ms(stats["min_ms"]))
    _row("Mean",     format_ms(stats["mean_ms"]))
    _row("p50",      format_ms(stats["p50_ms"]))
    _row("p95",      format_ms(stats["p95_ms"]))
    _row("p99",      format_ms(stats["p99_ms"]))
    _row("Max",      format_ms(stats["max_ms"]))


def _print_top_endpoints(endpoints: list, top_n: int) -> None:
    if not endpoints:
        return
    _section(f"Top {top_n} Endpoints by Request Count")
    max_count = endpoints[0][1] if endpoints else 1
    for i, (path, count) in enumerate(endpoints, 1):
        bar = _bar(count, max_count, width=20)
        _row(f"  {i:>2}. {truncate(path, 40):<42}", f"{count:>6}  {bar}")


def _print_slowest_endpoints(endpoints: list, top_n: int) -> None:
    if not endpoints:
        return
    _section(f"Top {top_n} Slowest Endpoints (avg response time)")
    max_val = endpoints[0][1] if endpoints else 1
    for i, (path, avg_ms) in enumerate(endpoints, 1):
        bar = _bar(avg_ms, max_val, width=20)
        _row(f"  {i:>2}. {truncate(path, 40):<42}", f"{format_ms(avg_ms):>10}  {bar}")


def _print_top_ips(ips: list, top_n: int) -> None:
    if not ips:
        return
    _section(f"Top {top_n} IPs by Request Count")
    max_count = ips[0][1] if ips else 1
    for i, (ip, count) in enumerate(ips, 1):
        bar = _bar(count, max_count, width=20)
        _row(f"  {i:>2}. {ip:<18}", f"{count:>6}  {bar}")


def _print_peak_minutes(minutes: list) -> None:
    if not minutes:
        return
    _section("Peak Traffic Minutes (top 10)")
    max_count = minutes[0][1] if minutes else 1
    for dt, count in minutes:
        label = dt.strftime("%Y-%m-%d %H:%M")
        bar = _bar(count, max_count, width=20)
        _row(f"  {label}", f"{count:>6}  {bar}")


# ─── Formatting helpers ───────────────────────────────────────────────────────

def _header(title: str) -> None:
    w = _TERM_WIDTH
    print()
    print("═" * w)
    print(title.center(w))
    print("═" * w)


def _section(title: str) -> None:
    print()
    print(f"  ── {title} " + "─" * max(0, _TERM_WIDTH - len(title) - 6))


def _divider() -> None:
    print()
    print("─" * _TERM_WIDTH)
    print()


def _row(label: str, value: str) -> None:
    print(f"    {label:<46}  {value}")


def _bar(value: float, maximum: float, width: int = 20) -> str:
    """Return a simple ASCII bar proportional to value/maximum."""
    if maximum <= 0:
        return " " * width
    filled = int(round((value / maximum) * width))
    filled = max(0, min(filled, width))
    return "█" * filled + "░" * (width - filled)
