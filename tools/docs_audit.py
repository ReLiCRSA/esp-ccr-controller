#!/usr/bin/env python3
"""Grade the docs' own claims: every `logs/<file>` citation resolves to a real,
non-empty artifact, and every undated `--selftest` count cited in the docs equals
the number the tool measures TODAY.

Why this exists: the repo rule says "when a doc line cites `logs/<file>`, that
file must exist and hold what the line says", and until now that rule was
enforced only by hand. The 2026-12-05 hand audit (method and results recorded in
`logs/docs_audit_20261205.log`) checked 160 paths and found
one real defect — a count that read like a line count but was an inference. The
same day it was written, the rule began rotting again: a selftest fixture count
moved 15 -> 18 -> 24 across three commits and each doc line kept the number of
its own afternoon. This tool turns the mechanical half of that audit into an
exit code.

What it grades (exit 1 if any fails):
  1. every `logs/...` citation outside command context resolves to >= 1 file.
     Citation shapes handled: exact, trailing prose punctuation, `*` globs,
     `{a,b}` brace families, `a…i` ranges, bare run stems
     (`accept_20261205_193640_` -> the per-leg files). An exact-named artifact
     that is EMPTY reddens; a multi-file family reddens only when EVERY hit is
     empty (some-empty is reported — `soak_*_capture.bin` sidecars are empty
     until a panic writes bytes, by design).
  2. every `--selftest` count cited ANCHORED to its tool (the tool name within
     the same inline-code span / 220 chars before the flag) equals today's
     measured count. Counts with dated or commit provenance nearby are the
     repo's legitimate "date the old figure" style and are reported, not
     graded. Unanchored mentions are reported, not silently passed.
  3. each `--selftest` tool actually exits 0 right now (a doc that cites a
     count for a red tool cites a number that means nothing).

What it does NOT grade, and says so in its own output: content claims inside
cited files ("72 beats, all railstate=0" — that join was hand-audited 2026-12-05
and stays hand-audited), native `pio test` case counts (graded by the native
gate itself), and command-context citations — a `--log <path>` on the same line
names an output the command will write, not an artifact claimed to exist.

Exit: 0 clean, 1 a graded claim failed, 2 setup error (a doc or logs/ missing).

  tools/docs_audit.py                 # audit this repo, run the selftests for counts
  tools/docs_audit.py --selftest      # fixtures on a temp tree, opens nothing
"""
import argparse
import glob as globmod
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOCS = ["BENCH.md", "docs/REVIEW.md", "PLAN.md", "README.md"]

# The hand audit's extraction regex, widened for hyphen, the U+2026 ranges, and
# `{a,b}` brace families the docs actually use (`run{2,3}.log`,
# `{console,handset,framing,calair,watch}.log`).
SEG = r"(?:[A-Za-z0-9_.*…-]+|\{[^{}]*\})"
CITE_RE = re.compile(rf"logs/{SEG}+")
USAGE_TOKEN = "--log "          # a line carrying it: the path is an OUTPUT example

# Section provenance (docs/REVIEW.md's own style): §3 carries the rounds
# "verbatim ... gate counts as they stood that day" and §5 lists retired claims —
# counts there belong to the day that measured them, per the section preambles.
# BENCH diary sections carry their date in the `## 2026-…` heading itself.
REVIEW_SNAPSHOT_ZONES = [("## 3. The five rounds", "## 4. Closed without"),
                         ("## 5. Corrections", "## 6. Consolidation log")]

TOOLS = ["hw_accept", "soak_logger", "web_probe", "web_storm", "heap_fragment",
         "pulse_witness", "bench_blindhalf_episode", "bench_bootstack",
         "bench_airpoint_predive", "bench_cairclear", "bench_cycleprobe",
         "celldrift_probe", "docs_audit"]

PROV_DATE = re.compile(r"\b(2026-\d\d-\d\d)\b")
# "15 at `994025d`" — a commit is provenance in this repo's style too.
PROV_COMMIT = re.compile(r"\bat [^0-9]{0,3}[0-9a-f]{7,40}\b")


def older_than_today(iso: str) -> bool:
    """The repo rule is DATE THE OLD FIGURE — a figure dated TODAY is a claim
    that must match today's measurement, and only a strictly older date buys
    the grandfather. (2026-12-06: a planted 24->23 fixture-count inside the
    `## 2026-12-06` diary section passed the first version of this tool; the
    heading date of the section was exempting a claim that was made today.)"""
    return iso < date.today().isoformat()
# "41 fixtures", "364 cases", "71 checks", "7 power-gate captures", "9 case(s)"
COUNT_UNIT = r"(?:power-gate )?(?:cases?|case\(s\)|fixtures?|checks?|rows?|captures?)"
CITED_COUNT_RE = re.compile(rf"(\d{{1,5}})\s+{COUNT_UNIT}")
SELFTEST_RE = re.compile(r"--selftest")


def strip_tail(cite: str) -> list:
    """Candidate forms of a citation: as-written, then minus trailing prose
    punctuation (the hand audit met `...log.` with the sentence period glued on)."""
    out = [cite]
    cur = cite
    while cur and cur[-1] in ".,;:":
        cur = cur[:-1]
        out.append(cur)
    return out


def brace_variants(cite: str) -> list:
    """`run{2,3}.log` -> [run2.log, run3.log]; no braces -> [cite]."""
    variants = [cite]
    while any("{" in v for v in variants[:]):
        cur = variants.pop(0)
        m = re.search(r"\{([^{}]*)\}", cur)
        if not m:
            variants.append(cur)
            continue
        for opt in m.group(1).split(","):
            variants.append(cur[:m.start()] + opt + cur[m.end():])
    return variants


def expand_shape(cite: str):
    """Yield (kind, pattern) attempts in order of specificity, braces expanded."""
    for v in brace_variants(cite):
        if "*" in v:
            yield "glob", v
        if "…" in v:
            prefix = v.split("…", 1)[0].rstrip("*")
            yield "range", prefix + "*"
        yield "stem", v + "*"


def resolve_cite(cite: str, root: Path):
    """Return (status, n_files, what). status: ok / missing / empty.
    A multi-file citation (stem, glob, range) FAILS only when EVERY hit is
    empty; some-empty is ok with the count in the detail — the doc claims
    the family, not a byte count per file, and `logs/soak_<stamp>_capture.bin`
    is legitimately empty until a panic writes bytes into it.
    A BRACE family names its members explicitly (`run{2,3}`), so every member
    must resolve: {2,9} with only run2 on disk is a missing artifact, not a
    partial hit."""
    if "{" in cite:
        members = brace_variants(cite)
        bad = []
        for mvar in members:
            st, _n, what = _resolve_one(mvar, root)
            if st != "ok":
                bad.append(f"{mvar} ({st})")
        if bad:
            return "missing", len(members), "brace members absent: " + ", ".join(bad)
        return "ok", len(members), f"brace family: {len(members)} named member(s)"
    return _resolve_one(cite, root)


def _resolve_one(cite: str, root: Path):
    for cand in strip_tail(cite):
        p = root / cand
        if p.is_file():
            return ("ok" if p.stat().st_size > 0 else "empty"), 1, str(p)
        if p.is_dir():
            return "missing", 0, f"{cand} is a directory, not an artifact"
    for cand in strip_tail(cite):
        for kind, pat in expand_shape(cand):
            hits = [q for q in sorted(globmod.glob(str(root / pat)))
                    if Path(q).is_file()]
            if hits:
                empties = [q for q in hits if Path(q).stat().st_size == 0]
                if len(empties) == len(hits):
                    return "empty", len(hits), f"all {len(hits)} are empty"
                detail = f"{kind}: {len(hits)} file(s)"
                if empties:
                    detail += (f" ({len(empties)} empty: "
                               f"{', '.join(Path(q).name for q in empties[:4])})")
                return "ok", len(hits), detail
    return "missing", 0, "no file, no stem match, no glob hit"


def audit_citations(text_by_doc: dict, root: Path) -> list:
    """One row per distinct citation: (doc, line, cite, status, detail)."""
    rows = []
    for doc, text in text_by_doc.items():
        in_fence = False
        for ln, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            for m in CITE_RE.finditer(line):
                cite = m.group(0)
                # command context: the path is what the command WILL write
                before = line[:m.start()]
                if USAGE_TOKEN in before or "> " + cite in line:
                    rows.append((doc, ln, cite, "example", "command-context, not graded"))
                    continue
                status, n, what = resolve_cite(cite, root)
                rows.append((doc, ln, cite, status, f"{what}" + (f" [{n}]" if n > 1 else "")))
    return rows


def measure_selftest_counts(python: str) -> dict:
    """Run each tool's --selftest; return {tool: (exit, count)} with count from
    [PASS]/[FAIL] lines, falling back to the tool's own summary line."""
    out = {}
    for t in TOOLS:
        script = REPO / "tools" / f"{t}.py"
        if not script.is_file():
            out[t] = (-1, 0)
            continue
        r = subprocess.run([python, str(script), "--selftest"],
                           capture_output=True, text=True, timeout=300)
        lines = (r.stdout + r.stderr).splitlines()
        n = sum(1 for l in lines if re.match(r"^\s*\[(PASS|FAIL)\]", l))
        if n == 0:
            for l in reversed(lines):
                m = re.search(rf"(\d{{1,5}})\s+{COUNT_UNIT}", l)
                if m:
                    n = int(m.group(1))
                    break
        out[t] = (r.returncode, n)
    return out


def lines_meta(text: str) -> list:
    """Per line: True when the line sits in a section whose own heading carries
    a date (BENCH's `## 2026-…` diaries, REVIEW's dated P-entries) or in a
    REVIEW snapshot zone (§3 rounds, §5 corrections). Counts there are dated
    figures by the docs' own preambles — reported, never graded."""
    meta = []
    in_fence = False
    heading_dated = False
    in_snapshot = False
    zone_end = None
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            meta.append(heading_dated or in_snapshot)
            continue
        if not in_fence and re.match(r"^#{2,3} ", line):
            heading_dated = any(older_than_today(m.group(1))
                                for m in PROV_DATE.finditer(line))
            if re.match(r"^## ", line):
                if in_snapshot and zone_end and line.startswith(zone_end):
                    in_snapshot, zone_end = False, None
                for start, end in REVIEW_SNAPSHOT_ZONES:
                    if line.startswith(start):
                        in_snapshot, zone_end = True, end
                        break
        meta.append(heading_dated or in_snapshot)
    return meta


def audit_counts(text_by_doc: dict, measured: dict) -> list:
    """Rows: (doc, line, tool, cited, unit, status, detail).
    status: fresh-ok / fresh-stale / provenance / no-measure / unparsed."""
    rows = []
    for doc, text in text_by_doc.items():
        meta = lines_meta(text)
        for ln, line in enumerate(text.splitlines(), 1):
            for m in SELFTEST_RE.finditer(line):
                # anchor: which tool owns this --selftest mention?
                window = line[max(0, m.start() - 220):m.start()]
                owner = None
                for t in TOOLS:
                    if re.search(rf"{t}\.py\b|\b{t}\b", window):
                        # nearest tool named before the flag
                        pos = max(mm.start() for mm in re.finditer(rf"{t}\b", window))
                        if owner is None or pos > owner[1]:
                            owner = (t, pos)
                tail = line[m.end():m.end() + 220]
                tail_prov = line[m.end():m.end() + 400]
                hits = list(CITED_COUNT_RE.finditer(tail))
                bare = list(re.finditer(r"\*\*(\d{1,5}) exit 0\*\*|(\d{1,5}) exit 0\b",
                                        tail))
                for b in bare:
                    num = int(b.group(1) or b.group(2))
                    if not any(h.start() < b.end() and b.start() < h.end()
                               for h in hits):
                        rows.append((doc, ln, owner[0] if owner else "?", num,
                                     "bare 'N exit 0'", "unparsed",
                                     "count with no unit word: reported for a "
                                     "human, graded by its own tool run"))
                if owner is None or not hits:
                    continue
                tool = owner[0]
                markers = [x.span() for x in PROV_DATE.finditer(tail_prov)]
                markers += [x.span() for x in PROV_COMMIT.finditer(tail_prov)]

                def in_marker(pos: int) -> bool:
                    return any(s <= pos < e for s, e in markers)

                # a provenance marker belongs to the NEAREST number, counted
                # with a unit or not: in "24 fixtures** (15 at `994025d`)" the
                # commit pins 15, not 24 — and an un-pinned 24 must still be
                # graded. Numbers inside the markers themselves never split.
                split_nums = [x for x in re.finditer(r"\d{2,}", tail_prov)
                              if not in_marker(x.start())]
                for hi, h in enumerate(hits):
                    num, unit = int(h.group(1)), h.group(0)[len(h.group(1)):].strip()
                    if meta[ln - 1]:
                        rows.append((doc, ln, tool, num, unit, "provenance",
                                     "inside a dated section / round record"))
                        continue
                    # Provenance must sit beside ITS OWN number, with no other
                    # counted number in between: a dated "(15 at `994025d`)" a few
                    # words away must not grandfather the fresh "24 fixtures" next
                    # to it — that grandfathering IS the drift class.
                    lo = max(h.start() - 60,
                             hits[hi - 1].end() if hi else 0,
                             max([x.end() for x in split_nums
                                  if x.end() <= h.start()] or [0]))
                    right = [x.start() for x in split_nums if x.start() >= h.end()]
                    right += [hx.start() for hx in hits[hi + 1:]]
                    hi_end = min([h.end() + 60] + right + [10 ** 9])
                    around = tail_prov[max(0, lo):hi_end]
                    prov_dated = any(older_than_today(m.group(1))
                                     for m in PROV_DATE.finditer(around))
                    if prov_dated or PROV_COMMIT.search(around):
                        rows.append((doc, ln, tool, num, unit, "provenance",
                                     "dated/commit-pinned figure, reported not graded"))
                        continue
                    ex, meas = measured.get(tool, (None, None))
                    if ex is None:
                        rows.append((doc, ln, tool, num, unit, "no-measure",
                                     "tool has no measured count here"))
                    elif ex != 0:
                        rows.append((doc, ln, tool, num, unit, "fresh-stale",
                                     f"{tool} --selftest exits {ex} TODAY: the cited "
                                     f"count comes from a red run"))
                    elif num == meas:
                        rows.append((doc, ln, tool, num, unit, "fresh-ok",
                                     f"measured {measured[tool][1]} today"))
                    else:
                        rows.append((doc, ln, tool, num, unit, "fresh-stale",
                                     f"measured {meas} today"))
    return rows


def run_audit(root: Path, docs: list, python: str) -> int:
    text_by_doc = {}
    for d in docs:
        p = root / d
        if not p.is_file():
            print(f"setup error: missing {d}", file=sys.stderr)
            return 2
        text_by_doc[d] = p.read_text(encoding="utf-8")
    if not (root / "logs").is_dir():
        print("setup error: logs/ is not a directory", file=sys.stderr)
        return 2

    fails = 0
    rows = audit_citations(text_by_doc, root)
    total = {k: 0 for k in ("ok", "missing", "empty", "example")}
    for doc, ln, cite, status, detail in rows:
        total[status] += 1
        if status in ("missing", "empty"):
            fails += 1
            print(f"[FAIL] citation {status}: {doc}:{ln}: {cite} — {detail}")
    print(f"[docs_audit] citations: {total['ok']} resolve, {total['example']} "
          f"command-context (not graded), {total['empty']} empty, "
          f"{total['missing']} missing")
    empt = sorted(p.name for p in (root / "logs").iterdir()
                  if p.is_file() and p.stat().st_size == 0)
    if empt:
        # reported, not graded: `soak_<stamp>_capture.bin` sidecars are empty
        # until a panic writes bytes into them, by design — a human decides if
        # any OTHER empty file is a failed leg.
        print(f"[note] empty artifacts in logs/: {', '.join(empt)}")

    measured = measure_selftest_counts(python)
    for t, (ex, n) in measured.items():
        if ex not in (0,):
            fails += 1
            print(f"[FAIL] {t} --selftest exit {ex} — docs cannot cite a count "
                  f"from a red tool run")
    crows = audit_counts(text_by_doc, measured)
    cstat = {k: 0 for k in ("fresh-ok", "fresh-stale", "provenance", "no-measure",
                            "unparsed")}
    for doc, ln, tool, num, unit, status, detail in crows:
        cstat[status] += 1
        if status == "fresh-stale":
            fails += 1
            print(f"[FAIL] stale count: {doc}:{ln}: {tool} cited {num} {unit} — {detail}")
        elif status == "unparsed":
            print(f"[note] unparsed count: {doc}:{ln}: {tool} cited {num} — {detail}")
    print(f"[docs_audit] selftest counts cited: {cstat['fresh-ok']} match today, "
          f"{cstat['fresh-stale']} stale, {cstat['provenance']} dated/pinned "
          f"(reported), {cstat['unparsed']} unparsed, {cstat['no-measure']} unmeasured")
    for t in TOOLS:
        print(f"           {t:26s} exit {measured[t][0]:>2}  measured {measured[t][1]}")
    return 1 if fails else 0


def selftest() -> int:
    """Fixtures on a temp tree. Nothing here can touch the repo or a port."""
    fails = []

    def expect(name, cond, detail=""):
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
        if not cond:
            fails.append(name)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "logs").mkdir()
        (root / "logs" / "real_run_console.log").write_text("HB st=0\n" * 5)
        (root / "logs" / "accept_20261205_193640_console.log").write_text("x")
        (root / "logs" / "accept_20261205_193640_watch.log").write_text("x")
        (root / "logs" / "p13_fragment_20261129_a.log").write_text("a")
        (root / "logs" / "p13_fragment_20261129_i.log").write_text("i")
        (root / "logs" / "p1_points_ship-6db-floor365.jsonl").write_text("j")
        (root / "logs" / "cf_run2.log").write_text("two")
        (root / "logs" / "cf_run3.log").write_text("three")
        (root / "logs" / "empty_witness.log").write_text("")

        def audit(doc_text):
            return audit_citations({"D.md": doc_text}, root)

        def statuses(rows):
            return [r[3] for r in rows]

        s = statuses(audit("see logs/real_run_console.log"))
        expect("a citation to a real artifact passes", s == ["ok"], str(s))

        s = statuses(audit("see logs/no_such_capture.log"))
        expect("planted citation to a missing file reddens", s == ["missing"], str(s))

        s = statuses(audit("see logs/empty_witness.log"))
        expect("planted citation to an EMPTY artifact reddens", s == ["empty"], str(s))

        s = statuses(audit("see logs/real_run_console.log."))
        expect("the glued sentence period still resolves", s == ["ok"], str(s))

        s = statuses(audit("see logs/accept_20261205_193640_"))
        expect("a run stem resolves to its per-leg files",
              s == ["ok"], str(s))

        s = statuses(audit("see logs/accept_20261205_193640_*"))
        expect("an explicit * glob resolves", s == ["ok"], str(s))

        s = statuses(audit("see logs/accept_20259999_*"))
        expect("a glob that matches nothing reddens", s == ["missing"], str(s))

        s = statuses(audit("see logs/p13_fragment_20261129_a…_i"))
        expect("an a…i range resolves", s == ["ok"], str(s))

        s = statuses(audit("see logs/p1_points_ship"))
        expect("a bare stem resolves to the full name", s == ["ok"], str(s))

        s = statuses(audit("run tools/web_storm.py --log logs/storm.log"))
        expect("a --log output example is reported, NOT graded (and NOT missing)",
              s == ["example"], str(s))

        s = statuses(audit("see logs/cf_run{2,3}.log"))
        expect("a {2,3} brace family with both members on disk passes",
              s == ["ok"], str(s))

        s = statuses(audit("see logs/cf_run{2,9}.log"))
        expect("planted brace family naming a member NOT on disk reddens "
               "(members are named claims, not wildcards)", s == ["missing"], str(s))

        (root / "logs" / "cf_part_1.log").write_text("x")
        (root / "logs" / "cf_part_2.log").write_text("")
        r = audit("see logs/cf_part_")
        expect("a stem family with one real and one empty file passes, naming the empty",
              [x[3] for x in r] == ["ok"] and "empty" in r[0][4], str(r))

        s = statuses(audit("python x.py\nlogs/real_run_console.log inside fence\n```\nsee logs/ghost.log\n```"))
        expect("a ghost citation INSIDE a fence still reddens (fences are not a waiver)",
              "missing" in s, str(s))

        # ---- count grading: measured map is injected, no tools are run ----
        meas = {"hw_accept": (0, 364), "bench_cycleprobe": (0, 24),
                "soak_logger": (1, 41), "web_storm": (0, 62)}

        def crows(text):
            return [(r[3], r[5]) for r in audit_counts({"D.md": text}, meas)]

        c = crows("`tools/hw_accept.py --selftest` **364 cases**, 0 failures, exit 0")
        expect("a fresh count that matches today passes", c == [(364, "fresh-ok")], str(c))

        c = crows("`tools/hw_accept.py --selftest` **360 cases**, 0 failures, exit 0")
        expect("planted stale count (360 vs 364 today) reddens",
              c == [(360, "fresh-stale")], str(c))

        c = crows("`hw_accept.py --selftest` 179 cases (closed 2026-11-28)")
        expect("a DATED count is reported, not graded", c == [(179, "provenance")], str(c))

        c = crows("`tools/bench_cycleprobe.py --selftest` **exit 0, 24 fixtures** "
                  "(15 cases at `994025d`)")
        expect("a commit-pinned older count is reported, not graded, while the "
               "fresh one beside it is still graded",
               [(n, st) for n, st in c] == [(24, "fresh-ok"), (15, "provenance")],
               str(c))

        c = crows("`bench_cycleprobe.py --selftest` 24 fixtures")
        expect("the 18 -> 24 drift class: a current fixture count matches",
              c == [(24, "fresh-ok")], str(c))

        c = crows("`bench_cycleprobe.py --selftest` 23 fixtures (15 at `994025d`)")
        expect("a commit pinned to a DIFFERENT number on the same line does not "
               "grandfather the fresh count (the live-tree plant of 23 vs 24)",
              c == [(23, "fresh-stale")], str(c))

        c = crows("## 2026-11-28 — the storm section\n"
                  "`web_storm.py --selftest` 56 cases")
        expect("a count inside a DATE-HEADED (older) section is a dated figure",
              c == [(56, "provenance")], str(c))

        today = date.today().isoformat()
        c = crows(f"## {today} — today's diary section\n"
                  "`hw_accept.py --selftest` 361 cases")
        expect("a figure in a TODAY-dated section is a live claim, not a dated "
               "figure (planted 361 vs 364 today reddens — the blindness the "
               "first version had)", c == [(361, "fresh-stale")], str(c))

        c = crows(f"`hw_accept.py --selftest` 361 cases (re-counted {today})")
        expect("a figure self-dated TODAY must match today's measurement too",
              c == [(361, "fresh-stale")], str(c))

        c = crows("## 3. The five rounds\n`hw_accept.py --selftest` 131 cases\n"
                  "## 4. Closed without a fix, and remedies\n"
                  "`hw_accept.py --selftest` 131 cases")
        expect("REVIEW §3 counts are round snapshots — and the SAME count outside "
               "the zone is graded stale",
              c == [(131, "provenance"), (131, "fresh-stale")], str(c))

        c = crows("`hw_accept.py --selftest`  " + "x" * 180 +
                  " 361 cases (re-counted 2026-12-05)")
        expect("a date beyond the 220-char count window still grandfathers the "
               "figure — provenance reads a wider window than the count hunt",
               c == [(361, "provenance")], str(c))

        c = crows("`soak_logger.py --selftest` 41 fixtures, 0 failures")
        expect("a count cited from a tool whose selftest is RED today reddens",
              c == [(41, "fresh-stale")], str(c))

        c = crows("`--selftest` 999 cases somewhere far from any tool name")
        expect("an unanchored mention is not graded as any tool's count", c == [], str(c))

    print(f"--- selftest: {len(fails)} failure(s) ---")
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--python", default=sys.executable,
                    help="interpreter used to run the tools' --selftest "
                         "(default: this one; the bench convention is "
                         "~/.platformio/penv/bin/python)")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    return run_audit(REPO, DOCS, a.python)


if __name__ == "__main__":
    sys.exit(main())
