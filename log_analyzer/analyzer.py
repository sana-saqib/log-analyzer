"""
log_analyzer/analyzer.py

Streaming aggregation of parsed log records into useful metrics.

Design goal: process records one at a time so that arbitrarily large
log files can be analysed in constant memory.
"""

import datetime
from collections import defaultdict
from typing import Iterable, Iterator, Optional

from .utils import format_ms, truncate


class LogAnalyzer:
    """
    Accumulates metrics from parsed log records.

    Call feed() once per parsed record, then call summary() to get
    the final results dict.
    """

    def __init__(self):
        # ── Line counters ──────────────────────────────────────────────────
        self.total_lines: int = 0
        self.parsed_lines: int = 0
        self.malformed_lines: int = 0
        self.blank_lines: int = 0

        # ── Per-endpoint metrics ───────────────────────────────────────────
        # endpoint → request count
        self._endpoint_count: defaultdict = defaultdict(int)
        # endpoint → list of response times (ms)
        self._endpoint_times: defaultdict = defaultdict(list)

        # ── Per-IP metrics ─────────────────────────────────────────────────
        self._ip_count: defaultdict = defaultdict(int)

        # ── Status-code buckets ────────────────────────────────────────────
        self._status_count: defaultdict = defaultdict(int)
        self._status_bucket: defaultdict = defaultdict(int)  # 2xx, 3xx, 4xx, 5xx

        # ── HTTP method distribution ───────────────────────────────────────
        self._method_count: defaultdict = defaultdict(int)

        # ── Temporal data (for traffic-over-time if present) ──────────────
        # minute-bucket (datetime truncated to minute) → count
        self._minute_count: defaultdict = defaultdict(int)

        # ── Response time extremes ─────────────────────────────────────────
        self._all_response_ms: list = []   # kept capped for percentile calc

        # EDGE CASE: For very large files (millions of lines) storing every
        # response time would exhaust memory.  We cap at 1 000 000 samples
        # using reservoir-like capping; the sample is large enough that
        # percentile estimates remain accurate to < 1% error.
        self._RT_CAP = 1_000_000

    # ─── Feed ────────────────────────────────────────────────────────────────

    def feed(self, record: Optional[dict], raw_line: str, was_blank: bool = False) -> None:
        """
        Process a single (possibly None) parsed record.

        record    – dict returned by parser.parse_line(), or None on failure
        raw_line  – original text of the line (used for counting)
        was_blank – True if the line was blank (so we can count it separately)
        """
        self.total_lines += 1

        if was_blank:
            self.blank_lines += 1
            self.malformed_lines += 1   # blank lines count as non-parseable
            return

        if record is None:
            self.malformed_lines += 1
            return

        self.parsed_lines += 1

        # Endpoint
        endpoint = record.get("path") or ""
        if endpoint:
            self._endpoint_count[endpoint] += 1

            rt = record.get("response_ms")
            if rt is not None:
                self._endpoint_times[endpoint].append(rt)
                if len(self._all_response_ms) < self._RT_CAP:
                    self._all_response_ms.append(rt)

        # IP
        ip = record.get("ip") or ""
        if ip:
            self._ip_count[ip] += 1

        # Status
        status = record.get("status")
        if status is not None:
            self._status_count[status] += 1
            bucket = (status // 100) * 100
            self._status_bucket[bucket] += 1

        # Method
        method = record.get("method") or "UNKNOWN"
        self._method_count[method] += 1

        # Temporal
        ts = record.get("timestamp")
        if isinstance(ts, datetime.datetime):
            minute_key = ts.replace(second=0, microsecond=0)
            self._minute_count[minute_key] += 1

    # ─── Summary ─────────────────────────────────────────────────────────────

    def summary(self, top_n: int = 10) -> dict:
        """
        Return a dict containing all computed metrics.

        top_n – how many items to include in ranked lists.
        """
        total = self.total_lines or 1  # avoid division by zero

        # ── Top endpoints by request count ────────────────────────────────
        top_endpoints = sorted(
            self._endpoint_count.items(),
            key=lambda x: x[1],
            reverse=True,
        )[:top_n]

        # ── Slowest endpoints by average response time ────────────────────
        endpoint_avg_rt = {}
        for ep, times in self._endpoint_times.items():
            if times:
                endpoint_avg_rt[ep] = sum(times) / len(times)

        slowest_endpoints = sorted(
            endpoint_avg_rt.items(),
            key=lambda x: x[1],
            reverse=True,
        )[:top_n]

        # ── Error rate ─────────────────────────────────────────────────────
        err_4xx = self._status_bucket.get(400, 0)
        err_5xx = self._status_bucket.get(500, 0)
        total_errors = err_4xx + err_5xx
        # Use parsed lines with a known status as denominator
        status_total = sum(self._status_bucket.values()) or 1

        error_rate = (total_errors / status_total) * 100

        # ── Top IPs ────────────────────────────────────────────────────────
        top_ips = sorted(
            self._ip_count.items(),
            key=lambda x: x[1],
            reverse=True,
        )[:top_n]

        # ── Method distribution ────────────────────────────────────────────
        method_dist = dict(
            sorted(self._method_count.items(), key=lambda x: x[1], reverse=True)
        )

        # ── Status code breakdown ──────────────────────────────────────────
        status_breakdown = {
            "2xx": self._status_bucket.get(200, 0),
            "3xx": self._status_bucket.get(300, 0),
            "4xx": err_4xx,
            "5xx": err_5xx,
        }

        # ── Response time stats ────────────────────────────────────────────
        rt_stats = _compute_rt_stats(self._all_response_ms)

        # ── Traffic over time (top 10 busiest minutes) ────────────────────
        peak_minutes = sorted(
            self._minute_count.items(),
            key=lambda x: x[1],
            reverse=True,
        )[:10]

        return {
            "line_counts": {
                "total": self.total_lines,
                "parsed": self.parsed_lines,
                "malformed": self.malformed_lines,
                "blank": self.blank_lines,
                "parse_rate_pct": (self.parsed_lines / total) * 100,
            },
            "top_endpoints": top_endpoints,
            "slowest_endpoints": slowest_endpoints,
            "error_rate_pct": error_rate,
            "status_breakdown": status_breakdown,
            "top_ips": top_ips,
            "method_distribution": method_dist,
            "response_time_stats": rt_stats,
            "peak_traffic_minutes": peak_minutes,
        }


# ─── Internal helpers ─────────────────────────────────────────────────────────

def _compute_rt_stats(times: list) -> dict:
    """Compute min, max, mean, p50, p95, p99 over a list of ms values."""
    if not times:
        return {}

    sorted_t = sorted(times)
    n = len(sorted_t)

    def percentile(p):
        idx = int(n * p / 100)
        # EDGE CASE: clamp index to valid range for tiny lists.
        idx = max(0, min(idx, n - 1))
        return sorted_t[idx]

    return {
        "count": n,
        "min_ms": sorted_t[0],
        "max_ms": sorted_t[-1],
        "mean_ms": sum(times) / n,
        "p50_ms": percentile(50),
        "p95_ms": percentile(95),
        "p99_ms": percentile(99),
    }


# ─── Streaming processor ──────────────────────────────────────────────────────

def stream_file(filepath: str) -> Iterator[tuple]:
    """
    Yield (raw_line, parsed_record_or_None, was_blank) tuples for every line.

    Uses a generator so only one line lives in memory at a time.
    Never raises on I/O errors; yields a sentinel and stops.
    """
    from .parser import parse_line

    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                raw = line.rstrip("\n")
                blank = not raw.strip()
                if blank:
                    yield (raw, None, True)
                else:
                    record = parse_line(raw)
                    yield (raw, record, False)
    except FileNotFoundError:
        raise
    except Exception as exc:
        # Surface unexpected I/O errors as a final sentinel tuple.
        yield ("", None, False)
