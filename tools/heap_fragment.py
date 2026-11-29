#!/usr/bin/env python3
"""heap_fragment.py — docs/REVIEW.md §1 P13: WHERE a flood's fragmentation lives,
and whether it unwinds.

Why this tool exists
--------------------
§1 P12 put four memory fields on the `HB` beat (`heap= heapmin= heapbig= expref=`)
and `GET HEAP` on both transports; §1 P15 appended `expab=` — the download
streams the board cut after their 200 — and made the export block a ruler no
route allocates. Every beat grade here carries both counters. The first afternoon they ran, the number they
produced raised a new question rather than answering the old one: a board with
162 228 B free and 36 852 B in its biggest contiguous block refused both web
export routes, which malloc one 65 536 B block (`kExportBlock`,
`src/comms/heapwatch.h`). And the block's behaviour was not consistent from boot
to boot — in one boot it recovered to 81 908 while the flood was still running;
ten minutes later the same boot sat at 31 732-36 852 for a full minute; in
another boot it crossed the 65 536 line five times inside one 40 s flood
(§1 P13's table, from `logs/p12_storm_8c_*.log` and
`logs/p12_webprobe_pairing_*.log`).

The candidate causes are separable **by measurement**, which is what this tool
does. It runs the same boot through five labelled phases and reports `heapbig`
per phase:

    idle      AP up, no client requests.      the block a boot has before anything
                                              asks for it — the baseline every
                                              later claim is measured against
    flood     web_storm-shaped load.          does the load fragment it at all
    after     load stops, AP still up.        does it unwind on its own
    ap-down   `WIFI OFF` on the handset link. do the radio/AsyncTCP structures
                                              still hold the fragments
    ap-up     `WIFI ON` restores it.          and the answer must survive the
                                              radio coming back

Those five phases answer §1 P13's four questions — is the block already low
before anyone asks, does the load take it under the ruler, does it come back when
the load stops, and do the radio's structures hold what is left — with `ap-up`
added because an answer that only holds while the radio is off is a different
answer.

What the tool claims, and what it refuses to claim
--------------------------------------------------
The graded checks are about **the leg and the contract**, not about the finding:
every phase actually sampled beats, one boot covers the whole leg (`smp=` is
monotone), `heapbig <= heap` in every beat, the per-boot refusal counter never
falls, the flood actually reached the board, the console saw the radio actually
move **and the `ap-down` window lies between the console's own two radio lines**
(a `WIFI OFF` the firmware never honoured otherwise reads as "the access point
went down and the block came back"), the firmware's own `GET WIFI` answers `on=0`
at those edges — the same fact from the other transport — the ruler is the
firmware's own `kExportBlock` rather than a remembered 64 KB, and the firmware's
refusal count still matches the 503s the clients were given (`refusal_pairing`,
the same three states `web_storm.py` grades — one fact, two counters, and they
must agree here too).

A phase's **minimum** and the state its **last four beats ended in** are carried
separately and answer different questions: the minimum says what happened inside
the window, the tail says what the next phase starts from. The unwind answer and
both AP answers are keyed on the tail. That distinction was earned, not designed
in: the first cut keyed all of them on the minimum, and leg D's own report printed
"still under the ruler with no client connected" eleven lines below its own
`after:end` read of 86 004 (docs/REVIEW.md §5).

The finding itself is printed as four **answers**, each either a sentence the
phase numbers support or `NOT EVALUATED` with the reason. A measurement leg that
reports PASS for "the sockets hold the fragments" would be a claim about
AsyncTCP's internals; this tool says which of its numbers moved, and leaves the
mechanism to the reader. Three limits of the instrument are printed rather than
graded, because they are about what a beat can see:

* a beat is a 5 s sample. A refusal that happened while every beat in that phase
  read a block >= the ruler means the beat missed the low moment — or that the
  block `heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT)` reports is not the
  block the route's `malloc` actually needed. Both are possibilities, and the
  tool says so instead of grading either.
* `heapbig` is per capability set. Fragments held by allocations from another
  capability set are invisible to it, so "the AP went down and the block did not
  move" does not by itself say the sockets are innocent.

Run it
------
    ~/.platformio/penv/bin/python tools/heap_fragment.py \
        --console /dev/ttyUSB0 --handset /dev/ttyACM1 \
        --nmcli-profile ESP-CCR-3828 --log logs/p13_fragment_YYYYMMDD.log

Opening the console port MAY pulse a reset on this bench's CP2102 (BENCH.md, C1) —
one run pulsed it, the next attached to a board already two hours into a boot — so
the leg does not assume either way. It waits for the first beat carrying a heap
tail, records its `smp=`, and reddens if `smp=` ever falls: the counters are per
boot, so a phase before the fall and a phase after it are different machines. The
capture is flushed at every phase boundary and on the exit path, because `logs/`
is the only witness a five-minute run leaves behind.

    ~/.platformio/penv/bin/python tools/heap_fragment.py --selftest

grades the phase table, the four answers and the refusal pairing against planted
beat sequences — including the shapes of the real logs above, and the six ways
this leg lies: a flood that never reached the board, a phase with no beats, a
phase with exactly one, a boot that started mid-leg, a radio the console never
saw move, and a refusal count that agrees with nothing on the wire. It also scans
its own source, because a grader that is computed and never printed, or a phase
whose window flag was renamed out of the driver, passes silently otherwise.
"""

from __future__ import annotations

import argparse
import re
import sys
import threading
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# One copy of the heap contract and one copy of the ruler (docs/REVIEW.md §1 P12):
# hw_accept.py owns the `HB` heap-tail regex and reads kExportBlock out of
# src/comms/heapwatch.h. Retyping either here is how three tools drift into three
# different wire formats — the §1 P12 finding, one level up.
from hw_accept import HB_HEAP_RE, HB_RE, FIRMWARE_EXPORT_BLOCK  # noqa: E402
# The flood is web_storm.py's flood: same clients, same paths, same shape-derived
# floor. A second flood implementation here would measure a second thing.
from web_storm import (  # noqa: E402
    PATHS,
    expected_requests,
    flood_one,
    hold_half_open,
    min_ok_default,
    rejoin,
    wait_for_server,
)

# `smp=` is the boot test: it is a monotone per-boot counter, so a fall is a boot.
# c0=/c1=/c2= are per-window loop counts and cannot witness a boot (BENCH.md,
# "a warning about the address").
HB_SMP_RE = re.compile(r"\bsmp=(\d+)\b")

# Radio bookkeeping words, from the same console the beats come from.
RADIO_DOWN_RE = re.compile(r"^wifi: radio down")
RADIO_UP_RE = re.compile(r"^wifi: radio up")
WIFI_LINE = re.compile(r"^WIFI,(\d),(\d+),(\d+)(?:,(\d+))?")

PHASES = ("idle", "flood", "after", "ap-down", "ap-up")

# The three phases whose window is not just a wait: the load starts, the radio
# goes down, the radio comes back. A phase that loses its action silently turns
# into a wait, and the table then reports an idle board under a real label.
PHASES_WITH_ACTION = ("flood", "ap-down", "ap-up")

# Which flag sets each phase's window. `flood` keeps web_storm's name, `--seconds`,
# because the flood window is the same lever in both tools and a reader comparing
# the two runs should see the same word.
PHASE_ARG = {"idle": "idle", "flood": "seconds", "after": "after",
             "ap-down": "ap_down", "ap-up": "ap_up"}

# A phase needs this many beats before any claim is made about it: one beat is a
# point, and §1 P13's whole problem is that a point cannot say what happened
# between beats.
MIN_BEATS = 2

# How many of a phase's last beats say what state the phase ENDED in. Four is
# roughly one beat period of samples: enough that a single 5 s sample cannot flip
# a "still under the ruler" answer, short enough that it is still the state the
# next phase starts from.
TAIL_BEATS = 4


class Beat:
    """One `HB` line's worth of memory telemetry, tagged with its phase."""

    __slots__ = ("phase", "t", "smp", "free", "floor", "block", "ref", "ab")

    def __init__(self, phase, t, smp, free, floor, block, ref, ab=None):
        self.phase, self.t, self.smp = phase, t, smp
        self.free, self.floor, self.block, self.ref = free, floor, block, ref
        # `ab` is the §1 P15 expab= field: streams cut after the 200. None means
        # the beat predates that flash — unknown, NOT zero.
        self.ab = ab

    def __repr__(self):
        return (f"Beat({self.phase}, smp={self.smp}, free={self.free}, "
                f"floor={self.floor}, block={self.block}, ref={self.ref}, "
                f"ab={self.ab})")


class BeatReader(threading.Thread):
    """Reads the controller console and keeps every heap beat with its phase.

    The phase is whatever the leg was doing when the line arrived — the beat is
    the machine's clock, not the tool's, so a beat that lands 200 ms after a
    phase boundary belongs to the new phase and that is what gets recorded.
    """

    def __init__(self, port: str, log: list[str]):
        super().__init__(daemon=True)
        self.port, self.log = port, log
        self.beats: list[Beat] = []
        self.radio_events: list[str] = []
        self.boot_banner = 0
        self.error: str | None = None
        self.phase = "pre"
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        try:
            import serial   # pyserial, from the PlatformIO venv
        except ImportError:
            self.error = "pyserial not installed; use ~/.platformio/penv/bin/python"
            return
        try:
            ser = serial.Serial(self.port, 115200, timeout=0.5)
        except OSError as e:
            self.error = f"cannot open {self.port}: {e}"
            return
        t0 = time.monotonic()
        buf = b""
        try:
            while not self._stop.is_set():
                chunk = ser.read(256)
                if not chunk:
                    continue
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    stamp = f"[{time.monotonic() - t0:7.2f}s]"
                    self.log.append(f"{stamp} << {line}")
                    if RADIO_DOWN_RE.match(line) or RADIO_UP_RE.match(line):
                        self.radio_events.append(f"{stamp} {line}")
                    if "boot ===" in line:
                        self.boot_banner += 1
                    if not HB_RE.match(line):
                        continue
                    smp = HB_SMP_RE.search(line)
                    heap = HB_HEAP_RE.search(line)
                    if not smp or not heap:
                        # A beat with no heap tail is an image from before §1 P12;
                        # it says nothing about memory and must not be counted as
                        # if it said zero.
                        continue
                    # Same clock as the stamps on the lines above, not raw monotonic. The
                    # first leg run with the radio-window check (F, 2026-11-29)
                    # caught this by reddening: 14 beats stamped at 118 548 s
                    # against a console radio line stamped at 286 s — two clocks
                    # in one file — and the AP answers correctly declined to
                    # answer from them.
                    g = heap.groups()
                    self.beats.append(Beat(self.phase, time.monotonic() - t0,
                                           int(smp.group(1)),
                                           *[int(x) if x is not None else None
                                             for x in g]))
        finally:
            ser.close()


class Handset:
    """UART2 session for the radio words and the cross-transport `GET HEAP`.

    Reuses hw_accept's session helpers on purpose: opening this port resets the
    S3 bridge, and the boot noise has to be drained before the first command or
    an answer is read out of the reset. The AP is taken down and back up HERE,
    over the wired link, because the radio is what is being tested — and the
    console is a monitor, not a command surface: the firmware reads commands on
    UART2 and over the web, never on the USB serial console.
    """

    def __init__(self, port: str, baud: int, log: list[str],
                 on_exit=None):
        self.port, self.baud, self.log = port, baud, log
        self.on_exit = on_exit
        # Set when the leg has taken the radio down. A leg that raises between
        # `WIFI OFF` and `WIFI ON` must not leave the board unreachable: the next
        # operator's first command would be against an access point nobody brought
        # back up, and that reads as a firmware fault.
        self.radio_down = False
        self.ser = None

    def __enter__(self):
        from hw_accept import _handset_session   # the proven open-and-drain
        self.ser = _handset_session(self.port, self.baud, 1.5, self.log)
        return self

    def __exit__(self, *exc):
        if self.ser:
            try:
                self.ser.close()
            except OSError:
                pass
        # Runs on the exception path too, which is the point: the capture is the
        # witness, and the phase that raised is the one worth reading.
        if self.on_exit:
            self.on_exit()
        return False

    def ask(self, cmd: str, window: float = 2.0) -> list[str]:
        from hw_accept import _ask
        return _ask(self.ser, self.log, cmd, window)

    def wifi_state(self) -> tuple[int, int, int] | None:
        """`WIFI,<on>,<held_by>,<idle_left_s>[,<stations>]` -> (on, held, stations)."""
        for l in self.ask("GET WIFI"):
            m = WIFI_LINE.match(l)
            if m:
                return (int(m.group(1)), int(m.group(2)),
                        int(m.group(4) or 0) if m.group(4) else 0)
        return None

    def heap(self) -> tuple[int, int, int, int] | None:
        """`GET HEAP` on the wired link: the same counters as the console beat.
        Six fields since §1 P15 (free/floor/block/refusals/aborts); the old
        five-field answer is not accepted — a transport still answering it is
        the shape difference the cross-transport join exists to catch."""
        for l in self.ask("GET HEAP"):
            if l.startswith("HEAP,"):
                f = l.split(",")
                if len(f) == 6 and all(x.isdigit() for x in f[1:]):
                    return tuple(int(x) for x in f[1:])
        return None


def phase_table(beats: list[Beat], ruler: int | None) -> list[dict]:
    """Per-phase summary. Thin phases are reported as thin, not as zeros.

    `ref_delta` is the per-boot refusal counter's movement inside the phase — the
    §1 P12 counter, which never falls and restarts at a boot, so a fall is a boot
    and is graded, not folded into a delta.
    """
    out = []
    by_phase: dict[str, list[Beat]] = {}
    for b in beats:
        by_phase.setdefault(b.phase, []).append(b)
    prev_ref = None
    for name in PHASES:
        rows = by_phase.get(name, [])
        if not rows:
            out.append({"phase": name, "beats": 0, "free": None, "floor": None,
                        "block_min": None, "block_max": None, "block_last": None,
                        "tail_beats": 0, "tail_max": None, "ref_delta": None,
                        "under_ruler": None, "tail_under_ruler": None,
                        "prev_ref": prev_ref})
            continue
        # The counter is per boot and monotone, so the phase's movement is its
        # last beat minus the beat before the phase started (carried in prev_ref).
        first_ref = rows[0].ref if prev_ref is None else prev_ref
        last_ref = max(r.ref for r in rows)
        # The phase's ENDING state, separately from its extremes. A phase's
        # minimum says what happened inside the window; what the block was when
        # the window closed is what the next phase starts from, and Q2 and Q3 are
        # questions about that. Measured on this bench, 2026-11-29, leg D:
        # `after` dipped to 61 428 and spent its last twelve beats at 86 004, so
        # "still under the ruler with no client connected" and "the AP down gave
        # it back" were both false as printed — the block was already back before
        # anyone touched the radio. Four beats, not one, so a single sample
        # cannot flip an answer.
        ordered = sorted(rows, key=lambda r: r.t)
        tail = ordered[-TAIL_BEATS:]
        tail_max = max(r.block for r in tail)
        d = {"phase": name,
             "beats": len(rows),
             "free": min(r.free for r in rows),
             "floor": min(r.floor for r in rows),
             "block_min": min(r.block for r in rows),
             "block_max": max(r.block for r in rows),
             "block_last": ordered[-1].block,
             "tail_beats": len(tail),
             "tail_max": tail_max,
             "ref_delta": last_ref - first_ref,
             "under_ruler": (bool(ruler) and min(r.block for r in rows) < ruler),
             "tail_under_ruler": (bool(ruler) and tail_max < ruler),
             "prev_ref": prev_ref}
        prev_ref = max(r.ref for r in rows)
        out.append(d)
    return out


def flood_delivered(counts: Counter | None, clients: int, seconds: float,
                    min_ok: int | None = None,
                    rejoins: int = 0) -> tuple[bool | None, str]:
    """Did the load actually reach the board? Three states: True, False, or None
    when the flood was never run — or when the bench's own radio was re-armed
    inside the window, which makes the window a mixture of two benches.

    This is graded BEFORE any phase answer, because of the case this bench
    produced by accident on 2026-11-29: `logs/p12_storm_8c_c_20261129.log` — 16 ×
    EHOSTUNREACH, 4 answers in 40 s, and a block steady at 73 716 for ten beats.
    A phase labelled "flood" that measured an idle board is the easiest false
    answer in this leg, and it points at the bench's radio, not the firmware.
    """
    if counts is None:
        return (None, "no flood counters: the flood phase was not run")
    answered = sum(v for k, v in counts.items() if k.startswith("answered-"))
    attempted = sum(v for k, v in counts.items()
                    if k not in ("bytes", "socket-closed", "socket-held-open"))
    floor = min_ok_default(clients, seconds) if min_ok is None else min_ok
    unreachable = sum(v for k, v in counts.items()
                      if k.startswith(("connect-EHOSTUNREACH", "connect-ENETUNREACH")))
    if unreachable:
        # Measured on this bench on 2026-11-29: at 12 clients + 160 half-open the
        # board's AP dropped the bench's own station partway into the window
        # (logs/p13_fragment_20261129_b.log: 368 x EHOSTUNREACH after a clean
        # start; logs/p13_fragment_20261129_c.log: 24, and the watcher re-armed it).
        # The question this check asks is "did the load reach the BOARD", so it is
        # keyed on the same shape-derived floor as everything else — web_storm's
        # words for that floor are "its only job is to catch the run that reached
        # nobody". A window that answered the floor's worth of requests reached the
        # board even if part of it could not route; a window that did not is the
        # phase-that-measured-an-idle-board, whatever the errno names were.
        verdict = answered >= floor
        return (verdict,
                f"{answered} answered of {attempted} attempts (floor {floor}, "
                f"~{expected_requests(clients, seconds):.0f} attempts this shape can "
                f"make); {unreachable} connects failed with EHOSTUNREACH / ENETUNREACH"
                + (f" and the bench's radio was re-armed {rejoins} time(s) inside the "
                   "window" if rejoins else "")
                + (" — the load landed, and the bench's station being dropped under "
                   "this shape is itself worth reading" if verdict else
                   ": the flood phase measured an idle board (the shape of "
                   "logs/p12_storm_8c_c_20261129.log)"))
    return (answered >= floor,
            f"{answered} answered of {attempted} attempts (floor {floor}, "
            f"~{expected_requests(clients, seconds):.0f} attempts this shape "
            f"can make)")


STAMP_RE = re.compile(r"^\[\s*([\d.]+)s\]")


def radio_windows(radio: list[str]) -> tuple[float | None, float | None]:
    """The console's own down/up timestamps, in the same clock as the beats.

    The stamps come from the same monotonic zero the beats are stamped with
    (BeatReader.run), so they are comparable with Beat.t.
    """
    down_t = up_t = None
    for line in radio:
        m = STAMP_RE.match(line)
        if not m:
            continue
        t = float(m.group(1))
        if down_t is None and "radio down" in line:
            down_t = t
        elif down_t is not None and up_t is None and "radio up" in line:
            up_t = t
    return down_t, up_t


def radio_aligned(table: list[dict], beats: list[Beat],
                  radio: list[str]) -> tuple[bool | None, str]:
    """Are the beats the AP answers compare beats taken in the state named?

    Check 7 in grade_leg only says the radio went down and came back somewhere in
    the capture. Q3 and Q4 compare an `after` window with an `ap-down` window, so
    the ap-down beats have to lie between the console's two lines. A leg whose
    `WIFI OFF` was ignored — sent, never honoured, the radio up the whole time —
    otherwise reads as "the access point went down and the block came back".
    """
    down_t, up_t = radio_windows(radio)
    if down_t is None or up_t is None:
        return (None, "the console never reported both radio lines, so no window "
                      "can be placed against them")
    by_phase: dict[str, list[Beat]] = {}
    for b in beats:
        by_phase.setdefault(b.phase, []).append(b)
    down_rows = sorted(by_phase.get("ap-down", []), key=lambda r: r.t)
    up_rows = sorted(by_phase.get("ap-up", []), key=lambda r: r.t)
    in_window = [r for r in down_rows if down_t <= r.t <= up_t]
    early = [r.t for r in down_rows if r.t < down_t]
    after_up = [r.t for r in down_rows if r.t > up_t]
    up_after = [r for r in up_rows if r.t >= up_t]
    ok = len(in_window) >= MIN_BEATS and not after_up and len(up_after) >= MIN_BEATS
    detail = (f"console says down at {down_t:.2f}s, up at {up_t:.2f}s; "
              f"{len(in_window)}/{len(down_rows)} ap-down beats inside that window "
              f"({len(early)} before the console's own radio-down line, which is "
              "the command taking effect, and "
              f"{len(after_up)} after the radio-up line), "
              f"{len(up_after)}/{len(up_rows)} ap-up beats after the radio came back")
    if not ok:
        detail += (" — the phases do not line up with the radio state"
                   + (f" (ap-down beats taken with the radio back up: "
                      f"{after_up[:4]})" if after_up else "")
                   + ": the block numbers the AP answers compare were not all "
                   "taken in the state their phase names")
    return ok, detail


def grade_leg(table: list[dict], beats: list[Beat], ruler: int | None,
              counts: Counter | None, clients: int, seconds: float,
              radio: list[str], min_ok: int | None = None,
              rejoins: int = 0, edges: list[tuple] = ()) -> list[tuple[str, bool | None, str]]:
    """The leg's own validity. Nothing here is a claim about fragmentation."""
    checks: list[tuple[str, bool | None, str]] = []

    # 1. The ruler must be the firmware's number. Without it there is no
    # threshold and every "under the ruler" answer is meaningless.
    checks.append(("the export block is readable out of src/comms/heapwatch.h",
                   bool(ruler), f"kExportBlock = {ruler}"
                   if ruler else "cannot read the constant: the phases would be "
                   "graded against a number this tool invented"))

    # 2. One boot for the whole leg. `smp=` is monotone within a boot.
    falls = [(a.smp, b.smp) for a, b in zip(beats, beats[1:]) if b.smp < a.smp]
    checks.append(("one boot covers the leg (smp= never falls)", not falls,
                   f"{len(beats)} beats, smp={beats[0].smp}..{beats[-1].smp}"
                   if beats else "no beats at all"
                   if not beats else f"the board rebooted mid-leg: {falls}. "
                   "The counters are per boot, so a phase before the fall and a "
                   "phase after it are different machines"))

    # 3. The firmware's own fields must not contradict each other.
    impossible = [(b.phase, b.block, b.free) for b in beats if b.block > b.free]
    checks.append(("heapbig <= heap in every beat", not impossible,
                   f"impossible beats: {impossible[:4]}" if impossible
                   else f"{len(beats)} beats checked"))

    # 4. The refusal counter is per boot and monotone; a fall is a boot or a bug.
    down = [(a.ref, b.ref) for a, b in zip(beats, beats[1:]) if b.ref < a.ref]
    checks.append(("expref= never falls", not down,
                   f"the counter moved backwards: {down[:4]}" if down
                   else f"max seen {max((b.ref for b in beats), default=0)}"))

    # 4b. Same rule for the §1 P15 counter. A leg across that flash carries the
    # field only from the P15 beats on: those before it are None — unknown — and
    # the grade says the field is absent rather than inventing a zero.
    abs_seen = [b.ab for b in beats if b.ab is not None]
    if not abs_seen:
        checks.append(("expab= never falls", None,
                       "no beat carried expab=: a download the board cut "
                       "mid-stream is unmeasurable in a pre-§1 P15 capture"))
    else:
        down_ab = [(a.ab, b.ab) for a, b in zip(beats, beats[1:])
                   if a.ab is not None and b.ab is not None and b.ab < a.ab]
        checks.append(("expab= never falls", not down_ab,
                       f"the cut-stream counter moved backwards: {down_ab[:4]} — "
                       "it is per boot and monotone" if down_ab
                       else f"max seen {max(abs_seen)}, over "
                            f"{len(abs_seen)} beats carrying the field"))

    # 5. Every phase sampled. A phase with no beats cannot be compared, and the
    # honest outcome is NOT EVALUATED for the answers that need it — but the leg
    # itself is wrong if a phase was asked for and never produced a beat.
    thin = [d["phase"] for d in table if d["beats"] < MIN_BEATS]
    checks.append((f"every phase has >= {MIN_BEATS} heap beats", not thin,
                   f"thin phases: {thin or 'none'}" +
                   ("" if not thin else " — a phase with one beat is a point, and "
                    "a point cannot say what happened between beats")))

    # 6. The flood must have reached the board. This is the case the §1 P12 logs
    # produced by accident (logs/p12_storm_8c_c_20261129.log: 16 x EHOSTUNREACH,
    # the block steady at 73 716 for ten beats): a phase that measures an idle
    # board labelled "flood" is the easiest false answer in this leg.
    # 6. The flood must have reached the board — see flood_delivered's docstring:
    # a phase labelled "flood" that measured an idle board is the easiest false
    # answer in this leg, and this bench produced exactly that by accident.
    delivered, detail = flood_delivered(counts, clients, seconds, min_ok, rejoins)
    checks.append(("the flood actually reached the controller", delivered, detail))

    # 7. The radio actually went down and came back, in the words the firmware
    # used. "I sent WIFI OFF" is not the same fact as "the radio went down".
    checks.append(("the console saw the radio go down and come back",
                   any("radio down" in l for l in radio)
                   and any("radio up" in l for l in radio),
                   f"radio lines: {radio[:4] or 'none'}"))

    # 8. And the windows have to be where the console says they are. Without this,
    # a `WIFI OFF` the firmware never honoured reads as "the access point went down
    # and the block came back" — the same pair of facts §1 P11 spent a round on
    # ("the socket closed" is not "the connection ended"), one level up.
    aligned, adetail = radio_aligned(table, beats, radio)
    checks.append(("the ap-down window lies between the console's own radio lines",
                   aligned, adetail))

    # 9. The firmware's own answer on the wired link, as a second witness that the
    # access point was really down: `WIFI,<on>,` reads 0 through the ap-down window
    # and 1 again at ap-up (measured on the bench 2026-11-29, leg D: `WIFI,0,1,0,0`
    # at 291.57 s and 355.76 s, `WIFI,1,0,600,1` from 369.31 s). Two statements
    # about the radio, from two transports, because Q3 rests on the radio state.
    down_w = [w for n, _h, w in edges if n.startswith("ap-down")]
    up_w = [w for n, _h, w in edges if n.startswith("ap-up")]
    wifi_ok: bool | None
    if not down_w or not up_w or any(w is None for w in down_w + up_w):
        wifi_ok = None
        wdetail = f"ap-down edge reads {down_w}, ap-up edge reads {up_w}: the wired " \
                  "link did not answer the question"
    else:
        wifi_ok = all(w[0] == 0 for w in down_w) and all(w[0] == 1 for w in up_w)
        wdetail = (f"GET WIFI says on=" +
                   f"{[w[0] for w in down_w]} through ap-down, "
                   f"{[w[0] for w in up_w]} at ap-up, with "
                   f"{[w[2] for w in down_w]} stations associated while it was down"
                   + ("" if wifi_ok else ": the firmware says the access point was "
                      "up during the phase labelled ap-down"))
    checks.append(("the wired link's own WIFI line says the access point went down",
                   wifi_ok, wdetail))
    return checks


def answer_fragmenting(table: list[dict], flood_ok: bool) -> tuple[str, str]:
    """Q1: is the LOAD what takes the block under the ruler?"""
    idle = next(d for d in table if d["phase"] == "idle")
    flood = next(d for d in table if d["phase"] == "flood")
    if idle["beats"] < MIN_BEATS or flood["beats"] < MIN_BEATS or not flood_ok:
        return ("NOT EVALUATED",
                f"idle {idle['beats']} beats, flood {flood['beats']} beats, flood "
                f"landed={flood_ok}: the comparison needs both phases sampled and "
                "the load actually delivered")
    if idle["under_ruler"]:
        return ("NO",
                f"the block was already under the ruler before any client asked "
                f"for anything (idle min {idle['block_min']}): this boot's layout, "
                "not the flood")
    if flood["under_ruler"]:
        return ("YES",
                f"idle min {idle['block_min']} -> flood min {flood['block_min']}, "
                f"with the routes asking for their block in one allocation")
    return ("NO", f"the load never took the block under the ruler "
            f"(flood min {flood['block_min']})")


def answer_relaxing(table: list[dict], flood_ok: bool) -> tuple[str, str]:
    """Q2: does it unwind on its own once the load stops?

    Keyed on how the `after` window ENDED, not on its lowest sample. "Does it
    unwind" is a question about the state once the load has stopped, and a phase
    minimum can sit under the ruler while the whole tail of the window is above
    it — that is a block that unwound slowly, which is the opposite answer. The
    2026-11-29 legs had both shapes: leg D (`logs/p13_fragment_20261129_d.log`)
    dipped to 61 428 and spent its last twelve `after` beats at 86 004; leg B
    (`..._b.log`) stayed pinned at 42 996-47 092 for the whole window.
    """
    flood = next(d for d in table if d["phase"] == "flood")
    after = next(d for d in table if d["phase"] == "after")
    if flood["beats"] < MIN_BEATS or after["beats"] < MIN_BEATS or not flood_ok:
        return ("NOT EVALUATED",
                f"flood {flood['beats']} beats, after {after['beats']} beats")
    if not flood["under_ruler"]:
        return ("NOT EVALUATED",
                f"the flood never went under the ruler (min "
                f"{flood['block_min']}), so there is nothing to unwind")
    if not after["tail_under_ruler"]:
        return ("YES", f"the last {after['tail_beats']} beats with no client "
                       f"connected are back over the ruler (tail max "
                       f"{after['tail_max']}, last beat {after['block_last']}); it "
                       f"dipped to {after['block_min']} inside the window")
    return ("NO", f"still under the ruler with no client connected: the last "
            f"{after['tail_beats']} beats read up to {after['tail_max']}, the "
            f"window's min was {after['block_min']} over {after['beats']} beats")


def answer_sockets(table: list[dict], flood_ok: bool,
                   radio_ok: bool) -> tuple[bool | None, str]:
    """Q3: does taking the radio down give the block back?

    Three-state in the same shape as the other answers: True = the numbers say
    the radio/socket side was holding it, False = they say it was not, None = the
    phases needed do not support an answer.

    Unlike Q1 and Q2 this one does NOT require the load claim to have graded: it
    asks what the radio state does to a low block, and a low block is a state of
    the machine whether or not this leg proved who made it. When the load did not
    grade, the answer says so, because "the AP went down and the block came back"
    is a fact about the state, and "the flood made that state" is not.

    What it does require is that the block was still low WHEN THE RADIO WENT DOWN,
    measured from the end of the `after` window rather than its minimum, and that
    the beats being compared were really taken with the radio down (`radio_ok`,
    graded from the console's own words by radio_aligned). Leg D on 2026-11-29 is
    the case the first of those catches: `after` min 61 428, but its last twelve
    beats read 86 004 — the block was already back over the ruler before anyone
    sent `WIFI OFF`, so the radio phase had nothing to give back.
    """
    after = next(d for d in table if d["phase"] == "after")
    down = next(d for d in table if d["phase"] == "ap-down")
    up = next(d for d in table if d["phase"] == "ap-up")
    if after["beats"] < MIN_BEATS or down["beats"] < MIN_BEATS or up["beats"] < MIN_BEATS:
        return (None, f"after {after['beats']}, ap-down {down['beats']}, ap-up "
                      f"{up['beats']} beats")
    if not radio_ok:
        return (None, "the beats the phases compare are not beats taken in the "
                      "state their phase names: the console's own radio lines do "
                      "not bracket the ap-down window (see the leg-validity check)")
    caveat = "" if flood_ok else ("; the load claim did not grade in this leg, so "
                                  "what made this low block is unattributed")
    if not after["tail_under_ruler"]:
        return (None, f"the block was already over the ruler when the radio went "
                      f"down (last {after['tail_beats']} beats of `after` read up "
                      f"to {after['tail_max']}): the radio phase cannot be asked to "
                      "give back what is already there")
    if not down["under_ruler"]:
        return (True, f"ap-down min {down['block_min']} vs the end of `after` at "
                      f"{after['tail_max']}: with the access point down the block "
                      "is over the ruler again" + caveat)
    if down["tail_max"] <= after["tail_max"]:
        return (False, f"ap-down tail {down['tail_max']} is not above the end of "
                       "`after` at "
                       f"{after['tail_max']}: taking the radio down did not give "
                       "the block back" + caveat)
    return (None, f"ap-down tail {down['tail_max']} is above the end of `after` at "
                  f"{after['tail_max']} but still under the ruler: partial, and "
                  "a 5 s sample cannot say more" + caveat)


def answer_restored(table: list[dict], flood_ok: bool,
                    radio_ok: bool) -> tuple[str, str]:
    """Q4: does the answer survive the radio coming back?

    An answer that only holds while the radio is off is a different finding: it
    says the layout is set at AP bring-up, not that a live socket is holding a
    fragment. Gated on radio_ok for the same reason Q3 is: the two windows being
    compared have to be the windows the console says they are.
    """
    down = next(d for d in table if d["phase"] == "ap-down")
    up = next(d for d in table if d["phase"] == "ap-up")
    if down["beats"] < MIN_BEATS or up["beats"] < MIN_BEATS:
        return ("NOT EVALUATED", f"ap-down {down['beats']}, ap-up {up['beats']} beats")
    if not radio_ok:
        return ("NOT EVALUATED", "the console's radio lines do not bracket the two "
                                 "windows being compared (see the leg-validity "
                                 "check)")
    if down["under_ruler"] == up["under_ruler"]:
        return ("SAME", f"ap-down min {down['block_min']}, ap-up min "
                        f"{up['block_min']}: the radio being back changes nothing")
    return ("CHANGED", f"ap-down min {down['block_min']} -> ap-up min "
            f"{up['block_min']}: the block's state depends on the access point "
            "being up, which is a different finding from a live socket holding a "
            "fragment")


def refusal_pairing(table: list[dict], counts: Counter | None,
                    ruler: int | None) -> tuple[str, bool | None, str]:
    """Q5: do the two counters for one refusal still say the same thing?

    Same three states as `web_storm.py`'s §1 P12 pairing, deliberately: this tool
    must not invent a second rule for one fact. `expref=` is per boot and monotone,
    so the leg's movement is a count of refusals; the clients' 503 tally is an
    independent count of the same events. Fewer refusals counted than seen is a RED
    — two counters, one fact, and the console's is the one a soak reads.
    """
    if counts is None:
        return ("the refusals match what the clients were refused", None,
                "no flood counters: the pairing has one side only")
    # §1 P15: only the memory-worded (and unworded) 503s pair with expref=;
    # `export already streaming` is the slot cap and deliberately uncounted.
    # A counters dict with no wording at all is the pre-P15 flood shape: fall
    # back to the total, which is what the pre-P15 pairing compared.
    worded = (counts.get("answered-503-memory", 0) + counts.get("answered-503-slot", 0)
              + counts.get("answered-503-unworded", 0))
    seen = (counts.get("answered-503-memory", 0) + counts.get("answered-503-unworded", 0)
            if worded else counts.get("answered-503", 0))
    slot = counts.get("answered-503-slot", 0)
    total = sum(d["ref_delta"] or 0 for d in table if d["phase"] in PHASES)
    flood = next(d for d in table if d["phase"] == "flood")
    where = (f"{total} counted across the leg ({flood['ref_delta'] or 0} of them in "
             f"the flood phase), {seen} x 503 seen by the clients"
             + (f" (+{slot} slot-cap 503s, deliberately uncounted)" if slot else ""))
    if seen > total:
        return ("the firmware's refusal count covers what clients were refused", False,
                f"the firmware counted {total} and the clients were refused {seen}: "
                "two counters for one fact, and the console's is the one a soak reads")
    if seen == 0 and total == 0:
        return ("the refusals match what the clients were refused", True,
                where + " — nothing was refused in this window")
    if seen == 0:
        return ("the refusals match what the clients were refused", None,
                where + " — the firmware refused exports nobody asked for through the "
                "flood, or the 5 s beat put them in another window; not graded")
    block_min = flood["block_min"]
    if ruler and block_min is not None and block_min < ruler:
        return ("the refusals match what the clients were refused", True,
                where + f", and the flood's biggest block ({block_min}) was under the "
                f"{ruler} B the routes ask for in one allocation: arithmetic")
    return ("the refusals match what the clients were refused", None,
            where + f" while the flood's smallest sampled block was {block_min} "
            f"(>= {ruler}): the low moment fell between beats, or malloc needed margin "
            "the beat did not sample")


def cautions(table: list[dict], beats: list[Beat], ruler: int | None,
             flood_ok: bool = True) -> list[str]:
    """What the instrument cannot say, printed rather than graded."""
    out = []
    if not flood_ok:
        out.append("the load claim did not grade in this leg: Q1 and Q2 are not "
                   "evaluated, and any Q3/Q4 reading below describes a state of the "
                   "heap whose cause this run did not establish.")
    if ruler:
        # A refusal in a phase whose beats all read a block >= the ruler: either
        # the beat missed the low moment, or the reported block is not the block
        # malloc needed. Both stay possibilities.
        for d in table:
            if d["phase"] not in PHASES or not d["beats"]:
                continue
            if (d["ref_delta"] or 0) > 0 and d["block_min"] is not None \
                    and d["block_min"] >= ruler:
                out.append(
                    f"{d['phase']}: {d['ref_delta']} export refusal(s) counted "
                    f"while every beat in the phase read a block >= {ruler} "
                    f"(min {d['block_min']}). Either the 5 s beat missed the low "
                    "moment, or the block reported by "
                    "heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT) is not "
                    "the block the route's malloc needed. Not graded either way.")
    out.append("heapbig is per capability set (MALLOC_CAP_DEFAULT): fragments held "
               "by allocations from another set are invisible to it, so 'the AP went "
               "down and the block did not move' does not by itself clear the "
               "sockets.")
    out.append("heapmin= is a floor of samples, and expref= and expab= are per-boot "
               "counts (refused, and cut-after-the-200 — two different failures): "
               "none is a record of what happened between beats "
               "(docs/HANDSET_PROTOCOL.md §4). A phase's refusal delta is counted "
               "from that phase's first beat, so a refusal between the phase "
               "boundary and that beat is charged to the earlier window.")
    return out


def run_flood(host: str, port: int, seconds: float, clients: int, half_open: int,
              log: list[str], on_stalled=None,
              stall_after: int = 20) -> tuple[Counter, int]:
    """web_storm's flood, in this leg's window: same clients, same paths.

    Returns the counters AND how many times the bench's own radio had to be
    re-armed. That second number exists because of what this bench did on
    2026-11-29 at 12 clients + 160 half-open: the association was alive when the
    window opened, and 368 connects later it was not — the board's AP stopped
    answering its own station under that shape. Silent about it, the leg would
    grade a half-dead window as a clean load; so the leg re-arms once, keeps
    counting, and hands the number to the grader.
    """
    counts: Counter = Counter()
    lock = threading.Lock()
    stop = threading.Event()
    end = time.monotonic() + seconds
    held: list[threading.Thread] = []
    if half_open:
        t = threading.Thread(target=hold_half_open,
                             args=(host, port, half_open, stop), daemon=True)
        t.start()
        held.append(t)
    workers = [threading.Thread(target=flood_one,
                                args=(host, port, end, list(PATHS), counts, lock,
                                      stop), daemon=True)
               for _ in range(clients)]
    for w in workers:
        w.start()
    rejoins = 0
    while time.monotonic() < end:
        time.sleep(2.0)
        if on_stalled is None or rejoins:
            continue
        with lock:
            unreach = sum(v for k, v in counts.items()
                          if k.startswith(("connect-EHOSTUNREACH",
                                           "connect-ENETUNREACH")))
        if unreach >= stall_after:
            log.append(f"(the window has {unreach} unreachable connects: this PC is no "
                       "longer associated with the board's AP; re-arming it once, "
                       "mid-window, and saying so in the report)")
            if on_stalled():
                rejoins += 1
    stop.set()
    for w in workers:
        w.join(timeout=6.0)
    return counts, rejoins


def main() -> int:
    ap = argparse.ArgumentParser(
        description="§1 P13: measure heapbig per phase — idle / flood / after / "
                    "AP down / AP up — and say which of those the number follows.")
    ap.add_argument("--console", help="controller console, e.g. /dev/ttyUSB0")
    ap.add_argument("--handset", help="handset UART2, e.g. /dev/ttyACM1: the wired "
                                      "link the radio words are sent over")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--host", default="192.168.4.1")
    ap.add_argument("--port", type=int, default=80)
    ap.add_argument("--idle", type=float, default=40.0, help="seconds, phase 'idle'")
    ap.add_argument("--seconds", type=float, default=60.0, help="flood window")
    ap.add_argument("--after", type=float, default=60.0, help="seconds, 'after'")
    # 60 s, not 45: a beat is ~5 s and a phase needs MIN_BEATS of them. 45 s is
    # nine seconds of slack for one beat that lands on the wrong side of a
    # boundary, and a thin phase answers nothing.
    ap.add_argument("--ap-down", type=float, default=60.0, help="seconds, 'ap-down'")
    ap.add_argument("--ap-up", type=float, default=60.0, help="seconds, 'ap-up'")
    ap.add_argument("--clients", type=int, default=8)
    ap.add_argument("--half-open", type=int, default=0)
    ap.add_argument("--min-ok", type=int, default=None,
                    help="floor of answered requests for the flood to count as "
                         "delivered; default is derived from the shape")
    ap.add_argument("--nmcli-profile", default=None,
                    help="join this access point before the flood (the web legs "
                         "need this PC associated)")
    ap.add_argument("--wlan", default="wlan0")
    ap.add_argument("--no-flood", action="store_true",
                    help="skip the flood phase (idle/after/AP legs only). The flood "
                         "answers then come out NOT EVALUATED, not passed.")
    ap.add_argument("--log", default=None)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    if not args.console or not args.handset:
        print("heap_fragment: --console and --handset are both required "
              "(the radio words go over UART2; the USB console is a monitor). "
              "--selftest runs without a port.", file=sys.stderr)
        return 2

    ruler = FIRMWARE_EXPORT_BLOCK
    print(f"export block read from src/comms/heapwatch.h: "
          f"{ruler if ruler else 'UNREADABLE'} B in one allocation")
    if not ruler:
        print("heap_fragment: cannot read the firmware's own ruler; the phase "
              "answers would be graded against a number invented here.",
              file=sys.stderr)
        return 2

    log: list[str] = []

    def flush() -> None:
        """Write the capture so far. A five-minute leg that dies in its last phase
        must still leave its beats behind — `logs/` is the only witness a bench run
        has, and an empty file after a crash reads as 'the board never answered'."""
        _write_log(args.log, log)

    reader = BeatReader(args.console, log)
    reader.start()

    # The console open pulses a reset on this bench, so the leg waits for the
    # first beat of the NEW boot before it starts labelling phases. Starting the
    # idle phase against a boot banner is how a baseline gets measured from a
    # half-started machine.
    t_end = time.monotonic() + 40.0
    while not reader.beats and time.monotonic() < t_end:
        time.sleep(0.5)
    if not reader.beats:
        print("heap_fragment: no HB beats with a heap tail from the console. Either "
              "the image predates §1 P12 or the wrong port was opened.",
              file=sys.stderr)
        reader.stop()
        _write_log(args.log, log)
        return 2

    edges: list[tuple[str, tuple[int, int, int, int] | None, tuple | None]] = []

    with Handset(args.handset, args.baud, log, on_exit=flush) as hs:
        def edge(name: str) -> None:
            # One lost answer on this link is a window fault, not a firmware fact
            # (docs/REVIEW.md §1 P11): retry once on a fresh window, and only then
            # record the gap in the table so a reader sees it.
            h = hs.heap()
            if h is None:
                log.append(f"({name}: GET HEAP answered nothing; retrying once on a "
                           "fresh window)")
                h = hs.heap()
            edges.append((name, h, hs.wifi_state()))

        counts: Counter | None = None
        rejoins = 0
        for name, secs in (("idle", args.idle), ("flood", args.seconds),
                           ("after", args.after), ("ap-down", args.ap_down),
                           ("ap-up", args.ap_up)):
            if name == "flood" and args.no_flood:
                log.append("(flood phase SKIPPED by --no-flood: the load answers "
                           "come out NOT EVALUATED, not passed)")
                continue
            # The label switches BEFORE the phase's action, not after it. The other
            # order put the AP re-arm (up to 60 s, with the radio already back up)
            # inside the beats labelled `ap-down`, which is exactly the window Q3
            # reads. The console's own `wifi: radio down|up` line is the timestamp
            # that matters, and the leg's check grades from that line, not from this
            # label — but a label that overlaps the next phase's radio state is a
            # table a reader cannot trust.
            reader.phase = name
            if name == "ap-down":
                before = hs.wifi_state()
                log.append(f"(WIFI OFF; the radio before: {before})")
                hs.ask("WIFI OFF")
            if name == "ap-up":
                log.append("(WIFI ON)")
                hs.ask("WIFI ON")
                # The PC's own association has to be re-armed after the AP comes
                # back, or the last phase measures the bench's radio.
                if args.nmcli_profile:
                    rejoin(log, args.wlan, args.nmcli_profile, args.host, args.port)
            if name == "flood":
                # The window does not start until a TCP connect actually succeeds:
                # flooding a board that is not reachable measures the radio.
                if not wait_for_server(args.host, args.port, 40.0, log) and \
                        args.nmcli_profile:
                    rejoin(log, args.wlan, args.nmcli_profile, args.host, args.port)
                    wait_for_server(args.host, args.port, 30.0, log)
            edge(f"{name}:start")
            if name == "flood":
                counts, rejoins = run_flood(
                    args.host, args.port, secs, args.clients, args.half_open, log,
                    # The bench's own repair, reported not hidden: if this PC stops
                    # routing to the board mid-window, re-associate once and carry on.
                    on_stalled=(lambda: rejoin(log, args.wlan, args.nmcli_profile,
                                               args.host, args.port))
                    if args.nmcli_profile else None)
            else:
                t_stop = time.monotonic() + secs
                while time.monotonic() < t_stop:
                    time.sleep(1.0)
            edge(f"{name}:end")
            # Each phase's beats on disk before the next one starts: a leg that
            # dies in 'ap-up' still leaves idle/flood/after readable.
            flush()
        edge_heap = [(n, h) for n, h, _ in edges]

    reader.stop()
    time.sleep(0.4)
    beats = reader.beats
    table = phase_table(beats, ruler)

    def cell(v, width=9):
        return f"{v:>{width}}" if isinstance(v, int) else f"{'-':>{width}}"

    print(f"\nphases (one boot: smp={beats[0].smp}..{beats[-1].smp})" if beats
          else "\nno beats captured")
    print(f"{'phase':<9} {'beats':>5} {'min free':>9} {'floor':>8} "
          f"{'block min':>10} {'block max':>10} {'block tail':>11} {'ref delta':>10}  "
          "under ruler?")
    for d in table:
        print(f"{d['phase']:<9} {d['beats']:>5} {cell(d['free'])} "
              f"{cell(d['floor'], 8)} {cell(d['block_min'], 10)} "
              f"{cell(d['block_max'], 10)} {cell(d['tail_max'], 11)} "
              f"{cell(d['ref_delta'], 10)}  "
              f"{('yes' if d['under_ruler'] else 'no') if d['under_ruler'] is not None else '-'}")
    print(f"  block tail = the highest block in the phase's last {TAIL_BEATS} beats: "
          "the state the next phase starts from, which is what the unwind and AP "
          "answers below are keyed on")

    print("\nGET HEAP on the wired link, at each phase edge "
          "(free, floor, block, refusals):")
    for name, h in edge_heap:
        print(f"  {name:<15} {h if h else 'no answer'}")

    delivered, _flood_detail = flood_delivered(counts, args.clients, args.seconds,
                                               args.min_ok, rejoins)
    flood_ok = delivered is True
    # The AP answers are keyed on this: Q3 and Q4 compare an `after` window with an
    # `ap-down` window, and that only means anything if the console's own radio
    # lines bracket the second one.
    radio_ok, _radio_detail = radio_aligned(table, beats, reader.radio_events)

    print("\nwhat the phases say (each is a reading, not a verdict on the firmware)")
    a1 = answer_fragmenting(table, flood_ok)
    a2 = answer_relaxing(table, flood_ok)
    a3 = answer_sockets(table, flood_ok, radio_ok is True)
    a4 = answer_restored(table, flood_ok, radio_ok is True)
    print(f"  does the load fragment the block .... {a1[0]}: {a1[1]}")
    print(f"  does it unwind when the load stops .. {a2[0]}: {a2[1]}")
    print(f"  does taking the AP down free it ..... "
          f"{'YES' if a3[0] else 'NO' if a3[0] is False else 'NOT EVALUATED'}: "
          f"{a3[1]}")
    print(f"  does the radio coming back change it  {a4[0]}: {a4[1]}")

    print("\nwhat this instrument cannot say")
    for c in cautions(table, beats, ruler, flood_ok):
        print(f"  - {c}")

    checks = grade_leg(table, beats, ruler, counts, args.clients, args.seconds,
                       reader.radio_events, args.min_ok, rejoins, edges)
    # The refusal pairing, same three states as web_storm's §1 P12 leg: one fact,
    # two counters, and they must still agree here.
    checks.append(refusal_pairing(table, counts, ruler))
    fails = [c for c in checks if c[1] is False]
    na = [c for c in checks if c[1] is None]
    print()
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL' if ok is False else 'NOT EVALUATED'}] "
              f"{name}: {detail}")
    if counts is not None:
        print(f"\nflood counters: " + ", ".join(f"{k}={v}" for k, v in
                                               sorted(counts.items())))
    _write_log(args.log, log)
    print(f"\n{len(checks) - len(fails) - len(na)} PASS, {len(fails)} failure(s), "
          f"{len(na)} not evaluated")
    return 1 if fails else 0


def _write_log(path: str | None, log: list[str]) -> None:
    if not path:
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(log) + "\n")


# ---------------------------------------------------------------------------
# The selftest: the phase table and the four answers, on planted beat streams.
# ---------------------------------------------------------------------------

def _beat(phase: str, smp: int, free: int, floor: int, block: int, ref: int,
          t: float = 0.0, ab: int | None = None) -> Beat:
    """A planted beat. `t` is in the same clock as the leg's own stamps, so the
    radio-window check can be exercised against planted fixtures too. `ab=None`
    is the pre-§1 P15 shape: the cut-stream field absent, not zero."""
    return Beat(phase, t, smp, free, floor, block, ref, ab)


def selftest() -> int:
    ruler = FIRMWARE_EXPORT_BLOCK
    out: list[tuple[str, bool | None, str]] = []
    if not ruler:
        print("selftest: cannot read kExportBlock; every check below is meaningless")
        return 1

    def beats_fragmented(ab=0) -> list[Beat]:
        """The §1 P13 shape: block fine at idle, under it in the flood, and NOT
        recovered afterwards — then given back by taking the AP down. The numbers
        are the measured P13 legs; `ab=0` carries the §1 P15 field as present,
        because the canonical clean fixture must be clean on CURRENT firmware.
        Call with `ab=None` for the pre-P15 shape (field absent, not zero)."""
        return [
            _beat("idle", 100, 191000, 191000, 110580, 0, t=100, ab=ab),
            _beat("idle", 108, 191000, 191000, 110580, 0, t=108, ab=ab),
            _beat("flood", 116, 124276, 107604, 55284, 3, t=116, ab=ab),
            _beat("flood", 124, 124276, 107604, 38900, 19, t=124, ab=ab),
            _beat("after", 132, 152688, 107604, 34804, 19, t=132, ab=ab),
            _beat("after", 140, 163588, 107604, 36852, 19, t=140, ab=ab),
            _beat("ap-down", 148, 181000, 107604, 102388, 19, t=148, ab=ab),
            _beat("ap-down", 156, 181000, 107604, 110580, 19, t=156, ab=ab),
            _beat("ap-up", 164, 178000, 107604, 98304, 19, t=164, ab=ab),
            _beat("ap-up", 172, 178000, 107604, 102388, 19, t=172, ab=ab),
        ]

    counts_ok = Counter({"answered-200": 60, "answered-404": 40, "answered-503": 19,
                         "bytes": 600000, "socket-closed": 90,
                         "socket-held-open": 14})
    # Stamped in the same clock as the planted beats below (t=100..172), and
    # placed so the ap-down beats (148, 156) are INSIDE the window and the ap-up
    # beats (164, 172) after it: that is the shape radio_aligned asks for, and a
    # fixture whose marks sit before every beat would be a fixture for the failure.
    radio = ["[ 145.00s] wifi: radio down (diver's WIFI OFF)",
             "[ 160.00s] wifi: radio up"]

    EDGES = [("idle:start", (191000, 191000, 110580, 0), (1, 0, 1)),
             ("idle:end", (191000, 191000, 110580, 0), (1, 0, 1)),
             ("flood:start", (191000, 191000, 110580, 0), (1, 0, 8)),
             ("flood:end", (124276, 107604, 38900, 19), (1, 0, 8)),
             ("after:start", (152688, 107604, 34804, 19), (1, 0, 0)),
             ("after:end", (163588, 107604, 36852, 19), (1, 0, 0)),
             ("ap-down:start", (181000, 107604, 102388, 19), (0, 1, 0)),
             ("ap-down:end", (181000, 107604, 110580, 19), (0, 1, 0)),
             ("ap-up:start", (178000, 107604, 98304, 19), (1, 0, 0)),
             ("ap-up:end", (178000, 107604, 102388, 19), (1, 0, 1))]

    table = phase_table(beats_fragmented(), ruler)
    d = {x["phase"]: x for x in table}
    out.append(("phase_table counts the beats per phase",
                all(d[p]["beats"] == 2 for p in PHASES), table))
    out.append(("phase_table reports the block range, not one sample",
                d["flood"]["block_min"] == 38900 and
                d["flood"]["block_max"] == 55284, d["flood"]))
    out.append(("phase_table's refusal delta is the phase's movement, not the counter",
                d["flood"]["ref_delta"] == 19 and d["after"]["ref_delta"] == 0 and
                d["ap-down"]["ref_delta"] == 0,
                {p: d[p]["ref_delta"] for p in PHASES}))
    out.append(("under_ruler uses the firmware's block",
                d["idle"]["under_ruler"] is False and
                d["flood"]["under_ruler"] is True, d["flood"]))

    checks = grade_leg(table, beats_fragmented(), ruler, counts_ok, 8, 60.0,
                           radio, edges=EDGES)
    names = {n: ok for n, ok, _ in checks}
    out.append(("a clean planted leg grades clean",
                all(v is True for v in names.values()),
                [(n, v) for n, v in names.items() if v is not True]))

    # The two ways this leg lies, planted.
    # 1. the flood that reached nobody reddens the leg — and reaches nobody HERE
    # means the ROUTE, not the listener. Answered is above the floor, so only the
    # errno names can catch it (a fixture with few answers would pass by accident
    # on the floor alone, which is not the branch under test).
    c_unreach = Counter({"connect-EHOSTUNREACH": 16, "answered-200": 60,
                         "answered-503": 19, "connect-TimeoutError": 8,
                         "bytes": 733960, "socket-closed": 70})
    checks2 = grade_leg(phase_table(beats_fragmented(), ruler), beats_fragmented(),
                        ruler, c_unreach, 8, 40.0, radio, edges=EDGES)
    got = [(ok, d) for n, ok, d in checks2
           if n == "the flood actually reached the controller"]
    out.append(("a window that answered the floor still counts as delivered despite "
                "16 unreachable connects, and the errno names are printed",
                got and got[0][0] is True and "connects failed" in got[0][1], got))
    # ...and the run this bench really produced on 2026-11-29: 4 answers in 40 s at
    # 8 clients, 16 x EHOSTUNREACH. The floor, not the errno list, is what catches it.
    c_thin = grade_leg(phase_table(beats_fragmented(), ruler), beats_fragmented(),
                       ruler, Counter({"connect-EHOSTUNREACH": 68, "answered-200": 4,
                                       "bytes": 73396}), 8, 40.0, radio,
                       edges=EDGES)
    bad = [n for n, ok, _ in c_thin if ok is False]
    out.append(("the run that reached nobody reddens, and says the bench's radio",
                "the flood actually reached the controller" in bad
                and any("idle board" in d for n, ok, d in c_thin if not ok), bad))
    a1 = answer_fragmenting(phase_table(beats_fragmented(), ruler), False)
    out.append(("...and the phase answers are NOT EVALUATED, not answered from it",
                a1[0] == "NOT EVALUATED", a1))

    # 1b. a flood that was never run at all is NOT EVALUATED, not passed and not
    # a crash: --no-flood must be able to say "these two answers have no data".
    dd = flood_delivered(None, 8, 60.0)
    out.append(("no flood counters is not-evaluated, not a pass",
                dd[0] is None, dd))

    # 2. phases with no beats in them.
    thin = [b for b in beats_fragmented() if b.phase in ("idle", "flood")]
    t_thin = phase_table(thin, ruler)
    checks3 = grade_leg(t_thin, thin, ruler, counts_ok, 8, 60.0, radio)
    bad3 = [n for n, ok, _ in checks3 if ok is False]
    out.append(("a leg with empty phases reddens instead of answering",
                any("heap beats" in n for n in bad3), bad3))
    out.append(("...and its answers are all NOT EVALUATED",
                answer_relaxing(t_thin, True)[0] == "NOT EVALUATED" and
                answer_sockets(t_thin, True, True)[0] is None and
                answer_restored(t_thin, True, True)[0] == "NOT EVALUATED",
                [answer_relaxing(t_thin, True), answer_sockets(t_thin, True, True)]))

    # 2b. ONE beat per phase: every phase technically has data, and none of them
    # can support a comparison. This is the fixture that gives MIN_BEATS its
    # meaning — with the threshold at 1 this leg would answer from a point.
    points = [_beat(p, 10 + 8 * i, 150000, 150000, b, r)
              for i, (p, b, r) in enumerate((("idle", 110580, 0), ("flood", 30000, 9),
                                             ("after", 30000, 9), ("ap-down", 100000, 9),
                                             ("ap-up", 100000, 9)))]
    t_points = phase_table(points, ruler)
    checks_points = grade_leg(t_points, points, ruler, counts_ok, 8, 60.0, radio)
    bad_points = [n for n, ok, _ in checks_points if ok is False]
    out.append((f"a phase with exactly one beat reddens (MIN_BEATS = {MIN_BEATS})",
                any("heap beats" in n for n in bad_points), bad_points))
    out.append(("...and a one-beat phase supports none of the four answers",
                answer_fragmenting(t_points, True)[0] == "NOT EVALUATED" and
                answer_relaxing(t_points, True)[0] == "NOT EVALUATED" and
                answer_sockets(t_points, True, True)[0] is None and
                answer_restored(t_points, True, True)[0] == "NOT EVALUATED",
                [answer_fragmenting(t_points, True), answer_sockets(t_points, True, True)]))

    # 2c. The leg's own premise: the console must have seen the radio go down and
    # come back. "I sent WIFI OFF" and "the radio went down" are different facts,
    # and the ap-down phase is worth nothing if only the first happened.
    checks_radio = grade_leg(phase_table(beats_fragmented(), ruler),
                             beats_fragmented(), ruler, counts_ok, 8, 60.0,
                             ["[ 12.00s] OK WIFI"], edges=EDGES)
    bad_radio = [n for n, ok, _ in checks_radio if ok is False]
    out.append(("a leg where the console never saw the radio move reddens",
                "the console saw the radio go down and come back" in bad_radio,
                bad_radio))

    # 2d. The windows have to be where the console says they are. The failure this
    # pins: the leg sends `WIFI OFF`, the firmware never honours it, and the report
    # still says "the access point went down and the block came back".
    checks_win = grade_leg(table, beats_fragmented(), ruler, counts_ok, 8, 60.0,
                           ["[ 145.00s] wifi: radio down (diver's WIFI OFF)",
                            "[ 150.00s] wifi: radio up"], edges=EDGES)
    bad_win = [n for n, ok, _ in checks_win if ok is False]
    out.append(("a radio window that closed before the ap-down beats reddens",
                "the ap-down window lies between the console's own radio lines"
                in bad_win, bad_win))
    out.append(("...and the AP answers decline to answer from those beats",
                answer_sockets(table, True, False)[0] is None
                and answer_restored(table, True, False)[0] == "NOT EVALUATED",
                [answer_sockets(table, True, False),
                 answer_restored(table, True, False)]))

    # 2d-2. And the other direction: the radio came back up in the middle of the
    # ap-down window. Two beats inside, one outside, so "no ap-down beat may be
    # taken with the radio back up" is pinned separately from "the window must
    # contain at least MIN_BEATS beats" — a check that only enforces the second
    # lets a half-radio window through.
    late = beats_fragmented() + [_beat("ap-down", 154, 181000, 107604, 110580, 19,
                                       t=154)]
    checks_late = grade_leg(phase_table(late, ruler), late, ruler, counts_ok, 8, 60.0,
                            ["[ 145.00s] wifi: radio down (diver's WIFI OFF)",
                             "[ 155.00s] wifi: radio up"], edges=EDGES)
    late_detail = [d for n, ok, d in checks_late
                   if n == "the ap-down window lies between the console's own radio "
                           "lines"]
    out.append(("an ap-down window whose radio came back early reddens, naming the "
                "beat taken with the radio up",
                any("taken with the radio back up" in d for d in late_detail),
                late_detail))

    # 2d-3. The command was sent and honoured late: the console's radio-down line
    # lands after almost the whole ap-down window, so barely a beat measures the
    # state the phase is named for. Without a minimum beat count inside the window
    # this reads as a clean "the access point went down and the block came back".
    checks_late2 = grade_leg(table, beats_fragmented(), ruler, counts_ok, 8, 60.0,
                             ["[ 150.00s] wifi: radio down (diver's WIFI OFF)",
                              "[ 162.00s] wifi: radio up"], edges=EDGES)
    d_late2 = [det for n, ok, det in checks_late2
               if n == "the ap-down window lies between the console's own radio lines"]
    out.append(("an ap-down window that is mostly beats taken before the radio went "
                "down reddens, and counts them",
                any(ok is False for n, ok, _ in checks_late2
                    if n == "the ap-down window lies between the console's own radio "
                           "lines")
                and "1/2 ap-down beats inside" in "".join(d_late2),
                d_late2))

    # 2e. The firmware's own second witness: GET WIFI at the ap-down edges. The
    # bench answered `WIFI,0,1,0,0` while the radio was down (leg D, 291.57 s); a
    # leg whose edges read on=1 is a leg that never took the AP down.
    edges_up = [(nm, h, (1, 0, 0) if nm.startswith("ap-down") else w)
                for nm, h, w in EDGES]
    checks_w = grade_leg(table, beats_fragmented(), ruler, counts_ok, 8, 60.0,
                         radio, edges=edges_up)
    bad_w = [(n, d) for n, ok, d in checks_w if ok is False]
    out.append(("an ap-down edge that answers `WIFI,1,` reddens, and says so",
                any(n == "the wired link's own WIFI line says the access point went "
                        "down" for n, _ in bad_w)
                and any("access point was up during the phase" in d
                        for _n, d in bad_w), bad_w))
    checks_w0 = grade_leg(table, beats_fragmented(), ruler, counts_ok, 8, 60.0, radio)
    out.append(("...and with no edge reads at all it is not evaluated, not passed",
                [ok for n, ok, _ in checks_w0
                 if n == "the wired link's own WIFI line says the access point "
                        "went down"] == [None],
                [d for n, ok, d in checks_w0
                 if n == "the wired link's own WIFI line says the access point "
                        "went down"]))

    # 2f. The leg-D shape, measured 2026-11-29 (logs/p13_fragment_20261129_d.log):
    # `after` dipped to 61 428 and spent its last beats at 86 004, so the block was
    # back over the ruler before anyone touched the radio. The first cut of this
    # tool printed "does it unwind: NO" and "the AP down gave it back: YES" for
    # exactly that capture; both are wrong, and the planted fixture below is that
    # capture's shape.
    def beats_slow_back() -> list[Beat]:
        return [
            _beat("idle", 100, 190844, 63580, 110580, 41, t=100),
            _beat("idle", 108, 190844, 63580, 110580, 41, t=108),
            _beat("flood", 116, 135312, 63580, 61428, 58, t=116),
            _beat("flood", 124, 135312, 63580, 61428, 58, t=124),
            _beat("after", 132, 136776, 63580, 61428, 58, t=132),
            _beat("after", 140, 137000, 63580, 61428, 58, t=140),
            _beat("after", 148, 179000, 63580, 86004, 58, t=148),
            _beat("after", 156, 180392, 63580, 86004, 58, t=156),
            _beat("ap-down", 164, 231292, 63580, 110580, 58, t=164),
            _beat("ap-down", 172, 231292, 63580, 110580, 58, t=172),
            _beat("ap-up", 180, 190976, 63580, 110580, 58, t=180),
            _beat("ap-up", 188, 190976, 63580, 110580, 58, t=188),
        ]

    slow = phase_table(beats_slow_back(), ruler)
    sd = {x["phase"]: x for x in slow}
    out.append(("the phase table keeps the window's minimum and its ending state "
                "apart, because they are different questions",
                sd["after"]["block_min"] == 61428 and sd["after"]["tail_max"] == 86004
                and sd["after"]["under_ruler"] is True
                and sd["after"]["tail_under_ruler"] is False, sd["after"]))
    q2_slow = answer_relaxing(slow, True)
    out.append(("a block that dips under the ruler and is back over it by the end of "
                "the post-load window unwinds: YES, and the dip is named",
                q2_slow[0] == "YES" and "dipped to 61428" in q2_slow[1], q2_slow))
    q3_slow = answer_sockets(slow, True, True)
    out.append(("...and the AP question is not asked of a block that was already "
                "back before the radio went down",
                q3_slow[0] is None and "already over the ruler when the radio went "
                "down" in q3_slow[1], q3_slow))

    # The other readings, each named for what it is.
    t = phase_table(beats_fragmented(), ruler)
    out.append(("Q1 says the load fragments it",
                answer_fragmenting(t, True)[0] == "YES", answer_fragmenting(t, True)))
    out.append(("Q2 says it did not unwind",
                answer_relaxing(t, True)[0] == "NO", answer_relaxing(t, True)))
    out.append(("Q3 says the radio side was holding it",
                answer_sockets(t, True, True)[0] is True, answer_sockets(t, True, True)))
    out.append(("Q4 says the answer survives the radio coming back",
                answer_restored(t, True, True)[0] == "SAME", answer_restored(t, True, True)))

    # The boot A reading: it DOES come back while the load is still on, so Q2 is
    # YES and Q3 has nothing to ask (logs/p12_storm_8c_20261129.log).
    relax = [_beat("idle", 10, 191004, 191004, 110580, 0),
             _beat("idle", 18, 191004, 191004, 110580, 0),
             _beat("flood", 26, 145912, 107604, 55284, 8),
             _beat("flood", 34, 143448, 107604, 69620, 8),
             _beat("after", 42, 172132, 107604, 81908, 8),
             _beat("after", 50, 172372, 107604, 81908, 8),
             _beat("ap-down", 58, 172372, 107604, 81908, 8),
             _beat("ap-down", 66, 172372, 107604, 81908, 8),
             _beat("ap-up", 74, 172372, 107604, 81908, 8),
             _beat("ap-up", 82, 172372, 107604, 81908, 8)]
    tr = phase_table(relax, ruler)
    out.append(("a leg where the block came back says so, and Q3 is NOT EVALUATED",
                answer_relaxing(tr, True)[0] == "YES" and
                answer_sockets(tr, True, True)[0] is None,
                [answer_relaxing(tr, True), answer_sockets(tr, True, True)]))

    # The boot where the block was never there: the flood is not the cause.
    never = [_beat("idle", 10, 150000, 150000, 40000, 0),
             _beat("idle", 18, 150000, 150000, 40000, 0),
             _beat("flood", 26, 140000, 140000, 36000, 5),
             _beat("flood", 34, 140000, 140000, 36000, 5),
             _beat("after", 42, 150000, 150000, 40000, 5),
             _beat("after", 50, 150000, 150000, 40000, 5),
             _beat("ap-down", 58, 152000, 152000, 40000, 5),
             _beat("ap-down", 66, 152000, 152000, 40000, 5),
             _beat("ap-up", 74, 152000, 152000, 40000, 5),
             _beat("ap-up", 82, 152000, 152000, 40000, 5)]
    tn = phase_table(never, ruler)
    out.append(("a block that was under the ruler before any client is the boot, not the flood",
                answer_fragmenting(tn, True)[0] == "NO" and
                "before any client" in answer_fragmenting(tn, True)[1],
                answer_fragmenting(tn, True)))

    # A mid-leg boot invalidates everything.
    fell = beats_fragmented() + [_beat("ap-up", 3, 190000, 190000, 110580, 0)]
    checks4 = grade_leg(phase_table(fell, ruler), fell, ruler, counts_ok, 8, 60.0,
                        radio)
    bad4 = [n for n, ok, _ in checks4 if ok is False]
    out.append(("a boot mid-leg reddens the leg and says why",
                "one boot covers the leg (smp= never falls)" in bad4, bad4))

    # The firmware contradicting itself is a finding, not a reading.
    lies = beats_fragmented()[:4] + [
        _beat("after", 132, 1000, 900, 4000, 19),
        _beat("after", 140, 152688, 107604, 34804, 17)]
    checks5 = grade_leg(phase_table(lies, ruler), lies, ruler, counts_ok, 8, 60.0,
                        radio)
    bad5 = [n for n, ok, _ in checks5 if ok is False]
    out.append(("heapbig above heap reddens", "heapbig <= heap in every beat" in bad5,
                bad5))
    out.append(("a refusal counter that falls reddens",
                "expref= never falls" in bad5, bad5))

    # ---- §1 P15: the cut-stream counter, planted both directions ----
    # Same phase shape as beats_fragmented, with ab= added on every beat.
    def p15_stream(ab_flood, ab_after):
        return [
            _beat("idle", 100, 191000, 191000, 110580, 0, t=100, ab=0),
            _beat("idle", 108, 191000, 191000, 110580, 0, t=108, ab=0),
            _beat("flood", 116, 124276, 107604, 55284, 0, t=116, ab=ab_flood),
            _beat("flood", 124, 124276, 107604, 38900, 0, t=124, ab=ab_flood),
            _beat("after", 132, 152688, 107604, 34804, 0, t=132, ab=ab_after),
            _beat("after", 140, 163588, 107604, 36852, 0, t=140, ab=ab_after),
            _beat("ap-down", 148, 181000, 107604, 102388, 0, t=148, ab=ab_after),
            _beat("ap-down", 156, 181000, 107604, 110580, 0, t=156, ab=ab_after),
            _beat("ap-up", 164, 178000, 107604, 98304, 0, t=164, ab=ab_after),
            _beat("ap-up", 172, 178000, 107604, 102388, 0, t=172, ab=ab_after),
        ]

    p12 = beats_fragmented(ab=None)
    out.append(("a pre-P15 beat stream grades expab= NOT EVALUATED, never green",
                (lambda cs: cs and cs[0][1] is None)(
                    [c for c in grade_leg(phase_table(p12, ruler), p12, ruler,
                                          counts_ok, 8, 60.0, radio)
                     if c[0] == "expab= never falls"]),
                "the expab grade is missing or silently green on a P12-era stream"))
    out.append(("a clean planted leg carries expab= and grades it green",
                all(v is True for n, v in
                    [(n, v) for n, v, _ in grade_leg(
                        phase_table(beats_fragmented(), ruler), beats_fragmented(),
                        ruler, counts_ok, 8, 60.0, radio, edges=EDGES)]
                    if n == "expab= never falls"),
                "the current-shape clean stream does not clear the cut-stream grade"))
    c_ab = grade_leg(phase_table(p15_stream(2, 1), ruler), p15_stream(2, 1), ruler,
                     None, 8, 60.0, radio)
    out.append(("expab= falling mid-leg reddens: per boot and monotone, like expref=",
                "expab= never falls" in [n for n, ok, _ in c_ab if ok is False],
                [n for n, ok, _ in c_ab if ok is False]))
    c_ab2 = grade_leg(phase_table(p15_stream(2, 2), ruler), p15_stream(2, 2), ruler,
                      None, 8, 60.0, radio)
    out.append(("expab= holding flat across the leg does not redden",
                "expab= never falls" not in [n for n, ok, _ in c_ab2 if ok is False],
                [n for n, ok, _ in c_ab2 if ok is False]))
    # The pairing: slot-cap 503s never count against expref=.
    pair_slot = refusal_pairing(phase_table(beats_fragmented(), ruler),
                                Counter({"answered-503": 3, "answered-503-slot": 3,
                                         "answered-200": 40}), ruler)
    out.append(("slot-cap 503s do not redden the refusal pairing",
                pair_slot[1] is not False, pair_slot))
    out.append(("...and they are named in the pairing's own sentence",
                "slot-cap" in pair_slot[2], pair_slot))
    # And the memory-worded shape still pairs: 19 refusals counted, 19 seen.
    pair_worded = refusal_pairing(
        phase_table(beats_fragmented(), ruler),
        Counter({"answered-503": 19, "answered-503-memory": 19, "answered-200": 40}),
        ruler)
    out.append(("memory-worded 503s still pair with the counter, as before",
                pair_worded[1] is True, pair_worded))

    # The caution about a refusal no beat can explain. Planted on purpose: a
    # phase with refusals whose every beat reads a block OVER the ruler.
    blind = beats_fragmented()[:2] + [
        _beat("flood", 116, 124276, 107604, 70000, 3),
        _beat("flood", 124, 124276, 107604, 66004, 19),
        _beat("after", 132, 152688, 107604, 34804, 19),
        _beat("after", 140, 163588, 107604, 36852, 19)]
    cs_blind = cautions(phase_table(blind, ruler), blind, ruler)
    out.append(("a refusal in a phase whose beats all read a big block is printed as a caution",
                any("flood: 19 export refusal" in c and "missed the low" in c
                    for c in cs_blind),
                [c[:120] for c in cs_blind]))
    cs = cautions(phase_table(beats_fragmented(), ruler), beats_fragmented(), ruler)
    out.append(("...and it does not fire when the beats do explain the refusal",
                not any("flood: 19 export refusal" in c for c in cs),
                [c[:80] for c in cs]))
    out.append(("...and the capability-set caution is always there",
                any("MALLOC_CAP_DEFAULT" in c for c in cs), [c[:80] for c in cs]))

    # Q5, the refusal pairing: one fact, two counters. Planted in each direction,
    # because the §1 P12 mutation that mattered most was a refusal reported clean.
    t_frag = phase_table(beats_fragmented(), ruler)
    pair_ok = refusal_pairing(t_frag, Counter({"answered-503": 19, "answered-200": 40}),
                              ruler)
    out.append(("counted 19, seen 19, block under the ruler: arithmetic PASS",
                pair_ok[1] is True, pair_ok))
    pair_red = refusal_pairing(t_frag, Counter({"answered-503": 23}), ruler)
    out.append(("seen MORE than the firmware counted is a RED, not a shrug",
                pair_red[1] is False, pair_red))
    pair_na = refusal_pairing(t_frag, Counter({"answered-200": 40}), ruler)
    out.append(("the firmware refused and the flood saw no 503: NOT EVALUATED",
                pair_na[1] is None, pair_na))
    pair_big = refusal_pairing(phase_table(blind, ruler),
                               Counter({"answered-503": 4}), ruler)
    out.append(("503s while every sampled block was big enough: NOT EVALUATED, and it "
                "says the beat is 5 s wide",
                pair_big[1] is None and "between beats" in pair_big[2], pair_big))
    out.append(("no flood at all means the pairing has one side only",
                refusal_pairing(t_frag, None, ruler)[1] is None,
                refusal_pairing(t_frag, None, ruler)))

    # The bench-side deauth, measured on 2026-11-29: at 12 clients + 160 half-open
    # the board's AP stopped answering its own station mid-window
    # (logs/p13_fragment_20261129_b.log, 368 x EHOSTUNREACH), and the watcher's
    # re-arm at 8 + 100 kept the next window answering
    # (logs/p13_fragment_20261129_c.log, 24). The load claim is keyed on the floor,
    # not on the errno list: a window that answered the floor reached the board.
    c_deauth = Counter({"answered-200": 300, "answered-503": 2, "answered-404": 40,
                        "connect-EHOSTUNREACH": 368, "connect-TimeoutError": 145,
                        "bytes": 500000, "socket-closed": 40})
    c_nobody = Counter({"connect-EHOSTUNREACH": 368, "answered-200": 1,
                        "connect-TimeoutError": 200})
    d_deauth = flood_delivered(c_deauth, 12, 150.0, None, 1)
    d_deauth0 = flood_delivered(c_deauth, 12, 150.0, None, 0)
    d_nobody = flood_delivered(c_nobody, 12, 150.0, None, 0)
    out.append(("a window that answered the floor's worth reached the board even with "
                "368 unreachable connects in it, and says what that means",
                d_deauth[0] is True and "368 connects failed" in d_deauth[1]
                and "re-armed 1 time" in d_deauth[1]
                and "station being dropped" in d_deauth[1], d_deauth[1][:240]))
    out.append(("...and the re-arm is only claimed when a re-arm happened",
                "re-armed" not in d_deauth0[1], d_deauth0[1][:200]))
    out.append(("...and the run that reached nobody is still a RED, errno names and all",
                d_nobody[0] is False and "idle board" in d_nobody[1],
                d_nobody[1][:200]))
    # Q3 and Q4 describe what the RADIO state does to a low block. They stay
    # answerable on a leg whose LOAD claim failed — with the attribution said out loud.
    t_low = phase_table(beats_fragmented(), ruler)
    q3_clean = answer_sockets(t_low, True, True)
    q3_red = answer_sockets(t_low, False, True)
    out.append(("Q3 answers on a leg whose load did not grade, and says the state is "
                "unattributed",
                q3_red[0] is True and "unattributed" in q3_red[1]
                and "unattributed" not in q3_clean[1],
                [q3_clean[1][-60:], q3_red[1][-60:]]))
    out.append(("...and the instrument's own limits say the load did not grade",
                any("load claim did not grade" in c
                    for c in cautions(t_low, beats_fragmented(), ruler, False))
                and not any("load claim did not grade" in c
                            for c in cautions(t_low, beats_fragmented(), ruler, True)),
                "a caution that fires either way is not a caution"))

    # Wiring: the live run must ask the questions the docstring promises.
    import inspect
    src = inspect.getsource(main)
    out.append(("the live run drives all five phases",
                all(f'"{p}"' in src for p in PHASES),
                [p for p in PHASES if f'"{p}"' not in src]))
    # ...and drives them as PHASES, not just mentions them. Dropping one entry
    # from the driver tuple leaves its label in the table loop, so the check
    # above still sees the word: this one asks for the timed entry of every phase
    # and the special action of the three that have one, which is where a phase
    # actually disappears.
    out.append(("...and each phase has a timed entry, and the load/radio phases "
                "have their action",
                all(f'("{p}", args.{PHASE_ARG[p]})' in src for p in PHASES)
                and all(f'name == "{p}"' in src for p in PHASES_WITH_ACTION),
                [p for p in PHASES if f'("{p}", args.{PHASE_ARG[p]})' not in src]
                + [p for p in PHASES_WITH_ACTION if f'name == "{p}"' not in src]))
    # The mapping above must match real flags, or the check just agrees with itself.
    out.append(("...and every phase window is a flag the tool actually takes",
                all(f'"--{PHASE_ARG[p].replace("_", "-")}"' in src for p in PHASES),
                [PHASE_ARG[p] for p in PHASES
                 if f'"--{PHASE_ARG[p].replace("_", "-")}"' not in src]))
    out.append(("...and sends the radio words on the wired link, not the console",
                'hs.ask("WIFI OFF")' in src and 'hs.ask("WIFI ON")' in src,
                "the USB console is a monitor: the firmware reads commands on "
                "UART2 and over the web"))
    out.append(("...and reads `GET HEAP` there at every phase edge",
                "hs.heap()" in src and 'edges.append((name, h, hs.wifi_state()))' in src,
                "two transports, one set of counters: the leg must show they agree, and "
                "the read must be the thing the edge table carries — an edge that "
                "appends None still 'reads' and reports nothing"))
    # Counting the two reads is not enough: deleting the retry leaves ONE read and
    # a passing count. The retry's own log line is the needle — it only exists if
    # the second read exists.
    out.append(("...and a lost answer is retried once before it is a gap",
                "GET HEAP answered nothing; retrying once" in src
                and src.count("hs.heap()") == 2,
                f"{src.count('hs.heap()')} reads per edge: §1 P11's lesson is that one "
                "missing answer is a window fault, not a firmware fact"))
    # Each of the four answers must have a print line in main, matched by its own
    # full sentence: counting a loose prefix like `does the ` finds two of the
    # four and calls a complete run broken — which is this check failing on its
    # own wording, the wrong kind of red.
    out.append(("the answers are actually printed",
                all(f'print(f"  {w}' in src for w in (
                    "does the load fragment the block",
                    "does it unwind when the load stops",
                    "does taking the AP down free it",
                    "does the radio coming back change it")),
                [w for w in ("does the load fragment the block",
                             "does it unwind when the load stops",
                             "does taking the AP down free it",
                             "does the radio coming back change it")
                 if f'print(f"  {w}' not in src]
                or "4 answer lines printed: a grader that is computed and dropped "
                "is the §1 P12 H5 mutation"))
    out.append(("...and grade_leg is called, not skipped",
                "checks = grade_leg(" in src, "checks that never run are checks that pass"))
    out.append(("...and the capture is flushed per phase",
                "on_exit=flush" in src and "\n            flush()" in src,
                "a five-minute leg that dies in its last phase must still leave its "
                "beats: logs/ is the only witness a bench run has"))
    # The other half of the same promise: the exit path, which is the one an
    # exception takes. Checking only `flush()` in main would let a run that raises
    # lose the capture and still call itself safe.
    hsrc = inspect.getsource(Handset)
    out.append(("...and on the exception path, from the session's own exit",
                "if self.on_exit:\n            self.on_exit()" in hsrc,
                "the phase that raised is the phase worth reading — and a hook that is "
                "present and never called is the same thing not happening"))
    out.append(("...and the refusal pairing reaches the check list",
                "checks.append(refusal_pairing(table, counts, ruler))" in src,
                "a pairing computed only inside the selftest grades nothing on metal"))
    # The deauth repair has to be wired end to end: a watcher that never reaches
    # the grader is a log line nobody grades.
    flsrc = inspect.getsource(run_flood)
    out.append(("...and a bench that loses the AP is re-armed and REPORTED, once",
                "on_stalled=" in src and "on_stalled" in flsrc
                and "rejoins += 1" in flsrc
                and "args.min_ok, rejoins)" in src
                and "args.min_ok, rejoins, edges)"
                in src.split("checks = grade_leg")[1],
                "the re-arm count must reach flood_delivered AND grade_leg"))
    # The AP answers are gated on the radio windows, and the gate has to be wired
    # into the live run: an answer function that declines when told, and a live run
    # that tells it. The needles are joined at runtime for the usual reason: written
    # whole, the scan contains the very text it looks for, so it would pass on a
    # file whose live call had been changed — measured, not assumed.
    call3 = "answer_sockets(table, flood_ok, radio_ok" + " is True)"
    call4 = "answer_restored(table, flood_ok, radio_ok" + " is True)"
    gate = "radio_aligned(table, beats, reader" + ".radio_events)"
    out.append(("the AP answers take the radio-window verdict, and the live run "
                "computes it from the console's own lines",
                call3 in src and call4 in src and gate in src,
                "a Q3 that rests on the radio state has to be told what the radio "
                "state was: an answer function with a gate the live run never calls "
                "grades nothing on metal"))
    # The beats and the radio lines are compared against each other, so they have
    # to be stamped by one clock. Leg F found this by reddening, not by guessing:
    # the beat side carried raw monotonic (33 hours of machine uptime) and the
    # console side carried seconds since the reader started.
    beat_clock = "Beat(self.phase, time.monotonic() - " + "t0,"
    out.append(("a beat and a console line are timestamps on the same clock",
                beat_clock in inspect.getsource(BeatReader.run),
                "the radio-window check asks whether a beat falls between two console "
                "lines; two clocks in one file makes every answer from it meaningless"))

    glsrc = inspect.getsource(grade_leg)
    out.append(("the leg's checks include the two radio witnesses, on both transports",
                "radio_aligned(table, beats, radio)" in glsrc
                and 'n.startswith("ap-down")' in glsrc,
                "the console's `wifi: radio down` line and the firmware's own "
                "`WIFI,0,` answer are two statements about the radio; Q3 rests on "
                "both and grade_leg is where they are graded"))
    psrc = inspect.getsource(phase_table)
    out.append(("the phase table carries the ending state, not only the extremes",
                "tail_max" in psrc and "tail_under_ruler" in psrc,
                "Q2 and Q3 are keyed on how a window ended: a table that reports "
                "only min and max cannot ask that question at all"))

    out.append(("...and the load-not-graded caution is driven by the same flag as the answers",
                "cautions(table, beats, ruler, flood_ok)" in src,
                "a caution printed from a different truth value than the answers is "
                "two instruments in one report"))
    # The needles are built at runtime. Written as literals they appear in THIS    # file and the scan fails on itself — which is what the first cut of these two
    # checks did, and the same self-reference trap the §1 P12 scans had to dodge.
    # Honest limit, measured rather than assumed: on 2026-11-29 a `sed` that
    # replaced FIRMWARE_EXPORT_BLOCK with a literal 65536 across this file ALSO
    # rewrote this check, so it passed on the broken file. A scan written in the
    # file it scans can always be edited away by the edit that breaks the rule.
    # The guard that held is the cross-language one: test/test_heapwatch greps this
    # tool from C++ and reddened with "grades memory without the block this header
    # publishes". Keep both; trust the second more.
    whole = Path(__file__).resolve().read_text()
    needle_block = "65" + "536"
    # Code lines only. The scan exists to stop the tool substituting a literal for
    # the header's constant, so it looks at lines that could do that; prose that
    # *names* the number — including the comment above, which describes a mutation
    # — is not a substituted ruler. A comment-stripping scanner is out of scope
    # here; the durable guard for this property is test/test_heapwatch.
    code = [l for l in whole.splitlines() if not l.strip().startswith("#")]
    out.append(("the ruler comes from the firmware, never a literal here",
                "FIRMWARE_EXPORT_BLOCK" in src and needle_block not in "\n".join(code),
                [l.strip()[:80] for l in code if needle_block in l]))
    # The scan asks whether THIS file compiles its own copy of the tail, which is
    # the drift that matters. Scanning for the field names anywhere in the file
    # would fail on this tool's own prose — the docstring has to name `heapbig` to
    # explain what it measures — so it looks at compile calls instead. The scan's
    # own source line contains both words, so the marker is assembled at runtime
    # and cannot match itself.
    marker = "re." + "compile"
    compiled = [l.strip()[:90] for l in whole.splitlines()
                if marker in l and ("heap" + "big" in l or "heap" + "min" in l)]
    # The regex name is joined at runtime HERE, so the only literal occurrences of
    # it in this file are the real import and the real call site. That is what
    # makes the firmware-side scan in test/test_heapwatch mean anything: that scan
    # greps this file for the owner's name in plain text, and a selftest that also
    # mentioned it in plain text would let the scan pass on a tool that had stopped
    # importing it at all.
    tail_name = "HB_" + "HEAP_RE"
    out.append(("the heap tail is hw_accept's regex, not a second copy",
                f"import {tail_name}" in whole
                and f"{tail_name}.search(line)" in whole
                and not compiled, compiled))

    fails = 0
    for name, ok, detail in out:
        if ok is not True:
            fails += 1
        print(f"  [{'PASS' if ok else 'FAIL' if ok is False else 'NOT EVALUATED'}] "
              f"{name}: {detail if ok is not True else ''}"[:400])
    print(f"\n{len(out)} checks, {fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
