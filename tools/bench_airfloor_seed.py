#!/usr/bin/env python3
"""Metal leg: a sub-floor air point on flash is REJECTED by the load path, in words.

Opened with docs/REVIEW.md §1 P19 (2026-12-10): `loadStoredAirCal()` can refuse a
stored air point four ways (FORMAT / MASK / FLOOR / RANGE) and this bench had never
seen one of them on metal. The FLOOR half cannot be reached by any command — `CAL
AIR` refuses to WRITE a point whose fitted cells sit under `CELL_AIR_MIN_COUNTS`
(control/calibration.cpp), so a sub-floor record can only arrive from a fault or a
foreign writer. The remedy is the bench's own: env `esp32_airfloorseed` plants one
(src/main.cpp's BENCH_AIRFLOOR_SEED block) and the UNMODIFIED shipping load path
then has to reject it.

What makes this a leg and not a screenshot: the planted numbers must be the numbers
the refusal names, the point must be provably NOT applied (the wire says code 0, the
boot line says uncalibrated), and the consequence must show — arming a `CAL O2` span
without an air point refuses at the arm gate. A grader that only looks for the word
"rejected" would pass on a firmware that printed the sentence and used the point
anyway, which is the dangerous direction.

`--mode clean` grades the other half, the run AFTER the seed is gone (shipping image
back on the board): no seed marker in the boot, the boot says there is no point, and
with `--want-loaded` it grades the restored point instead — console raws against the
wire's raws, the P19 item-3 law, so the leg ends with the bench's calibration back
and witnessed, not merely deleted.

Ports come from tools/port_id.py first — the two identical CP2102s swap under the USB
stack. Defaults are the current bench: /dev/ttyUSB0 is the controller's console
(watch + the EN pulse through RTS), /dev/ttyACM1 the handset bridge. NEVER run this
while tools/soak_logger.py holds the console port.

Usage:
  ~/.platformio/penv/bin/python tools/bench_airfloor_seed.py logs/airfloor_seed_20261210.log
  ~/.platformio/penv/bin/python tools/bench_airfloor_seed.py --mode clean --want-loaded \
      logs/airfloor_restore_20261210.log
  ~/.platformio/penv/bin/python tools/bench_airfloor_seed.py --selftest

Exit code is the verdict: 0 all checks passed, 1 a check failed, 2 a setup error.
The selftest plants evidence through the same parsers and the same grade() the live
leg uses — a weakened check has to redden on its planted fault, and the clean fixture
has to pass every row.
"""
import argparse
import re
import sys
import time

# The seeded raw counts and the floor they sit under. Both are overridable so the
# grader can be pointed at a different seed value, but the DEFAULTS are the ones
# platformio.ini's esp32_airfloorseed env compiles in: 640 counts against a 1152-count
# floor. A grader that does not know the planted number cannot check that the refusal
# names it, and that is the whole point of the leg.
SEED_COUNTS = 640
FLOOR_COUNTS = 1152

SEED_RE = re.compile(
    r"cal air: BENCH SEED (\w[^\s]*)[^\d]*(\d+) counts on all three cells, mask (\d+)"
    r"[^\d]*the floor is (\d+) counts")
FLOOR_RE = re.compile(
    r"cal air: point on flash rejected: a fitted cell's air raw is under the air floor"
    r" \(cells (\d+), worst (\d+) counts, floor (\d+), mask (\d+)\)")
LOADED_RE = re.compile(
    r"cal air: loaded from flash\s+raw cell0=(\S+) cell1=(\S+) cell2=(\S+)"
    r"\s+air=(\S+) bar\s+cells (\d+)")
NOPOINT_RE = re.compile(r"cal air: (?:no point on flash|discarded)")
UNCAL_RE = re.compile(r"\[CELLS UNCALIBRATED: run CAL AIR\]")
NOAIR_RE = re.compile(r"cal o2: REFUSED at arm - no air point this power-up")
BOOT_RE = re.compile(r"rst:0x|ets\s*\(|guru meditation|abort\(\)|Guru Meditation")
CALAIR_RE = re.compile(r"CALAIR,(\d+),(\d+),(\d+),([0-9.]+),([0-9.]+),([0-9.]+),([0-9.]+)")
CALO2_RE = re.compile(r"CALO2,(\d+)")
HB_SMP_RE = re.compile(r"HB st=\d+.*?\bsmp=(\d+)")


class Evidence:
    def __init__(self):
        self.seq = 0            # every console line seen, in arrival order
        self.order = {}         # kind -> list of seq numbers it appeared at
        self.seed = []          # (boot, written_flag, counts, mask, floor)
        self.floor = []         # (boot, badcells, worst, floor, mask)
        self.loaded = []        # (boot, r0, r1, r2, airbar, cells)
        self.nopoint = []       # boots that said "no point on flash"
        self.uncal = []         # boots whose status line says UNCALIBRATED
        self.noair = []         # arm refusals naming the missing air point
        self.boots = []         # boot / crash markers, in order
        self.calair = []        # GET CALAIR answers: (code, samples, raw0, raw1, raw2)
        self.calo2 = []         # GET CALO2 codes
        self.smp = []           # HB sample counters, in order
        self.receipts = []      # handset OK/ERR replies

    def seen(self, kind):
        """Where in the console's own order an event landed: the boot's refusal and
        the reply to an ask are different facts, and a grader that cannot tell them
        apart cannot tell 'the point was rejected at load' from 'the point was
        rejected because I asked about it'."""
        self.order.setdefault(kind, []).append(self.seq)


def parse_console(ln, ev, boot):
    ev.seq += 1
    m = SEED_RE.search(ln)
    if m:
        ev.seed.append((boot, m.group(1), int(m.group(2)), m.group(3), int(m.group(4))))
        ev.seen("seed")
    m = FLOOR_RE.search(ln)
    if m:
        ev.floor.append((boot, m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)))
        ev.seen("floor")
    m = LOADED_RE.search(ln)
    if m:
        ev.loaded.append((boot, m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)))
        ev.seen("loaded")
    if NOPOINT_RE.search(ln):
        ev.nopoint.append(boot)
        ev.seen("nopoint")
    if UNCAL_RE.search(ln):
        ev.uncal.append(boot)
        ev.seen("uncal")
    if NOAIR_RE.search(ln):
        ev.noair.append(boot)
        ev.seen("noair")
    if BOOT_RE.search(ln):
        ev.boots.append(boot)
        ev.seen("boot")
    m = HB_SMP_RE.search(ln)
    if m:
        ev.smp.append(int(m.group(1)))


def parse_handset(ln, ev):
    if ln.startswith(("OK", "ERR")):
        ev.receipts.append(ln.splitlines()[0][:60])
    m = CALAIR_RE.search(ln)
    if m:
        ev.calair.append((int(m.group(1)), int(m.group(2)),
                          float(m.group(5)), float(m.group(6)), float(m.group(7))))
    m = CALO2_RE.search(ln)
    if m:
        ev.calo2.append(int(m.group(1)))


def grade(ev, args):
    """Rows for the seeded boot (default) or the un-seeded boot (--mode clean)."""
    checks = []

    def g(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    if args.mode == "seeded":
        # 1 the probe wrote the record and said so — with the planted counts.
        planted = [s for s in ev.seed if s[2] == args.seed]
        g("the probe planted the sub-floor record and named its numbers",
          planted, f"seed lines: {ev.seed[:3]}, planted counts expected {args.seed}")
        # 2 the load path refused it, in the FLOOR words, on the same boot.
        boot = planted[0][0] if planted else "boot1"
        same = [f for f in ev.floor if f[0] == boot]
        g("the UNMODIFIED shipping load path rejected the stored point as under-floor",
          same, f"floor sentences seen: {ev.floor[:3]}")
        # 3 the refusal names the planted numbers, not its own idea of them.
        if same:
            bad_cells, worst, floor, mask = same[0][1:]
            g("the refusal's worst reading IS the planted seed value",
              worst == args.seed, f"refusal says worst={worst}, planted {args.seed}")
            g("the refusal quotes the shipped floor, and the seed really is under it",
              floor == args.floor and args.seed < args.floor,
              f"refusal says floor={floor} (shipped {args.floor}), seed {args.seed}")
            g("the refusal names at least one fitted cell and the fitted mask",
              int(bad_cells, 8) != 0 and int(mask, 8) != 0,
              f"cells {bad_cells}, mask {mask}")
        else:
            g("the refusal's worst reading IS the planted seed value", False,
              "no refusal line to read numbers from")
            g("the refusal quotes the shipped floor, and the seed really is under it",
              False, "no refusal line to read numbers from")
            g("the refusal names at least one fitted cell and the fitted mask",
              False, "no refusal line to read numbers from")
        # 4 the dangerous direction: a firmware that PRINTS the sentence and still
        # uses the point. The wire must say nothing was loaded (code 0, raws zeroed),
        # and the boot status line must say the cells are uncalibrated.
        g("the rejected point was NOT applied: GET CALAIR answers code 0, not 10",
          ev.calair and ev.calair[-1][0] == 0,
          f"wire answers: {ev.calair[:3]} (10 would mean a loaded point)")
        g("...and its payload is a stated nothing, not the seeded raws",
          ev.calair and all(v == 0.0 for v in ev.calair[-1][2:]),
          f"wire raws: {ev.calair[-1][2:] if ev.calair else 'none'}")
        g("the boot status line says the cells are uncalibrated",
          ev.uncal, f"uncalibrated lines on boots: {ev.uncal[:3]}")
        g("no boot claimed to have LOADED a point on the seeded boot",
          not ev.loaded, f"loaded lines seen: {ev.loaded[:2]}")
        # 5 the consequence: with no air point the O2 span cannot arm, and the wire
        # carries the same verdict as the console.
        g("the consequence shows on the console: arming CAL O2 refused for want of an air point",
          ev.noair, f"arm refusals: {ev.noair[:3]}")
        g("...and on the wire: GET CALO2 answers the no-air code 4",
          4 in ev.calo2, f"CALO2 codes seen: {ev.calo2[:4]}")
        g("the arm was not silently taken",
          all(c != 1 for c in ev.calo2), f"CALO2 codes seen: {ev.calo2[:4]}")
        # 6 liveness: one boot, no crash, the heartbeat kept counting.
        g("the board survived the seeded boot: one boot marker, no abort/Guru",
          len(ev.boots) <= 1 and not any("uru" in b or "bort" in b for b in ev.boots),
          f"boot/crash markers: {ev.boots[:4]}")
        g("the heartbeat kept publishing through the leg",
          len(ev.smp) >= 3, f"{len(ev.smp)} HB beats captured")
        # 7 the leg's own claim must be checkable afterwards: the load refusal is BOOT
        # traffic, and the arm refusal is the reply to an ask. Console order decides.
        fl = ev.order.get("floor", [])
        na = ev.order.get("noair", [])
        sd = ev.order.get("seed", [])
        g("the load refusal is boot traffic, not a reply to my ask",
          fl and na and max(fl) < min(na),
          f"load refusals at console lines {fl[:3]}, arm refusals at {na[:3]}")
        g("the seed line comes before the refusal that reads it back (write, then load)",
          sd and fl and max(sd) < min(fl),
          f"seed at {sd[:3]}, refusal at {fl[:3]}")
    else:
        # The un-seeded boot: the shipping image carries no seed block at all.
        g("the shipping boot prints no seed marker", not ev.seed,
          f"seed lines seen on a shipping boot: {ev.seed[:2]}")
        if args.want_loaded:
            g("the restored point is back and this boot loaded it", ev.loaded,
              f"loaded lines: {ev.loaded[:2]}")
            g("the wire agrees: GET CALAIR answers code 10 with the loaded point",
              ev.calair and ev.calair[-1][0] == 10,
              f"wire answers: {ev.calair[:3]}")
            if ev.loaded and ev.calair:
                con = sorted(round(v) for v in
                             (float(ev.loaded[-1][1]), float(ev.loaded[-1][2]),
                              float(ev.loaded[-1][3])))
                wire = sorted(round(v) for v in ev.calair[-1][2:])
                g("console raws and wire raws are the SAME point, cell for cell",
                  con == wire, f"console {con} vs wire {wire}")
                g("the restored readings clear the floor by a real margin",
                  all(v >= args.floor for v in wire), f"raws {wire}, floor {args.floor}")
            else:
                g("console raws and wire raws are the SAME point, cell for cell", False,
                  "nothing to compare")
                g("the restored readings clear the floor by a real margin", False,
                  "nothing to compare")
            g("no FLOOR refusal on a boot that loaded its point", not ev.floor,
              f"floor sentences: {ev.floor[:2]}")
        else:
            g("the boot says there is no point on flash", ev.nopoint,
              f"no-point lines: {ev.nopoint[:3]}")
            g("GET CALAIR answers code 0 — the record is really gone",
              ev.calair and ev.calair[-1][0] == 0,
              f"wire answers: {ev.calair[:3]}")
            g("nothing was loaded and nothing was refused",
              not ev.loaded and not ev.floor,
              f"loaded {len(ev.loaded)} floor {len(ev.floor)}")
        g("the board is alive on this boot", len(ev.boots) <= 1,
          f"boot markers: {ev.boots[:4]}")
        g("the heartbeat kept publishing", len(ev.smp) >= 3, f"{len(ev.smp)} HB beats")
    return checks


def print_grade(checks, log):
    fails = 0
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + ("" if ok else f": {detail}"), flush=True)
        log.write(f"  [{'PASS' if ok else 'FAIL'}] {name}"
                  + ("" if ok else f": {detail}") + "\n")
        if not ok:
            fails += 1
    print(f"\n{len(checks)} checks, {fails} failure(s)", flush=True)
    log.write(f"\n{len(checks)} checks, {fails} failure(s)\n")
    log.flush()
    return fails


# ---------------------------------------------------------------------------
# selftest: planted evidence through the same parsers and the same grade().
# ---------------------------------------------------------------------------
def selftest():
    def boot_lines(seed_line, floor_line, *, uncal=True, loaded=None, nopoint=None,
                   noair=True):
        out = ["rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)"]
        if seed_line:
            out.append(seed_line)
        if floor_line:
            out.append(floor_line)
        if loaded:
            out.append(loaded)
        if nopoint:
            out.append(nopoint)
        out.append("boot: cells 007 fitted  [CELLS UNCALIBRATED: run CAL AIR]" if uncal
                   else "boot: cells 007 fitted")
        if noair:
            out.append("cal o2: REFUSED at arm - no air point this power-up (run CAL AIR)")
        for i in range(5):
            out.append(f"HB st=0 c0=1500 c1=1500 c2=1500 fresh=111 smp={1000+i} "
                       f"i2cerr=0 rec=0 vbat=4.03 stale=0 batlow=0 al=0x0000")
        return out

    def run(lines, hs, args):
        ev = Evidence()
        for ln in lines:
            parse_console(ln, ev, "boot1")
        for ln in hs:
            parse_handset(ln, ev)
        return ev, grade(ev, args)

    def bad(checks):
        return [n for n, ok, _ in checks if not ok]

    seed_line = ("cal air: BENCH SEED WRITTEN to flash — 640 counts on all three cells, "
                 "mask 111 (the floor is 1152 counts): the load line below must reject it")
    floor_line = ("cal air: point on flash rejected: a fitted cell's air raw is under the "
                  "air floor (cells 007, worst 640 counts, floor 1152, mask 111)  — "
                  "factory slope until CAL AIR")
    loaded_line = ("cal air: loaded from flash  raw cell0=1508 cell1=1503 cell2=1506  "
                   "air=1.013 bar  cells 007  (span still nominal: CAL O2 is per power-up)")
    hs_noair = ["OK CAL O2 ARMED", "CALAIR,0,0,0,0,0,0,0,0", "CALO2,4,0,0,0,0,0,0"]
    hs_loaded = ["CALAIR,10,44,0,0,1508,1503,1506,0", "CALO2,0,0,0,0,0,0,0"]

    ns = argparse.Namespace(mode="seeded", seed=SEED_COUNTS, floor=FLOOR_COUNTS,
                            want_loaded=False)
    cs = argparse.Namespace(mode="clean", seed=SEED_COUNTS, floor=FLOOR_COUNTS,
                            want_loaded=False)
    cl = argparse.Namespace(mode="clean", seed=SEED_COUNTS, floor=FLOOR_COUNTS,
                            want_loaded=True)
    checks = []

    def c(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    # The honest planted leg: every row green.
    _, g = run(boot_lines(seed_line, floor_line), hs_noair, ns)
    c("a fully witnessed seeded boot passes every row", not bad(g), bad(g))

    # MUT direction 1: the board prints the sentence and applies the point anyway.
    _, g = run(boot_lines(seed_line, floor_line, uncal=False,
                          loaded=loaded_line.replace("1508 cell1=1503 cell2=1506",
                                                     "640 cell1=640 cell2=640")),
               ["CALAIR,10,12,0,0,640,640,640,0", "CALO2,1,0,0,0,0,0,0"], ns)
    c("a firmware that rejects in words and LOADS the point anyway reddens",
      {"the rejected point was NOT applied: GET CALAIR answers code 0, not 10",
       "no boot claimed to have LOADED a point on the seeded boot",
       "the boot status line says the cells are uncalibrated"} <= set(bad(g)), bad(g))

    # MUT: no refusal at all — the seed is believed silently.
    _, g = run(boot_lines(seed_line, None, uncal=False, loaded=loaded_line),
               hs_loaded, ns)
    c("a seed that is accepted without a refusal reddens the refusal rows",
      {"the UNMODIFIED shipping load path rejected the stored point as under-floor"} <=
      set(bad(g)), bad(g))

    # MUT: the refusal names numbers that are not the planted ones.
    _, g = run(boot_lines(seed_line, floor_line.replace("worst 640", "worst 999")),
               hs_noair, ns)
    c("a refusal that quotes numbers other than the planted seed reddens",
      "the refusal's worst reading IS the planted seed value" in bad(g), bad(g))

    # MUT: a floor that no longer matches the shipped constant, so the seed is not
    # actually under it — the leg would be grading nothing.
    _, g = run(boot_lines(seed_line, floor_line.replace("floor 1152", "floor 300")),
               hs_noair, ns)
    c("a refusal whose floor is not the shipped constant reddens",
      "the refusal quotes the shipped floor, and the seed really is under it" in bad(g),
      bad(g))

    # MUT: the consequence is missing — the arm was taken with no air point.
    _, g = run(boot_lines(seed_line, floor_line, noair=False),
               ["CALAIR,0,0,0,0,0,0,0,0", "CALO2,1,0,0,0,0,0,0"], ns)
    c("an O2 span armed with no air point reddens the consequence rows",
      {"the consequence shows on the console: arming CAL O2 refused for want of an air point",
       "...and on the wire: GET CALO2 answers the no-air code 4",
       "the arm was not silently taken"} <= set(bad(g)), bad(g))

    # MUT: the console says uncalibrated while the wire still carries a loaded point.
    _, g = run(boot_lines(seed_line, floor_line),
               ["CALAIR,10,5,0,0,640,640,640,0", "CALO2,4,0,0,0,0,0,0"], ns)
    c("console-uncalibrated / wire-loaded disagreement reddens",
      "the rejected point was NOT applied: GET CALAIR answers code 0, not 10" in bad(g),
      bad(g))

    # MUT: a reboot in the middle of the leg.
    lines = boot_lines(seed_line, floor_line) + ["Guru Meditation Error: Core 1 panic'ed"]
    _, g = run(lines, hs_noair, ns)
    c("a crash inside the seeded boot reddens the liveness row",
      "the board survived the seeded boot: one boot marker, no abort/Guru" in bad(g),
      bad(g))

    # MUT: the FLOOR words only appear AFTER the arm ask — the boot load path never
    # refused, and the sentence came from somewhere else. Grading presence instead of
    # order would call that a load-time refusal, which is the claim this leg makes.
    _, g = run(boot_lines(seed_line, None, noair=True) + [floor_line], hs_noair, ns)
    c("a FLOOR sentence that only shows up after the arm ask reddens the ordering row",
      "the load refusal is boot traffic, not a reply to my ask" in bad(g), bad(g))

    # MUT: the refusal printed BEFORE the seed line — bytes read before they were
    # written, which is not a write-then-load witness at all.
    swapped = [ln for ln in boot_lines(seed_line, floor_line)
               if ln != floor_line]
    swapped.insert(1, floor_line)
    _, g = run(swapped, hs_noair, ns)
    c("a refusal that precedes the seed write reddens the write-then-load row",
      "the seed line comes before the refusal that reads it back (write, then load)"
      in bad(g), bad(g))

    # --- clean mode -------------------------------------------------------
    _, g = run(boot_lines(None, None, uncal=True, nopoint="cal air: no point on flash",
                          noair=False), ["CALAIR,0,0,0,0,0,0,0,0"], cs)
    c("an un-seeded boot with the record really gone passes every clean row",
      not bad(g), bad(g))

    # MUT: the seed is still on flash during the clean run (a clear that lied).
    _, g = run(boot_lines(seed_line, floor_line), ["CALAIR,0,0,0,0,0,0,0,0"], cs)
    c("a clean run that still shows the seed marker or a refusal reddens",
      {"the shipping boot prints no seed marker", "nothing was loaded and nothing was refused",
       "the boot says there is no point on flash"} <= set(bad(g)), bad(g))

    # The restored-point clean run.
    _, g = run(boot_lines(None, None, uncal=False, loaded=loaded_line, noair=False),
               hs_loaded, cl)
    c("the restored point is witnessed against the console AND the wire", not bad(g), bad(g))

    # MUT: the restore survived on the console but not on the wire.
    _, g = run(boot_lines(None, None, uncal=False, loaded=loaded_line, noair=False),
               ["CALAIR,0,0,0,0,0,0,0,0"], cl)
    c("a restored point the wire cannot see reddens",
      {"the wire agrees: GET CALAIR answers code 10 with the loaded point"} <= set(bad(g)),
      bad(g))

    # MUT: a restored point that sits under the floor (a re-measure nobody did).
    _, g = run(boot_lines(None, None, uncal=False,
                          loaded=loaded_line.replace("1508 cell1=1503 cell2=1506",
                                                     "900 cell1=905 cell2=910"),
                          noair=False),
               ["CALAIR,10,9,0,0,900,905,910,0"], cl)
    c("a restored point under the floor reddens",
      "the restored readings clear the floor by a real margin" in bad(g), bad(g))

    fails = print_grade(checks, NullLog())
    return fails


class NullLog:
    def write(self, _s):
        pass

    def flush(self):
        pass


def run_live(args):
    import serial  # only the live run needs it; --selftest must not

    con = serial.Serial(args.con, 115200, timeout=0.05)
    con.dtr = False
    con.rts = True                 # pulse EN: the leg starts from a cold boot
    time.sleep(0.1)
    con.rts = False
    con.reset_input_buffer()
    t0 = time.time()

    log = open(args.log, "w")
    log.write(f"# bench_airfloor_seed mode={args.mode} seed={args.seed} floor={args.floor} "
              f"console={args.con} handset={args.hs} start={time.strftime('%Y-%m-%d %H:%M:%S')}\n")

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
        emit(f">>> handset: {cmd}")
        hs.write((cmd + "\r\n").encode())
        hs.flush()

    ev = Evidence()
    boot = "boot1"

    def drain_console(dur):
        """Read both ports without buffering by hand: `in_waiting` says a line is
        there and `readline()` returns it whole. The first version of this leg
        assembled lines from raw chunks and chopped boot traffic (`c`, `contin`),
        which is how a witness tool loses the very lines it grades."""
        end_t = time.time() + dur
        while time.time() < end_t:
            while con.in_waiting:
                ln = con.readline().decode(errors="replace").strip()
                if ln:
                    log.write(ln + "\n")
                    parse_console(ln, ev, boot)
            while hs.in_waiting:
                ln = hs.readline().decode(errors="replace").strip()
                if ln:
                    log.write("[hs] " + ln + "\n")
                    parse_handset(ln, ev)
        log.flush()

    emit(f"--- cold boot, capturing {int(args.boot_wait)}s of {boot} ({args.mode} mode)")
    drain_console(args.boot_wait)

    # Every ask is sent twice with a real drain after it: the bridge needs a moment
    # after the controller's boot flaps the link, and a leg that grades "no answer"
    # as a board fault would be grading its own timing, not the board's.
    def ask_pair(cmd, drain=5.0):
        ask(cmd)
        drain_console(drain)
        ask(cmd)
        drain_console(drain)

    ask_pair("GET CALAIR")
    if args.mode == "seeded":
        # The consequence: an O2 span cannot arm without an air point. The receipt is
        # not the verdict — GET CALO2 and the console carry that. No CONFIRM is ever
        # sent, so no enrichment runs and no gas is needed for this leg.
        ask_pair("CAL O2")
        ask_pair("GET CALO2")
    ask_pair("GET CALAIR")
    emit(f"--- done: boots={len(ev.boots)} smp_beats={len(ev.smp)} "
         f"seed={len(ev.seed)} floor_refusals={len(ev.floor)} loaded={len(ev.loaded)}")
    con.close()
    hs.close()
    log.close()
    return print_grade(grade(ev, args), open(args.log, "a"))


def main():
    ap = argparse.ArgumentParser(description="grade the seeded sub-floor air-point refusal")
    ap.add_argument("log", nargs="?", default="logs/airfloor_seed_leg.log")
    ap.add_argument("--mode", choices=("seeded", "clean"), default="seeded")
    ap.add_argument("--want-loaded", action="store_true",
                    help="clean mode: expect a restored, loaded point instead of none")
    ap.add_argument("--seed", type=int, default=SEED_COUNTS)
    ap.add_argument("--floor", type=int, default=FLOOR_COUNTS)
    ap.add_argument("--con", default="/dev/ttyUSB0")
    ap.add_argument("--hs", default="/dev/ttyACM1")
    ap.add_argument("--boot-wait", type=float, default=30.0)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return 1 if selftest() else 0
    try:
        return 1 if run_live(args) else 0
    except (OSError, serial_error()) as e:   # port absent/busy is a setup error
        print(f"setup error: {e}", file=sys.stderr)
        return 2


def serial_error():
    try:
        import serial
        return serial.SerialException
    except ImportError:
        return OSError


if __name__ == "__main__":
    sys.exit(main())
