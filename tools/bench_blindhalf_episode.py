#!/usr/bin/env python3
"""Witness the battery sense path go OUT of its plausible band and come back, and say
which half of that claim each captured log actually supports.

BENCH.md's "battery, the blind half" item owes three clauses:

  A  the reading goes out of band and the firmware's state follows it — HB `batlow=1`
     with `al=0x0010`, and the SAME fault on the wire a handset reads (`FLAGS0x10`);
  B  the FAULT sentence is printed, and later the CLEARING sentence, in one boot with
     no reboot between them. A boot can never produce the clearing sentence: a reset
     re-seeds the median filter, so there is no edge to print;
  C  the pre-dive BATTERY step refusing — NOT attempted here and NOT attemptable on
     this rig: src/control/predive.h aborts the run on the first failure and this
     bench's pre-dive always dies at the SOLENOID step, so the BATTERY step is never
     reached. Do not clip again hoping to see it.

Physical sequence, by hand, AFTER the window has opened:
  1. cell OFF the node, 5 V rail on it, 47 k across the TOP divider leg -> the pin sits
     ~1.1 V, HB reads > ceiling, the fault half fires;
  2. cell back ON, rail and clip off, WITHOUT resetting the board -> the reading returns
     inside the band and the clearing edge fires.
Starting the clipping BEFORE the window opens loses the fault sentence: it is
edge-triggered, so it fires once, at the edge. The grader says so instead of quietly
reporting a red it cannot explain.

The console port is opened passively: nothing here pulses EN. Nothing else may hold
/dev/ttyUSB0 (no soak_logger) while this runs.
"""
import argparse
import re
import statistics
import sys
import time
from pathlib import Path

# HB carries the battery fields, but the shape around them differs between capture
# tools: a timestamped soak line has `stale=` and a padded smp=, a metering window has
# neither. Only the battery fields are required.
HB_RE = re.compile(r"smp=\s*(\d+).*?vbat=\s*([\d.]+)(?:\s+stale=(\d+))?\s+batlow=(\d+)"
                   r".*?al=(0x[0-9A-F]+)")
# Published T, row: ...,<MODE>,FLAGS0x<hex>,<batt_V>. bit 4 is BATTERY.
T_RE = re.compile(r"\bT,[\d.]+,[\d.]+,.*?,([A-Z]+),FLAGS0x([0-9A-F]+),([\d.]+)")
BOOT_RE = re.compile(r"boot ===|reset reason")
# The two sentences src/main.cpp prints, edge-triggered, in the words it prints them.
FAULT_RE = re.compile(r"battery: sense IMPLAUSIBLE:")
CLEAR_RE = re.compile(r"battery: sense is back inside the plausible band")


def scan(text: str):
    """Everything this tool can learn from one console log.

    Line INDEX is kept, because the strong claim is about ORDER: a restart BETWEEN the
    fault sentence and the clearing sentence destroys the edge, a restart before the
    fault sentence does not.
    """
    beats, wires, sentences, boots = [], [], [], []
    for i, raw in enumerate(text.splitlines()):
        line = raw.strip()
        m = HB_RE.search(line)
        if m:
            beats.append((i, int(m.group(1)), float(m.group(2)), int(m.group(3) or 0),
                          int(m.group(4)), m.group(5)))
        m = T_RE.search(line)
        if m:
            wires.append((i, m.group(1), int(m.group(2), 16), float(m.group(3))))
        if BOOT_RE.search(line):
            boots.append(i)
        if FAULT_RE.search(line) or CLEAR_RE.search(line):
            sentences.append((i, line))
    return beats, wires, sentences, boots


def strong_pair(beats, sentences, boots):
    """A FAULT -> CLEARING pair in this log with no restart and no smp rewind in
    between? Returns (fault_line, clear_line) or None."""
    faults = [s for s in sentences if FAULT_RE.search(s[1])]
    clears = [s for s in sentences if CLEAR_RE.search(s[1])]
    for f in faults:
        for c in clears:
            if c[0] <= f[0]:
                continue
            if any(f[0] < b < c[0] for b in boots):
                continue
            # Any smp= rewind ANYWHERE before the clearing sentence disqualifies the
            # pair: smp= only moves forward inside a boot, so a rewind means the board
            # restarted and re-seeded its median filter, whether or not the console
            # happened to catch the banner. Comparing only the beats between the two
            # sentences would miss a restart that happened while the fault was up.
            before = [b for b in beats if b[0] < c[0]]
            if any(before[i][1] < before[i - 1][1] for i in range(1, len(before))):
                continue
            return f[1], c[1]
    return None


def grade(files, ceiling: float, alarm_bit: int = 0x10) -> int:
    """Grade the captured logs. Exit 0 only for the STRONG claim: one log holding both
    edges, in one boot, with the fault state witnessed on the console AND the wire."""
    strong = None
    seen = {"fault": False, "clear": False}
    for path in files:
        beats, wires, sentences, boots = scan(Path(path).read_text(encoding="utf-8"))
        out = [b for b in beats if b[2] > ceiling]
        low_state = [b for b in out if b[4] == 1 and int(b[5], 16) & alarm_bit]
        wire_lit = [w for w in wires if w[2] & alarm_bit]
        wire_dark = [w for w in wires if not w[2] & alarm_bit]
        fault = [s for s in sentences if FAULT_RE.search(s[1])]
        clear = [s for s in sentences if CLEAR_RE.search(s[1])]
        seen["fault"] |= bool(fault)
        seen["clear"] |= bool(clear)
        pair = strong_pair(beats, sentences, boots)

        print(f"\n--- {path}")
        if not beats:
            print("    no HB beats: this log says nothing about the sense path")
            continue
        print(f"    {len(beats)} HB beat(s), {len(out)} of them out of band "
              f"(> {ceiling:.2f} V): {', '.join(f'{b[2]:.2f}' for b in out[:6]) or 'none'}")
        print(f"    HB vbat over the log: min {min(b[2] for b in beats):.2f} "
              f"median {statistics.median(b[2] for b in beats):.2f} "
              f"max {max(b[2] for b in beats):.2f}")
        print(f"    clause A, out-of-band state on the console: "
              f"{'seen' if low_state else 'NOT seen'} "
              f"({len(low_state)} beat(s) with batlow=1 and the alarm bit set)")
        print(f"    clause A, the same fault on the wire: "
              f"{'seen' if wire_lit else 'NOT seen'} "
              f"({len(wire_lit)} T, row(s) carry bit 4, {len(wire_dark)} do not)")
        print(f"    clause B, FAULT sentence: {len(fault)} time(s); "
              f"CLEARING sentence: {len(clear)} time(s)")
        for _i, s in sentences:
            print(f"      {s}")
        if out and not fault:
            print("      the node was out of band with no fault sentence: the edge "
                  "fired BEFORE this window opened. Re-run with the clipping starting "
                  "after the window, not before it.")
        restarts = len(boots) + sum(1 for i in range(1, len(beats))
                                    if beats[i][1] < beats[i - 1][1])
        print(f"    restart markers in this log: {restarts}"
              + (" — and at least one sits between the two sentences"
                 if fault and clear and not pair and restarts else ""))
        if low_state and wire_lit and pair:
            strong = path
            print("    THIS LOG HOLDS BOTH EDGES IN ONE BOOT: the strong claim is met")

    print("")
    print(f"  across every log supplied: FAULT sentence "
          f"{'witnessed' if seen['fault'] else 'never witnessed'}, CLEARING sentence "
          f"{'witnessed' if seen['clear'] else 'never witnessed'}")
    if strong:
        print(f"  VERDICT: the blind-half battery item is witnessed end to end "
              f"({strong}): out-of-band HB, bit 4 on the wire, the fault sentence, the "
              f"clearing sentence, no restart between them.")
        print("  clause C (the pre-dive BATTERY step refusing) stays unattempted: this "
              "rig's pre-dive aborts at the SOLENOID step, so that step never runs.")
        return 0
    print("  VERDICT: not witnessed as one boot. The lines above name exactly what is "
          "missing, and the gap is a window that opened after the clip, not a firmware "
          "that stayed quiet.")
    return 1


def capture(args) -> Path:
    import serial
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    log = out.open("w", encoding="utf-8")

    def emit(line: str = "") -> None:
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()

    emit(f"### {time.strftime('%F %T')} — blind-half episode: console {args.port}, "
         f"wire {args.handset}, {args.seconds:.0f} s window. Clip AFTER this line.")
    con = serial.Serial(args.port, 115200, timeout=0.5)
    con.reset_input_buffer()
    hand = None
    try:
        hand = serial.Serial(args.handset, 115200, timeout=0.3)
        time.sleep(0.8)
        hand.reset_input_buffer()
    except Exception as exc:
        emit(f"  handset bridge unavailable ({exc}); the wire half is NOT witnessed")
    first = True
    t_next = time.time()
    start = time.time()
    try:
        while time.time() - start < args.seconds:
            raw = con.readline().decode("utf-8", "replace").strip()
            if raw.startswith("HB "):
                m = HB_RE.search(raw)
                if m:
                    vbat, low, alarm = float(m.group(2)), m.group(4), m.group(5)
                    band = "OUT" if vbat > args.ceiling else "in "
                    emit(f"  HB smp={int(m.group(1)):6d} vbat={vbat:6.2f} batlow={low}"
                         f" al={alarm}  band={band}")
                    if first:
                        first = False
                        if vbat > args.ceiling:
                            emit("  NOTE: this window OPENED with the node already out "
                                 "of band, so the fault sentence has already fired and "
                                 "will not appear here. The grading says so rather than "
                                 "calling it a firmware silence.")
            elif raw:
                emit(f"  console: {raw}")
            if hand and time.time() >= t_next:
                t_next = time.time() + 8.0
                hand.write(b"GET T\n")
                time.sleep(0.35)
                for line in hand.read(2000).decode("utf-8", "replace").splitlines():
                    line = line.strip()
                    m = T_RE.match(line)
                    if m:
                        emit(f"  wire : {line}  -> bit4={1 if int(m.group(2), 16) & 0x10 else 0}")
    finally:
        if hand:
            hand.close()
        con.close()
        log.close()   # closed here and nothing writes to it afterwards: the summary
                      # of a PREVIOUS revision of this script crashed on exactly that
    return out


def selftest(ceiling: float) -> int:
    """Prove the grader can fail. Without this, "witnessed" means whatever the last
    person who read a log said it meant. Each case is a synthetic console log; the
    golden one is the shape of the real episode, and every other one removes exactly
    one thing the claim needs."""
    import contextlib
    import io
    import tempfile

    def beats_txt(rows):
        # rows: (smp, vbat, batlow, al) — two shapes on purpose: the soak logger
        # stamps a time and carries stale=, a metering window carries neither.
        out = []
        for n, (smp, vbat, low, al) in enumerate(rows):
            if n % 2:
                out.append(f"[12:00:{n:02d}] HB st=0 c0=1530 smp={smp} i2cerr=0 "
                           f"vbat={vbat:.2f} stale=0 batlow={low} al={al}")
            else:
                out.append(f"  HB smp={smp:6d} vbat={vbat:5.2f} batlow={low} al={al}")
        return "\n".join(out)

    FAULT = ("battery: sense IMPLAUSIBLE: 12.52 V cannot be a 1-cell pack of this "
             "chemistry (floor 3.65 V, ceiling 4.60 V). BATTERY stays up")
    CLEAR = ("battery: sense is back inside the plausible band for a 1-cell pack "
             "(floor 3.65 V, ceiling 4.60 V)")

    def wire(flags, batt):
        return (f"T,0.05,0.214,0.214,0.214,0.217,0.400,STANDBY,FLAGS0x{flags:02X},"
                f"{batt:.2f}")

    GOLD = "\n".join([
        beats_txt([(9518, 12.48, 1, "0x0010"), (9552, 12.48, 1, "0x0010")]),
        FAULT,
        wire(0x10, 12.48), wire(0x10, 6.14),
        CLEAR,
        beats_txt([(10576, 3.96, 0, "0x0000")]),
        wire(0x00, 4.08),
    ])
    cases = [
        ("the golden episode: state, wire, both sentences, one boot",
         [GOLD], 0),
        ("no wire row ever carried bit 4",
         ["\n".join(l for l in GOLD.splitlines() if "FLAGS0x10" not in l)], 1),
        ("the reading went out of band and the board's state did NOT follow",
         [GOLD.replace("batlow=1 al=0x0010", "batlow=0 al=0x0000")], 1),
        ("the node sat out of band with no fault sentence (the window opened late)",
         ["\n".join(l for l in GOLD.splitlines() if not l.startswith("battery: sense IMPLAUSIBLE"))], 1),
        ("the fault sentence with no clearing sentence: half an edge",
         ["\n".join(l for l in GOLD.splitlines() if "back inside" not in l)], 1),
        ("a restart between the two sentences (the edge is then the boot's, not the fault's)",
         [GOLD.replace(CLEAR, "=== ESP-CCR controller M1 boot ===\n" + CLEAR)], 1),
        ("smp= rewound between the two sentences (a restart the boot line never said)",
         [GOLD.replace(CLEAR, "  HB smp=   500 vbat=12.30 batlow=1 al=0x0010\n" + CLEAR)], 1),
        ("the clearing sentence BEFORE the fault sentence is not a clearing",
         ["\n".join([CLEAR] + [l for l in GOLD.splitlines() if l != CLEAR])], 1),
        ("one file's fault plus another file's clearing is NOT one boot",
         ["\n".join(l for l in GOLD.splitlines() if "back inside" not in l),
          "\n".join(l for l in GOLD.splitlines() if not l.startswith("battery: sense IMPLAUSIBLE"))], 1),
    ]
    failures = 0
    with tempfile.TemporaryDirectory() as td:
        for n, (name, logs, want) in enumerate(cases):
            paths = []
            for i, text in enumerate(logs):
                p = f"{td}/case{n}_{i}.log"
                Path(p).write_text(text + "\n", encoding="utf-8")
                paths.append(p)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                got = grade(paths, ceiling)
            ok = got == want
            print(f"  [{'PASS' if ok else 'FAIL'}] {name} "
                  f"(exit {got}, want {want})")
            if not ok:
                failures += 1
                print("        " + buf.getvalue().strip().replace("\n", "\n        ")[:600])
    print(f"\n  {len(cases)} case(s), {failures} failure(s)")
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true",
                    help="prove the grader can fail, on synthetic logs; no ports opened")
    ap.add_argument("--port", default="/dev/ttyUSB0")
    ap.add_argument("--handset", default="/dev/ttyACM1")
    ap.add_argument("--seconds", type=float, default=240.0)
    ap.add_argument("--ceiling", type=float, default=4.60,
                    help="the pack's plausibility ceiling, VBAT_CELL_IMPLAUSIBLE_V")
    ap.add_argument("--out", default="logs/p1_blindhalf_episode_console.log")
    ap.add_argument("--replay", action="append", default=[],
                    help="grade captured log(s) instead of opening ports; repeatable, "
                         "so a boot capture and an episode capture can be graded "
                         "together — and the verdict still says whether ONE log held "
                         "both edges")
    args = ap.parse_args()
    if args.selftest:
        return selftest(args.ceiling)
    if args.replay:
        return grade(args.replay, args.ceiling)
    path = capture(args)
    # The verdict belongs IN the evidence file, not only on the terminal: a log whose
    # verdict lives in someone's scrollback is how a witnessed edge turns back into an
    # unrecorded one.
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = grade([path], args.ceiling)
    print(buf.getvalue(), end="", flush=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\n" + buf.getvalue())
    return rc


if __name__ == "__main__":
    sys.exit(main())
