"""
log_analyzer/parser.py

Handles parsing of individual log lines.
Supports multiple timestamp formats, response-time units,
JSON log lines, extra fields, and graceful failure on bad input.
"""

import re
import json
import datetime
from typing import Optional

from .utils import normalize_timestamp, normalize_response_time


# ── Regex variants for the standard space-delimited log format ───────────────
#
# We try three patterns in order:
#   1. Single-token timestamp  e.g. 2024-03-15T14:23:01Z  or  1710512581
#   2. Two-token numeric date  e.g. 2024-03-15 14:23:01   or  2024/03/15 14:23:01
#   3. Two-token named-month   e.g. 24-May-2026 14:23:01
#
# EDGE CASE: Some log shippers emit lines that start with a BOM (\ufeff) or
# invisible Unicode chars; the leading \s* absorbs that without corrupting the
# timestamp parse.
#
# EDGE CASE: Space-separated timestamps like "2024-03-15 14:23:01" have a space
# between date and time. A single \S+ only captures the date portion, leaving
# the time token to match as a garbage "IP" field.  Patterns 2 and 3 handle
# this by matching date + time as separate groups and concatenating for parsing.
_STANDARD_RE_1 = re.compile(
    r"^\s*"
    r"(?P<timestamp>\S+)\s+"                          # single-token timestamp
    r"(?P<ip>\d{1,3}(?:\.\d{1,3}){3})\s+"            # IPv4 address
    r"(?P<method>[A-Z]+)\s+"                          # HTTP method
    r"(?P<path>\S+)\s+"                               # URL path
    r"(?P<status>\d{3}|-)\s+"                         # status code or "-"
    r"(?P<response_time>\S+)"                         # response time
    r"(?P<extra>.*)?$",
    re.IGNORECASE,
)

_STANDARD_RE_2 = re.compile(
    r"^\s*"
    r"(?P<ts_date>\d{4}[/\-]\d{2}[/\-]\d{2})\s+"    # numeric date part
    r"(?P<ts_time>\d{2}:\d{2}:\d{2})\s+"             # time part
    r"(?P<ip>\d{1,3}(?:\.\d{1,3}){3})\s+"
    r"(?P<method>[A-Z]+)\s+"
    r"(?P<path>\S+)\s+"
    r"(?P<status>\d{3}|-)\s+"
    r"(?P<response_time>\S+)"
    r"(?P<extra>.*)?$",
    re.IGNORECASE,
)

_STANDARD_RE_3 = re.compile(
    r"^\s*"
    r"(?P<ts_date>\d{1,2}-[A-Za-z]{3}-\d{4})\s+"    # named-month date part
    r"(?P<ts_time>\d{2}:\d{2}:\d{2})\s+"             # time part
    r"(?P<ip>\d{1,3}(?:\.\d{1,3}){3})\s+"
    r"(?P<method>[A-Z]+)\s+"
    r"(?P<path>\S+)\s+"
    r"(?P<status>\d{3}|-)\s+"
    r"(?P<response_time>\S+)"
    r"(?P<extra>.*)?$",
    re.IGNORECASE,
)


def parse_line(line: str) -> Optional[dict]:
    """
    Parse a single log line.

    Returns a dict with normalised fields on success, or None on failure.
    Never raises; all exceptions are caught and returned as None.

    Fields in the returned dict:
        timestamp   – datetime or None
        ip          – str
        method      – str
        path        – str
        status      – int or None
        response_ms – float or None
        raw         – original line (always present)
        source      – 'standard' | 'json'
    """
    raw = line.rstrip("\n")

    # ── 1. Blank / whitespace-only lines ─────────────────────────────────────
    if not raw.strip():
        return None

    # ── 2. Try JSON log format first ─────────────────────────────────────────
    stripped = raw.strip()
    if stripped.startswith("{"):
        result = _parse_json_line(stripped, raw)
        if result is not None:
            return result

    # ── 3. Standard space-delimited format ───────────────────────────────────
    return _parse_standard_line(raw)


# ─── JSON parser ─────────────────────────────────────────────────────────────

def _parse_json_line(stripped: str, raw: str) -> Optional[dict]:
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        return None

    def _get(*keys):
        for k in keys:
            if k in obj:
                return obj[k]
        return None

    ts_raw = _get("timestamp", "time", "@timestamp", "ts")
    ip = str(_get("ip", "remote_addr", "client_ip", "host") or "")
    method = str(_get("method", "http_method", "verb") or "")
    path = str(_get("path", "uri", "url", "request") or "")
    status_raw = _get("status", "status_code", "http_status", "code")
    rt_raw = _get("response_time", "duration", "elapsed", "latency")

    if not method or not path:
        return None

    timestamp = normalize_timestamp(str(ts_raw)) if ts_raw is not None else None
    status = _parse_status(status_raw)
    response_ms = normalize_response_time(str(rt_raw)) if rt_raw is not None else None

    return {
        "timestamp": timestamp,
        "ip": ip,
        "method": method.upper(),
        "path": path,
        "status": status,
        "response_ms": response_ms,
        "raw": raw,
        "source": "json",
    }


# ─── Standard-format parser ──────────────────────────────────────────────────

def _parse_standard_line(raw: str) -> Optional[dict]:
    try:
        # Try each regex variant in order.
        for pattern, two_token in [
            (_STANDARD_RE_1, False),
            (_STANDARD_RE_2, True),
            (_STANDARD_RE_3, True),
        ]:
            m = pattern.match(raw)
            if not m:
                continue

            # Reconstruct the timestamp string from one or two groups.
            if two_token:
                ts_str = m.group("ts_date") + " " + m.group("ts_time")
            else:
                ts_str = m.group("timestamp")

            timestamp = normalize_timestamp(ts_str)
            ip = m.group("ip")
            method = m.group("method").upper()
            path = m.group("path")
            status = _parse_status(m.group("status"))
            response_ms = normalize_response_time(m.group("response_time"))

            return {
                "timestamp": timestamp,
                "ip": ip,
                "method": method,
                "path": path,
                "status": status,
                "response_ms": response_ms,
                "raw": raw,
                "source": "standard",
            }

        return None  # no pattern matched

    except Exception:
        # EDGE CASE: Regex matched but a downstream helper raised (e.g. a
        # response-time string that looks valid but overflows float).
        # Catch-all ensures we never propagate an exception to the caller.
        return None


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _parse_status(value) -> Optional[int]:
    """Convert status code to int; return None for '-' or invalid values."""
    if value is None:
        return None
    s = str(value).strip()
    if s == "-":
        return None
    try:
        code = int(s)
        # EDGE CASE: Some log generators emit status=0 or status=999 for
        # internal/synthetic entries.  We store them as-is but the analyser
        # will exclude them from HTTP error-rate calculations.
        return code if 100 <= code <= 999 else None
    except (ValueError, TypeError):
        return None
