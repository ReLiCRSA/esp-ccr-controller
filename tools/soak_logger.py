#!/usr/bin/env python3
"""24 h soak harness for the ESP-CCR M1 board (PLAN.md M1 exit criteria).

Runs headless (no interactive terminal needed). Reads the status lines the
firmware prints every 5 s, logs everything raw, and watches for:
  * HB line gaps      -> SensorTask/HudTask stall or reboot
  * boot banners      -> counted as resets (yank SDA/SCL and see this move)
  * SAFE MODE / FATAL -> the fault-protection stack firing
  * stale=1 / i2cerr / rec growth -> bus health accounting per boot epoch
  * I2C FAULT lines      -> bus faults attributed to bus+chip+failed call
                            (docs/REVIEW.md §1 P10; the core's own unattributable
                            line is counted separately beside it)

Exit code 0 = no unexpected resets in a clean soak (no yanking), 1 otherwise.

Run with PlatformIO's python (has pyserial):
  /home/wernervg/.local/share/pipx/venvs/platformio/bin/python \
      tools/soak_logger.py --port /dev/ttyUSB0 --hours 24

Fault-injection drill during the soak (do physically, note the time):
  1. Yank SCL for ~5 s  -> expect i2cerr/rec growth, stale=1, NO reset.
  2. Yank SDA mid-read  -> same, recovery clocks it free, NO reset.
  3. Replug cleanly     -> fresh=110 returns within ~1 s, counters frozen.
A reset during (1)-(3) is the failure the design promises never to have.
"""
import argparse
import copy
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import serial

HB_RE = re.compile(
    r"^HB st=(\d) c0=(-?\d+) c1=(-?\d+) c2=(-?\d+) fresh=(\d)(\d)(\d) "
    r"smp=(\d+) i2cerr=(\d+) rec=(\d+) vbat=([\d.]+) stale=(\d) batlow=(\d)"
    # Batch E (docs/REVIEW.md 1 P9): the coil rail, appended after batlow — but
    # note WHERE the anchor stops: the regex ends at batlow= on purpose, so a
    # soak that straddles a firmware flash (or a reflash to older firmware
    # mid-drill, which soaks do) still parses every line it can. The optional
    # group carries the rail when the image has it — `.*?` spans the fields
    # that sit BETWEEN batlow= and the appended tail (vote=..cfggen=..),
    # because HB is append-only and vrail= is not adjacent to batlow=.
    # hw_accept.py keeps its own copy of this contract; the two are pinned
    # against each other by `hw_accept.py --selftest` — two graders of one
    # wire format drifting apart is the quiet way a 24 h capture becomes
    # 24 h of nothing.
    r"(?:.*? vrail=([\d.]+) railstate=(\d))?"
    # docs/REVIEW.md §1 P12, appended the same way and with the same optionality.
    # The numbers are the memory story of a web export: free bytes, the lowest
    # free this boot, the biggest CONTIGUOUS block, and the count of web exports
    # refused. Before this tail a soak could report "the board is healthy" about
    # a machine whose dive downloads were failing: the 503 was the only heap
    # telemetry, and it lived in the web layer's answer, not on the console a
    # soak reads. §1 P15 appended `expab` — the streams cut after their 200 —
    # nested optional so a P12..P14 line (heap tail, no expab) still parses.
    r"(?:.*? heap=(\d+) heapmin=(\d+) heapbig=(\d+) expref=(\d+)"
    r"(?: expab=(\d+))?)?"
)
HB_PERIOD_S = 5.0
GAP_FAULT_S = 15.0  # >3 missed status lines -> treat as stall/reset event

# docs/REVIEW.md §1 P10: the attributable sentence the two transports print for
# every failed transaction (formatter pinned by test/test_i2cfault:
# src/sensors/i2c_fault.h), and the Arduino core's own UNattributable line that
# appears beside some of them. Both are counted, separately on purpose: a core
# line with no attributable sentence means a Wire user OUTSIDE the two
# transports, and that distinction is the whole finding. This is the count the
# 24 h bench half of §1 P10 asks for; the raw log carries the timestamps.
I2C_FAULT_RE = re.compile(
    r"^I2C FAULT bus=(\S+) sda=(\d+) scl=(\d+) addr=(0x[0-9A-F]{2}) "
    r"op=(\S+) len=(\d+)$")
CORE_I2C_RE = re.compile(r"requestFrom\(\): i2cWriteReadNonStop returned Error")


def apply_i2c_fault(m, stats) -> str:
    """Fold one attributable fault line into the counts; returns its key.
    Split out of the read loop like apply_hb, so the counting is gradeable by
    --selftest without a port or a board."""
    key = f"{m.group(1)}/{m.group(5)}/{m.group(4)}"
    stats["i2c_fault_lines"] += 1
    stats["i2c_faults"][key] = stats["i2c_faults"].get(key, 0) + 1
    return key


def apply_hb(m, stats) -> dict:
    """Fold one HB_RE match into the soak stats. Split out of the read loop
    so the counting — the part a drift in the wire format breaks silently —
    is gradeable by --selftest without a port or a board. The rail counters
    stay SEPARATE from batlow on purpose: a rail complaint with the pack
    healthy is the §1 P9 case, and folding it into one word puts us back to
    not knowing which power rail a soak actually watched. The heap counters
    (§1 P12) are separate for the same reason: "the board rebooted" and "the
    board refused a diver's download" are two different complaints, and the
    second one used to be invisible here entirely."""
    smp, cerr, rec = int(m.group(8)), int(m.group(9)), int(m.group(10))
    stats["max_i2cerr"] = max(stats["max_i2cerr"], cerr)
    stats["max_rec"] = max(stats["max_rec"], rec)
    if m.group(12) == "1":
        stats["stale_lines"] += 1
    if m.group(13) == "1":
        stats["batlow_lines"] += 1
    last = {
        "c": [int(m.group(i)) for i in (2, 3, 4)],
        "fresh": m.group(5) + m.group(6) + m.group(7),
        "smp": smp, "i2cerr": cerr, "rec": rec,
        "vbat": float(m.group(11)),
    }
    # groups 14/15: the rail tail (see HB_RE). Absent on a pre-batch-E
    # image; a 3 on a batch-E image is a statement about the BUILD, not a
    # fault — and the soak record should say how long that was true.
    vrail, railstate = m.group(14), m.group(15)
    if railstate is None:
        stats["rail_pre_batch_e_lines"] += 1
    else:
        last["vrail"] = float(vrail)
        last["railstate"] = int(railstate)
        if railstate == "1":
            stats["rail_low_lines"] += 1
        elif railstate == "2":
            stats["rail_high_lines"] += 1
        elif railstate == "3":
            stats["rail_unseen_lines"] += 1
    # last_stats mirrors the LAST line, not the last line with a rail: the
    # straddled-reflash soak must not carry a stale rail reading forward from
    # an image that no longer reports one.
    stats["last_stats"] = last
    # groups 16..19: the heap tail (docs/REVIEW.md §1 P12). Absent on an image
    # from before 2026-11-29, which is the case the optional group exists for:
    # a soak that straddles that flash must keep reading, and the record should
    # say how many lines came from an image that could not say.
    heap, hmin, hbig, href, habs = (m.group(16), m.group(17), m.group(18),
                                    m.group(19), m.group(20))
    if hbig is None:
        stats["heap_pre_p12_lines"] += 1
    else:
        if habs is None:
            # A §1 P12..P14 line: heap yes, aborts unknown. Counted separately
            # so a straddled reflash reads in the summary as "the cut-stream
            # number only exists from this line on", never as a quiet zero.
            stats["heap_pre_p15_lines"] += 1
        free, floor, block, refusals = (int(heap), int(hmin), int(hbig), int(href))
        last["heap"] = free
        last["heapmin"] = floor
        last["heapbig"] = block
        last["expref"] = refusals
        if habs is not None:
            last["expab"] = int(habs)
        # `heapmin=` is the board's own floor across the whole boot — including
        # windows with no export and no web command, which is what the beat
        # sampling buys. The two minima here are the SOAK's, over the lines it
        # actually saw, and they can be higher: a low point between two beats is
        # not in the capture.
        stats["heap_min_free"] = free if stats["heap_min_free"] is None else min(
            stats["heap_min_free"], free)
        stats["heap_floor"] = floor if stats["heap_floor"] is None else min(
            stats["heap_floor"], floor)
        stats["heap_min_block"] = block if stats["heap_min_block"] is None else min(
            stats["heap_min_block"], block)
        # expref= is CUMULATIVE SINCE THIS BOOT, so it is a per-boot maximum, not
        # a soak total: a reboot restarts it. The line count is the total-ish
        # number, and both are reported because neither alone is honest.
        stats["heap_refusal_max"] = max(stats["heap_refusal_max"], refusals)
        if refusals:
            stats["heap_refusal_lines"] += 1
        # expab= is the same kind of counter — per boot, monotone — for streams
        # the board cut after the 200 went out (§1 P15).
        if habs is not None:
            stats["heap_abort_max"] = max(stats["heap_abort_max"], int(habs))
            if int(habs):
                stats["heap_abort_lines"] += 1
    # last_stats mirrors the LAST line for the heap too: a pre-P12 line clears
    # the heap keys rather than carrying a reading forward from an image that no
    # longer reports one.
    stats["last_stats"] = last
    return last


def selftest() -> int:
    """Grade apply_hb — the counting — without a port or a board. The regex
    contract itself is pinned in hw_accept.py --selftest (the two graders'
    HB_RE copies joined); this half pins what the soak SUMMARY says once a
    line has matched: every railstate counted under its own name, the
    straddled-reflash case (a pre-batch-E line clears the rail keys from
    last_stats rather than carrying a stale reading forward from an image
    that no longer reports one), and the pre-existing counters undisturbed."""
    base_stats = {
        "boots": 0, "safe_boots": 0, "fatal": 0, "hb_lines": 0, "gap_events": 0,
        "stale_lines": 0, "batlow_lines": 0,
        "rail_low_lines": 0, "rail_high_lines": 0, "rail_unseen_lines": 0,
        "rail_pre_batch_e_lines": 0,
        "heap_pre_p12_lines": 0, "heap_pre_p15_lines": 0, "heap_min_free": None,
        "heap_floor": None, "heap_min_block": None, "heap_refusal_max": 0,
        "heap_refusal_lines": 0, "heap_abort_max": 0, "heap_abort_lines": 0,
        "last_stats": None, "max_i2cerr": 0, "max_rec": 0,
        "i2c_fault_lines": 0, "i2c_faults": {}, "core_i2c_lines": 0,
    }
    hb = ("HB st=1 c0=2050 c1=2049 c2=2051 fresh=111 smp=120 i2cerr=3 "
          "rec=1 vbat=3.64 stale=0 batlow=0 vote=1.320 sp=1.30 al=0x0000 "
          "mode=0 pulses=4 sol=0 ctrl=1 stk=1408 u2stk=1536 worst=45 "
          "logskip=0 surfskip=0 contskip=0 cfggen=4/4 vrail={v} railstate={r}")
    shapes = [("3", "rail_unseen_lines"), ("0", None), ("1", "rail_low_lines"),
              ("2", "rail_high_lines")]
    stats = copy.deepcopy(base_stats)
    fails = []
    fixtures = 0
    for rstate, key in shapes:
        stats["hb_lines"] += 1
        fixtures += 1
        m = HB_RE.match(hb.format(v="11.90" if rstate != "3" else "0.00", r=rstate))
        if not m:
            fails.append(f"railstate={rstate} line did not match HB_RE at all")
            continue
        last = apply_hb(m, stats)
        want = {"3": 0.0, "0": 11.9, "1": 11.9, "2": 11.9}[rstate]
        if last.get("vrail") != want or last.get("railstate") != int(rstate):
            fails.append(f"railstate={rstate}: last_stats {last}")
        if key and stats[key] != 1:
            fails.append(f"railstate={rstate} did not count under {key}")
    # the straddle: a pre-batch-E line after a rail line clears the keys
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb.split(" vrail=")[0])
    last = apply_hb(m, stats)
    if "vrail" in last or stats["rail_pre_batch_e_lines"] != 1:
        fails.append(f"pre-batch-E line did not clear/counter: {last}")
    # the pre-existing counters, undisturbed by any of this
    if (stats["max_i2cerr"] != 3 or stats["max_rec"] != 1
            or stats["stale_lines"] != 0 or stats["batlow_lines"] != 0):
        fails.append(f"legacy counters drifted: {stats}")

    # ---- the §1 P12 heap tail -------------------------------------------
    # This is the half that made the finding real: the floods of 2026-11-28/29
    # refused exports (6 of 62 dive CSVs; then /surface.csv twice) and the soak
    # capture beside them said nothing about memory. A soak that cannot see
    # heapbig= cannot say which floods COULD NOT have served an export.
    stats = copy.deepcopy(base_stats)
    full = hb.format(v="11.90", r="3") + " heap=181234 heapmin=96000 heapbig=70000 expref=0"
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(full)
    if not m:
        fails.append("a heap-tail line did not match HB_RE: the parser does not know the field")
    else:
        last = apply_hb(m, stats)
        if (last.get("heapbig") != 70000 or last.get("heapmin") != 96000
                or stats["heap_min_block"] != 70000 or stats["heap_floor"] != 96000):
            fails.append(f"heap tail not folded into the stats: {last} {stats}")
        if stats["heap_refusal_lines"] or stats["heap_refusal_max"]:
            fails.append("expref=0 counted as a refusal")

    # Lower everywhere, and a refusal: the minima move down, the per-boot refusal
    # maximum moves up, and the refusal is visible as a line count too.
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb.format(v="11.90", r="3")
                    + " heap=88000 heapmin=88000 heapbig=41000 expref=2")
    last = apply_hb(m, stats)
    if stats["heap_min_block"] != 41000 or stats["heap_min_free"] != 88000:
        fails.append(f"minima did not move down: {stats}")
    if stats["heap_floor"] != 88000:
        fails.append(f"heap_floor is not the lowest heapmin= seen: {stats}")
    if stats["heap_refusal_max"] != 2 or stats["heap_refusal_lines"] != 1:
        fails.append(f"expref=2 not counted: {stats}")

    # The mid-update shape heapwatch.cpp documents: a lower sample can be stored
    # before its floor lands, so one line can briefly carry heapmin > heap. The
    # soak must report both numbers as they arrived, not "fix" the ordering.
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb.format(v="11.90", r="3")
                    + " heap=90000 heapmin=96000 heapbig=64000 expref=2")
    last = apply_hb(m, stats)
    if last.get("heapmin") != 96000 or last.get("heap") != 90000:
        fails.append(f"a line with heapmin above heap was rewritten or dropped: {last}")
    if stats["heap_floor"] != 88000:
        fails.append(f"heap_floor should still be the low heapmin= (88000), got "
                     f"{stats['heap_floor']}: the soak's floor is taken from heapmin=, "
                     f"not from the per-line heap= samples")

    # ---- the §1 P15 append ------------------------------------------------
    # `expab=` on the same tail: the streams the board cut after the 200. A
    # soak that counts refusals but not cuts grades a download that half-arrived
    # as a success.
    full15 = full + " expab=1"
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(full15)
    if not m:
        fails.append("an expab= line did not match HB_RE: the parser does not know "
                     "the §1 P15 append")
    else:
        last = apply_hb(m, stats)
        if last.get("expab") != 1 or stats["heap_abort_max"] != 1 \
                or stats["heap_abort_lines"] != 1:
            fails.append(f"expab=1 not folded into the stats: {last} {stats}")
        if stats["heap_min_block"] != 41000:
            fails.append("the expab line disturbed the block minima: the append must "
                         "not move an existing group")

    # A P12..P14 line (heap tail, no expab=): the line still parses and the
    # missing number is COUNTED as unknown, not defaulted to zero.
    stats["hb_lines"] += 1
    fixtures += 1
    pre15_before = stats["heap_pre_p15_lines"]
    m = HB_RE.match(full)      # the P12 shape, deliberately without the append
    last = apply_hb(m, stats)
    if "expab" in last or stats["heap_pre_p15_lines"] != pre15_before + 1:
        fails.append(f"a pre-P15 line was read as expab=0: unknown must stay unknown "
                     f"({last})")
    if stats["heap_abort_max"] != 1:
        fails.append(f"a pre-P15 line reset or faked the abort counter: {stats}")
    # and the summary says which beats could not know
    note = heap_summary_line(stats)
    if "expab" not in note or "streams cut" not in note:
        fails.append(f"the soak summary never mentions the cut-stream counter: {note}")

    # The straddle, heap edition: an image without the tail clears the keys.
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(full.split(" heap=")[0])
    last = apply_hb(m, stats)
    if "heapbig" in last or stats["heap_pre_p12_lines"] != 1:
        fails.append(f"pre-P12 line did not clear/counter the heap keys: {last}")
    if stats["heap_min_block"] != 41000:
        fails.append(f"a pre-P12 line reset the soak's block minimum: {stats}")

    # ---- the §1 P10 attributable fault lines --------------------------------
    # The lines below are the REAL witness of 2026-11-29 20:11:17-19
    # (logs/soak_20261129_201110.log): three MS5837-slot probes at boot and the
    # 0x5C identity-probe sentence printed right after the core's own
    # `Wire.cpp:499` line, one beat before `depth: LPS28DFW @0x5D ready`.
    # The counters must key them apart, and near-misses — a lowercase address,
    # a stripped field, an HB line — must NOT count as attributable faults.
    stats = copy.deepcopy(base_stats)
    witnessed = [
        "I2C FAULT bus=Wire1 sda=19 scl=18 addr=0x76 op=endTransmission len=1",
        "I2C FAULT bus=Wire1 sda=19 scl=18 addr=0x5C op=requestFrom len=1",
    ]
    for line, want in ((witnessed[0], 3), (witnessed[1], 1)):
        m = I2C_FAULT_RE.match(line)
        if not m:
            fails.append(f"a witnessed fault line did not match: {line}")
            continue
        fixtures += 1
        for _ in range(want):
            apply_i2c_fault(m, stats)
    if stats["i2c_fault_lines"] != 4:
        fails.append(f"attributable fault lines miscounted: {stats}")
    if (stats["i2c_faults"].get("Wire1/endTransmission/0x76") != 3
            or stats["i2c_faults"].get("Wire1/requestFrom/0x5C") != 1):
        fails.append(f"fault keys not kept apart: {stats['i2c_faults']}")
    # The core's own line counts SEPARATELY — pairing the two counts is the
    # diagnosis (a core complaint with no attributable sentence = a Wire user
    # outside the two transports). And near-misses must not match.
    fixtures += 1
    if not CORE_I2C_RE.search("[  2519][E][Wire.cpp:499] requestFrom(): "
                              "i2cWriteReadNonStop returned Error -1"):
        fails.append("the core's own line does not match CORE_I2C_RE")
    for near in ("I2C FAULT bus=Wire1 sda=19 scl=18 addr=0x5c op=requestFrom len=1",
                 "I2C FAULT bus=Wire1 addr=0x5C op=requestFrom len=1",
                 hb.format(v="11.90", r="3")):
        fixtures += 1
        if I2C_FAULT_RE.match(near):
            fails.append(f"near-miss counted as an attributable fault: {near[:48]}")

    for f in fails:
        print(f"[soak selftest] FAIL: {f}")
    print(f"[soak selftest] {fixtures} fixtures, {len(fails)} failure(s)")
    return 1 if fails else 0


def heap_summary_line(stats) -> str:
    """The §1 P12 sentence for the soak record, in words a reader can act on.

    The comparison against the export block is made against the FIRMWARE'S number
    — hw_accept.py reads kExportBlock out of src/comms/heapwatch.h — because a
    remembered 65536 is a grade that quietly stops meaning anything the day the
    firmware changes. If the header cannot be read, the numbers are still printed
    and the sentence says the comparison was not made."""
    if stats["heap_min_block"] is None:
        return (f"heap: never reported ({stats['heap_pre_p12_lines']} beats came from an "
                "image with no heap tail) — a refused export would still be invisible "
                "in this capture")
    line = (f"heap: min free {stats['heap_min_free']}, board floor {stats['heap_floor']}, "
            f"biggest block ever seen down to {stats['heap_min_block']}, "
            f"exports refused {stats['heap_refusal_max']} (max in one boot, "
            f"{stats['heap_refusal_lines']} beats carrying one), "
            f"streams cut {stats['heap_abort_max']} (max in one boot, "
            f"{stats['heap_abort_lines']} beats carrying one)")
    try:
        import hw_accept
        need = hw_accept.firmware_export_block()
    except Exception as e:                                    # noqa: BLE001
        return line + f" [export block not read: {e}]"
    if stats["heap_min_block"] < need:
        # Since §1 P15 (2026-11-29) NO route mallocs this block: the sentence
        # names what the number means now — a beat where the buffered routes
        # that existed before that change could not have served a download, and
        # a headroom level every leg is still graded against.
        line += (f" — under the {need} B ruler §1 P13 graded the buffered export "
                 f"routes against; post-P15 routes stream and need no such block, "
                 f"so on current firmware this is headroom, not a refusal")
    else:
        line += f" — every beat held the {need} B ruler (§1 P15: no route asks for it now)"
    if stats["heap_refusal_max"] and stats["heap_min_block"] >= need:
        line += (" !! refusals happened while a block that size WAS available: "
                 "post-P15 the only refusal left is the response object itself, so "
                 "this is that, or a regression")
    if stats["heap_pre_p15_lines"]:
        line += (f" [{stats['heap_pre_p15_lines']} beats carried the heap tail but no "
                 "expab= — the cut-stream number only exists from the §1 P15 flash on]")
    return line


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--logdir", default="logs")
    ap.add_argument("--selftest", action="store_true",
                    help="grade the HB counting on fixture lines and exit "
                         "(no port opened — safe next to a live bench)")
    args = ap.parse_args()
    if args.selftest:
        return selftest()

    logdir = Path(args.logdir)
    logdir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_path = logdir / f"soak_{stamp}.log"
    sum_path = logdir / f"soak_{stamp}_summary.json"

    stats = {
        "started": datetime.now().isoformat(),
        "boots": 0,
        "safe_boots": 0,
        "fatal": 0,
        "hb_lines": 0,
        "gap_events": 0,
        "stale_lines": 0,
        "batlow_lines": 0,
        # Rail accounting (docs/REVIEW.md 1 P9), kept separate from batlow:
        # a rail complaint with `vbat` healthy is the exact case this soak
        # exists to accumulate history for, and folding it into batlow would
        # put us back to one word for two faults. rail_unseen_lines counts
        # HB lines whose image reports railstate=3 — today's answer on an
        # unfitted board, and the soak record should say how long that was
        # true rather than leaving a reader to diff firmware dates.
        "rail_low_lines": 0,       # railstate=1
        "rail_high_lines": 0,      # railstate=2
        "rail_unseen_lines": 0,    # railstate=3 (not sensed)
        "rail_pre_batch_e_lines": 0,  # HB line with no rail field at all
        # Memory (docs/REVIEW.md §1 P12). heap_floor is the board's own floor for
        # the whole boot; heap_min_free/heap_min_block are the SOAK's minima over
        # the beats it saw, and heap_min_block is the one that decides whether a
        # web export COULD have been served: both export routes malloc one
        # contiguous block (heapwatch.h's kExportBlock), so a beat with a smaller
        # biggest block is a beat where a diver's phone was going to be refused.
        "heap_pre_p12_lines": 0,
        "heap_pre_p15_lines": 0,   # heap tail present, no expab=: pre-§1 P15 beats
        "heap_min_free": None,
        "heap_floor": None,
        "heap_min_block": None,
        "heap_refusal_max": 0,     # max expref= seen in one boot (per-boot counter)
        "heap_refusal_lines": 0,   # beats that carried a nonzero expref=
        "heap_abort_max": 0,       # max expab= seen in one boot (same shape)
        "heap_abort_lines": 0,     # beats that carried a nonzero expab=
        "last_stats": None,
        "max_i2cerr": 0,   # max per-epoch counters seen
        "max_rec": 0,
        # docs/REVIEW.md §1 P10: bus faults named by bus+chip+call (the
        # transports' attributable sentence) and the core's unattributable
        # line counted separately. Not part of the exit-code gate: boot-time
        # identity probes fault by design, so counting is observation, not
        # a verdict — the same stance as the heap counters.
        "i2c_fault_lines": 0,
        "i2c_faults": {},      # "bus/op/addr" -> count
        "core_i2c_lines": 0,   # the core's own requestFrom error line
    }

    ser = serial.Serial(args.port, args.baud, timeout=1.0)
    print(f"[soak] {time.strftime('%X')} logging raw to {raw_path}")
    t_end = time.monotonic() + args.hours * 3600.0
    last_hb = time.monotonic()
    heap_was_said = False   # the refusal shout is once per soak, not once per beat
    abort_was_said = False  # same, for the cut-stream shout

    with raw_path.open("a", buffering=1) as raw:
        buf = b""
        while time.monotonic() < t_end:
            chunk = ser.read(256)
            if chunk:
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    raw.write(f"[{time.strftime('%X')}] {line}\n")

                    if "M1 boot" in line:
                        stats["boots"] += 1
                        print(f"[soak] {time.strftime('%X')} BOOT #{stats['boots']}")
                    elif "SAFE MODE" in line:
                        stats["safe_boots"] += 1
                        print(f"[soak] {time.strftime('%X')} ** SAFE MODE **")
                    elif "FATAL" in line or "PRIOR FAULT" in line:
                        stats["fatal"] += 1
                        print(f"[soak] {time.strftime('%X')} ** {line} **")

                    mf = I2C_FAULT_RE.match(line)
                    if mf:
                        key = apply_i2c_fault(mf, stats)
                        if stats["i2c_fault_lines"] == 1:
                            print(f"[soak] {time.strftime('%X')} i2c bus fault "
                                  f"attributed: {key} (§1 P10 — later ones count "
                                  "quietly; the raw log carries every timestamp)")
                    elif CORE_I2C_RE.search(line):
                        stats["core_i2c_lines"] += 1

                    m = HB_RE.match(line)
                    if m:
                        stats["hb_lines"] += 1
                        last_hb = time.monotonic()
                        last = apply_hb(m, stats)
                        smp, cerr, rec = last["smp"], last["i2cerr"], last["rec"]
                        vrail, railstate = m.group(14), m.group(15)
                        # live one-liner so `tail`/nohup.out stays readable
                        rail_txt = ("" if railstate is None else
                                    f" vrail={vrail} railstate={railstate}")
                        heap_txt = ("" if m.group(18) is None else
                                    f" heap={m.group(16)} big={m.group(18)} "
                                    f"expref={m.group(19)}"
                                    + (f" expab={m.group(20)}"
                                       if m.group(20) is not None else ""))
                        if stats["heap_refusal_max"] and not heap_was_said:
                            heap_was_said = True
                            print(f"[soak] {time.strftime('%X')} !! web exports "
                                  f"refused: expref={m.group(19)} — a diver's "
                                  f"download did not arrive and this is the first "
                                  f"place it shows (docs/REVIEW.md §1 P12)")
                        if stats["heap_abort_max"] and not abort_was_said:
                            abort_was_said = True
                            print(f"[soak] {time.strftime('%X')} !! export streams "
                                  f"cut mid-download: expab={m.group(20)} — a client "
                                  f"holds a short file and this counter is the "
                                  f"board's only word about it (docs/REVIEW.md §1 P15)")
                        print(f"[soak] {time.strftime('%X')} cells={last['c']} "
                              f"fresh={last['fresh']} smp={smp} "
                              f"i2cerr={cerr} rec={rec} boots={stats['boots']}"
                              f"{rail_txt}{heap_txt}")

            if time.monotonic() - last_hb > GAP_FAULT_S:
                stats["gap_events"] += 1
                last_hb = time.monotonic()  # re-arm, avoid spam
                print(f"[soak] {time.strftime('%X')} !! NO STATUS LINES for "
                      f">{GAP_FAULT_S:.0f}s (stall or reboot?)")

    stats["finished"] = datetime.now().isoformat()
    stats["heap_note"] = heap_summary_line(stats)
    if stats["i2c_fault_lines"] or stats["core_i2c_lines"]:
        keys = ", ".join(f"{k} x{v}"
                         for k, v in sorted(stats["i2c_faults"].items()))
        stats["i2c_note"] = (
            f"i2c faults (§1 P10): {stats['i2c_fault_lines']} attributable — "
            f"{keys}; the core's own unattributable line appeared "
            f"{stats['core_i2c_lines']} time(s)")
    sum_path.write_text(json.dumps(stats, indent=2))
    print(f"[soak] done. boots={stats['boots']} safe={stats['safe_boots']} "
          f"fatal={stats['fatal']} gaps={stats['gap_events']} "
          f"rail(low/high/unseen)={stats['rail_low_lines']}/"
          f"{stats['rail_high_lines']}/{stats['rail_unseen_lines']} -> {sum_path}")
    print(f"[soak] {stats['heap_note']}")
    if "i2c_note" in stats:
        print(f"[soak] {stats['i2c_note']}")
    # The clean gate stays boots-and-gaps on purpose. A refused export needs a
    # client to ask for one, and a 24 h soak usually has no browser attached:
    # failing the soak's exit code on a refusal would be a gate about whether
    # someone happened to press Download. The number is in the record and shouted
    # once on the console; that is what makes it visible without making it a gate.
    clean = stats["boots"] <= 1 and stats["gap_events"] == 0
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main())
