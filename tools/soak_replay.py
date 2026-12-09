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

Bounds, for the counters where an EXACT value is the wrong question (2026-12-06):

  tools/soak_replay.py logs/soak_20261205_210353.log \
      --want-max max_surfskip=0 --want-max max_logskip=0 \
      --want-min stk_floor_min=512

`--want-max K=N` fails if the counter exceeded N; `--want-min K=N` fails if it fell
below N. Absence never passes either one: a counter that is None in this capture
(no beat named its holder, no image carried the tail) fails with "never observed",
because "the capture could not see it" is not evidence of health — the same rule
`soak_logger`'s `hb_cycle_pre_lines` split enforces inside a run.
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


def grade(stats: dict, wants, mins, maxes) -> list:
    """The grading, split out of main() so it can be reddened on its own — a rule
    that only exists inside main() is a rule no witness can reach (the lesson
    `docs_audit`'s flag pass learned the hard way on 2026-12-06: fixtures graded
    rows while the untested loop decided what counted as a failure).

    Returns the failure sentences; empty means the capture shows the shape asked.
    A typo'd key, a non-numeric claim, and a counter this capture never observed all
    fail loudly — a check that silently no-ops has to redden the run."""
    fails = []

    def counter(key, flag):
        if key not in stats:
            fails.append(f"{flag} {key}: not a counter this tool has")
            return None
        val = stats[key]
        if not isinstance(val, int):      # None (never observed) or a string
            fails.append(f"{flag} {key}: never observed in this capture "
                         f"(value {val!r}) — absence is not health")
            return None
        return val

    for w in wants:
        key, _, want = w.partition("=")
        val = counter(key, "--want")
        if val is None:
            continue
        if val != int(want):
            fails.append(f"{key} = {val}, wanted {want}")
    for w in mins:
        key, _, want = w.partition("=")
        val = counter(key, "--want-min")
        if val is None:
            continue
        if val < int(want):
            fails.append(f"{key} = {val}, wanted at least {want}")
    for w in maxes:
        key, _, want = w.partition("=")
        val = counter(key, "--want-max")
        if val is None:
            continue
        if val > int(want):
            fails.append(f"{key} = {val}, wanted at most {want}")
    return fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("log", type=Path)
    ap.add_argument("--want", action="append", default=[],
                    help="key=int, repeatable: this counter must equal int")
    ap.add_argument("--want-min", action="append", default=[], dest="mins",
                    help="key=int, repeatable: the counter must not fall below int")
    ap.add_argument("--want-max", action="append", default=[], dest="maxes",
                    help="key=int, repeatable: the counter must not exceed int")
    args = ap.parse_args()

    stats = replay(args.log)
    keys = ("boots", "safe_boots", "fatal", "panic_lines", "hb_lines",
            "i2c_fault_lines", "core_i2c_lines", "lossy_lines", "gap_events",
            "max_logskip", "max_surfskip", "max_contskip", "max_worst_ms",
            "hb_cycle_lines", "hb_cycle_pre_lines",
            # The combo fields (2026-12-06 D2/D3/D4): maxima plus their era splits,
            # so a capture from an image without the fields reads as absence, never
            # as a zero-claim — same rule as the cycle tail above.
            "max_railumax", "hb_railu_lines", "hb_railu_pre_lines",
            "max_surfpend", "max_surfill", "max_surfcomp",
            "hb_surf_lines", "hb_surf_pre_lines",
            "hb_surflo_lines", "hb_surflo_pre_lines",
            "min_surflo", "max_surflo",
            # §1 P29 era: the hardened crash-gate counter and the web witnesses.
            # Grading already reached these through `new_stats()`; printing them
            # is what keeps a close from gating on an invisible number.
            "twdt_lines", "hb_webwatch_lines", "hb_webwatch_pre_lines",
            "max_wreq", "max_wchurn")
    for k in keys:
        print(f"  {k:16s} {stats[k]}")
    print(f"  i2c keys         {stats['i2c_faults']}")
    print(f"  heap note        {stats['heap_min_free']} free / "
          f"{stats['heap_min_block']} biggest block (soak minima)")
    # The stack picture, because `stk=` is the minimum over SIX task slots and the
    # number alone cannot answer "is control tight, or is something else" (§1 P21).
    floor = stats["stk_floor_min"]
    print(f"  stk floor        {'none' if floor is None else str(floor) + ' B'}"
          f"{'' if floor is None else ' (holding task: ' + stats['stk_floor_slot'] + ')'}")
    print(f"  floors by slot   {stats['stk_floor_by_slot'] or 'no beat named a holder'}")

    fails = grade(stats, args.want, args.mins, args.maxes)
    for f in fails:
        print(f"[replay] FAIL: {f}")
    if fails:
        return 1
    print(f"[replay] {args.log.name}: counts match the stated shape")
    return 0


if __name__ == "__main__":
    sys.exit(main())
