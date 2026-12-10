#!/usr/bin/env python3
"""24 h soak harness for the ESP-CCR M1 board (PLAN.md M1 exit criteria).

Runs headless (no interactive terminal needed). Reads the status lines the
firmware prints every 5 s, logs everything raw, and watches for:
  * HB line gaps      -> SensorTask/HudTask stall or reboot
  * boot banners      -> counted as resets (yank SDA/SCL and see this move)
  * SAFE MODE / FATAL -> the fault-protection stack firing
  * IDF panic lines -> an unsolicited crash, counted under its own name and in
                       the exit-code gate. Its register dump is NOT text: the
                       bytes of any line that does not round-trip through UTF-8
                       go verbatim to soak_<stamp>_capture.bin, because on
                       2026-11-30 21:45 the text log kept the panic's CLASS and
                       destroyed its PC/backtrace (see capture_line)
  * stale=1 / i2cerr / rec growth -> bus health accounting per boot epoch
  * I2C FAULT lines      -> bus faults attributed to bus+chip+failed call
                            (docs/REVIEW.md §1 P10; the core's own unattributable
                            line is counted separately beside it)

Exit code 0 = no unexpected resets AND no panic in a clean soak (no yanking),
1 otherwise.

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
    # because HB is append-only and railstate= is not adjacent to batlow=.
    # hw_accept.py keeps its own copy of this contract; the two are pinned
    # against each other by `hw_accept.py --selftest` — two graders of one
    # wire format drifting apart is the quiet way a 24 h capture becomes
    # 24 h of nothing.
    # `vrail=` is OPTIONAL inside the group: batch E published `vrail= railstate=`
    # as a pair, and the 2026-12-03 fire-witness re-spec took the diagnostic
    # volts back out (idle value = the ADC floor through an 11:1 divider, which
    # reads as a fault to anyone who has not metered it) while leaving the
    # verdict. Captures taken before that flash still carry it, so both shapes
    # must parse. Verdict codes after 2026-12-03: 0 sensed and no fault
    # witnessed, 1 FIRE WITHOUT RAIL (a commanded window under the pull-in
    # line), 2 above the coil's rating (divider fault), 3 NOT SENSED, 4 at
    # drive level with nothing commanded. Codes 1/2 had band meanings before
    # that date; the counter keys below keep their names across the change and
    # the review item documents both eras.
    r"(?:.*? (?:vrail=([\d.]+) )?railstate=(\d))?"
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
    # The rail FIRE WITNESS counters, appended after the heap tail on
    # 2026-12-03 under the same append-only rule: drive windows judged since
    # boot, how many never reached the pull-in line, and the peak of the last
    # judged window at the pin, in millivolts. This is what lets a soak answer
    # "was the valve actually fed when it was commanded" instead of trusting
    # pulses=; a line with railstate= but no tail is pre-re-spec firmware, and
    # the soak says how long that was true (rail_pre_fire_lines).
    r"(?:.*? rfires=(\d+) rmiss=(\d+) rmax=(\d+)(?: rblind=(\d+))?)?"
    # ...and `stkslot=`, appended after rblind= on 2026-12-04 (docs/REVIEW.md
    # §1 P21): WHICH task holds the `stk=` floor. `stk=` has always been
    # stackwatch::worstFree() — the minimum over all six tasks — and every
    # capture on file predating this field read it as "control's" because
    # control was in fact the tightest task. Naming it is what lets a soak say
    # "the floor belongs to supervisor, and it has been supervisor for 24 h".
    # Optional for the same era reason as every other tail here.
    r"(?: stkslot=(\S+))?"
)
# The pair `stkslot=` is folded with, read off the line rather than from HB_RE's
# group numbering: `stk=` was never a numbered group here (a soak had no use for
# it before §1 P21 closed), and renumbering a 24-group contract that hw_accept
# pins against is how two graders of one wire format drift apart.
HB_STK_RE = re.compile(r"\bstk=(\d+)\b")
HB_STKSLOT_RE = re.compile(r"\bstkslot=(\S+)")
# The CYCLE tail: `worst= logskip= surfskip= contskip=`. Read off the line like the
# stk pair, not as an HB_RE group — HB_RE deliberately ends its anchor at `batlow=`
# so a capture that straddles a firmware flash still parses (see the note there).
# This tail is the one the 24 h witness most needs and did not have: the three
# counters are how many records the machine dropped — a dive-file row, a surface
# verdict record, a continuity snapshot — and until now a soak could only report
# "boots=1 gaps=0" about a run whose log was quietly losing rows. §1 P25 counted
# `surfskip=1` in 7 of 7 dive-creating acceptance runs; none of those runs were
# soak-gradable on that fact. Cumulative since boot, so the honest fold is the
# MAXIMUM per boot-window, exactly like `expref=` (the note there).
HB_CYCLE_RE = re.compile(r"\bworst=(\d+) logskip=(\d+) surfskip=(\d+) contskip=(\d+)\b")
# The ring-state tail D3 appends after `stkslot=`: how many verdict records are waiting on
# HudTask, how many readable records are on flash (the store's cached count, so `-1` means
# "no pass yet"), and how many full-ring compactions this boot has done. Read off the line
# like the cycle tail, never as an HB_RE group. `hb_surf_lines`/`hb_surf_pre_lines` keep the
# era split: a beat from an image without the tail is absence, not a zero-queue claim.
HB_SURF_RE = re.compile(r"\bsurfpend=(\d+) surfill=(-?\d+) surfcomp=(\d+)\b")
# The P24(iii) rail-input witness at the HB tail: peak node mV on the undriven
# path since boot. Paired with `railstate=` — a capture showing railstate=4 can
# read railumax= and judge whether the latch had real evidence.
HB_RAILU_RE = re.compile(r"\brailumax=(\d+)\b")
# P25 (c)'s seq-range half, ruled 2026-12-07: the lowest sequence still readable
# on flash. Paired with surfill= (the count) it states the live seq range on
# every beat — the file is append-ordered and contiguous, so hi = lo + fill - 1.
# -1 = "no pass over the file yet": the tail is PRESENT, the measurement is not,
# and the fold keeps those facts apart.
HB_SURFLO_RE = re.compile(r"\bsurflo=(-?\d+)\b")
HB_WREQ_RE = re.compile(r"\bwreq=(\d+)\b")
HB_WCHURN_RE = re.compile(r"\bwchurn=(\d+)\b")
# §1 P25 (c) ratio half, 2026-12-10: `surfpost=` verdict records posted into the
# surface gate since boot, `surfdrain=` drain passes attempted. The pair is the
# "100 ms budget wins the first pass" claim — drain ~= posts means no pending
# record ever needed a retry. Era split as usual: no tail is absence, not zeros.
HB_SURFGATE_RE = re.compile(r"\bsurfpost=(\d+) surfdrain=(\d+)\b")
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

# docs/REVIEW.md §1 P10's instrument gap, closed 2026-12-04. The P13 crater capture
# (logs/p13_fragment_20261129_f.log) holds 63 non-`HB` lines and classify_line()
# counted none of them: it knew boot, SAFE, fatal, panic, I²C and gap shapes, and the
# radio stack's own error lines were not a shape — so a soak could exit 0 while the
# Wi-Fi stack printed errors for 40 s. Two shapes, because two layers print, and both
# come off that capture rather than off a guess:
#   [26939509][E][AsyncTCP.cpp:2262] tcp_accept(): _accept failed: pcb is NULL
#   E (27175049) wifi_init_default: netstack cb reg failed with 12308
# the Arduino-cores form `[ms][E][File.cpp:NN] fn(): msg`, the IDF form `E (us) comp: msg`.
CORE_ERR_RE = re.compile(r"\[\d+\]\[E\]\[[\w.]+:\d+\]|\bE \(\d+\) ")
# The radio/transport half of those lines: the files and IDF components that ARE the
# Wi-Fi stack. The split is graded in both directions by --selftest (benign radio
# chatter must not count; a core error that is NOT radio must not count as radio),
# because an allowlist that quietly stops matching is exactly how the cluster went
# invisible the first time.
RADIO_COMP_RE = re.compile(
    r"AsyncTCP|WiFi|esp_wifi|esp_netif|esp_phy|\bwifi[\w:]*")
# The other thing those captures actually hold. Replaying them (§1 P10's gap witness)
# counted 296 E-level core lines: 38 radio, and 258 of ONE sentence —
#   [21602322][E][vfs_api.cpp:105] open(): /littlefs/app.js does not exist, no permits for creation
# the Arduino core complaining that the web layer asked for a static file this build
# does not carry (the page ships inside the app image). That is noise with a name, and
# naming it is what keeps a soak summary's "296 error lines" from reading like a fault
# and from hiding the one error line that would matter.
FS_MISSING_RE = re.compile(r"does not exist, no permits for creation")


def apply_i2c_fault(m, stats) -> str:
    """Fold one attributable fault line into the counts; returns its key.
    Split out of the read loop like apply_hb, so the counting is gradeable by
    --selftest without a port or a board."""
    key = f"{m.group(1)}/{m.group(5)}/{m.group(4)}"
    stats["i2c_fault_lines"] += 1
    stats["i2c_faults"][key] = stats["i2c_faults"].get(key, 0) + 1
    return key


def soak_is_clean(stats: dict) -> bool:
    """The soak's exit-code gate, split out so --selftest can grade the DECISION
    and not just the counters (the flag_failures lesson, 2026-12-06: a rule that
    lives inside main() is a rule no fixture can redden).

    The clean gate stays boots-and-gaps-and-panics at its core. A refused export
    needs a client to ask for one, so it is reported, not gated. The three loss
    counters DID join the gate on 2026-12-06: they do not depend on anyone
    pressing Download — the machine dropped its own record — and §1 P25 showed a
    lost surface verdict is a fact about the dive.

    §1 P29 hardened the gate the next night, on a live witness: the 2026-12-08
    capture's task_wdt panic printed its banner and `abort() was called` but no
    `panic'ed`/`Guru Meditation` line (panic_lines stayed 0), and its crash boot
    was the ONE boot the logger ever saw — the 23:07 boot predated the logger,
    so the crash boot silently consumed the `boots <= 1` allowance. A crash had
    boots=1, safe_boots=2, panic_lines=0: every gate term green. Now the
    watchdog banner and the SAFE entry are gated under their own names, and the
    gate no longer depends on the accident of whether the startup boot happened
    to fall inside the logger's window.
    """
    return (stats["boots"] <= 1 and stats["gap_events"] == 0
            and stats["panic_lines"] == 0
            and stats["twdt_lines"] == 0 and stats["safe_boots"] == 0
            and stats["max_logskip"] == 0 and stats["max_surfskip"] == 0
            and stats["max_contskip"] == 0)


def new_stats() -> dict:
    """The ONE counter vocabulary for a soak capture.

    Three copies of this dict used to exist — the live run, `--selftest`'s
    `base_stats`, and `soak_replay.py`'s `BASE` — and they drifted: a beat field
    added in 2026-12-04 (`rblind=`, `stkslot=`, the §1 P10 error buckets) was in the
    live dict and not in the replay copy, so replaying a current capture died with
    `KeyError: max_rblind` (2026-12-06). One constructor means a counter cannot be
    added in one place and crash in another.
    """
    return {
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
        # HB lines whose image reports railstate=3 — an unfitted/unread build,
        # and the soak record should say how long that was true rather than
        # leaving a reader to diff firmware dates. Since the 2026-12-03 fire-
        # witness re-spec, rail_fire_lines counts FIRE WITHOUT RAIL (was: band
        # LOW) and rail_overvolt_lines counts above-rating (was: band HIGH);
        # rail_stuck_lines is the new code 4, and rail_pre_fire_lines counts
        # rail lines from an image without the fire tail.
        "rail_fire_lines": 0,      # railstate=1 (fire without rail / era: band LOW)
        "rail_overvolt_lines": 0,  # railstate=2 (divider fault / era: band HIGH)
        "rail_unseen_lines": 0,    # railstate=3 (not sensed)
        "rail_stuck_lines": 0,     # railstate=4 (drive level, nothing commanded)
        # The CYCLE tail (see HB_CYCLE_RE): how many records this boot LOST.
        # Cumulative since boot like `expref=`, so the honest fold is the
        # maximum, and the era branch counts lines from an image that had not
        # appended the tail yet — a zero read from those is absence, not health.
        "hb_cycle_lines": 0,
        "hb_cycle_pre_lines": 0,
        # The D3 ring-state tail: queue depth and compactions are the numbers that tell a
        # soak WHY a record landed late, which until now could only be inferred from a
        # `surface.tmp` VFS complaint. Maxima, because "how deep did the queue ever get"
        # and "how many rewrites did this boot need" are the questions asked of them.
        "hb_surf_lines": 0,
        "hb_surf_pre_lines": 0,
        "max_surfpend": 0,
        "max_surfill": -1,
        "max_surfcomp": 0,
        "hb_railu_lines": 0,
        "hb_railu_pre_lines": 0,
        "max_railumax": 0,
        # surflo= (P25 c): min/max of the live range's bottom across the capture.
        # min = oldest seq still readable anywhere in the window; max = how far
        # the floor was pushed (batches evict, reboots keep the file's counter).
        "hb_surflo_lines": 0,
        "hb_surflo_pre_lines": 0,
        "min_surflo": None,
        "max_surflo": None,
        # wreq=/wchurn= (§1 P29 visibility): era pair + maxima, same shape.
        "hb_webwatch_lines": 0,
        "hb_webwatch_pre_lines": 0,
        "max_wreq": None,
        "max_wchurn": None,
        # §1 P25 (c) ratio half (surfpost=/surfdrain=, 2026-12-10): same shape.
        "hb_surfpost_lines": 0,
        "hb_surfpost_pre_lines": 0,
        "max_surfpost": None,
        "max_surfdrain": None,
        "max_worst_ms": 0,        # worst control iteration on the beat
        "max_logskip": 0,         # dive-log rows dropped
        "max_surfskip": 0,        # surface verdict records dropped (§1 P25)
        "max_contskip": 0,        # continuity snapshots dropped (H1)
        "rail_pre_batch_e_lines": 0,  # HB line with no rail field at all
        "rail_pre_fire_lines": 0,  # rail verdict there, fire tail not yet appended
        "max_rmiss": 0,            # most windows that missed the pull-in line
        "max_rmax": 0,             # highest judged window peak, pin mV
        # docs/REVIEW.md §1 P22, appended 2026-12-04: `rblind=` — windows that
        # closed with NO sample inside them, i.e. a drive this task never looked
        # at because the control period outlived the pulse. Watched as a MAX for
        # the same reason rmiss is: one un-witnessed drive in 24 h is a fact.
        "max_rblind": 0,
        "fire_pre_blind_lines": 0,  # fire tail there, rblind= not yet appended
        # §1 P21 (2026-12-04): `stkslot=` — WHICH task holds the `stk=` floor.
        # stk= is a minimum over all six tasks, so without the name a 24 h soak
        # can say "something ran down to 1.4 KB" but not whether it is the task
        # that holds the solenoid. `stk_floor_by_slot` keeps the lowest reading
        # every named holder ever had; the era counter says how many beats came
        # from an image that published the number without the name.
        "stk_slot_lines": 0,
        "stk_pre_slot_lines": 0,
        "stk_floor_by_slot": {},
        # The floor across ALL slots, plus who held it, in one pair of keys so a
        # grader can bound the number without reading a dict: `stk=` is the minimum
        # over the six task slots, so the bare number is useless without the name
        # (§1 P21). None / "" means this capture never showed a beat that named its
        # holder — absence, which soak_replay refuses to score as healthy.
        "stk_floor_min": None,
        "stk_floor_slot": "",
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
        # §1 P10's instrument gap (2026-12-04): the radio stack's own error lines,
        # and every other core/IDF error line, counted instead of assumed absent.
        "radio_lines": 0,
        "core_err_lines": 0,   # every E-level core/IDF line; split into the three below
        "fs_missing_lines": 0,  # the core's "no such static file" complaint: named noise
        "other_err_lines": 0,   # neither radio nor that noise: the one to look at
        # The panic witness (2026-11-30 21:45): the IDF's own panic line, counted
        # under its own name so a crash on a boot-less stretch of log cannot pass
        # the clean gate by hiding a boot inside its own garbled output.
        "panic_lines": 0,
        # The watchdog-trip witness (§1 P29, 2026-12-09): the task_wdt banner,
        # which can be the ONLY crash line a TWDT panic prints.
        "twdt_lines": 0,
        # Capture honesty: how many console lines did NOT round-trip through
        # UTF-8, and how many of them were kept byte-exact in the .bin sidecar.
        # A soak record that says "0 lossy" is a claim; this is the evidence.
        "lossy_lines": 0,
        "sidecar_lines": 0,
        "sidecar_path": None,
    }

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
    # `vrail=` exists only on pre-2026-12-03 images (taken out of HB with the
    # band verdict); it must not be assumed present beside railstate=.
    vrail, railstate = m.group(14), m.group(15)
    if railstate is None:
        stats["rail_pre_batch_e_lines"] += 1
    else:
        if vrail is not None:
            last["vrail"] = float(vrail)
        last["railstate"] = int(railstate)
        if railstate == "1":
            stats["rail_fire_lines"] += 1     # pre-re-spec firmware: band LOW
        elif railstate == "2":
            stats["rail_overvolt_lines"] += 1  # pre-re-spec firmware: band HIGH
        elif railstate == "3":
            stats["rail_unseen_lines"] += 1
        elif railstate == "4":
            stats["rail_stuck_lines"] += 1
    # groups 21..23: the fire-witness tail (2026-12-03). A line with a rail
    # verdict but no tail is pre-re-spec firmware — counted, not assumed, so
    # the record says how much of the soak an image could not answer "was the
    # valve fed when it was commanded". rmiss is watched as a MAX: one window
    # under the pull-in line anywhere in 24 h is a fact the summary has to
    # surface, not one line in 17 000.
    #   group 24 (2026-12-04, docs/REVIEW.md §1 P22): `rblind=`, windows that
    # closed with no sample inside them — a drive shorter than the control
    # period. Optional for the same reason the other tails are: a soak that
    # straddles that reflash must keep reading, and a pre-rblind line CLEARS
    # the key rather than carrying a stale count forward.
    fires, misses, rmax = m.group(21), m.group(22), m.group(23)
    if railstate is not None and fires is None:
        stats["rail_pre_fire_lines"] += 1
    elif fires is not None:
        last["rfires"], last["rmiss"], last["rmax"] = (int(fires), int(misses),
                                                       int(rmax))
        last["rblind"] = int(m.group(24)) if m.group(24) is not None else None
        if m.group(24) is None:
            stats["fire_pre_blind_lines"] += 1
        stats["max_rmiss"] = max(stats["max_rmiss"], int(misses))
        stats["max_rmax"] = max(stats["max_rmax"], int(rmax))
        if m.group(24) is not None:
            stats["max_rblind"] = max(stats["max_rblind"], int(m.group(24)))
    # §1 P21 (2026-12-04): WHICH task holds the `stk=` floor. `stk=` is the
    # minimum over all six task slots, so a soak that only tracks the number
    # cannot answer the question the number is asked for — "is CONTROL tight,
    # or is something else". Fold the pair per task: the floor each named task
    # was ever seen holding, and a count of the beats from an image that
    # published the number without the name (era-aware, like every other tail
    # here: a soak straddling that reflash must keep reading both halves).
    stkm, slotm = HB_STK_RE.search(m.string), HB_STKSLOT_RE.search(m.string)
    if stkm and slotm:
        name, free = slotm.group(1), int(stkm.group(1))
        stats["stk_slot_lines"] += 1
        prev = stats["stk_floor_by_slot"].get(name)
        stats["stk_floor_by_slot"][name] = free if prev is None else min(prev, free)
        if stats["stk_floor_min"] is None or free < stats["stk_floor_min"]:
            stats["stk_floor_min"], stats["stk_floor_slot"] = free, name
    elif stkm:
        stats["stk_pre_slot_lines"] += 1
    # The cycle tail, same era discipline as the stk pair above.
    cyc = HB_CYCLE_RE.search(m.string)
    if cyc:
        stats["hb_cycle_lines"] += 1
        w, lsk, ssk, csk = (int(cyc.group(1)), int(cyc.group(2)),
                            int(cyc.group(3)), int(cyc.group(4)))
        last["worst"], last["logskip"], last["surfskip"], last["contskip"] = (
            w, lsk, ssk, csk)
        for key, val in (("max_worst_ms", w), ("max_logskip", lsk),
                         ("max_surfskip", ssk), ("max_contskip", csk)):
            stats[key] = max(stats[key], val)
    else:
        stats["hb_cycle_pre_lines"] += 1
    # Ring state (D3), same era discipline as the two pairs above.
    surf = HB_SURF_RE.search(m.string)
    if surf:
        stats["hb_surf_lines"] += 1
        pend, fill, comp = (int(surf.group(1)), int(surf.group(2)),
                            int(surf.group(3)))
        last["surfpend"], last["surfill"], last["surfcomp"] = pend, fill, comp
        stats["max_surfpend"] = max(stats["max_surfpend"], pend)
        stats["max_surfill"] = max(stats["max_surfill"], fill)
        stats["max_surfcomp"] = max(stats["max_surfcomp"], comp)
    else:
        stats["hb_surf_pre_lines"] += 1
    # Rail-input witness (P24 iii): era split again — beats from an image without
    # the tail are absence, never a claim that the undriven path was quiet.
    railu = HB_RAILU_RE.search(m.string)
    if railu:
        stats["hb_railu_lines"] += 1
        stats["max_railumax"] = max(stats["max_railumax"], int(railu.group(1)))
    else:
        stats["hb_railu_pre_lines"] += 1
    # surflo= (P25 c): era discipline identical to the two tails above. The
    # sentinel -1 scores the line as HAS the tail but contributes no range —
    # counting it as seq -1 would invent a bottom that was never measured.
    surflo = HB_SURFLO_RE.search(m.string)
    if surflo:
        stats["hb_surflo_lines"] += 1
        lo = int(surflo.group(1))
        last["surflo"] = lo
        if lo >= 0:
            stats["min_surflo"] = lo if stats["min_surflo"] is None else min(
                stats["min_surflo"], lo)
            stats["max_surflo"] = lo if stats["max_surflo"] is None else max(
                stats["max_surflo"], lo)
    else:
        stats["hb_surflo_pre_lines"] += 1
    # wreq=/wchurn= (§1 P29 visibility pass, era discipline identical to the
    # tails above). Both are cumulative-since-boot: the maxima tell the
    # capture's end state; the interesting P29 fact is SLOPE, and the replay
    # can diff two maxima — but the fold keeps only maxima, so the dated
    # summary names the counters and the raw log carries every beat.
    wreq = HB_WREQ_RE.search(m.string)
    wchurn = HB_WCHURN_RE.search(m.string)
    if wreq and wchurn:
        stats["hb_webwatch_lines"] += 1
        qr, qc = int(wreq.group(1)), int(wchurn.group(1))
        last["wreq"] = qr
        last["wchurn"] = qc
        stats["max_wreq"] = qr if stats["max_wreq"] is None else max(stats["max_wreq"], qr)
        stats["max_wchurn"] = qc if stats["max_wchurn"] is None else max(stats["max_wchurn"], qc)
    else:
        stats["hb_webwatch_pre_lines"] += 1
    # surfpost=/surfdrain= (§1 P25 (c) ratio half, 2026-12-10; era discipline
    # identical to the tails above; the RATIO is arithmetic on the two maxima —
    # the fold keeps the counters, not a pre-divided number).
    sgate = HB_SURFGATE_RE.search(m.string)
    if sgate:
        stats["hb_surfpost_lines"] += 1
        qp, qd = int(sgate.group(1)), int(sgate.group(2))
        last["surfpost"] = qp
        last["surfdrain"] = qd
        stats["max_surfpost"] = (qp if stats["max_surfpost"] is None
                                 else max(stats["max_surfpost"], qp))
        stats["max_surfdrain"] = (qd if stats["max_surfdrain"] is None
                                  else max(stats["max_surfdrain"], qd))
    else:
        stats["hb_surfpost_pre_lines"] += 1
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


def capture_line(raw_line: bytes) -> tuple:
    """Decode one console line, and SAY whether the decode was lossless.

    This exists because of a specific loss. At 21:45:27 on 2026-11-30
    (logs/soak_20261130_204214.log) an unsolicited `IllegalInstruction` panic
    fired in the middle of a soak — the first unexpected panic this bench has
    recorded — and the instrument ate its evidence: every line used to be run
    through `decode("utf-8", "replace")`, which is fine for the board's ASCII
    chatter and catastrophic for the panic's register dump, whose non-UTF-8
    bytes came back as U+FFFD. The log preserved the CLASS of the fault
    (`...tation Error: Core... 0 panic'ed (IllegalInstruction)...`) and
    destroyed the PC, the backtrace and even the core number: the one artefact
    in 24 h of capture that a human could have decoded, unrecoverable.

    So the byte-level round-trip is now checked, not assumed: re-encode what we
    decoded and compare. `lossy` is True exactly when the text is NOT the bytes
    that arrived, which is the caller's cue to keep the raw bytes somewhere
    lossless. The test for loss is the round-trip rather than a scan for U+FFFD,
    because a legitimate U+FFFD in the text and a U+FFFD that stands in for a
    destroyed byte are indistinguishable in the text alone.
    """
    text = raw_line.decode("utf-8", "replace").strip()
    lossy = text.encode("utf-8", "replace") != raw_line.strip()
    return text, lossy


def sidecar_bytes(raw_line: bytes, lossy: bool) -> bytes:
    """The bytes to append to the lossless sidecar for one console line.

    Verbatim, or nothing. This is a function rather than a `binout.write(...)`
    inside the port loop for one reason: the port loop is unreachable from the
    selftest (no board, no pyserial), and the exact mistake we are guarding
    against is writing the DECODED text there — which looks right, keeps the
    readable words, and loses the register dump again. Grading this function is
    the only way that mutation can be seen without waiting 24 h for a panic.
    """
    if not lossy:
        return b""
    return raw_line + b"\n"


def classify_line(line: str, stats) -> str:
    """Fold one already-decoded console line into the soak counters.

    Split out of the port loop so the crash shape of 2026-11-30 21:45 can be
    replayed as a fixture: a soak that counts a boot it did not see coming, and
    one that cannot tell an unsolicited panic from the deliberate `abort()` of
    the env:esp32_twdt* probe builds, is a soak whose exit code means nothing.
    Returns a short label for the caller's console shout."""
    if "M1 boot" in line:
        stats["boots"] += 1
        return "boot"
    if "task_wdt: Task watchdog got triggered" in line:
        # §1 P29, witnessed live 2026-12-09 00:24:54 (logs/soak_20261208_231216
        # .log). A TWDT panic prints this banner, then `abort() was called at
        # PC ...`, and can lose the `panic'ed`/`Guru Meditation` banner
        # entirely — the log held the whole abort sequence and panic_lines
        # stayed 0. The deliberate-abort probe builds (env:esp32_twdt*) abort
        # WITHOUT this banner, so the banner distinguishes a real watchdog
        # trip from a probe aborting on purpose: counted under its own name,
        # gated (see soak_is_clean).
        stats["twdt_lines"] += 1
        return "twdt"
    if "panic'ed" in line or "Guru Meditation" in line:
        # The panic's own first line. Deliberately counted under its own name,
        # separate from `fatal` (the firmware's FATAL/PRIOR FAULT sentences): a
        # panic that lands on a boot-less stretch of log would otherwise pass
        # the clean gate on a boot count of zero, which is exactly how the
        # 2026-11-30 event wanted to be missed.
        stats["panic_lines"] += 1
        return "panic"
    if "SAFE MODE" in line:
        stats["safe_boots"] += 1
        return "safe"
    if "FATAL" in line or "PRIOR FAULT" in line:
        stats["fatal"] += 1
        return "fatal"

    mf = I2C_FAULT_RE.match(line)
    if mf:
        return "i2c-fault:" + apply_i2c_fault(mf, stats)
    if CORE_I2C_RE.search(line):
        stats["core_i2c_lines"] += 1
        return "i2c-core"

    # Error-level lines from the ESP core / IDF. Counted AFTER the i2c shapes so a
    # line that already has a named owner is not double-counted, and split into the
    # radio stack's own lines versus the rest: the P13 cluster was radio, and "a core
    # error line appeared" without a component split would let the next finding not
    # know which stack misbehaved. Not gated, deliberately — see the summary's note:
    # a soak that shares its window with a deliberate web flood would then be graded
    # on whether somebody pressed Download.
    if CORE_ERR_RE.search(line):
        stats["core_err_lines"] += 1
        if FS_MISSING_RE.search(line):
            # Named noise: counted, never shouted. See FS_MISSING_RE.
            stats["fs_missing_lines"] += 1
            return ""
        if RADIO_COMP_RE.search(line):
            stats["radio_lines"] += 1
            return "radio-err"
        stats["other_err_lines"] += 1
        return "core-err"
    return ""


def selftest() -> int:
    """Grade apply_hb — the counting — without a port or a board. The regex
    contract itself is pinned in hw_accept.py --selftest (the two graders'
    HB_RE copies joined); this half pins what the soak SUMMARY says once a
    line has matched: every railstate counted under its own name in both wire
    shapes (the batch-E pair with vrail=, the 2026-12-03 fire-witness line
    without it), the fire tail folded into last_stats and the soak maxima,
    pre-fire-tail lines counted rather than assumed zero, the straddled-reflash
    case (a pre-batch-E line clears the rail keys from last_stats rather than
    carrying a stale reading forward from an image that no longer reports
    one), and the pre-existing counters undisturbed."""
    base_stats = new_stats()
    hb = ("HB st=1 c0=2050 c1=2049 c2=2051 fresh=111 smp=120 i2cerr=3 "
          "rec=1 vbat=3.64 stale=0 batlow=0 vote=1.320 sp=1.30 al=0x0000 "
          "mode=0 pulses=4 sol=0 ctrl=1 stk=1408 u2stk=1536 worst=45 "
          "logskip=0 surfskip=0 contskip=0 cfggen=4/4 vrail={v} railstate={r}")
    # The post-2026-12-03 shape: vrail= gone from the pair, the fire-witness
    # tail appended after the heap tail. Both shapes must parse — a soak that
    # straddles that flash is one file.
    hb_fire = ("HB st=1 c0=2050 c1=2049 c2=2051 fresh=111 smp=120 i2cerr=3 "
               "rec=1 vbat=3.64 stale=0 batlow=0 vote=1.320 sp=1.30 al=0x0000 "
               "mode=0 pulses=4 sol=0 ctrl=1 stk=1408 u2stk=1536 worst=45 "
               "logskip=0 surfskip=0 contskip=0 cfggen=4/4 railstate={r}"
               " heap=181234 heapmin=96000 heapbig=70000 expref=0 expab=0"
               " rfires={f} rmiss={mi} rmax={mx}{blind}")
    shapes = [("3", "rail_unseen_lines"), ("0", None), ("1", "rail_fire_lines"),
              ("2", "rail_overvolt_lines")]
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
    # Those four were pre-fire-tail images: counted as pre-fire, never silently
    # treated as "zero windows judged".
    # --- the CYCLE tail, graded in both directions --------------------------
    # A current line that LOST records: dive rows, a surface verdict (§1 P25)
    # and a continuity snapshot. The counters are cumulative since boot, so the
    # fold is a maximum, and the maximum has to be the worst line's, not the
    # last line's.
    cyc_hb = ("HB st=0 c0=1500 c1=1500 c2=1500 fresh=111 smp=900 i2cerr=0 rec=0 "
              "vbat=4.02 stale=0 batlow=0 vote=0.210 sp=0.40 al=0x0000 mode=0 "
              "pulses=4 sol=0 ctrl=1 stk=1408 u2stk=1536 worst=431 logskip=2 "
              "surfskip=1 contskip=3 cfggen=4/4 railstate=0 heap=181234 "
              "heapmin=96000 heapbig=70000 expref=0 expab=0 rfires=7 rmiss=2 "
              "rmax=912 rblind=0 stkslot=control")
    fixtures += 1
    st2 = copy.deepcopy(base_stats)
    m = HB_RE.match(cyc_hb)
    if not m:
        fails.append("cycle-tail line did not match HB_RE")
    else:
        st2["hb_lines"] += 1
        apply_hb(m, st2)
        got = (st2["hb_cycle_lines"], st2["max_worst_ms"], st2["max_logskip"],
               st2["max_surfskip"], st2["max_contskip"])
        if got != (1, 431, 2, 1, 3):
            fails.append(f"cycle tail folded wrong: {got} != (1, 431, 2, 1, 3)")
        # and the era half: an image with no tail is NOT a zero-loss claim. The
        # shape is the real 2026-11-22 capture's (logs/soak_20261122_094551.log:
        # that HB line stops at batlow= — the cycle tail came later), so the
        # branch is pinned against a wire shape this repo actually holds.
        fixtures += 1
        pre_tail = ("HB st=0 c0=1485 c1=1485 c2=0 fresh=110 smp=195235 "
                    "i2cerr=0 rec=0 vbat=1.73 stale=0 batlow=1")
        st3 = copy.deepcopy(base_stats)
        st3["hb_lines"] += 1
        m3 = HB_RE.match(pre_tail)
        if not m3:
            fails.append("pre-2026-11-29 HB shape no longer matches HB_RE")
        else:
            apply_hb(m3, st3)
            if st3["hb_cycle_lines"] != 0 or st3["hb_cycle_pre_lines"] != 1:
                fails.append("a pre-tail line scored as a zero-loss line: "
                             f"{st3['hb_cycle_lines']}/{st3['hb_cycle_pre_lines']}")
            if st3["max_surfskip"] != 0:
                fails.append("era line invented a loss counter")
            if st3["stk_floor_min"] is not None or st3["stk_floor_slot"]:
                fails.append("a beat that never named a holder invented a stack floor")

    # --- the D3 ring-state tail, graded in both directions ----------------------
    ring_hb = cyc_hb + " surfpend=2 surfill=256 surfcomp=41"
    st4 = copy.deepcopy(base_stats)
    fixtures += 1
    m = HB_RE.match(ring_hb)
    if not m:
        fails.append("ring-state tail line did not match HB_RE")
    else:
        st4["hb_lines"] += 1
        apply_hb(m, st4)
        got = (st4["hb_surf_lines"], st4["max_surfpend"], st4["max_surfill"],
               st4["max_surfcomp"])
        if got != (1, 2, 256, 41):
            fails.append(f"ring tail folded wrong: {got} != (1, 2, 256, 41)")
        if st4["hb_cycle_lines"] != 1:
            fails.append("the ring tail broke the cycle fold on the same line")
    st5 = copy.deepcopy(base_stats)
    fixtures += 1
    st5["hb_lines"] += 1
    apply_hb(HB_RE.match(cyc_hb), st5)
    if st5["hb_surf_lines"] != 0 or st5["hb_surf_pre_lines"] != 1:
        fails.append(f"pre-ring-tail line scored as a ring line: "
                     f"{st5['hb_surf_lines']}/{st5['hb_surf_pre_lines']}")
    st6 = copy.deepcopy(base_stats)
    fixtures += 1
    m = HB_RE.match(cyc_hb + " surfpend=0 surfill=-1 surfcomp=0")
    if not m:
        fails.append("surfill=-1 line did not match HB_RE (the sentinel must parse)")
    else:
        st6["hb_lines"] += 1
        apply_hb(m, st6)
        if st6["max_surfill"] != -1:
            fails.append(f"the unknown-fill sentinel read as a measurement: "
                         f"{st6['max_surfill']}")

    # --- the P24(iii) railumax tail, graded in both directions ------------------
    railu_hb = cyc_hb + " railumax=810"
    st4 = copy.deepcopy(base_stats)
    fixtures += 1
    m = HB_RE.match(railu_hb)
    if not m:
        fails.append("railumax tail line did not match HB_RE")
    else:
        st4["hb_lines"] += 1
        apply_hb(m, st4)
        if (st4["hb_railu_lines"], st4["max_railumax"]) != (1, 810):
            fails.append(f"railumax folded wrong: {st4['hb_railu_lines']}/"
                         f"{st4['max_railumax']} != (1, 810)")
        if st4["hb_cycle_lines"] != 1:
            fails.append("the railumax tail broke the cycle fold on the same line")
    st5 = copy.deepcopy(base_stats)
    fixtures += 1
    st5["hb_lines"] += 1
    apply_hb(HB_RE.match(cyc_hb), st5)
    if st5["hb_railu_lines"] != 0 or st5["hb_railu_pre_lines"] != 1:
        fails.append(f"pre-railumax line scored as a railumax line: "
                     f"{st5['hb_railu_lines']}/{st5['hb_railu_pre_lines']}")

    # --- the P25(c) surflo tail, graded in both directions ----------------------
    # The full current tail in one line, because that is the shape the firmware
    # actually prints since the 2026-12-09 visibility pass and the 2026-12-10
    # ratio half: ring fields, then railumax, then surflo, then the web
    # witnesses, then the surface-gate ratio pair (append-only rule).
    surflo_hb = (cyc_hb + " surfpend=2 surfill=256 surfcomp=41 railumax=810"
                 " surflo=1042 wreq=7 wchurn=11 surfpost=9 surfdrain=11")
    st4 = copy.deepcopy(base_stats)
    fixtures += 1
    m = HB_RE.match(surflo_hb)
    if not m:
        fails.append("surflo tail line did not match HB_RE")
    else:
        st4["hb_lines"] += 1
        apply_hb(m, st4)
        got = (st4["hb_surflo_lines"], st4["min_surflo"], st4["max_surflo"])
        if got != (1, 1042, 1042):
            fails.append(f"surflo folded wrong: {got} != (1, 1042, 1042)")
        if (st4["hb_railu_lines"], st4["max_railumax"]) != (1, 810):
            fails.append("the surflo tail broke the railumax fold on the same line")
        gotw = (st4["hb_webwatch_lines"], st4["max_wreq"], st4["max_wchurn"])
        if gotw != (1, 7, 11) or st4["hb_webwatch_pre_lines"] != 0:
            fails.append(f"web witnesses folded wrong: {gotw} != (1, 7, 11)")
        gots = (st4["hb_surfpost_lines"], st4["max_surfpost"], st4["max_surfdrain"])
        if gots != (1, 9, 11) or st4["hb_surfpost_pre_lines"] != 0:
            fails.append(f"surface-gate ratio folded wrong: {gots} != (1, 9, 11)")
    # era: a line with the ring tail but no surflo is an OLDER image, not a
    # controller whose ring bottom is unknown — absence and sentinel differ.
    st5 = copy.deepcopy(base_stats)
    fixtures += 1
    st5["hb_lines"] += 1
    apply_hb(HB_RE.match(cyc_hb + " surfpend=2 surfill=256 surfcomp=41"), st5)
    if st5["hb_surflo_lines"] != 0 or st5["hb_surflo_pre_lines"] != 1:
        fails.append(f"pre-surflo line scored as a surflo line: "
                     f"{st5['hb_surflo_lines']}/{st5['hb_surflo_pre_lines']}")
    if st5["min_surflo"] is not None or st5["max_surflo"] is not None:
        fails.append("a beat that never had the tail invented a seq floor")
    # sentinel: the tail is present but unmeasured — a line, never a range.
    st6 = copy.deepcopy(base_stats)
    fixtures += 1
    m = HB_RE.match(cyc_hb + " railumax=0 surflo=-1")
    if not m:
        fails.append("surflo=-1 line did not match HB_RE (the sentinel must parse)")
    else:
        st6["hb_lines"] += 1
        apply_hb(m, st6)
        if st6["hb_surflo_lines"] != 1:
            fails.append("the sentinel line did not count as having the tail")
        if st6["min_surflo"] is not None or st6["max_surflo"] is not None:
            fails.append(f"the unknown-seq sentinel read as a measurement: "
                         f"{st6['min_surflo']}/{st6['max_surflo']}")

    # --- the P29 web witnesses, graded in both directions -----------------------
    # A line with the surflo tail but no web fields is the 2026-12-07..08 image:
    # an era, not a controller with zero web traffic. Folding must stay silent
    # (no max 0 invented) and the era pair must say so.
    st7 = copy.deepcopy(base_stats)
    fixtures += 1
    st7["hb_lines"] += 1
    apply_hb(HB_RE.match(cyc_hb + " surfpend=2 surfill=256 surfcomp=41 railumax=810"
                              " surflo=1042"), st7)
    if st7["hb_webwatch_lines"] != 0 or st7["hb_webwatch_pre_lines"] != 1:
        fails.append(f"pre-webwatch line scored as a webwatch line: "
                     f"{st7['hb_webwatch_lines']}/{st7['hb_webwatch_pre_lines']}")
    if st7["max_wreq"] is not None or st7["max_wchurn"] is not None:
        fails.append("a beat without the web tail invented web counters")
    # The 2026-12-10 ratio pair obeys the same era law: a beat without it is an
    # era, never a zero-post gate.
    if st7["hb_surfpost_lines"] != 0 or st7["hb_surfpost_pre_lines"] != 1:
        fails.append(f"pre-ratio line scored as a ratio line: "
                     f"{st7['hb_surfpost_lines']}/{st7['hb_surfpost_pre_lines']}")
    if st7["max_surfpost"] is not None or st7["max_surfdrain"] is not None:
        fails.append("a beat without the ratio tail invented gate counters")

    # The gate DECISION, graded as a decision: dropping a record is not clean,
    # and a pre-tail capture (no counters at all) still is, because absence is
    # reported separately rather than scored as health.
    fixtures += 1
    dirty = copy.deepcopy(base_stats)
    dirty.update({"boots": 1, "gap_events": 0, "panic_lines": 0, "max_surfskip": 1})
    if soak_is_clean(dirty):
        fails.append("a capture that lost a surface verdict still passed the gate")
    fixtures += 1
    era = copy.deepcopy(base_stats)
    era.update({"boots": 1, "gap_events": 0, "panic_lines": 0,
                "hb_cycle_pre_lines": 12})
    if not soak_is_clean(era):
        fails.append("a pre-tail capture was reddened for counters it never had")

    if stats["rail_pre_fire_lines"] != 4:
        fails.append(f"pre-fire rail lines miscounted: "
                     f"{stats['rail_pre_fire_lines']} of 4")
    # The new shape, graded on both halves: verdict code 4 is its own count, and
    # the fire tail must land in last_stats and the maxima. A miss of 2 windows
    # in one line is a fact the summary has to be able to surface.
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb_fire.format(r="4", f="7", mi="2", mx="912",
                                   blind=" rblind=3"))
    if not m:
        fails.append("post-re-spec line (no vrail=, fire tail) did not match HB_RE")
    else:
        last = apply_hb(m, stats)
        if stats["rail_stuck_lines"] != 1:
            fails.append("railstate=4 (stuck high) did not count under its own name")
        if "vrail" in last:
            fails.append("a line with no vrail= reported one anyway")
        if (last.get("rfires"), last.get("rmiss"), last.get("rmax")) != (7, 2, 912):
            fails.append(f"fire tail not folded into last_stats: {last}")
        if last.get("rblind") != 3:
            fails.append(f"rblind= tail not folded into last_stats: {last}")
        if stats["max_rmiss"] != 2 or stats["max_rmax"] != 912:
            fails.append(f"fire maxima drifted: {stats['max_rmiss']}/"
                         f"{stats['max_rmax']}")
        if stats["max_rblind"] != 3:
            fails.append(f"max_rblind drifted: {stats['max_rblind']}")
    # A fire tail WITHOUT rblind= is an image from before 2026-12-04 (§1 P22):
    # it must still parse, it must count as pre-blind rather than as blind=0, and
    # it must CLEAR last_stats' rblind rather than carry the previous beat's
    # count forward across the reflash.
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb_fire.format(r="0", f="7", mi="2", mx="912", blind=""))
    if not m:
        fails.append("fire tail without rblind= (pre-P22 image) did not match HB_RE")
    else:
        last = apply_hb(m, stats)
        if last.get("rfires") != 7:
            fails.append(f"pre-blind fire tail lost its counters: {last}")
        if "rblind" in last and last["rblind"] is not None:
            fails.append(f"pre-blind line carried a stale rblind forward: {last}")
        if stats["fire_pre_blind_lines"] != 1:
            fails.append(f"pre-blind fire lines miscounted: "
                         f"{stats['fire_pre_blind_lines']} of 1")
    # §1 P21 (2026-12-04): `stkslot=` — the same era discipline on the stack
    # floor's NAME. Both halves graded: a named beat folds its floor under that
    # task, a beat from the older image counts as pre-slot instead of naming a
    # task the firmware never printed. Two named beats for the same task grade
    # the MINIMUM, which is what "how tight did supervisor ever get" asks.
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb_fire.format(r="0", f="7", mi="2", mx="912",
                                   blind=" rblind=0") + " stkslot=supervisor")
    if not m:
        fails.append("stkslot= tail did not match HB_RE")
    else:
        apply_hb(m, stats)
        if stats["stk_slot_lines"] != 1:
            fails.append(f"named beat not counted: {stats['stk_slot_lines']} of 1")
        if stats["stk_floor_by_slot"].get("supervisor") != 1408:
            fails.append(f"named floor folded wrong: {stats['stk_floor_by_slot']}")
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb_fire.format(r="0", f="7", mi="2", mx="912",
                                   blind=" rblind=0") + " stkslot=control")
    apply_hb(m, stats)
    m = HB_RE.match(hb_fire.format(r="0", f="7", mi="2", mx="912",
                                   blind=" rblind=0") + " stkslot=supervisor")
    apply_hb(m, stats)
    if stats["stk_floor_by_slot"].get("supervisor") != 1408:
        fails.append(f"per-task minimum drifted: {stats['stk_floor_by_slot']}")
    if stats["stk_floor_by_slot"].get("control") != 1408:
        fails.append(f"tasks merged into one bucket: {stats['stk_floor_by_slot']}")
    # The cross-slot floor pair (2026-12-06): `stk=` is the minimum over ALL six
    # slots, so bounding "how tight did ANY task ever get" needs the number and the
    # name together — a bare minimum says nothing about which task is tight (§1 P21).
    # A smaller beat under a different holder has to move BOTH halves.
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb_fire.format(r="0", f="7", mi="2", mx="912",
                                   blind=" rblind=0").replace("stk=1408", "stk=588")
                    + " stkslot=hud")
    if not m:
        fails.append("cross-slot floor beat did not match HB_RE")
    else:
        apply_hb(m, stats)
        if stats["stk_floor_min"] != 588 or stats["stk_floor_slot"] != "hud":
            fails.append(f"cross-slot floor wrong: {stats['stk_floor_min']} "
                         f"({stats['stk_floor_slot']}) wanted 588 (hud)")
        if stats["stk_floor_by_slot"].get("hud") != 588:
            fails.append(f"hud floor not bucketed by task: {stats['stk_floor_by_slot']}")
    # the pre-slot era: the SAME line without the field parses (append-only) and
    # counts as pre-slot, never silently naming a task. Counted as a DELTA on
    # the counter: every earlier fixture line here carries stk= without
    # stkslot=, so the running total is not the fixture's claim.
    stats["hb_lines"] += 1
    fixtures += 1
    pre_before = stats["stk_pre_slot_lines"]
    m = HB_RE.match(hb_fire.format(r="0", f="7", mi="2", mx="912",
                                   blind=" rblind=0"))
    if not m:
        fails.append("stkslot-less beat (pre-P21-field image) did not match HB_RE")
    else:
        apply_hb(m, stats)
        if stats["stk_pre_slot_lines"] != pre_before + 1:
            fails.append(f"pre-slot beats miscounted: "
                         f"{stats['stk_pre_slot_lines'] - pre_before} of 1")
    # the straddle: a pre-batch-E line after a rail line clears the keys
    stats["hb_lines"] += 1
    fixtures += 1
    m = HB_RE.match(hb.split(" vrail=")[0])
    last = apply_hb(m, stats)
    if ("vrail" in last or "rfires" in last
            or stats["rail_pre_batch_e_lines"] != 1):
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

    # ---- the capture hole found by the 2026-11-30 21:45 panic ---------------
    # Two separate claims, and a green soak that only checks one of them is the
    # mistake that cost us the register dump:
    #   (a) the instrument must KNOW a line arrived non-UTF-8 (lossy), and
    #   (b) knowing is worthless unless the bytes survive somewhere lossless —
    #       the sidecar must be able to say the word `panic'ed` back.
    # The fixture bytes are a hand-built stand-in for the real garbled line (the
    # IDF prints its panic header with high bytes interleaved); note the U+FFFD
    # in the TEXT is not the evidence — the evidence is what the round-trip
    # refuses to claim, and what the sidecar keeps.
    stats = copy.deepcopy(base_stats)
    # Genuinely undecodable bytes: an IDF panic dump interleaves its header with
    # stack junk, which is full of 0xFF/0x80 — values no UTF-8 sequence can
    # represent. That is the case the sidecar exists for.
    panic_bytes = (b"\xff" * 8 + b"\x80tation Error: Core\x80 0 panic'ed "
                   b"(IllegalInstruction). Exception was unhand"
                   b"\x00\x00Y\xff\xff")
    text, lossy = capture_line(panic_bytes)
    fixtures += 1
    if not lossy:
        fails.append("a line with non-UTF-8 bytes round-tripped as if the decode "
                     "had lost nothing — the soak would report a clean capture "
                     "over a destroyed panic dump")
    if "panic'ed" not in text or "IllegalInstruction" not in text:
        fails.append(f"the panic class was not even readable in the text: {text!r}")

    # The other half of the lesson: mojibake that arrives ALREADY decoded is
    # lossless by round-trip and cannot be recovered — U+FFFD re-encodes to
    # itself. This is exactly why re-reading an old soak log for a register dump
    # is hopeless, and why the sidecar has to be written at capture time.
    mojibake = ("\ufffd" * 4 + "tation Error: Core\ufffd 0 panic'ed").encode()
    text_m, lossy_m = capture_line(mojibake)
    fixtures += 1
    if lossy_m:
        fails.append("already-decoded mojibake was called lossy: the round-trip "
                     "test must distinguish bytes that COULD be kept from text "
                     "whose bytes are already gone")

    # A clean ASCII line must NOT be called lossy: a counter that fires on
    # everything is a counter nobody reads.
    clean_bytes = ("[21:45:27] rst:0x7 (TG0WDT_SYS_RESET),boot:0x13 "
                   "(SPI_FAST_FLASH_BOOT)").encode()
    text_clean, lossy_clean = capture_line(clean_bytes)
    fixtures += 1
    if lossy_clean:
        fails.append("an ASCII line was flagged lossy — the loss counter would "
                     "fire on every beat and stop meaning anything")
    if text_clean != clean_bytes.decode():
        fails.append(f"clean line mangled by decode/strip: {text_clean!r}")

    # (b) the bytes have to be RECOVERABLE, through the function the port loop
    # actually calls — not through a copy of its logic in this test. Two lies
    # the sidecar can tell, each graded here: writing NOTHING for a lossy line
    # (the register dump is gone, as it was on 2026-11-30), and writing the
    # RE-ENCODED TEXT (readable, and still missing every byte the dump needed).
    sidecar = bytearray()
    for raw_line, cap in ((panic_bytes, (text, lossy)),
                          (clean_bytes, (text_clean, lossy_clean))):
        sidecar += sidecar_bytes(raw_line, cap[1])
        classify_line(cap[0], stats)
    fixtures += 1
    if b"panic'ed" not in bytes(sidecar):
        fails.append("the lossy line was not kept byte-exact: the register dump "
                     "would be gone, as it was on 2026-11-30")
    if sidecar_bytes(panic_bytes, True) != panic_bytes + b"\n":
        fails.append("sidecar_bytes did not hand over the raw bytes verbatim")
    if sidecar_bytes(clean_bytes, False) != b"":
        fails.append("an ASCII line was pushed into the sidecar: the byte log "
                     "would fill with chatter and hide the one line that matters")
    if stats["panic_lines"] != 1:
        fails.append(f"the panic line did not raise panic_lines: {stats}")
    # The boot that followed it is counted as a boot (that is how the 24 h gate
    # saw this event at all), and SAFE was entered — the fail-closed chain,
    # witnessed in the same counter set.
    for line, want_key, want in (("=== ESP-CCR controller M1 boot ===", "boots", 1),
                                 ("** SAFE MODE: acknowledge over the handset link (ACK)",
                                  "safe_boots", 1),
                                 ("reset reason: TASK_WDT", "", 0)):
        fixtures += 1
        classify_line(line, stats)
        if want_key and stats[want_key] != want:
            fails.append(f"{line[:32]!r} did not count as {want_key}: {stats}")
    # The deliberate probe builds' abort() is NOT a panic: env:esp32_twdt*
    # exist to abort on purpose, and a gate that called those panics would fail
    # a soak for running the probe it was configured to run.
    fixtures += 1
    classify_line("abort() was called at PC 0x400fc83c on core 0", stats)
    if stats["panic_lines"] != 1:
        fails.append(f"an intentional abort() counted as a panic: {stats}")

    # §1 P29's instrument gap, witnessed live 2026-12-09 00:24:54
    # (logs/soak_20261208_231216.log): the task_wdt panic printed its banner,
    # `abort() was called`, a corrupt backtrace and `Rebooting...` — no
    # `panic'ed`/`Guru Meditation` line — and its crash boot was the ONLY boot
    # in the window, so every gate term stayed green around a real crash.
    # Graded in both directions: tonight's real banner must raise twdt_lines,
    # and the deliberate probe abort() above must not (it did not — the count
    # below is exactly the banner), and the gate decision on the real capture's
    # counter set must reddened.
    fixtures += 1
    classify_line("E (4662883) task_wdt: Task watchdog got triggered. The "
                  "following tasks did not reset the watchdog in time:", stats)
    if stats["twdt_lines"] != 1:
        fails.append(f"the task_wdt banner did not raise twdt_lines: {stats}")
    fixtures += 1
    crash = copy.deepcopy(base_stats)
    crash.update({"boots": 1, "safe_boots": 2, "twdt_lines": 1, "panic_lines": 0})
    if soak_is_clean(crash):
        fails.append("a live task_wdt crash (boots=1, safe_boots=2, twdt_lines=1) "
                     "still passed the clean gate")

    # §1 P10's instrument gap, 2026-12-04. The three error lines below are copied out
    # of the capture that exposed the gap (logs/p13_fragment_20261129_f.log: 63 non-HB
    # lines, none of them counted), so the pattern is pinned to the real shapes and not
    # to a guess about how the two layers print. Graded in BOTH directions: the error
    # lines must count, and the radio stack's ordinary sentences — which carry the same
    # words at a different level — must not, or the counter becomes a radio-noise meter
    # that shouts on every WIFI OFF and stops meaning anything.
    radio_stats = dict(base_stats)
    for line, want in (
            # the three real shapes out of the crater capture: radio stack errors
            ("[26939509][E][AsyncTCP.cpp:2262] tcp_accept(): _accept failed: pcb is NULL",
             dict(radio=1, core=1, nofile=0, other=0)),
            ("[27758347][E][WiFiUdp.cpp:221] parsePacket(): could not receive data: 9",
             dict(radio=2, core=2, nofile=0, other=0)),
            ("E (27175049) wifi_init_default: netstack cb reg failed with 12308",
             dict(radio=3, core=3, nofile=0, other=0)),
            # ordinary radio sentences from the same capture: not errors, not counted
            ("wifi: radio down (diver's WIFI OFF)", dict(radio=3, core=3, nofile=0, other=0)),
            ("web: radio off", dict(radio=3, core=3, nofile=0, other=0)),
            ('web: AP "ESP-CCR-3828" on 192.168.4.1 (heap 193012)',
             dict(radio=3, core=3, nofile=0, other=0)),
            ("WIFI,1,0,600,1", dict(radio=3, core=3, nofile=0, other=0)),
            # a warning-level line from the stack is chatter, not an error line
            ("W (27175049) wifi:station lost beacon, send deauth",
             dict(radio=3, core=3, nofile=0, other=0)),
            # the OTHER 258-of-296 lines in those captures: the core complaining about a
            # static file this build does not carry. Named, so it neither reads as a
            # fault nor hides one.
            ("[21602322][E][vfs_api.cpp:105] open(): /littlefs/app.js does not exist, "
             "no permits for creation", dict(radio=3, core=4, nofile=1, other=0)),
            # an error line that is neither radio nor that noise: the residual, and the
            # only one of the three a soak summary should make someone look at.
            # (§1 P29, 2026-12-09: the task_wdt BANNER that stood in this slot is no
            # longer residual — it now has its own name, twdt_lines, graded below — so
            # the residual exemplar is the banner's OWN continuation line, copied from
            # the 2026-12-09 crash capture: the witness names the trip, and the
            # residue around it still surfaces.)
            ("E (4662883) task_wdt:  - IDLE0 (CPU 0)",
             dict(radio=3, core=5, nofile=1, other=1)),
    ):
        fixtures += 1
        classify_line(line, radio_stats)
        got = dict(radio=radio_stats["radio_lines"], core=radio_stats["core_err_lines"],
                   nofile=radio_stats["fs_missing_lines"],
                   other=radio_stats["other_err_lines"])
        if got != want:
            fails.append(f"{line[:46]!r} counted {got} want {want} "
                         "(§1 P10 instrument gap)")
    # And the ordering that keeps one line from being counted twice: the Wire core's
    # requestFrom error already has a named owner (core_i2c_lines), and it is an
    # E-level core line, so an error pass that ran FIRST would double-count it and the
    # two counters would disagree about the same bytes.
    fixtures += 1
    classify_line("[26939509][E][Wire.cpp:500] requestFrom(): "
                  "i2cWriteReadNonStop returned Error -1", radio_stats)
    if (radio_stats["core_i2c_lines"] != 1 or radio_stats["core_err_lines"] != 5
            or radio_stats["radio_lines"] != 3):
        fails.append(f"the core i2c line was counted twice or not at all: "
                     f"core_i2c={radio_stats['core_i2c_lines']} "
                     f"core_err={radio_stats['core_err_lines']} "
                     f"radio={radio_stats['radio_lines']}")
    if radio_stats["panic_lines"] != 0 or radio_stats["boots"] != 0:
        fails.append(f"the error-line pass disturbed a pre-existing counter: {radio_stats}")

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

    stats = new_stats()
    stats["started"] = datetime.now().isoformat()

    sidecar_path = logdir / f"soak_{stamp}_capture.bin"
    ser = serial.Serial(args.port, args.baud, timeout=1.0)
    print(f"[soak] {time.strftime('%X')} logging raw to {raw_path}")
    t_end = time.monotonic() + args.hours * 3600.0
    last_hb = time.monotonic()
    heap_was_said = False   # the refusal shout is once per soak, not once per beat
    abort_was_said = False  # same, for the cut-stream shout
    fire_was_said = False   # same, for the fire-witness miss shout (2026-12-03)
    lossy_said = False      # same, for the first lossy line

    with raw_path.open("a", buffering=1) as raw, sidecar_path.open("ab") as binout:
        buf = b""
        while time.monotonic() < t_end:
            chunk = ser.read(256)
            if chunk:
                buf += chunk
                while b"\n" in buf:
                    raw_line, buf = buf.split(b"\n", 1)
                    line, lossy = capture_line(raw_line)
                    if not line:
                        continue
                    raw.write(f"[{time.strftime('%X')}] {line}\n")
                    if lossy:
                        stats["lossy_lines"] += 1
                        # The one line that makes the panic dump recoverable:
                        # the TEXT log has already replaced the IDF's high bytes
                        # with U+FFFD, so the bytes go to the sidecar untouched.
                        # See capture_line: 2026-11-30 21:45 lost a whole register
                        # dump exactly this way, on the one event in 24 h that
                        # needed one.
                        if not stats["sidecar_lines"]:
                            print(f"[soak] {time.strftime('%X')} ** non-UTF-8 line "
                                  f"(panic dump?): bytes kept verbatim in "
                                  f"{sidecar_path} **")
                            stats["sidecar_path"] = str(sidecar_path)
                        stats["sidecar_lines"] += 1
                        binout.write(sidecar_bytes(raw_line, True))
                        binout.flush()

                    label = classify_line(line, stats)
                    if label == "boot":
                        print(f"[soak] {time.strftime('%X')} BOOT #{stats['boots']}")
                    elif label == "safe":
                        print(f"[soak] {time.strftime('%X')} ** SAFE MODE **")
                    elif label == "fatal":
                        print(f"[soak] {time.strftime('%X')} ** {line} **")
                    elif label == "panic":
                        print(f"[soak] {time.strftime('%X')} ** PANIC (IDF dump): "
                              f"{line.strip()[:80]} — class in the text log, bytes in "
                              f"the sidecar (docs/REVIEW.md §1 P10)")
                    elif label == "twdt":
                        print(f"[soak] {time.strftime('%X')} ** TASK WATCHDOG TRIP "
                              f"(§1 P29 — the banner is the witness; the Guru line "
                              f"can be missing entirely) **")
                    elif label.startswith("i2c-fault:") and stats["i2c_fault_lines"] == 1:
                        print(f"[soak] {time.strftime('%X')} i2c bus fault "
                              f"attributed: {label[10:]} (§1 P10 — later ones count "
                              "quietly; the raw log carries every timestamp)")
                    elif label == "radio-err" and stats["radio_lines"] in (1, 10):
                        # The first one names the line; the 10th names the CLUSTER,
                        # which is the shape §1 P13's crater actually had (63 lines in
                        # ~40 s) and the reason a single-line shout would be too quiet.
                        print(f"[soak] {time.strftime('%X')} ** radio stack error "
                              f"line ({stats['radio_lines']} so far, §1 P10's instrument "
                              f"gap): {line.strip()[:88]} **")
                    elif label == "core-err" and stats["core_err_lines"] == 1:
                        print(f"[soak] {time.strftime('%X')} ** core/IDF error line, "
                              f"not the radio stack: {line.strip()[:88]} **")

                    m = HB_RE.match(line)
                    if m:
                        stats["hb_lines"] += 1
                        last_hb = time.monotonic()
                        last = apply_hb(m, stats)
                        smp, cerr, rec = last["smp"], last["i2cerr"], last["rec"]
                        vrail, railstate = m.group(14), m.group(15)
                        # live one-liner so `tail`/nohup.out stays readable;
                        # vrail= only when the image still sends one (pre
                        # 2026-12-03), and the fire tail when it exists
                        rail_txt = "" if railstate is None else (
                            (f" vrail={vrail}" if vrail is not None else "")
                            + f" railstate={railstate}"
                            + (f" fires={m.group(21)} miss={m.group(22)}"
                               f" peak={m.group(23)}mV"
                               if m.group(21) is not None else ""))
                        heap_txt = ("" if m.group(18) is None else
                                    f" heap={m.group(16)} big={m.group(18)} "
                                    f"expref={m.group(19)}"
                                    + (f" expab={m.group(20)}"
                                       if m.group(20) is not None else ""))
                        # §1 P29 visibility: the fold carries the web witnesses
                        # when the image sends them and the values are not both
                        # zero — an all-zero web tail on a soak means nobody ever
                        # opened the page, and that is worth being able to see.
                        if "wreq" in last and (last["wreq"] or last["wchurn"]):
                            heap_txt += (f" wreq={last['wreq']}"
                                        f" wchurn={last['wchurn']}")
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
                        if stats["max_rmiss"] and not fire_was_said:
                            fire_was_said = True
                            print(f"[soak] {time.strftime('%X')} !! fire witness: "
                                  f"{m.group(22)} of {m.group(21)} commanded windows "
                                  f"never reached the pull-in line — pulses= counts "
                                  f"commands, not flow (docs/REVIEW.md §1 P9)")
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
    stats["capture_note"] = (
        f"capture: {stats['lossy_lines']} line(s) arrived non-UTF-8; "
        + (f"{stats['sidecar_lines']} kept byte-exact in {stats['sidecar_path']} "
           "(hexdump it for a register dump/backtrace)"
           if stats["sidecar_lines"] else
           "nothing needed the byte-exact sidecar")
        + f"; IDF panic lines seen: {stats['panic_lines']}")
    # §1 P10's instrument gap, 2026-12-04: the radio stack's error lines are a named
    # count now, so "the soak was clean" can never again mean "nothing printed".
    # Deliberately NOT in the exit-code gate, same reasoning as the heap refusals
    # below: these lines are what a deliberately flooded board prints, and a soak that
    # shares its window with a web_storm/web_probe leg would then be graded on whether
    # somebody else attached a client. Zero at the surface with no client attached is
    # what this number is for; a 24 h soak with radio errors and no client is a finding.
    if stats["core_err_lines"] or stats["radio_lines"]:
        stats["radio_note"] = (
            f"core/IDF error lines (§1 P10 instrument gap): {stats['core_err_lines']} "
            f"total = {stats['radio_lines']} radio stack (AsyncTCP / WiFi* / wifi_* / "
            f"esp_netif) + {stats['fs_missing_lines']} 'no such static file' "
            f"(named noise) + {stats['other_err_lines']} anything else")
    else:
        stats["radio_note"] = ("core/IDF error lines: 0 — the radio stack printed no "
                               "error line in this window (the gap that used to make "
                               "this unmeasurable is closed)")
    sum_path.write_text(json.dumps(stats, indent=2))
    print(f"[soak] done. boots={stats['boots']} safe={stats['safe_boots']} "
          f"fatal={stats['fatal']} panic={stats['panic_lines']} gaps={stats['gap_events']} "
          f"coreerr={stats['core_err_lines']}(radio={stats['radio_lines']} "
          f"nofile={stats['fs_missing_lines']} other={stats['other_err_lines']}) "
          f"radioerr={stats['radio_lines']}/{stats['core_err_lines']} "
          f"rail(fire/overvolt/unseen/stuck/pre-fire)={stats['rail_fire_lines']}/"
          f"{stats['rail_overvolt_lines']}/{stats['rail_unseen_lines']}/"
          f"{stats['rail_stuck_lines']}/{stats['rail_pre_fire_lines']} "
          f"railwindows(missmax/peakmVmax/blindwindowsmax)={stats['max_rmiss']}/"
          f"{stats['max_rmax']}mV/{stats['max_rblind']} "
          f"lost(dive/surface/contskip max)={stats['max_logskip']}/"
          f"{stats['max_surfskip']}/{stats['max_contskip']} "
          f"worstmax={stats['max_worst_ms']}ms "
          f"cycle(lines/no-tail)={stats['hb_cycle_lines']}/"
          f"{stats['hb_cycle_pre_lines']} "
          f"railumax(max)={stats['max_railumax']} "
          f"railu(lines/no-tail)={stats['hb_railu_lines']}/"
          f"{stats['hb_railu_pre_lines']} "
          f"ring(pendingmax/fillmax/compactions)={stats['max_surfpend']}/"
          f"{stats['max_surfill']}/{stats['max_surfcomp']} "
          f"ring(lines/no-tail)={stats['hb_surf_lines']}/"
          f"{stats['hb_surf_pre_lines']} "
          f"surflo(min/max)={stats['min_surflo']}/{stats['max_surflo']} "
          f"surflo(lines/no-tail)={stats['hb_surflo_lines']}/"
          f"{stats['hb_surflo_pre_lines']} "
          f"web(reqschurn max)={stats['max_wreq']}/{stats['max_wchurn']} "
          f"web(lines/no-tail)={stats['hb_webwatch_lines']}/"
          f"{stats['hb_webwatch_pre_lines']} "
          f"surfgate(post/drain max)={stats['max_surfpost']}/{stats['max_surfdrain']} "
          f"surfgate(lines/no-tail)={stats['hb_surfpost_lines']}/"
          f"{stats['hb_surfpost_pre_lines']} "
          f"stkfloor={stats['stk_floor_min'] if stats['stk_floor_min'] is not None else 'none'}"
          f"{'' if stats['stk_floor_min'] is None else ' B (' + stats['stk_floor_slot'] + ')'} "
          f"bySlot={stats['stk_floor_by_slot']} -> {sum_path}")
    print(f"[soak] {stats['heap_note']}")
    print(f"[soak] {stats['capture_note']}")
    if "i2c_note" in stats:
        print(f"[soak] {stats['i2c_note']}")
    print(f"[soak] {stats['radio_note']}")
    # The clean gate stays boots-and-gaps on purpose. A refused export needs a
    # client to ask for one, and a 24 h soak usually has no browser attached:
    # failing the soak's exit code on a refusal would be a gate about whether
    # someone happened to press Download. The number is in the record and shouted
    # once on the console; that is what makes it visible without making it a gate.
    # panic_lines joins the gate, unlike those: on 2026-11-30 the panic's own
    # output arrived garbled, and a gate reading only the boot count could be
    # satisfied by a run where the crash swallowed the boot banner inside its own
    # corrupted bytes. A named panic is the one witness that cannot be lost twice.
    # The three loss counters join the gate (2026-12-06). Unlike an export
    # refusal, they do not depend on anyone pressing Download: the machine
    # dropped its OWN record, and §1 P25 showed a lost surface verdict is a
    # fact about the dive, not about the client. A pre-tail image reads zero
    # here because the counter never existed — which is why the summary prints
    # the cycle/no-tail line split: absence is reported, never scored as health.
    return 0 if soak_is_clean(stats) else 1


if __name__ == "__main__":
    sys.exit(main())
