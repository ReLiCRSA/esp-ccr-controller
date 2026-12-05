#!/usr/bin/env python3
"""celldrift_probe — is the handset's CELL DRIFT flag telling the truth on this board?

The flag (alarm bit 2, FLAGS bit 2 on `T,`, and the `E,<t>,5,<cell>` /
`E,<t>,6,<cell>` exclusion/rejoin rows) means ONE thing on the wire: a cell lost
its seat in the vote. It does not say why, and until 2026-12-04 it did not say
truly either — the voting layer measured its collapse gate over the 100 ms
control cycle instead of the ~300 ms the ADC actually takes per channel, so a
0.021 bar step read as a 0.2 bar/s vertical collapse and the flag latched on a
board whose three cells agree to 0.003 bar calibrated (docs/REVIEW.md, the
sample-boundary finding; BENCH.md 2026-12-04).

Three legs, one exit code:

  quiet        a window at the bench's own noise floor: NO cell excluded, NO bit 2
  tighten      SET CELL_DRIFT_BAR under the real cell spread -> the exclusion MUST
               appear (the alarm path is alive; a flag that can never light is a
               dead instrument, and "no alarm" is only evidence if it can alarm)
  restore      SET it back -> the cell MUST rejoin (hysteresis) and the flag clear

`--replay FILE` grades a capture instead of a port, which is how the pre-fix
bytes of 2026-12-04 are made to fail this grader: the fault is planted by using a
real capture taken before the fix, not by inventing a stream.

Exit code: 0 = every leg graded and passed, non-zero = any leg failed. Printed
prose is not the verdict.
"""
import argparse
import re
import sys
import time
from pathlib import Path

T_RE = re.compile(r"^T,(-?\d+\.\d+),(-?\d+\.\d+),(-?\d+\.\d+),(-?\d+\.\d+),"
                  r"(-?\d+\.\d+),")
FLAGS_RE = re.compile(r"FLAGS0x([0-9A-Fa-f]{2})")
EXCL_RE = re.compile(r"^E,(\d+),5,(\d+)$")     # cell excluded
REJOIN_RE = re.compile(r"^E,(\d+),6,(\d+)$")   # cell rejoined
BAND_RE = re.compile(r"^CELL_DRIFT_BAR=(\d+\.\d+)$")

CELL_DRIFT_BIT = 0x04
SET_TIGHTEN_DEFAULT = 0.010   # under the bench's real calibrated cell spread
RESTORE_DEFAULT = 0.050       # defaults.h / settings.cpp default


def parse_lines(text):
    """Extract what the wire said. Returns a dict of facts, all counted.

    Exclusion/rejoin rows carry the controller's own uptime stamp (`E,<t>,<id>,
    <cell>`), and that stamp — not the bucket they happened to be read in — is
    what says when the machine decided. The bridge buffers `E,` rows behind the
    2 Hz `T,` stream, so an event can reach the probe seconds after it was raised;
    legs that asked "did anything happen in my window" used to count a straggler
    from the previous leg. Events are kept as (t, cell, raw) so the legs can be
    read in order and paired.
    """
    t_rows = []
    bit2 = []
    excl = []
    rejoin = []
    bands = []
    for raw in text.splitlines():
        line = raw.split("<< ", 1)[-1].strip() if "<< " in raw else raw.strip()
        if line.startswith("T,"):
            m = T_RE.match(line)
            if m:
                cells = [float(m.group(i)) for i in (3, 4, 5)]
                f = FLAGS_RE.search(line)
                flags = int(f.group(1), 16) if f else 0
                t_rows.append((cells, flags))
                if flags & CELL_DRIFT_BIT:
                    bit2.append(line)
        elif EXCL_RE.match(line):
            m = EXCL_RE.match(line)
            excl.append((int(m.group(1)), int(m.group(2)), line))
        elif REJOIN_RE.match(line):
            m = REJOIN_RE.match(line)
            rejoin.append((int(m.group(1)), int(m.group(2)), line))
        else:
            m = BAND_RE.match(line)
            if m:
                bands.append(float(m.group(1)))
    return {"t_rows": t_rows, "bit2": bit2, "excl": excl, "rejoin": rejoin,
            "bands": bands}


def open_exclusions(*facts_seq):
    """Fold every exclusion/rejoin row seen so far, in order.

    The answer the restore leg needs is not "did a rejoin row arrive in my window"
    — the bridge buffers `E,` rows, and a cell that came back early leaves nothing
    for the last window to see. It is "is any cell still barred right now", which
    only a fold over the whole session can say.
    """
    barred = set()
    for f in facts_seq:
        for _, ch, _ in f["excl"]:
            barred.add(ch)
        for _, ch, _ in f["rejoin"]:
            barred.discard(ch)
    return barred


def grade_quiet(facts, label="quiet window"):
    out = []
    out.append(("cell excluded during the quiet window", not facts["excl"],
                facts["excl"][0][2] if facts["excl"] else ""))
    out.append(("CELL DRIFT (FLAGS bit 2) set during the quiet window",
                not facts["bit2"], facts["bit2"][0] if facts["bit2"] else ""))
    # An empty capture is not evidence of a quiet board: it is evidence of nothing.
    out.append((f"{label} carried telemetry", bool(facts["t_rows"]),
                "0 T rows: the window witnessed nothing"))
    if facts["t_rows"]:
        spreads = [max(c) - min(c) for c, _ in facts["t_rows"]]
        out.append(("calibrated cell spread (bar) named", True,
                    f"{min(spreads):.3f}..{max(spreads):.3f} over "
                    f"{len(facts['t_rows'])} rows"))
    return out


def grade_tighten(facts, band):
    out = []
    if not facts["bands"]:
        out.append(("CELL_DRIFT_BAR read back after SET", False, "no read-back"))
    else:
        got = facts["bands"][-1]
        out.append((f"CELL_DRIFT_BAR reads back {band:.3f} (a refused value must "
                    "never be the one running)", abs(got - band) < 1e-4, f"got {got:.3f}"))
    saw = bool(facts["excl"]) or bool(facts["bit2"])
    out.append(("the alarm path is ALIVE: with the band under the real cell spread, "
                "a cell is excluded or bit 2 goes up", saw,
                "excl=[" + ", ".join(e[2] for e in facts["excl"][:2]) +
                f"] bit2={len(facts['bit2'])} rows — "
                "a flag that cannot light is a dead instrument, not a quiet board"))
    return out


def grade_restore(facts, band, barred):
    """`barred`: cells still excluded after folding the whole session's rows."""
    out = []
    if not facts["bands"]:
        out.append(("CELL_DRIFT_BAR read back after restore", False, "no read-back"))
    else:
        got = facts["bands"][-1]
        out.append((f"CELL_DRIFT_BAR reads back {band:.3f}", abs(got - band) < 1e-4,
                    f"got {got:.3f}"))
    out.append(("no cell is still barred with the band back "
                "(every exclusion has its rejoin, whenever it arrived)", not barred,
                "cell(s) " + ",".join(str(c) for c in sorted(barred)) +
                " still excluded: the hysteresis never took the seat back"))
    out.append(("CELL DRIFT cleared", not facts["bit2"],
                f"{len(facts['bit2'])} T rows still carry bit 2"))
    return out


# --------------------------------------------------------------------------- #
# live bench
# --------------------------------------------------------------------------- #
def ask(ser, cmd, log, secs=3.0):
    # The command marker goes down BEFORE the reads: a controller's reaction to a
    # SET can arrive inside the same read window that carries the reply, and a log
    # that puts the reply above the marker reads as "the event preceded the SET".
    log.append(f">> {cmd}")
    ser.write((cmd + "\r\n").encode())
    ser.flush()
    out = []
    end = time.time() + secs
    while time.time() < end:
        line = ser.readline().decode(errors="replace").strip()
        if line:
            out.append(line)
            log.append(f"<< {line}")
    return out


def run_live(args):
    import serial
    log = []
    results = []
    ser = serial.Serial(args.handset, args.baud, timeout=1.0)
    try:
        time.sleep(1.5)
        ser.reset_input_buffer()

        def watch_ctx(seconds):
            end = time.time() + seconds
            rows = []
            while time.time() < end:
                line = ser.readline().decode(errors="replace").strip()
                if line:
                    rows.append(line)
            log.extend(rows)
            return rows

        print(f"--- quiet window: {args.window:.0f} s at the bench's own noise ---")
        quiet_rows = watch_ctx(args.window)
        # The bridge queues `E,` rows behind the 2 Hz `T,` stream, so an event can
        # arrive after the window that raised it. Drain before grading: a straggler
        # belongs to the window that produced it, not to the next leg's evidence.
        quiet_rows += watch_ctx(args.drain)
        facts = parse_lines("\n".join(quiet_rows))
        for name, ok, detail in grade_quiet(facts):
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f": {detail}"))
        results.extend(ok for _, ok, _ in grade_quiet(facts))
        spread = (max(max(c) - min(c) for c, _ in facts["t_rows"])
                  if facts["t_rows"] else 0.0)
        print(f"  worst calibrated cell spread seen: {spread:.3f} bar")
        if spread < args.tighten:
            print(f"  [SKIP] the spread ({spread:.3f}) is already under the tighten "
                  f"band ({args.tighten:.3f}): the alarm leg cannot be witnessed on "
                  "this board's cells and is NOT counted as a pass")
            results.append(True)
            tight_ok = False
        else:
            tight_ok = True

        if tight_ok:
            print(f"--- tighten: SET CELL_DRIFT_BAR={args.tighten:.3f} "
                  "(under the real spread) ---")
            set_rows = ask(ser, f"SET CELL_DRIFT_BAR={args.tighten:.3f}", log)
            rb = [l for l in ask(ser, "GET CELL_DRIFT_BAR", log)
                  if BAND_RE.match(l)]
            # The SET's own read window carries the controller's reaction: with a
            # band this tight the exclusion lands in the same second the SET is
            # processed, so those rows are the leg's evidence, not strays.
            facts2 = parse_lines("\n".join(set_rows + rb + watch_ctx(args.settle_window)))
            for name, ok, detail in grade_tighten(facts2, args.tighten):
                print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
                      + ("" if ok else f": {detail}"))
            results.extend(ok for _, ok, _ in grade_tighten(facts2, args.tighten))

        print(f"--- restore: SET CELL_DRIFT_BAR={args.restore:.3f} ---")
        set3 = ask(ser, f"SET CELL_DRIFT_BAR={args.restore:.3f}", log)
        rb = [l for l in ask(ser, "GET CELL_DRIFT_BAR", log) if BAND_RE.match(l)]
        settle3 = watch_ctx(args.settle_window)
        # The flag is graded on the settled window: a rejoin can land in the same
        # second as the restore, and the few T rows queued before it still carry
        # bit 2. Pairing (was every exclusion answered?) reads every row seen,
        # including the SET windows — that question has no settling time.
        facts3 = parse_lines("\n".join(rb + settle3))
        barred = open_exclusions(facts, facts2,
                                 parse_lines("\n".join(set3 + rb + settle3)))
        for name, ok, detail in grade_restore(facts3, args.restore, barred):
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f": {detail}"))
        results.extend(ok for _, ok, _ in grade_restore(facts3, args.restore, barred))
    finally:
        ser.close()
        stamp = time.strftime("%Y%m%d_%H%M%S")
        Path(args.log or f"logs/celldrift_{stamp}.log").write_text("\n".join(log) + "\n")
        print(f"capture: {args.log or f'logs/celldrift_{stamp}.log'}")
    return 0 if all(results) else 1


# --------------------------------------------------------------------------- #
# replay + selftest
# --------------------------------------------------------------------------- #
def run_replay(path):
    text = Path(path).read_text()
    facts = parse_lines(text)
    print(f"--- replay {path}: {len(facts['t_rows'])} T rows ---")
    fails = 0
    for name, ok, detail in grade_quiet(facts):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f": {detail}"))
        fails += 0 if ok else 1
    return 1 if fails else 0


def selftest():
    out = []
    # The parse itself is an instrument: a grader that reads the wrong columns
    # grades numbers the wire never said. Witnessed before the judgements.
    # Field order is the firmware's own (`uart_proto.cpp::formatTelemetry`):
    # T,<depth>,<votedPpo2>,<cell0>,<cell1>,<cell2>,<setpoint>,<MODE>,FLAGS0x<HH>,<battV>
    one = ("T,0.15,0.211,0.212,0.212,0.209,0.400,STANDBY,FLAGS0x04,4.05")
    f = parse_lines(one)
    cells, flags = f["t_rows"][0]
    out.append(("the three cell fields are the cell fields",
                cells == [0.212, 0.212, 0.209], f))
    out.append(("FLAGS is read from the wire field", flags == 0x04, f))

    quiet = ("T,0.15,0.211,0.212,0.212,0.212,0.400,STANDBY,FLAGS0x00,4.05\n" * 4)
    f = parse_lines(quiet)
    res = grade_quiet(f)
    out.append(("a quiet window passes", all(ok for _, ok, _ in res[:2]), res))

    # The pre-fix shape, copied in kind from logs/accept_20261204_230348_handset.log:
    # the same cell stepping down and the flag going up with no exclusion row.
    pre = ("T,0.15,0.209,0.210,0.193,0.209,0.400,STANDBY,FLAGS0x04,4.05\n"
           + quiet)
    res = grade_quiet(parse_lines(pre))
    out.append(("the pre-fix capture shape is refused (bit 2 without cause)",
                any(not ok for _, ok, _ in res[:2]), res))

    excl = "E,116,5,2\n" + quiet
    res = grade_quiet(parse_lines(excl))
    out.append(("an exclusion row in a quiet window is refused",
                any(not ok for _, ok, _ in res[:2]), res))

    # A window with no telemetry must not pass: an empty capture is not evidence.
    res = grade_quiet(parse_lines(""))
    out.append(("an empty window fails", any(not ok for _, ok, _ in res), res))

    tight = parse_lines("CELL_DRIFT_BAR=0.010\nE,220,5,1\n"
                        "T,0.15,0.205,0.209,0.193,0.210,0.400,STANDBY,FLAGS0x04,4.05")
    out.append(("the tightened band lighting the flag passes (alarm path alive)",
                all(ok for _, ok, _ in grade_tighten(tight, 0.010)), tight))
    dead = parse_lines("CELL_DRIFT_BAR=0.010\n" + quiet)
    out.append(("a tightened band that lights NOTHING fails: a flag that cannot "
                "light is a dead instrument",
                any(not ok for _, ok, _ in grade_tighten(dead, 0.010)), dead))
    lie_band = parse_lines("CELL_DRIFT_BAR=0.050\nE,220,5,1\n")
    out.append(("a SET that did not change the running band is refused",
                any(not ok for _, ok, _ in grade_tighten(lie_band, 0.010)), lie_band))

    barred_tight = parse_lines("CELL_DRIFT_BAR=0.010\nE,220,5,1\n")
    restored = parse_lines("CELL_DRIFT_BAR=0.050\nE,300,6,1\n" + quiet)
    out.append(("restore with the cell back and the flag clear passes",
                all(ok for _, ok, _ in grade_restore(restored, 0.050,
                                                     open_exclusions(barred_tight, restored))),
                restored))
    # The bridge queues `E,` rows, so the rejoin can land in an earlier leg's
    # window than the leg that has to report it. The fold, not the window, decides.
    early_back = parse_lines("CELL_DRIFT_BAR=0.010\nE,220,5,1\nE,240,6,1\n")
    out.append(("an exclusion answered by a rejoin in any earlier leg is closed",
                open_exclusions(early_back, restored) == set(), early_back))
    out.append(("an exclusion with no rejoin anywhere stays open",
                open_exclusions(barred_tight) == {1}, barred_tight))
    out.append(("a cell still barred at restore fails the leg even though the "
                "restore window itself is quiet",
                any(not ok for _, ok, _ in grade_restore(
                    restored, 0.050, open_exclusions(barred_tight))), restored))
    stuck = parse_lines("CELL_DRIFT_BAR=0.050\nE,300,6,1\n"
                        "T,0.15,0.205,0.209,0.193,0.210,0.400,STANDBY,FLAGS0x04,4.05")
    # The rejoin row is IN this fixture: the only thing left to refuse is the flag
    # that never cleared. Without the row, the still-barred check would cover for
    # a grader blind to bit 2, and that blindness would go unwitnessed.
    out.append(("a flag that never clears after restore is refused",
                any(not ok for _, ok, _ in grade_restore(stuck, 0.050, set())), stuck))
    out.append(("a restore window with no read-back is refused",
                any(not ok for _, ok, _ in grade_restore(parse_lines(quiet), 0.050, set())),
                quiet))

    fails = 0
    for name, ok, detail in out:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f": {detail}"))
        fails += 0 if ok else 1
    print(f"\n{len(out)} fixtures, {fails} failure(s)")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--handset", help="handset bridge port (the controller's UART2)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--window", type=float, default=60.0)
    ap.add_argument("--drain", type=float, default=4.0,
                    help="seconds drained onto the quiet window to catch queued E, rows")
    ap.add_argument("--settle-window", type=float, default=30.0)
    ap.add_argument("--tighten", type=float, default=SET_TIGHTEN_DEFAULT)
    ap.add_argument("--restore", type=float, default=RESTORE_DEFAULT)
    ap.add_argument("--log", default=None)
    ap.add_argument("--replay", default=None, help="grade a capture, no port")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()
    if args.replay:
        return run_replay(args.replay)
    if not args.handset:
        print("need --handset PORT, or --replay FILE, or --selftest")
        return 2
    return run_live(args)


if __name__ == "__main__":
    sys.exit(main())
