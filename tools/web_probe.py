#!/usr/bin/env python3
"""Verify the surface web stack end to end: page, captive DNS, and the WebSocket.

Why this exists: the handset link is the in-water transport, but the web AP is
how a diver sees the dive plan, the settings page and the CSV exports at the
surface, and both are supposed to run the SAME command path with the SAME
refusals. Until 2026-11-23 nothing on the bench proved that: radio_stress only
proves the AP comes back up, and BENCH.md said "join it from a phone and look" —
which is not a check anyone can run twice and compare.

What it verifies, and what each part is for:

  HTTP     / serves, and the bytes are IDENTICAL to data/index.html (the check
           that found the stale-LittleFS defect, see BENCH.md C2-f); the page
           references nothing external (the AP has no internet, so any CDN link
           is a broken page under water); /favicon.ico is 204; an unknown path
           302s to /, which is what makes the captive portal work; /app.js 404s,
           because the page is one self-contained file.
  DNS      any name resolves to the AP: the other captive-portal half.
  WebSocket handshake verified against RFC 6455 (Sec-WebSocket-Accept computed
           here, no library: a dependency would be verifying itself); the
           `#boot <uptimeMs> <freeHeap>` hello; then the `#<lines>` marker
           contract for every command - the browser cannot know where an answer
           ends unless the marker count equals the answer's line count - and for
           the over-long case that the marker says `dropped`.
  EQUALITY each command sent twice, BACK TO BACK, once over the WebSocket and
            once on UART2: sixteen commands, one command path and two transports
            (the project's central claim). Thirteen must be byte-identical -
            including the over-long case, comparable only since `proto::LineReader`
            drops the whole line on UART2 instead of truncating it and dispatching
            the tail as a second command. Three are compared with NAMED fields
            excepted, and the exception is stated in the check itself: `GET DS`
            (`age_s`), `GET WIFI` (`idle_left_s`, `stations`) and `GET HEAP` (all
            four memory samples: they are samples of an allocating machine, and the
            refusal count moves if any client is refused an export between the two
            sends). The SHAPE of the HEAP line is compared, so a transport answering
            heap out of its own copy is caught. Each command asks on its OWN web
            window: the board addresses replies per client, so one shared connection
            hands a late reply to the NEXT command - docs/REVIEW.md §1 P11, one lost
            answer and 13 of 15 pairs red on good firmware. A pair whose window never
            showed its answer boundary (the web's `#<n>` marker, UART2's stream
            resuming) is retried once and then NOT EVALUATED, and the phase ends with
            a check naming the pairs nobody compared; --compare-window and
            --compare-retries exist to exercise that path on metal.
  DIVE     --dive-cycle: the probe posts the clock first (a surface client IS
           the time source - the page the browser loads does the same), DIVE
           START from the browser must take the radio out from under a client
           and kill its socket, the dive must then close over UART2 (the web
           cannot close the dive that switched itself off), the AP must come
           back with a fresh WebSocket working, and the dive this run created
           must carry the clock this run posted - dated, and rendering that
           epoch, not merely "some date". Needs --handset for exactly that
           reason.

  LOCK     --export-lock: the dive lock on GET /dive/<n>.csv. The refusal's
           words and HTTP code are read out of src/comms/export_lock.h rather
           than retyped here. DIVE START opens the dive on UART2, not over the
           socket - the teardown kills that - and the same URL is fetched
           immediately, racing the radio teardown that follows the dive gate.
           Refused 409 inside the window with the handset's own sentence, and
           answering rows again at the surface, is what the firmware promises;
           a run that catches no window reports itself NOT EVALUATED instead of
           passing. Needs --handset; --dive-cycle first is what leaves a
           closed, dated dive to ask for.

  --selftest grades the dive identity-row grader, the transport scrubber, the
           page checks, the surface-log grader, the export-lock grader and the
           transport-comparison phase - that last one driven end to end against a
           scripted board which answers per client and can be told to answer late or
           to hand a window the previous command's reply - on known-good and on lying
           captures; no board, no ports.

Needs a station joined to the controller's AP first: SSID `ESP-CCR-XXXX`, where
XXXX is the MAC tail a scan shows; WPA2; password = the AP_PASS setting. HOW the
machine joins is the operator's setup and this project does not prescribe it -
the tool never connects, disconnects or reconfigures anything. It talks HTTP and
WebSocket to --host, and only ever SCANs the air (read-only) to confirm the AP is
broadcasting. If the station is not joined, the checks that need it report
themselves as not evaluated rather than failing the firmware for it.

    tools/web_probe.py [--host 192.168.4.1] [--handset /dev/ttyACM1]
                       [--dive-cycle] [--export-lock] [--no-dns] [--selftest]

Exit 0 = every claim held. 1 = one did not. --handset is optional; without it the
cross-transport equality and dive-cycle phases are skipped and the rest still
runs. Verdicts are three-state: PASS, FAIL, and SKIP for anything this machine
could not observe.
"""
import argparse
import base64
import datetime
import hashlib
import os
import re
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from port_id import open_quiet          # noqa: E402  (console reader, no reset)
# The block both web export routes malloc, read out of src/comms/heapwatch.h by
# hw_accept.py — imported, not retyped, so the ruler is the firmware's number and
# not a remembered 64 KB (the same join web_storm.py uses).
from hw_accept import FIRMWARE_EXPORT_BLOCK  # noqa: E402

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"     # RFC 6455

# The answer marker is the ONLY '#' line that means "answer complete". The
# WebSocket also sends `#boot <uptimeMs> <freeHeap>` when a client connects.
MARKER_RE = re.compile(r"#\d+( dropped)?")
# The same marker with its COUNT captured (MARKER_RE's only group is the
# ` dropped` suffix, so it cannot answer "how many lines did the server claim?").
MARKER_COUNT = re.compile(r"#(\d+)( dropped)?")

# (command, why, mode). Ordered so that NOTHING before the last two changes
# state: the same command is run on both transports back to back, and if a write
# sat in the middle the second transport would correctly answer differently and
# the check would report that as a disagreement. Refusals and reads first; the
# one write and its read-back last. GET HIST is deliberately absent: the
# histogram is derived from a live ring, so the same command 10 s apart
# legitimately answers differently on the same transport, which proves nothing
# about the other one.
#
# mode "identical"   - the non-stream reply lines must be byte-identical.
# "fresh-window"     - extra flag: wait out the UART task's 2 s overflow-error
#   rate limit first, or that answer is legitimately missing (silence).
MATRIX = [
    ("AUTO", "cold-boot lockout", "identical"),
    ("SET SP2=2.5", "range refusal", "identical"),
    ("FROBNICATE", "unknown command does nothing", "identical"),
    ("GET SCHEMA", "ranges the page will enforce", "identical"),
    ("GET *", "every setting", "identical"),
    ("GET FAULT", "fuse/duty picture", "identical"),
    # The memory behind a refused web export (docs/REVIEW.md §1 P12), on the same
    # command path as everything else. All four fields are samples of an allocating
    # machine and are excepted — free bytes and the biggest contiguous block move
    # with every request, and the refusal count moves if any client on the network
    # has an export refused in the ~0.4 s between the two sends, which is what
    # happens when this phase runs beside a web_storm flood. What is NOT excepted is
    # the shape: one `HEAP,` line of five decimal fields on both transports — the
    # four of §1 P12 plus the §1 P15 abort count. That is the whole point of the
    # key: the handset and the browser read the same counters in
    # comms/heapwatch.cpp, so a web layer answering heap out of its own private
    # copy (the dead `minFreeHeap()` this item replaced), or one transport still
    # answering the old four-number line, is caught here.
    # The refusal COUNT's cross-transport equality is graded where it cannot move
    # between reads: hw_accept.py's grade_heap and web_storm.py's pairing.
    ("GET HEAP", "free / floor / biggest block / export refusals / export aborts",
     "identical-except-memory"),
    # Which chip owns depth. Compared with one field excepted, and the exception
    # is stated rather than waved at: `age_s` is seconds since that chip's last
    # good read, and the two sends are ~0.4 s apart, so THAT field may legitimately
    # differ. The name, the address and the three flags must be the same bytes on
    # both transports — there is one command path, and a web bridge that answered
    # depth provenance out of its own copy is exactly what this catches.
    ("GET DS", "which chip owns depth, and whether it is being used",
     "identical-except-age"),
    # The radio's state (2026-11-26), same discipline as DS: `idle_left_s` is a
    # countdown sampled ~0.4 s apart, and `stations` is whatever associated
    # between the two sends — both excepted. `on` and `held_by` are NOT: the
    # policy lives in the shared router, so a web answer and a handset answer
    # about WHO HOLDS THE RADIO must be the same bytes even though the radio
    # changes state on its own between the two sends far more readily than a
    # sensor age does. A disagreement there is two command surfaces with two
    # opinions — the thing this whole section exists to catch.
    ("GET WIFI", "is the radio up, and who is holding it down",
     "identical-except-age"),
    # Calibration honesty. `CAL O2` is wired since the 2026-11-30 P6 decision —
    # its two replies are receipts, and a receipt that differs between the web
    # and the handset is the same two-surfaces-one-opinion fault the older
    # entries were written to catch, so they stay byte-compared. `CAL DEPTH`
    # was DELETED from the grammar that same day: it does not parse, and both
    # transports must answer the syntax error with the same words. `GET
    # CALAIR` is the verdict of the one calibration this probe never starts;
    # `GET CALO2` is the verdict of the arm the matrix DOES raise, and its age
    # field is the one number that may differ ~0.4 s apart — the code is not.
    ("CAL DEPTH", "the deleted verb does not parse on either transport", "identical"),
    ("CAL O2", "arm is a receipt, not a verdict", "identical"),
    # The confirm step used to be SAFE to send unconditionally, and the reason it
    # no longer is is a firmware change, not a harness one: the arm used to be
    # refused on every cold board because the air point lived in RAM only, so
    # confirm found nothing armed and could not open the valve. Since 2026-12-04
    # CAL AIR's point is written to flash and re-loaded at boot (the warm-up gate
    # is 30 s, `PREDIVE_WARMUP_MS`, not 120 s), so on a board calibrated in an
    # earlier power-up the arm SUCCEEDS and confirm starts enrichment — which
    # drives the solenoid on a bench with no chamber. `skip-if-armed` reads the
    # arm's own reply and does not send it; the pair then reports NOT EVALUATED
    # rather than pretending the comparison ran. The point of the row when it IS
    # sent stays the lie it exposes: an `OK CAL O2` on one transport and a refusal
    # on the other would be two command surfaces with two opinions about the
    # two-step arm. The gas-opening case is graded on the rig, in BENCH.md, never
    # from here.
    ("CAL O2 CONFIRM", "the receipt is the same words even when the arm was refused",
     "identical", "skip-if-armed"),
    ("GET CALAIR", "the air calibration's real verdict", "identical"),
    ("GET CALO2", "the arm's real verdict (age excepted, code compared)",
     "identical-except-age"),
    ("SET SP2=0.70", "surface write lands", "identical"),
    ("GET SP2", "and reads back", "identical"),
    # The over-long case now agrees on both transports byte for byte, which is
    # itself the result: UART2 used to answer `ERR line too long` AT THE MOMENT
    # the line passed MAX_LINE, reset its buffer and let the REST of that
    # physical line become a second command — and inside its own 2 s rate-limit
    # window it did not reset the buffer at all, so the truncated prefix ran
    # (an over-long `SET SP2=0.33` wrote 0.330, PLAN 16). proto::LineReader drops
    # the whole line, and `fresh-window` starts the check in an unmuted error
    # window so it is about the protocol, not about whatever the last tool in the
    # pipeline sent. The web path always discarded the whole frame.
    ("GET " + "Z" * 200, "overlong line dropped whole", "identical", "fresh-window"),
]


def mark(ok):
    return "PASS" if ok is True else ("SKIP" if ok is None else "FAIL")


EXTERNAL = re.compile(r"""https?://|//cdn|integrity\s*=""")


def surface_id_names():
    """`id -> name`, read out of the firmware's own two tables.

    This used to be a hand-copied trio in this file — `{"7": cal_air, "13":
    pre_dive_pass, "16": pre_dive_fail}` — and it went stale the quiet way: the
    continuity work appended `EVT_CONT_LOST` (18) and `EVT_CONT_RESTORED` (17),
    the board named them correctly, and the probe reported a correctly-labelled
    row as "names unknown ids instead of hiding them" (witnessed on the bench
    2026-11-28, `logs/webprobe_exportlock_20261128_run3.log`). A tool that carries
    its own copy of a vocabulary grades its own copy, and the firmware can change
    underneath it. `docs/HANDSET_PROTOCOL.md` §5 calls the ids append-only, so a
    new number arriving is not an anomaly to report — it is the expected case, and
    it is what the stale table kept failing.
    """
    root = Path(__file__).resolve().parents[1]
    try:
        hdr = (root / "src/log/divelog.h").read_text()
        impl = (root / "src/log/divelog.cpp").read_text()
    except OSError as e:
        return None, f"cannot read the firmware's event tables: {e}"
    nums = dict(re.findall(r"(EVT_[A-Z0-9_]+)\s*=\s*(\d+)", hdr))
    body = impl[impl.find("size_t surfaceName"):]
    pairs = re.findall(r'case\s+(EVT_[A-Z0-9_]+):\s*n\s*=\s*"([^"]+)"', body)
    out = {int(nums[k]): name for k, name in pairs if k in nums}
    if not out:
        return None, ("no `case EVT_*: n = \"...\"` pair in divelog.cpp's surfaceName "
                      "matched an `EVT_* = n` in divelog.h — the tables moved; update "
                      "this reader deliberately, not by restoring a hand-typed list")
    return out, ""


def grade_surface_body(body, names=None):
    """The exported surface log, graded against itself.

    Three things have to hold, and each is a lie the export could tell:
      * the identity row's count equals the rows delivered (a truncated file
        presented as complete);
      * the sequence range actually spans the rows (a header describing a
        different file than the rows);
      * every row's id matches the name in its own row, and an id this build does
        not name renders as `id<n>` rather than being dropped (an appended id
        silently disappearing is how an append-only log stops being one).

    `names` is injectable so --selftest can feed a stale or empty vocabulary and
    see whether the grader notices; the live run reads the firmware's own tables.
    """
    head, rows = None, []
    for line in body.decode(errors="replace").splitlines():
        f = line.split(",")
        if f[0] == "SURFACE" and len(f) > 4:
            head = f
        elif f[0] == "R":
            rows.append(f)
    checks = []
    checks.append(("surface.csv has an identity row before any record", head is not None,
                   body.decode(errors="replace").splitlines()[:1] and
                   body.decode(errors="replace").splitlines()[0] or "empty body"))
    if head is None:
        return checks
    n, lo, hi = int(head[2]), int(head[3]), int(head[4])
    checks.append(("surface.csv identity count matches the rows delivered", n == len(rows),
                   f"SURFACE says {n}, {len(rows)} rows arrived"))
    checks.append(("surface.csv rows all carry the 13 documented columns",
                   all(len(r) == 13 for r in rows),
                   next((str(r) for r in rows if len(r) != 13), "all rows are 13 columns")))
    if names is None:
        names, why = surface_id_names()
        if names is None:
            checks.append(("the probe reads the firmware's own id table", False, why))
            return checks
    if rows:
        checks.append(("surface.csv seq range spans the rows",
                       lo <= int(rows[0][1]) and hi >= int(rows[-1][1]),
                       f"header {lo}..{hi}, rows {rows[0][1]}..{rows[-1][1]}"))
        # id and name must agree, in both directions. The table is the firmware's
        # (surface_id_names), not a copy typed here.
        KNOWN = {str(k): v for k, v in names.items()}
        mismatch = [r for r in rows
                    if KNOWN.get(r[4]) is not None and r[5] != KNOWN[r[4]]]
        checks.append(("surface.csv id and name agree", not mismatch,
                       str(mismatch[0]) if mismatch else "every known id carries its name"))
        unnamed = [r for r in rows if r[4] not in KNOWN and r[5] != f"id{r[4]}"]
        checks.append(("surface.csv names unknown ids instead of hiding them",
                       not unnamed, str(unnamed[0]) if unnamed else "none needed"))
        undated = [r for r in rows if r[2] == "0" and r[3] != "clock-unset"]
        checks.append(("surface.csv says so when a record has no date", not undated,
                       str(undated[0]) if undated else "records without a clock read clock-unset"))
    return checks


def grade_page(page: str):
    """The radio-policy surface checks (2026-11-26). Graded on page TEXT, so
    selftest_page can lie at each one without a board.

    "Can I connect, and if not why" is a surface question, so the answer has
    to be on a surface client. The failure modes are not the same: asking, and
    being able to say. A page that never asks cannot show the state at all.
    """
    checks = []
    ask = re.search(r'"GET WIFI"', page)
    checks.append(("page asks for the radio policy", bool(ask),
                   ask.group(0) if ask else
                   "no GET WIFI anywhere: the page cannot say why its own AP vanished"))
    # Asking is not enough — the countdown and the hold cause have to be turned
    # into words, or the row shows `WIFI,0,3,0,0` to someone who needs "down:
    # depth". Same rule as CALAIR's verdict code.
    reads = re.search(r'WIFI\[[1234]\]', page)
    checks.append(("page reads the radio state and has wording for it", bool(reads),
                   reads.group(0) if reads else
                   "the WIFI line is fetched and never parsed: numbers where a "
                   "diver needs a reason"))
    # The idle countdown must NOT be advertised unconditionally: with any
    # station associated the router rewinds the window every tick, so a page
    # showing "sleeps in 10:00" to a connected reader is showing a timer that
    # can never fire. The gate is `stations == 0`.
    gated = re.search(r'!st\s*&&\s*idle\s*>\s*0', page)
    checks.append(("idle countdown shown only while no station is associated", bool(gated),
                   gated.group(0) if gated else
                   "the countdown is not gated on stations==0: it would promise a "
                   "sleep that any connected client cancels"))
    # And the reason must be a word, not a held_by number — the console prints
    # "radio down (depth)", the page must not print "radio down (3)". Both
    # halves: a word list nobody renders is as mute as a renderer with no words.
    words = re.search(r'HOLD\s*=\s*\[[^\]]*depth', page)
    use = re.search(r'HOLD\[hold\]', page)
    checks.append(("radio hold reason is a word on the page, as on the console",
                   bool(words) and bool(use),
                   (words.group(0)[:48] if words else "") + (" ... HOLD[hold]" if use else ""),
                   ))
    if not (words and use):
        checks[-1] = (checks[-1][0], False,
                      "held_by is rendered as a number (or the word list is never "
                      "used): the bench log and the phone would describe the same "
                      "state differently")

    # ---- dive verdict rows on the page (2026-11-26) ------------------------
    # The dive file always carried E, verdict rows and the download always
    # showed them; the page's dive view charted `S,` rows and dropped every
    # verdict — a surface reader could not see that the proof failed or that
    # someone lifted the clamp. The dive parse's row shape (E,t,id,val — no
    # name column) differs from the live stream's handler, so these greps are
    # dive-specific: the live `f[0]==="E"` branch alone proves nothing here.
    parses = re.search(r'f\[0\]==="E"&&f\.length===4', page)
    checks.append(("dive view reads the file's verdict rows", bool(parses),
                   parses.group(0) if parses else
                   "the dive CSV's E, rows are parsed away: the chart shows where "
                   "the diver went and nothing about what the machine decided"))
    words2 = re.search(r'eventName\(id,val\)\+"</div>"', page)
    checks.append(("dive verdicts use the same words as the live events", bool(words2),
                   words2.group(0) if words2 else
                   "dive rows render raw ids: one event, two vocabularies, and the "
                   "divergent one is the history the diver reads back"))
    none_case = re.search(r'no verdict rows in this dive', page)
    checks.append(("a verdict-free dive says so out loud", bool(none_case),
                   none_case.group(0) if none_case else
                   "zero rows renders as nothing: silence where a reader needs "
                   "'the file held no verdicts', not an absence to be guessed"))

    # ---- S, column indices (2026-11-27) -------------------------------------
    # The dive parse once read sp:f[8] al:f[9] — one column right of the v1
    # grammar (divelog.cpp snapshotCsvLine: f[7] SETPOINT, f[8] ALARMS, f[9]
    # CNS): the alarm word as a setpoint, CNS as an alarm. Nothing consumed
    # those fields, which is exactly why the slip survived; the day someone
    # draws alarms on the chart, they would draw CNS percent. Pinned here so
    # a drifting index reddens a check instead of a chart.
    cols = re.search(r'sp:\+f\[7\],al:\+f\[8\]', page)
    checks.append(("dive view reads S, setpoint/alarm at the v1 column indices",
                   bool(cols), cols.group(0) if cols else
                   "the S, parse's setpoint/alarm indices do not match the v1 "
                   "grammar (sp=f[7], alarms=f[8]): an alarm word drawn as a "
                   "setpoint, or CNS drawn as an alarm"))

    # ---- the calibration controls (2026-11-30: `CAL O2` is wired) ------------
    # A button is a promise. The page may not offer a command the controller
    # does not parse: `CAL DEPTH` was deleted from the grammar on 2026-11-30,
    # so a button for it would be a control that answers a syntax error on a
    # machine that dives. `CAL O2`'s buttons are legitimate now — the
    # sequencer runs — but only alongside the control that READS the verdict:
    # both replies are receipts, so a page with arm/confirm and no GET CALO2
    # promises a calibration it cannot report. The same rule CALAIR already
    # lives by.
    ghost = [c for c in ('data-c="CAL DEPTH"',) if c in page]
    checks.append(("page offers no button for a command the controller does not parse",
                   not ghost,
                   f"still offered: {ghost} — the firmware answers `ERR unknown CAL target`"))
    arm = re.search(r'data-c="CAL O2"', page)
    conf = re.search(r'data-c="CAL O2 CONFIRM"', page)
    checks.append(("page can arm and confirm the span calibration",
                   bool(arm) and bool(conf),
                   "no CAL O2 / CAL O2 CONFIRM button: the wired sequencer has no control"))
    calo2 = re.search(r'"GET CALO2"', page)
    checks.append(("page can read the span calibration's verdict", bool(calo2),
                   calo2.group(0) if calo2 else
                   "no GET CALO2: the page can arm and start the span calibration "
                   "and then says nothing about how it ended"))
    renders2 = re.search(r'CALO2\[1\]', page)
    checks.append(("page reads the span verdict code and has wording for it", bool(renders2),
                   renders2.group(0) if renders2 else
                   "the CALO2 status field is never read: the page would show a "
                   "number, or nothing, where a diver needs words"))
    return checks


def selftest_page():
    """Each case below is the repo's OWN page with one lie applied. A case
    that does not redden exactly its check means that check is decoration.
    """
    gen = Path(__file__).resolve().parent.parent / "data" / "index.html"
    page = gen.read_text(encoding="utf-8")
    honest = [(n, ok, d) for n, ok, d in grade_page(page)]
    cases = []
    for n, ok, d in honest:
        cases.append((f"honest page: {n}", ok, d))
    LIES = [
        ("page never asks for the radio policy (GET WIFI poll deleted)",
         'send("GET WIFI")', 'send("GET T")', "page asks for the radio policy"),
        ("radio row renders the raw numbers, no fields read",
         'var on=+WIFI[1],hold=+WIFI[2],idle=+WIFI[3],st=+WIFI[4];',
         'var on=0,hold=0,idle=0,st=0;', "page reads the radio state and has wording for it"),
        ("countdown promised to a connected reader (stations gate removed)",
         'if(!st&&idle>0)', 'if(idle>0)',
         "idle countdown shown only while no station is associated"),
        ("hold reason rendered as a number (words deleted)",
         '"down &#183; "+(HOLD[hold]||"reason "+hold)', '"down "+hold',
         "radio hold reason is a word on the page, as on the console"),
        ("dive view drops the verdict rows (parse deleted)",
         'if(f[0]==="E"&&f.length===4) evts.push(f);', '',
         "dive view reads the file's verdict rows"),
        ("dive verdicts rendered as raw ids (words deleted)",
         'eventName(id,val)+"</div>"', '(id+" "+f[3])+"</div>"',
         "dive verdicts use the same words as the live events"),
        ("verdict-free dive renders silence instead of the fact",
         '"no verdict rows in this dive"', '""',
         "a verdict-free dive says so out loud"),
        ("dive sp/al read one column right — the historical slip restored",
         'sp:+f[7],al:+f[8]', 'sp:+f[8],al:+f[9]',
         "dive view reads S, setpoint/alarm at the v1 column indices"),
        # CAL O2, wired 2026-11-30: the three checks the wiring added are only
        # real if they redden when the wiring is taken back out.
        ("span calibration loses its verdict read (GET CALO2 deleted)",
         '<button class="act" data-c="GET CALO2">CAL O2 status</button>',
         '<button class="act" data-c="GET CALAIR">CAL AIR status</button>',
         "page can read the span calibration's verdict"),
        ("span calibration loses its controls (arm button deleted)",
         '<button class="act" data-c="CAL O2">CAL O2 (arm)</button>', '',
         "page can arm and confirm the span calibration"),
        ("span calibration verdict read as a raw number (words deleted)",
         'var c2=+CALO2[1];', 'var c2=0;',
         "page reads the span verdict code and has wording for it"),
        ("the deleted CAL DEPTH verb comes back as a button",
         '<button class="act" data-c="CAL AIR">CAL AIR</button>',
         '<button class="act" data-c="CAL AIR">CAL AIR</button><button class="act" data-c="CAL DEPTH">CAL DEPTH</button>',
         "page offers no button for a command the controller does not parse"),
    ]
    for label, needle, lie, expect_red in LIES:
        if needle not in page:
            cases.append((label, False, f"mutation not applicable: {needle!r} not in page"))
            continue
        reds = [(n, ok) for n, ok, _ in grade_page(page.replace(needle, lie, 1)) if not ok]
        want = {expect_red}
        got = {n for n, _ in reds}
        cases.append((label, got == want, f"red: {sorted(got)} — wanted exactly {sorted(want)}"))
    return cases


def http_probe(host, out):
    """Status line for each URL that matters. Returns the list of (url, ok, detail)."""
    import urllib.error
    import urllib.request

    checks = []
    got = {}
    for path, want in (("/", "200"), ("/favicon.ico", "204"),
                       ("/no-such-path", "302 -> /"), ("/dive/99.csv", "302 -> /"),
                       ("/surface.csv", "200 + identity row"),
                       ("/app.js", "404 (no such asset any more)")):
        _ = want
        req = urllib.request.Request(f"http://{host}{path}")
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        try:
            r = opener.open(req, timeout=8)
            code, body = r.getcode(), r.read()
            loc = r.headers.get("Location", "")
        except urllib.error.HTTPError as e:
            code, body, loc = e.code, e.read(), e.headers.get("Location", "")
        except Exception as e:                        # noqa: BLE001
            checks.append((path, False, f"{type(e).__name__}: {e}"))
            continue
        got[path] = body
        if path == "/":
            # What this is really asserting: a real HTML document, not an error
            # page, not an empty body. The window used to be 200 bytes, which a
            # harmless comment at the top of the page broke — so it asserted the
            # page's first two hundred bytes, not that the page is a page.
            head = body[:4096].lower()
            ok = code == 200 and body.lstrip().lower().startswith(b"<!doctype html") \
                and b"<html" in head
            detail = f"{code}, {len(body)} bytes, html"
        elif path == "/surface.csv":
            # The surface log's ONLY export path: calibration and pre-dive records,
            # which no dive file can hold and no handset command can read. The
            # first line must be the identity row — a file that starts with a data
            # row has no count and no sequence range, and a reader cannot tell a
            # shed history from a complete one.
            first = body.split(b"\n", 1)[0].decode(errors="replace")
            ok = code == 200 and first.startswith("SURFACE,")
            detail = f"{code}, {len(body)} bytes, first line {first!r}"
        elif path == "/app.js":
            ok = code == 404
            detail = f"{code} - correct: the page is one self-contained file"
        elif path == "/favicon.ico":
            ok = code == 204
            detail = f"{code} (deliberate: no icon, no 404 noise)"
        else:
            ok = code == 302 and loc == "/"
            detail = f"{code} Location: {loc or '(none)'}"
        checks.append((path, ok, detail))
        out.append(f"  GET {path:<14} {detail}")

    # ---- the surface log's own honesty --------------------------------------
    surf = got.get("/surface.csv")
    if surf is None:
        checks.append(("surface.csv body was fetched", False, "no response captured"))
    else:
        checks.extend(grade_surface_body(surf))

    served = got.get("/", b"")
    page = served.decode(errors="replace")

    # Byte-exact against the repo. `want` for this path is the generated
    # data/index.html, which sync_webdata.py derives from web_page.h: three
    # artifacts that must agree, and a stale LittleFS is the failure mode.
    gen = Path(__file__).resolve().parent.parent / "data" / "index.html"
    if gen.exists():
        same = served == gen.read_bytes()
        def dig(b):
            return hashlib.md5(b).hexdigest()[:10]
        checks.append(("served page is byte-identical to data/index.html", same,
                       f"served {len(served)} B md5 {dig(served)} vs repo "
                       f"{gen.stat().st_size} B md5 {dig(gen.read_bytes())}"
                       if not same else f"{len(served)} bytes, matches {gen}"))
    else:
        checks.append(("data/index.html exists to compare against", False,
                       "run tools/sync_webdata.py first"))

    # A self-contained page must ask for nothing it cannot serve. Every href/src
    # in it has to be a fragment, the favicon, or a route this server has.
    refs = sorted(set(re.findall(r'(?:href|src)="([^"]+)"', page)))
    dead = [r for r in refs if not r.startswith(("#", "/", "mailto:"))]
    checks.append(("page is self-contained (no cross-site references)", not dead,
                   f"references: {refs}"))
    ext = [l.strip()[:90] for l in page.splitlines() if EXTERNAL.search(l)]
    checks.append(("page references nothing external", not ext,
                   ext[0] if ext else "the AP has no uplink: a CDN link is a dead page"))
    # The page must POST the clock, not merely display one: the controller has
    # no RTC and the AP has no uplink, so the dive log only carries dates if the
    # surface client supplies wall time. A page that shows the clock but never
    # sets it leaves dive dates to whether someone remembers to type a command.
    posts = re.search(r'send\("TIME SET\s*"', page)
    checks.append(("page posts the phone clock on open (TIME SET)", bool(posts),
                   posts.group(0) if posts else
                   "no TIME SET in the served page: dives will carry no date "
                   "unless someone sets the clock by hand"))
    reads = re.search(r'"GET TIME"', page)
    checks.append(("page shows the controller's clock state", bool(reads),
                   reads.group(0) if reads else "no GET TIME: the page cannot "
                                                "say whether the clock landed"))
    # A button is a promise: the page may not offer a command the controller
    # does not parse, and the span calibration's three controls — arm, confirm,
    # and the `GET CALO2` verdict read — are graded in grade_page, where the
    # mutations can redden them without a board.
    # ...and it must be able to ask for the verdict of the calibration it can
    # start without gas: `CAL AIR`'s reply is only a receipt, so the page has
    # to read CALAIR.
    calair = re.search(r'"GET CALAIR"', page)
    checks.append(("page can read the air calibration's verdict", bool(calair),
                   calair.group(0) if calair else
                   "no GET CALAIR: the page can start the calibration and then says "
                   "nothing about how it ended"))
    renders = re.search(r'CALAIR\[1\]', page)
    checks.append(("page reads the verdict code and has wording for it", bool(renders),
                   renders.group(0) if renders else
                   "the CALAIR status field is never read: the page would show a "
                   "number, or nothing, where a diver needs words"))

    # The radio-policy page checks live in grade_page (host-gradable:
    # selftest_page lies at each one in turn against the repo's own page).
    checks.extend(grade_page(page))

    # The surface log is web-only by decision, so the page is the only way to read
    # it: a controller that records verdicts nobody can retrieve has not recorded
    # them. And the page must say what a verdict MEANS, not print a code.
    surf_ref = re.search(r'"/?surface\.csv"', page) or re.search(r'surface\.csv', page)
    checks.append(("page can read the surface log", bool(surf_ref),
                   surf_ref.group(0) if surf_ref else
                   "no /surface.csv in the page: the calibration and pre-dive records "
                   "would be unreadable by anyone but a serial console"))
    # Both patterns are taken from the surface renderer's own wording, chosen so
    # they cannot be satisfied by the rest of the page: "pre-dive checks" alone is
    # in the CHECK button's label, and "no calibration since power-up" is on the
    # checklist view already, so either one on its own would pass on a page with no
    # surface log at all (checked against the previous page, where they did).
    words = [w for w in ("shed by capacity", "pre_dive_fail") if re.search(w, page)]
    checks.append(("page renders surface records as words, not bare codes",
                   len(words) == 2,
                   ", ".join(words) if len(words) == 2 else
                   f"missing wording for a capacity-shed log or a failed step: {words or 'none'}"))

    linked = sorted(set(re.findall(r'(?:href|src)="([^"]+)"', page)))
    out.append(f"  page links: {linked}")
    return checks, page, got


def dns_probe(ap_ip):
    """The captive portal only works if any name at all answers with the AP."""
    try:
        r = subprocess.run(["dig", "+noedns", "+short", f"@{ap_ip}",
                            "captive-portal-probe.example", "A"],
                           capture_output=True, text=True, timeout=10)
        answers = r.stdout.split()
    except Exception as e:                            # noqa: BLE001
        return [("captive DNS answers", False, f"{type(e).__name__}: {e}")]
    ok = answers == [ap_ip]
    return [(f"any name resolves to {ap_ip}", ok, f"answers: {answers or 'none'}")]


# --------------------------------------------------------------- websocket ----
class Ws:
    """The smallest client that is honest about the handshake.

    Written rather than installed: the bench has no websocket library and the
    point of this tool is to verify the server's contract, so a dependency would
    also be verifying itself.
    """

    def __init__(self, host, port=80, path="/ws", timeout=8.0):
        self.s = socket.create_connection((host, port), timeout=timeout)
        self.s.settimeout(timeout)
        self.buf = b""
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(
            f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n".encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(4096)
            if not chunk:
                raise RuntimeError("handshake: connection closed")
            head += chunk
        status, _, rest = head.partition(b"\r\n\r\n")
        self.buf = rest
        lines = status.decode(errors="replace").split("\r\n")
        self.upgrade = lines[0]
        self.accept = ""
        for l in lines[1:]:
            if l.lower().startswith("sec-websocket-accept:"):
                self.accept = l.split(":", 1)[1].strip()
        self.want_accept = base64.b64encode(
            hashlib.sha1((key + WS_GUID).encode()).digest()).decode()

    def handshake_ok(self):
        return "101" in self.upgrade and self.accept == self.want_accept

    def send(self, text):
        payload = text.encode()
        mask = os.urandom(4)
        n = len(payload)
        if n < 126:
            hdr = struct.pack("!BB", 0x81, 0x80 | n)
        elif n < 65536:
            hdr = struct.pack("!BBH", 0x81, 0x80 | 126, n)
        else:
            hdr = struct.pack("!BBQ", 0x81, 0x80 | 127, n)
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _need(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(4096)
            if not chunk:
                raise ConnectionError("socket closed")
            self.buf += chunk

    def frame(self):
        self._need(2)
        b0, b1 = self.buf[0], self.buf[1]
        ln = b1 & 0x7F
        off = 2
        if ln == 126:
            self._need(4); ln = struct.unpack("!H", self.buf[2:4])[0]; off = 4
        elif ln == 127:
            self._need(10); ln = struct.unpack("!Q", self.buf[2:10])[0]; off = 10
        self._need(off + ln)
        payload, self.buf = self.buf[off:off + ln], self.buf[off + ln:]
        return b0 & 0x0F, payload

    def lines_until_marker(self, want_lines=None, limit=6.0):
        """Read protocol lines until the `#<n>` answer marker.

        Returns (answer_lines, marker_line, unsolicited). The controller streams
        T,/D,/E, lines unprompted on the same socket, so they are separated from
        the answer rather than counted into it.
        """
        end = time.time() + limit
        answer, marker, unsolicited, control = [], None, [], []
        while time.time() < end and marker is None:
            try:
                op, payload = self.frame()
            except (ConnectionError, socket.timeout):
                break
            if op == 9:                        # ping: answer it, keep reading
                self.s.sendall(b"\x8a\x00")
                continue
            if op == 8:
                break
            for l in payload.decode(errors="replace").split("\n"):
                l = l.strip("\r")
                if not l:
                    continue
                if MARKER_RE.fullmatch(l):
                    marker = l
                elif l.startswith("#"):
                    control.append(l)      # e.g. the "#boot <uptimeMs> <freeHeap>" hello
                elif re.match(r"^[TDE],", l):
                    unsolicited.append(l)
                else:
                    answer.append(l)
        return answer, marker, unsolicited, control

    def close(self):
        try:
            self.s.close()
        except Exception:                       # noqa: BLE001
            pass


def ws_probe(host):
    checks = []
    try:
        ws = Ws(host)
    except Exception as e:                                    # noqa: BLE001
        return [("websocket connect", False, f"{type(e).__name__}: {e}")]

    accept_ok = ws.accept == ws.want_accept
    checks.append(("handshake is RFC 6455 correct", ws.handshake_ok(),
                   f"{ws.upgrade.splitlines()[0]}, Sec-WebSocket-Accept "
                   f"{'matches' if accept_ok else 'WRONG'}"))

    _a, _m, _u, hello = ws.lines_until_marker(limit=3.0)
    boots = [l for l in hello if l.startswith("#boot")]
    checks.append(("server sends the #boot hello on connect", bool(boots),
                   boots[0] if boots else f"control lines: {hello}"))

    for cmd, why, mode, *opt in MATRIX:
        if "skip-if-armed" in opt:
            # Same guard as compare_transports, asked over this transport instead.
            # The receipt cannot answer it (see the note there), so ask the arm's
            # verdict: a live arm means confirm would drive the valve on a bench
            # with no chamber.
            ws.send("GET CALO2")
            verdict, _mk, _u, _c = ws.lines_until_marker()
            if any(l.split(",")[:2] == ["CALO2", "1"] for l in verdict):
                checks.append((f"{cmd!r} was not sent — the arm is live ({why})", True,
                               f"the arm's verdict is {verdict[:1]} — confirm would start "
                               f"enrichment on an open loop"))
                continue
        ws.send(cmd)
        answer, marker, unsol, _ctl = ws.lines_until_marker()
        # The marker is how the browser knows the answer is finished. A count
        # that disagrees with the answer means the page renders half a table.
        m = re.match(r"^#(\d+)( dropped)?$", marker or "")
        ok = bool(m) and answer and int(m.group(1)) == len(answer)
        checks.append((f"{cmd!r} answers with a matching line marker ({why})", ok,
                       f"{len(answer)} answer lines, marker {marker!r}, "
                       f"{len(unsol)} streamed lines ignored"))
        if "fresh-window" in opt:
            # `dropped` is how the server says "the command you sent arrived
            # truncated" (web_server.cpp:144). Without it the page cannot tell a
            # truncated command from a command that was understood and answered
            # with one line, and shows nothing useful.
            checks.append(("the overlong answer is marked `dropped`",
                           bool(m) and m.group(2) is not None,
                           f"marker {marker!r}, answer {answer}"))
    ws.close()
    return checks


# How long each transport gets to show an ANSWER BOUNDARY, i.e. proof that the
# reply is finished. 6 s is not a guess at how long the board takes: the reply
# batching in src/comms/web_server.cpp:79-86 exists because a SCHEMA burst once
# stalled AsyncTCP's output for >13 s on this bench. A window that closes with
# no boundary is the link being slow, and is reported as that, never as the two
# transports disagreeing.
WEB_WINDOW_S = 6.0
UART_WINDOW_S = 3.0


def web_answer_window(host, cmd, limit=WEB_WINDOW_S):
    """One command, one FRESH WebSocket: (answer_lines, marker, connect note).

    The fresh connection is the point, and it is a fix, not a style choice
    (docs/REVIEW.md §1 P11). The board addresses every reply to a client id
    (`runCommand` → `g_ws->text(id, ...)`), so on one long-lived connection a
    reply that lands after its window has closed is read by the NEXT command —
    self-consistently, with a marker counting the lines it carried — and a
    single lost answer turns into every later pair. Closing the socket with the
    window throws that reply away, which is where a late reply belongs.
    """
    try:
        ws = Ws(host)
    except Exception as e:                                      # noqa: BLE001
        return [], None, f"handshake failed: {type(e).__name__}: {e}"
    try:
        if not ws.handshake_ok():
            return [], None, f"handshake was not 101: {ws.upgrade.splitlines()[0]}"
        ws.send(cmd)
        lines, marker, _unsol, _ctl = ws.lines_until_marker(limit=limit)
        return lines, marker, ""
    except Exception as e:                                      # noqa: BLE001
        return [], None, f"window read failed: {type(e).__name__}: {e}"
    finally:
        ws.close()


def uart_reply_window(ser, cmd, wait=UART_WINDOW_S):
    """One command on an open UART2 handle: (answer_lines, boundary_or_not).

    UART2 has no `#<n>` marker, so the ONLY boundary on this transport is the
    2 Hz stream resuming after the reply. Returning which of the two happened is
    what decides whether silence is evidence:
      "complete"     the T,/D,/E, stream resumed — the answer is finished
      "no boundary"  the wait expired with the answer still owed
    The old version stopped at the first 0.5 s of silence on the wire, which cut
    a multi-line answer short and then compared the truncated half — one gap in
    a busy 2.4 GHz link looked like the two transports disagreeing. It now reads
    the whole window unless it sees the boundary.
    """
    ser.write((cmd + "\r\n").encode())
    ser.flush()
    got, end = [], time.time() + wait
    while time.time() < end:
        raw = ser.readline().decode(errors="replace").strip()
        if not raw:
            continue                    # a gap on the wire is not the end of an answer
        if re.match(r"^[TDE],", raw):
            if got:
                return got, "complete"  # answer finished, the stream resumed
        else:
            got.append(raw)
    return got, "no boundary"


def suspect_shift(web, answered):
    """Diagnostic only: does this web answer belong to a DIFFERENT command?

    A boundary that is present and self-consistent cannot be proved wrong from
    one pair — that is exactly why the 2026-11-28 shift survived: `GET FAULT`
    arrived with `GET *`'s 36 lines and a marker counting 36. So this does not
    change any verdict. It only says out loud, on a pair that DID disagree, that
    the web side quoted another command's reply verbatim — which means the
    phase's per-command independence broke somewhere, and the red is about the
    tool, not about the firmware.
    """
    if not web:
        return None
    for other_cmd, other_uart in answered.items():
        if other_uart and scrub_timing(web) == scrub_timing(other_uart):
            return other_cmd
    return None


def grade_transport_pair(web, marker, note, uart, uart_end, mode,
                         web_s=WEB_WINDOW_S, uart_s=UART_WINDOW_S):
    """Pure three-state grade of one command seen on both transports.

    Returns (state, detail): True the pair agrees, None it could NOT be
    compared, False the two transports disagree. The middle state is what was
    missing on 2026-11-28: one web answer window was lost part-way through the
    phase and 13 of the 15 pairs after it were reported as firmware
    disagreements, on a board whose answers were all present and correct
    (logs/webprobe_exportlock_20261128_run3.log, _run4.log).
    """
    if note:
        return None, f"not compared: the web side never connected ({note})"
    # Not MARKER_RE: that one only recognises a marker, and its one group is the
    # ` dropped` suffix. The count has to be captured, or the line below compares
    # a line count against None.
    m = MARKER_COUNT.fullmatch(marker or "")
    if m is None:
        return None, (f"not compared: the web window lost its answer boundary — "
                      f"{len(web)} line(s) and no `#<n>` marker within "
                      f"{web_s:g} s, uart answered {uart[:1] or 'nothing'}. "
                      f"A missing boundary is the link, not a disagreement")
    if int(m.group(1)) != len(web):
        return False, (f"the web answer boundary lies: marker {marker!r} counts "
                       f"{m.group(1)} lines, {len(web)} arrived inside the window — "
                       f"the page renders half a table on this, and the pair is "
                       f"not comparable")
    if uart_end != "complete":
        return None, (f"not compared: the uart window lost its answer boundary — "
                      f"{'no reply line' if not uart else f'{len(uart)} line(s)'} "
                      f"and the T,/D,/E, stream never resumed within "
                      f"{uart_s:g} s, web answered {web[:1] or 'nothing'}")
    if mode == "identical":
        return (web == uart and bool(web)), (
            f"web {web[:2]} | uart {uart[:2]} | marker {marker}")
    if mode == "identical-except-age":
        got = [l for l in web if l.startswith(("DS,", "WIFI,", "CALO2,"))]
        same = scrub_timing(web) == scrub_timing(uart) and bool(got)
        return same, (f"web {web[:2]} | uart {uart[:2]} | marker {marker} — "
                      f"age field excepted (the sends are ~0.4 s apart)")
    if mode == "identical-except-memory":
        # Both sides must actually answer a HEAP line of the published shape; the
        # fields inside it are then excepted (scrub_heap states why each one moves).
        wshape = [heap_shape(l) for l in web if l.startswith("HEAP,")]
        ushape = [heap_shape(l) for l in uart if l.startswith("HEAP,")]
        well = len(wshape) == 1 and wshape[0] is not None
        uell = len(ushape) == 1 and ushape[0] is not None
        if not (well and uell):
            return False, (f"web {web[:2]} | uart {uart[:2]} | marker {marker} — "
                           "HEAP is not answered with one line of five decimal "
                           "fields on both transports: a shape difference is a "
                           "protocol difference, not a timing one")
        return True, (f"web {web[:2]} | uart {uart[:2]} | marker {marker} — the five "
                      "memory fields excepted (samples of an allocating machine; the "
                      "refusal count moves if any client is refused in between, and "
                      "so does the §1 P15 abort count if any stream is cut); the "
                      "shape is compared")
    return False, f"unknown comparison mode {mode!r} in the check table"


def coverage_check(n, windows, lost, retries, skipped=()):
    """The phase's own claim: how much of the table was actually compared.

    Three-state on purpose. A lost answer window on this bench is the 2.4 GHz
    link, not a firmware claim, so it must not be red — but neither may the phase
    say it proved the command path when it skipped pairs, and the detail has to
    name them. Before this, one lost window produced a red on every later pair
    and the summary said nothing about the pairs nobody compared.

    `skipped` is the third way a row does not get compared: the phase chose not to
    send it (see `skip-if-armed` in the table — since 2026-12-04 an air point can
    come off flash, so an arm that used to be guaranteed-refused on a cold board
    now succeeds, and the CONFIRM behind it would open the valve on a bench with
    no chamber). That is NOT EVALUATED for the same reason a lost window is: the
    pair was never asked, so it cannot be claimed.
    """
    names = ", ".join(f"{c!r} (deliberately not sent)" for c in skipped)
    if not lost and not skipped:
        return ("every command in the table was compared on both transports", True,
                f"{n} of {n} pairs had an answer boundary on both transports, "
                f"over {windows} separate web windows")
    if not lost:
        return ("every command in the table was compared on both transports", None,
                f"{n - len(skipped)} of {n} pairs compared; {len(skipped)} not asked: "
                f"{names}. Those pairs are NOT EVALUATED — a row the phase chose not "
                f"to send proves nothing about it. {windows} web windows.")
    return ("every command in the table was compared on both transports", None,
            f"answer boundary lost on {len(lost)} of {n} pairs: " + ", ".join(lost)
            + (f"; {len(skipped)} not asked: {names}" if skipped else "")
            + f" (each asked {retries + 1}×, {windows} web windows total). Those "
            f"pairs are NOT EVALUATED; {n - len(lost) - len(skipped)} were compared. The "
            f"shared-socket version turned one lost answer into a red on every "
            f"later pair instead (docs/REVIEW.md §1 P11).")


def compare_transports(host, port, cmds, checks, settle=1.5, retries=1,
                       pause=0.35, fresh_wait=2.1, flush_wait=0.6,
                       web_s=WEB_WINDOW_S, uart_s=UART_WINDOW_S,
                       web_at=web_answer_window, uart_at=uart_reply_window,
                       open_port=open_quiet):
    """Each command twice, back to back: once over the WebSocket, once on UART2.

    This is the project's central claim - one command path, two transports - and
    it is only worth proving if both reads see the same machine, which is why
    they interleave rather than run as two separate passes. Each command asks on
    its OWN web window (see web_answer_window), so an answer lost in flight
    cannot move into the next command's window; a pair whose window lost its
    boundary is retried once and then reported NOT EVALUATED.

    The bench timings are parameters, not literals, so --selftest can drive the
    whole phase against a scripted board without waiting out a minute of sleeps.
    """
    ser = open_port(port)
    time.sleep(settle)
    ser.reset_input_buffer()
    # reset_input_buffer() only clears OUR side. Un-terminated bytes held in the
    # controller's line buffer are parsed together with the next command: `XY`
    # then `AUTO\r\n` is answered `ERR unknown command` because it sees `XYAUTO`
    # (verified on the bench 2026-11-23). Opening this port resets the bridge
    # ESP32 on this bench, and its boot banner lands in the controller's RX, so
    # flush the controller's buffer - and report what the flush drew, because a
    # bare newline answered `ERR unknown command` is proof bytes were pending.
    ser.write(b"\r\n")
    ser.flush()
    drew, end = [], time.time() + 0.6
    while time.time() < end:
        l = ser.readline().decode(errors="replace").strip()
        if l and not re.match(r"^[TDE],", l):
            drew.append(l)
    if drew:
        print(f"  note: stray bytes were pending in the controller's line "
              f"buffer - a bare newline drew {drew}")
    try:
        lost, answered, windows, skipped = [], {}, 0, []
        for i, (cmd, why, mode, *opt) in enumerate(cmds, start=1):
            web, marker, note, uart, uart_end = [], None, "", [], "no boundary"
            if "skip-if-armed" in opt:
                # The receipt `OK CAL O2 ARMED` cannot answer this: cmd_router
                # replies it when the arm REQUEST is accepted, and the refusal
                # happens a core later (main.cpp logs it, `CALO2,4` reports it).
                # So ask the arm's real verdict — one extra read-only send on the
                # handset side, not a matrix pair — and skip confirm if code 1
                # (ARMED) is live. Code 4 (no air point) is what a board with
                # nothing usable, on flash or this power-up, answers.
                probe, _pend = uart_at(ser, "GET CALO2", uart_s)
                if any(l.split(",")[:2] == ["CALO2", "1"] for l in probe):
                    skipped.append(cmd)
                    checks.append((f"{cmd!r} was not sent — the arm is live ({why})",
                                   True,
                                   f"the arm's verdict is {probe[:1]} — confirm would start "
                                   f"enrichment and drive the valve on a bench with no "
                                   f"chamber. This pair is NOT EVALUATED this run: the "
                                   f"refusal half is only reachable on a board with no "
                                   f"usable air point (none this power-up and none on flash)"))
                    print(f"  [SKIP] {cmd[:40]!r} — the arm is live (CALO2,1), so confirm "
                          f"would drive the valve here")
                    continue
            for attempt in range(retries + 1):
                if "fresh-window" in opt:
                    # UART2's `ERR line too long` is rate limited to one per 2 s, so
                    # a stale window would answer this command with silence and the
                    # comparison would be about timing, not framing.
                    time.sleep(fresh_wait)
                web, marker, note = web_at(host, cmd, web_s)
                windows += 1
                uart, uart_end = uart_at(ser, cmd, uart_s)
                state, detail = grade_transport_pair(web, marker, note,
                                                     uart, uart_end, mode,
                                                     web_s, uart_s)
                if state is not None or attempt == retries:
                    break
                if "no-retry" in opt:
                    break
                # Retrying is safe for this table: everything in it is a read or a
                # refusal, and the one write (`SET SP2=0.70`) writes the same value
                # the next line reads back. A future command that must not be sent
                # twice carries `no-retry` in its options.
                print(f"  note: {cmd[:40]!r} lost its answer boundary — asking "
                      f"again on a fresh window")
            if state is False:
                other = suspect_shift(web, answered)
                if other:
                    detail += (f" — and the web side quoted {other!r}'s reply "
                               f"verbatim, which is what a shifted window looks "
                               f"like: the phase's per-command independence broke")
            answered[cmd] = uart
            checks.append((f"{cmd!r} agrees on both transports ({why})", state, detail))
            tag = "PASS" if state is True else ("NOT EVAL" if state is None else "FAIL")
            print(f"  [{tag}] {cmd[:40]!r}")
            if state is None:
                lost.append(f"#{i} {cmd[:24]!r}")
                print(f"      {detail}")
            elif state is False:
                print(f"      web : {web}")
                print(f"      uart: {uart}")
            time.sleep(pause)         # let the 2 Hz stream settle between commands
        cov = coverage_check(len(cmds), windows, lost, retries, skipped)
        checks.append(cov)
        print(f"  [{mark(cov[1])}] {cov[0]}: {cov[2]}")
    finally:
        ser.close()


def scrub_timing(lines):
    """Blank the ONE timing field of each age-counted answer, keep every other byte.

    `identical-except-age` has to name its exception exactly, or the exception
    becomes a loophole: if the scrubber blanked a whole line, a web bridge with
    a different opinion about the radio would sail through. DS idx 4 is the age
    of the last good sensor read; WIFI idx 3 is the idle countdown and idx 4
    the station count — both can move between two sends 0.4 s apart (a phone
    does not schedule its joins around the probe). CALO2 idx 2 (added with the
    wired arm, 2026-11-30) is the same kind of number: seconds since the last
    verdict, sampled between the two sends. Its CODE (idx 1) is never excepted.
    isdigit() is a check, not a convenience: an answer whose timing field is
    not a number is not that
    answer, and gets compared byte for byte like everything else.
    """
    out = []
    for l in lines:
        f = l.split(",")
        if len(f) >= 6 and f[0] == "DS" and f[4].isdigit():
            f[4] = "<age>"
        if len(f) >= 4 and f[0] == "WIFI" and f[3].isdigit():
            f[3] = "<left>"
        if len(f) >= 5 and f[0] == "WIFI" and f[4].isdigit():
            f[4] = "<stations>"
        if len(f) >= 3 and f[0] == "CALO2" and f[2].isdigit():
            f[2] = "<age>"
        out.append(",".join(f))
    return out


# What a refused export looks like in this tool's own check details. It is a
# matcher over the tool's words rather than a counter threaded through the code
# because the refusals arrive in three different phases (the page probe's
# /surface.csv fetch, the dive-row leg, the export-lock window) and a counter in
# each one is three places to forget. The selftest pins the matcher against the
# real captured strings, and a 503 that does NOT match it is reported as
# unevaluated rather than counted as zero.
# §1 P15 (2026-11-29) split this one matcher into two vocabularies that share a
# status line and nothing else. `no memory for export` is heapwatch's: the
# chunked-response object itself failed to allocate (since P15 the routes stream
# and no download asks for kExportBlock), and it is the only export refusal the
# firmware's counter counts. `export already streaming` is the stream-slot cap:
# four static slots, a third/third diver request refused, DELIBERATELY not
# counted in expref= — the board is not out of memory, it is out of slots, and
# merging the two would make expref= mean "some download failed" again, which is
# the vagueness §1 P12's counter exists to avoid.
EXPORT_MEM_REFUSAL_RE = re.compile(r"no memory for export")
EXPORT_SLOT_REFUSAL_RE = re.compile(r"export already streaming")
EXPORT_REFUSAL_RE = re.compile(
    r"no memory for export|export already streaming|surface log will not read"
    r"|HTTP Error 503|503, ")
# The route, pulled out of the same detail. Written as two named shapes rather
# than a general path match because the two refused routes have different shapes
# (`/surface.csv`, `/dive/2.csv`) and the details quote them inconsistently — the
# identity-row text says `surface.csv` with no slash — and a general matcher
# would either merge them or count the same refusal twice under two names.
EXPORT_ROUTE_RE = re.compile(r"(/?dive/\d+\.csv|/?surface\.csv)")


def refusals_in(checks):
    """Which export ROUTES this run saw refused, split by WHY, plus any 503 the
    matcher missed.

    Distinct routes, not check lines: one refused `/surface.csv` reddens two
    checks (the fetch and the identity row), and counting both would compare a
    doubled tally against the firmware's counter.

    Returns (mem_routes, slot_routes, unmatched): the memory refusals pair with
    heapwatch's counter; the slot-cap refusals deliberately have no counter to
    pair with, and grading them against expref= would redden an honest refusal.
    """
    mem, slot, unmatched = set(), set(), []
    for name, ok_, d in checks:
        if ok_ is not False:
            continue
        if EXPORT_MEM_REFUSAL_RE.search(d) or EXPORT_SLOT_REFUSAL_RE.search(d) \
                or "surface log will not read" in d:
            # The route is searched for in the check's NAME as well as its detail:
            # the identity-row check's detail is just the refusal text, and the
            # same refused /surface.csv would otherwise count a second time under
            # an invented name.
            n = EXPORT_ROUTE_RE.search(d) or EXPORT_ROUTE_RE.search(name)
            r = n.group(1).lstrip("/") if n else "unattributed"
            (slot if EXPORT_SLOT_REFUSAL_RE.search(d) else mem).add(r)
        elif "503" in d:
            unmatched.append(d[:120])
    return sorted(mem), sorted(slot), unmatched


def grade_export_refusal_memory(refused, slot_refused, unmatched, heap_line, heap_err,
                                block):
    """A refused export, and what the board says about memory, in one sentence.

    This is the §1 P12 pairing on the transport that actually gets refused,
    re-pointed for §1 P15 (2026-11-29): the routes now stream, so a memory
    refusal means the CHUNKED-RESPONSE OBJECT itself did not fit — a small
    allocation, not `kExportBlock`. The counter pairing is unchanged and still
    the point: `no memory for export` must move `expref=`, asked over UART2 so
    the web transport is not asked to confess about itself.

    Three-state on the ruler, because the sample and the refusal are not the
    same instant and the ruler is no longer what the route allocates:

      * `big` under the block → stated with both numbers: on pre-P15 firmware
        that IS the refusal, arithmetic; on streaming routes it only says the
        board was under the headroom level every leg is graded against;
      * `big` at or over it → NOT EVALUATED for cause: the low moment, if any,
        is between samples;
      * `refusals` at 0 while a client was refused for memory → RED: the
        failure happened where the counter could not see it — the original §1
        P12 defect, in its original form.

    `export already streaming` refusals are reported separately and never
    paired with the counter: the slot cap is policy, and the firmware says so
    on purpose by not counting it.
    """
    out = []
    if unmatched:
        out.append(("every 503 this run saw is recognised as an export refusal", None,
                    f"a 503 the matcher did not recognise: {unmatched[:1]}. The tally "
                    "and the firmware's counter below may be short of the truth"))
    if slot_refused:
        out.append(("stream-slot refusals are a policy cap, not a memory failure",
                    None,
                    f"{len(slot_refused)} route(s) refused with `export already "
                    f"streaming` ({', '.join(slot_refused)}): the static slot pool "
                    "was full. NOT EVALUATED against expref= — the firmware does not "
                    "count these, and it is right not to (docs/REVIEW.md §1 P15)"))
    if not refused:
        return out
    if heap_line is None:
        out.append(("the refused export and the memory that refused it", False,
                    f"{len(refused)} export(s) were refused and the board's memory "
                    f"was not read: {heap_err}. The refusal is the only heap "
                    "telemetry again — that is docs/REVIEW.md §1 P12 as filed"))
        return out
    f = heap_shape(heap_line)
    if f is None:
        out.append(("the refused export and the memory that refused it", False,
                    f"{heap_line!r} is not HEAP,<free>,<min>,<big>,<refusals>,"
                    "<aborts>: the board cannot answer the question the 503 raises"))
        return out
    free, floor, big, refs, aborts = (int(x) for x in f)
    if block is None:
        out.append(("the export block is readable from src/comms/heapwatch.h", False,
                    "kExportBlock could not be read: block-vs-refusal has no ruler"))
        return out
    out.append((f"biggest block <= free bytes ({big} <= {free})", big <= free,
                "a contiguous block larger than all free memory: one of the two "
                "numbers is not a memory number"))
    out.append((f"the firmware counted the refusals its clients saw "
                f"({refs} >= {len(refused)})", refs >= len(refused),
                f"clients were refused {len(refused)} export route(s) "
                f"({', '.join(refused)}) while the board's own counter says {refs}: "
                "the failure happened where the counter could not see it, and a soak "
                "reading the console would call this run clean. The counter is per "
                "boot, so a larger count than this run saw is normal — it includes "
                "earlier refusals since the last reset"))
    if big < block:
        out.append((f"the board was under the export ruler (biggest block {big} < "
                    f"{block})", True,
                    f"biggest contiguous block {big} B, under the {block} B ruler "
                    f"§1 P13's legs are graded against. Free bytes are {free}, floor "
                    f"{floor}. Since §1 P15 the routes stream and allocate no such "
                    "block — on this firmware a refusal means the response object "
                    "itself did not fit, and being under the ruler is the headroom "
                    "story, not the allocation story"))
    else:
        out.append(("why this export was refused", None,
                    f"{len(refused)} refusal(s), but the block sampled after them is "
                    f"{big} >= {block}: the low moment, if there was one, is between "
                    "samples. This window neither explains nor contradicts the 503 — "
                    "and it is NOT a pass for the export, which already failed above"))
    if aborts:
        out.append((f"the board also cut {aborts} stream(s) mid-download", None,
                    "expab= is nonzero: a client on this boot holds a file shorter "
                    "than its own identity row promised. Check the page's 'file "
                    "truncated' line and docs/REVIEW.md §1 P15 for which edge cut it"))
    return out


def ask_heap(port, window=2.0):
    """One `GET HEAP` on the handset port, and what it answered (line, error)."""
    try:
        ser = open_quiet(port)
    except Exception as e:                                       # noqa: BLE001
        return None, f"cannot open {port}: {type(e).__name__}: {e}"
    try:
        time.sleep(1.2)                     # the bridge's own settle, as other legs do
        ser.reset_input_buffer()
        ser.write(b"\r\n")                  # flush the controller's line buffer
        ser.flush()
        time.sleep(0.2)
        ser.reset_input_buffer()
        ser.write(b"GET HEAP\r\n")
        ser.flush()
        end = time.monotonic() + window
        while time.monotonic() < end:
            l = ser.readline().decode(errors="replace").strip()
            if l.startswith("HEAP"):
                return l, None
            if l.startswith("ERR"):
                return None, f"the board answered {l!r}"
        return None, f"no HEAP answer within {window} s on {port}"
    finally:
        ser.close()


def heap_shape(line):
    """The five numbers of a `HEAP,` answer, as strings, or None if the line is
    not one. Shape, not values: a transport that answers four numbers (the pre-
    §1 P15 shape), or a non-number, or `ERR unknown key`, is not answering the
    same command as the other one."""
    f = line.split(",")
    if len(f) != 6 or f[0] != "HEAP" or not all(x.isdigit() for x in f[1:]):
        return None
    return f[1:]


def scrub_heap(lines):
    """Blank the four live fields of a HEAP answer and keep every other byte.

    The exception is named field by field, because an unnamed exception is a
    loophole. All four are samples of a machine that is allocating: free bytes and
    the biggest contiguous block move with every request, the floor can step down at
    any moment, and the refusal count is cumulative-per-boot and moves if ANY client
    on the network has an export refused in the ~0.4 s between the two sends — which
    is exactly what happens when this phase runs next to a web_storm flood. What is
    NOT excepted is the shape: both transports must answer one `HEAP,` line with four
    decimal fields, and a web bridge that answered heap out of its own copy (the old
    dead `minFreeHeap()`) would have to answer that shape from different code to get
    past this. The refusal COUNT's cross-transport equality is graded where the count
    cannot move between the two reads: hw_accept.py's grade_heap joins the handset's
    `GET HEAP` to the console's own HB tail, and web_storm.py pairs the firmware's
    count with the 503s its clients were refused.
    """
    out = []
    for l in lines:
        if heap_shape(l) is not None:
            out.append("HEAP,<free>,<min>,<big>,<refusals>,<aborts>")
        else:
            out.append(l)
    return out


def selftest_scrub():
    """The exception itself is under test: two transports may differ in the
    timing field and NOWHERE ELSE on these lines."""
    cases = [
        ("DS ages 0 s apart agree",
         ["DS,1,1,1,4,LPS28DFW @0x5D"], ["DS,1,1,1,0,LPS28DFW @0x5D"], True),
        ("DS disagreeing on used must not scrub equal",
         ["DS,1,1,1,0,LPS28DFW @0x5D"], ["DS,1,0,1,0,LPS28DFW @0x5D"], False),
        ("WIFI countdowns 0.4 s apart agree",
         ["WIFI,1,0,600,0"], ["WIFI,1,0,599,0"], True),
        ("WIFI station counts one join apart agree",
         ["WIFI,1,0,600,0"], ["WIFI,1,0,599,1"], True),
        ("WIFI disagreeing on on/held must not scrub equal",
         ["WIFI,1,0,600,0"], ["WIFI,0,3,0,0"], False),
        ("WIFI disagreeing on the reason only must not scrub equal",
         ["WIFI,0,2,0,0"], ["WIFI,0,4,0,0"], False),
        ("a WIFI line with a non-numeric countdown is compared whole",
         ["WIFI,1,0,x"], ["WIFI,1,0,5"], False),
    ]
    out = []
    for name, a, b, want in cases:
        same = scrub_timing(a) == scrub_timing(b)
        out.append((name, same == want,
                    f"scrubbed to {scrub_timing(a)} vs {scrub_timing(b)}"))

    # The HEAP shape gate (§1 P12). scrub_heap blanks all four fields, so the ONLY
    # thing keeping a bad answer red is heap_shape — which makes it the part worth
    # testing on its own: a grader that scrubs everything and checks nothing would
    # pass a web bridge answering `HEAP,0,0,0,0` from a stale private copy, and that
    # is the exact bug this key exists to make visible.
    shape_cases = [
        ("five numbers is a HEAP answer", "HEAP,181234,96000,70000,0,0",
         ["181234", "96000", "70000", "0", "0"]),
        ("the pre-§1 P15 four-number shape is NOT a current answer",
         "HEAP,181234,96000,70000", None),
        ("seven numbers is not", "HEAP,1,2,3,4,5,6", None),
        ("a non-numeric field is not", "HEAP,181234,96000,none,0,0", None),
        ("a leading space is not", " HEAP,1,2,3,4,5", None),
        ("an empty field is not", "HEAP,,2,3,4,5", None),
        ("a refusal is not a HEAP answer", "ERR unknown key", None),
    ]
    for name, line, want in shape_cases:
        got = heap_shape(line)
        out.append((f"heap_shape: {name}", got == want, f"{line!r} -> {got!r}"))

    # And the scrubber leaves everything that is not a HEAP answer alone: a HEAP
    # exception that swallowed unrelated lines would hide a real disagreement.
    kept = scrub_heap(["HEAP,1,2,3,4,5", "FAULT,0,0,0.0", "SP2=0.700"])
    out.append(("scrub_heap touches only the HEAP line",
                kept == ["HEAP,<free>,<min>,<big>,<refusals>,<aborts>",
                         "FAULT,0,0,0.0", "SP2=0.700"], kept))
    return out


class _PhaseSerial:
    """UART2 as the transport phase sees it: the reply lines, then the stream.

    `stream_after=False` is the case the phase must not read as an empty answer:
    the reply lines arrive and the 2 Hz stream never resumes, so there is no
    boundary and the window is unfinished as far as the reader can tell.
    """

    def __init__(self, answers, stream_after=True, gap_after=None):
        self.answers, self.stream_after = answers, stream_after
        self.gap_after = dict(gap_after or {})   # command -> lines before a silent read
        self.pending = []
        self.opened_closed = False

    def write(self, raw):
        cmd = raw.decode(errors="replace").strip()
        lines = list(self.answers.get(cmd, []))
        self.pending = lines + (["T,1,0,0,0"] if self.stream_after and lines else [])
        self._i = 0
        self._cmd = cmd

    def flush(self):
        pass

    def reset_input_buffer(self):
        self.pending = []

    def readline(self):
        cmd = getattr(self, "_cmd", "")
        if cmd in self.gap_after and self._i == self.gap_after[cmd]:
            self._i += 1              # one silent readline, then the rest: a link
            return b""                # that gaps here gaps on every attempt too
        if not self.pending:
            return b""
        self._i += 1
        return (self.pending.pop(0) + "\r\n").encode()

    def close(self):
        self.opened_closed = True


class _PhaseBoard:
    """A scripted web server for the transport phase, addressing replies per
    CLIENT the way `runCommand` → `g_ws->text(id, ...)` does.

    The two planted faults are the two shapes the 2026-11-28 runs produced
    (logs/webprobe_exportlock_20261128_run3.log, _run4.log):

      late_for   the answer is produced AFTER its window has closed, so it is
                 delivered to a client that is already gone. On the old shared
                 connection the next command read it — the shift.
      shift_for  the window is handed the PREVIOUS command's answer with that
                 answer's own line count in its marker: self-consistent, which
                 is exactly why the old run's 13 reds could not be recognised.

    `connect_fail` is the third real shape: the handshake itself is refused.
    """

    def __init__(self, answers, late_for=(), shift_for=(), connect_fail=()):
        self.answers = answers
        self.late_for, self.shift_for = set(late_for), set(shift_for)
        self.connect_fail = set(connect_fail)
        self.conns = 0
        self.asks = {}
        self.prev_answer = None
        self.late = []
        # every time a window is handed a reply that belongs to an earlier command
        self.shifted = []
        # client id -> replies the board produced for that client but too late for
        # the window that asked. This is the whole defect: whoever reads this
        # client's queue next gets someone else's answer.
        self.inbox = {}

    def socket_class(self):
        board = self

        class _FakeWs:
            def __init__(self, host, port=80, path="/ws", timeout=8.0):
                board.conns += 1
                self.idx = board.conns      # the client id the board addresses
                self.sent = None

            @property
            def upgrade(self):
                return ("HTTP/1.1 101 Switching Protocols"
                        if self.idx not in board.connect_fail
                        else "HTTP/1.1 400 Bad Request")

            def handshake_ok(self):
                return self.idx not in board.connect_fail

            def send(self, text):
                self.sent = text
                board.asks[text] = board.asks.get(text, 0) + 1

            def lines_until_marker(self, want_lines=None, limit=6.0):
                cmd = self.sent
                ask = board.asks.get(cmd, 1)
                if (cmd, ask) in board.late_for or (cmd, None) in board.late_for:
                    # The reply IS produced, after the window closed. It goes into
                    # this client's queue, exactly as g_ws->text(id, ...) would: a
                    # connection that is still open will hand it to its next reader.
                    board.inbox.setdefault(self.idx, []).append(cmd)
                    board.late.append(cmd)
                    return [], None, [], []
                queued = board.inbox.get(self.idx)
                if queued:                   # a window reading an older reply: the shift
                    board.shifted.append((self.sent, cmd))
                    cmd = queued.pop(0)
                if cmd in board.shift_for and board.prev_answer is not None:
                    lines = board.prev_answer
                else:
                    lines = board.answers[cmd]
                    board.prev_answer = lines
                return list(lines), f"#{len(lines)}", [], ["#boot 12345 96000"]

            def close(self):
                pass

        return _FakeWs


def _run_phase(web_ans, uart_ans, cmds, late_for=(), shift_for=(),
               connect_fail=(), stream_after=True, retries=None, gap_after=None):
    """Drives compare_transports against the scripted pair, and returns
    (checks, board, serial, what the phase printed). The real
    web_answer_window runs — only the socket and the port are faked, so what is
    under test is the phase's own structure.
    """
    import contextlib
    import io

    board = _PhaseBoard(web_ans, late_for, shift_for, connect_fail)
    ser = _PhaseSerial(uart_ans, stream_after, gap_after)
    checks = []
    # The phase builds its sockets through the module-level Ws, so the scripted
    # board replaces that name for the duration. This is the same object the real
    # run uses, which is what makes the "one window per command" assertions real.
    real_ws = globals()["Ws"]
    globals()["Ws"] = board.socket_class()
    kw = {} if retries is None else {"retries": retries}
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            compare_transports("192.168.4.1", "/dev/fake", cmds, checks,
                               settle=0, pause=0, fresh_wait=0, flush_wait=0.01,
                               web_s=0.01, uart_s=0.01,
                               open_port=lambda port: ser, **kw)
    finally:
        globals()["Ws"] = real_ws
    return checks, board, ser, buf.getvalue()


def _by_name(checks, frag):
    for name, ok, detail in checks:
        if frag in name:
            return ok, detail
    return "MISSING", "no such check"


def selftest_memory():
    """The refusal↔memory pairing (§1 P12), graded on captured refusals.

    The strings in the matcher cases are the details this tool actually printed
    on 2026-11-29 (`logs/p12_webprobe_compare_20261129.log`: a refused
    `/surface.csv` and a refused `/dive/2.csv`), so the matcher is pinned to the
    words in use, not to a guess about them.
    """
    out = []
    honest = "HEAP,124276,107604,55284,8,0"
    refused = ["/dive/2.csv", "/surface.csv"]

    # The matcher, against the real strings — and note they arrive as NAME and
    # DETAIL separately, which is why the route is looked for in both: the
    # identity-row check's detail is only the refusal text.
    checks = [("/surface.csv", False, "503, 20 bytes, first line 'no memory for export'"),
              ("surface.csv has an identity row before any record", False,
               "no memory for export"),
              ("dive rows identical on both transports", False,
               "GET /dive/2.csv: HTTPError: HTTP Error 503: Service Unavailable")]
    routes, slots, unmatched = refusals_in(checks)
    # Since §1 P15 a bare `HTTP Error 503` with no body words CANNOT be classified:
    # two different 503s share that status line and only their bodies tell them
    # apart. The pre-P15 capture (dive/2.csv, HTTPError text, no body quoted)
    # therefore lands in unmatched — reported, not guessed, and the pairing says
    # its tally may be short. The captures that DO quote the body classify
    # exactly.
    out.append(("the matcher finds the refusals whose bodies it can read, doubled "
                "surface sighting counted once", routes == ["surface.csv"],
                f"routes {routes}, unmatched {unmatched}"))
    out.append(("a 503 with no body words is reported, not guessed into a bucket",
                any("dive/2.csv" in u for u in unmatched), unmatched))
    out.append(("memory refusals are not mislabelled as slot-cap refusals",
                not slots, f"slot tally {slots}"))
    r3, _s3, _u3 = refusals_in([("a leg that names no route", False,
                                 "503, 20 bytes, no memory for export")])
    out.append(("a refusal with no route in either name or detail is counted once, "
                "as unattributed", r3 == ["unattributed"], r3))
    # The §1 P15 vocabulary split, graded: the slot-cap sentence must NOT land in
    # the memory tally — pairing it against expref= would redden an honest,
    # deliberately uncounted refusal.
    smem, sslot, sunm = refusals_in([
        ("/dive/3.csv", False, "503, 26 bytes, first line 'export already streaming'")])
    out.append(("`export already streaming` is tallied as a slot cap, not a memory "
                "refusal", smem == [] and sslot == ["dive/3.csv"] and not sunm,
                f"mem {smem} slot {sslot} unmatched {sunm}"))
    cs = grade_export_refusal_memory([], sslot, sunm, honest, None, 65536)
    out.append(("a slot-only refusal emits no counter pairing and no red",
                all(c[1] is not False for c in cs)
                and any("policy cap" in c[0] for c in cs), cs))
    for name, ok_, detail in grade_export_refusal_memory(routes, slots, unmatched,
                                                         honest, None, 65536):
        out.append((f"honest refusal: {name}", ok_ is not False, detail))

    # A 503 phrased some other way must not silently count as zero refusals.
    r2, _s2, u2 = refusals_in([("something else", False, "GET /x: HTTP 500 boom"),
                               ("odd", False, "HTTP 503 whatever")])
    out.append(("a 503 the matcher does not know is reported, not dropped",
                bool(u2) and not r2, f"routes {r2}, unmatched {u2}"))
    cs = grade_export_refusal_memory(r2, [], u2, honest, None, 65536)
    out.append(("...and lands as NOT EVALUATED rather than a pass",
                bool(cs) and all(c[1] is None for c in cs), cs))

    def has(checks_, needle):
        return [c for c in checks_ if needle in c[0]]

    # Refused, and the board's counter says nothing happened: the original defect.
    cs = grade_export_refusal_memory(refused, [], [], "HEAP,180000,150000,120000,0,0",
                                     None, 65536)
    red = [c for c in cs if c[1] is False]
    out.append(("a client refused while the firmware counted nothing reddens",
                bool(has(red, "counted the refusals")), cs))

    # Refused, and the sampled block is big enough: neither an explanation nor a pass.
    cs = grade_export_refusal_memory(refused, [], [], "HEAP,180000,150000,120000,4,0",
                                     None, 65536)
    ne = has(cs, "why this export was refused")
    out.append(("a block big enough at the sample moment is NOT EVALUATED, not a "
                "clean answer", bool(ne) and ne[0][1] is None, cs))

    # The arithmetic case: the block under the ruler, both numbers in the sentence.
    cs = grade_export_refusal_memory(refused, [], [], honest, None, 65536)
    ar = has(cs, "under the export ruler")
    out.append(("a block under the export ruler states both numbers, and says the "
                "routes stream now", bool(ar) and ar[0][1] is True and "55284" in
                ar[0][2] and "stream" in ar[0][2], cs))
    # expab= on the sample must be reported, never silently.
    cs = grade_export_refusal_memory(refused, [], [], "HEAP,124276,107604,55284,8,3",
                                     None, 65536)
    ab = has(cs, "cut 3 stream")
    out.append(("expab=3 reaches the report instead of passing quietly",
                bool(ab) and ab[0][1] is None, cs))

    # The board cannot answer, or answers badly.
    cs = grade_export_refusal_memory(refused, [], [], None,
                                     "the board answered 'ERR unknown key'", None)
    out.append(("a firmware that cannot answer GET HEAP reddens the pairing",
                bool(cs) and cs[0][1] is False, cs))
    cs = grade_export_refusal_memory(refused, [], [], "HEAP,180000,150000,120000,0",
                                     None, 65536)
    out.append(("a HEAP answer missing the appended field reddens", cs[0][1] is False,
                cs))
    cs = grade_export_refusal_memory(refused, [], [], "HEAP,40000,40000,70000,2,0",
                                     None, 65536)
    out.append(("a block bigger than all free memory reddens the physics check",
                bool(has(cs, "biggest block <= free")), cs))

    # No ruler: grading a block against a remembered 64 KB is not grading.
    cs = grade_export_refusal_memory(refused, [], [], honest, None, None)
    out.append(("an unreadable export block reddens instead of using a remembered number",
                bool(has(cs, "export block is readable")), cs))

    # No refusal, healthy board: the leg says nothing and reddens nothing.
    out.append(("a run with no refusal emits no memory checks",
                grade_export_refusal_memory([], [], [], honest, None, 65536) == [],
                grade_export_refusal_memory([], [], [], honest, None, 65536)))

    # The live join: the tool asks the handset transport with the firmware's own
    # block, so the pairing cannot be graded against a stale constant. Scanned in
    # `main`'s own source: a grader that exists but is never called is how a soak
    # passes next to a heap nobody read.
    import inspect as _inspect
    msrc = _inspect.getsource(main)
    # The comparison matrix, not just the grader: a command that stops being asked
    # is invisible in the coverage tally, which counts the rows that ARE there.
    heap_rows = [r for r in MATRIX if r[0] == "GET HEAP"]
    out.append(("the cross-transport matrix still asks GET HEAP, compared by shape",
                len(heap_rows) == 1 and heap_rows[0][2] == "identical-except-memory",
                f"rows: {[r[0] for r in MATRIX if 'HEAP' in r[0]]}"))
    out.append(("...and the live run asks GET HEAP on the other transport, with the "
                "firmware's block",
                "ask_heap(args.handset)" in msrc
                and "grade_export_refusal_memory(" in msrc
                and "FIRMWARE_EXPORT_BLOCK" in msrc,
                "the memory question went back to being asked on the transport that "
                "refused, or against a number this tool typed itself"))
    return out


def selftest_compare():
    """docs/REVIEW.md §1 P11: one lost answer window must not become a phase-wide
    firmware disagreement. Graded two ways — the pure pair grader, and the whole
    phase driven against a board that loses windows on purpose."""
    out = []

    def check(name, got, want, detail=""):
        out.append((name, got == want, f"wanted {want!r}, got {got!r}: {detail}"))

    # ---- the pure pair grader -------------------------------------------------
    ok, detail = grade_transport_pair(["OK DIVE"], "#1", "", ["OK DIVE"], "complete",
                                      "identical")
    check("both transports answering the same lines is a pass", ok, True, detail)

    ok, detail = grade_transport_pair(["OK DIVE"], "#1", "",
                                      ["ERR no dive"], "complete", "identical")
    check("two transports answering different lines is red", ok, False, detail)

    ok, detail = grade_transport_pair([], None, "", ["CALAIR,0,0,0,0,0,0,0,0"],
                                      "complete", "identical")
    check("a web window with no answer marker is not compared", ok, None, detail)
    check("...and says the boundary, not the firmware, is what is missing",
          "boundary" in detail, True, detail)
    check("...and quotes the window it was actually given", "6 s" in detail, True, detail)
    ok, detail = grade_transport_pair([], None, "", ["OK DIVE"], "complete",
                                      "identical", web_s=0.05, uart_s=0.5)
    check("...the same for a run that shortened the window", "0.05 s" in detail, True,
          detail)
    ok, detail = grade_transport_pair(["OK DIVE"], "#1", "", [], "no boundary",
                                      "identical", web_s=0.05, uart_s=0.5)
    check("and the uart hole quotes ITS window", "0.5 s" in detail, True, detail)

    ok, detail = grade_transport_pair([], "#0", "", ["ERR no dive"], "complete",
                                      "identical")
    check("an empty answer WITH its #0 marker is a real disagreement", ok, False, detail)

    ok, detail = grade_transport_pair(["a", "b"], "#1", "", ["a", "b"], "complete",
                                      "identical")
    check("a marker that miscounts its own answer is red", ok, False, detail)
    check("...and names the boundary as the liar", "boundary lies" in detail, True, detail)

    ok, detail = grade_transport_pair(["OK DIVE"], "#1", "", [], "no boundary",
                                      "identical")
    check("uart silence with no stream boundary is not compared", ok, None, detail)

    ok, detail = grade_transport_pair(["OK DIVE"], "#1", "", ["OK DIVE", "x"],
                                      "no boundary", "identical")
    check("a uart answer with no boundary is not compared either", ok, None, detail)

    ok, detail = grade_transport_pair([], None, "handshake failed: ConnectionRefusedError: x",
                                      ["OK DIVE"], "complete", "identical")
    check("a web side that never connected is not compared", ok, None, detail)
    check("...and names the connect, not a slow window, as the reason",
          "never connected" in detail, True, detail)

    ok, detail = grade_transport_pair(["DS,1,1,1,0,LPS28DFW @0x5D"], "#1", "",
                                      ["DS,1,1,1,4,LPS28DFW @0x5D"], "complete",
                                      "identical-except-age")
    check("DS four seconds of age apart still agrees", ok, True, detail)

    # CALO2 (the wired arm, 2026-11-30): the age may move between the two
    # sends, the verdict code may not. The second case is the loophole check —
    # if the scrubber blanked the wrong index, a web answering a different
    # code than the handset would pass.
    ok, detail = grade_transport_pair(["CALO2,1,0,000,000,0,0,0"], "#1", "",
                                      ["CALO2,1,3,000,000,0,0,0"], "complete",
                                      "identical-except-age")
    check("CALO2 three seconds of age apart still agrees", ok, True, detail)

    ok, detail = grade_transport_pair(["CALO2,1,0,000,000,0,0,0"], "#1", "",
                                      ["CALO2,4,0,000,000,0,0,0"], "complete",
                                      "identical-except-age")
    check("CALO2 disagreeing on the arm's verdict code is red", ok, False, detail)

    ok, detail = grade_transport_pair(["DS,1,1,1,0,LPS28DFW @0x5D"], "#1", "",
                                      ["DS,1,0,1,0,LPS28DFW @0x5D"], "complete",
                                      "identical-except-age")
    check("DS disagreeing on `used` is red", ok, False, detail)

    ok, detail = grade_transport_pair(["OK DIVE"], "#1", "", ["OK DIVE"], "complete",
                                      "identical-except-weather")
    check("an unknown comparison mode is red, not silently compared", ok, False, detail)

    # ---- the HEAP answer (§1 P12): shape compared, four live fields excepted ----
    ok, detail = grade_transport_pair(["HEAP,181234,96000,70000,0,0"], "#1", "",
                                      ["HEAP,178000,94000,66000,0,0"], "complete",
                                      "identical-except-memory")
    check("HEAP with every live field moved still agrees", ok, True, detail)

    ok, detail = grade_transport_pair(["HEAP,181234,96000,70000,0"], "#1", "",
                                      ["HEAP,178000,94000,66000,0,0"], "complete",
                                      "identical-except-memory")
    check("a HEAP line missing its refusal field is red, not scrubbed equal",
          ok, False, detail)

    ok, detail = grade_transport_pair(["ERR unknown key"], "#1", "",
                                      ["HEAP,178000,94000,66000,0,0"], "complete",
                                      "identical-except-memory")
    check("one transport that cannot answer HEAP is red: two command surfaces, "
          "two vocabularies", ok, False, detail)

    ok, detail = grade_transport_pair(["HEAP,181234,96000,none,0,0"], "#1", "",
                                      ["HEAP,178000,94000,66000,0,0"], "complete",
                                      "identical-except-memory")
    check("a non-numeric memory field is red", ok, False, detail)

    ok, detail = grade_transport_pair(["HEAP,181234,96000,70000,0,0",
                                       "HEAP,1,2,3,4,5,6"],
                                      "#2", "", ["HEAP,178000,94000,66000,0,0"],
                                      "complete", "identical-except-memory")
    check("two HEAP lines on one transport is red: the shape must be one line",
          ok, False, detail)

    # ---- the shift diagnostic -------------------------------------------------
    got = suspect_shift(["K,SP1,F,0.2,1.6,3,0.4"], {"GET *": ["K,SP1,F,0.2,1.6,3,0.4"],
                                                   "GET FAULT": ["FAULT,0,0,0.0"]})
    check("a web answer copied from another command is called a shift", got, "GET *",
          str(got))
    got = suspect_shift(["FAULT,0,0,0.0"], {"GET *": ["SP1=0.400"]})
    check("an unrelated disagreement is not called a shift", got, None, str(got))

    # ---- the whole phase, against a board that loses windows ------------------
    web_ans, uart_ans = {}, {}
    for cmd, *_rest in MATRIX:
        if cmd == "GET DS":
            web_ans[cmd], uart_ans[cmd] = (["DS,1,1,1,0,LPS28DFW @0x5D"],
                                          ["DS,1,1,1,4,LPS28DFW @0x5D"])
        elif cmd == "GET WIFI":
            web_ans[cmd], uart_ans[cmd] = (["WIFI,1,0,600,1"], ["WIFI,1,0,597,1"])
        elif cmd == "GET HEAP":
            # The same four counters, sampled twice: every field moved between the
            # sends, and the pair still agrees, because what is compared is the
            # shape and the fact that both transports answer from one owner.
            web_ans[cmd], uart_ans[cmd] = (["HEAP,181234,96000,70000,0,0"],
                                           ["HEAP,178000,94000,66000,0,0"])
        elif cmd == "GET CALO2":
            # The arm's verdict, sampled ~0.4 s apart: age may move, code may
            # not. Code 4 (no air point) is what a board with nothing usable
            # answers, and it is what makes this fixture the one where the
            # `CAL O2 CONFIRM` row is safely sent: an ARMED code (1) would make
            # the phase skip that row — graded as its own case below, since
            # 2026-12-04 an air point can come off flash and arm successfully.
            web_ans[cmd], uart_ans[cmd] = (["CALO2,4,0,000,000,0,0,0"],
                                           ["CALO2,4,1,000,000,0,0,0"])
        else:
            web_ans[cmd], uart_ans[cmd] = [f"A {cmd}"], [f"A {cmd}"]
    n = len(MATRIX)
    lost_cmd = MATRIX[5][0]          # GET FAULT: mid-table, so a cascade has room

    checks, board, ser, _log = _run_phase(web_ans, uart_ans, MATRIX)
    states = [ok for name, ok, _d in checks if "agrees on both transports" in name]
    check(f"a healthy board compares all {n} pairs", states.count(True), n,
          f"{states.count(None)} not evaluated, {states.count(False)} red")
    check("a healthy phase opens one web window per command", board.conns, n,
          f"{board.conns} connections")
    cov_ok, cov_detail = _by_name(checks, "every command in the table")
    check("a healthy phase's coverage check passes", cov_ok, True, cov_detail)
    check("...and says so in numbers", f"{n} of {n}" in cov_detail, True, cov_detail)
    check("...and counts the web windows it actually opened",
          f"over {n} separate web windows" in cov_detail, True, cov_detail)
    check("the port is closed when the phase ends", ser.opened_closed, True)

    # ---- the arm-live guard (2026-12-04: CAL AIR's point now survives boot) ----
    # The `CAL O2 CONFIRM` row used to be safe to send unconditionally because a
    # cold board always refused the arm — the air point lived in RAM. Now a point
    # written to flash arms the sequencer at boot, and confirm would start
    # enrichment: the valve opens on a bench with no chamber. So the phase asks
    # the arm's real verdict and holds the row back when it is live. Graded in
    # both directions: here the armed board must NOT be sent the row and must say
    # so; the refused board (CALO2,4 above) must still be sent every pair.
    armed_web, armed_uart = dict(web_ans), dict(uart_ans)
    armed_web["GET CALO2"] = ["CALO2,1,3,000,000,1502,1510,1498"]
    armed_uart["GET CALO2"] = ["CALO2,1,3,000,000,1502,1510,1498"]
    confirm_cmd = next(c for c, *_r in MATRIX if c == "CAL O2 CONFIRM")
    checks, board, _ser, _log = _run_phase(armed_web, armed_uart, MATRIX)
    skip = _by_name(checks, "was not sent — the arm is live")
    check("an armed sequencer stops the confirm row being sent", skip[0], True, skip[1])
    check("...and names the verdict that decided it", "CALO2,1" in skip[1], True, skip[1])
    pair = _by_name(checks, f"{confirm_cmd!r} agrees")
    check("the skipped pair is not reported as compared", pair[0], "MISSING", pair[1])
    states = [ok for name, ok, _d in checks if "agrees on both transports" in name]
    check(f"the armed board compares {n - 1} of {n} pairs", states.count(True), n - 1,
          f"{states.count(None)} not evaluated, {states.count(False)} red")
    check("...and opens one fewer web window", board.conns, n - 1, f"{board.conns} connections")
    cov_ok, cov_detail = _by_name(checks, "every command in the table")
    check("the coverage line calls the skip a hole, not a pass", cov_ok, None, cov_detail)
    check("...and names what was not asked and why",
          f"{n - 1} of {n} pairs compared" in cov_detail
          and "'CAL O2 CONFIRM' (deliberately not sent)" in cov_detail, True, cov_detail)

    # A half-second of wire silence in the MIDDLE of a multi-line answer: the old
    # reader stopped at the first empty readline and compared the truncated half.
    gap_cmds = [("GET *", "every setting", "identical")]
    three = ["SP1=0.400", "SP2=0.700", "SP3=1.000"]
    checks, _board, _ser, _log = _run_phase({"GET *": three}, {"GET *": three},
                                            gap_cmds, gap_after={"GET *": 1})
    pair = _by_name(checks, "'GET *' agrees")
    check("a silent gap mid-answer does not truncate the answer", pair[0], True,
          pair[1])

    # The regression itself: one window loses its answer, late, forever.
    checks, board, _ser, _log = _run_phase(web_ans, uart_ans, MATRIX,
                                           late_for={(lost_cmd, None)})
    pair = _by_name(checks, f"{lost_cmd!r} agrees")
    check(f"{lost_cmd!r} losing every answer is NOT EVALUATED, not red", pair[0], None,
          pair[1])
    states = [ok for name, ok, _d in checks if "agrees on both transports" in name]
    check("no other pair turns red", states.count(False), 0, f"{states}")
    check("every other pair is still compared", states.count(True), n - 1, f"{states}")
    cov_ok, cov_detail = _by_name(checks, "every command in the table")
    check("the phase reports its own hole as not evaluated", cov_ok, None, cov_detail)
    check("...and names how many pairs were never compared",
          f"1 of {n} pairs" in cov_detail, True, cov_detail)
    check(f"a late answer never reaches a later command's window",
          board.shifted, [], f"late={board.late} misdeliveries={board.shifted}")

    # A window lost once is recovered by the retry, and the phase stays green.
    checks, board, _ser, _log = _run_phase(web_ans, uart_ans, MATRIX,
                                           late_for={(lost_cmd, 1)})
    pair = _by_name(checks, f"{lost_cmd!r} agrees")
    check(f"{lost_cmd!r} losing only its first window is compared on the retry",
          pair[0], True, pair[1])
    check("the retry asked on a fresh window", board.conns, n + 1, f"{board.conns}")
    cov_ok, cov_detail = _by_name(checks, "every command in the table")
    check("a recovered window leaves the phase fully evaluated", cov_ok, True, cov_detail)

    # A shift that DOES land (a regression in the phase) must explain itself.
    checks, _board, _ser, _log = _run_phase(web_ans, uart_ans, MATRIX,
                                            shift_for={MATRIX[4][0]})
    pair = _by_name(checks, f"{MATRIX[4][0]!r} agrees")
    check("a self-consistent shifted window is still red", pair[0], False, pair[1])
    check("...and the run says it looks shifted, not like a firmware disagreement",
          "shifted" in pair[1], True, pair[1])
    check("...and names the command whose answer was copied",
          MATRIX[3][0] in pair[1], True, pair[1])
    states = [ok for name, ok, _d in checks if "agrees on both transports" in name]
    check("a shift does not spread to the commands after it", states.count(False), 1,
          f"{states}")

    # A handshake that is refused is an observation gap, not a disagreement.
    checks, _board, _ser, _log = _run_phase(web_ans, uart_ans, MATRIX,
                                            connect_fail={1, 2}, retries=0)
    states = [ok for name, ok, _d in checks if "agrees on both transports" in name]
    check("a refused handshake never reads as a firmware disagreement",
          states.count(False), 0, f"{states}")

    # UART2 with no stream resuming has no boundary anywhere: nothing is compared.
    checks, _board, _ser, _log = _run_phase(web_ans, uart_ans, MATRIX,
                                            stream_after=False, retries=0)
    states = [ok for name, ok, _d in checks if "agrees on both transports" in name]
    check("an answer with no uart boundary is never compared", states.count(True), 0,
          f"{states}")
    cov_ok, cov_detail = _by_name(checks, "every command in the table")
    check("...and the phase says it compared none of them", cov_ok, None, cov_detail)
    return out


def parse_log_list(lines):
    """`L,<slot>,<epoch>,<seq>` lines as tuples; missing fields read 0."""
    out = []
    for l in lines:
        p = l.split(",")
        if len(p) > 1 and p[1].isdigit():
            out.append((int(p[1]),
                        int(p[2]) if len(p) > 2 and p[2].isdigit() else 0,
                        int(p[3]) if len(p) > 3 and p[3].isdigit() else 0))
    return out


def newest_dive(dives):
    """The most recent dive, not the highest-numbered slot.

    The FIFO reuses slots, so `max(slot)` is whichever dive last landed in slot
    10. On this bench that was `(10, 0, 100)` — a dive recorded with no clock,
    three power cycles back — while the run's own dated dive sat in slot 2 as
    `(2, 1795564361, 102)`. `seq` (the fourth `L,` field, appended 2026-11-24)
    is the dive order; a controller that predates the field reports 0 for every
    row, and then the slot number is the only ordering hint left. All-zero is
    detected, not assumed.
    """
    if not dives:
        return None
    if all(d[2] == 0 for d in dives):
        return max(dives, key=lambda d: d[0])
    return max(dives, key=lambda d: d[2])


def grade_dive_identity(row):
    """The `DIVE,` identity row, graded against its own epoch. A pure function
    so --selftest can feed it lies.

    Two defects to catch, and "always demand a date" catches neither while
    failing dives that were honestly stored undated (EN is a CHIP_PU power-down
    on this board, so every power cycle ends with an unset clock, and dives
    recorded before the next TIME SET legitimately carry epoch 0):

      * the date is not the epoch. The ISO string is rendered by the firmware
        from the stored epoch — one truth on the flash (spec §5). If the two
        disagree, something is computed wrong: a truncated epoch prints a
        plausible 1970 date, and a date that merely *looks* like a UTC
        timestamp is exactly as wrong as a clock a year off.
      * `clock-unset` beside a non-zero epoch hides a date the file already
        stores, and a real date beside epoch 0 invents one.

    The shape is graded because the probe runs against this firmware, whose
    identity row is the v3 six-field one; a five-field row means older firmware,
    which is a different board state — and worth stating out loud rather than
    grading a date field that is not there.

    The demand that a date must EXIST lives in dive_cycle(), which sets the
    clock and then holds the dive it created to that number: the one dive on
    this bench whose clock state is known at dive time.
    """
    checks = []
    f = row.split(",")
    shape = (len(f) == 6 and f[0] == "DIVE" and all(x.isdigit() for x in f[1:5]))
    checks.append(("dive CSV identity row is the v3 shape (slot,epoch,rows,events,date)",
                   shape, row or "no DIVE, row in the export"))
    if not shape:
        return checks
    epoch = int(f[2])
    want = ("clock-unset" if epoch == 0 else
            datetime.datetime.fromtimestamp(
                epoch, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    reason = ""
    if f[5] != want:
        reason = (" — epoch 0 has no date to render; a real date here was invented"
                  if epoch == 0 else
                  " — clock-unset hides a date the file already stores"
                  if f[5] == "clock-unset" else
                  " — the date and the epoch are not the same moment")
    checks.append(("the identity row's date is the epoch it carries, in UTC",
                   f[5] == want,
                   f"`{row}`: epoch {epoch} renders as {want!r}, the row says "
                   f"{f[5]!r}{reason}"))
    return checks


def uart_lines(port, cmd, want, window=4.0):
    """One command on a freshly opened UART2; every reply line starting `want`.

    Opening resets the bridge ESP32 on this bench, so the open gets the same
    settle-and-flush treatment as uart_answer: bridge boot, one bare newline to
    draw whatever the controller's line buffer is holding, then the command.
    """
    ser = open_quiet(port)
    try:
        time.sleep(1.0)
        ser.reset_input_buffer()
        ser.write(b"\r\n")
        ser.flush()
        time.sleep(0.3)
        ser.reset_input_buffer()
        ser.write((cmd + "\r\n").encode())
        ser.flush()
        got, end = [], time.time() + window
        while time.time() < end:
            l = ser.readline().decode(errors="replace").strip()
            if l.startswith(want):
                got.append(l)
        return got
    finally:
        ser.close()


def dive_row_equality(host, port, checks):
    """`LOG EXPORT n` on the handset and `GET /dive/<n>.csv` on the web are the
    same bytes.

    This is BENCH.md C2 step 4, which asserted it for a long time without ever
    comparing anything: two writers produced two different row shapes (14 vs 17
    fields, alarms hex vs decimal, ceiling m vs cm, battery mV vs V) and the
    check passed anyway. They share one formatter in the firmware now
    (`logfmt::snapshotCsvLine` and friends); this proves it on the wire, where
    truncation by either transport would show up.

    `E,` rows are counted but not compared: an exported event row is
    indistinguishable on the wire from a live event the controller pushes while
    the export is in flight (same `E,<t>,<id>,<value>` shape). That ambiguity is
    in the protocol document; a client that needs the exported events reads the
    file, not the stream.
    """
    import urllib.request

    ser = open_quiet(port)
    time.sleep(1.2)
    ser.reset_input_buffer()
    ser.write(b"\r\n")            # flush the controller's line buffer, not ours
    ser.flush()
    time.sleep(0.3)
    ser.reset_input_buffer()

    ser.write(b"LOG LIST\r\n")
    ser.flush()
    dives, end = [], time.time() + 2.5
    while time.time() < end:
        l = ser.readline().decode(errors="replace").strip()
        if l.startswith("L,"):
            dives.extend(parse_log_list([l]))
    newest = newest_dive(dives)
    if newest is None:
        ser.close()
        checks.append(("dive rows identical on both transports", None,
                       "no dive on the board to export (open and close one, or "
                       "run --dive-cycle)"))
        return

    # Newest by sequence, not by slot number: the export must be the dive the
    # bench most recently made, and the FIFO says which one that is.
    slot = newest[0]
    try:
        with urllib.request.urlopen(f"http://{host}/dive/{slot}.csv", timeout=10) as r:
            http_rows = [l.strip() for l in r.read().decode(errors="replace").split("\n")
                         if l.strip()]
    except Exception as e:                                        # noqa: BLE001
        ser.close()
        checks.append(("dive rows identical on both transports", False,
                       f"GET /dive/{slot}.csv: {type(e).__name__}: {e}"))
        return

    ser.write(f"LOG EXPORT {slot}\r\n".encode())
    ser.flush()
    uart_rows, events, end = [], 0, time.time() + 4.0
    while time.time() < end:
        l = ser.readline().decode(errors="replace").strip()
        if l.startswith(("DIVE,", "S,", "M,")):
            uart_rows.append(l)
        elif l.startswith("E,"):
            events += 1
    comparable_http = [l for l in http_rows if not l.startswith("E,")]
    same = comparable_http == uart_rows and len(uart_rows) > 1
    checks.append(("dive rows identical on both transports", same,
                   f"slot {slot}: {len(uart_rows)} DIVE/S/M rows on UART2 == "
                   f"{len(comparable_http)} over HTTP; {events} E, rows on the "
                   f"wire not compared (live events share the shape)"))
    if not same:
        for a, b in zip(comparable_http, uart_rows):
            if a != b:
                print(f"      first difference:\n        http: {a}\n        uart: {b}")
                break

    # The identity row, graded against its own epoch rather than against a
    # demand that every dive be dated. `clock-unset` is the honest field when
    # the dive started with no clock — see grade_dive_identity for why a check
    # that insists on a date catches nothing and fails dives that lied in no
    # way; the insistence belongs where the probe controls the clock.
    head_row = next((l for l in http_rows if l.startswith("DIVE,")), "")
    checks.extend(grade_dive_identity(head_row))
    if head_row and len(head_row.split(",")) > 2 and head_row.split(",")[2] == "0":
        print("  note: the newest dive on this board started with no clock — its "
              "date field is honestly `clock-unset`. --dive-cycle dates the dive "
              "it makes; this phase only grades what the firmware stored.")
    ser.close()


# ---- the dive lock on the web export (docs/HANDSET_PROTOCOL.md §5) ----------

def export_lock_words():
    """The refusal's words and HTTP code, READ out of the header that owns them.

    A bench tool that retypes a protocol sentence is how a tool ends up grading a
    sentence the board no longer says — this repo has found that shape twice (the
    settings table, the FLAGS pills). `src/comms/export_lock.h` is the owner of
    both transports' refusal, so the tool asks it. `test/test_exportlock` grades
    the same join on the host; this is the copy that runs against a live board.
    """
    path = Path(__file__).resolve().parents[1] / "src/comms/export_lock.h"
    try:
        src = path.read_text()
    except OSError as e:
        return None, None, f"cannot read {path}: {e}"
    m = re.search(r'Decision\{true,\s*"([^"]+)",\s*(\d+)\}', src)
    if not m:
        return None, None, (f"{path} no longer carries the Decision{{true, ...}} "
                            f"literal this reads — the rule moved")
    return m.group(1), int(m.group(2)), ""


def grade_export_lock(slot, surface, attempts, closed_ok, after, words, status):
    """Pure grading: (code, rows) at the surface, the attempts made while the dive
    was open (ms, code or None, body), whether DIVE END was acknowledged, and the
    code after it. Split out so the lying captures in --selftest can grade it
    without a board, a dive, or a race."""
    code, rows = surface
    checks = [(
        "a closed dive still downloads (the lock must not close the case that matters)",
        code == 200 and any(l.startswith("DIVE,") for l in rows),
        f"GET /dive/{slot}.csv -> {code}, {len(rows)} rows at the surface")]

    answered = [a for a in attempts if a[1] is not None]
    if not answered:
        # Three-state on purpose. "The AP was already down" is not a pass: the
        # radio teardown lands ~0.6 s after DIVE START, so a run that never lands
        # a request inside that window proved nothing about the route.
        checks.append(("an open dive refuses the web export", None,
                       f"not evaluated: no request was answered within "
                       f"{len(attempts)} attempts after DIVE START — the radio was "
                       f"already down; catch the window by starting the dive on "
                       f"UART2 and asking immediately"))
    else:
        wrong = [a for a in answered if a[1] != status]
        checks.append((
            "an open dive refuses the web export", not wrong,
            f"{len(answered)} answered attempt(s) inside the window: "
            + ", ".join(f"+{a[0]}ms {a[1]}" for a in answered)
            + ("" if not wrong else
               f" — {len(wrong)} of them were NOT refused: a mid-dive read of the "
               f"flash the live dive file is being written to")))
        mismatched = [a for a in answered if a[1] == status and a[2].strip() != words]
        checks.append((
            "the refusal says the handset's sentence, not a web-only one",
            not mismatched,
            f"expected {words!r} from export_lock.h; got "
            + ", ".join(repr(a[2].strip()[:48]) for a in answered[:3])
            + ("" if not mismatched else
               " — a client on either transport should learn the same fact")) )

    checks.append(("the dive closes and the export works again",
                   bool(closed_ok) and after == 200,
                   f"DIVE END ack={bool(closed_ok)}, then GET /dive/{slot}.csv -> {after}"))
    return checks


def export_lock_window(host, handset, checks):
    """Race the web export against the radio teardown, and grade what comes back.

    `DIVE START` takes the AP down, so the usual answer to "can a mid-dive export
    be witnessed on metal" is no. It can, narrowly: the dive gate flips before the
    radio action is applied (cmd_router.cpp::startDive posts the dive and only
    then raises ACT_WIFI), so a station associated at the edge is answered for a
    few hundred milliseconds. Measured on this bench 2026-11-28: 409 at +73, +146
    and +237 ms, then the AP stopped answering by +638 ms
    (logs/race_dive_exportlock_20261128.log).

    The dive is opened over UART2 rather than over the socket, because the socket
    is what the teardown kills. It is closed again here, and the close is graded.
    """
    import urllib.error
    import urllib.request

    words, status, why = export_lock_words()
    if words is None:
        checks.append(("the web export carries the same refusal as the handset",
                       False, why))
        return

    def get_csv(slot, timeout=0.4):
        try:
            with urllib.request.urlopen(f"http://{host}/dive/{slot}.csv",
                                        timeout=timeout) as r:
                return r.status, r.read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")
        except Exception:                                         # noqa: BLE001
            return None, ""

    ser = open_quiet(handset)
    time.sleep(1.2)
    ser.reset_input_buffer()
    ser.write(b"\r\n")            # flush the controller's line buffer, not ours
    ser.flush()
    time.sleep(0.3)
    ser.reset_input_buffer()

    def cmd(line, window=2.0):
        ser.write(f"{line}\r\n".encode())
        ser.flush()
        end, seen = time.monotonic() + window, []
        while time.monotonic() < end:
            l = ser.readline().decode(errors="replace").strip()
            if l.startswith(("OK", "ERR")):
                seen.append(l)
                break
        return seen

    # A dive left open by an earlier run would make DIVE START answer `ERR dive
    # active` and the whole race measure nothing. At the surface this answers
    # `ERR no dive`, which is also the state this leg requires to begin.
    closed_first = cmd("DIVE END")

    ser.write(b"LOG LIST\r\n")
    ser.flush()
    dives, end = [], time.monotonic() + 2.5
    while time.monotonic() < end:
        l = ser.readline().decode(errors="replace").strip()
        if l.startswith("L,"):
            dives.extend(parse_log_list([l]))
    newest = newest_dive(dives)
    if newest is None:
        ser.close()
        checks.append((f"a closed dive still downloads (the lock must not close the "
                       f"case that matters)", None,
                       "no dive on the board to ask for — run --dive-cycle first"))
        return
    slot = newest[0]

    surface_code, surface_body = get_csv(slot, timeout=10.0)
    surface_rows = [l.strip() for l in surface_body.split("\n") if l.strip()]

    t0 = time.monotonic()
    started = cmd("DIVE START", window=3.0)
    print(f"  DIVE START over UART2 -> {started} (surface first: "
          f"GET /dive/{slot}.csv -> {surface_code})")
    attempts = []
    while time.monotonic() - t0 < 2.0:
        code, body = get_csv(slot)
        ms = int((time.monotonic() - t0) * 1000)
        attempts.append((ms, code, body if code is not None else ""))
        print(f"  +{ms:5d} ms  GET /dive/{slot}.csv -> {code}"
              + (f" {body.strip()[:48]!r}" if code == status else ""))
        if code is None:
            break                 # the AP is gone: no further attempt can land

    ended = cmd("DIVE END", window=3.0)
    after_code, _b = get_csv(slot, timeout=10.0)
    print(f"  DIVE END -> {ended}, then GET /dive/{slot}.csv -> {after_code}")
    checks.extend(grade_export_lock(
        slot, (surface_code, surface_rows), attempts,
        any(l.startswith("OK") for l in ended), after_code, words, status))
    if closed_first and any(l.startswith("OK") for l in closed_first):
        checks.append(("the leg started from the surface", False,
                       "DIVE END was acknowledged, so a dive was already open when "
                       "this leg began: the 'open dive' half of this run is not the "
                       "dive this leg opened"))
    ser.close()


def selftest_surface():
    """The surface-log grader, graded. The interesting lie is the one this tool
    told itself: a stale id vocabulary, correct firmware, and a FAIL line that
    blamed the board."""
    tbl = {7: "cal_air", 13: "pre_dive_pass", 16: "pre_dive_fail",
           17: "continuity_restored", 18: "continuity_lost"}
    honest = (b"SURFACE,1,3,23,25\n"
              b"R,23,1795709294,2026-11-26T16:08:14Z,18,continuity_lost,1,0,0,0,0,0,0\n"
              b"R,24,1795709294,2026-11-26T16:08:15Z,16,pre_dive_fail,3,0,0,0,0,0,0\n"
              b"R,25,0,clock-unset,99,id99,0,0,0,0,0,0,0\n")
    unlabelled = honest.replace(b",18,continuity_lost,", b",18,id18,")
    invented = honest.replace(b",18,continuity_lost,", b",18,battery_ok,")
    old_trio = {7: "cal_air", 13: "pre_dive_pass", 16: "pre_dive_fail"}

    def bad(checks):
        return [c[0] for c in checks if c[1] is not True]

    live, why = surface_id_names()
    out = [
        ("the reader finds the firmware's named ids (no hand-typed list)",
         bool(live) and len(live) >= 4, why or f"{sorted(live or {})}"),
        ("a correctly labelled append-only id is not a failure",
         not bad(grade_surface_body(honest, tbl)), bad(grade_surface_body(honest, tbl))),
        ("the stale three-id table this tool used to carry reddens — the witnessed bug",
         bool(bad(grade_surface_body(honest, old_trio))),
         bad(grade_surface_body(honest, old_trio))),
        ("an id the firmware names, rendered as `id<n>`, reddens",
         bool(bad(grade_surface_body(unlabelled, tbl))), bad(grade_surface_body(unlabelled, tbl))),
        ("a name the firmware never gives reddens",
         bool(bad(grade_surface_body(invented, tbl))), bad(grade_surface_body(invented, tbl))),
        ("an empty vocabulary is caught, not treated as 'nothing to check'",
         bool(bad(grade_surface_body(honest, {}))), bad(grade_surface_body(honest, {}))),
    ]
    return out


def selftest_export_lock():
    """The lock's grader, graded on captures that lie. Without these the leg is a
    print: a run that caught no window, accepted a mid-dive read, or answered with
    a sentence nobody published would still look like a pass."""
    W, S = "export locked in dive", 409
    good = grade_export_lock(
        3, (200, ["DIVE,3,1795894610,3,3,2026-11-28T19:36:50Z"]),
        [(73, S, W), (146, S, W)], True, 200, W, S)
    rows200 = grade_export_lock(
        3, (200, ["DIVE,3,1,0,0,clock-unset"]),
        [(80, 200, "DIVE,3,1,0,0,clock-unset")], True, 200, W, S)
    rew = grade_export_lock(
        3, (200, ["DIVE,3,1,0,0,clock-unset"]),
        [(80, S, "dive in progress")], True, 200, W, S)
    silent = grade_export_lock(
        3, (200, ["DIVE,3,1,0,0,clock-unset"]),
        [(40, None, "")], True, 200, W, S)
    stuck = grade_export_lock(
        3, (200, ["DIVE,3,1,0,0,clock-unset"]),
        [(80, S, W)], False, 409, W, S)
    surface_dead = grade_export_lock(
        3, (503, []), [(80, S, W)], True, 200, W, S)

    def bad(checks):
        return [c[0] for c in checks if c[1] is not True]

    out = []
    out.append(("the honest capture grades green", not bad(good), bad(good)))
    out.append(("a mid-dive 200 reddens the lock check (the read of a live file)",
                bool(bad(rows200)), bad(rows200)))
    out.append(("a reworded refusal reddens the vocabulary check",
                bool(bad(rew)), bad(rew)))
    out.append(("a run that caught no window is NOT a pass",
                any(c[1] is None for c in silent) and not any(c[1] is False for c in silent),
                f"{[c[1] for c in silent]}"))
    out.append(("a dive that never closed reddens the last check",
                bool(bad(stuck)), bad(stuck)))
    out.append(("a surface export that fails is reported, not hidden by the lock",
                bool(bad(surface_dead)), bad(surface_dead)))
    return out


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              timeout=25).stdout.strip()
    except Exception as e:                                        # noqa: BLE001
        return f"{type(e).__name__}"


def http_code(host, timeout=4.0):
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://{host}/", timeout=timeout) as r:
            return r.getcode()
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:                                             # noqa: BLE001
        return None


def ap_broadcasting():
    """True/False if a SCAN can see the AP, None if no scan is available.

    Scanning is read-only. Connecting is not: the first version of this tool
    tried to bring a network connection up on the machine it runs on when the
    station did not rejoin after a dive. That is the operator's decision, and it
    assumed a connection profile this project knows nothing about - which broke
    the moment the operator's own setup replaced the one the tool had made up.
    """
    if sh("command -v nmcli") == "":
        return None
    out = sh("timeout 20 nmcli -f SSID dev wifi list --rescan yes 2>/dev/null")
    return "ESP-CCR" in out


def wifi_linked():
    """Station-side truth. Empty string when `iw` is unavailable: not connected
    and not observable are different things, and a check must not confuse them."""
    if sh("command -v iw") == "":
        return None
    return "Connected to" in sh("iw dev wlan0 link")


def uart_answer(port, cmd, want, tries=2):
    """Send on UART2 and return the matching reply, or None."""
    ser = open_quiet(port)
    try:
        time.sleep(1.0)
        ser.reset_input_buffer()
        ser.write(b"\r\n")            # flush any residue as its own line
        ser.flush()
        time.sleep(0.3)
        ser.reset_input_buffer()
        for _ in range(tries):
            sent = time.time()
            ser.write((cmd + "\r\n").encode())
            ser.flush()
            while time.time() - sent < 3.0:
                l = ser.readline().decode(errors="replace").strip()
                if not l:
                    continue
                if want is None or l.startswith(want):
                    return l
    finally:
        ser.close()
    return None


def dive_cycle(host, handset, checks):
    """DIVE START from the browser: the radio must actually go, and come back.

    This is the diver's real surface experience and nothing else on the bench
    covers it: radio_stress proves the state machine turns over, but only a
    joined station shows that a dive takes the network out from under a client
    and that the surface is reachable again afterwards. The dive has to be closed
    over UART2, because the web cannot close the dive that turned its own radio
    off - which is itself the point of the handset being the in-water transport.
    """
    if not handset:
        checks.append(("--dive-cycle needs --handset", False,
                       "the dive must be closed on the other transport"))
        return
    before_http, before_link = http_code(host), wifi_linked()
    checks.append(("baseline: surface reachable before the dive", before_http == 200,
                   f"http={before_http}, wifi_link={before_link}"))
    if before_http != 200:
        return

    # A surface client IS the time source (spec §3): the page the browser loads
    # posts the phone's clock on open — there is a page check that it does — and
    # a probe that drives the same dive lifecycle without posting one records an
    # undated dive and leaves it in the FIFO for the next reader to trip over.
    # So the probe does what the page does, and then holds the dive it creates
    # to that number: the only dive on this bench whose clock state is known at
    # dive time, which is what makes demanding a date fair.
    epoch = int(time.time())
    posted = uart_answer(handset, f"TIME SET {epoch}", want="OK")
    checks.append(("the probe posts the clock like the page does (TIME SET)",
                   bool(posted), f"UART2 answered {posted!r}, epoch {epoch}"))

    ws = Ws(host)
    ws.send("DIVE START")
    answer, marker, _u, _c = ws.lines_until_marker(limit=3.0)
    print(f"  DIVE START over the WebSocket -> {answer} marker={marker}")

    down_at, gone = None, False
    for i in range(12):
        time.sleep(0.5)
        up = http_code(host, 1.5)
        ln = wifi_linked()
        if up != 200 and (ln is False or ln is None):
            down_at, gone = 0.5 * (i + 1), True
            break
    checks.append(("DIVE START took the radio out from under the client", gone,
                   f"unreachable after {down_at}s" if gone
                   else "the AP was still serving 6 s after DIVE START"))

    died = True
    try:
        ws.lines_until_marker(limit=2.0)
    except Exception:                                             # noqa: BLE001
        died = True
    ws.close()
    checks.append(("the client's socket ends with the radio", died,
                   "read after the teardown raised"))

    closed = uart_answer(handset, "DIVE END", want="OK")
    checks.append(("the dive closes on the other transport",
                   bool(closed) and closed.startswith("OK"),
                   f"UART2 answered {closed!r}"))

    # The firmware side is what this proves. Whether the PC rejoins is the
    # operator's call, so a station that stays away is SKIP, not FAIL.
    broadcast, linked, code = None, wifi_linked(), None
    deadline = time.time() + 25
    while time.time() < deadline:
        broadcast = ap_broadcasting()
        linked = wifi_linked()
        if linked:
            code = http_code(host, 3.0)
            if code == 200:
                break
        time.sleep(1.5)
    checks.append(("the AP is broadcasting again after DIVE END", broadcast,
                   "scan sees it" if broadcast else
                   "no ESP-CCR network in a scan" if broadcast is False else
                   "no nmcli scan available"))
    if not linked:
        checks.append(("surface reachable again after DIVE END", None,
                       "station not linked: reconnecting it is the operator's "
                       "call, so not evaluated"))
        return
    checks.append(("surface reachable again after DIVE END", code == 200,
                   f"http={code}"))

    if code == 200:
        try:
            ws2 = Ws(host)
            ws2.send("GET SP2")
            a, m, _u, _c = ws2.lines_until_marker(limit=4.0)
            ws2.close()
            checks.append(("a fresh WebSocket works after the dive", bool(a) and bool(m),
                           f"{a} marker={m}"))
        except Exception as e:                                    # noqa: BLE001
            checks.append(("a fresh WebSocket works after the dive", False,
                           f"{type(e).__name__}: {e}"))

    # The dive this run just made, with the clock this run just posted: it must
    # be dated, and its identity row must render the epoch it stores (that
    # agreement is graded by grade_dive_identity on any row; what is added here
    # is the delta between the epoch we sent and the epoch the dive recorded —
    # DIVE START reads the clock at most a few seconds after TIME SET lands (0
    # if it lands in the same second), so a small delta is honest and anything
    # else is drift or a lost clock). One firmware bug this catches that the
    # agreement check cannot: a dive stamped at close rather than at start would
    # carry the END epoch — same shape, same agreement, minutes later than the
    # dive actually began (divelog.h:62 — the header epoch is the START's).
    if code == 200 and posted:
        import urllib.request
        newest = newest_dive(parse_log_list(uart_lines(handset, "LOG LIST", "L,")))
        head, stored = "", -1
        try:
            if newest is None:
                raise LookupError("LOG LIST answered no L, rows after the dive")
            with urllib.request.urlopen(f"http://{host}/dive/{newest[0]}.csv",
                                        timeout=10) as r:
                rows = [x.strip() for x in r.read().decode(errors="replace").split("\n")
                        if x.strip()]
            head = next((x for x in rows if x.startswith("DIVE,")), "")
            fields = head.split(",")
            if len(fields) > 2 and fields[2].isdigit():
                stored = int(fields[2])
        except Exception as e:                                    # noqa: BLE001
            checks.append(("the dive this run created carries the clock this run posted",
                           False, f"{type(e).__name__}: {e}"))
        else:
            checks.extend(grade_dive_identity(head))
            checks.append(("the dive this run created carries the clock this run posted",
                           epoch <= stored <= epoch + 5,
                           f"TIME SET {epoch}, then DIVE START; the dive recorded epoch "
                           f"{stored} — start-stamped dives sit 0..5 s behind the set; "
                           f"0/clock-unset means the dive is undated and anything "
                           f"larger means close-stamping or a lost clock ({stored})"))


def selftest_identity():
    """grade_dive_identity on known-good rows and rows that lie. No board, no
    ports: the grader is the thing under test.

    The two honest rows are this bench's real shapes — a dive stored with a
    clock (the one hw_accept --dive-persist closes after its TIME SET) and one
    stored without (EN is CHIP_PU here, so dives between an EN reset and the
    next TIME SET carry epoch 0 honestly). The lies are the ways the ISO field
    and the epoch come apart, plus the older five-field row.
    """
    cases = [
        ("epoch 0 with clock-unset is the honest undated dive",
         "DIVE,10,0,3,3,clock-unset", None),
        ("epoch 0 with a real date: a date was invented",
         "DIVE,10,0,3,3,2026-11-24T23:52:41Z", "was invented"),
        ("a set epoch rendered clock-unset: the file hides its own date",
         "DIVE,2,1795564361,3,3,clock-unset", "hides a date"),
        ("a date a minute off the epoch is not the same dive start",
         "DIVE,2,1795564361,3,3,2026-11-24T23:53:41Z", "not the same moment"),
        ("a truncated epoch would print a plausible 1970",
         "DIVE,2,1795564361,3,3,1970-01-01T00:00:00Z", "not the same moment"),
        ("the right epoch and the right date: nothing to say",
         "DIVE,2,1795564361,3,3,2026-11-24T23:52:41Z", None),
        ("a five-field row is older firmware, and is graded as shape",
         "DIVE,10,0,3,3", "shape"),
        ("a non-numeric epoch cannot be agreed with anything",
         "DIVE,10,x,3,3,clock-unset", "shape"),
        ("an identity row that is absent is not an empty row",
         "", "no DIVE, row"),
    ]
    out = []
    for name, row, want in cases:
        got = grade_dive_identity(row)
        texts = [f"{c[0]}: {c[2]}" for c in got if not c[1]]
        ok = (not texts) if want is None else any(want in t for t in texts)
        # A passing check whose detail accuses the row is its own defect: on the
        # bench the first version of the agreement check printed
        # `[PASS] ... — clock-unset hides a date the file already stores`, which
        # reads like the tool does not trust the line it just passed. The
        # explanation belongs only to failures.
        accused = [c[0] for c in got if c[1] and any(w in c[2] for w in
                     ("was invented", "hides a date", "not the same moment"))]
        ok = ok and not accused
        out.append((f"identity: {name}", ok,
                    f"expected a failure mentioning {want!r}, saw {texts}"
                    if not ok and want is not None else
                    f"unexpected failures: {texts}; accusations beside PASS: "
                    f"{accused}" if not ok else ""))

    # The newest-dive selection, on the FIFO contents that made the old grader
    # fail: `max(slot)` chose 10 — an undated dive three power cycles old — over
    # the dated dive this run closed in slot 2. The selection is graded because
    # it is a bug being fixed, and a fix with no lying case can silently return.
    fifo = [(2, 1795564361, 102), (1, 1795564074, 101), (10, 0, 100),
            (9, 1795561041, 99), (8, 1795560755, 98), (7, 0, 97),
            (6, 1795556362, 96), (5, 1795556075, 95), (4, 0, 94), (3, 1795554592, 93)]
    sel = newest_dive(fifo)
    out.append(("select: the newest dive is by sequence, not slot number",
                sel == fifo[0], f"want slot 2 (seq 102), got {sel}"))
    out.append(("select: a pre-seq controller falls back to slot order, not to seq order",
                newest_dive([(2, 1795564361, 0), (10, 0, 0)]) == (10, 0, 0),
                "every seq zero must pick the slot-order fallback — max-by-seq on a "
                "tie silently returns whatever row was parsed first"))
    out.append(("select: no dives is None, not a crash or a fabricated pick",
                newest_dive([]) is None, f"got {newest_dive([])!r}"))
    out.append(("select: parse_log_list reads seq 0 as a missing field, not as dive zero",
                parse_log_list(["L,4,1795554306", "L,9,0,97"]) == [(4, 1795554306, 0), (9, 0, 97)],
                str(parse_log_list(["L,4,1795554306", "L,9,0,97"]))))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.4.1")
    ap.add_argument("--handset", default=None,
                    help="UART2 adapter/bridge port, for the cross-transport check")
    ap.add_argument("--no-dns", action="store_true")
    ap.add_argument("--dive-cycle", action="store_true",
                    help="open a dive from the WebSocket and prove the radio goes "
                         "down under the client and comes back (needs --handset: "
                         "the web cannot close the dive that switched it off)")
    ap.add_argument("--export-lock", action="store_true",
                    help="race GET /dive/<n>.csv against the dive's radio teardown: "
                         "an open dive must refuse with the handset's own sentence, "
                         "and the same URL must answer rows again at the surface")
    ap.add_argument("--compare-window", type=float, default=WEB_WINDOW_S,
                    help="seconds each command's web window is given to show its "
                         "answer marker. Shrink it to witness the lost-window path "
                         "on metal: pairs that miss their marker must come out NOT "
                         "EVALUATED, one per lost window, never as a red on the "
                         "commands after it")
    ap.add_argument("--compare-retries", type=int, default=1,
                    help="how many extra times to ask a command whose answer "
                         "window lost its boundary (the link, not the firmware). "
                         "Safe for this table: every entry is a read or a refusal, "
                         "and the one write re-writes the value it reads back")
    ap.add_argument("--selftest", action="store_true",
                    help="grade the dive identity-row grader on known-good and "
                         "lying rows; no board, no ports, no network")
    args = ap.parse_args()

    if args.selftest:
        fails = 0
        for name, ok_, detail in [*selftest_identity(), *selftest_scrub(),
                                  *selftest_page(), *selftest_surface(),
                                  *selftest_export_lock(), *selftest_compare(),
                                  *selftest_memory()]:
            print(f"  [{'PASS' if ok_ else 'FAIL'}] {name}"
                  + ("" if ok_ else f": {detail}"))
            fails += 0 if ok_ else 1
        print(f"\n{fails} failure(s)")
        return 1 if fails else 0

    out = []
    print(f"--- HTTP {args.host}")
    checks, page, got = http_probe(args.host, out)
    print("\n".join(out))
    # Bytes, not characters: the page is UTF-8 and carries multi-byte characters
    # (ppO₂, →), so `len(page)` on the decoded text reads 25 642 as 25 640 and the
    # line below contradicts the byte-identity check two lines later.
    # And if '/' never came back at all (board mid-reboot is the usual cause),
    # say NOTHING here — the check list below already carries the fetch failure
    # as a FAIL line; crashing the summary with a KeyError hides that line and
    # turns a reportable condition into a traceback (seen 2026-11-26, probing a
    # board that was still coming up after its flash).
    if "/" in got:
        print(f"  page size {len(got['/'])} bytes, "
              f"{page.count(chr(10))} lines")
    for name, ok, detail in checks:
        print(f"  [{mark(ok)}] {name}: {detail}")

    if not args.no_dns:
        print("--- captive DNS")
        dns_checks = dns_probe(args.host)
        for name, ok, detail in dns_checks:
            print(f"  [{mark(ok)}] {name}: {detail}")
        checks += dns_checks

    print("--- WebSocket /ws")
    ws_checks = ws_probe(args.host)
    for name, ok, detail in ws_checks:
        print(f"  [{mark(ok)}] {name}\n      {detail}")
    checks += ws_checks

    if args.handset:
        print(f"--- each command twice, back to back: WebSocket then UART2 "
              f"({args.handset})")
        compare_transports(args.host, args.handset, MATRIX, checks,
                             retries=args.compare_retries,
                             web_s=args.compare_window)
        print("--- dive export: handset LOG EXPORT vs web /dive/<n>.csv")
        before = len(checks)
        dive_row_equality(args.host, args.handset, checks)
        for name, ok, detail in checks[before:]:
            print(f"  [{mark(ok)}] {name}: {detail}")

    if args.dive_cycle:
        print(f"--- dive cycle from the browser ({args.host})")
        before = len(checks)
        dive_cycle(args.host, args.handset, checks)
        for name, ok, detail in checks[before:]:
            print(f"  [{mark(ok)}] {name}" + (f": {detail}" if detail else ""))

    if args.export_lock:
        # Last, on purpose: --dive-cycle has by then left a dated, closed dive for
        # this leg to ask for, and the surface is back up to answer it.
        print(f"--- the dive lock on GET /dive/<n>.csv ({args.host})")
        before = len(checks)
        if not args.handset:
            checks.append(("--export-lock needs --handset", False,
                           "the dive must open on UART2: the socket this leg asks "
                           "over is the thing the teardown kills"))
        else:
            export_lock_window(args.host, args.handset, checks)
        for name, ok, detail in checks[before:]:
            print(f"  [{mark(ok)}] {name}" + (f": {detail}" if detail else ""))

    routes, slot_routes, unmatched = refusals_in(checks)
    if routes or slot_routes or unmatched:
        # A refused web export, and what the board says about the memory that
        # refused it, in one window (docs/REVIEW.md §1 P12). Asked over the
        # handset transport: the web transport is the one that just said it had no
        # memory, and the handset port costs no console reset.
        print("\n--- the export refusals this run saw, and the memory behind them "
              "(§1 P12)")
        heap_line, heap_err = (ask_heap(args.handset) if args.handset
                               else (None, "no --handset port: no transport left to "
                                           "ask the memory question on"))
        if heap_line:
            print(f"      GET HEAP -> {heap_err or heap_line}")
        mem = grade_export_refusal_memory(routes, slot_routes, unmatched, heap_line,
                                          heap_err, FIRMWARE_EXPORT_BLOCK)
        for name, ok_, detail in mem:
            print(f"  [{mark(ok_)}] {name}: {detail}")
        checks += mem

    bad = [c for c in checks if c[1] is False]
    skipped = [c for c in checks if c[1] is None]
    print(f"\n{len(checks)} checks, {len(bad)} failure(s), "
          f"{len(skipped)} not evaluated")
    for name, _, detail in bad:
        print(f"  !! {name}: {detail}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
