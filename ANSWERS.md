# ANSWERS.md

## 1. How to Run the Project

**Prerequisites:** Python 3.8+, no third-party packages required.

```bash
# Generate a test log file
python scripts/generate_logs.py -n 2000 -o test_logs/sample.log

# Run the analyser
python main.py test_logs/sample.log

# With options
python main.py test_logs/sample.log --top 20 --filter-status 5xx
```

Full option reference is in README.md.

---

## 2. Why This Stack — and What Would Be Worse

**Python was chosen because:**

- The standard library covers everything needed: `re`, `json`, `argparse`,
  `datetime`, `collections.defaultdict`, `shutil.get_terminal_size`.
  Zero-dependency tools are easier to deploy and audit.
- Python's `open()` + generator pattern (`for line in fh`) streams the file
  in fixed memory without loading it all at once — essential for large logs.
- Readable, explicit code fits the "no over-engineering" requirement better
  than a compiled language here.

**What would be worse:**

| Alternative | Why worse |
|-------------|-----------|
| **Shell / awk** | Fragile with quoted strings, JSON lines, and mixed formats |
| **Node.js** | More ceremony for a pure-CLI tool; harder to distribute without npm |
| **Pandas / polars** | Would work but adds a heavy dependency for what is essentially a streaming counter |
| **Loading the whole file into a list first** | Fails silently on multi-GB files; the streaming approach here is O(1) memory |

---

## 3. One Real Edge Case (File + Line Reference)

**File:** `log_analyzer/utils.py`, function `normalize_response_time`, lines ~56–61

**Edge case:** The response-time field `0.142s` means 142 ms. But a corrupted
or mis-aligned log line might produce something like `"99999s"` — 27 hours —
which would poison the average and p99 statistics with one bad entry.

The fix (present in the code):

```python
# EDGE CASE: A response time of e.g. "0s" is valid (cached response)
# but a value like "99999s" likely means the field is misaligned.
# We clamp at 3,600,000 ms (1 hour) to avoid poisoning averages.
return min(val, 3_600_000.0)
```

Without the clamp, a single malformed `99999s` line would push the mean
and all percentiles into nonsense territory while still being counted as
a valid parse — the worst kind of silent data corruption.

A second edge case worth mentioning:

**File:** `log_analyzer/utils.py`, function `normalize_timestamp`, lines ~54–59

**Edge case:** Some log shippers emit 13-digit millisecond-precision Unix
epochs (e.g. `1710512581000`). Treating these as second-precision epochs
produces dates in the year ~55,000. The code detects this:

```python
# EDGE CASE: Some systems emit 13-digit millisecond epochs.
# Divide by 1000 so we get sensible dates instead of year ~50000.
if epoch > 1e11:
    epoch /= 1000.0
```

---

## 4. Where AI Was Used

This codebase was written with AI assistance (Claude). Specifically:

- **Architecture decisions:** the module split (parser / analyzer / reporter /
  utils) and the streaming `stream_file()` generator were designed with AI help.
- **Regex patterns:** the `_STANDARD_RE` pattern and the timestamp format list
  were drafted with AI and then reviewed manually.
- **Edge-case identification:** the millisecond-epoch and response-time clamping
  edge cases were surfaced through AI review.
- **All logic was reviewed and verified:** the final code was read, understood,
  and accepted as correct by the author. No black-box copy-paste.

---

## 5. One Weakness and How to Improve It

**Weakness: response-time reservoir cap is arbitrary**

The analyser caps the in-memory response-time sample at 1,000,000 entries
(`_RT_CAP` in `analyzer.py`). For a 100 M-line log file this means the p95/p99
statistics are computed over only the first million entries, which may not be
representative if the log is sorted by time and traffic patterns change
throughout the day.

**Improvement:** Replace the capped list with a proper [T-Digest][1] or
[DDSketch][2] data structure. Both compute accurate percentile estimates in
O(1) space regardless of input size — T-Digest in particular provides
accuracy guarantees at the tails (exactly where p95/p99 matter). The
`tdigest` PyPI package is a drop-in replacement: accumulate values with
`td.update(ms)` and query with `td.percentile(95)`.

[1]: https://github.com/tdunning/t-digest
[2]: https://github.com/DataDog/sketches-py
