#!/usr/bin/env python3
"""Metal leg: CAL AIR's air point across power-up, and the reordered pre-dive.

Opened with docs/REVIEW.md §1 P19/P20 (2026-12-04): the air point moved from RAM
to a versioned checksummed record in NVS, and the pre-dive's solenoid step was
split into FIRE (pulses + the rail's drive-window arithmetic) and INJECT (the
ppO2 rise, appended as step 5). Both halves are host-graded; this leg is what
only metal can say.

What it drives, in order, and what each phase has to show:

  A  boot: the console states its calibration state in words — `cal air: no
     point on flash …` on a fresh image, or `cal air: loaded from flash raw
     cell0=…` once a point exists — and the `[CELLS UNCALIBRATED: run CAL AIR]`
     nag matches that state. Never both, never neither: a nag beside a loaded
     point is a firmware contradiction, and silence from a board that never
     printed its state is a vacuous pass.
  B  CAL AIR inside the 30 s warm-up gate: refused, and `GET CALAIR` answers
     code 3 with the seconds still owed.
  C  CAL AIR after the gate: `cal air: OK raw …`, then `cal air: saved to
     flash` (the store proves its own write by reading the record back through
     the reader a boot uses), and `GET CALAIR` answers code 2 with the raws.
  D  an EN cycle through the console's RTS pin: the boot loads the point
     (same raws as the save — numbers, not adjectives), the nag is gone from a
     boot that was actually captured, and `GET CALAIR` answers code 10 carrying
     those same counts, so a client CAN ask whether this boot is calibrated from
     flash (§1 P19 item 3, closed on metal 2026-12-04). Graded by number, so the
     claim cannot outlive a firmware that goes back to answering code 0.
  E  CHECK on that reboot, with cells calibrated from flash and never
     re-sampled this power-up: `PRE,` walks to its verdict — the five addressed
     steps PASS, field 6 (the passed bit) is 0, and field 7 (the appended
     INJECT step) is the FAIL, because an open loop cannot raise ppO2. The
     console's fire tail must close: pulses delivered == drive windows
     witnessed, 0 short of the pull-in line, 0 never sampled.
  F  the pre-dive failure reaches the surface log (console shows id 16; the
     record's `value` column is only readable over HTTP, and this bench has no
     Wi-Fi path to the board — that half stays owed, not assumed).
  G  `TEST CELLS` still answers with its state line — FIRE shares the
     injector's non-AUTO pulse path.

The bench verdict IS a FAIL at step 5. A run that reports `pre_dive_pass` here
would mean INJECT was satisfied without a sealed chamber, and this leg would
have to be believed less. What grades is that the numbers agree on which step
failed and that the coil half passed on its own arithmetic.

Ports come from tools/port_id.py first — the two identical CP2102s swap under the
USB stack. Defaults are the current bench: /dev/ttyUSB0 is the controller's own
console (watch + the EN pulse through RTS), /dev/ttyACM1 the handset bridge
(commands). Opening the bridge port resets the bridge, so its boot noise is
flushed before anything is asked. NEVER run this while tools/soak_logger.py holds
the console port.

Usage:
  ~/.platformio/penv/bin/python tools/bench_airpoint_predive.py logs/<file>.log
  ~/.platformio/penv/bin/python tools/bench_airpoint_predive.py --selftest

Exit code is the verdict: 0 all checks passed, 1 a check failed, 2 a setup error.
The selftest grades planted console/wire lines through the same parser and the
same grade() the live leg uses, so a weakened check reddens a planted fault.
"""
import argparse
import re
import sys
import time

# ---------------------------------------------------------------------------
# The two wire shapes and the console sentences the leg grades. Kept as module
# constants because the selftest plants them and the live run parses them.
# ---------------------------------------------------------------------------
CAL = re.compile(r"^CALAIR,(\d+),(\d+),(\d+),([^,]*),([^,]*),([^,]*),([^,]*),(\d+)$")
PRE = re.compile(r"^PRE,(\d+),(\d+),(\d+),(\d+),(\d+),(\d+)(?:,(\d+))?$")
CELLS = re.compile(r"^CELLS,(\d+),([0-7]{3}),([0-7]{3}),(\d+)")
RECORD = re.compile(r"surface: record (\d+) id (\d+)")
EV_CAL = re.compile(r"^E,\d+,7,(\d+)")
HB_RAIL = re.compile(r"pulses=(\d+).*?railstate=(\d+).*?rfires=(\d+) rmiss=(\d+) "
                     r"rmax=(\d+)(?: rblind=(\d+))?")
HB_CYCLE = re.compile(r"stk=(\d+) u2stk=(\d+) worst=(\d+)")
W = ["pending", "running", "PASS", "FAIL"]
FIRE_MIN_MV = 800      # VRAIL_FIRE_MIN_MV in include/config/defaults.h
PULSE_MS = 300         # INJ_PULSE_MS: the drive the fire witness brackets per cycle
STACK_FLOOR = 512      # stackwatch::kWarnFreeBytes, the same line hw_accept grades
SHOUT = re.compile(r"stack low", re.I)

BOOT_KEEP = re.compile(r"cal air|CELLS UNCAL|settings:|pre-dive|rail|warmup|surface:|"
                       r"CELLS |AUTO|FAIL|refus|Guru|abort|reset reason|ets |stack low", re.I)

CAL_LOADED = "cal air: loaded from flash"
CAL_NONE = "no point on flash"
NAG = "CELLS UNCALIBRATED"
FIRE_TAIL = re.compile(r"pre-dive fire: (\d+) pulse\(s\) delivered, (\d+) rail drive "
                       r"window\(s\) witnessed, (\d+) short of the pull-in line, "
                       r"(\d+) never sampled")
FAIL_STEP5 = re.compile(r"pre-dive: FAIL step 5: injected oxygen")
CAL_OK_RAW = re.compile(r"cal air: OK  raw cell0=(\d+) cell1=(\d+) cell2=(\d+)")
LOADED_RAW = re.compile(r"loaded from flash  raw cell0=(\d+) cell1=(\d+) cell2=(\d+)")


class Evidence:
    """Everything the leg collects. The parsers fill it; grade() reads it."""

    def __init__(self):
        self.boot = {"boot1": [], "boot2": []}
        self.calair_wire = []
        self.calair_console = []
        self.predive_console = []
        self.pre_last = None
        self.pre_final = None
        self.cells_line = None
        self.surface = []          # (seq, id) from the console
        self.ev_cal = []           # E-row calibration verdict codes
        self.hb = []               # HB beats, full length: the rail tail is last
        self.hb_t = []             # the same beat's elapsed seconds, or None
        self.shouts = []           # `** stack low:` — the firmware's own tripwire
        self.check_sent = False


def parse_console(ln, ev, which_boot, phase, stamp=None):
    """One console line. Boot windows keep EVERYTHING: the graded cal-air
    sentence is printed early in the banner, and a filtered boot window is how
    the first two runs of this leg 'lost' it and made a 'gone' check vacuous."""
    if not ln:
        return
    if ln.startswith("HB st="):
        if len(ev.hb) < 600:
            ev.hb.append(ln)      # the rail tail is the LAST field: keep the line whole
            ev.hb_t.append(stamp)  # so a cited log can say WHICH beat went low
        if phase in ("A", "D") and len(ev.boot[which_boot]) < 500:
            ev.boot[which_boot].append(ln)
        return
    if len(ev.boot[which_boot]) < 500:
        ev.boot[which_boot].append(ln)
    if SHOUT.search(ln):
        ev.shouts.append(ln)     # an echo filter that drops this hides a below-floor beat
    if m := RECORD.search(ln):
        ev.surface.append((int(m.group(1)), int(m.group(2))))
    if "cal air" in ln.lower():
        ev.calair_console.append(ln)
    if ln.lower().startswith("pre-dive"):
        ev.predive_console.append(ln)


def parse_handset(ln, ev, emit=lambda s: None, phase=""):
    """One handset-line answer. Returns True if it was a command receipt."""
    if not ln:
        return False
    if m := PRE.match(ln):
        v = [int(g) if g is not None else None for g in m.groups()]
        if v != ev.pre_last:
            emit("PRE warmup=%s air=%s fire=%s depth=%s battery=%s passed=%s "
                 "inject=%s  [%s]"
                 % (*[W[x] if x is not None else "-" for x in v[:5]], v[5],
                    W[v[6]] if v[6] is not None else "(absent)", phase))
            ev.pre_last = v
            ev.pre_final = v
        return False
    if m := CAL.match(ln):
        emit(f"CALAIR code={m.group(1)} age={m.group(2)} samples={m.group(3)} "
             f"spread={m.group(4)} raws={m.group(5)},{m.group(6)},{m.group(7)} "
             f"warmup_left={m.group(8)}")
        ev.calair_wire.append(ln)
        return False
    if m := CELLS.match(ln):
        emit(f"CELLS state={m.group(1)} pass={m.group(2)} fail={m.group(3)} "
             f"req={m.group(4)}")
        ev.cells_line = ln
        return False
    if m := EV_CAL.match(ln):
        emit(f"E-row cal verdict code={m.group(1)}")
        ev.ev_cal.append(ln)
        return False
    return ln.startswith(("OK", "ERR"))


def grade(ev):
    """Every claim this leg makes, with the evidence beside it. Returns
    [(name, ok, detail)] — the caller decides what to do with it, the selftest
    plants faults into the evidence and requires the right rows to go red."""
    b1 = "\n".join(ev.boot["boot1"])
    b2 = "\n".join(ev.boot["boot2"])
    cons = "\n".join(ev.calair_console)
    wire = "\n".join(ev.calair_wire)
    pred = "\n".join(ev.predive_console)
    checks = []

    def g(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    g("A boot 1 was captured (the banner arrived)", len(ev.boot["boot1"]) > 10,
      f"{len(ev.boot['boot1'])} lines")
    b1_state = (CAL_LOADED if CAL_LOADED in b1
                else CAL_NONE if CAL_NONE in b1 else None)
    g("A boot 1 states its calibration state in words", b1_state is not None,
      next((l for l in ev.boot["boot1"] if "cal air" in l.lower()),
           "no `cal air:` line in the boot banner"))
    g("A the uncalibrated nag matches that state (never both, never neither)",
      b1_state is not None
      and ((NAG in b1) == (b1_state == CAL_NONE)),
      f"state={b1_state}, nag={'yes' if NAG in b1 else 'no'}")
    g("B the gate refusal reached the wire with seconds left",
      re.search(r"CALAIR,3,\d+,\d+,[^,]*,[^,]*,[^,]*,[^,]*,[1-9]\d*$", wire, re.M),
      f"CALAIR answers: {wire[:200]}")
    g("C CAL AIR completed on the console", "cal air: OK" in cons,
      next((l for l in ev.calair_console if "OK" in l), "no `cal air: OK` line"))
    g("C and it said the point went to flash", "saved to flash" in cons,
      next((l for l in ev.calair_console if "flash" in l),
           "no save line: the point may have stayed in RAM only"))
    g("C and the wire verdict is code 2 with the raws",
      re.search(r"CALAIR,2,\d+,\d+,\d+,\d+,\d+,\d+,0$", wire, re.M),
      f"CALAIR answers: {wire[:200]}")
    g("D boot 2 was captured (the banner arrived)", len(ev.boot["boot2"]) > 10,
      f"{len(ev.boot['boot2'])} lines — an empty boot window makes every "
      "'gone' check vacuous")
    g("D the reboot loads the point off flash", CAL_LOADED in b2,
      next((l for l in ev.boot["boot2"] if "cal air" in l.lower()),
           "no cal air line in boot 2"))
    g("D and the uncalibrated nag is gone from a captured boot",
      NAG not in b2 and len(ev.boot["boot2"]) > 10,
      next((l for l in ev.boot["boot2"] if NAG in l), "boot 2 not captured"))
    saved, back = CAL_OK_RAW.search(cons), LOADED_RAW.search(b2)
    g("D the loaded raws are the raws that were saved",
      saved and back and saved.groups() == back.groups(),
      f"saved {saved.groups() if saved else None} vs loaded "
      f"{back.groups() if back else None}")
    # §1 P19 item 3, closed on metal 2026-12-04: a boot that loaded its point off
    # flash says so on the wire (code 10) and names the SAME counts the boot line
    # printed. Graded by number, so a firmware that slips back to code 0 reddens
    # this row instead of quietly satisfying it.
    seen10 = [l for l in ev.calair_wire if l.startswith("CALAIR,10,")]
    counts10 = None
    if seen10:
        try:
            counts10 = tuple(int(x) for x in seen10[0].split(",")[5:8])
        except ValueError:
            counts10 = None
    g("D the wire names the boot-loaded point: code 10 with the boot's own counts "
      "(§1 P19 item 3, closed on metal)",
      bool(seen10) and CAL_LOADED in b2 and back is not None
      and counts10 == tuple(int(x) for x in back.groups()),
      f"CALAIR code-10 answers: {seen10 or ev.calair_wire[-2:]}")
    g("E CHECK was sent and the sequence answered",
      ev.check_sent and ev.pre_final is not None,
      f"check_sent={ev.check_sent}, last PRE answer: {ev.pre_final}")
    pf = ev.pre_final or []
    has7 = len(pf) > 6 and pf[6] is not None
    g("E the PRE, line carries the appended 8th field", has7,
      f"last PRE answer: {ev.pre_final}")
    # Every step row is emitted whether or not the answer has the field, so a
    # missing field reddens its own claim instead of vanishing from the list.
    # Fields 1-5 = steps 0-4 by ADDRESS (warmup, air, FIRE, depth, battery),
    # 6 = passed, 7 = the appended INJECT step. Field 6 is never a step.
    g("E the five addressed steps all PASS",
      len(pf) >= 5 and all(x == 2 for x in pf[0:5]), f"step fields: {pf[0:5]}")
    g("E field 6 is still the passed bit (0 here)", len(pf) >= 6 and pf[5] == 0,
      f"field 6 = {pf[5] if len(pf) >= 6 else None}")
    g("E field 7 (the appended INJECT step) is the FAIL", has7 and pf[6] == 3,
      f"field 7 = {pf[6] if has7 else 'absent'}")
    m = FIRE_TAIL.search(pred)
    g("E the fire tail closes: pulses == windows, 0 missed, 0 blind",
      m and m.group(1) == m.group(2) and m.group(3) == "0" and m.group(4) == "0",
      next((l for l in ev.predive_console if "fire" in l), "no fire line"))
    hb = None
    for line in reversed(ev.hb):        # the LAST beat that carries the tail
        hb = HB_RAIL.search(line)
        if hb:
            break
    g("E and the HB beat's own counters say the same: pulses delivered, windows "
      "judged, 0 missed, peak over the pull-in line",
      hb and int(hb.group(1)) >= 3 and int(hb.group(2)) == 0
      and int(hb.group(3)) >= 3 and int(hb.group(4)) == 0
      and int(hb.group(5)) >= FIRE_MIN_MV,
      f"last HB rail tail: {hb.groups() if hb else 'no HB line with railstate='}")
    # The four-counter accounting (§1 P22). `rblind=` — windows that closed with
    # no sample inside them — is appended after rmax= so a beat can explain a
    # pulses/rfires gap instead of just showing one. Graded on EVERY beat, not
    # just the last: the impossible shape (more witnessed windows than commanded
    # pulses) is a counter bug, and a counter bug is not curable at the tail.
    no_blind = [l for l in ev.hb if "rfires=" in l and "rblind=" not in l]
    g("E every fire tail carries the appended rblind= field",
      ev.hb and not no_blind,
      f"{len(no_blind)} beat(s) with rfires= and no rblind=: "
      f"{no_blind[:1]}")
    # Honest accounting, settled by rail.h fireEnd() and reddened honestly on
    # REAL metal on 2026-12-06 (the first capture ever with rmiss>0: a
    # relay-open battery, every window judged, none reaching the pull-in
    # line). Every commanded pulse opens ONE window: judged (rfires) or blind
    # (rblind), disjoint halves — so pulses >= rfires + rblind. A miss is a
    # KIND of judged window (rmiss counts inside rfires), so its companion is
    # rmiss <= rfires. The pre-fix additive form double-counted misses.
    bad_acct = []
    miss_over = []
    for l in ev.hb:
        hm = HB_RAIL.search(l)
        if hm and hm.group(6) is not None:
            p, f_, mi, bl = (int(hm.group(1)), int(hm.group(3)),
                             int(hm.group(4)), int(hm.group(6)))
            if f_ + bl > p:
                bad_acct.append((p, f_, mi, bl))
            if mi > f_:
                miss_over.append((p, f_, mi, bl))
    g("E and pulses >= rfires + rblind on every beat",
      not bad_acct, f"impossible accounting: {bad_acct[:3]}")
    g("E and misses stay inside the judged windows on every beat",
      not miss_over, f"rmiss above rfires: {miss_over[:3]}")
    # Two things the rail witness quietly depends on, metered on this bench on
    # 2026-12-04: the witness brackets the pin level ONCE PER CONTROL CYCLE, so a
    # cycle longer than the pulse can close no window at all (471 ms and 660 ms
    # beats were metered beside a 300 ms pulse), and the control task's own stack
    # floor has been seen at 320 B — under the 512 B line the firmware shouts at.
    cyc = [m for m in (HB_CYCLE.search(l) for l in ev.hb) if m]
    worst_max = max((int(m.group(3)) for m in cyc), default=None)
    stk_floor = min((int(m.group(1)) for m in cyc), default=None)
    g(f"E no HB beat lets a control cycle outlive the {PULSE_MS} ms pulse the "
      "fire witness brackets",
      worst_max is not None and worst_max < PULSE_MS,
      f"worst= max {worst_max} ms vs INJ_PULSE_MS {PULSE_MS} ms")
    # The row grades `stk=`, which the firmware publishes as
    # stackwatch::worstFree() — the MINIMUM free stack over ALL six tasks, not
    # the control task alone (that is why bench_bootstack.py, which watches the
    # control task specifically, can legitimately see a HIGHER floor than HB).
    # Grading the worst-of-all against the shout line is the safety question;
    # naming which task it was is bench_bootstack's job.
    g(f"E and the tightest task's free-stack floor stays at or above the "
      f"{STACK_FLOOR} B shout line (HB stk= is the worst of all six tasks)",
      stk_floor is not None and stk_floor >= STACK_FLOOR,
      f"stk= floor {stk_floor} B")
    g("E and the firmware's own `** stack low:` shout never arrives",
      not ev.shouts, f"shouts: {ev.shouts[:2]}")
    g("E the console FAIL names step 5 and the gas reason", FAIL_STEP5.search(pred),
      next((l for l in ev.predive_console if "FAIL step" in l),
           f"pre-dive lines: {pred[:300]}"))
    g("F a pre-dive FAIL record reached the surface log (id 16)",
      any(r[1] == 16 for r in ev.surface), f"records seen: {ev.surface}")
    g("G `TEST CELLS` answers with its state line", ev.cells_line is not None,
      "no CELLS, line")
    return checks


def print_grade(checks, log=None):
    print("\n--- leg grade ---")
    fails = 0
    for name, ok, detail in checks:
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f": {str(detail)[:300]}")
        print(line, flush=True)
        if log:
            log.write(line + "\n")
        fails += 0 if ok else 1
    print(f"\n{len(checks)} checks, {fails} failure(s)")
    if log:
        log.write(f"\ngrade: {len(checks)} checks, {fails} failures\n")
    return fails


# ---------------------------------------------------------------------------
# Live run
# ---------------------------------------------------------------------------
def run_live(args):
    import serial      # only the live run needs it; --selftest must not

    con = serial.Serial(args.con, 115200, timeout=0.05)
    con.dtr = False
    con.rts = True                 # pulse EN: the leg starts from a cold boot
    time.sleep(0.1)
    con.rts = False
    con.reset_input_buffer()
    t0 = time.time()

    def emit(s):
        line = (time.strftime("%H:%M:%S") + ".%03d" % (int(time.time() * 1000) % 1000)
                + f" t+{time.time() - t0:5.1f}s] {s}")
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()

    log = open(args.log, "w")
    hs = serial.Serial(args.hs, 115200, timeout=0.05)
    time.sleep(1.2)                # opening the bridge resets it
    hs.reset_input_buffer()
    hs.write(b"\r\n")
    hs.flush()
    end = time.time() + 0.6
    while time.time() < end:
        hs.readline()

    def ask(cmd):
        hs.write((cmd + "\r\n").encode())
        hs.flush()

    ev = Evidence()
    phase, phase_t = "A", time.time()
    which_boot = "boot1"
    next_ask = 0.0
    buf_c = buf_h = ""
    log.write(f"# bench_airpoint_predive console={args.con} handset={args.hs} "
              f"start={time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    END = time.time() + 520
    while time.time() < END:
        if con.in_waiting:
            buf_c += con.read(con.in_waiting).decode("utf-8", "replace")
        while "\n" in buf_c:
            ln, buf_c = buf_c.split("\n", 1)
            ln = ln.strip()
            keep = (not ln.startswith("HB st=")) and BOOT_KEEP.search(ln)
            if keep:
                # 340 chars: HB's rail witness counters are the LAST fields of the
                # beat, so a shorter echo drops exactly the half that proves FIRE.
                emit("[con] " + ln[:340])
            parse_console(ln, ev, which_boot, phase, time.time() - t0)
        if hs.in_waiting:
            buf_h += hs.read(hs.in_waiting).decode("utf-8", "replace")
        while "\n" in buf_h:
            ln, buf_h = buf_h.split("\n", 1)
            ln = ln.strip()
            if parse_handset(ln, ev, emit, phase):
                emit("[hs] " + ln[:140])

        el = time.time() - t0
        if phase == "A" and el >= 6.0:
            phase, phase_t = "B", time.time()
            emit("--- B: CAL AIR inside the warm-up gate, then GET CALAIR")
            ask("CAL AIR")
        elif phase == "B" and time.time() - phase_t >= 2.0:
            ask("GET CALAIR")
            phase = "B2"
        elif phase == "B2" and time.time() - phase_t >= 40.0:
            phase, phase_t = "C", time.time()
            emit("--- C: CAL AIR again (gate expired; the 12 s window follows)")
            ask("CAL AIR")
        elif phase == "C" and time.time() - phase_t >= 20.0:
            emit("--- C: GET CALAIR (expect code 2 with the raws)")
            ask("GET CALAIR")
            phase = "C2"
        elif phase == "C2" and time.time() - phase_t >= 3.0:
            phase, phase_t = "D", time.time()
            emit("--- D: GET CALAIR before the EN cycle, then pulsing EN via RTS")
            ask("GET CALAIR")
            time.sleep(1.0)
            con.rts = True
            time.sleep(0.1)
            con.rts = False
            # NO reset_input_buffer(): the boot banner IS the evidence.
            which_boot = "boot2"
            ev.pre_last = ev.pre_final = None
        elif phase == "D" and time.time() - phase_t >= 45.0:
            phase, phase_t = "E", time.time()
            ask("GET CALAIR")      # what the wire says about a loaded boot
            time.sleep(1.0)
            emit("--- E: CHECK on the reboot, cells calibrated from flash only")
            ask("CHECK")
            ev.check_sent = True
            next_ask = time.time() + 5.0
        elif phase == "E":
            done = ev.pre_final and (ev.pre_final[5] == 1 or ev.pre_final[6] == 3
                                     or any(x == 3 for x in ev.pre_final[0:5]))
            if done:
                phase, phase_t = "F", time.time()
                emit("--- F: verdict reached; asking GET PRE and watching for the record")
                ask("GET PRE")
            elif time.time() - phase_t > 220:
                phase, phase_t = "F", time.time()
                emit("--- F: the sequence never reached a verdict inside 220 s")
            elif time.time() >= next_ask:
                next_ask = time.time() + 5.0
                ask("GET PRE")
        elif phase == "F" and time.time() - phase_t >= 12.0:
            phase, phase_t = "G", time.time()
            emit("--- G: TEST CELLS (the pulse machinery FIRE shares)")
            ask("TEST CELLS")
        elif phase == "G" and time.time() - phase_t >= 60.0:
            ask("GET CELLS")
            phase, phase_t = "H", time.time()
        elif phase == "H" and time.time() - phase_t >= 3.0:
            break

    emit("--- collecting the last console lines")
    end = time.time() + 8
    while time.time() < end:
        if con.in_waiting:
            buf_c += con.read(con.in_waiting).decode("utf-8", "replace")
        while "\n" in buf_c:
            ln, buf_c = buf_c.split("\n", 1)
            ln = ln.strip()
            if ln and BOOT_KEEP.search(ln):
                emit("[con] " + ln[:340])
            parse_console(ln, ev, which_boot, phase, time.time() - t0)

    # The log has to hold what a doc line citing it will claim: the graded
    # sentences, and one line per beat with the numbers the stack/cycle/rail rows
    # were graded from — with the beat's elapsed second, so a below-floor beat can
    # be placed next to the event that preceded it.
    log.write("\n# evidence the grade read\n")
    for i, l in enumerate(ev.hb):
        c, r = HB_CYCLE.search(l), HB_RAIL.search(l)
        if c and r:
            t = ev.hb_t[i]
            log.write(f"# hb: t+{t:6.1f}s " if t is not None else "# hb: ")
            log.write(f"pulses={r.group(1)} stk={c.group(1)} u2stk={c.group(2)} "
                      f"worst={c.group(3)} railstate={r.group(2)} rfires={r.group(3)} "
                      f"rmiss={r.group(4)} rmax={r.group(5)} "
                      f"rblind={r.group(6) if r.group(6) is not None else 'n/a'}\n")
    for tag, rows in (("console-cal", ev.calair_console), ("console-predive", ev.predive_console),
                      ("wire-calair", ev.calair_wire), ("stack-shout", ev.shouts),
                      ("hb-rail", [l for l in ev.hb if "rfires=" in l
                                   and not l.rstrip().endswith("rfires=0 rmiss=0 rmax=0")
                                   and not l.rstrip().endswith("rfires=0 rmiss=0 rmax=0 rblind=0")]),
                      ("surface", [f"record {s} id {i}" for s, i in ev.surface])):
        for r in rows:
            log.write(f"# {tag}: {r}\n")

    fails = print_grade(grade(ev), log)
    log.close()
    con.close()
    hs.close()
    return 1 if fails else 0


# ---------------------------------------------------------------------------
# Selftest: planted evidence, both directions, no ports opened
# ---------------------------------------------------------------------------
def _fixture():
    """A healthy open-loop bench, as the metered 2026-12-04 runs recorded it."""
    ev = Evidence()
    boot1 = [
        "ets Jul 29 2019 12:21:46",
        "rst:0x15 (USB_UART_CHIP_RESET),boot:0x8 (SPI_FAST_FLASH_BOOT)",
        "settings: 36 keys read from NVS",
        "cal air: loaded from flash  raw cell0=1562 cell1=1568 cell2=1580  "
        "air=0.210 bar  cells 007  (span still nominal: CAL O2 is per power-up)",
        "rail: sense path alive. 0 commanded drive window(s) witnessed, none "
        "failed (last peaked 0 mV; the pull-in line is 800 mV).",
    ] + [f"HB st=0 c0=1561 c1=1588 c2=1592 fresh=111 vote=0.210 sp=0.40 al=0x0000 "
         f"mode=0 pulses={i} stk=1908 u2stk=3900 worst=5 cfggen=1/1 railstate=0 "
         f"heap=143000 heapmin=140000 "
         f"heapbig=98000 expref=0 expab=0 rfires=0 rmiss=0 rmax=0 rblind=0" for i in range(12)]
    for ln in boot1:
        parse_console(ln, ev, "boot1", "A")
    for ln in ["cal air: REFUSED - cells still warming up (24 s left)"]:
        parse_console(ln, ev, "boot1", "B")
    for ln in ["CALAIR,3,1,0,0,0,0,0,24", "CALAIR,2,8,12,29,1562,1568,1580,0",
               "CALAIR,10,8,0,0,1562,1568,1580,0"]:
        parse_handset(ln, ev)
    for ln in ["cal air: sampling (1 Hz x 12, trend-band-limited)",
               "cal air: OK  raw cell0=1562 cell1=1568 cell2=1580  worst spread 29  (12 samples)",
               "cal air: saved to flash — the next boot starts calibrated"]:
        parse_console(ln, ev, "boot1", "C")
    boot2 = ["ets Jul 29 2019 12:21:46",
             "rst:0x1 (POWERON),boot:0x8 (SPI_FAST_FLASH_BOOT)",
             "cal air: loaded from flash  raw cell0=1562 cell1=1568 cell2=1580  "
             "air=0.210 bar  cells 007  (span still nominal: CAL O2 is per power-up)",
             "surface: 256 records, seq 39..294"]
    boot2 += [f"HB st=0 c0=1560 c1=1587 c2=1592 fresh=111 vote=0.211 al=0x0000 "
              f"pulses={i} stk=1908 u2stk=3900 worst=5 cfggen=1/1 railstate=0 "
              f"heap=141000 heapmin=139000 "
              f"heapbig=97000 expref=0 expab=0 rfires={i} rmiss=0 "
              f"rmax={925 if i else 0} rblind=0" for i in range(12)]
    for ln in boot2:
        parse_console(ln, ev, "boot2", "D")
    for ln in ["pre-dive fire: 3 pulse(s) delivered, 3 rail drive window(s) witnessed, "
               "0 short of the pull-in line, 0 never sampled",
               "surface: record 301 id 16",
               "pre-dive: FAIL step 5: injected oxygen did not raise every fitted "
               "cell: check the cell, the loop seal and the injection line"]:
        parse_console(ln, ev, "boot2", "E")
    for ln in ["PRE,0,0,0,0,0,0,0", "PRE,1,2,2,2,2,0,1", "PRE,2,2,2,2,2,0,3"]:
        parse_handset(ln, ev)
    parse_handset("CELLS,4,000,007,0", ev)
    ev.check_sent = True
    return ev


def _names(checks):
    return {name: ok for name, ok, _ in checks}


def selftest():
    fails = []

    def expect(name, cond, detail=""):
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + ("" if cond else f": {detail}"))
        if not cond:
            fails.append(name)

    healthy = grade(_fixture())
    h = _names(healthy)
    expect("a healthy open-loop bench passes every check", all(h.values()),
           str([n for n in h if not h[n]]))
    expect("and the healthy bench is what the leg claims: INJECT at step 5 fails",
           h["E field 7 (the appended INJECT step) is the FAIL"])
    expect("...with FIRE closing on its own arithmetic",
           h["E the fire tail closes: pulses == windows, 0 missed, 0 blind"])
    expect("...and the loaded raws equal the saved raws",
           h["D the loaded raws are the raws that were saved"])
    expect("...and the wire naming the loaded point (code 10 + counts) is a graded fact",
           h["D the wire names the boot-loaded point: code 10 with the boot's own counts "
              "(§1 P19 item 3, closed on metal)"])

    # --- planted faults: each must redden exactly its own claim ---------------
    ev = _fixture()
    ev.boot["boot1"] = [
        l.replace("cal air: loaded from flash  raw cell0=1562 cell1=1568 cell2=1580  "
                  "air=0.210 bar  cells 007  (span still nominal: CAL O2 is per power-up)",
                  "cal air: no point on flash  — factory slope until CAL AIR")
        for l in ev.boot["boot1"]] + ["[CELLS UNCALIBRATED: run CAL AIR]"]
    n = _names(grade(ev))
    expect("a fresh image's boot ('no point on flash' + the nag) satisfies the pairing",
           n["A boot 1 states its calibration state in words"]
           and n["A the uncalibrated nag matches that state (never both, never neither)"])

    ev = _fixture()
    ev.boot["boot1"] = [
        l.replace("cal air: loaded from flash  raw cell0=1562 cell1=1568 cell2=1580  "
                  "air=0.210 bar  cells 007  (span still nominal: CAL O2 is per power-up)",
                  "cal air: no point on flash  — factory slope until CAL AIR")
        for l in ev.boot["boot1"]]
    n = _names(grade(ev))
    expect("...and a boot with NO point that does not nag is caught (cells believed "
           "with nothing behind them)",
           not n["A the uncalibrated nag matches that state (never both, never neither)"])

    ev = _fixture()
    ev.boot["boot1"] = ev.boot["boot1"] + ["[CELLS UNCALIBRATED: run CAL AIR]"]
    n = _names(grade(ev))
    expect("a nag beside a loaded point is caught on boot 1 too",
           not n["A the uncalibrated nag matches that state (never both, never neither)"])

    ev = _fixture()
    ev.boot["boot1"] = [l for l in ev.boot["boot1"] if "cal air" not in l.lower()]
    n = _names(grade(ev))
    expect("a boot that never says which calibration state it is in is caught",
           not n["A boot 1 states its calibration state in words"])

    ev = _fixture()
    ev.calair_console = [l for l in ev.calair_console if "saved to flash" not in l]
    n = _names(grade(ev))
    expect("a calibration that never says it saved is caught",
           not n["C and it said the point went to flash"])

    ev = _fixture()
    ev.boot["boot2"] = [l.replace("cell2=1580", "cell2=9999") for l in ev.boot["boot2"]]
    n = _names(grade(ev))
    expect("a boot that loads DIFFERENT raws than were saved is caught",
           not n["D the loaded raws are the raws that were saved"])

    ev = _fixture()
    ev.boot["boot2"] = ev.boot["boot2"] + [NAG + ": run CAL AIR"]
    n = _names(grade(ev))
    expect("a nag that survives a loaded point is caught",
           not n["D and the uncalibrated nag is gone from a captured boot"])

    ev = _fixture()
    ev.boot["boot2"] = []
    n = _names(grade(ev))
    expect("an empty boot window never passes as 'the nag is gone'",
           not n["D and the uncalibrated nag is gone from a captured boot"]
           and not n["D boot 2 was captured (the banner arrived)"])

    ev = _fixture()
    ev.pre_final = None
    ev.pre_last = None
    parse_handset("PRE,2,2,2,2,2,0", ev)      # the 7-field pre-split answer
    n = _names(grade(ev))
    expect("a 7-field PRE, line reports NO step 5 rather than inventing one",
           not n["E the PRE, line carries the appended 8th field"]
           and not n["E field 7 (the appended INJECT step) is the FAIL"])
    expect("...and it is read as the passed bit, not as a step",
           ev.pre_final is not None and ev.pre_final[5] == 0 and ev.pre_final[6] is None)

    ev = _fixture()
    parse_handset("PRE,2,2,2,2,2,0,2", ev)    # INJECT somehow PASSed on an open loop
    n = _names(grade(ev))
    expect("an INJECT that passes on an open loop is refused",
           not n["E field 7 (the appended INJECT step) is the FAIL"])

    ev = _fixture()
    ev.hb = [l.replace("rmiss=0", "rmiss=1") for l in ev.hb]
    n = _names(grade(ev))
    expect("an HB beat that witnessed a missed drive reddens the rail-counters row",
           not n["E and the HB beat's own counters say the same: pulses delivered, "
                 "windows judged, 0 missed, peak over the pull-in line"])

    ev = _fixture()
    ev.hb = [l.replace(" rblind=0", "") for l in ev.hb]   # the field edited back out
    n = _names(grade(ev))
    expect("a fire tail with rblind= edited out is caught, not read as blind=0",
           not n["E every fire tail carries the appended rblind= field"])

    ev = _fixture()
    # index 16 = boot 2's beat at pulses=4 / rfires=4 (boot 1's 12 beats come first)
    ev.hb[16] = ev.hb[16].replace("rfires=4 rmiss=0 rmax=925 rblind=0",
                                  "rfires=9 rmiss=0 rmax=925 rblind=3")
    n = _names(grade(ev))
    expect("more witnessed windows than commanded pulses reddens the accounting row",
           not n["E and pulses >= rfires + rblind on every beat"])

    ev = _fixture()
    # a miss is a KIND of judged window (rail.h fireEnd), so rmiss above rfires
    # is two halves of one field disagreeing; the honest containment row owns it.
    ev.hb[16] = ev.hb[16].replace("rfires=4 rmiss=0 rmax=925 rblind=0",
                                  "rfires=3 rmiss=5 rmax=925 rblind=0")
    n = _names(grade(ev))
    expect("more misses than judged windows reddens the containment row",
           not n["E and misses stay inside the judged windows on every beat"])

    ev = _fixture()
    # the shape the double-count used to redden on real metal (2026-12-06,
    # relay-open battery): every pulse judged, all missed, none blind. Honest
    # arithmetic passes it; the additive identity failed it. Pinned so the
    # mistake cannot come back through this grader.
    ev.hb[16] = ev.hb[16].replace("rfires=4 rmiss=0 rmax=925 rblind=0",
                                  "rfires=4 rmiss=4 rmax=142 rblind=0")
    n = _names(grade(ev))
    expect("relay-open honesty (4 pulses, 4 judged, all missed) passes both rows",
           n["E and pulses >= rfires + rblind on every beat"]
           and n["E and misses stay inside the judged windows on every beat"])

    ev = _fixture()
    # the exact harness bug this leg found: HB's rail tail is the LAST field, so a
    # truncated capture has no witness left. An absent tail must never pass.
    ev.hb = [l.split(" cfggen=")[0] for l in ev.hb]
    n = _names(grade(ev))
    expect("a capture truncated before HB's rail tail is refused, not passed",
           not n["E and the HB beat's own counters say the same: pulses delivered, "
                 "windows judged, 0 missed, peak over the pull-in line"])

    ev = _fixture()
    ev.hb[7] = ev.hb[7].replace("worst=5", "worst=471")   # the metered bench shape
    n = _names(grade(ev))
    expect("a control cycle longer than the pulse the witness brackets is caught",
           not n["E no HB beat lets a control cycle outlive the 300 ms pulse the "
                 "fire witness brackets"])

    ev = _fixture()
    ev.hb[9] = ev.hb[9].replace("stk=1908", "stk=320")    # the 2026-12-04 floor
    n = _names(grade(ev))
    expect("a control-task stack floor under the shout line is caught",
           not n["E and the tightest task's free-stack floor stays at or above the "
                 "512 B shout line (HB stk= is the worst of all six tasks)"])

    ev = _fixture()
    parse_console("** stack low: 320 bytes free in 'control'", ev, "boot2", "E")
    n = _names(grade(ev))
    expect("the firmware's own stack shout arriving is caught, not filtered away",
           not n["E and the firmware's own `** stack low:` shout never arrives"])

    ev = _fixture()
    ev.predive_console = [l.replace("3 pulse(s) delivered, 3 rail drive",
                                    "3 pulse(s) delivered, 2 rail drive")
                          for l in ev.predive_console]
    n = _names(grade(ev))
    expect("a pulse the rail never witnessed reddens the FIRE tail",
           not n["E the fire tail closes: pulses == windows, 0 missed, 0 blind"])

    ev = _fixture()
    ev.predive_console = [l for l in ev.predive_console if "FAIL step" not in l]
    n = _names(grade(ev))
    expect("a FAIL that never names its step is caught",
           not n["E the console FAIL names step 5 and the gas reason"])

    ev = _fixture()
    ev.calair_wire = [l for l in ev.calair_wire if not l.startswith("CALAIR,3")]
    n = _names(grade(ev))
    expect("a warm-up refusal that never reached the wire is caught",
           not n["B the gate refusal reached the wire with seconds left"])

    ev = _fixture()
    ev.calair_wire = [l.replace("CALAIR,10,8,0,0,1562,1568,1580,0",
                                "CALAIR,0,0,0,0,0,0,0,0")
                      for l in ev.calair_wire]
    n = _names(grade(ev))
    expect("a wire that cannot see the boot-loaded point is caught",
           not n["D the wire names the boot-loaded point: code 10 with the boot's own counts "
                 "(§1 P19 item 3, closed on metal)"])

    ev = _fixture()
    ev.calair_wire = [l.replace("CALAIR,10,8,0,0,1562,1568,1580,0",
                                "CALAIR,10,8,0,0,0,0,0,0")
                      for l in ev.calair_wire]
    n = _names(grade(ev))
    expect("a code-10 answer that hides the counts behind zeros is caught",
           not n["D the wire names the boot-loaded point: code 10 with the boot's own counts "
                 "(§1 P19 item 3, closed on metal)"])

    # parser shape guards: a malformed line must not raise
    ev = Evidence()
    for junk in ["", "PRE,,2,2,2,2,0", "PRE,2,2,2,2,2,0,3,9", "CALAIR,2", "CELLS,x,0,0,0"]:
        parse_handset(junk, ev)
    expect("malformed PRE,/CALAIR, lines are ignored, not raised on", True)
    expect("...and none of them invents an answer", ev.pre_final is None)

    print(f"\n{len(fails)} failure(s)")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", nargs="?", help="where to write the leg's log")
    ap.add_argument("--selftest", action="store_true",
                    help="grade planted console/wire lines through the real parser "
                         "and the real grade(); opens no port")
    ap.add_argument("--con", default="/dev/ttyUSB0",
                    help="controller console (watch + EN). Name it with tools/port_id.py")
    ap.add_argument("--hs", default="/dev/ttyACM1",
                    help="handset bridge port (commands). Name it with tools/port_id.py")
    args = ap.parse_args()

    if args.selftest:
        sys.exit(selftest())
    if not args.log:
        print("a log path is required (or --selftest)", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(run_live(args))
    except OSError as e:
        print(f"setup error: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
