# Log Analyzer Tool

A production-quality Python CLI tool that parses server log files and produces
actionable insights — without crashing on bad input.

---

## Features

- Parses **multiple timestamp formats** (ISO 8601, slash-separated, `DD-Mon-YYYY`, Unix epoch)
- Handles **mixed response-time units** (`142ms`, `0.142s`, bare integer)
- **Streams** the file line-by-line — constant memory regardless of file size
- Gracefully **skips and counts** malformed, blank, and truncated lines
- Parses **JSON log lines** alongside standard space-delimited lines
- Handles **extra fields** (user-agent, referrer, etc.)
- **Filter** by IP or status code; **control** the `--top N` list size

---

## Project Structure

```
log_analyzer/
├── main.py                      # CLI entry point (argparse)
├── log_analyzer/
│   ├── __init__.py
│   ├── parser.py                # Line-level parsing (standard + JSON)
│   ├── analyzer.py              # Streaming metric aggregation
│   ├── reporter.py              # Terminal output formatting
│   └── utils.py                 # Timestamp + response-time helpers
├── scripts/
│   └── generate_logs.py         # Realistic test-log generator
├── test_logs/                   # Created by the generator
├── README.md
└── ANSWERS.md
```

---

## Setup

Python 3.8+ required. No third-party packages needed — pure standard library.

```bash
# Clone or unzip the project, then:
cd log_analyzer
python --version        # 3.8 or higher
```

---

## Generating Test Logs

```bash
# Default: 1 000 lines → test_logs/sample.log
python scripts/generate_logs.py

# Custom size and output path
python scripts/generate_logs.py -n 50000 -o test_logs/large.log

# Reproducible run (fixed seed)
python scripts/generate_logs.py -n 2000 --seed 42 -o test_logs/fixed.log
```

---

## Running the Analyser

```bash
# Basic run
python main.py test_logs/sample.log

# Show top 20 items in each list
python main.py test_logs/sample.log --top 20

# Filter to a single IP
python main.py test_logs/sample.log --filter-ip 192.168.1.5

# Filter to 5xx errors only
python main.py test_logs/sample.log --filter-status 5xx

# Filter to a specific status code
python main.py test_logs/sample.log --filter-status 404

# Print malformed lines to stderr while running
python main.py test_logs/sample.log --verbose 2>malformed.txt

# Sort endpoint table by average response time
python main.py test_logs/sample.log --sort-by slowest
```

---

## Example Output

```
════════════════════════════════════════════════════════════════════════════════
             Log Analysis Report: test_logs/sample.log
════════════════════════════════════════════════════════════════════════════════

  ── Line Summary ──────────────────────────────────────────────────────────────
    Total lines                                         1000
    Parsed OK                                           812  (81.2%)
    Malformed/bad                                       188
      of which blank                                     23

  ── HTTP Status Distribution ──────────────────────────────────────────────────
    2xx         712  ████████████████░░░░   87.7%
    3xx          48  ██░░░░░░░░░░░░░░░░░░    5.9%
    4xx          38  ██░░░░░░░░░░░░░░░░░░    4.7%
    5xx          13  █░░░░░░░░░░░░░░░░░░░    1.6%

    Error rate (4xx+5xx)                          6.3%

  ── Top 10 Endpoints by Request Count ─────────────────────────────────────────
    1. /api/users                                   94  ████████████████████
    2. /api/products                                81  █████████████████░░░
    ...
```

---

## All CLI Options

| Flag | Default | Description |
|------|---------|-------------|
| `FILE` | *(required)* | Path to the log file |
| `--top N` | 10 | Items per ranked list |
| `--filter-ip IP` | *(none)* | Only include requests from this IP |
| `--filter-status CODE` | *(none)* | Filter by status code or class (e.g. `404`, `5xx`) |
| `--sort-by` | `count` | Sort endpoints by `count` or `slowest` |
| `--verbose` | off | Print malformed lines to stderr |
