#!/usr/bin/env python3
"""web_storm.py — flood the controller's web server while its own heartbeat is watched.

Why this exists (review batch D, 2026-11-27): the task watchdog is set to 3 s
(`esp_task_wdt_init(3, true)`), and ControlTask feeds it once per cycle. So the
question is not "is the control loop fast on a quiet bench" — the accepted
number is ~45 ms and the worst value in every log this repo keeps is 457 ms —
it is "how slow does a cycle get when the network task is doing real work".
AsyncTCP runs on core 0 with the WiFi driver (platformio.ini), the control chain
owns core 1, and the web replies read LittleFS on the shared SPI bus the dive
log writes to. That is the load the margin has to survive, and nothing in the
bench measured it until now.

The tool does two things at once, which is the whole point: it loads the web
server AND reads the controller's console, so the `worst=` the firmware itself
reports is collected DURING the flood rather than after it.

What it grades (each one a different failure):

  * `worst=` under load stays under --max-worst. The default is not a number in
    this file: it is HALF the supervisor's reboot budget, which is read out of
    `include/config/defaults.h` (`TASK_STALL_CONTROL_MS`) at import. The grade
    and the reboot are one quantity measured twice, and this tool used to carry
    its own copies of both — `default=800` plus a hand-typed "3011..3061 ms"
    inside its own failure text, the same defect docs/REVIEW.md §2 closed in
    hw_accept.py. A beat above the grade is not "slow": it is a board one long
    flash write away from a stall reboot. The summary prints the margin against
    the budget it read, not against a remembered watchdog expiry.
  * no `Guru Meditation` / `reset reason` / `** SAFE MODE` / `!! FATAL` in the
    console while flooded — a flood that reboots the controller is a denial of
    service on the diver's own dashboard.
  * the HB beat keeps arriving: the maximum gap between consecutive HB lines
    must stay under --max-hb-gap (default 6000 ms). HudTask prints HB and is
    itself TWDT-subscribed, so a missing beat means a task the network can reach
    stopped running.
  * every client outcome is counted and reported: successes, connection
    refusals, timeouts, and short/truncated replies. None of those is a failure
    on its own — a board that refuses a 300th client is behaving — but a flood
    that silently answers nothing is exactly what a refusal-shaped result looks
    like, so the counts are printed and the success floor is graded.

Console access opens the port, which RESETS the board: run this on a board you
expect to boot, and never while hw_accept.py or the soak logger holds the port.
Two identical CP2102s share this bench — tools/port_id.py says how to tell them
apart; the controller is the one whose boot banner says `=== ESP-CCR`.

The handset port is a different pipe and a different reset: on this bench it is the
S3 bridge, and opening it resets the S3, not the controller. With --handset-port,
handset `LOG EXPORT` runs in the same window as the web flood — the same SPI flash
read from both transports at once, which is the heaviest deliberate flash load this
bench can build now that a live dive cannot be exported at all. The leg surfaces the
board first (a dive left open would make every export a refusal, and a refusal is
not a flash read), and reports itself NOT EVALUATED when there is no closed dive to
read instead of passing.

  --selftest grades the storm's own verdicts on lying captures — a flood that never
  reached the AP, a window with no HB line, a ceiling an operator pushed above the
  reboot budget, an export acked but streaming nothing — plus the stall-budget join
  in both directions. No board, no radio, no ports.

Usage:
    ~/.platformio/penv/bin/python tools/web_storm.py --seconds 40 \
        --console /dev/ttyUSB0 --nmcli-profile ESP-CCR-3828 --log logs/storm.log
    ~/.platformio/penv/bin/python tools/web_storm.py --clients 24 --half-open 120 \
        --console /dev/ttyUSB0 --handset-port /dev/ttyACM1 --log logs/storm.log
    ~/.platformio/penv/bin/python tools/web_storm.py --selftest
"""
from __future__ import annotations

import argparse
import errno
import inspect
import re
import socket
import sys
import threading
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# hw_accept.py owns the acceptance run's `worst=` grade and the reader of the
# firmware's stall budget. This tool grades the SAME field, so it asks that module
# rather than keeping its own copy of either number — see the block below.
from hw_accept import (  # noqa: E402
    FIRMWARE_EXPORT_BLOCK,
    HB_HEAP_RE,
    HB_WORST_CYCLE_MS,
    MEASURED_WORST_RECORD_MS,
    STALL_BUDGET_MIN_FRACTION,
    firmware_stall_budget,
    stall_budget_from,
)

HB_RE = re.compile(r"^HB st=(\d)")
HB_CYCLE_RE = re.compile(r"worst=(\d+) logskip=(\d+) surfskip=(\d+) contskip=(\d+)")
HB_CFGGEN_RE = re.compile(r"cfggen=(\d+)/(\d+)")
# The heap tail (docs/REVIEW.md §1 P12) comes from hw_accept's copy of the
# contract, imported rather than retyped: soak_logger, hw_accept and this tool
# grade ONE wire format, and three regexes that drift is how a flood's memory story
# silently stops being read. Same reason the export block is read there.

# Anything that means "the board stopped being a controller during the flood".
# Same vocabulary hw_accept.py watches for, kept in one place here.
FATAL_MARKERS = (
    "Guru Meditation", "abort() was called", "reset reason:", "** SAFE MODE",
    "!! FATAL", "PRIOR FAULT", "Rebooting...",
)

# --------------------------------------------------------------------------------
# The stall budget, ONE quantity measured twice (docs/REVIEW.md §2: "the stall
# warning and the stall reboot were the same number written three times").
#
# hw_accept.py got that join on 2026-11-28. This tool was the surviving copy of the
# defect: `--max-worst default=800` in one place and a hand-typed "measured watchdog
# expiry 3011..3061 ms" inside its own failure text in another, with a comment
# claiming the two were related and nothing enforcing it. Both are gone. The reboot
# budget comes out of include/config/defaults.h at import, the ceiling comes out of
# hw_accept (the same field, the same line — two tools grading `worst=` against
# different numbers would be a new instance of the same bug), and --selftest pins the
# relationship in both directions, including the case where an operator overrides
# --max-worst past the reboot: that run is refused rather than quietly graded.
# --------------------------------------------------------------------------------
try:
    FIRMWARE_STALL_BUDGET_MS = firmware_stall_budget()
    STALL_BUDGET_ERROR = ""
except Exception as _budget_err:  # noqa: BLE001 - the message IS the finding
    FIRMWARE_STALL_BUDGET_MS = None
    STALL_BUDGET_ERROR = str(_budget_err)
    print(f"web_storm: WARNING: cannot read the stall budget: {_budget_err}",
          file=sys.stderr)


def expected_requests(clients: int, seconds: float) -> float:
    """How many requests a flood of this shape can even attempt, and why the answer
    floor has to be derived from it rather than typed.

    Each client asks, holds the socket for REQUEST_HOLD_S of silence, reconnects, and
    pays a connect. So the theoretical request rate is one per client per
    REQUEST_HOLD_S + a connect allowance — at 8 clients over 40 s that is ~80
    requests, and a floor of 50 asks for 60% of them from a box whose listener
    saturates far below that (BENCH.md: "the control chain is insulated, the listener
    is not"). A fixed floor is what made a good run read as a broken one: the first
    two-transport run answered 18 of 89 attempts with the control cycle unwounded at
    6 ms, and the tool called it "the flood answered nothing".
    """
    return clients * seconds / (REQUEST_HOLD_S + 1.0)


def min_ok_default(clients: int, seconds: float) -> int:
    """One sixth of what the shape can attempt.

    Not a target and not a quality bar: the floor's only job is to catch the run that
    reached nobody, which is the false pass this tool was built to refuse. Dividing by
    6 rather than 3 because this board's listener saturates well below its client's
    attempt rate — 18 answers of 89 attempts at 8 clients x 40 s, with the control
    cycle unwounded at 6 ms — and a floor above what the box ever accepts fails good
    firmware for the radio's sake. How THIN the load actually was is graded separately,
    as a not-evaluated note on the load claim, below.
    """
    return max(10, int(expected_requests(clients, seconds) // 6))


def grade_storm(obs: dict) -> list[tuple[str, bool | None, str]]:
    """Pure grading of a finished storm: (claim, ok, detail), ok None = not observed.

    Split out of `main` so --selftest can grade a lying capture — a flood that never
    reached the board, a run with no HB line, a ceiling an operator pushed above the
    reboot budget — without a board, a radio or forty seconds of load. `main` keeps
    the measuring (sockets, threads, the console reader); this keeps the verdicts,
    and the detail strings are what the run prints under FAIL, so the sentences the
    bench shows are the sentences the selftest grades.
    """
    checks: list[tuple[str, bool | None, str]] = []
    budget, ceiling = obs["budget"], obs["ceiling"]

    # The join first: a grade that is not under the reboot it warns about, or not
    # above the worst cycle a healthy bench has produced, is not a stall grade.
    if budget is None:
        checks.append(("the run has a firmware budget to be graded against", False,
                       f"TASK_STALL_CONTROL_MS could not be read "
                       f"({obs['budget_err']}): the {ceiling} ms ceiling is an "
                       "unanchored number and the margin claim means nothing"))
    else:
        checks.append((f"the ceiling ({ceiling} ms) is stricter than the {budget} ms "
                       "supervisor reboot it warns about", ceiling < budget,
                       f"a board reboots before this tool ever says anything: the gap "
                       "between warning and reboot is the point of the warning"))
        floor = int(STALL_BUDGET_MIN_FRACTION * budget)
        checks.append((f"the ceiling is not below this bench's own {MEASURED_WORST_RECORD_MS} "
                       f"ms record (floor {floor} ms at "
                       f"{STALL_BUDGET_MIN_FRACTION:.0%} of the {budget} ms budget)",
                       ceiling >= max(floor, MEASURED_WORST_RECORD_MS),
                       "grading below the worst honest cycle this board has ever "
                       "beaten fails healthy benches and stops being about stalling"))

    # The flood itself: did it load the thing it claims to have loaded.
    if obs["recover_s"] is None and not obs["no_recover_probe"]:
        # Two states, and they are not interchangeable. Nothing answering while the
        # bench could route to the board is the controller's listener staying dead.
        # Nothing answering while every probe failed with EHOSTUNREACH is the bench's
        # radio, and saying "the dashboard did not come back" about that is a false
        # accusation against firmware — the exact mistake this file's §5 exists for.
        if obs["recover_unreachable"] and obs["recover_unreachable"] == obs["recover_probes"]:
            checks.append(("the listener answers again after the flood stops", None,
                           f"not evaluated: all {obs['recover_probes']} recovery probes "
                           f"failed with EHOSTUNREACH / ENETUNREACH, so the bench could "
                           f"not route to {obs['max_recover']:.0f} s of probes. The "
                           "controller's listener is not implicated either way"))
        else:
            checks.append(("the listener answers again after the flood stops", False,
                           f"still not answering {obs['max_recover']:.0f} s after the "
                           f"flood stopped ({obs['recover_probes']} probes, "
                           f"{obs['recover_probes'] - obs['recover_unreachable']} of them "
                           "reaching the board): the dashboard did not come back on its "
                           "own"))
    if obs["unreachable"]:
        checks.append(("the flood actually reached the controller", False,
                       f"{obs['unreachable']} connects failed with EHOSTUNREACH / "
                       "ENETUNREACH: the bench was not associated with the access "
                       "point, so worst= measures an idle board"))
    if obs["answered"] < obs["min_ok"]:
        checks.append(("the flood answered requests", False,
                       f"only {obs['answered']} answered of {obs['attempted']} attempts "
                       f"over the window (floor {obs['min_ok']}, "
                       f"~{obs['expected']:.0f} requests this shape can even attempt): "
                       "the flood answered nothing"))
    else:
        # The floor says the flood reached the board. It does not say the board was
        # LOADED, and a `worst=` is only a margin against the load that was actually
        # applied. When a third or less of the attempts got an answer, the honest
        # state of the load claim is "not established", not PASS: on this bench the
        # unanswered part is the radio and the listener's saturation as often as it is
        # the controller (BENCH.md: "the control chain is insulated, the listener is
        # not"), and a quiet `worst=` from a thin flood must not be quoted as a margin
        # against the configuration the tool was asked for.
        rate = obs["answered"] / max(1.0, obs["attempted"])
        checks.append(("the flood was the load this tool was asked for",
                       True if rate >= 0.25 else None,
                       f"{obs['answered']} answered of {obs['attempted']} attempts "
                       f"({rate * 100:.0f}%): the control cycle's number stands against "
                       f"that many requests, not against ~{obs['expected']:.0f}"))

    if not obs["console_read"]:
        checks.append(("the control cycle was measured during the flood", None,
                       "console not read: worst= and the fatal-marker checks did NOT "
                       "run (pass --console to run them)"))
        checks.append(("the flood reported its memory, and the 503 count was paired "
                       "with it (§1 P12)", None,
                       "console not read: no HB heap tail was read, so the window's "
                       "biggest free block and the client-side 503s were never put in "
                       "one sentence (pass --console)"))
        return checks
    if obs["console_error"]:
        checks.append(("the console was readable", False, obs["console_error"]))
        checks.append(("the flood reported its memory, and the 503 count was paired "
                       "with it (§1 P12)", None,
                       "the console stopped being readable, so no heap tail was read"))
        return checks

    if obs["cfggen_behind"] is not None and obs["cfggen_behind"] > 1:
        checks.append(("cfggen= chain stayed within one generation of published", False,
                       f"cfggen= chain {obs['cfggen_behind']} generations behind "
                       "published during the flood: a control cycle stopped reading"))
    if obs["worst"] is None:
        checks.append(("HB reported a worst= during the flood", False,
                       "no HB worst= seen: the flood's effect on the control cycle "
                       "is unmeasured, not benign"))
    elif obs["worst"] > ceiling:
        checks.append(("worst= stayed under the ceiling", False,
                       f"worst= reached {obs['worst']} ms under the flood: ceiling "
                       f"{ceiling} ms, and the supervisor reboots the control chain "
                       f"at TASK_STALL_CONTROL_MS = {budget} ms"
                       + ("" if budget is None else
                          f" ({obs['worst'] * 100.0 / budget:.2f}% of that budget)")
                       + " — read out of include/config/defaults.h, not remembered"))
    if obs["max_gap_ms"] is not None and obs["max_gap_ms"] > obs["max_hb_gap"]:
        checks.append(("the HB beat kept arriving", False,
                       f"HB beat gap reached {obs['max_gap_ms']} ms (ceiling "
                       f"{obs['max_hb_gap']}): a task the network can reach stalled"))
    if obs["fatals"]:
        checks.append(("no fatal marker during the flood", False,
                       "console showed a fatal marker during the flood: "
                       + obs["fatals"][0]))

    # ---- the memory the exports live or die by (docs/REVIEW.md §1 P12) --------
    # This is the pairing the review asked for: the 503 count from the clients and
    # the biggest contiguous block from the beats, in the same window. Both export
    # routes malloc comms::heapwatch::kExportBlock as ONE block, read out of that
    # header by hw_accept.firmware_export_block(); a flood whose smallest sampled
    # block is under it is a flood in which a dive download could not have been
    # served, and that sentence is only worth having if both halves come from the
    # machine.
    heap, seen503, need = obs["heap"], obs["seen_503"], obs["export_block"]
    # §1 P15 buckets, when the flood could word them. Unworded 503s count with
    # the memory ones for the counter pairing (conservative: a download was
    # refused and the body is unknown); slot-cap 503s NEVER pair with the
    # counter — the firmware does not count them, and it is right not to.
    seen_mem = obs.get("seen_503_mem", seen503)
    seen_slot = obs.get("seen_503_slot", 0)
    if not heap:
        checks.append(("HB carried the memory tail during the flood", False,
                       "no HB heap=/heapbig= line during the flood: the flood is the "
                       "thing that fragments the heap, and the window in which the "
                       "503s happen would again say nothing about memory"))
    else:
        free_min = min(h[0] for h in heap)
        floor_min = min(h[1] for h in heap)
        block_min = min(h[2] for h in heap)
        ref_max = max(h[3] for h in heap)
        abs_seen = [h[4] for h in heap if len(h) > 4 and h[4] is not None]
        ab_max = max(abs_seen) if abs_seen else None
        checks.append((f"the flood reported its memory ({len(heap)} beats)", True,
                       f"min free {free_min}, board floor {floor_min}, biggest block "
                       f"down to {block_min}, export refusals counted by the firmware "
                       f"{ref_max}; clients saw {seen503} x 503"
                       + (f" ({seen_mem} memory-worded, {seen_slot} slot-cap)"
                          if seen_slot else "")
                       + (f"; firmware cut {ab_max} stream(s)" if ab_max else "")))
        if ab_max is None:
            checks.append(("expab= present on the beats", None,
                           "no beat carried expab=: a stream the board cut "
                           "mid-download is unmeasurable in a pre-§1 P15 capture"))
        else:
            falls_ab = [(a[4], b[4]) for a, b in zip(heap, heap[1:])
                        if len(a) > 4 and len(b) > 4
                        and a[4] is not None and b[4] is not None and b[4] < a[4]]
            checks.append(
                (f"expab= export streams cut mid-flood == 0 (max seen {ab_max})",
                 ab_max == 0 and not falls_ab,
                 ("the board aborted download streams during the flood: a storm "
                  "shape has no dive and no compaction, and a cut client holds a "
                  "short file either way") if ab_max else
                 (f"the cut-stream counter moved backwards: {falls_ab} — it is "
                  "per boot and monotone") if falls_ab else
                 "no download stream was cut in the flood window"))
        if need is None:
            checks.append(("the export block is readable from src/comms/heapwatch.h",
                           False, "kExportBlock could not be read: block-vs-export has "
                                  "no ruler, so the 503 count is folklore again"))
        elif block_min < need and seen503:
            # Re-pointed for §1 P15: on streaming routes a block under the ruler
            # is no longer the refusal CAUSE (nothing allocates the block), so
            # the sentence cannot claim arithmetic the way the pre-P15 grade did.
            checks.append(("a flood under the export ruler with client 503s", None,
                           f"biggest block fell to {block_min}, under the {need} B "
                           f"ruler, and clients saw {seen503} x 503. Pre-§1 P15 that "
                           "was arithmetic — the routes malloc'd the block. The "
                           "routes stream now: these 503s are the slot cap, the "
                           "response object, or unworded, and the block alone "
                           "cannot say which"))
        elif block_min < need:
            checks.append(("a flood that must refuse exports does refuse them", None,
                           f"biggest block fell to {block_min} under the {need} B the "
                           "export routes ask for, but no client saw a 503. Beats are "
                           "5 s apart: the low moment and the export requests need not "
                           "have overlapped, so this run neither proves nor contradicts "
                           "the refusal path"))
        elif seen503:
            checks.append(("503s with every sampled block big enough", None,
                           f"clients saw {seen503} x 503 while every beat's biggest "
                           f"block was >= {block_min}. On streaming routes the block "
                           "is not what the export allocates, so these are slot-cap "
                           "or response-object refusals (or unworded ones) — the "
                           "block-vs-refusal pairing is a §1 P13 instrument, not a "
                           "cause here"))
        if seen_slot:
            checks.append(("stream-slot 503s are the slot cap, not the counter's",
                           None,
                           f"{seen_slot} request(s) refused with `export already "
                           "streaming`: the static stream pool was full. NOT paired "
                           "with expref= — the firmware does not count these on "
                           "purpose (docs/REVIEW.md §1 P15)"))
        if ref_max and obs["fatals"] and ref_max != seen503:
            # expref= is a per-boot counter and the flood contained a boot: the
            # clients' tally spans both boots. Comparing them would be a grade
            # about the reboot, not about the counter.
            checks.append(("the firmware's refusal count covers what clients were refused",
                           None, f"expref= is per boot and the flood contained a boot: "
                                 f"{ref_max} vs {seen503} cannot be compared"))
        elif ref_max < seen_mem:
            checks.append(("the firmware's refusal count covers what clients were refused",
                           False,
                           f"the console's expref= peaked at {ref_max} while clients saw "
                           f"{seen_mem} memory/unworded x 503: two counters for one "
                           "fact — and the one on the console is the one a soak "
                           "reads (slot-cap 503s are excluded on purpose: the "
                           "firmware does not count those)"))
    # The two-transport flash leg: the web flood plus handset LOG EXPORTs reading
    # the same SPI flash in the same window. Three-state, because "the board has no
    # closed dive to export" is not a firmware finding and must not be a pass either.
    if obs["handset_requested"]:
        if obs["handset_error"]:
            checks.append(("the flash was read from both transports at once", None,
                           "not evaluated: " + obs["handset_error"]))
        else:
            checks.append(("the handset exported during the flood",
                           obs["handset_ok"] > 0,
                           f"{obs['handset_ok']} of {obs['handset_tried']} LOG EXPORTs "
                           "acknowledged" + (f"; refusals: {obs['handset_errs'][0]}"
                                             if obs["handset_errs"] else "")))
            checks.append(("the exports streamed rows, not just acks",
                           obs["handset_rows"] > 0,
                           f"{obs['handset_rows']} export lines received: an ack with "
                           "no rows means the flash read was commanded, not performed"))
    return checks


def selftest_storm() -> list[tuple[str, bool | None, str]]:
    """The storm grader, graded on captures that lie. No board, no radio.

    Every case here exists because a real run could produce that capture and the
    tool would have called it a pass: the flood never reached the AP, the console
    never showed an HB, an operator pushed --max-worst above the reboot budget, or
    the exports were acknowledged but streamed nothing.
    """
    base = dict(budget=1500, ceiling=HB_WORST_CYCLE_MS, budget_err="",
                recover_s=3.2, no_recover_probe=False, unreachable=0, answered=101,
                attempted=140, expected=112, min_ok=min_ok_default(8, 40),
                console_read=True, console_error=None,
                cfggen_behind=0, worst=9, max_gap_ms=5010, max_hb_gap=6000,
                fatals=[], handset_requested=False, handset_error="",
                handset_ok=0, handset_tried=0, handset_rows=0, handset_errs=[],
                max_recover=90.0, recover_probes=1, recover_unreachable=0,
                # §1 P12: one healthy beat, a block bigger than the export asks
                # for, no refusal on either side of the pairing.
                # Post-§1 P15 beat shape: the fifth field (expab=) is present.
                heap=[(180000, 96000, 70000, 0, 0)], seen_503=0, export_block=65536)

    def lie(**over):
        return {**base, **over}

    def bad(checks):
        """Claims the grader called FALSE. Not-evaluated is a different state and is
        never allowed to satisfy a "this must redden" case — that was a bug in this
        very helper: removing the answered-request floor left the run with a
        not-evaluated note, and a `is not True` filter counted that as a red, so the
        mutation that deleted the floor looked detected when it was not."""
        return [c[0] for c in checks if c[1] is False]

    def unresolved(checks):
        return [c[0] for c in checks if c[1] is None]

    checks: list[tuple[str, bool | None, str]] = []
    out: list[tuple[str, bool | None, str]] = []

    budget = None
    try:
        budget = firmware_stall_budget()
    except Exception as e:                      # an unreadable header IS the finding
        checks.append(("the stall budget is readable from the firmware header",
                       False, str(e)))
    if budget is not None:
        checks.append((f"the stall budget reads as a plausible number (got {budget} ms)",
                       100 <= budget <= 60_000,
                       f"TASK_STALL_CONTROL_MS = {budget} in "
                       f"{Path(__file__).resolve().parents[1] / 'include/config/defaults.h'}"))
        checks.append(("this tool's default ceiling is the acceptance run's ceiling, "
                       "imported rather than re-typed",
                       HB_WORST_CYCLE_MS < budget
                       and HB_WORST_CYCLE_MS >= max(int(STALL_BUDGET_MIN_FRACTION * budget),
                                                    MEASURED_WORST_RECORD_MS),
                       f"HB_WORST_CYCLE_MS = {HB_WORST_CYCLE_MS} vs budget {budget}, "
                       f"floor {MEASURED_WORST_RECORD_MS} ms"))
        # No second copy of either number in the code that decides pass/fail. The
        # docstring may narrate the old literals (it names them on purpose); the
        # grader and the argument parser may not use them.
        for fn, what in ((grade_storm, "the grader"), (main, "the runner")):
            src = inspect.getsource(fn)
            checks.append((f"{what} carries no hand-typed watchdog expiry or reboot budget",
                           "3011" not in src and "3061" not in src
                           and "1500" not in src and "default=800" not in src,
                           "a number the tool has no business owning: moving "
                           "TASK_STALL_CONTROL_MS would leave it behind in silence"))
        checks.append(("the grader reports the margin against the budget it read",
                       "TASK_STALL_CONTROL_MS" in inspect.getsource(grade_storm),
                       "the failure text quotes a remembered expiry instead of the "
                       "firmware's own number"))
        # The recovery leg's own two defects, pinned in source. (1) It used to stop
        # the console reader before probing, so a 130 s run's log ended at 48.7 s and
        # the failure sentence had no board-side evidence. (2) It used http_probe,
        # which returns None for every failure, so a bench that could not route and a
        # board that refused were the same line of output.
        msrc = inspect.getsource(main)
        # Ordering, stated so that a MISSING substring is a FAIL rather than a crash:
        # `.index()` raises ValueError, and a mutation that removes the probe call took
        # the whole selftest down with it instead of reddening this case.
        probe_at = msrc.find("probe_outcome(args.host")
        checks.append(("the console keeps being read through the recovery leg",
                       probe_at >= 0 and probe_at < msrc.find("console.stop()"),
                       "the run cannot say what the board was doing while it was being "
                       "asked to come back"))
        checks.append(("the recovery leg records WHICH LAYER failed",
                       "probe_outcome(args.host" in msrc and "http_probe(args.host" not in msrc,
                       "EHOSTUNREACH and ECONNREFUSED collapse into one sentence, and "
                       "one of them is the bench's fault"))
        checks.append(("the recovery leg repairs the bench's association instead of "
                       "probing a radio that is already down",
                       "recover_rejoined = rejoin(" in msrc,
                       "90 s of probes against a stale association measures nothing"))
        # The live join, both directions, through the same grader the bench runs.
        checks.extend([
            ("an operator ceiling above the reboot budget reddens the run",
             bool(bad(grade_storm(lie(ceiling=budget + 500)))),
             bad(grade_storm(lie(ceiling=budget + 500)))),
            ("an operator ceiling at the reboot budget reddens the run",
             bool(bad(grade_storm(lie(ceiling=budget)))),
             bad(grade_storm(lie(ceiling=budget)))),
            ("an operator ceiling below this bench's own record reddens the run",
             bool(bad(grade_storm(lie(ceiling=300)))),
             bad(grade_storm(lie(ceiling=300)))),
            ("a run whose budget cannot be read is not graded green",
             bool(bad(grade_storm(lie(budget=None,
                                      budget_err="no `#define TASK_STALL_CONTROL_MS`")))),
             bad(grade_storm(lie(budget=None,
                                 budget_err="no `#define TASK_STALL_CONTROL_MS`")))),
        ])
        # The boundary of the pinned ceiling, so it is shown to be live.
        for worst, should_fail in ((HB_WORST_CYCLE_MS - 1, False),
                                   (HB_WORST_CYCLE_MS, False),
                                   (HB_WORST_CYCLE_MS + 1, True),
                                   (budget, True)):
            ch = grade_storm(lie(worst=worst))
            f = [c for c in ch if c[0] == "worst= stayed under the ceiling"]
            out.append((f"worst={worst} is graded "
                        f"{'a cycle-time failure' if should_fail else 'clean'}",
                        bool(f) == should_fail,
                        f[0][2] if f else "the ceiling check did not fire at all"))

    # The answer floor, derived: a number that does not depend on the run's shape
    # cannot tell "the flood was thin" from "the flood reached nobody".
    fl = min_ok_default(8, 40.0)
    out.append(("the floor is below what that shape can even attempt",
                fl < expected_requests(8, 40.0), f"floor {fl} vs {expected_requests(8, 40.0):.0f}"))
    out.append(("the floor scales with the shape instead of being one constant",
                min_ok_default(2, 10.0) < min_ok_default(24, 120.0),
                f"{min_ok_default(2, 10.0)} vs {min_ok_default(24, 120.0)}"))
    out.append(("a thin flood is still graded against SOMETHING (floor never 0)",
                all(min_ok_default(c, s) >= 10 for c, s in ((1, 5.0), (24, 120.0))),
                [min_ok_default(c, s) for c, s in ((1, 5.0), (24, 120.0))]))
    thin = grade_storm({**base, "answered": 18, "attempted": 89})
    thin_load = [c for c in thin if c[0].startswith("the flood was the load")]
    out.append(("a thin flood does not earn a pass on the LOAD claim",
                bool(thin_load) and thin_load[0][1] is None
                and "of 89 attempts" in thin_load[0][2],
                thin_load[0][2] if thin_load else "the load-strength check never fired"))
    out.append(("...and a thin flood is not reported as a firmware failure either",
                bool(thin_load) and thin_load[0][1] is not False,
                thin_load[0][1] if thin_load else None))
    ok_load = [c for c in grade_storm(base) if c[0].startswith("the flood was the load")]
    out.append(("a flood that answered most of its attempts does earn it",
                bool(ok_load) and ok_load[0][1] is True,
                ok_load[0][2] if ok_load else "the load-strength check never fired"))

    # The reading of the header itself: a synthetic header answers, a look-alike is
    # refused instead of borrowing someone else's number.
    good = "#define TASK_STALL_CONTROL_MS       1500\n"
    lookalike = "#define TASK_STALL_CONTROL_MS_OTHER 999\n#define TASK_WATCHDOG_MS 1\n"
    checks.append(("the reader finds the define in a synthetic header",
                   stall_budget_from(good) == 1500, ""))
    try:
        got = stall_budget_from(lookalike)
        checks.append(("the reader refuses a header without the exact define",
                       False, f"it read {got} from a header that has no such define"))
    except ValueError:
        checks.append(("the reader refuses a header without the exact define", True, ""))

    # The false passes the bench can actually produce.
    checks.extend([
        ("a flood that never reached the access point reddens",
         bool(bad(grade_storm(lie(unreachable=240)))),
         bad(grade_storm(lie(unreachable=240)))),
        ("a flood that answered nothing reddens even with a quiet worst=",
         bool(bad(grade_storm(lie(answered=0)))),
         bad(grade_storm(lie(answered=0)))),
        ("a window with no HB line reddens rather than reporting no problem",
         bool(bad(grade_storm(lie(worst=None)))),
         bad(grade_storm(lie(worst=None)))),
        ("a silent listener after the flood reddens",
         bool(bad(grade_storm(lie(recover_s=None)))),
         bad(grade_storm(lie(recover_s=None)))),
        # The attribution. The run that produced the failure below (logs/
        # storm_twotransport_20261128_c8c.log) had 51 connect timeouts in its own
        # window and the board answered GET / in 0.04 s half an hour later, so the
        # tool's sentence blamed the controller for something it had not established.
        ("a recovery leg the bench could not route to is NOT a firmware failure",
         not bad(grade_storm(lie(recover_s=None, recover_probes=23,
                                  recover_unreachable=23))),
         bad(grade_storm(lie(recover_s=None, recover_probes=23,
                             recover_unreachable=23)))),
        ("...and it is not a pass either: the claim stays unresolved",
         bool(unresolved(grade_storm(lie(recover_s=None, recover_probes=23,
                                         recover_unreachable=23)))),
         unresolved(grade_storm(lie(recover_s=None, recover_probes=23,
                                    recover_unreachable=23)))),
        ("a recovery leg that reached the board even once IS the board's failure",
         bool(bad(grade_storm(lie(recover_s=None, recover_probes=23,
                                  recover_unreachable=22)))),
         bad(grade_storm(lie(recover_s=None, recover_probes=23,
                             recover_unreachable=22)))),
        ("the failure sentence says how many probes reached the board",
         "reaching the board" in next(
             c[2] for c in grade_storm(lie(recover_s=None, recover_probes=23,
                                          recover_unreachable=5))
             if c[0].startswith("the listener answers again")),
         next(c[2] for c in grade_storm(lie(recover_s=None, recover_probes=23,
                                            recover_unreachable=5))
              if c[0].startswith("the listener answers again"))),
        ("a fatal marker in the console reddens",
         bool(bad(grade_storm(lie(fatals=["Guru Meditation Error: Core 0 panic"])))),
         bad(grade_storm(lie(fatals=["Guru Meditation Error: Core 0 panic"])))),
        ("a control cycle that stopped reading its rules reddens",
         bool(bad(grade_storm(lie(cfggen_behind=4)))),
         bad(grade_storm(lie(cfggen_behind=4)))),
        ("an acked export that streamed no rows reddens",
         bool(bad(grade_storm(lie(handset_requested=True, handset_ok=2,
                                  handset_tried=2, handset_rows=0)))),
         bad(grade_storm(lie(handset_requested=True, handset_ok=2,
                             handset_tried=2, handset_rows=0)))),
        ("a refused export reddens the two-transport leg",
         bool(bad(grade_storm(lie(handset_requested=True, handset_ok=0,
                                  handset_tried=2, handset_rows=5,
                                  handset_errs=["ERR export locked in dive"])))),
         bad(grade_storm(lie(handset_requested=True, handset_ok=0,
                             handset_tried=2, handset_rows=5,
                             handset_errs=["ERR export locked in dive"])))),
        ("a handset leg that could not run is NOT a pass",
         all(c[1] in (True, None) for c in grade_storm(lie(
             handset_requested=True, handset_error="no closed dive on the board")))
         and any(c[1] is None for c in grade_storm(lie(
             handset_requested=True, handset_error="no closed dive on the board"))),
         [c[1] for c in grade_storm(lie(handset_requested=True,
                                        handset_error="no closed dive on the board"))]),
        # ---- §1 P12: the memory pairing, in both directions ------------------
        # The claim this telemetry exists for is the pairing: the flood's biggest
        # contiguous block against the block both export routes malloc. A run that
        # lost the tail, or whose ruler went unreadable, must not grade green; and a
        # run whose sample cannot answer the question (5 s beats, malloc's own
        # header) must say NOT EVALUATED instead of picking a side.
        ("a flood whose heap tail never arrived reddens",
         bool(bad(grade_storm(lie(heap=[])))),
         bad(grade_storm(lie(heap=[])))),
        # §1 P15 re-pointed: under-ruler + 503s is no longer claimable as
        # arithmetic (the routes allocate no such block), so the grade must be
        # NOT EVALUATED, not the old True. A lie that still claimed arithmetic
        # would redden THIS case.
        ("a flood under the ruler with client 503s is NOT EVALUATED on streaming routes",
         (lambda cs: cs and cs[0][1] is None and "P15" in cs[0][2])(
             [c for c in grade_storm(lie(heap=[(120000, 90000, 41000, 2)], seen_503=2))
              if c[0].startswith("a flood under the export ruler")]),
         [c for c in grade_storm(lie(heap=[(120000, 90000, 41000, 2)], seen_503=2))
          if c[0].startswith("a flood under the export ruler")]),
        ("...and a fragmented flood with no refusal is NOT EVALUATED, not a pass and not a red",
         (lambda cs: cs and cs[0][1] is None)(
             [c for c in grade_storm(lie(heap=[(120000, 90000, 41000, 0)], seen_503=0))
              if c[0].startswith("a flood that must refuse")]),
         [c for c in grade_storm(lie(heap=[(120000, 90000, 41000, 0)], seen_503=0))
          if c[0].startswith("a flood that must refuse")]),
        # §1 P15: the slot cap refuses a third concurrent stream on purpose, and
        # that refusal is NOT counted by the firmware. A pairing that reddens it
        # would punish the honest answer.
        ("slot-cap 503s do not redden the refusal pairing",
         not any("count covers what clients" in n
                 for n in bad(grade_storm(lie(heap=[(180000, 96000, 70000, 0, 0)],
                                              seen_503=3, seen_503_mem=0,
                                              seen_503_slot=3)))),
         bad(grade_storm(lie(heap=[(180000, 96000, 70000, 0, 0)], seen_503=3,
                             seen_503_mem=0, seen_503_slot=3)))),
        ("...and they ARE reported, quietly, as a separate line",
         any("slot cap" in c[0] for c in grade_storm(
             lie(heap=[(180000, 96000, 70000, 0, 0)], seen_503=3, seen_503_mem=0,
                 seen_503_slot=3))),
         [c[0] for c in grade_storm(lie(heap=[(180000, 96000, 70000, 0, 0)],
                                        seen_503=3, seen_503_mem=0, seen_503_slot=3))]),
        ("a flood that CUT export streams reddens; expab= is the witness",
         any("expab=" in n for n in bad(grade_storm(
             lie(heap=[(180000, 96000, 70000, 0, 0), (179000, 96000, 70000, 0, 2)])))),
         bad(grade_storm(lie(heap=[(180000, 96000, 70000, 0, 0),
                                   (179000, 96000, 70000, 0, 2)])))),
        ("a pre-P15 capture (no expab on any beat) is NOT EVALUATED on cuts, not green",
         (lambda cs: cs and cs[0][1] is None)(
             [c for c in grade_storm(lie(heap=[(180000, 96000, 70000, 0)]))
              if c[0].startswith("expab=")]),
         [c for c in grade_storm(lie(heap=[(180000, 96000, 70000, 0)]))
          if c[0].startswith("expab=")]),
        ("a client-side 503 the firmware did not count reddens the pairing",
         any("did not count" in n or "count covers what clients" in n
             for n in bad(grade_storm(lie(heap=[(180000, 96000, 70000, 0)], seen_503=3)))),
         bad(grade_storm(lie(heap=[(180000, 96000, 70000, 0)], seen_503=3)))),
        ("...and 503s with every sampled block big enough are NOT EVALUATED, not a firmware red",
         (lambda cs: cs and cs[0][1] is None)(
             [c for c in grade_storm(lie(heap=[(180000, 96000, 70000, 4)], seen_503=3))
              if c[0].startswith("503s with every sampled block")]),
         [c for c in grade_storm(lie(heap=[(180000, 96000, 70000, 4)], seen_503=3))
          if c[0].startswith("503s with every sampled block")]),
        ("an unreadable export block reddens instead of grading against a remembered 64 KB",
         bool(bad(grade_storm(lie(heap=[(180000, 96000, 70000, 0)], export_block=None)))),
         bad(grade_storm(lie(heap=[(180000, 96000, 70000, 0)], export_block=None)))),
        ("a flood that contained a boot does not compare a per-boot refusal count to it",
         (lambda cs: cs and cs[0][1] is None)(
             [c for c in grade_storm(lie(heap=[(150000, 80000, 66000, 2)], seen_503=6,
                                         fatals=["reset reason: PANIC"]))
              if "expref= is per boot" in c[2]]),
         [c for c in grade_storm(lie(heap=[(150000, 80000, 66000, 2)], seen_503=6,
                                     fatals=["reset reason: PANIC"]))
          if "expref= is per boot" in c[2]]),
        # The regex contract is imported from hw_accept, not re-typed here: three
        # copies of one wire format is how the memory story stops being read in one
        # of the three tools that grades it.
        ("web_storm does not keep a second copy of the heap-tail regex",
         're.compile(r"heap=' not in inspect.getsource(grade_storm)
         and 're.compile(r"heap=' not in inspect.getsource(main),
         "a local heap regex would drift from hw_accept's and soak_logger's in silence"),
        # Wired, not just written: the reader has to capture the tail and `main`
        # has to hand it to the grader. Either half missing and the flood's memory
        # report is a paragraph nobody computed.
        ("the console reader actually records the heap tail per beat",
         "self.heap.append(" in inspect.getsource(Console.run),
         "Console kept the cycle numbers and dropped the memory ones"),
        ("...and main hands those beats to the grader along with the 503 tally",
         "heap=heap_rows" in inspect.getsource(main) and "seen_503=seen_503" in msrc,
         "the beats were read and never graded against the refusals the clients saw"),
        ("a healthy capture grades green",
         not bad(grade_storm(base)) and not unresolved(grade_storm(base)),
         bad(grade_storm(base)) + unresolved(grade_storm(base))),
    ])
    return out + checks


# The routes the controller actually serves (src/comms/web_server.cpp). There is
# no JSON API: the page, its two assets, and the flash-backed CSV exports. The
# exports are the interesting load — each is a LittleFS read on the same SPI
# flash the dive log writes to, so a flood of them is the contention the control
# loop's margin has to survive. `/no-such` keeps onNotFound() (a redirect) in the
# mix, which is the path a captive-portal browser visit takes.
PATHS = ("/", "/style.css", "/app.js", "/surface.csv", "/dive/1.csv", "/dive/10.csv",
         "/no-such-path")

# How long a client holds a connection after asking, before it reconnects. Four
# seconds of silence is what a browser's dropped socket looks like from the server's
# side, and it is what the tool's own description has always claimed — the code used
# to bound the read loop by the WINDOW instead, so a client asked once and held for
# the whole run, and "24 clients" was not 24 requesters.
REQUEST_HOLD_S = 4.0


class Console(threading.Thread):
    """Reads the controller's console and keeps the HB-derived numbers.

    A serial read failure is recorded and the thread stops; the flood continues
    either way, because the load result and the console result are separate
    claims and neither should be able to hide the other.
    """

    def __init__(self, port: str, log: list[str]):
        super().__init__(daemon=True)
        self.port, self.log = port, log
        self.worst = None
        self.cfggen = []           # (published, chain) pairs, in arrival order
        # (free, floor, biggest block, export refusals) per beat. §1 P12: the
        # flood is the thing that fragments the heap, so the flood's own window is
        # where the biggest-block number has to be looked at.
        self.heap: list[tuple[int, int, int, int]] = []
        self.beats = 0
        self.max_gap_ms = None
        self.fatals: list[str] = []
        self.error: str | None = None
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
        last_beat = None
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
                    self.log.append(f"[{time.monotonic() - t0:7.2f}s] << {line}")
                    for marker in FATAL_MARKERS:
                        if marker in line:
                            self.fatals.append(line)
                    if HB_RE.match(line):
                        now = time.monotonic()
                        self.beats += 1
                        if last_beat is not None:
                            gap = int((now - last_beat) * 1000)
                            self.max_gap_ms = gap if self.max_gap_ms is None else max(
                                self.max_gap_ms, gap)
                        last_beat = now
                        m = HB_CYCLE_RE.search(line)
                        if m:
                            w = int(m.group(1))
                            self.worst = w if self.worst is None else max(self.worst, w)
                        g = HB_CFGGEN_RE.search(line)
                        if g:
                            self.cfggen.append((int(g.group(1)), int(g.group(2))))
                        h = HB_HEAP_RE.search(line)
                        if h:
                            # The fifth group (expab=, §1 P15) is absent on
                            # pre-P15 captures: None, NOT a fabricated zero.
                            self.heap.append(tuple(
                                int(x) if x is not None else None
                                for x in h.groups()))
        finally:
            ser.close()


class HandsetFlash(threading.Thread):
    """Reads dive exports out of the handset port DURING the web flood.

    This is the flash half of the load test, and it exists because the lever the
    review asked for is gone by policy: since 2026-11-28 a dive that is open cannot
    be exported from either transport, so "exports racing a dive's row writes" is
    unbuildable on purpose (docs/REVIEW.md §1 P2). The heaviest SPI-flash load this
    bench can still build deliberately is the SAME read from BOTH transports in the
    same window: the web flood's LittleFS reads, plus handset `LOG EXPORT n`, which
    is the biggest single read the firmware has. If that pair does not move `worst=`,
    the remaining margin is not reachable from a bench without rig hardware.

    The handset pipe on this bench is the S3 bridge (`/dev/ttyACM1`), and opening it
    resets that board: settle, then send a blank line and discard, because the
    bridge's banner lands in the CONTROLLER's line buffer (BENCH.md).
    """

    def __init__(self, port: str, log: list[str], stop: threading.Event):
        super().__init__(daemon=True)
        self.port, self.log, self.stop = port, log, stop
        self.tried = self.ok = self.rows = 0
        self.errs: list[str] = []
        self.error: str | None = None
        self.slot: int | None = None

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
        # The rows an export streams. `T,`/`D,`/`HB` are the LIVE feed on the same
        # wire and are deliberately not counted: they arrive whether or not the
        # flash was read, so counting them would let a refused export look like a
        # read. DIVE,/S,/E, only ever come from an export.
        row_prefixes = ("DIVE,", "S,", "E,", "M,")
        try:
            time.sleep(1.6)                      # the bridge behind this port reboots
            ser.reset_input_buffer()
            ser.write(b"\r\n")                   # flush the controller's line buffer
            ser.flush()
            time.sleep(0.3)
            ser.reset_input_buffer()

            def cmd(line: str, window: float, prefixes: tuple[str, ...]) -> list[str]:
                """Send `line`, read for `window`, and keep every line it sees.

                The row count happens HERE, in every window, not in a window of its
                own: the ack and the rows it announces are not separated in time —
                the first bench run of this leg acked `LOG EXPORT 10` at +6.32 s and
                streamed `DIVE,10,...` at +6.36 s, inside the ack's own window, and
                a following "read the rows" window then found nothing and reported
                `0 rows streamed` for an export that had streamed 160 lines.
                """
                ser.write(f"{line}\r\n".encode())
                ser.flush()
                out: list[str] = []
                end = time.monotonic() + window
                while time.monotonic() < end:
                    s = ser.readline().decode("utf-8", "replace").strip()
                    if s:
                        self.log.append(f"[{time.monotonic() - t0:7.2f}s] <<h {s}")
                        if s.startswith(row_prefixes):
                            self.rows += 1
                        if s.startswith(prefixes):
                            out.append(s)
                return out

            # A dive left open by an earlier run makes every export a refusal, and
            # a refusal is not a flash read: surface first, and say so if it fails.
            end_first = cmd("DIVE END", 1.5, ("OK", "ERR"))
            if not any(l.startswith("ERR no dive") for l in end_first):
                self.error = (f"the board was not at the surface before this leg "
                              f"(DIVE END answered {end_first or 'nothing'}); the "
                              "exports would have been refused, not read")
                return
            slots = [int(l.split(",")[1]) for l in cmd("LOG LIST", 2.5, ("L,",))
                     if len(l.split(",")) > 1 and l.split(",")[1].isdigit()]
            if not slots:
                self.error = ("no closed dive on the board: the two-transport flash "
                              "leg had nothing to read (run web_probe --dive-cycle "
                              "first to leave one)")
                return
            self.slot = max(slots)
            while not self.stop.is_set():
                acks = cmd(f"LOG EXPORT {self.slot}", 1.2, ("OK", "ERR"))
                self.tried += 1
                if any(a.startswith("OK") for a in acks):
                    self.ok += 1
                elif acks:
                    self.errs.append(acks[0])
                else:
                    self.errs.append("(no ack within 1.2 s)")
                # The rows come after the ack, streamed by loopTask: an ack with no
                # rows means the read was commanded, not performed.
                self.rows += len(cmd("", 1.5, ("DIVE,", "S,", "M,", "R,")))
        except Exception as e:  # noqa: BLE001 - a dead pipe IS the finding
            self.error = f"handset pipe failed mid-window: {e}"
        finally:
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass


def classify_exchange(data: bytes, status: str | None, closed: bool,
                      timed_out: bool, io_error: bool) -> list[str]:
    """Which counters one finished request bumps. Pure, because this exact shape was
    counted wrong and the bench believed the count.

    The answer and the socket's fate are two facts. The first version of this tool
    only counted a request as answered if the exchange ended without a read timeout,
    on the stated premise that "a status line may already have arrived... the except
    branch means nothing was ever answered". For a keep-alive server that premise is
    backwards: `/` is a 40 915-byte answer, the connection then stays open, the read
    times out at 4 s of silence, and the request was reported as `read-timeout` and
    not answered at all — one bench run showed `answered-200 2` beside
    `read-timeout 21` for a server that had answered everything (the run in
    logs/storm_twotransport_20261128_c8.log). A --min-ok floor then failed a run in
    which the controller had in fact answered 100% of the requests it accepted.
    """
    keys: list[str] = []
    if status is not None:
        keys.append(f"answered-{status}")
        keys.append("bytes")
        # §1 P15 (2026-11-29): two export 503s share the status line and mean
        # different things. `no memory for export` is the only one heapwatch's
        # expref= counts; `export already streaming` is the static slot pool
        # being full — policy, deliberately uncounted. Classifying on the body
        # here is what keeps the counter pairing from reddening an honest cap.
        if status == "503":
            if b"no memory for export" in data:
                keys.append("answered-503-memory")
            elif b"export already streaming" in data:
                keys.append("answered-503-slot")
            else:
                keys.append("answered-503-unworded")
    elif data:
        keys.append("header-only")
    else:
        keys.append("empty")
    if closed:
        keys.append("socket-closed")
    if timed_out:
        keys.append("socket-held-open")
    if io_error:
        keys.append("io-error")
    return keys


def selftest_exchange() -> list[tuple[str, bool | None, str]]:
    """The counting, graded on the captures that used to be miscounted."""
    page = b"HTTP/1.1 200 OK\r\n\r\n" + b"x" * 40915
    keep_alive = classify_exchange(page, "200", False, True, False)
    out = []
    out.append(("an answered request on a socket that stayed open counts as answered",
                "answered-200" in keep_alive, keep_alive))
    out.append(("...and its silence is recorded separately, not instead",
                "socket-held-open" in keep_alive and "read-timeout" not in keep_alive,
                keep_alive))
    out.append(("...and its bytes are counted, which is how the 40 KB page shows up",
                "bytes" in keep_alive, keep_alive))
    closed = classify_exchange(page, "200", True, False, False)
    out.append(("an answered request whose socket closed counts once, not twice",
                sum(1 for k in closed if k.startswith("answered-")) == 1
                and "socket-closed" in closed, closed))
    mem503 = classify_exchange(
        b"HTTP/1.1 503 Service Unavailable\r\n\r\nno memory for export",
        "503", True, False, False)
    slot503 = classify_exchange(
        b"HTTP/1.1 503 Service Unavailable\r\n\r\nexport already streaming",
        "503", True, False, False)
    out.append(("a memory-worded 503 is tallied where the counter pairing can use it",
                "answered-503-memory" in mem503 and "answered-503" in mem503, mem503))
    out.append(("a slot-cap 503 is tallied separately and never paired with expref=",
                "answered-503-slot" in slot503 and "answered-503-memory" not in slot503,
                slot503))
    refused = classify_exchange(b"", None, False, False, True)
    out.append(("a connection the server killed is not an answer",
                "answered-" not in "".join(refused) and "io-error" in refused
                and "empty" in refused, refused))
    # Bytes arrived, but never a complete status line: `status` is None because the
    # parser never saw a CRLF-terminated request line, which is exactly what a
    # half-delivered head looks like.
    head_only = classify_exchange(b"HTTP/1.1 50", None, False, True, False)
    out.append(("a status never completed to a status line is not an answer",
                 head_only.count("header-only") == 1
                 and not any(k.startswith("answered-") for k in head_only), head_only))
    # The shape itself, pinned in source: the hold is per-request. Bounding the read
    # loop by the window instead (what the first version did) makes every client ask
    # once for the whole run, and a 24-client flood then measures 24 requests.
    src = inspect.getsource(flood_one)
    out.append(("the client's read loop is bounded per-request, not by the window",
                "hold_end = time.monotonic() + REQUEST_HOLD_S" in src
                and "hold_end = window_end" not in src,
                "one request per client per run: the flood count would be the client "
                "count, not a load"))
    out.append(("every request reaches one classifier, so the counts cannot drift apart",
                "classify_exchange(" in src, "the counting is back inline"))
    return out


def flood_one(host: str, port: int, window_end: float, paths: list[str],
              counts: Counter, lock: threading.Lock, stop: threading.Event) -> None:
    """One client: open, ask, hold the socket for REQUEST_HOLD_S of silence, reconnect.

    That shape matters and is why this is not a polite poller: a real browser page
    holds several sockets open at once (page, CSS, JS, the exports a phone retries
    on a flaky link). Every open socket is a control block the controller has to
    carry, and the listener's accept queue is five deep
    (ASYNCTCP_LISTEN_BACKLOG, .pio/libdeps/esp32/AsyncTCP/src/AsyncTCP.cpp:179).
    How many simultaneous clients the box carries before it stops answering is
    exactly what this measures.

    `window_end` is a backstop for a server that streams forever; the hold that
    defines the shape is per-request, and an earlier version bounded the read loop by
    `window_end` alone, which made every client ask ONCE for the whole run.
    """
    i = 0
    while not stop.is_set():
        path = paths[i % len(paths)]
        i += 1
        try:
            s = socket.create_connection((host, port), timeout=4.0)
        except ConnectionRefusedError:
            with lock:
                counts["refused"] += 1
            time.sleep(0.05)
            continue
        except OSError as e:
            # Classified, not lumped. "connect-error" would hide the difference
            # between the listener's backlog being full (ECONNREFUSED, handled
            # above), the server closing on us (ECONNRESET / ETIMEDOUT, the radio
            # or the socket table), and a bench-side mistake like an interface
            # that is not associated (EHOSTUNREACH / ENETUNREACH) — the last one
            # means the flood measured NOTHING about the controller.
            with lock:
                code = getattr(e, "errno", None)
                name = errno.errorcode.get(code, "") if code else type(e).__name__
                counts[f"connect-{name or code or 'unknown'}"] += 1
            if not isinstance(e, socket.timeout):
                time.sleep(0.05)
            continue
        closed = timed_out = io_error = False
        try:
            s.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
            data = b""
            status = None
            # The hold is per-request, not per-window: 4 s of silence after the
            # response, then reconnect. The first version bounded this loop by the
            # WINDOW end and let the socket timeout end it by accident, so the two
            # descriptions of the shape disagreed and neither was enforced.
            hold_end = time.monotonic() + REQUEST_HOLD_S
            while time.monotonic() < hold_end and len(data) < 400000:
                chunk = s.recv(8192)
                if not chunk:
                    closed = True          # the server closed: a complete exchange
                    break
                data += chunk
                if status is None and b"\r\n" in data:
                    head = data.split(b"\r\n", 1)[0].split()
                    if len(head) >= 2 and head[0].startswith(b"HTTP/"):
                        status = head[1].decode("ascii", "replace")
                if stop.is_set():
                    break
        except socket.timeout:
            # Four seconds of silence AFTER the response is the normal end of a
            # keep-alive exchange, not a failure to answer. The old code counted
            # this case as "nothing answered" on the stated premise that a status
            # line could not already have arrived; it can, and for a 40 KB page with
            # the connection still open it always has: `/` came back answered, then
            # timed out, and the run reported `read-timeout 21, answered-200 2` for
            # a server that had answered every one of them.
            timed_out = True
        except OSError:
            io_error = True
        finally:
            with lock:
                for key in classify_exchange(data, status, closed, timed_out, io_error):
                    # `bytes` is the one counter that carries an amount rather than a
                    # tally; classify_exchange names it, this is where the size lives.
                    counts[key] += len(data) if key == "bytes" else 1
            try:
                s.close()
            except OSError:
                pass


def hold_half_open(host: str, port: int, n: int, stop: threading.Event) -> list[socket.socket]:
    """Connect and send a PARTIAL request line, then hold: backlog pressure without
    any server work. This is the shape a flaky 2.4 GHz link leaves behind, and the
    listener's backlog is what it tests."""
    socks = []
    for i in range(n):
        try:
            s = socket.create_connection((host, port), timeout=3.0)
            s.sendall(b"GET /surface.cs")     # never completed
            socks.append(s)
        except OSError:
            break
    stop.wait()
    for s in socks:
        try:
            s.close()
        except OSError:
            pass
    return len(socks)


def nmcli(log: list[str], *argv: str) -> str:
    """One nmcli call on THIS machine. Bench-only lever, same as hw_accept.py's:
    it exists because the storm opens the console port, which resets the board,
    which restarts the access point, which leaves the PC's association stale —
    associated in NetworkManager and unreachable on the wire (arp INCOMPLETE).
    Not silently: the caller reports what the rejoin cost."""
    import subprocess
    t0 = time.monotonic()
    try:
        r = subprocess.run(["nmcli"] + list(argv), capture_output=True, text=True, timeout=25)
        out = (r.stdout or r.stderr or "").strip()
        log.append(f"[{time.monotonic() - t0:7.2f}s] (nmcli {' '.join(argv)!r}: "
                   f"rc={r.returncode} {out.splitlines()[:1]})")
        return out
    except (OSError, subprocess.SubprocessError) as e:
        log.append(f"[{time.monotonic() - t0:7.2f}s] (nmcli failed: {e})")
        return ""


def rejoin(log: list[str], wlan: str, profile: str, host: str, port: int,
           window_s: float = 60.0) -> bool:
    """Drop the interface and bring the profile back, until the SERVER answers.

    Retried because the board behind this profile is the one being reset by the
    console open: `nmcli connection up` fails with "the Wi-Fi network could not be
    found" for the several seconds the AP takes to come back after that reset, and
    a single attempt then reads as a bench fault instead of a boot in progress. The
    exit condition is a GET that answers, not `nmcli` returning success: NetworkManager
    has before reported ESP-CCR "activated" while ARP for 192.168.4.1 was INCOMPLETE
    (BENCH.md), and an association that cannot answer HTTP is not a rejoin.
    """
    end = time.monotonic() + window_s
    attempt = 0
    while time.monotonic() < end:
        attempt += 1
        nmcli(log, "device", "disconnect", wlan)
        nmcli(log, "connection", "up", profile)
        t1 = time.monotonic()
        while time.monotonic() - t1 < 6.0:
            if http_probe(host, port):
                log.append(f"(rejoined {profile} on attempt {attempt}: the server "
                           "answered)")
                return True
            time.sleep(1.0)
    log.append(f"(never rejoined {profile} within {window_s:.0f} s, {attempt} attempts)")
    return False


# errno names that mean the BENCH could not route to the board at all — the PC's
# radio, not the controller. Kept as names because `errno.errorcode` gives them and
# the counts are printed as strings.
BENCH_UNREACHABLE = ("EHOSTUNREACH", "ENETUNREACH", "ENODEV", "ENONET")


def probe_outcome(host: str, port: int, path: str = "/") -> tuple[str | None, str]:
    """One real GET, and WHICH LAYER failed. Returns (status code or None, kind).

    The kind is not decoration. A recovery leg that says "the listener did not answer
    for 90 s" is accusing the controller, and on this bench the same words also
    describe the PC's association having gone stale — the two have opposite meanings
    and the first version of this tool could not tell them apart, because every
    failure collapsed to `None`. EHOSTUNREACH/ENETUNREACH is the bench's radio;
    ECONNREFUSED is the board refusing at the socket table; a connect that completes
    and then says nothing is the listener saturated.
    """
    try:
        s = socket.create_connection((host, port), timeout=6.0)
    except OSError as e:
        code = getattr(e, "errno", None)
        return None, errno.errorcode.get(code, "") or type(e).__name__
    try:
        return _get_status(s, host, port, path), "answered-or-dead-socket"
    except OSError as e:
        return None, errno.errorcode.get(getattr(e, "errno", None), "") or type(e).__name__
    finally:
        try:
            s.close()
        except OSError:
            pass


def _get_status(s: socket.socket, host: str, port: int, path: str) -> str:
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
    s.settimeout(8.0)
    data = b""
    while len(data) < 4096:
        chunk = s.recv(1024)
        if not chunk:
            break
        data += chunk
    head = data.split(b"\r\n", 1)[0].split()
    if len(head) >= 2 and head[0].startswith(b"HTTP/"):
        return head[1].decode("ascii", "replace")
    return "no-status"


def http_probe(host: str, port: int, path: str = "/") -> str | None:
    """One real GET. Returns the status line's code, or None if nothing answered.

    A bare TCP connect is NOT the preflight this tool needs: while the box is
    saturated its listener still completes SYNs and never sends a byte, so a
    connect-only check reports "reached" about a server that answers nothing.
    Found on the bench 2026-11-27, when a run whose preflight passed returned 0
    replies.
    """
    code, _ = probe_outcome(host, port, path)
    return code


def wait_for_server(host: str, port: int, timeout_s: float, log: list[str]) -> bool:
    """Poll with a real GET until the server answers. False if it never did."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        code = http_probe(host, port)
        if code and code != "no-status":
            log.append(f"[{time.monotonic() - t0:7.2f}s] (server answered "
                       f"HTTP {code} on {host}:{port})")
            return True
        time.sleep(1.0)
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selftest", action="store_true",
                    help="grade the storm grader on lying captures and exit; no board, "
                         "no radio, no ports")
    ap.add_argument("--host", default="192.168.4.1")
    ap.add_argument("--port", type=int, default=80)
    ap.add_argument("--console", default=None,
                    help="controller console port; REBOOTS the board when opened")
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--clients", type=int, default=24,
                    help="concurrent requesting clients")
    ap.add_argument("--half-open", type=int, default=120,
                    help="connections held with a partial request")
    ap.add_argument("--handset-port", default=None,
                    help="handset pipe (this bench: the S3 bridge on /dev/ttyACM1). With "
                         "it, handset LOG EXPORTs run in the same window as the web "
                         "flood: the same SPI flash read from both transports at once, "
                         "which is the heaviest flash load this bench can build now "
                         "that a live dive cannot be exported at all")
    ap.add_argument("--max-worst", type=int, default=None,
                    help="graded ceiling on HB worst= during the flood. Default: "
                         "hw_accept.py's grade — one number for both tools, and both "
                         "graded against TASK_STALL_CONTROL_MS read out of "
                         "include/config/defaults.h at import")
    ap.add_argument("--max-hb-gap", type=int, default=6000,
                    help="graded ceiling on the gap between HB beats")
    ap.add_argument("--min-ok", type=int, default=None,
                    help="minimum answered requests over the window. Default: one third "
                         "of what this shape can even attempt (clients x seconds / "
                         f"(hold {REQUEST_HOLD_S:.0f}s + connect)), because an absolute "
                         "floor cannot tell a thin flood from a flood that reached "
                         "nobody, and 50 was unreachable at 8 clients x 40 s")
    ap.add_argument("--max-recover", type=float, default=90.0,
                    help="seconds to wait after the window for the listener to answer again")
    ap.add_argument("--no-recover-probe", action="store_true",
                    help="skip the after-the-window recovery measurement")
    ap.add_argument("--log", default=None, help="write the console capture here")
    ap.add_argument("--nmcli-profile", default=None,
                    help="NetworkManager profile to re-join if the server stops answering after "
                         "the console open reset the board (this bench: ESP-CCR-3828)")
    ap.add_argument("--wlan", default="wlan0", help="interface to drop before rejoining")
    args = ap.parse_args()

    if args.selftest:
        fails = 0
        for name, ok, detail in [*selftest_storm(), *selftest_exchange()]:
            print(f"  [{'PASS' if ok is True else ('SKIP' if ok is None else 'FAIL')}] "
                  f"{name}" + (f": {detail}" if detail and ok is not True else ""))
            if ok is not True:
                fails += 1
        print(f"\n{fails} failure(s)")
        return 1 if fails else 0

    ceiling = HB_WORST_CYCLE_MS if args.max_worst is None else args.max_worst
    print(f"stall budget read from include/config/defaults.h: "
          f"{FIRMWARE_STALL_BUDGET_MS} ms; worst= ceiling for this run: {ceiling} ms"
          + ("" if FIRMWARE_STALL_BUDGET_MS is not None else "  <-- UNANCHORED"))

    console_log: list[str] = []
    console: Console | None = None
    if args.console:
        console = Console(args.console, console_log)
        console.start()
        # Opening the console port resets this bench's controller, and the access
        # point restarts with it. That reset is the TOOL's doing, so repairing the
        # association is not a rescue for a failed run: re-join first, then arm the
        # window. The earlier shape only re-joined when the server never answered,
        # which left the window running against a stale association — 29 connects
        # timed out and 7 came back EHOSTUNREACH while the handset pipe, which needs
        # no radio, worked perfectly (logs/storm_twotransport_20261128_c4.log).
        if args.nmcli_profile:
            rejoin(console_log, args.wlan, args.nmcli_profile,
                   args.host, args.port, 60.0)
    # Opening the console port reset the board. The access point is not up until a
    # few seconds into the boot (banner ~1.5 s, LittleFS mount ~2 s, softAP after
    # that), and on this bench the PC rejoins ESP-CCR through NetworkManager only
    # after the AP reappears — so the window does not start until a TCP connect to
    # the server actually succeeds. Flooding before that measures a boot and a
    # radio, not the load.
    reached = wait_for_server(args.host, args.port, 40.0, console_log)
    rejoined = False
    if not reached and args.nmcli_profile:
        # The stale-association case, and the only honest repair: drop the
        # interface, re-join the profile, wait again. Reported in the summary,
        # because a flood that needed the bench's radio re-armed mid-run is a
        # different run from one that did not.
        rejoined = rejoin(console_log, args.wlan, args.nmcli_profile,
                          args.host, args.port)
        reached = rejoined or wait_for_server(args.host, args.port, 30.0, console_log)

    stop = threading.Event()
    counts: Counter = Counter()
    lock = threading.Lock()

    handset: HandsetFlash | None = None
    if args.handset_port:
        handset = HandsetFlash(args.handset_port, console_log, stop)
        handset.start()
        # Its preamble — surface check, LOG LIST, first slot — runs before its first
        # export. Give it that time BEFORE the window is armed, so the window is the
        # window and both transports are loading flash for all of it.
        time.sleep(4.5)
    end = time.monotonic() + args.seconds

    held: list[threading.Thread] = []
    if args.half_open:
        t = threading.Thread(target=hold_half_open,
                             args=(args.host, args.port, args.half_open, stop),
                             daemon=True)
        t.start()
        held.append(t)

    workers = [threading.Thread(target=flood_one,
                                args=(args.host, args.port, end, list(PATHS),
                                      counts, lock, stop),
                                daemon=True)
               for _ in range(args.clients)]
    for w in workers:
        w.start()
    while time.monotonic() < end:
        time.sleep(0.5)
    stop.set()
    for w in workers:
        w.join(timeout=6.0)
    # The console reader is deliberately NOT stopped here. The recovery leg below
    # asks whether the board comes back, and a run that closes its eyes for those 90
    # s cannot tell "the listener stayed dead" from "the board rebooted" from "the
    # bench lost its association" — the first version stopped the reader before the
    # probe, so its own log ended at 48.7 s of a run that ran to 130 s
    # (logs/storm_twotransport_20261128_c8c.log) and its failure sentence had no
    # evidence behind it. One of those three is a firmware finding, one is not, and
    # the run has to be able to say which.
    if handset:
        # Its last export can still be draining rows; the counts printed below are
        # the counts of the window, so wait for the thread to notice the stop.
        handset.join(timeout=8.0)

    print(f"\nclients {args.clients}, half-open {args.half_open}, window {args.seconds:.0f} s")
    # Every outcome the clients saw, including the error codes: the shape of a
    # failure is the finding (ECONNREFUSED = backlog full, ECONNRESET = the
    # server hung up, EHOSTUNREACH = the bench was not associated at all).
    for key in sorted(counts):
        if key != "bytes":
            print(f"  {key:<24} {counts[key]}")
    print(f"  {'bytes':<24} {counts['bytes']}")
    # Every status the server actually sent counts as an answer: a 503 with a
    # reason ("no memory for export") is the web layer degrading honestly, and a
    # 404/302 is work done. Only silence is a failure to answer.
    answered_ct = sum(v for k, v in counts.items() if k.startswith("answered-"))
    # One attempt can produce two counters (an answer AND a socket that stayed open),
    # so the attempt count is not the sum of the table: exclude the fate counters.
    attempted = sum(v for k, v in counts.items()
                    if k not in ("bytes", "socket-closed", "socket-held-open"))
    expected = expected_requests(args.clients, args.seconds)
    min_ok = (min_ok_default(args.clients, args.seconds)
              if args.min_ok is None else args.min_ok)
    print(f"  {'answered/attempted':<24} {answered_ct} / {attempted} "
          f"(floor {min_ok}, ~{expected:.0f} attempts this shape can make)")

    # The memory picture beside the answer tally (docs/REVIEW.md §1 P12). The 503s
    # are in the table above as `answered-503`: the refusal is the web layer
    # degrading honestly, and what used to be missing was the number that says WHY.
    seen_503 = counts.get("answered-503", 0)
    # §1 P15 split: which 503s said WHY. Unworded ones count with the memory
    # side for pairing (conservative); slot-cap ones stand alone.
    seen_503_mem = (counts.get("answered-503-memory", 0)
                    + counts.get("answered-503-unworded", 0))
    seen_503_slot = counts.get("answered-503-slot", 0)
    heap_rows = console.heap if console else []
    if heap_rows:
        cuts = [h[4] for h in heap_rows if len(h) > 4 and h[4] is not None]
        print(f"  {'memory (HB beats)':<24} {len(heap_rows)} beats: min free "
              f"{min(h[0] for h in heap_rows)}, board floor "
              f"{min(h[1] for h in heap_rows)}, biggest block down to "
              f"{min(h[2] for h in heap_rows)}, firmware export refusals "
              f"{max(h[3] for h in heap_rows)}"
              + (f", streams cut {max(cuts)}" if cuts else "")
              + f" (the {FIRMWARE_EXPORT_BLOCK if FIRMWARE_EXPORT_BLOCK else 'UNREADABLE'} "
              f"B export block is a ruler, not an allocation, since §1 P15)")

    # How long the listener stays dead after the load stops. Measured, not
    # assumed: the flood ending is not the same event as the dashboard working
    # again, and "it recovered" without a number is the claim that hides a
    # diver's phone staring at a spinner.
    #
    # And the failure is attributed, not just asserted. Every probe outcome is
    # tallied by errno name, because on this bench "the listener did not answer for
    # 90 s" has two completely different causes with the same client-side signature:
    # the controller refusing (its listener, a firmware finding) and the PC's
    # association going stale (EHOSTUNREACH, a bench finding about a radio). The
    # flood's own window ended with 51 connect timeouts in
    # logs/storm_twotransport_20261128_c8c.log, that run's recovery leg then failed,
    # and 30 minutes later the same board answered GET / in 0.04 s — so the honest
    # reading of that failure is "unattributed", and the tally is what stops the tool
    # from blaming the firmware for the radio next time.
    recover_s = None
    recover_probes = 0
    recover_unreachable = 0
    recover_kinds: Counter = Counter()
    recover_rejoined = False
    if not args.no_recover_probe:
        t0 = time.monotonic()
        while time.monotonic() - t0 < args.max_recover:
            code, kind = probe_outcome(args.host, args.port)
            recover_probes += 1
            if code and code != "no-status":
                recover_s = round(time.monotonic() - t0, 1)
                break
            recover_kinds[kind] += 1
            if kind in BENCH_UNREACHABLE and not recover_rejoined and args.nmcli_profile:
                # The bench-side repair, once, and reported: a recovery leg that had
                # to re-arm the PC's radio is measuring something different from one
                # that did not, and the number is only comparable if the log says so.
                console_log.append(f"(recovery probe saw {kind}: re-arming the bench's "
                                   "association)")
                recover_rejoined = rejoin(console_log, args.wlan, args.nmcli_profile,
                                          args.host, args.port, 45.0)
            time.sleep(2.0)
        # A recovery leg whose probes were ALL bench-side unreachable says nothing
        # about the controller, so it is not evaluated rather than failed; anything
        # else (the board refused, or answered nothing while reachable) is the board's.
        recover_unreachable = (recover_probes
                               if recover_probes and all(
                                   k in BENCH_UNREACHABLE for k in recover_kinds) else 0)
        if recover_s is not None:
            print(f"  answered again after   {recover_s} s"
                  + (" (after re-arming the bench's association)" if recover_rejoined
                     else ""))
        else:
            print(f"  never answered within  {args.max_recover:.0f} s; "
                  f"{recover_probes} probes: "
                  + ", ".join(f"{k} x{v}" for k, v in recover_kinds.most_common())
                  + (" — bench-side: the PC could not route to the access point"
                     if recover_unreachable == recover_probes else ""))

    # Only now is the console done: the recovery leg's HB lines are part of the record.
    if console:
        console.stop()
        console.join(timeout=4.0)
    if args.log:
        with open(args.log, "w") as f:
            f.write("\n".join(console_log) + "\n")

    if console is None:
        print("console not read: worst= and the fatal-marker checks did NOT run "
              "(pass --console to run them)")
    elif console.error:
        print(f"  console error: {console.error}")
    else:
        print(f"  HB beats       {console.beats}")
        print(f"  max HB gap     {console.max_gap_ms} ms")
        if not args.no_recover_probe:
            # Say what the counters span. The console stays open through the recovery
            # leg on purpose, so a board that reboots or stalls while the listener is
            # being waited for cannot hide in the gap between the two legs — but that
            # also means these counts are not only the flood's.
            print(f"  HB counting    spans the window plus the recovery leg")
        if console.worst is not None and FIRMWARE_STALL_BUDGET_MS:
            print(f"  max worst=     {console.worst} ms   "
                  f"{console.worst * 100.0 / FIRMWARE_STALL_BUDGET_MS:.2f}% of the "
                  f"{FIRMWARE_STALL_BUDGET_MS} ms TASK_STALL_CONTROL_MS the supervisor "
                  f"reboots at (ceiling {ceiling} ms)")
        else:
            print(f"  max worst=     {console.worst} ms   (ceiling {ceiling} ms)")
        if console.cfggen:
            pub, chain = console.cfggen[-1]
            print(f"  cfggen         {pub}/{chain} "
                  f"(worst skew behind {max(p - c for p, c in console.cfggen)})")
    if handset is not None:
        if handset.error:
            print(f"  handset flash  {handset.error}")
        else:
            print(f"  handset flash  {handset.ok}/{handset.tried} LOG EXPORTs acked, "
                  f"{handset.rows} rows streamed, slot {handset.slot}")
            if handset.errs:
                print(f"                 refusals: {handset.errs[:3]}")

    checks = grade_storm(dict(
        budget=FIRMWARE_STALL_BUDGET_MS, budget_err=STALL_BUDGET_ERROR, ceiling=ceiling,
        recover_s=recover_s, no_recover_probe=args.no_recover_probe,
        recover_probes=recover_probes, recover_unreachable=recover_unreachable,
        unreachable=counts["connect-EHOSTUNREACH"] + counts["connect-ENETUNREACH"],
        answered=answered_ct, attempted=attempted, expected=expected, min_ok=min_ok,
        console_read=console is not None,
        console_error=console.error if console else None,
        cfggen_behind=(max(p - c for p, c in console.cfggen)
                       if console and console.cfggen else None),
        worst=console.worst if console else None,
        max_gap_ms=console.max_gap_ms if console else None,
        max_hb_gap=args.max_hb_gap,
        fatals=console.fatals if console else [],
        handset_requested=bool(args.handset_port),
        handset_error=((handset.error or "") if handset else
                       "no handset port passed: --handset-port <port> runs handset "
                       "LOG EXPORTs in the same window as the web flood"),
        handset_ok=handset.ok if handset else 0,
        handset_tried=handset.tried if handset else 0,
        handset_rows=handset.rows if handset else 0,
        handset_errs=handset.errs if handset else [],
        max_recover=args.max_recover,
        heap=heap_rows, seen_503=seen_503, seen_503_mem=seen_503_mem,
        seen_503_slot=seen_503_slot, export_block=FIRMWARE_EXPORT_BLOCK,
    ))

    print()
    notes = 0
    for name, ok, detail in checks:
        if ok is None:
            notes += 1
            print(f"NOT EVALUATED {name}: {detail}")
        elif ok is False:
            print(f"FAIL {name}: {detail}")
    print(f"{sum(1 for _, ok, _ in checks if ok is False)} failure(s)"
          + (f", {notes} not evaluated" if notes else ""))
    return 1 if any(ok is False for _, ok, _ in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
