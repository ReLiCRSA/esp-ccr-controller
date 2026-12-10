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
  6  JOIN against HB's `stk=` — read the firmware first: `stk=` is
     `stackwatch::worstFree()`, the MINIMUM over all six task slots, not the
     control task's own number. The probe watches the control task only, so
     HB's floor may legitimately sit UNDER the probe's (another task runs
     tighter — which is what P21's fix looks like). The impossible direction
     is the probe floor BELOW HB's worst-of-all: then the probe is not
     reading the task it claims, and every tag in the file is worthless.
      The same-day append `stkslot=` names WHOSE floor each beat published:
      a beat naming control is a reading of control's own watermark, so it
      can never sit below the probe's control floor — equality is demanded
      exactly where the beat says it is real. Captures predating that field
      pass this half with a loud ungradeable-note, never a silent one.
  7  the crossing, if there is one: the first sample under
     `stackwatch::kWarnFreeBytes` (512 B) must carry a usable tag — a number
     with no name on it is not an attribution — and if the probe's floor is
     under that line, the firmware's own `** stack low:` shout must be in the
     capture, because stackwatch watches the same task on the same board.

The 2026-12-10 extension answers P21's remaining half: which FRAME, not which
branch. The probe marks instrumented call sites and prints a line whenever the
deepest marked site moves:

  BOOTSTACK-DEEP t=<ms> cyc=<n> site=<tag> used=<B> floor_used=<B> gap=<B>[ NEW][ BAD-PROBE-LIES]

Units are BYTES OF STACK USED, measured downward from an anchor frame the probe
takes at the top of controlTask — this core compiles neither `vTaskGetInfo` nor
`uxTaskGetSystemState` (checked 2026-12-10: `nm --defined-only` on the Arduino
core's libfreertos.a shows only `uxTaskGetStackHighWaterMark`), so there is no
vendor call that hands over a task's stack allocation. `floor_used` is the second,
independent mechanism: the create site's stack size minus the FreeRTOS watermark.
`gap` is the frames BELOW the deepest marked site — vendor code this tree does not
instrument — and the honest limit of the answer is printed in the table, not hidden.

  8  the probe published its frame scale, and the watermark can place the anchor
     near the top of the allocation it was created with (`anchor_join` in
     (0, join_tol]); a scale the vendor cannot corroborate is not a depth;
  9  the trace reached inside a named branch, not only the `beat:` cycle-top
     baselines, in a capture that did carry command traffic;
  10 the deepest frame carries a name THIS build instruments (so a baseline or an
     uninstrumented line can never win the attribution);
  11 no deep line is an impossible reading — above the anchor, past the
     allocation, or deeper than the task's own watermark history — and each line
     is self-coherent (`used >= 0`, `gap >= 0`);
  12 the deepest frame agrees with the floor the staircase metered: the frames
     below it may be unattributed, but they may not be absurd, or the anchor
     drifted and the whole scale is fiction.

Captures made before 2026-12-10 carry no `anchor=` banner; rows 8-12 then report
the era out loud instead of passing quietly, and an empty capture reddens all of
them.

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
# §1 P21's residual, added 2026-12-10: the deepest FRAME, not just the deepest
# branch. Units are BYTES OF STACK USED, measured downward from the anchor frame
# the probe took at the top of controlTask — there is no vendor API in this core
# for a task's stack allocation (nm on libfreertos.a shows only
# uxTaskGetStackHighWaterMark), so `anchor_join` is the cross-check: what the
# watermark said the task had used at the instant the anchor was taken, which
# must be a plausible entry-frame overhead or the anchor is not on this stack.
BS_BANNER_BASE = re.compile(r"^BOOTSTACK probe:.*anchor=0x([0-9a-fA-F]+) "
                            r"alloc=(\d+) B anchor_src=(\S+) anchor_join=(-?\d+) B "
                            r"join_tol=(\d+)")
DEEP = re.compile(r"^BOOTSTACK-DEEP t=(\d+) cyc=(\d+) site=(\S+) used=(-?\d+) "
                  r"floor_used=(-?\d+) gap=(-?\d+)(.*)$")
# What counts as an instrumented frame: `beat:` is the cycle-top baseline the probe
# samples every iteration, never an attribution on its own.
SITE_OK = re.compile(r"^(aircal|predive|numfmt|cycle|boot|dive|calo2)(:[A-Za-z0-9+._-]+)?$")
DEEP_SKIP = re.compile(r"\bdeepskip=(\d+)")
HB_STK = re.compile(r"^HB st=.*\bstk=(\d+)\b")
# The floor-holder name, appended to HB on 2026-12-04 (docs/REVIEW.md §1 P21):
# stk= is a minimum over six tasks, and `stkslot=` says whose number it is.
# Optional — every capture predating that image has no name, and those replays
# must stay gradeable.
HB_STKSLOT = re.compile(r"^HB st=.*\bstkslot=(\S+)")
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
        self.hb_slot = []     # stkslot= for those beats, None when unnamed
        self.rise = []        # the probe's own violation lines
        self.shouts = []
        # §1 P21's residual: the deepest-FRAME trace. Units: BYTES USED, downward
        # from the probe's anchor frame.
        self.anchor = None    # anchor frame address: `used` is measured down from here
        self.alloc = None     # control task's allocation, as the create site asked
        self.anchor_src = None   # how the anchor was taken ("controlTask-anchor")
        self.anchor_join = None  # watermark usage at the instant of the anchor, B
        self.join_tol = None  # the tolerance THIS build printed
        self.deep = []        # (t_ms, cyc, site, used, floor_used, gap, flags)
        self.deep_bad = []    # the tracker's own impossible readings
        self.deep_skip = None # samples dropped as belonging to another task
        self.saw_cmds = False # the capture contains command-branch traffic at all


# The deep branches announce themselves on the console. A boot with no such line
# never reached an instrumented frame, and "no sites" there is a reading, not a
# broken probe — the difference has to come from the capture, not from a flag.
CMD_TRAFFIC = re.compile(r"^(cal air:|cal o2:|pre-dive|TEST CELLS|cells:|depth )")


def parse_console(ln, tr):
    """One console line. No filtering here: the staircase is the evidence and a
    filtered BOOTSTACK line is the false pass this tool exists to refuse."""
    if not ln:
        return
    if CMD_TRAFFIC.match(ln):
        tr.saw_cmds = True
    if (m := BS_BANNER_BASE.search(ln)):
        tr.banner = True
        tr.anchor = int(m.group(1), 16)
        tr.alloc = int(m.group(2))
        tr.anchor_src = m.group(3)
        tr.anchor_join = int(m.group(4))
        tr.join_tol = int(m.group(5))
        return
    if BS_BANNER.match(ln):
        tr.banner = True
        return
    if (m := CREATOR.match(ln)):
        tr.creators.append((m.group(1), int(m.group(2)), int(m.group(3))))
        return
    if (m := DEEP.match(ln)):
        tr.deep.append((int(m.group(1)), int(m.group(2)), m.group(3),
                        int(m.group(4)), int(m.group(5)), int(m.group(6)),
                        m.group(7).strip()))
        if "BAD" in m.group(7):
            tr.deep_bad.append(ln)
        return
    if (m := BS.match(ln)):
        tr.bs.append((int(m.group(1)), int(m.group(2)), m.group(3),
                      int(m.group(4)), int(m.group(5)), m.group(6).strip()))
        if "RISE" in m.group(6):
            tr.rise.append(ln)
        if (s := DEEP_SKIP.search(m.group(6))):
            tr.deep_skip = int(s.group(1))
        return
    if ln.startswith("HB st="):
        if (m := HB_STK.match(ln)):
            tr.hb_stk.append(int(m.group(1)))
            if (s := HB_STKSLOT.match(ln)):
                tr.hb_slot.append(s.group(1))
            else:
                tr.hb_slot.append(None)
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
    notes6 = ""      # set when row 6 passes with the floors legitimately apart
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

    # The join against HB. Read the firmware before grading this: HB's `stk=` is
    # `stackwatch::worstFree()` — the MINIMUM over all six task slots — not the
    # control task's own number (main.cpp prints it that way since the uart2
    # panic of 2026-11-23). The probe watches only the control task. So the two
    # floors may legitimately DIFFER, in exactly one direction: HB's floor can
    # sit UNDER the probe's when some other task runs tighter (before 2026-12-04
    # control was always the tightest, which is why old captures matched to the
    # byte — and why a naive equality rule here is wrong). The impossible
    # direction is the probe below HB's all-tasks minimum: the control task's
    # own floor cannot be deeper than the published worst-of-all, and if it is,
    # the probe is sampling a task other than the one it claims.
    if tr.bs and tr.hb_stk:
        bs_floor = min(hwms)
        hb_floor = min(tr.hb_stk)
        ok6 = bs_floor >= hb_floor - JOIN_TOL
        g("6 the probe's control floor is consistent with HB's worst-of-all stk=",
          ok6,
          f"probe(control) floor {bs_floor} B below HB(worst-of-all) floor "
          f"{hb_floor} B by more than {JOIN_TOL} B — the probe is not reading "
          f"the control task, or the capture stitched two boots ({len(tr.hb_stk)} beats)")
        # The name join, added the day HB gained `stkslot=` (§1 P21's residual).
        # A beat that names control publishes a READING OF CONTROL'S OWN
        # watermark, and the watermark only ever falls: no control-named beat
        # can read below the probe's final control floor, in either direction.
        # That pins the equality where equality is real, instead of demanding
        # it where another task legitimately owns the minimum.
        named = [(stk, slot) for stk, slot in zip(tr.hb_stk, tr.hb_slot)
                 if slot not in (None, "none")]
        if not named:
            g("6 and the beats naming their stk= holder agree with the probe",
              True,
              "no named beats: a pre-stkslot capture — the era counter below "
              "says how many beats stayed nameless")
            notes6 += ("\n    note: no HB beat in this capture named its stk= "
                       "holder (pre-stkslot image): the floor's OWNER is "
                       "ungradeable here, only its depth")
        else:
            phantom = [(stk, slot) for stk, slot in named
                       if slot == "control" and stk < bs_floor - JOIN_TOL]
            g("6 and the beats naming their stk= holder agree with the probe",
              not phantom,
              f"control-named beats read BELOW the control floor: {phantom[:3]} "
              f"(the watermark only falls — a reading of control under its own "
              f"final floor is the probe or the beat lying)")
            holder = next((slot for stk, slot in zip(tr.hb_stk, tr.hb_slot)
                           if stk == hb_floor), None)
            if ok6 and bs_floor > hb_floor + JOIN_TOL:
                notes6 = (f"    note: HB's stk= floor {hb_floor} B"
                          + (f" (stkslot={holder})" if holder else "")
                          + f" is BELOW the control task's {bs_floor} B — some "
                          f"other task is now the tightest. That is P21 closing, "
                          f"not regressing: control is no longer worst.")
        nameless = sum(1 for s in tr.hb_slot if s is None)
        if named and nameless:
            notes6 += (f"\n    note: {nameless} of {len(tr.hb_slot)} beats carried "
                       f"no stkslot= (straddled reflash): ungradeable beats are "
                       f"never silently read as agreeable")
    else:
        g("6 the probe's control floor is consistent with HB's worst-of-all stk=",
          False,
          "one of the two readers produced nothing: the join cannot be graded")
        g("6 and the beats naming their stk= holder agree with the probe",
          False, "no HB beats to name")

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

    # ---- §1 P21's residual (2026-12-10): the deepest FRAME, not just the branch.
    # Two independent mechanisms have to agree before a depth means anything: the
    # probe's own address arithmetic, measured downward from an anchor frame taken
    # at the top of controlTask (`used`), and FreeRTOS's watermark minus the stack
    # size the create site asked for (`floor_used`). The frames below the deepest
    # instrumented site print as `gap`, unattributed, because they live inside
    # Arduino's Print, newlib and the NVS — this tree cannot mark them and does not
    # pretend to.
    # Era rule, deliberately narrow: a banner with no `anchor=` field came from the
    # pre-2026-12-10 probe, which never asked this question, so these rows report
    # the era instead of passing silently. An EMPTY capture is not an era: with no
    # banner at all, nothing was measured and every row must redden. The moment the
    # banner DOES carry the field, every row is graded hard — including the shape
    # where the probe printed its new banner but no `BOOTSTACK-DEEP` line, which is
    # a broken frame trace, not an old log.
    deep_era = bool(tr.banner) and tr.anchor is None
    ctrl_alloc = next((c[1] for c in tr.creators if c[0] == "control"), None)
    sites = [d for d in tr.deep if not d[2].startswith("beat:")]
    tops = [d for d in tr.deep if d[2].startswith("beat:")]
    winner = max(tr.deep, key=lambda d: d[3]) if tr.deep else None
    # The doorway: the site sampled while the floor was at its lowest. The
    # watermark only ever falls, so whoever was sampled at that lowest point was
    # on the stack when the machine got deepest — that is the attribution the
    # branch tags alone cannot make. Ties go to a named site over a `beat:`
    # baseline, because the baseline is sampled AFTER the path it brackets.
    door = max(tr.deep, key=lambda d: (d[4], 0 if d[2].startswith("beat:") else 1)) \
        if tr.deep else None
    probe_floor = min(b[3] for b in tr.bs) if tr.bs else None
    floor_used = (tr.alloc - probe_floor) if (tr.alloc and probe_floor is not None) \
        else None
    if deep_era:
        g("8 the probe published the frame scale its `used` column rests on",
          not tr.deep,
          f"pre-2026-12-10 banner (no anchor=/alloc=/anchor_join=) yet {len(tr.deep)} "
          f"BOOTSTACK-DEEP lines: frame depths printed with no scale published")
        g("9 the frame trace reached inside a named branch, not only the cycle top",
          True, "pre-2026-12-10 capture: this probe build never sampled frames")
        g("8 and the entry overhead is metered, not assumed",
          not tr.deep, f"{len(tr.deep)} deep lines with no entry decomposition to order")
        g("10 the deepest chain has a doorway this build instruments",
          not tr.deep, f"{len(tr.deep)} deep lines with no scale to name a winner in")
        g("11 no deep line is an impossible reading (above the anchor, past the "
          "allocation, or past the task's own history)",
          not tr.deep_bad, f"BAD lines: {tr.deep_bad[:2]}")
        g("11 and every deep line is self-coherent: used >= 0, gap >= 0",
          not tr.deep, f"{len(tr.deep)} deep lines with no scale to check them against")
        g("12 the deepest frame agrees with the control task's own floor",
          not tr.deep, f"{len(tr.deep)} deep lines the staircase cannot be joined to")
    else:
        # The anchor is one frame address, so nothing about it can be trusted
        # until a second mechanism agrees with it. `anchor_join` is that second
        # read: what the FreeRTOS watermark said the task had used at the instant
        # the anchor was taken. It has to land inside the allocation the create
        # site asked for — and 2026-12-10's leg says it must NOT be assumed small:
        # a fresh control task already reports ~2 KB of its 6144 B used at the
        # first read, so the decomposition (anchor / before-and-after the watchdog
        # registration) is graded as its own row below.
        g("8 the probe published the frame scale its `used` column rests on",
          tr.anchor_src == "controlTask-anchor" and ctrl_alloc == tr.alloc
          and tr.alloc and 0 < tr.anchor_join < tr.alloc,
          f"anchor_src={tr.anchor_src!r} probe alloc={tr.alloc} B vs control creator "
          f"stack={ctrl_alloc} B, anchor_join={tr.anchor_join} B: an anchor the "
          f"watermark cannot place inside the allocation is not a depth scale")
        entry = {d[2]: d for d in tr.deep if "ENTRY" in d[6] or d[2] == "probe:anchor"}
        need = ("probe:anchor", "boot:entry-0", "boot:wdt-add")
        have = all(n in entry for n in need)
        ordered = have and (entry["boot:entry-0"][4] >= entry["probe:anchor"][4]
                            and entry["boot:wdt-add"][4] >= entry["boot:entry-0"][4])
        g("8 and the entry overhead is metered, not assumed",
          have and ordered,
          f"entry sites present {sorted(entry)}: the first watermark read of this "
          f"task already says {tr.anchor_join} B of {tr.alloc} B is used, and a trace "
          f"that does not decompose that number cannot blame the paths below it")
        if tr.saw_cmds:
            g("9 the frame trace reached inside a named branch, not only the cycle top",
              bool(sites),
              f"{len(tr.deep)} deep lines ({len(tops)} of them `beat:` cycle-top "
              f"baselines) in a capture that did carry command traffic")
        else:
            g("9 the frame trace is reported as far as this boot could reach",
              bool(tr.deep),
              f"no command traffic in this capture and no frame samples either: the "
              f"probe claims a frame trace it printed nothing for")
        g("10 the deepest chain has a doorway this build instruments",
          door is not None and not door[2].startswith("beat:")
          and bool(SITE_OK.match(door[2])),
          f"doorway {door[2] if door else None} (floor_used="
          f"{door[4] if door else None} B, own frame used={door[3] if door else None} B)")
        g("11 no deep line is an impossible reading (above the anchor, past the "
          "allocation, or past the task's own history)",
          bool(tr.deep) and not tr.deep_bad, f"BAD lines: {tr.deep_bad[:2]}")
        incoherent = [d for d in tr.deep
                      if d[3] < 0 or d[4] > (tr.alloc or 0) or d[5] < 0]
        g("11 and every deep line is self-coherent: used >= 0, gap >= 0",
          bool(tr.deep) and not incoherent,
          "no deep lines at all" if not tr.deep else f"impossible readings: {incoherent[:2]}")
        g("12 the doorway was sampled at the floor the staircase metered",
          door is not None and floor_used is not None
          and abs(door[4] - floor_used) <= (tr.join_tol or 0),
          f"doorway saw floor_used={door[4] if door else None} B, the staircase's "
          f"final floor is {floor_used} B used: {abs((door[4] if door else 0) - (floor_used or 0))} "
          f"B apart (tol {tr.join_tol}) — beyond that the frame trace and the "
          f"watermark are not describing the same machine")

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
        if notes6:
            lines.append(notes6)
    if tr.deep:
        prev = None
        for t_ms, cyc, site, used, fl, gap, flags in tr.deep:
            if "NEW" in flags and used != prev:
                prev = used
                lines.append(f"    t+{t_ms/1000:6.1f}s cyc={cyc:5d} used={used:5d} "
                             f"floor_used={fl:5d} gap={gap:4d}  <- {site}")
        if door:
            lines.append(f"    ENTRY: probe:anchor floor_used={entry_line(tr, 'probe:anchor')} B, "
                         f"before the watchdog boot:entry-0 "
                         f"{entry_line(tr, 'boot:entry-0')} B, after it boot:wdt-add "
                         f"{entry_line(tr, 'boot:wdt-add')} B (all floor_used B of "
                         f"{tr.alloc} B; the banner's anchor_join={tr.anchor_join} B)")
        if door:
            lines.append(f"    DOORWAY of the deepest chain: {door[2]} (own frame "
                         f"used={door[3]} B) was on the stack at floor_used={door[4]} B; "
                         f"{door[5]} B of frames below it stay unattributed (vendor code "
                         f"this tree does not instrument)")
        if winner:
            lines.append(f"    deepest OWN frame this build marks: {winner[2]} at "
                         f"used={winner[3]} B")
        if tr.deep_skip:
            lines.append(f"    note: {tr.deep_skip} deep samples were dropped as other tasks' "
                         f"frames — the scale belongs to the control task alone")
    elif tr.anchor is not None:
        lines.append(f"    frame scale published (anchor_join={tr.anchor_join} B, "
                     f"tol {tr.join_tol}) but ZERO BOOTSTACK-DEEP lines: the probe "
                     f"instrumented no frame that ran")
    elif tr.banner:
        lines.append("    no frame trace: this capture's probe build predates the "
                     "deepest-FRAME rows (2026-12-10)")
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


def _fixture_6144():
    """The 2026-12-04 stack-fix shape: control floors at 2440 B, HB's
    worst-of-all `stk=` at 2164 B because another task is now tightest. The
    later beats carry `stkslot=` — the name HB gained the same day — naming
    supervisor as the floor's owner."""
    return [
        "BOOTSTACK probe: control-task stack attribution "
        "(-DBOOTSTACK; not a dive image).",
        "BOOTSTACK-creator name=control stack=6144 ok=1 heap=215448",
        "BOOTSTACK t=324 cyc=1 tag=boot:entry hwm=4108 heap=266248 DROP MILE",
        "BOOTSTACK t=8299 cyc=3553 tag=aircal:gate hwm=2440 heap=188008 DROP",
        "BOOTSTACK t=20778 cyc=10000 tag=cycle:top hwm=2440 heap=188008 MILE",
        "HB st=0 c0=1558 c1=1561 c2=1558 fresh=111 vote=0.209 al=0x0000 pulses=0 "
        "stk=2628 u2stk=4380 worst=6 cfggen=1/1 railstate=0 rfires=0 rmiss=0 rmax=0 rblind=0",
        "HB st=0 c0=1558 c1=1561 c2=1558 fresh=111 vote=0.209 al=0x0000 pulses=0 "
        "stk=2164 u2stk=4136 worst=6 cfggen=1/1 railstate=0 rfires=0 rmiss=0 rmax=0 rblind=0 stkslot=supervisor",
    ]


def _names(checks):
    return {name: ok for name, ok, _ in checks}


def entry_line(tr, name):
    """floor_used as metered at the last sample of this site, or None."""
    hits = [d[4] for d in tr.deep if d[2] == name]
    return hits[-1] if hits else None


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
    expect("a control floor BELOW HB's worst-of-all floor reddens the join "
           "(impossible direction: the control task cannot be deeper than the "
           "published minimum over all tasks)",
           not _names(checks)["6 the probe's control floor is consistent with "
                             "HB's worst-of-all stk="])

    tr = _trace(_fixture())
    checks, _ = grade(tr)
    expect("floors equal to the byte — every capture before the 6144 B fix — pass",
           _names(checks)["6 the probe's control floor is consistent with "
                          "HB's worst-of-all stk="])

    # The legitimate other direction, witnessed 2026-12-04 after the control
    # stack went to 6144 B: control floors at 2440 B while HB's worst-of-all
    # sits at 2164 B because ANOTHER task is now tightest. That must PASS —
    # with a note — or the tool would misreport P21's own fix as a regression.
    tr2 = _trace(_fixture_6144())
    checks, table2 = grade(tr2)
    expect("an HB worst-of-all floor BELOW the control floor passes with a note "
           "(control is no longer the tightest task — that is the P21 fix)",
           _names(checks)["6 the probe's control floor is consistent with "
                          "HB's worst-of-all stk="]
           and any("tightest" in l for l in table2),
           str([n for n, ok, _ in checks if not ok]))
    expect("...and the note names the holder HB published, not just the depth",
           any("stkslot=supervisor" in l for l in table2), str(table2))

    # The name join, graded on its impossible case: a beat that NAMES control
    # publishes a reading of control's own watermark, and the watermark only
    # ever falls — a control-named 2164 B beside a 2440 B probe floor is one
    # reader lying about which task it watched. Equality is required exactly
    # where the beat says equality is real.
    bad = [l.replace("stkslot=supervisor", "stkslot=control")
           for l in _fixture_6144()]
    checks, _ = grade(_trace(bad))
    expect("a control-named beat reading below the control floor reddens the name join",
           not _names(checks)["6 and the beats naming their stk= holder agree "
                              "with the probe"])

    # Era discipline on the name: a capture with NO names (every file predating
    # the field) passes the name join with a loud note, and a straddled capture
    # counts its nameless beats instead of reading them as agreeable.
    checks, table3 = grade(_trace(_fixture()))
    expect("a pre-stkslot capture passes the name join but says it is ungradeable",
           _names(checks)["6 and the beats naming their stk= holder agree "
                          "with the probe"]
           and any("pre-stkslot" in l for l in table3), str(table3))
    # _fixture_6144 already straddles: its first beat predates the field, its
    # second names supervisor — the exact mid-soak reflash shape.
    checks, table4 = grade(_trace(_fixture_6144()))
    expect("a straddled capture counts its nameless beats out loud",
           any("no stkslot=" in l for l in table4), str(table4))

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

    # Replay's own trap, witnessed 2026-12-04: this tool writes each console
    # line twice — an echo with a `10:54:27.061 t+ 0.8s] [con] ` prefix and a
    # raw copy in the `# the staircase as graded` block. Replaying its own log
    # once parsed the echoes as silence (anchored regexes, four phantom FAILs);
    # parsing both copies invented a watermark RISE. A grader that fails on its
    # own witness is worse than no grader.
    import os
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as tf:
        tf.write("# bench_bootstack console=/dev/ttyUSB0 commands=1 start=now\n")
        for ln in _fixture():
            tf.write("10:00:00.000 t+  1.0s] [con] " + ln + "\n")
        tf.write("\n# the staircase as graded\n")
        for ln in _fixture():
            if ln.startswith("BOOTSTACK t=") or ln.startswith("HB st="):
                tf.write(ln + "\n")
        tpath = tf.name
    try:
        p = subprocess.run([sys.executable, __file__, "--replay", tpath],
                           capture_output=True, text=True)
        expect("replaying THIS tool's own double-written log re-grades green — "
               "no phantom silent boot, no invented RISE",
               p.returncode == 0,
               f"exit={p.returncode}\n" + "\n".join(
                   l for l in (p.stdout + p.stderr).splitlines() if "FAIL" in l))
    finally:
        os.unlink(tpath)

    # ---- §1 P21's residual rows (added 2026-12-10): the deepest FRAME.
    # A capture from today's probe build: the 6144 B shape, with the anchored
    # banner and a frame trace that reaches into CAL AIR's save-to-flash.
    def _fixture_deep(deep_lines=None, join=236, src="controlTask-anchor",
                      alloc=6144):
        out = []
        for ln in _fixture_6144():
            if ln.startswith("BOOTSTACK probe:"):
                out.append("BOOTSTACK probe: control-task stack attribution "
                           "(-DBOOTSTACK; not a dive image). anchor=0x3ffb9c10 "
                           f"alloc={alloc} B anchor_src={src} anchor_join={join} B "
                           "join_tol=512")
            else:
                out.append(ln)
        out.append("cal air: saved to flash — the next boot starts calibrated")
        for d in (deep_lines if deep_lines is not None else [
                "BOOTSTACK-DEEP t=338 cyc=0 site=probe:anchor used=40 "
                "floor_used=236 gap=196 NEW DOOR",
                "BOOTSTACK-DEEP t=339 cyc=0 site=boot:entry-0 used=44 "
                "floor_used=236 gap=192 ENTRY",
                "BOOTSTACK-DEEP t=345 cyc=0 site=boot:wdt-add used=44 "
                "floor_used=412 gap=368 NEW DOOR ENTRY",
                "BOOTSTACK-DEEP t=350 cyc=1 site=beat:boot:entry used=128 "
                "floor_used=412 gap=284",
                "BOOTSTACK-DEEP t=8299 cyc=3553 site=aircal:gate-print used=388 "
                "floor_used=460 gap=72 NEW DOOR",
                "BOOTSTACK-DEEP t=12040 cyc=5100 site=aircal:store-put used=412 "
                "floor_used=3704 gap=3292 NEW DOOR",
                "BOOTSTACK-DEEP t=13000 cyc=6000 site=numfmt:render used=500 "
                "floor_used=3704 gap=3204 NEW"]):
            out.append(d)
        return out

    checks, table5 = grade(_trace(_fixture_deep()))
    n5 = _names(checks)
    expect("a frame trace from today's probe passes every new row",
           all(ok for nm, ok in n5.items()
               if nm[:3] in ("8 t", "8 a", "9 t", "10 ", "11 ", "12 ")),
           str([nm for nm, ok in n5.items() if not ok]))
    expect("...and the table names the doorway and what stays unattributed",
           any("DOORWAY of the deepest chain: aircal:store-put" in l
               and "3292 B of frames below" in l for l in table5), str(table5))
    expect("...and the table decomposes the entry overhead out loud",
           any("ENTRY: probe:anchor floor_used=236 B" in l for l in table5), str(table5))
    expect("...and an old capture says so instead of passing quietly",
           any("predates the" in l for l in grade(_trace(_fixture_6144()))[1]))

    def bad_row(lines, name_part):
        c, _ = grade(_trace(lines))
        return not any(ok for nm, ok, _ in c if name_part in nm)

    # Replay has to survive the frame trace too: this tool writes the deep lines
    # twice, once as an echo with the timestamp prefix and once raw in the
    # `as graded` block. Same trap as the staircase, same fix, so grade it.
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as tf:
        tf.write("# bench_bootstack console=/dev/ttyUSB0 commands=1 start=now\n")
        for ln in _fixture_deep():
            tf.write("10:00:00.000 t+  1.0s] [con] " + ln + "\n")
        tf.write("\n# the staircase as graded\n")
        for ln in _fixture_deep():
            if ln.startswith("BOOTSTACK") or ln.startswith("HB st="):
                tf.write(ln + "\n")
        dpath = tf.name
    try:
        p = subprocess.run([sys.executable, __file__, "--replay", dpath],
                           capture_output=True, text=True)
        expect("a double-written FRAME trace replays green — no lost scale, no "
               "incoherent line",
               p.returncode == 0,
               f"exit={p.returncode}\n" + "\n".join(
                   l for l in (p.stdout + p.stderr).splitlines() if "FAIL" in l))
    finally:
        os.unlink(dpath)

    expect("an anchor the watermark cannot place inside the allocation reddens it",
           bad_row(_fixture_deep(join=9000), "8 the probe published"),
           "anchor_join=9000 B of a 6144 B stack was accepted as a depth scale")
    expect("an anchor the watermark cannot place at all (zero or negative) reddens it",
           bad_row(_fixture_deep(join=0), "8 the probe published")
           and bad_row(_fixture_deep(join=-40), "8 the probe published"))
    expect("an anchor taken any other way is refused by name",
           bad_row(_fixture_deep(src="estimate"), "8 the probe published"))
    expect("a probe whose alloc disagrees with the create site is refused",
           bad_row(_fixture_deep(alloc=4096), "8 the probe published"),
           "creator says 6144, probe says 4096, and the join was graded anyway")
    # The entry overhead is ~1/3 of this task's whole budget on 2026-12-10 metal;
    # a trace that does not meter it cannot blame the paths below it.
    noentry = [d for d in _fixture_deep() if "boot:wdt-add" not in d]
    expect("a trace that never meters the entry overhead reddens the decomposition row",
           bad_row(noentry, "8 and the entry overhead is metered"))
    scrambled = _fixture_deep().copy()
    scrambled[scrambled.index("BOOTSTACK-DEEP t=345 cyc=0 site=boot:wdt-add used=44 "
                              "floor_used=412 gap=368 NEW DOOR ENTRY")] = (
        "BOOTSTACK-DEEP t=345 cyc=0 site=boot:wdt-add used=44 floor_used=100 "
        "gap=56 ENTRY")
    expect("an entry decomposition that runs BACKWARD (usage shrinking) reddens it",
           bad_row(scrambled, "8 and the entry overhead is metered"))
    # A capture whose only frame samples are cycle-top baselines carries command
    # traffic, so the deep branches DID run — the probe just never looked inside
    # them. That is a reading nobody should be allowed to grade as an answer, and
    # it reddens three rows at once: the trace cannot claim a branch (9), cannot
    # name a doorway (10), and its doorway no longer sits at the floor the
    # staircase metered (12).
    toponly = [d for d in _fixture_deep()
               if not (d.startswith("BOOTSTACK-DEEP") and "site=beat:" not in d)]
    expect("a boot that only ever sampled the cycle top cannot answer the frame question",
           bad_row(toponly, "9 the frame trace reached inside"))
    expect("a cycle-top baseline can never own the doorway",
           bad_row(toponly, "10 the deepest chain has a doorway"))
    # A doorway outside the published tag vocabulary is a line this build did not
    # instrument, so it cannot carry the attribution either.
    stray = _fixture_deep() + ["BOOTSTACK-DEEP t=13100 cyc=5300 site=vendor-vsnprintf "
                               "used=3900 floor_used=5200 gap=1300 NEW DOOR"]
    expect("a deep line this build did not instrument cannot own the doorway",
           bad_row(stray, "10 the deepest chain has a doorway"),
           "an unknown site name took the doorway attribution")
    expect("a doorway sampled at a different floor than the staircase metered reddens",
           bad_row(stray, "12 the doorway was sampled"),
           "the frame trace and the watermark described different machines and the "
           "run still went green")
    # Ties are decided, not left to log order: the cycle-top baseline is sampled
    # AFTER the path it brackets, so a named site at the same floor owns the
    # doorway even when the baseline was printed first.
    tie = []
    for ln in _fixture_deep():
        if "aircal:store-put" in ln:
            tie.append("BOOTSTACK-DEEP t=12039 cyc=5099 site=beat:aircal:save-flash "
                       "used=128 floor_used=3704 gap=3576")
        tie.append(ln)
    checks, _ = grade(_trace(tie))
    expect("a cycle-top baseline at the same floor cannot steal the doorway from a "
           "named site",
           all(ok for nm, ok in _names(checks).items()
               if nm.startswith("10 the deepest chain")),
           str([nm for nm, ok in _names(checks).items() if not ok and nm.startswith("10")]))
    badline = _fixture_deep() + ["BOOTSTACK-DEEP t=13000 cyc=5200 site=numfmt:render "
                                 "used=5000 floor_used=120 gap=-4880 BAD-PROBE-LIES"]
    expect("the tracker's own impossible reading reddens the run",
           bad_row(badline, "11 no deep line is an impossible"))
    incoh = _fixture_deep() + ["BOOTSTACK-DEEP t=13000 cyc=5200 site=numfmt:render "
                               "used=5000 floor_used=120 gap=-4880"]
    expect("an unlabelled incoherent deep line is still caught by the grader",
           bad_row(incoh, "11 and every deep line is self-coherent"))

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
                         "in the gate, CHECK before any calibration (the pre-dive "
                         "refusal path), CAL AIR after the gate (the flash save), "
                         "CHECK again. Off by default so the attribution run adds no "
                         "traffic of its own.")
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
        ts_prefix = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d{3} t\+\s*[\d.]+s\] ")
        seen = set()
        with open(args.log, errors="replace") as f:
            for ln in f:
                ln = ln.strip()
                if ln.startswith("#") or ln.startswith("[hs] "):
                    continue      # annotations and handset replies are not evidence
                # The live run writes each console line as an echo with a
                # `10:54:27.061 t+ 0.8s] [con] ` prefix, and ALSO re-writes
                # every BOOTSTACK/HB sample raw under `# the staircase as
                # graded`. Every parse regex here is anchored, so an unstripped
                # echo parses as nothing (that mistake graded a live-green boot
                # as four phantom FAILs), and parsing both copies invents a
                # watermark RISE — the staircase block repeats the early high
                # samples after the late low ones. Strip, then dedupe.
                ln = ts_prefix.sub("", ln)
                if ln.startswith("[con] "):
                    ln = ln[6:]
                if ln in seen:
                    continue
                seen.add(ln)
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
            elif el >= 12.0 and "precheck" not in asked:
                # Added 2026-12-10 for the deepest-FRAME leg: the pre-dive refusal
                # sites only run when the walk FAILS, and the surest failure on this
                # bench is the calibration step of a boot that has not been asked
                # `CAL AIR` yet. So CHECK goes off BEFORE the calibration, not after.
                asked.add("precheck")
                emit("--- CHECK before any calibration (the pre-dive refusal path)")
                ask("CHECK")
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
        # The frame trace too: a replay of this file must be able to re-grade the
        # deepest-FRAME rows, not just the staircase.
        for t_ms, cyc, site, used, fl, gap, flags in tr.deep:
            log.write(f"BOOTSTACK-DEEP t={t_ms} cyc={cyc} site={site} used={used} "
                      f"floor_used={fl} gap={gap} {flags}\n")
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
