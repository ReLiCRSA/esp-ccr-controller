#!/usr/bin/env python3
"""Metal leg: `CAL AIR CLEAR` really discards — flash AND RAM, and says so on the wire.

Opened with docs/REVIEW.md §1 P19 item 2 (2026-12-04): the board could store an air
point and overwrite it, but nothing on the wire could THROW ONE AWAY. The remedy is
a wire verb (`CAL AIR CLEAR`, action bit `1 << 15`, verdict codes 8/9) and it is only
worth believing on metal, because the two failure modes this leg exists to rule out
are both invisible to the host suites:

  * a discard that clears the RAM overlay and leaves the flash record — the board
    looks uncalibrated for the rest of the dive and is calibrated again after a
    power cycle. That is the dangerous one, and only a boot AFTER the discard can
    see it;
  * a discard that erases something, anything, and reports success — which is why
    every 'gone' claim here is a NUMBER match: the raws the boot loaded are the
    raws the discard names, and the boot after the discard must say there is no
    record at all.

Phase C grades the near-miss (`CAL AIR CLEA`): a truncated discard must be refused
at the grammar, not quietly run as the 12 s sampling window it looks like. Phase B
grades the other half of P19 (item 3): a boot that LOADED a point now answers
`GET CALAIR` with code 10 and that record's raw counts, so the console's boot line
and the wire can be checked against each other. Phase H restores the bench's point
and proves the restore survived a third cold boot — the leg ends non-destructive.

Ports come from tools/port_id.py first — the two identical CP2102s swap under the
USB stack. Defaults are the current bench: /dev/ttyUSB0 is the controller's console
(watch + the EN pulse through RTS), /dev/ttyACM1 the handset bridge (commands).
NEVER run this while tools/soak_logger.py holds the console port.

Usage:
  ~/.platformio/penv/bin/python tools/bench_cairclear.py logs/cairclear_20261204.log
  ~/.platformio/penv/bin/python tools/bench_cairclear.py --selftest

Exit code is the verdict: 0 all checks passed, 1 a check failed, 2 a setup error.
The selftest plants evidence through the same parsers and the same grade() the
live leg uses — a weakened check has to redden on its planted fault, and the clean
fixture has to pass every row.
"""
import argparse
import re
import sys
import time

# ---------------------------------------------------------------------------
# The wire shapes and the console sentences this leg grades. Module constants
# because the selftest plants them and the live run parses the same ones.
# ---------------------------------------------------------------------------
CAL = re.compile(r"^CALAIR,(\d+),(\d+),(\d+),([^,]*),([^,]*),([^,]*),([^,]*),(\d+)$")
EV_CAL = re.compile(r"^E,(\d+),7,(\d+)")
HB = re.compile(r"stk=(\d+).*?worst=(\d+)")
SHOUT = re.compile(r"stack low", re.I)

CAL_LOADED = "cal air: loaded from flash"
CAL_NONE = "no point on flash"
NAG = "CELLS UNCALIBRATED"
LOADED_RAW = re.compile(r"loaded from flash\s+raw cell0=(\d+) cell1=(\d+) cell2=(\d+)")
DISCARDED_RAW = re.compile(r"stored point DISCARDED:.*?raw cell0=(\d+) cell1=(\d+) cell2=(\d+)",
                           re.S)
NOPOINT_DISCARD = "no point was on flash to discard"
DISCARD_FAILED = "DISCARD FAILED"
CAL_OK_RAW = re.compile(r"cal air: OK\s+raw cell0=(\d+) cell1=(\d+) cell2=(\d+)")
SAVED = "saved to flash"
SAMPLING = "cal air: sampling"
SAMPLE_CANCELLED = "sampling window CANCELLED"

BOOT_KEEP = re.compile(r"cal air|CELLS UNCAL|control:|settings:|surface:|pre-dive|rail|"
                       r"warmup|AUTO|FAIL|refus|Guru|abort|reset reason|ets |stack low",
                       re.I)

STACK_FLOOR = 512   # stackwatch::kWarnFreeBytes, the same line hw_accept grades

CODE_NONE, CODE_WARMUP, CODE_OK, CODE_STORED, CODE_CLEARED = 0, 3, 2, 10, 8


class Evidence:
    """Everything the leg collects. The parsers fill it; grade() reads it."""

    def __init__(self):
        self.boot = {"boot1": [], "boot2": [], "boot3": []}
        self.wire = []          # every CALAIR, line the handset was answered
        self.ev_cal = []        # every E,<t>,7,<code> row seen
        self.cons = []          # cal-air console sentences
        self.receipts = []      # OK / ERR lines the handset got
        self.hb_stk = []        # every stk= read off a beat, in order
        self.hb_worst = []
        self.shouts = []        # stack-low shouts
        self.phase_mark = {}    # phase -> the console lines collected in it


def parse_console(ln, ev, which_boot, phase=""):
    """One console line. Boot banners are bucketed per boot; HB beats feed the
    stack scan; every cal-air sentence is kept whatever phase it arrived in."""
    if not ln:
        return
    if which_boot and len(ev.boot[which_boot]) < 400:
        ev.boot[which_boot].append(ln)
    low = ln.lower()
    if "cal air" in low or "CELLS UNCAL" in ln or SAMPLE_CANCELLED.lower() in low:
        ev.cons.append(ln)
    if SHOUT.search(ln):
        ev.shouts.append(ln)
    if m := HB.search(ln):
        ev.hb_stk.append(int(m.group(1)))
        ev.hb_worst.append(int(m.group(2)))
    ev.phase_mark.setdefault(phase, []).append(ln)


def parse_handset(ln, ev):
    """One handset line: a CALAIR answer, an E-row, or a command receipt."""
    if not ln:
        return False
    if m := CAL.match(ln):
        ev.wire.append(ln)
        return False
    if m := EV_CAL.match(ln):
        ev.ev_cal.append(ln)
        return False
    if ln.startswith(("OK", "ERR")):
        ev.receipts.append(ln)
        return True
    return False


def code_of(line):
    return int(line.split(",")[1]) if line.startswith("CALAIR,") else None


def raws_of(line):
    f = line.split(",")
    if len(f) != 9:
        return None
    return f[5], f[6], f[7]


# ---------------------------------------------------------------------------
# The grade: every claim this leg makes, with the evidence beside it
# ---------------------------------------------------------------------------
def grade(ev):
    b1 = "\n".join(ev.boot["boot1"])
    b2 = "\n".join(ev.boot["boot2"])
    b3 = "\n".join(ev.boot["boot3"])
    cons = "\n".join(ev.cons)
    receipts = "\n".join(ev.receipts)
    checks = []

    def g(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    # --- A: the boot states its calibration state, in words ------------------
    g("A boot 1 was captured (the banner arrived)", len(ev.boot["boot1"]) > 10,
      f"{len(ev.boot['boot1'])} lines — an empty boot window makes every 'gone' "
      "check below vacuous")
    b1_state = (CAL_LOADED if CAL_LOADED in b1 else CAL_NONE if CAL_NONE in b1 else None)
    g("A boot 1 states its calibration state in words", b1_state is not None,
      next((l for l in ev.boot["boot1"] if "cal air" in l.lower()),
           "no `cal air:` line in the boot banner"))
    g("A the uncalibrated nag matches that state (never both, never neither)",
      b1_state is not None and ((NAG in b1) == (b1_state == CAL_NONE)),
      f"state={b1_state}, nag={'yes' if NAG in b1 else 'no'}")
    loaded = LOADED_RAW.search(b1)
    g("A boot 1 names the raws it loaded as numbers", loaded is not None,
      f"loaded raws: {loaded.groups() if loaded else 'none in the banner'}")

    # --- B: the point a boot loaded is now visible on the wire (item 3) ------
    stored = [l for l in ev.wire if code_of(l) == CODE_STORED]
    g("B a point-loaded boot answers GET CALAIR with code 10 (P19 item 3 closed)",
      bool(stored) and b1_state == CAL_LOADED,
      f"CALAIR answers: {ev.wire[:3]}")
    g("B and code 10 carries the boot's own raw counts (wire vs console, numbers)",
      bool(stored) and loaded is not None
      and raws_of(stored[0]) == loaded.groups(),
      f"wire {raws_of(stored[0]) if stored else None} vs boot "
      f"{loaded.groups() if loaded else None}")
    g("B and no E, row was pushed for that state (a state is not a verdict)",
      not any(int(l.split(",")[3]) == CODE_STORED for l in ev.ev_cal),
      f"E-rows seen: {ev.ev_cal}")

    # --- C: the near-miss is refused at the grammar --------------------------
    g("C a truncated discard (`CAL AIR CLEA`) is refused at the grammar",
      "ERR CAL AIR takes CLEAR" in receipts,
      f"receipts: {ev.receipts[:6]}")
    near_window = ev.phase_mark.get("C", []) + ev.phase_mark.get("C2", [])
    # The window must be WATCHED: an empty window would wave the claim through
    # without seeing anything, which is the vacuous pass this leg lost twice on
    # other claims. HB beats land every ~5 s on this bench, and phase C is held
    # 12 s — as long as a sampling run's first seconds — so 2 lines is the floor.
    g("C and the refusal started no sampling run (the 12 s window is not free)",
      len(near_window) >= 2 and not any(SAMPLING in l for l in near_window),
      f"{len(near_window)} console lines watched during the near-miss; sampling "
      f"lines: {[l for l in near_window if SAMPLING in l] or 'none'}")
    still = [l for l in ev.wire if code_of(l) == CODE_STORED]
    g("C and the point survived the near-miss (still code 10 after the refusal)",
      len(still) >= 2, f"code-10 answers: {still}")

    # --- D: the discard itself -----------------------------------------------
    g("D the discard is a receipt on the handset (`OK CAL AIR CLEAR`)",
      "OK CAL AIR CLEAR" in receipts, f"receipts: {ev.receipts[:6]}")
    gone = DISCARDED_RAW.search(cons)
    g("D the console names the discarded raws, and they ARE the raws the boot loaded",
      gone and loaded and gone.groups() == loaded.groups(),
      f"discarded {gone.groups() if gone else None} vs loaded "
      f"{loaded.groups() if loaded else None}")
    cleared = [l for l in ev.wire if code_of(l) == CODE_CLEARED]
    g("D the verdict reaches the wire as code 8 with every payload number zeroed",
      any(re.match(r"^CALAIR,8,\d+,0,0,0,0,0,0$", l) for l in cleared),
      f"CALAIR code-8 answers: {cleared}")
    g("D and an E, row carries the same verdict code 8 (the durable record)",
      any(int(l.split(",")[3]) == CODE_CLEARED for l in ev.ev_cal),
      f"E-rows seen: {ev.ev_cal}")
    g("D and the board never reported the erase as a failure",
      DISCARD_FAILED not in cons,
      next((l for l in ev.cons if DISCARD_FAILED in l), "no failure line"))

    # --- E: a second discard is a no-op that still answers truthfully --------
    g("E a second discard says there was no point to discard (idempotent path)",
      NOPOINT_DISCARD in cons,
      next((l for l in ev.cons if NOPOINT_DISCARD in l), "no idempotent line"))
    g("E and the wire still answers code 8 for the no-op (never a stranger code)",
      len(cleared) >= 2, f"code-8 answers: {cleared}")

    # --- F: the flash record, not just the RAM overlay, is gone --------------
    g("F boot 2 was captured (the reboot after the discard)", len(ev.boot["boot2"]) > 10,
      f"{len(ev.boot['boot2'])} lines — this is the ONLY window that can see a flash "
      "record left behind")
    g("F the reboot says there is NO point on flash (flash erased, not just RAM)",
      CAL_NONE in b2 and CAL_LOADED not in b2,
      next((l for l in ev.boot["boot2"] if "cal air" in l.lower()),
           "no cal air line in boot 2"))
    g("F and the uncalibrated nag is back on a captured boot",
      NAG in b2 and len(ev.boot["boot2"]) > 10,
      next((l for l in ev.boot["boot2"] if NAG in l), "boot 2 not captured"))
    empty = [l for l in ev.wire if code_of(l) == CODE_NONE]
    g("F and after an empty-flash boot the wire answers code 0 again",
      bool(empty), f"CALAIR answers after boot 2: {ev.wire[-4:]}")

    # --- G: the new flash erase costs the control task no stack --------------
    g("G no stack-low shout anywhere in the leg (the erase runs on the control task)",
      not ev.shouts, str(ev.shouts[:3]))
    g("G and every beat's stk= stays at or above the warning floor",
      bool(ev.hb_stk) and min(ev.hb_stk) >= STACK_FLOOR,
      f"{len(ev.hb_stk)} beats, min stk={min(ev.hb_stk) if ev.hb_stk else 'n/a'}")

    # --- H: the bench's point comes back, and survives a cold boot -----------
    saved = CAL_OK_RAW.search(cons)
    g("H the restore CAL AIR completed on the console", saved is not None,
      next((l for l in ev.cons if "cal air: OK" in l), "no `cal air: OK` line"))
    g("H and it said the point went to flash", SAVED in cons,
      next((l for l in ev.cons if SAVED in l),
           "no save line: the point may be in RAM only and the next boot will lose it"))
    ok2 = [l for l in ev.wire if code_of(l) == CODE_OK]
    g("H the restore's wire verdict is code 2 carrying the new raws",
      any(raws_of(l) == saved.groups() for l in ok2) if saved else False,
      f"code-2 answers: {ok2}")
    g("H boot 3 was captured (the reboot after the restore)", len(ev.boot["boot3"]) > 10,
      f"{len(ev.boot['boot3'])} lines")
    back = LOADED_RAW.search(b3)
    g("H boot 3 loads the restored point, with the SAME raws the save printed",
      back and saved and back.groups() == saved.groups(),
      f"boot 3 loaded {back.groups() if back else None} vs saved "
      f"{saved.groups() if saved else None}")
    g("H and the uncalibrated nag is gone from boot 3 (the bench ends calibrated)",
      NAG not in b3 and len(ev.boot["boot3"]) > 10,
      next((l for l in ev.boot["boot3"] if NAG in l), "boot 3 not captured"))
    return checks


def print_grade(checks, log):
    fails = 0
    log.write("\n# grade\n")
    for name, ok, detail in checks:
        line = f"[{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok or not detail
                                                        else f" — {detail}")
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()
        if not ok:
            fails += 1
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

    log = open(args.log, "w")

    def emit(s):
        line = (time.strftime("%H:%M:%S") + ".%03d" % (int(time.time() * 1000) % 1000)
                + f" t+{time.time() - t0:5.1f}s] {s}")
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()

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
    log.write(f"# bench_cairclear console={args.con} handset={args.hs} "
              f"start={time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    def cold_boot(next_boot, why):
        nonlocal which_boot, phase, phase_t
        emit(f"--- pulsing EN through RTS ({why})")
        con.rts = True
        time.sleep(0.1)
        con.rts = False
        # NO reset_input_buffer(): the boot banner IS the evidence.
        which_boot = next_boot

    buf_c = buf_h = ""

    def drain_console(boot, ph):
        nonlocal buf_c
        if con.in_waiting:
            buf_c += con.read(con.in_waiting).decode("utf-8", "replace")
        while "\n" in buf_c:
            ln, buf_c = buf_c.split("\n", 1)
            ln = ln.strip()
            if ln and BOOT_KEEP.search(ln) and not ln.startswith("HB st="):
                # 300 chars: the boot sentences this leg grades are short, and HB
                # beats are collected by the parser, not echoed.
                emit("[con] " + ln[:300])
            parse_console(ln, ev, boot, ph)

    def drain_handset():
        nonlocal buf_h
        if hs.in_waiting:
            buf_h += hs.read(hs.in_waiting).decode("utf-8", "replace")
        while "\n" in buf_h:
            ln, buf_h = buf_h.split("\n", 1)
            ln = ln.strip()
            if parse_handset(ln, ev) or ln.startswith(("CALAIR,", "E,")):
                emit("[hs] " + ln[:140])

    def since():
        return time.time() - phase_t

    END = time.time() + 420
    while time.time() < END:
        drain_console(which_boot, phase)
        drain_handset()

        if phase == "A" and (time.time() - t0) >= 9.0:
            b1 = "\n".join(ev.boot["boot1"])
            if CAL_LOADED in b1:
                phase, phase_t = "B", time.time()
                emit("--- B: GET CALAIR on a point-loaded boot (expect code 10)")
                ask("GET CALAIR")
            else:
                # Every claim below starts from a boot that LOADED a point, so a
                # bench with no point makes one first and restarts the leg.
                phase, phase_t = "P1", time.time()
                emit("--- P1: boot 1 has no point; waiting out the warm-up gate to "
                     "make one, then the leg restarts from a cold boot")
        elif phase == "P1" and since() >= 34.0:
            ask("CAL AIR")
            phase, phase_t = "P2", time.time()
        elif phase == "P2" and since() >= 25.0:
            emit("--- P2: restarting the leg from a cold boot that loads the point")
            ev.boot["boot1"] = []
            ev.cons, ev.wire, ev.ev_cal, ev.receipts = [], [], [], []
            cold_boot("boot1", "after making a point")
            phase, phase_t = "A", time.time()
        elif phase == "B" and since() >= 3.0:
            phase, phase_t = "C", time.time()
            emit("--- C: the near-miss `CAL AIR CLEA`, then GET CALAIR")
            ask("CAL AIR CLEA")
        elif phase == "C" and since() >= 12.0:
            # 12 s, not 3: as long as the sampling window a refused near-miss must
            # NOT have started, so a window that did start cannot hide its line.
            ask("GET CALAIR")
            phase, phase_t = "C2", time.time()
        elif phase == "C2" and since() >= 3.0:
            phase, phase_t = "D", time.time()
            emit("--- D: CAL AIR CLEAR (the destructive verb)")
            ask("CAL AIR CLEAR")
        elif phase == "D" and since() >= 4.0:
            emit("--- D: GET CALAIR after the discard (expect code 8, payload zeroed)")
            ask("GET CALAIR")
            phase, phase_t = "D2", time.time()
        elif phase == "D2" and since() >= 3.0:
            phase, phase_t = "E", time.time()
            emit("--- E: CAL AIR CLEAR again (the idempotent path)")
            ask("CAL AIR CLEAR")
        elif phase == "E" and since() >= 3.0:
            ask("GET CALAIR")
            phase, phase_t = "E2", time.time()
        elif phase == "E2" and since() >= 3.0:
            phase, phase_t = "F", time.time()
            cold_boot("boot2", "after the discard: this boot sees the flash record")
        elif phase == "F" and since() >= 12.0:
            emit("--- F: GET CALAIR on the post-discard boot (expect code 0)")
            ask("GET CALAIR")
            phase, phase_t = "F2", time.time()
        elif phase == "F2" and since() >= 24.0:
            phase, phase_t = "H", time.time()
            emit("--- H: CAL AIR to restore the bench's point (gate elapsed)")
            ask("CAL AIR")
        elif phase == "H" and since() >= 24.0:
            emit("--- H: GET CALAIR after the restore (expect code 2 with the raws)")
            ask("GET CALAIR")
            phase, phase_t = "H2", time.time()
        elif phase == "H2" and since() >= 3.0:
            phase, phase_t = "I", time.time()
            cold_boot("boot3", "after the restore: the point must come back off flash")
        elif phase == "I" and since() >= 12.0:
            emit("--- I: GET CALAIR on the restored boot")
            ask("GET CALAIR")
            phase, phase_t = "I2", time.time()
        elif phase == "I2" and since() >= 4.0:
            break

    emit("--- collecting the last console lines")
    end = time.time() + 8
    while time.time() < end:
        drain_console(None, "end")
        drain_handset()

    # The log has to hold what a doc line citing it will claim: the graded
    # sentences, plus one line per beat with the stack numbers G was graded from.
    log.write("\n# evidence the grade read\n")
    if ev.hb_stk:
        log.write(f"# beats={len(ev.hb_stk)} min_stk={min(ev.hb_stk)} "
                  f"max_worst={max(ev.hb_worst) if ev.hb_worst else 'n/a'}\n")
    for tag, rows in (("console-calair", ev.cons), ("wire-calair", ev.wire),
                      ("wire-erows", ev.ev_cal), ("receipts", ev.receipts),
                      ("stack-shout", ev.shouts)):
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
    """A healthy leg, in the shapes the firmware prints."""
    ev = Evidence()
    boot1 = [
        "ets Jul 29 2019 12:21:46",
        "rst:0x15 (USB_UART_CHIP_RESET),boot:0x8 (SPI_FAST_FLASH_BOOT)",
        "settings: 36 keys read from NVS",
        "cal air: loaded from flash  raw cell0=1560 cell1=1561 cell2=1557  "
        "air=0.210 bar  cells 007  (span still nominal: CAL O2 is per power-up)",
        "control: SP=0.30/0.50/0.70/0.90 cells=111 wall=0.85 cutoff=0.40 duty=15% "
        "pulse=300ms warmup=30s",
        "rail: sense path alive.",
    ] + [f"HB st=0 c0=1560 c1=1588 c2=1592 fresh=111 vote=0.210 sp=0.40 al=0x0000 "
         f"mode=0 pulses={i} stk={2084 - 40 * i} u2stk=3900 worst={5 + i} cfggen=1/1 "
         f"railstate=0 heap=143000 heapmin=140000 heapbig=98000 expref=0 expab=0 "
         f"rfires=0 rmiss=0 rmax=0 rblind=0" for i in range(14)]
    for ln in boot1:
        parse_console(ln, ev, "boot1", "A")
    for ln in ["CALAIR,10,7,0,0,1560,1561,1557,0"]:
        parse_handset(ln, ev)

    for ln in ["ERR CAL AIR takes CLEAR"]:
        parse_handset(ln, ev)
    for ln in ["CALAIR,10,11,0,0,1560,1561,1557,0"]:
        parse_handset(ln, ev)
    # The console the leg watches DURING the near-miss: HB beats flow the whole
    # time, so an empty window here is a lost capture, not a clean refusal.
    for ln in [f"HB st=0 c0=1560 c1=1588 c2=1592 fresh=111 vote=0.210 al=0x0000 "
               f"mode=0 pulses=0 stk=2080 u2stk=3900 worst=7 cfggen=1/1 railstate=0 "
               f"heap=143000 heapmin=140000 heapbig=98000 expref=0 expab=0 rfires=0 "
               f"rmiss=0 rmax=0 rblind=0" for _ in range(4)]:
        parse_console(ln, ev, None, "C")

    for ln in ["OK CAL AIR CLEAR"]:
        parse_handset(ln, ev)
    for ln in ["cal air: stored point DISCARDED: flash record erased, "
               "read-back-verified  — factory slope until CAL AIR  raw cell0=1560 "
               "cell1=1561 cell2=1557  cells 007  (RAM overlay reset with it)"]:
        parse_console(ln, ev, None, "D")
    for ln in ["E,41,7,8", "CALAIR,8,41,0,0,0,0,0,0"]:
        parse_handset(ln, ev)

    for ln in ["OK CAL AIR CLEAR"]:
        parse_handset(ln, ev)
    for ln in ["cal air: no point was on flash to discard  — factory slope until "
               "CAL AIR  (no stored raws to name)  cells 007  (nothing in RAM to "
               "reset either)"]:
        parse_console(ln, ev, None, "E")
    for ln in ["CALAIR,8,52,0,0,0,0,0,0"]:
        parse_handset(ln, ev)

    boot2 = ["ets Jul 29 2019 12:21:46",
             "rst:0x1 (POWERON),boot:0x8 (SPI_FAST_FLASH_BOOT)",
             "settings: 36 keys read from NVS",
             "cal air: no point on flash (cells 000, worst 0 counts, floor 1152, "
             "mask 007)",
             "control: SP=0.30/0.50/0.70/0.90 cells=111 wall=0.85 cutoff=0.40 "
             "duty=15% pulse=300ms warmup=30s  [CELLS UNCALIBRATED: run CAL AIR]",
             "surface: 256 records, seq 39..294"]
    boot2 += [f"HB st=0 c0=1560 c1=1587 c2=1592 fresh=111 vote=0.210 al=0x0000 "
              f"pulses={i} stk={1900 - 30 * i} u2stk=3900 worst={9 + i} cfggen=1/1 "
              f"railstate=0 heap=141000 heapmin=139000 heapbig=97000 expref=0 expab=0 "
              f"rfires=0 rmiss=0 rmax=0 rblind=0" for i in range(14)]
    for ln in boot2:
        parse_console(ln, ev, "boot2", "F")
    for ln in ["CALAIR,0,0,0,0,0,0,0,0"]:
        parse_handset(ln, ev)

    for ln in ["cal air: sampling (1 Hz x 12, trend-band-limited)",
               "cal air: OK  raw cell0=1563 cell1=1569 cell2=1558  worst spread 31  "
               "(12 samples)",
               "cal air: saved to flash — the next boot starts calibrated"]:
        parse_console(ln, ev, None, "H")
    for ln in ["CALAIR,2,83,12,31,1563,1569,1558,0"]:
        parse_handset(ln, ev)

    boot3 = ["ets Jul 29 2019 12:21:46",
             "rst:0x1 (POWERON),boot:0x8 (SPI_FAST_FLASH_BOOT)",
             "settings: 36 keys read from NVS",
             "cal air: loaded from flash  raw cell0=1563 cell1=1569 cell2=1558  "
             "air=0.210 bar  cells 007  (span still nominal)",
             "control: SP=0.30/0.50/0.70/0.90 cells=111 wall=0.85 cutoff=0.40 "
             "duty=15% pulse=300ms warmup=30s"]
    boot3 += [f"HB st=0 c0=1561 c1=1588 c2=1592 fresh=111 vote=0.211 al=0x0000 "
              f"pulses={i} stk=1908 u2stk=3900 worst=6 cfggen=1/1 railstate=0 "
              f"heap=142000 heapmin=140000 heapbig=98000 expref=0 expab=0 rfires=0 "
              f"rmiss=0 rmax=0 rblind=0" for i in range(14)]
    for ln in boot3:
        parse_console(ln, ev, "boot3", "I")
    for ln in ["CALAIR,10,6,0,0,1563,1569,1558,0"]:
        parse_handset(ln, ev)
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
    expect("a healthy leg passes every check", all(h.values()),
           str([n for n in h if not h[n]]))
    expect("...and the leg is what it claims: the post-discard boot says no point",
           h["F the reboot says there is NO point on flash (flash erased, not just RAM)"])
    expect("...and the boot-loaded raws equal the discarded raws",
           h["D the console names the discarded raws, and they ARE the raws the boot loaded"])

    # --- planted faults: each must redden exactly its own claim --------------
    def plant(mutate, name, target):
        ev = _fixture()
        mutate(ev)
        got = _names(grade(ev))
        red = [k for k, v in got.items() if not v]
        hit = any(k == target or k.startswith(target) for k in red)
        expect(f"planted {name} reddens its own claim", hit,
               f"red rows: {red}")

    def no_boot2(ev):
        ev.boot["boot2"] = []
    plant(no_boot2, "a lost boot-2 window (the vacuous-pass trap)", "F boot 2 was captured")

    def loaded_at_boot2(ev):
        # the dangerous half: RAM reset, flash record still there
        ev.boot["boot2"] = [l.replace(CAL_NONE, CAL_LOADED + "  raw cell0=1560 "
                                      "cell1=1561 cell2=1557") for l in ev.boot["boot2"]]
    plant(loaded_at_boot2, "flash record left behind (the board lies after a power cycle)",
          "F the reboot says there is NO point on flash")

    def nag_gone_at_boot2(ev):
        ev.boot["boot2"] = [l.replace("  [CELLS UNCALIBRATED: run CAL AIR]", "")
                            for l in ev.boot["boot2"]]
    plant(nag_gone_at_boot2, "a silent uncalibrated boot",
          "F and the uncalibrated nag is back")

    def code0_at_boot1(ev):
        ev.wire = [l.replace("CALAIR,10,", "CALAIR,0,") for l in ev.wire]
    plant(code0_at_boot1, "a point-loaded boot invisible on the wire (item 3 backslid)",
          "B a point-loaded boot answers GET CALAIR with code 10")

    def wrong_raws(ev):
        ev.wire = [l.replace("1560,1561,1557", "0,0,0") for l in ev.wire
                   if ",10," in l]
    plant(wrong_raws, "code 10 that carries no raws",
          "B and code 10 carries the boot's own raw counts")

    def push_state_row(ev):
        ev.ev_cal.append("E,7,7,10")
    plant(push_state_row, "the stored state pushed as an unsolicited E, row",
          "B and no E, row was pushed for that state")

    def nearmiss_accepted(ev):
        ev.receipts = [l for l in ev.receipts if not l.startswith("ERR CAL AIR takes")]
        parse_console(SAMPLING + " (1 Hz x 12, trend-band-limited)", ev, None, "C")
    plant(nearmiss_accepted, "a truncated discard accepted and a window started",
          "C a truncated discard")

    def lost_c_window(ev):
        ev.phase_mark["C"] = []
        ev.phase_mark["C2"] = []
    plant(lost_c_window, "a near-miss window with nothing watched (the vacuous-refusal trap)",
          "C and the refusal started no sampling run")

    def stranger_code(ev):
        ev.wire = [l.replace("CALAIR,8,", "CALAIR,2,") for l in ev.wire]
    plant(stranger_code, "the discard verdict not code 8",
          "D the verdict reaches the wire as code 8")

    def no_erow(ev):
        ev.ev_cal = [l for l in ev.ev_cal if not l.endswith(",8")]
    plant(no_erow, "no durable E, row for the discard",
          "D and an E, row carries the same verdict code 8")

    def raws_moved(ev):
        ev.cons = [l.replace("raw cell0=1560 cell1=1561 cell2=1557",
                             "raw cell0=0 cell1=0 cell2=0")
                   for l in ev.cons if "DISCARDED" in l]
    plant(raws_moved, "a discard that names different numbers than the boot loaded",
          "D the console names the discarded raws")

    def no_idempotent(ev):
        ev.cons = [l for l in ev.cons if NOPOINT_DISCARD not in l]
    plant(no_idempotent, "a second discard that says nothing about the state",
          "E a second discard says there was no point to discard")

    def stack_shout(ev):
        ev.shouts.append("Guru Meditation: stack low in control")
        ev.hb_stk = [300 if v < 600 else v for v in ev.hb_stk]
    plant(stack_shout, "the new flash erase costing the control task its stack",
          "G no stack-low shout")

    def low_stk(ev):
        # A beat under the floor with no shout: the erase ran deep and nothing
        # shouted. Only the beat scan can see that, so it needs its own plant.
        ev.hb_stk[-1] = 300
    plant(low_stk, "a control beat under the stack warning floor",
          "G and every beat's stk=")

    def boot2_contradiction(ev):
        # The dangerous shape: a boot that says BOTH. A check that only looks for
        # the 'no point' sentence waves it through.
        ev.boot["boot2"].append("cal air: loaded from flash  raw cell0=1560 "
                                "cell1=1561 cell2=1557  air=0.210 bar  cells 007")
    plant(boot2_contradiction, "a post-discard boot that still loads a point (the "
          "'no point' sentence alone is not the proof)",
          "F the reboot says there is NO point on flash")

    def cleared_payload_stands(ev):
        # BOTH code-8 answers: the strict check demands the payload is zeroed, and
        # a `startswith("CALAIR,8,")` grader would accept numbers still standing.
        ev.wire = [re.sub(r"^CALAIR,8,(\d+),.*$", r"CALAIR,8,\1,12,31,1560,1561,1557,0", l)
                   for l in ev.wire]
    plant(cleared_payload_stands, "code 8 with the discarded numbers still beside it",
          "D the verdict reaches the wire as code 8")

    def not_saved(ev):
        ev.cons = [l for l in ev.cons if SAVED not in l]
    plant(not_saved, "a restore that never reached flash",
          "H and it said the point went to flash")

    def boot3_no_point(ev):
        ev.boot["boot3"] = [l.replace(CAL_LOADED + "  raw cell0=1563 cell1=1569 "
                                      "cell2=1558", CAL_NONE)
                            for l in ev.boot["boot3"]]
    plant(boot3_no_point, "a restored point that does not survive a cold boot",
          "H boot 3 loads the restored point")

    print(f"--- selftest: {len(fails)} failure(s) ---")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description="CAL AIR CLEAR metal leg (docs/REVIEW.md "
                                             "P19 item 2/3)")
    ap.add_argument("log", nargs="?", help="path to write the leg's log")
    ap.add_argument("--con", default="/dev/ttyUSB0")
    ap.add_argument("--hs", default="/dev/ttyACM1")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if not a.log:
        print("a log path is required (or --selftest)", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(run_live(a))
    except OSError as e:   # pyserial's SerialException is an OSError: setup, not verdict
        print(f"setup error: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
