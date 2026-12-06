#!/usr/bin/env python3
"""Replay a finished soak log through soak_logger's OWN line handling.

Why this exists: `--selftest` fixtures are hand-built, and a hand-built fixture
can be wrong in exactly the way a hand-typed bench claim is wrong — it asserts
the shape we remember, not the shape the board sent. Feeding the real capture
through `capture_line`/`classify_line` grades the counters against a witness.

It also says, in the one place a reader will look, why you CANNOT recover a
register dump from an old soak log: the pre-fix tool decoded with
`errors="replace"`, so the bytes were already gone before the file was written.
A replay of logs/soak_20261130_204214.log therefore reports 0 lossy lines — the
panic is visible as a CLASS only, and that is the finding, not a bug in the
replay.

Exit code: 0 if the counts match the shape given, 1 otherwise.

  tools/soak_replay.py logs/soak_20261130_204214.log \
      --want boots=1 --want panic_lines=1 --want safe_boots=1 \
      --want i2c_fault_lines=4 --want core_i2c_lines=1 --want lossy_lines=0
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from soak_logger import (HB_RE, apply_hb, capture_line, classify_line,
                        new_stats)  # noqa: E402

# No hand-copied counter list here any more: soak_logger's `new_stats()` is the
# single vocabulary. The copy drifted, and a replay of a 2026-12-06 capture died on
# `KeyError: max_rblind` — a crash is still a non-zero exit, but it answers nothing,
# which is the blindness failure mode this repo names.



def replay(path: Path) -> dict:
    stats = new_stats()
    with path.open("rb") as f:
        for raw_line in f:
            # The stored line carries the tool's own "[HH:MM:SS] " prefix; strip
            # it before classify, which expects firmware text.
            text, lossy = capture_line(raw_line.rstrip(b"\n"))
            if lossy:
                stats["lossy_lines"] += 1
            if text.startswith("[") and "] " in text:
                text = text.split("] ", 1)[1]
            if not text:
                continue
            classify_line(text, stats)
            m = HB_RE.match(text)
            if m:
                stats["hb_lines"] += 1
                apply_hb(m, stats)
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("log", type=Path)
    ap.add_argument("--want", action="append", default=[],
                    help="key=int, repeatable: the shape this capture must show")
    args = ap.parse_args()

    stats = replay(args.log)
    keys = ("boots", "safe_boots", "fatal", "panic_lines", "hb_lines",
            "i2c_fault_lines", "core_i2c_lines", "lossy_lines", "gap_events",
            "max_logskip", "max_surfskip", "max_contskip", "max_worst_ms",
            "hb_cycle_lines", "hb_cycle_pre_lines")
    for k in keys:
        print(f"  {k:16s} {stats[k]}")
    print(f"  i2c keys         {stats['i2c_faults']}")
    print(f"  heap note        {stats['heap_min_free']} free / "
          f"{stats['heap_min_block']} biggest block (soak minima)")

    fails = []
    for w in args.want:
        key, _, want = w.partition("=")
        if key not in stats:
            fails.append(f"--want {key}: not a counter this tool has")
            continue
        if stats[key] != int(want):
            fails.append(f"{key} = {stats[key]}, wanted {want}")
    for f in fails:
        print(f"[replay] FAIL: {f}")
    if fails:
        return 1
    print(f"[replay] {args.log.name}: counts match the stated shape")
    return 0


if __name__ == "__main__":
    sys.exit(main())
