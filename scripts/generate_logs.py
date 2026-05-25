#!/usr/bin/env python3
"""
scripts/generate_logs.py

Generate realistic test log files that exercise every feature of the
log analyser: valid lines, malformed lines, mixed timestamp formats,
mixed response-time formats, JSON log lines, extra fields, and blank lines.

Usage:
    python scripts/generate_logs.py                         # → test_logs/sample.log
    python scripts/generate_logs.py -n 5000 -o my_test.log
    python scripts/generate_logs.py --seed 42               # reproducible output
"""

import argparse
import json
import os
import random
import sys
import datetime
import time


# ─── Sample data pools ────────────────────────────────────────────────────────

ENDPOINTS = [
    "/api/users", "/api/users/profile", "/api/orders", "/api/orders/create",
    "/api/products", "/api/products/search", "/api/auth/login", "/api/auth/logout",
    "/api/cart", "/api/cart/add", "/api/payments", "/api/payments/verify",
    "/health", "/metrics", "/static/app.js", "/static/style.css",
    "/admin/dashboard", "/admin/users", "/api/v2/reports", "/api/v2/analytics",
]

METHODS = ["GET"] * 60 + ["POST"] * 25 + ["PUT"] * 8 + ["DELETE"] * 5 + ["PATCH"] * 2

STATUS_CODES = (
    [200] * 55 + [201] * 8 + [204] * 4 + [301] * 3 + [302] * 3
    + [400] * 8 + [401] * 5 + [403] * 4 + [404] * 6 + [422] * 2
    + [500] * 3 + [502] * 1 + [503] * 1
)

USER_AGENTS = [
    '"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"',
    '"curl/7.88.1"',
    '"python-requests/2.31.0"',
    '"Mozilla/5.0 (iPhone; CPU iPhone OS 16_0)"',
    '"Googlebot/2.1 (+http://www.google.com/bot.html)"',
]

IP_POOL = [
    f"192.168.1.{i}" for i in range(1, 20)
] + [
    f"10.0.0.{i}" for i in range(1, 10)
] + ["172.16.0.5", "203.0.113.42", "198.51.100.7"]


def random_ip():
    return random.choice(IP_POOL)


def random_response_time_ms():
    """Return a realistic response time in ms (lognormal distribution)."""
    # Most requests are fast; some are slow.
    ms = random.lognormvariate(4.0, 1.2)   # median ~55ms
    return max(1.0, min(ms, 30_000.0))


def format_response_time(ms: float) -> str:
    """Return one of three representation styles at random."""
    style = random.choice(["ms", "s", "bare"])
    if style == "ms":
        return f"{int(ms)}ms"
    elif style == "s":
        return f"{ms / 1000:.3f}s"
    else:
        return str(int(ms))


def random_timestamp(base_dt: datetime.datetime, style: str) -> str:
    """Format a datetime in one of the supported timestamp styles."""
    if style == "iso":
        return base_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    elif style == "slash":
        return base_dt.strftime("%Y/%m/%d %H:%M:%S")
    elif style == "named":
        return base_dt.strftime("%d-%b-%Y %H:%M:%S")
    elif style == "epoch":
        return str(int(base_dt.timestamp()))
    elif style == "space":
        return base_dt.strftime("%Y-%m-%d %H:%M:%S")
    else:
        return base_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_valid_line(dt: datetime.datetime) -> str:
    ts_style = random.choice(["iso", "slash", "named", "epoch", "space"])
    ts = random_timestamp(dt, ts_style)
    ip = random_ip()
    method = random.choice(METHODS)
    endpoint = random.choice(ENDPOINTS)
    status = random.choice(STATUS_CODES)
    rt = random_response_time_ms()
    rt_str = format_response_time(rt)

    # Optionally append a user-agent
    extra = ""
    if random.random() < 0.3:
        extra = " " + random.choice(USER_AGENTS)

    return f"{ts} {ip} {method} {endpoint} {status} {rt_str}{extra}"


def make_json_line(dt: datetime.datetime) -> str:
    """Produce a JSON-format log line."""
    ts_style = random.choice(["iso", "epoch"])
    ts = random_timestamp(dt, ts_style)
    rt = random_response_time_ms()

    obj = {
        random.choice(["timestamp", "@timestamp", "time"]): ts,
        "ip": random_ip(),
        "method": random.choice(METHODS),
        "path": random.choice(ENDPOINTS),
        "status": random.choice(STATUS_CODES),
        random.choice(["response_time", "duration", "latency"]): format_response_time(rt),
    }
    if random.random() < 0.2:
        obj["user_agent"] = random.choice(USER_AGENTS).strip('"')

    return json.dumps(obj)


def make_malformed_line() -> str:
    """Return one of several types of bad input."""
    bad_lines = [
        "",                                             # blank
        "   ",                                          # whitespace only
        "NOT A LOG LINE AT ALL",                        # garbage
        "2024-03-15T14:23:01Z BADIP GET /api 200 10ms", # invalid IP
        "2024-03-15T14:23:01Z 1.2.3.4 GET",            # truncated
        "2024-03-15T14:23:01Z 1.2.3.4 GET /path - -",  # missing RT
        "{bad json: true}",                             # malformed JSON
        '{"method": "GET"}',                            # JSON missing path
        "9999-99-99T99:99:99Z 1.2.3.4 GET /x 200 5ms",# impossible timestamp
        "\x00\x01\x02",                                 # binary garbage
        "2024/13/40 25:61:99 192.168.1.1 GET / 200 5ms", # invalid date parts
        "<!-- HTML comment -->",                        # HTML in logs
    ]
    return random.choice(bad_lines)


# ─── Generator ────────────────────────────────────────────────────────────────

def generate_logs(n: int, filepath: str, seed: int = None) -> None:
    if seed is not None:
        random.seed(seed)

    os.makedirs(os.path.dirname(filepath) if os.path.dirname(filepath) else ".", exist_ok=True)

    # Start timestamp: 24 hours ago
    base_dt = datetime.datetime.utcnow() - datetime.timedelta(hours=24)

    written = 0
    malformed_count = 0

    with open(filepath, "w", encoding="utf-8") as fh:
        for i in range(n):
            # Advance time by a random small increment (1–10 seconds)
            base_dt += datetime.timedelta(seconds=random.randint(1, 10))

            roll = random.random()

            if roll < 0.70:
                # Standard valid line
                line = make_valid_line(base_dt)
            elif roll < 0.80:
                # JSON log line
                line = make_json_line(base_dt)
            else:
                # Malformed / bad line
                line = make_malformed_line()
                malformed_count += 1

            fh.write(line + "\n")
            written += 1

    print(f"Generated {written} lines ({malformed_count} malformed/blank) → {filepath}")


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(
        description="Generate realistic test server logs for log_analyzer."
    )
    p.add_argument(
        "-n", "--lines",
        type=int, default=1000,
        help="Number of log lines to generate (default: 1000).",
    )
    p.add_argument(
        "-o", "--output",
        default="test_logs/sample.log",
        help="Output file path (default: test_logs/sample.log).",
    )
    p.add_argument(
        "--seed",
        type=int, default=None,
        help="Random seed for reproducible output.",
    )
    args = p.parse_args()
    generate_logs(n=args.lines, filepath=args.output, seed=args.seed)


if __name__ == "__main__":
    main()
