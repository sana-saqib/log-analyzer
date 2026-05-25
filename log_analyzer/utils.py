"""
log_analyzer/utils.py

Shared helper functions:
  - normalize_timestamp()  – parse many timestamp formats → datetime | None
  - normalize_response_time() – parse response-time strings → float (ms) | None
  - format_ms()           – human-readable duration string
  - truncate()            – truncate a string for display
"""

import re
import datetime
from typing import Optional


# ─── Timestamp normalisation ─────────────────────────────────────────────────

# Ordered list of (pattern, strptime-format) pairs.
# Patterns are checked in order; first match wins.
_TIMESTAMP_FORMATS = [
    # ISO 8601 with Z  e.g. 2024-03-15T14:23:01Z
    (re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"),
     "%Y-%m-%dT%H:%M:%SZ"),
    # ISO 8601 with offset  e.g. 2024-03-15T14:23:01+00:00
    (re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$"),
     "%Y-%m-%dT%H:%M:%S%z"),
    # ISO 8601 no tz  e.g. 2024-03-15T14:23:01
    (re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$"),
     "%Y-%m-%dT%H:%M:%S"),
    # Slash-separated  e.g. 2024/03/15 14:23:01
    (re.compile(r"^\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}$"),
     "%Y/%m/%d %H:%M:%S"),
    # Space-separated date  e.g. 2024-03-15 14:23:01
    (re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"),
     "%Y-%m-%d %H:%M:%S"),
    # Day-MonthName-Year  e.g. 15-Mar-2024 14:23:01 or 5-Mar-2024 14:23:01
    (re.compile(r"^\d{1,2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}:\d{2}$"),
     "%d-%b-%Y %H:%M:%S"),
    # Apache/NCSA combined  e.g. 15/Mar/2024:14:23:01 +0000
    (re.compile(r"^\d{2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2} [+-]\d{4}$"),
     "%d/%b/%Y:%H:%M:%S %z"),
    # Unix epoch (integer or float as string)
    (re.compile(r"^\d{9,13}(\.\d+)?$"), None),   # handled separately below
]


def normalize_timestamp(raw: str) -> Optional[datetime.datetime]:
    """
    Convert a raw timestamp string to a timezone-naive UTC datetime.
    Returns None if the string cannot be parsed.
    """
    if not raw:
        return None

    raw = raw.strip()

    for pattern, fmt in _TIMESTAMP_FORMATS:
        if not pattern.match(raw):
            continue

        # ── Unix epoch ──────────────────────────────────────────────────────
        if fmt is None:
            try:
                epoch = float(raw)
                # EDGE CASE: Some systems emit 13-digit millisecond epochs.
                # Divide by 1000 so we get sensible dates instead of year ~50000.
                if epoch > 1e11:
                    epoch /= 1000.0
                return datetime.datetime.utcfromtimestamp(epoch)
            except (ValueError, OSError, OverflowError):
                return None

        # ── strptime formats ────────────────────────────────────────────────
        try:
            dt = datetime.datetime.strptime(raw, fmt)
            # Strip timezone info so all datetimes are comparable (naive UTC).
            return dt.replace(tzinfo=None)
        except ValueError:
            continue

    return None


# ─── Response-time normalisation ────────────────────────────────────────────

_RT_MS = re.compile(r"^(\d+(?:\.\d+)?)\s*ms$", re.IGNORECASE)
_RT_S  = re.compile(r"^(\d+(?:\.\d+)?)\s*s$",  re.IGNORECASE)
_RT_RAW = re.compile(r"^(\d+(?:\.\d+)?)$")


def normalize_response_time(raw: str) -> Optional[float]:
    """
    Parse response time string to milliseconds (float).

    Recognised formats:
        142ms   → 142.0
        0.142s  → 142.0
        142     → 142.0  (assumed ms)

    Returns None for anything that doesn't match.
    """
    if not raw:
        return None

    raw = raw.strip()

    m = _RT_MS.match(raw)
    if m:
        return float(m.group(1))

    m = _RT_S.match(raw)
    if m:
        val = float(m.group(1)) * 1000.0
        # EDGE CASE: A response time of e.g. "0s" is valid (cached response)
        # but a value like "99999s" likely means the field is misaligned.
        # We clamp at 3,600,000 ms (1 hour) to avoid poisoning averages.
        return min(val, 3_600_000.0)

    m = _RT_RAW.match(raw)
    if m:
        return float(m.group(1))

    return None


# ─── Display helpers ─────────────────────────────────────────────────────────

def format_ms(ms: float) -> str:
    """Return a human-readable duration string from milliseconds."""
    if ms < 1000:
        return f"{ms:.1f}ms"
    return f"{ms / 1000:.2f}s"


def truncate(s: str, max_len: int = 50) -> str:
    """Truncate a string and append '…' if it exceeds max_len."""
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"
