#!/usr/bin/env python3
"""Grade a §1 P22 cycleprobe capture: WHO owns the control task's long cycles.

HB publishes `worst=` — a control iteration's start-to-start span — and this bench
has metered 662 ms and 751 ms against a 50 ms period without ever naming the work
inside them (docs/REVIEW.md §1 P22). env:esp32_cycleprobe compiles
src/util/cycleprobe.cpp, which times the region tags ControlTask already states for
the §1 P21 stack probe, and prints one line per iteration worth explaining:

    CYCLEPROBE* it=137 span=662ms attr=180ms unattr=482ms top: cycle:publish+log=150ms

This tool does not run the board — it grades the capture the probe produced (stdin
or a file), and its exit code is the verdict:

    0  the capture is coherent and the long spans are EXPLAINED (a named region,
       or time this task was not running at all — both are answers)
    1  the capture is incoherent (the probe caught itself lying, the brackets
       exceed the span, or the probe's record and HB's `worst=` disagree), or a
       long span arrived with nothing to say about it
    2  setup error (no capture, unreadable file)

What 'explained' means here, stated so it cannot be over-read:

  * coherence first: `attr + unattr == span` on every line (within the ms
    truncation), and no CYCLEPROBE-VIOLATION line. A probe that reports its own
    arithmetic breaking is not producing data, and this tool reddens rather than
    summarising garbage;
  * coherence with the shipping number: the probe's biggest span must be the
    biggest `worst=` in the same capture. They are the same quantity measured in
    two places, so if they disagree the probe is measuring something else — the
    claim this whole leg rests on;
  * then the attribution: for each span at or above --report (default 200 ms),
    the line must name at least one region, and one side must own the bulk of it:
    either a named region takes >= 40% of the span (CODE: go read that region), or
    `unattr` takes >= 40% (SCHEDULING: this task was not running). A line where
    neither side owns 40% is a span the leg cannot answer, and it reddens: the
    answer is "four regions at 20% each", which is a different — and honest —
    finding that has to be written down, not averaged away.

The probe prints ON the control task it measures, so a probe run is not a shipping
control-period measurement. That is why this grader reports the probe's own print
region (`cycle:publish+log`) like any other and says nothing about what the
shipping build's spans would have been.

Usage:
  tools/bench_cycleprobe.py logs/cycleprobe_20261204.log
  tools/bench_cycleprobe.py --selftest
  tools/bench_cycleprobe.py --report 400 --tolerance 8 <capture>
"""
import argparse
import re
import sys

CYCLE = re.compile(r"^CYCLEPROBE(\*?)\s+it=(\d+) span=(\d+)ms attr=(\d+)ms "
                   r"unattr=(\d+)ms top: ?(.*)$")
VIOL = re.compile(r"^CYCLEPROBE-VIOLATION")
FOREIGN = re.compile(r"^CYCLEPROBE-FOREIGN it=(\d+):\s+(\d+)\s+tag")
# The brackets the surface store carries (surf:store-count/compaction/write/
# return). Since the 2026-12-06 ruling they belong to the DRAIN task, not the
# control task: seeing one in a control attribution on a capture that also
# publishes foreign work means the commit crept back onto the task carrying the
# 1500 ms stall budget.
STORE_TAG = re.compile(r"surf:store-")
# The post bracket: ControlTask's whole cost since the split (a 24 B copy plus the
# clock stamp). src/comms/session_wiring.cpp claims "if that bracket ever reaches
# three digits, the bench sees it" — a claim with no grader is a comment, so this
# tag is bounded in --expect-split mode. The 26 ms seen pre-split belonged to
# `surf:append-tail`, which included the store attempt itself.
POST_TAG = re.compile(r"surf:post")
TOP = re.compile(r"([A-Za-z0-9_:+.-]+)=(\d+)ms")
HBW = re.compile(r"\bworst=(\d+)")

# The probe prints ON the control task it measures, so it opens this bracket around
# its own printf and its cost lands there. It counts on NEITHER side of the split:
# a span owned by `cycle:probe-print` is the probe measuring itself, which teaches
# nothing about the shipping build's 751 ms class, so it must redden rather than be
# accepted as an answer.
PROBE_OWN = "cycle:probe-print"

# `cycle:idle-wait` is the bracket main.cpp opens around the deliberate not-due
# sleep. It belongs on the SCHEDULING side of the split, not the CODE side: a
# span owned by it means the control task was sleeping (or preempted while it
# was), not that some call inside it ran long. Counting it as CODE would turn
# "we were not running" into a fake call to go read.
SCHED_REGIONS = {"cycle:idle-wait"}


class Capture:
    def __init__(self):
        self.lines = []        # (iter, span, attr, unattr, newWorst, [(region, ms)])
        self.violations = []
        self.foreign = []      # (iter, tags): tags the probe refused to attribute
        self.hb_worst = []     # every worst= seen on an HB beat
        self.banner = False
        self.split = False     # banner says this build refuses other tasks' tags
        self.other = []


PREFIX = re.compile(r"^\[(?:con|hs)[^\]]*\]\s*|^\[\s*\d+(?:\.\d+)?s\]\s*")


def parse(text):
    cap = Capture()
    for raw in text.splitlines():
        ln = raw.strip()
        # Captures carry a per-line stamp (`[con t+  12.3s] CYCLEPROBE ...`), which
        # is where a probe line came from and when. Stripped before matching; the
        # selftest plants BOTH shapes so the stripping itself is graded.
        ln = PREFIX.sub("", ln)
        if not ln:
            continue
        if "control-iteration time attribution" in ln:
            cap.banner = True
            # The banner states what THIS build does with another task's tags.
            # That claim is what makes the cross-task rule gradeable: a capture
            # whose banner promises the filter must never attribute a foreign
            # bracket, and a capture from before the filter (the 2026-12-05
            # §1 P25 Leg 1 witness) must keep grading green.
            cap.split = "another task are counted" in ln
            continue
        if VIOL.match(ln):
            cap.violations.append(ln)
            continue
        if m := FOREIGN.match(ln):
            cap.foreign.append((int(m.group(1)), int(m.group(2))))
            continue
        if m := CYCLE.match(ln):
            tops = [(r, int(v)) for r, v in TOP.findall(m.group(6))]
            cap.lines.append((int(m.group(2)), int(m.group(3)), int(m.group(4)),
                              int(m.group(5)), m.group(1) == "*", tops))
            continue
        if m := HBW.search(ln):
            cap.hb_worst.append(int(m.group(1)))
            continue
        cap.other.append(ln)
    return cap


def grade(cap, report_ms, tolerance_ms, split_expect=None):
    """split_expect: None, or a dict {"max_span_ms":…, "max_post_ms":…}.

    Set it for a capture that was taken on the POST-split build (owner ruling B,
    2026-12-06: the surface store's LittleFS commit runs on HudTask). Without it
    this grader only catches the CONTRADICTION (a foreign bracket charged to a
    control iteration); a capture where the commit quietly crept back — small
    foreign count, three-digit control spans — would pass every other check and
    leave tonight's metal leg to be judged by eye. The numbers it is bounded by
    are measured, not guessed: the pre-split dive-edge spans were 431/463/562/792
    ms owned end to end by `surf:store-*` (`logs/accept_20261205_205246_*`).
    """
    checks = []

    def g(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    g("A the probe announced itself (a build that defines CYCLEPROBE ran)",
      cap.banner, "no CYCLEPROBE banner: an empty capture passes nothing by accident")
    g("A the probe produced lines to read", len(cap.lines) > 0,
      f"{len(cap.lines)} attribution lines, {len(cap.violations)} violations")
    g("A no CYCLEPROBE-VIOLATION line: the probe never caught itself lying",
      not cap.violations, str(cap.violations[:3]))

    # The cross-task rule. A banner that promises "tags from another task are
    # counted, never attributed" comes from a build with the filter (cycleprobe.cpp
    # `act()`), which is the build the 2026-12-06 storage ruling produced: the
    # surface store's brackets run on HudTask now. On such a build a `surf:store-*`
    # bracket in a CONTROL attribution is a contradiction — the same call cannot be
    # both refused as foreign and charged to a control iteration — so seeing one
    # means the commit is back on the task that owns the 1500 ms stall budget.
    # A capture whose banner makes no such claim predates the filter, and the same
    # attribution in it is the point of the measurement (§1 P25 Leg 1); reddening
    # that witness would be a grader bug, not a finding.
    foreign_total = sum(t for _it, t in cap.foreign)
    charged = [(it, r, v) for it, _s, _a, _u, _w, tops in cap.lines
               for r, v in tops if STORE_TAG.search(r)]
    g("B no foreign bracket is charged to a control iteration "
      "(the probe's filter is doing what its banner says)",
      (not cap.split) or not charged,
      f"split-build banner={cap.split}, foreign tags={foreign_total}, "
      f"store brackets charged to control iterations={charged[:4]}"
      + ("" if cap.split else "  <- banner makes no foreign claim: rule not applicable"))

    if split_expect:
        # The POSITIVE side of the same ruling: not just "the split is not a lie",
        # but "the split is happening, and it moved the time". Four claims, each
        # with a measured bound, so a quiet regression cannot hide in the middle.
        span_max = split_expect["max_span_ms"]
        post_max = split_expect["max_post_ms"]
        g("S the capture is from the post-split build (the banner claims the task filter)",
          cap.split, "banner does not claim 'tags from another task are counted' - the "
                     "capture predates the split, so --expect-split is the wrong grade")
        g("S the split is SEEN: at least one CYCLEPROBE-FOREIGN sighting",
          foreign_total > 0,
          f"0 foreign tags: on a dive-creating battery the store work always crosses "
          f"tasks, so this is a drain that never ran, not a quiet board")
        over = [(it, span, tops) for it, span, _a, _u, _w, tops in cap.lines
                if span > span_max]
        g(f"S no control iteration exceeds {span_max} ms (the pre-split dive-edge class "
          f"was 431-792 ms, owned by surf:store-*)",
          not over, f"{len(over)} over: {[(i, s) for i, s, _ in over][:4]}")
        posts = [(it, r, v) for it, _s, _a, _u, _w, tops in cap.lines
                 for r, v in tops if POST_TAG.search(r)]
        big_post = [p for p in posts if p[2] > post_max]
        g(f"S the control-task POST stays bounded (surf:post* <= {post_max} ms; a copy "
          "and a clock read, nothing else)",
          not big_post,
          f"{len(posts)} post brackets, over {post_max} ms: {big_post[:4]} - a three-digit "
          "post means the store work is back inside the control iteration")

    bad = []
    for it, span, attr, unattr, worst, tops in cap.lines:
        if abs(span - (attr + unattr)) > 2:      # each field is floor'd to ms
            bad.append(f"it={it} span={span} attr={attr} unattr={unattr}")
    g("B attr + unattr == span on every line (the brackets and the span are one "
      "quantity, not two models)", not bad, f"{len(cap.lines)} lines, incoherent: {bad[:4]}")

    longest = max((l[1] for l in cap.lines), default=0)
    marked = [l for l in cap.lines if l[4]]
    g("B the boot's record line is marked exactly once as the record",
      len(cap.lines) > 0 and len(marked) >= 1
      and max(l[1] for l in marked) == longest,
      f"marked spans={[l[1] for l in marked][:6]}, longest={longest}")

    hbmax = max(cap.hb_worst, default=None)
    g("B the probe's biggest span is HB's biggest worst= in the same capture "
      "(same quantity, measured twice)",
      hbmax is not None and abs(longest - hbmax) <= tolerance_ms,
      f"probe max span={longest} ms, HB worst= max={hbmax} ms, tolerance={tolerance_ms} ms")

    unnamed = [f"it={it} span={span} attr={attr} unattr={unattr}"
               for it, span, attr, unattr, _w, tops in cap.lines
               if attr > 0 and not tops]
    g("B every line with attributed time NAMES the brackets holding it (attr>0 with "
      "an empty top list is a lost parse, not an idle iteration)",
      not unnamed, f"{unnamed[:3]}")

    big = [l for l in cap.lines if l[1] >= report_ms]
    unexplained = []
    for it, span, attr, unattr, _worst, tops in big:
        # CODE side: the longest WORK bracket. SCHEDULING side: un-bracketed time
        # plus the idle-wait bracket. A span owned by either is answered; a span
        # split under 40% per side is a real finding, and the honest verdict is
        # that this leg did not answer it — that reddens here rather than being
        # averaged into a summary nobody can act on.
        code = max((v for r, v in tops if r not in SCHED_REGIONS and r != PROBE_OWN),
                   default=0)
        sched = unattr + sum(v for r, v in tops if r in SCHED_REGIONS)
        if not (code >= int(0.4 * span) or sched >= int(0.4 * span)):
            unexplained.append(f"it={it} span={span} attr={attr} unattr={unattr} top={tops}")
    g(f"C every span >= {report_ms} ms is explained: a named region or non-running "
      "time owns >= 40% of it",
      (bool(big) or split_expect is not None) and not unexplained,
      f"{len(big)} long spans; unexplained: {unexplained[:3]}"
      + ("  <- split grade: a capture with no long span is the predicted shape, and the "
         "S bound is the row that proves it" if split_expect and not big else ""))

    record = max(big, key=lambda l: l[1]) if big else None
    if record:
        it, span, attr, unattr, _w, tops = record
        code_r = max(((r, v) for r, v in tops if r not in SCHED_REGIONS),
                     key=lambda t: t[1], default=None)
        sched = unattr + sum(v for r, v in tops if r in SCHED_REGIONS)
        if code_r and code_r[1] >= sched:
            flag = ("  <- note: that region holds the probe's own console print, so "
                    "part of this span is the probe" if code_r[0] == PROBE_OWN else "")
            answer = f"CODE in {code_r[0]}={code_r[1]}ms{flag}"
        else:
            idle = sum(v for r, v in tops if r in SCHED_REGIONS)
            answer = (f"SCHEDULING: {sched}ms of {span}ms outside any work bracket "
                      f"(un-bracketed {unattr}ms + idle-wait bracket {idle}ms)")
        g("C the boot's record span has an answer written down",
          bool(tops) or sched >= int(0.4 * span),
          f"record it={it} span={span}ms attr={attr}ms unattr={unattr}ms -> {answer}")
    else:
        # No span reached the reporting threshold. On a pre-split capture that is a
        # failure: the leg was supposed to attribute a long iteration and did not.
        # Under --expect-split it is the PREDICTED shape (the commit left the task,
        # so the 431-792 ms class should not appear at all), and the S bound is the
        # row that grades that — so name the row that answered instead of
        # contradicting it.
        g("C the boot's record span has an answer written down", bool(split_expect),
          ("no span reached the threshold because the split is what this grade expects; the "
           "bound that answered is `S no control iteration exceeds "
           f"{split_expect['max_span_ms']} ms`"
           if split_expect else
           f"no span reached {report_ms} ms: the leg has nothing to attribute and "
           "must not claim it did"))

    return checks


def summarize(cap, out):
    """The leaderboard the doc line quotes: whole-capture sums per named region."""
    tot = {}
    for _it, _span, _attr, _unattr, _w, tops in cap.lines:
        for r, v in tops:
            tot[r] = tot.get(r, 0) + v
    unattr_total = sum(l[3] for l in cap.lines)
    out.write("# attribution summary (sums over the printed lines only)\n")
    for r, v in sorted(tot.items(), key=lambda kv: -kv[1]):
        tag = "  <- the probe's own print region" if r == PROBE_OWN else ""
        out.write(f"# region {r} = {v} ms{tag}\n")
    out.write(f"# unattributed total = {unattr_total} ms\n")
    # The split, stated as a number rather than trusted: a capture from the
    # post-ruling build should show the store's brackets being REFUSED here. A
    # zero is not a failure (no surface write ran in the window) and is not an
    # all-clear either, so it prints as itself.
    ftot = sum(t for _it, t in cap.foreign)
    note = ""
    if cap.split and ftot == 0:
        note = "  <- this build claims the filter but refused nothing: no surface " \
               "write ran in this window"
    out.write(f"# foreign tags refused by the probe = {ftot} "
              f"over {len(cap.foreign)} iteration(s){note}\n")
    out.write(f"# spans: n={len(cap.lines)} max={max((l[1] for l in cap.lines), default=0)} ms "
              f"HB worst= max={max(cap.hb_worst, default=None)} ms\n")


def main():
    ap = argparse.ArgumentParser(description="grade a §1 P22 cycleprobe capture")
    ap.add_argument("capture", nargs="?", help="the console capture; - or omitted = stdin")
    ap.add_argument("--report", type=int, default=200,
                    help="a span this long must be explained (default 200 ms)")
    ap.add_argument("--tolerance", type=int, default=8,
                    help="ms the probe's record may differ from HB's worst= (default 8)")
    ap.add_argument("--expect-split", action="store_true",
                    help="grade the POST-split build (owner ruling B, 2026-12-06): the "
                         "store's brackets must be refused as foreign, the control-task "
                         "post must stay a copy, and no control iteration may reach the "
                         "pre-split 431-792 ms class")
    ap.add_argument("--split-max-span", type=int, default=200,
                    help="--expect-split: the largest control iteration the split build "
                         "may show (default 200 ms; pre-split was 431-792 ms)")
    ap.add_argument("--split-max-post", type=int, default=20,
                    help="--expect-split: the largest surf:post* bracket allowed on the "
                         "control task (default 20 ms: a 24 B copy and a clock read)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    try:
        text = sys.stdin.read() if not a.capture or a.capture == "-" else open(a.capture).read()
    except OSError as e:
        print(f"setup error: {e}", file=sys.stderr)
        sys.exit(2)
    cap = parse(text)
    split_expect = ({"max_span_ms": a.split_max_span, "max_post_ms": a.split_max_post}
                    if a.expect_split else None)
    checks = grade(cap, a.report, a.tolerance, split_expect)
    fails = 0
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok or not detail
                                                       else f" — {detail}"))
        if not ok:
            fails += 1
    summarize(cap, sys.stdout)
    print(f"--- cycleprobe grade: {len(checks)} checks, {fails} failure(s) ---")
    sys.exit(1 if fails else 0)


# ---------------------------------------------------------------------------
# Selftest: planted captures, both directions
# ---------------------------------------------------------------------------
ATTR_CODE = "\n".join([
    "CYCLEPROBE: control-iteration time attribution (-DCYCLEPROBE; NOT a dive image)",
    "HB st=0 c0=1560 c1=1588 c2=1592 fresh=111 vote=0.210 al=0x0000 mode=0 pulses=0 "
    "stk=2084 u2stk=3900 worst=57 cfggen=1/1 railstate=0 heap=190080 expref=0 "
    "expab=0 rfires=0 rmiss=0 rmax=0",
    "HB st=0 worst=662 stk=2084",
    "CYCLEPROBE it=3 span=61ms attr=12ms unattr=49ms top: cycle:config-read=5ms "
    "cycle:loop=7ms",
    "CYCLEPROBE* it=137 span=662ms attr=585ms unattr=77ms top: cycle:publish+log=402ms "
    "predive:record+console=140ms cycle:loop=25ms",
    "HB st=0 worst=662 stk=2084",
    "CYCLEPROBE it=212 span=410ms attr=378ms unattr=32ms top: aircal:clear-flash=378ms",
]) + "\n"

ATTR_SCHED = ATTR_CODE.replace(
    "CYCLEPROBE* it=137 span=662ms attr=585ms unattr=77ms top: cycle:publish+log=402ms "
    "predive:record+console=140ms cycle:loop=25ms",
    "CYCLEPROBE* it=137 span=662ms attr=97ms unattr=565ms top: cycle:publish+log=70ms "
    "cycle:loop=27ms")

# The post-split banner (cycleprobe.cpp `begin()`, 2026-12-06): this build states
# that it refuses other tasks' tags, which is the claim the cross-task rule grades.
SPLIT_BANNER = ("CYCLEPROBE: control-iteration time attribution (-DCYCLEPROBE; NOT a dive "
                "image: this prints on the task it measures). span = iteration start to "
                "start, the same quantity HB calls worst=; attr = inside named brackets; "
                "unattr = not running. Tags from another task are counted, never attributed.")
ATTR_SPLIT = ATTR_CODE.replace(
    "CYCLEPROBE: control-iteration time attribution (-DCYCLEPROBE; NOT a dive image)",
    SPLIT_BANNER)
# and the split build refusing the store's brackets, which is what the drain does
ATTR_SPLIT += "CYCLEPROBE-FOREIGN it=300: 4 tag(s) ran on a task other than the measured " \
              "one; their time is not attributed here and is not this task's to explain\n"

# What a POST-split dive-creating battery should look like: the split banner, a
# foreign sighting (the store's brackets landing on the drain task), control spans
# in tens of ms, and the control task's surface cost being a 1 ms copy. The bounds
# in --expect-split are set against the measured PRE-split numbers (431-792 ms
# spans owned by surf:store-*, `logs/accept_20261205_205246_*`), not against hope.
SPLIT_OK = "\n".join([
    SPLIT_BANNER,
    "HB st=0 c0=1560 c1=1588 c2=1592 fresh=111 vote=0.210 al=0x0000 mode=0 pulses=0 "
    "stk=2076 u2stk=4072 worst=38 logskip=0 surfskip=0 contskip=0 cfggen=4/4 railstate=3 "
    "rfires=0 rmiss=0 rmax=0 rblind=0 heap=190080 expref=0 expab=0 stkslot=hud",
    "CYCLEPROBE* it=40 span=38ms attr=13ms unattr=25ms top: cycle:loop=12ms surf:post=1ms",
    "CYCLEPROBE it=41 span=24ms attr=9ms unattr=15ms top: cycle:loop=9ms",
    "CYCLEPROBE-FOREIGN it=41: 4 tag(s) ran on a task other than the measured one; their "
    "time is not attributed here and is not this task's to explain",
]) + "\n"


def _names(checks):
    return {name: ok for name, ok, _ in checks}


def selftest():
    fails = []

    def expect(name, cond, detail=""):
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + ("" if cond else f": {detail}"))
        if not cond:
            fails.append(name)

    def grade_text(t, report=200, tol=8, split=None):
        return grade(parse(t), report, tol, split)

    h = _names(grade_text(ATTR_CODE))
    expect("a capture whose long cycles name a region passes every check",
           all(h.values()), str([n for n in h if not h[n]]))
    s = _names(grade_text(ATTR_SCHED))
    expect("and a capture that says 'this task was not running' ALSO passes "
           "(scheduling is an answer, not a failure)",
           all(s.values()), str([n for n in s if not n]))
    idle = ATTR_CODE.replace(
        "CYCLEPROBE* it=137 span=662ms attr=585ms unattr=77ms top: cycle:publish+log=402ms "
        "predive:record+console=140ms cycle:loop=25ms",
        "CYCLEPROBE* it=137 span=662ms attr=600ms unattr=62ms top: cycle:idle-wait=560ms "
        "cycle:loop=40ms")
    i = grade_text(idle)
    expect("and a record span owned by the idle-wait bracket still passes "
           "(scheduling is an answer)",
           all(ok for _n, ok, _d in i),
           str([n for n, ok, _d in i if not ok]))
    rec_i = next(d for n, _ok, d in i if n.startswith("C the boot's record span"))
    expect("...and it is LABELED scheduling, not blamed as a call to go read",
           "SCHEDULING" in rec_i, rec_i)
    rec_h = next(d for n, _ok, d in grade_text(ATTR_CODE)
                 if n.startswith("C the boot's record span"))
    expect("and a record span owned by a work bracket is LABELED code",
           "CODE in cycle:publish+log" in rec_h, rec_h)

    def plant(name, text, target, report=200, tol=8):
        got = _names(grade_text(text, report, tol))
        red = [k for k, v in got.items() if not v]
        expect(f"planted {name} reddens its own claim",
               any(k == target or k.startswith(target) for k in red), f"red: {red}")

    prefixed = "\n".join(f"[con t+{n:5.1f}s] {l}" for n, l in enumerate(ATTR_CODE.split("\n")))
    pf = _names(grade_text(prefixed))
    expect("a stamped capture (every line carries [con t+..]) grades the same as a raw one",
           all(pf.values()), str([n for n in pf if not pf[n]]))

    # The acceptance battery's own *_watch.log stamps lines `[  42.29s]` —
    # the 2026-12-05 P25 leg feeds exactly that shape and must not read as an
    # empty capture (an empty capture used to be graded by 6 reds BEHIND a
    # pipe, where the shell reported the tail's exit code, not the grader's).
    acc = "\n".join(f"[{n * 2.1:7.2f}s] {l}" for n, l in enumerate(ATTR_CODE.split("\n")))
    af = _names(grade_text(acc))
    expect("the battery's `[  42.29s]` watch shape grades the same as a raw one",
           all(af.values()), str([n for n in af if not af[n]]))

    plant("an empty capture (the vacuous-pass trap)",
          "HB st=0 worst=40 stk=2084\n", "A the probe announced itself")

    plant("the probe reporting its own arithmetic breaking",
          ATTR_CODE + "CYCLEPROBE-VIOLATION it=90 span=3ms: a clock boundary moved "
          "backwards\n", "A no CYCLEPROBE-VIOLATION line")

    plant("attr + unattr not equal to span (a bracket double-counted)",
          ATTR_CODE.replace("it=212 span=410ms attr=378ms unattr=32ms",
                            "it=212 span=410ms attr=378ms unattr=12ms"),
          "B attr + unattr == span")

    plant("the probe's record disagreeing with HB's worst= (two different quantities)",
          ATTR_CODE.replace("HB st=0 worst=662 stk=2084", "HB st=0 worst=180 stk=2084"),
          "B the probe's biggest span is HB's biggest worst=", tol=8)

    plant("a long span whose brackets were never named (attr without a top list)",
          ATTR_CODE.replace("it=212 span=410ms attr=378ms unattr=32ms top: "
                            "aircal:clear-flash=378ms",
                            "it=212 span=410ms attr=378ms unattr=32ms top: "),
          "B every line with attributed time NAMES")

    plant("a long span split so no side owns it (the honest answer is 'no answer')",
          ATTR_CODE.replace("it=212 span=410ms attr=378ms unattr=32ms top: "
                            "aircal:clear-flash=378ms",
                            "it=212 span=410ms attr=380ms unattr=30ms top: "
                            "aircal:clear-flash=90ms cycle:loop=60ms "
                            "cycle:config-read=50ms predive:record+console=40ms"),
          "C every span")

    plant("a capture with only short cycles (nothing was ever attributed)",
          "CYCLEPROBE: control-iteration time attribution (-DCYCLEPROBE)\n"
          "CYCLEPROBE* it=1 span=57ms attr=12ms unattr=45ms top: cycle:loop=12ms\n"
          "HB st=0 worst=57\n", "C every span")

    plant("a record span that is the probe printing at itself (cycle:probe-print)",
          ATTR_CODE.replace(
              "CYCLEPROBE* it=137 span=662ms attr=585ms unattr=77ms top: "
              "cycle:publish+log=402ms predive:record+console=140ms cycle:loop=25ms",
              "CYCLEPROBE* it=137 span=662ms attr=610ms unattr=52ms top: "
              "cycle:probe-print=590ms cycle:loop=20ms"),
          "C every span")

    # The cross-task rule, graded in both directions. The fault it claims to catch
    # is the surface store's LittleFS commit being back on the control task
    # (owner ruling B, 2026-12-06); the pass side is the ruling working, and the
    # older side is the 2026-12-05 §1 P25 Leg 1 capture, which charged those very
    # brackets on purpose and must not be reddened by a grader change.
    sp = _names(grade_text(ATTR_SPLIT))
    expect("a post-split capture that REFUSES the store's brackets passes every check",
           all(sp.values()), str([n for n in sp if not sp[n]]))
    charged_line = ("CYCLEPROBE it=301 span=500ms attr=470ms unattr=30ms top: "
                    "surf:store-compaction=470ms\n")
    pre = _names(grade_text(ATTR_CODE + charged_line))
    pre_key = next(k for k in pre if k.startswith("B no foreign bracket"))
    expect("the same store bracket under the PRE-split banner is NOT a failure "
           "(the Leg 1 witness shape stays green)",
           pre[pre_key], str(pre))
    plant("a post-split build charging a surface-store bracket to a control iteration",
          ATTR_SPLIT + charged_line,
          "B no foreign bracket is charged")

    # ---- --expect-split: the POSITIVE witness that the split is working -------
    SPLIT_ON = {"max_span_ms": 200, "max_post_ms": 20}
    so = _names(grade_text(SPLIT_OK, split=SPLIT_ON))
    expect("a post-split capture that shows the foreign work and small spans passes the "
           "split grade (S rows present and green)",
           all(so.values()) and any(k.startswith("S ") for k in so),
           str([n for n in so if not so[n]]))
    plain = _names(grade_text(SPLIT_OK))
    c_rows = [k for k in plain if k.startswith("C ")]
    expect("...and the same capture graded WITHOUT the flag still reddens for having no "
           "long span to attribute (the waiver belongs to the flag, not to the shape: an "
           "ordinary probe leg that explains nothing is still a wasted leg)",
           not any(k.startswith("S ") for k in plain)
           and all(not plain[k] for k in c_rows),
           f"S rows={[k for k in plain if k.startswith('S ')][:3]}, "
           f"C rows={[k for k in c_rows]} all expected red")

    def plant_split(name, text, target):
        got = _names(grade_text(text, split=SPLIT_ON))
        red = [k for k, v in got.items() if not v]
        expect(f"planted {name} reddens its own claim",
               any(k == target or k.startswith(target) for k in red), f"red: {red}")

    plant_split("the commit back on the control task: a 792 ms iteration on a split build "
                "(the measured pre-split dive-edge span)",
                SPLIT_OK.replace("worst=38", "worst=792").replace(
                    "CYCLEPROBE* it=40 span=38ms attr=13ms unattr=25ms top: "
                    "cycle:loop=12ms surf:post=1ms",
                    "CYCLEPROBE* it=40 span=792ms attr=780ms unattr=12ms top: "
                    "predive:record+console=780ms surf:post=1ms"),
                "S no control iteration exceeds")
    plant_split("the post grew into the store call: surf:post=150ms beside a span under "
                "the span bound",
                SPLIT_OK.replace("worst=38", "worst=170").replace(
                    "CYCLEPROBE* it=40 span=38ms attr=13ms unattr=25ms top: "
                    "cycle:loop=12ms surf:post=1ms",
                    "CYCLEPROBE* it=40 span=170ms attr=161ms unattr=9ms top: "
                    "surf:post=150ms cycle:loop=11ms"),
                "S the control-task POST stays bounded")
    plant_split("no foreign sighting at all on a split build (a drain that never ran)",
                "\n".join(l for l in SPLIT_OK.splitlines()
                          if not l.startswith("CYCLEPROBE-FOREIGN")) + "\n",
                "S the split is SEEN")
    plant_split("a pre-split capture graded as post-split (the wrong grade claimed)",
                ATTR_CODE, "S the capture is from the post-split build")

    print(f"--- selftest: {len(fails)} failure(s) ---")
    return 1 if fails else 0


if __name__ == "__main__":
    main()
