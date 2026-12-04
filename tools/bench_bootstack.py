#!/usr/bin/env python3
"""Metal leg for docs/REVIEW.md §1 P21: WHO costs the control task its stack.

The finding, metered by tools/bench_airpoint_predive.py on 2026-12-04: the
control task's free-stack floor came in at **384 B** and **592 B** on two boots
and **1908 B** on two single-command attributions, and the first
`** stack low:` shout landed at t+15.5 s — before the bench had sent anything.
`stk=` in HB is one sample per 5 s window, so the beat cannot say what ran
inside the window. This leg runs the probe build (`pio run -e esp32_bootstack
-t upload`) and grades the trace that probe produces.

What the probe claims, and therefore what this tool grades:
FreeRTOS's `uxTaskGetStackHighWaterMark()` only ever falls within a boot, so the
FIRST moment it falls is the moment the deepest path in the machine's history
ran, and the activity tag main.cpp was holding at that moment is the
attribution. So the graded shape is a staircase:

  BOOTSTACK t=<ms> cyc=<n> tag=<tag> hwm=<bytes> heap=<free>[ DROP][ MILE]

Checks, all graded on the exit code (0 = the trace is internally honest):

  1  the probe banner arrived — a run of the SHIPPING image would produce a
     silent "no drops" reading, which is exactly the false pass to refuse;
  2  the creator lines name every task the boot allocated, including `control`;
  3  the watermark sequence is monotone non-increasing, and an explicit RISE
     line (the probe's own violation report) is a failure, not a detail;
  4  the ladder covers the boot: cyc starts at 0/1 and reaches the milestones,
     so "the floor was already fixed at t=…" is backed by samples, not absence;
  5  every DROP line carries a tag from the published vocabulary
     (`cycle:*`, `aircal:*`, `calo2:*`, `predive:*`, `dive:*`, `boot:*`);
  6  JOIN: the probe's last watermark equals the minimum `stk=` of HB beats in
     the same window within 64 B — two readers of one FreeRTOS number that
     disagree mean one of them is sampling the wrong task;
  7  the crossing, if there is one: the first sample under
     `stackwatch::kWarnFreeBytes` (512 B) must carry a usable tag — a number
     with no name on it is not an attribution — and if the probe's floor is
     under that line, the firmware's own `** stack low:` shout must be in the
     capture, because stackwatch watches the same task on the same board.

This tool does NOT decide P21: the floor being under 512 B is the finding, and
it is graded by hw_accept.py's `stk=` row and by bench_airpoint_predive.py's
stack row. What THIS leg grades is that the attribution is trustworthy, because
an untrustworthy attribution is worse than none.

Ports come from tools/port_id.py first — the two identical CP2102s swap under
the USB stack. Console only by default (/dev/ttyUSB0): the console is
watch-only, so adding traffic means opening the handset bridge, and adding
traffic to an attribution run changes what is being attributed. `--commands`
does exactly that — it replays the deep-boot shape (CAL AIR inside the warm-up
gate, CAL AIR after the gate, CHECK) over the bridge — and its log is a
DIFFERENT question from the idle run: which tagged branch costs the depth, once
a branch is known to be involved. NEVER run this while tools/soak_logger.py
holds the console port.

Usage:
  ~/.platformio/penv/bin/python tools/bench_bootstack.py logs/<file>.log [--commands]
  ~/.platformio/penv/bin/python tools/bench_bootstack.py --replay logs/<file>.log
  ~/.platformio/penv/bin/python tools/bench_bootstack.py --selftest

Exit code: 0 the trace is honest, 1 a check failed, 2 a setup error.
"""
import argparse
import re
import sys
import time

BS = re.compile(r"^BOOTSTACK t=(\d+) cyc=(\d+) tag=(\S+) hwm=(\d+) heap=(\d+)(.*)$")
CREATOR = re.compile(r"^BOOTSTACK-creator name=(\S+) stack=(\d+) ok=(\d) heap=(\d+)")
BS_BANNER = re.compile(r"^BOOTSTACK probe:")
HB_STK = re.compile(r"^HB st=.*\bstk=(\d+)\b")
SHOUT = re.compile(r"stack low", re.I)
STACK_FLOOR = 512          # stackwatch::kWarnFreeBytes
JOIN_TOL = 64              # two readers of one watermark, in bytes
# The tag vocabulary test/test_bootstack pins against main.cpp. A tag outside it
# means the trace came from a build whose sites moved.
TAG_OK = re.compile(r"^(boot|cycle|aircal|calo2|predive|dive|idle)(:[a-z0-9+.-]+)?$")


class Trace:
    def __init__(self):
        self.bs = []          # (t_ms, cyc, tag, hwm, heap, flags)
        self.creators = []    # (name, stack, ok)
        self.banner = False
        self.hb_stk = []      # stk= from every HB beat
        self.rise = []        # the probe's own violation lines
        self.shouts = []


def parse_console(ln, tr):
    """One console line. No filtering here: the staircase is the evidence and a
    filtered BOOTSTACK line is the false pass this tool exists to refuse."""
    if not ln:
        return
    if BS_BANNER.match(ln):
        tr.banner = True
        return
    if (m := CREATOR.match(ln)):
        tr.creators.append((m.group(1), int(m.group(2)), int(m.group(3))))
        return
    if (m := BS.match(ln)):
        tr.bs.append((int(m.group(1)), int(m.group(2)), m.group(3),
                      int(m.group(4)), int(m.group(5)), m.group(6).strip()))
        if "RISE" in m.group(6):
            tr.rise.append(ln)
        return
    if ln.startswith("HB st="):
        if (m := HB_STK.match(ln)):
            tr.hb_stk.append(int(m.group(1)))
        return
    if SHOUT.search(ln):
        tr.shouts.append(ln)


def grade(tr):
    checks = []

    def g(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    g("1 the probe banner arrived (this is the BOOTSTACK image, not the shipping one)",
      tr.banner, "no `BOOTSTACK probe:` line: an image without the probe prints no "
                 "staircase, and 'no drops' would be read as 'no deep path'")
    g("2 the boot named the tasks it allocated, control included",
      any(c[0] == "control" for c in tr.creators) and tr.creators,
      f"creator lines: {tr.creators}")
    g("2 and every created task reported ok",
      tr.creators and all(c[2] == 1 for c in tr.creators),
      f"creator lines: {tr.creators}")

    hwms = [b[3] for b in tr.bs]
    ups = [(i, hwms[i - 1], hwms[i]) for i in range(1, len(hwms)) if hwms[i] > hwms[i - 1]]
    # `tr.bs and` on purpose: a monotonicity check over an empty list is a
    # vacuous pass, which is the exact false PASS this leg exists to refuse.
    g("3 the watermark only ever falls (a rise means the probe or the log lies)",
      tr.bs and not ups, f"{len(tr.bs)} samples, rises at indices {ups[:4]}")
    g("3 and the probe's own RISE report never fired",
      tr.bs and not tr.rise, f"rise lines: {tr.rise[:2]}")

    cycs = [b[1] for b in tr.bs]
    g("4 the ladder covers the boot: cyc 0 or 1 is sampled, and milestones fired",
      tr.bs and min(cycs) <= 1 and max(cycs) >= 100,
      f"cyc range {min(cycs) if cycs else None}..{max(cycs) if cycs else None}")
    miles = [b for b in tr.bs if "MILE" in b[5]]
    g("4 and milestone lines exist, so a no-drop boot still says when its floor was fixed",
      miles, "no MILE lines: the ladder is not running and 'no drops' is unproven")

    drops = [b for b in tr.bs if "DROP" in b[5]]
    badtag = [b for b in tr.bs if b[2] == "unknown" or not TAG_OK.match(b[2])]
    g("5 every sample carries a tag from the published vocabulary",
      tr.bs and not badtag, f"unrecognised tags: {badtag[:3]}")

    # The join against HB: two readers of the same FreeRTOS watermark. hb_stk is
    # stackwatch's own sample of SLOT_CONTROL (main.cpp prints `stk=` from
    # freeFor(SLOT_CONTROL)), so a disagreement beyond the tolerance means one
    # of them is looking at a different task, and the attribution is worthless.
    if tr.bs and tr.hb_stk:
        bs_floor = min(hwms)
        hb_floor = min(tr.hb_stk)
        g(f"6 the probe's floor and HB's stk= floor agree within {JOIN_TOL} B",
          abs(bs_floor - hb_floor) <= JOIN_TOL,
          f"probe floor {bs_floor} B vs HB stk= floor {hb_floor} B "
          f"({len(tr.hb_stk)} beats)")
    else:
        g("6 the probe's floor and HB's stk= floor agree within "
          f"{JOIN_TOL} B", False,
          "one of the two readers produced nothing: the join cannot be graded")

    # The answer of the leg, printed as a graded line so an unattributed floor
    # cannot pass as an attributed one.
    floor = min(hwms) if hwms else None
    first_tag = tr.bs[0][2] if tr.bs else None
    floor_tag = next((b[2] for b in tr.bs if b[3] == floor and "DROP" in b[5]),
                     tr.bs[-1][2] if tr.bs else None)
    crossing = next((b for b in tr.bs if b[3] < STACK_FLOOR), None)
    if crossing is None:
        # Nothing crossed the line: the row is satisfied by the measurement, not
        # by silence — the staircase sampled the whole window (rows 4) and HB
        # agrees on the floor (row 6), so "no crossing" is a reading.
        g(f"7 the staircase found no control-task floor under {STACK_FLOOR} B",
          floor is not None, f"no BOOTSTACK samples at all")
    else:
        g(f"7 the crossing under {STACK_FLOOR} B carries a tag, so the floor has a name",
          TAG_OK.match(crossing[2]) and crossing[2] != "unknown",
          f"floor {floor} B, first crossing tag {crossing[2]!r}, first tag "
          f"{first_tag!r}")
    # Join with the firmware's OWN tripwire (stackwatch, sampled every 5 s): a
    # control-task floor under the shout line must make it shout. If the probe
    # says 384 B and the shout never arrives, one of the two is not looking at
    # the control task, and the attribution is worthless.
    below = floor is not None and floor < STACK_FLOOR
    g("7 and the firmware's own `** stack low:` shout agrees with the probe's floor",
      tr.bs and ((below and bool(tr.shouts)) or not below),
      f"probe floor {floor} B, shouts {len(tr.shouts)}"
      + ("" if not below else ": floor under the 512 B line and the shout never fired"))

    # Attribution table (informational, printed always; the graded rows above
    # decide the exit code).
    lines = []
    if tr.bs:
        prev = None
        for t_ms, cyc, tag, hwm, heap, flags in tr.bs:
            if "DROP" in flags and hwm != prev:
                prev = hwm
                lines.append(f"    t+{t_ms/1000:6.1f}s cyc={cyc:5d} hwm={hwm:5d} B  <- {tag}")
        if crossing:
            lines.append(f"    first sample under {STACK_FLOOR} B: tag {crossing[2]} "
                         f"at t+{crossing[0]/1000:.1f}s, hwm={crossing[3]} B")
        lines.append(f"    floor {floor} B; HB stk= floor {min(tr.hb_stk) if tr.hb_stk else None} B; "
                     f"shouts {len(tr.shouts)}")
    return checks, lines


def print_grade(checks, table, log=None):
    print("\n--- P21 attribution grade ---")
    fails = 0
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f": {detail}"))
        if not ok:
            fails += 1
    print("\n--- where the control task's stack went ---")
    for l in (table or ["    (no BOOTSTACK samples to attribute)"]):
        print(l)
    if log:
        log.write("\n# grade\n")
        for name, ok, detail in checks:
            log.write(f"# [{'PASS' if ok else 'FAIL'}] {name}"
                      + ("" if ok else f": {detail}") + "\n")
        for l in table:
            log.write("# " + l + "\n")
    print(f"\n{len(checks)} checks, {fails} failure(s)")
    return fails


# ---------------------------------------------------------------------------
# Selftest: planted traces through the same parser and grade(), no port opened.
# ---------------------------------------------------------------------------
def _trace(lines=None):
    tr = Trace()
    for ln in (lines or []):
        parse_console(ln, tr)
    return tr


def _fixture():
    return [
        "BOOTSTACK probe: control-task stack attribution (-DBOOTSTACK; not a dive image).",
        "BOOTSTACK-creator name=sensor stack=4096 ok=1 heap=148000",
        "BOOTSTACK-creator name=hud stack=4096 ok=1 heap=145000",
        "BOOTSTACK-creator name=supervisor stack=3072 ok=1 heap=144000",
        "BOOTSTACK-creator name=control stack=4096 ok=1 heap=143000",
        "BOOTSTACK t=120 cyc=0 tag=boot:entry hwm=3584 heap=141000 DROP MILE",
        "BOOTSTACK t=250 cyc=1 tag=boot:entry hwm=3584 heap=141000 MILE",
        "HB st=0 c0=1560 c1=1587 c2=1592 fresh=111 vote=0.211 al=0x0000 pulses=0 "
        "stk=3584 u2stk=4000 worst=6 cfggen=1/1 railstate=0 heap=141000 heapmin=139000 "
        "heapbig=97000 expref=0 expab=0 rfires=0 rmiss=0 rmax=0 rblind=0",
        "BOOTSTACK t=6200 cyc=42 tag=aircal:sample+flash hwm=1680 heap=138000 DROP",
        "BOOTSTACK t=9100 cyc=100 tag=aircal:sample+flash hwm=1680 heap=138000 MILE",
        "HB st=0 c0=1561 c1=1588 c2=1592 fresh=111 vote=0.210 al=0x0000 pulses=0 "
        "stk=1680 u2stk=3900 worst=480 cfggen=1/1 railstate=0 heap=138000 heapmin=136000 "
        "heapbig=96000 expref=0 expab=0 rfires=0 rmiss=0 rmax=0 rblind=0",
        "BOOTSTACK t=21000 cyc=210 tag=predive:record+console hwm=384 heap=137000 DROP",
        "BOOTSTACK t=51000 cyc=500 tag=idle hwm=384 heap=137000 MILE",
        "HB st=0 c0=1561 c1=1588 c2=1592 fresh=111 vote=0.210 al=0x0000 pulses=0 "
        "stk=384 u2stk=3900 worst=660 cfggen=1/1 railstate=0 heap=137000 heapmin=135000 "
        "heapbig=95000 expref=0 expab=0 rfires=0 rmiss=0 rmax=0 rblind=0",
        "** stack low: 384 bytes free in 'control'",
    ]


def _names(checks):
    return {name: ok for name, ok, _ in checks}


def selftest():
    fails = []

    def expect(name, cond, detail=""):
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + ("" if cond else f": {detail}"))
        if not cond:
            fails.append(name)

    checks, table = grade(_trace(_fixture()))
    h = _names(checks)
    expect("a honest probe trace passes every check", all(h.values()),
           str([n for n in h if not h[n]]))
    expect("...and the attribution table names the tag that set the floor",
           any("aircal:sample+flash" in l or "predive:record+console" in l for l in table),
           str(table))
    expect("...and the 512 B crossing is attributed, not just numbered",
           h["7 the crossing under 512 B carries a tag, so the floor has a name"])
    expect("...and the firmware's own shout backs the probe's floor",
           h["7 and the firmware's own `** stack low:` shout agrees with the "
              "probe's floor"])

    tr = _trace(_fixture())
    tr.banner = False
    checks, _ = grade(tr)
    expect("a shipping-image run (no probe banner) is refused, not read as 'no drops'",
           not _names(checks)["1 the probe banner arrived (this is the BOOTSTACK image, "
                              "not the shipping one)"])

    tr = _trace(_fixture())
    tr.creators = [c for c in tr.creators if c[0] != "control"]
    checks, _ = grade(tr)
    expect("a boot that never named the control task is caught",
           not _names(checks)["2 the boot named the tasks it allocated, control included"])

    lines = _fixture() + ["BOOTSTACK t=60000 cyc=600 tag=idle hwm=3500 heap=136000 DROP"]
    checks, _ = grade(_trace(lines))
    expect("a watermark that rises reddens the monotone row",
           not _names(checks)["3 the watermark only ever falls (a rise means the probe "
                              "or the log lies)"])

    lines = _fixture() + ["BOOTSTACK t=60000 cyc=600 tag=idle hwm=384 heap=136000 "
                          "RISE-PROBE-LIES"]
    checks, _ = grade(_trace(lines))
    expect("the probe's own RISE report reddens its own row, even when the numbers "
           "look monotone",
           not _names(checks)["3 and the probe's own RISE report never fired"])

    checks, _ = grade(_trace(_fixture()))
    # The join: HB says 384 B, the probe says 1680 B — one of them is sampling a
    # different task, and every attribution in the file is then worthless.
    tr = _trace(_fixture())
    tr.hb_stk = [3584, 3584, 3584]
    checks, _ = grade(tr)
    expect("probe floor and HB stk= floor disagreeing reddens the join",
           not _names(checks)["6 the probe's floor and HB's stk= floor agree within 64 B"])

    lines = [l.replace("tag=aircal:sample+flash", "tag=unknown")
             .replace("tag=predive:record+console", "tag=unknown") for l in _fixture()]
    checks, _ = grade(_trace(lines))
    n = _names(checks)
    expect("an untagged drop cannot carry the attribution",
           not n["5 every sample carries a tag from the published vocabulary"]
           and not n["7 the crossing under 512 B carries a tag, so the floor has a name"])

    lines = [l for l in _fixture() if " MILE" not in l and "cyc=0 " not in l and "cyc=1 " not in l]
    checks, _ = grade(_trace(lines))
    expect("a staircase with no milestones and no early cycles is refused",
           not _names(checks)["4 the ladder covers the boot: cyc 0 or 1 is sampled, "
                              "and milestones fired"])

    # A boot whose floor stays above the line must NOT fail the attribution row:
    # the finding is the floor, the leg is the attribution.
    lines = [l for l in _fixture() if "hwm=384" not in l and "stk=384" not in l
             and "stack low" not in l]
    checks, _ = grade(_trace(lines))
    expect("a boot that never crosses 512 B still passes the attribution row",
           _names(checks)["7 the staircase found no control-task floor under 512 B"])

    # Probe says 384 B, the firmware's own tripwire never shouted: the two are
    # not watching the same task, so no tag in this file means what it appears to.
    lines = [l for l in _fixture() if "stack low" not in l]
    checks, _ = grade(_trace(lines))
    expect("a probe floor under the shout line with NO shout in the capture is caught",
           not _names(checks)["7 and the firmware's own `** stack low:` shout agrees "
                              "with the probe's floor"])

    checks, table = grade(Trace())
    expect("an empty capture reddens everything it claims, and the table says so",
           not any(ok for _, ok, _ in checks)
           and table == [], f"{table}")

    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", nargs="?", help="console capture to write (or grade with --replay)")
    ap.add_argument("--con", default="/dev/ttyUSB0")
    ap.add_argument("--hs", default="/dev/ttyACM1",
                    help="handset bridge: the ONLY command path (the console is "
                         "watch-only, nothing reads commands off it)")
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--commands", action="store_true",
                    help="replay the deep-boot shape over the handset bridge: CAL AIR "
                         "in the gate, CAL AIR after the gate, CHECK. Off by default "
                         "so the attribution run adds no traffic of its own.")
    ap.add_argument("--replay", action="store_true", help="grade an existing log file")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    if args.replay:
        if not args.log:
            print("--replay needs a log file", file=sys.stderr)
            return 2
        tr = Trace()
        with open(args.log, errors="replace") as f:
            for ln in f:
                ln = ln.strip()
                # Accept both the echoed form this tool writes ("[con] BOOTSTACK …")
                # and raw console bytes.
                if ln.startswith("[con] "):
                    ln = ln[6:]
                parse_console(ln, tr)
        checks, table = grade(tr)
        return 1 if print_grade(checks, table) else 0

    try:
        import serial
    except ImportError:
        print("needs pyserial: run with ~/.platformio/penv/bin/python", file=sys.stderr)
        return 2
    try:
        con = serial.Serial(args.con, 115200, timeout=0.05)
    except Exception as exc:
        print(f"cannot open {args.con}: {exc}\n"
              f"name the ports first with tools/port_id.py --listen 4, and make sure "
              f"tools/soak_logger.py is not holding the console", file=sys.stderr)
        return 2

    log = open(args.log, "w") if args.log else None
    if log:
        log.write(f"# bench_bootstack console={args.con} commands={int(args.commands)} "
                  f"start={time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    hs = None
    if args.commands:
        try:
            hs = serial.Serial(args.hs, 115200, timeout=0.05)
        except Exception as exc:
            print(f"cannot open the handset bridge {args.hs}: {exc}\n"
                  f"--commands needs the bridge: the console is watch-only", file=sys.stderr)
            con.close()
            if log:
                log.close()
            return 2
        time.sleep(1.2)          # opening the bridge resets it
        hs.reset_input_buffer()
        hs.write(b"\r\n")
        hs.flush()
        end = time.time() + 0.6
        while time.time() < end:
            hs.readline()

    # Cold boot through RTS: the leg must start at the top of the boot, because
    # P21's floor is set in the first seconds.
    con.dtr = False
    con.rts = True
    time.sleep(0.1)
    con.rts = False
    con.reset_input_buffer()
    t0 = time.time()

    def emit(s):
        line = (time.strftime("%H:%M:%S") + ".%03d" % (int(time.time() * 1000) % 1000)
                + f" t+{time.time() - t0:5.1f}s] {s}")
        print(line, flush=True)
        if log:
            log.write(line + "\n")
            log.flush()

    def ask(cmd):
        if hs is None:
            return
        hs.write((cmd + "\r\n").encode())
        hs.flush()

    emit(f"--- P21 probe leg on {args.con}: {args.seconds} s of boot + idle"
         + (" + the deep-boot commands over the bridge" if args.commands else ""))
    tr = Trace()
    buf = ""
    buf_h = ""
    asked = set()
    END = time.time() + args.seconds
    while time.time() < END:
        if con.in_waiting:
            buf += con.read(con.in_waiting).decode("utf-8", "replace")
        while "\n" in buf:
            ln, buf = buf.split("\n", 1)
            ln = ln.strip()
            if ln.startswith("BOOTSTACK") or ln.startswith("HB st=") or SHOUT.search(ln) \
                    or ln.startswith("cal air") or ln.startswith("pre-dive") \
                    or ln.startswith("**"):
                emit("[con] " + ln[:340])
            parse_console(ln, tr)
        if hs is not None and hs.in_waiting:
            buf_h += hs.read(hs.in_waiting).decode("utf-8", "replace")
        while "\n" in buf_h:
            ln, buf_h = buf_h.split("\n", 1)
            ln = ln.strip()
            if ln:
                emit("[hs] " + ln[:140])
        el = time.time() - t0
        if args.commands:
            if el >= 8.0 and "gate" not in asked:
                asked.add("gate")
                emit("--- CAL AIR inside the 30 s warm-up gate")
                ask("CAL AIR")
            elif el >= 40.0 and "air" not in asked:
                asked.add("air")
                emit("--- CAL AIR after the gate (12 s window + flash save)")
                ask("CAL AIR")
            elif el >= 70.0 and "check" not in asked:
                asked.add("check")
                emit("--- CHECK (the pre-dive walk + verdict record)")
                ask("CHECK")

    emit("--- collecting the last console lines")
    end = time.time() + 5
    while time.time() < end:
        if con.in_waiting:
            buf += con.read(con.in_waiting).decode("utf-8", "replace")
        while "\n" in buf:
            ln, buf = buf.split("\n", 1)
            parse_console(ln.strip(), tr)

    if log:
        log.write("\n# the staircase as graded\n")
        for t_ms, cyc, tag, hwm, heap, flags in tr.bs:
            log.write(f"BOOTSTACK t={t_ms} cyc={cyc} tag={tag} hwm={hwm} heap={heap} {flags}\n")
    checks, table = grade(tr)
    fails = print_grade(checks, table, log)
    if log:
        log.close()
    if hs is not None:
        hs.close()
    con.close()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
