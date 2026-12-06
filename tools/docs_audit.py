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

# The docs are also a runbook: they name the exact commands a bench day runs. So
# every `--flag` written next to a `tools/<name>.py` has to be a flag that tool
# takes — a rotted flag costs a fumbled step inside the one metal window a day
# allows. Flags of OTHER programs quoted on the same line are foreign and are
# listed here with the reason, never silently ignored.
TOOL_CITE_RE = re.compile(r"tools/([a-z0-9_]+)\.py")
FLAG_RE = re.compile(r"(?<![\w-])--([a-z][a-z0-9-]*)")
# A line marked `<!-- audit-quoted: … -->` QUOTES a broken command as mutation
# evidence rather than prescribing it. The marker has to say why, is counted in the
# summary so it cannot quietly multiply, and excuses only this pass — citations and
# counts are still graded on a marked line. (2026-12-06: the tool reddened on its
# own section, which describes the planted typo flag it exists to catch.)
QUOTED_RE = re.compile(r"<!--\s*audit-quoted:\s*[^>]+-->")

FOREIGN_FLAGS = {              # another program's flag, quoted by the docs
    "upload-port",             # `pio run -t upload --upload-port …`
}

# Section provenance (docs/REVIEW.md's own style): §3 carries the rounds
# "verbatim ... gate counts as they stood that day" and §5 lists retired claims —
# counts there belong to the day that measured them, per the section preambles.
# BENCH diary sections carry their date in the `## 2026-…` heading itself.
REVIEW_SNAPSHOT_ZONES = [("## 3. The five rounds", "## 4. Closed without"),
                         ("## 5. Corrections", "## 6. Consolidation log")]

TOOLS = ["hw_accept", "soak_logger", "web_probe", "web_storm", "heap_fragment",
         "pulse_witness", "bench_blindhalf_episode", "bench_bootstack",
         "bench_airpoint_predive", "bench_cairclear", "bench_cycleprobe",
         "celldrift_probe", "hb_contract", "docs_audit"]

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


def measure_native_gate(pio: str, root: Path) -> dict:
    """`pio test -e native` and `-e native_o2`, each graded on exit code; returns
    {env: case count} read from the summary line. ~55 s, host-only."""
    per = {}
    for env in ("native", "native_o2"):
        try:
            p = subprocess.run([pio, "test", "-e", env], capture_output=True,
                               text=True, cwd=str(root), timeout=1200)
        except FileNotFoundError:
            print(f"[FAIL] {pio} not on PATH: --native cannot measure the host gate",
                  file=sys.stderr)
            return {}
        if p.returncode != 0:
            print(f"[FAIL] {pio} test -e {env} exit {p.returncode}: the gate is red, "
                  f"its case-count claims cannot be graded", file=sys.stderr)
            return {}
        m = re.search(r"(\d+) test cases: \1 succeeded", p.stdout)
        if not m:
            print(f"[FAIL] no case-count summary from -e {env}", file=sys.stderr)
            return {}
        per[env] = int(m.group(1))
    return per


def audit_native_claims(text_by_doc: dict, per_env: dict) -> list:
    """Rows for the OTHER drift class the 2026-12-06 audit found: the host gate's
    case count, cited as `pio test -e native …` claims. Graded only with
    --native, because measuring means running the gate. A cited count must equal
    one env's measured total or their sum (the docs quote both styles); the same
    provenance rules apply — an older date or commit pin beside the number, or a
    dated section, makes it a dated figure; a date equal to TODAY does not."""
    rows = []
    totals = set(per_env.values()) | {sum(per_env.values())}
    label = " + ".join(f"{e}={n}" for e, n in per_env.items())
    for doc, text in text_by_doc.items():
        meta = lines_meta(text)
        for ln, line in enumerate(text.splitlines(), 1):
            if "pio test -e native" not in line or "-f " in line:
                continue     # per-suite claims name a suite this pass cannot measure
            hits = list(re.finditer(r"\b(\d{2,5})\b\s*(?:cases|case\(s\)|PASSED)",
                                    line, re.IGNORECASE))
            if not hits:
                continue
            prov = [x.span() for x in PROV_DATE.finditer(line)]
            prov += [x.span() for x in PROV_COMMIT.finditer(line)]

            def in_prov(pos: int) -> bool:
                return any(s <= pos < e for s, e in prov)

            nums = [x for x in re.finditer(r"\d{2,}", line) if not in_prov(x.start())]
            for hi, h in enumerate(hits):
                num = int(h.group(1))
                if meta[ln - 1]:
                    rows.append((doc, ln, "pio test", num, "host gate",
                                 "provenance", "inside a dated section / round record"))
                    continue
                lo = max(h.start() - 60, hits[hi - 1].end() if hi else 0,
                         max([x.end() for x in nums if x.end() <= h.start()] or [0]))
                right = [x.start() for x in nums if x.start() >= h.end()]
                right += [hx.start() for hx in hits[hi + 1:]]
                around = line[max(0, lo):min(len(line),
                                            min([h.end() + 60] + right + [10 ** 9]))]
                if any(older_than_today(m.group(1)) for m in PROV_DATE.finditer(around)) \
                        or PROV_COMMIT.search(around):
                    rows.append((doc, ln, "pio test", num, "host gate", "provenance",
                                 "dated/commit-pinned figure, reported not graded"))
                    continue
                if num in totals:
                    rows.append((doc, ln, "pio test", num, "host gate", "fresh-ok",
                                 f"today: {label}, combined {sum(per_env.values())}"))
                else:
                    rows.append((doc, ln, "pio test", num, "host gate", "fresh-stale",
                                 f"today: {label}, combined "
                                 f"{sum(per_env.values())} — no match"))
    return rows


MISSING = object()


def measure_tool_helps(python: str, tools_cited: set, root: Path) -> dict:
    """{tool: help_text | MISSING | None}. MISSING = the docs name a tool that is
    not on disk; None = the tool exists but does not answer --help with exit 0
    (two bench tools here parse argv by hand), so its flags are REPORTED, never
    graded. Cheap: ~0.2 s each, host-only, no port."""
    out = {}
    for t in sorted(tools_cited):
        p = root / "tools" / f"{t}.py"
        if not p.is_file():
            out[t] = MISSING
            continue
        try:
            r = subprocess.run([python, str(p), "--help"], capture_output=True,
                               text=True, cwd=str(root), timeout=120)
        except Exception:
            out[t] = None
            continue
        out[t] = (r.stdout + r.stderr) if r.returncode == 0 else None
    return out


def audit_tool_flags(text_by_doc: dict, helps: dict) -> list:
    """Rows: (doc, line, tool, flag, status, detail). The docs are a bench day's
    runbook, so a flag they name must be one the tool takes: a rotted flag costs a
    fumbled step inside the one metal window the day allows. Attribution is per
    LINE: a flag passes if ANY tool named on that line documents it, deliberately
    the lenient direction, because prose names several tools per line."""
    rows = []
    for doc, text in text_by_doc.items():
        for ln, line in enumerate(text.splitlines(), 1):
            cited = sorted(set(TOOL_CITE_RE.findall(line)))
            flags = sorted(set(FLAG_RE.findall(line)))
            if not cited or not flags:
                continue
            if QUOTED_RE.search(line):
                rows.append((doc, ln, ",".join(cited), "(line)", "quoted",
                             "marked as a quoted plant: reported, not graded"))
                continue
            for t in cited:
                if helps.get(t) is MISSING:
                    rows.append((doc, ln, t, "(tool)", "missing-tool",
                                 "the docs name a tool that is not on disk"))
            # isinstance, not truthiness: the MISSING sentinel is an object() and
            # an object() is truthy — the first version of this line fed the
            # sentinel to `in` and died with a TypeError.
            have = [t for t in cited if isinstance(helps.get(t), str)]
            silent = [t for t in cited if helps.get(t) is None]
            for f in flags:
                if f in FOREIGN_FLAGS:
                    rows.append((doc, ln, ",".join(cited), f"--{f}", "foreign",
                                 "another program's flag, reported not graded"))
                    continue
                hit = next((t for t in have if f"--{f}" in helps[t]), None)
                if hit:
                    rows.append((doc, ln, hit, f"--{f}", "ok", ""))
                elif silent:
                    rows.append((doc, ln, ",".join(silent), f"--{f}", "ungradeable",
                                 "that tool answers no --help: reported for a human"))
                else:
                    rows.append((doc, ln, ",".join(cited), f"--{f}", "unknown-flag",
                                 "no tool named on this line documents that flag"))
    return rows


def flag_failures(rows: list) -> list:
    """The scoring decision, split out so a fixture can pin it: the first mutation
    battery found a weakening of THIS loop escaped the suite entirely, because the
    fixtures graded the rows and the run graded the statuses."""
    return [f"[FAIL] doc command {st}: {doc}:{ln}: {tool} {flag} — {detail}"
            for doc, ln, tool, flag, st, detail in rows
            if st in ("unknown-flag", "missing-tool")]


def run_audit(root: Path, docs: list, python: str, native: bool = False,
              pio: str = "pio") -> int:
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

    cited_tools = set()
    for text in text_by_doc.values():
        for line in text.splitlines():
            if QUOTED_RE.search(line):
                continue      # a quoted plant names nothing real: not a tool citation
            cited_tools |= set(TOOL_CITE_RE.findall(line))
    helps = measure_tool_helps(python, cited_tools, root)
    frows = audit_tool_flags(text_by_doc, helps)
    fstat = {k: 0 for k in ("ok", "unknown-flag", "missing-tool", "ungradeable",
                            "foreign", "quoted")}
    for doc, ln, tool, flag, status, detail in frows:
        fstat[status] += 1
    ffails = flag_failures(frows)
    fails += len(ffails)
    for line in ffails:
        print(line)
    for doc, ln, tool, flag, status, detail in frows:
        if status == "ungradeable":
            print(f"[note] flag not gradeable: {doc}:{ln}: {tool} {flag} — {detail}")
    print(f"[docs_audit] doc commands: {len(cited_tools)} tools cited, flags "
          f"{fstat['ok']} resolve, {fstat['unknown-flag']} unknown, "
          f"{fstat['missing-tool']} missing tools, {fstat['ungradeable']} "
          f"ungradeable (no --help), {fstat['foreign']} another program's, "
          f"{fstat['quoted']} quoted plants (marked)")

    if native:
        per = measure_native_gate(pio, root)
        if not per:
            fails += 1
        else:
            nrows_all = audit_native_claims(text_by_doc, per)
            nstat = {k: 0 for k in ("fresh-ok", "fresh-stale", "provenance")}
            for doc, ln, tool, num, unit, status, detail in nrows_all:
                nstat[status] += 1
                if status == "fresh-stale":
                    fails += 1
                    print(f"[FAIL] stale host-gate count: {doc}:{ln}: cited {num} "
                          f"{unit} — {detail}")
            print(f"[docs_audit] host-gate counts cited: {nstat['fresh-ok']} match "
                  f"today, {nstat['fresh-stale']} stale, {nstat['provenance']} "
                  f"dated/pinned (reported)")
            for e, n in per.items():
                print(f"           pio test -e {e:21s} exit  0  measured {n}")
    else:
        print("[note] host-gate case counts NOT graded this run — pass --native "
              "to measure `pio test -e native -e native_o2` and grade them")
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

        def grows(text):
            return [(int(r[3]), r[5]) for r in audit_native_claims(
                {"BENCH.md": text}, {"native": 568, "native_o2": 568})]

        c = grows("| `pio test -e native -e native_o2` | exit 0, 1136 cases PASSED |")
        expect("a combined host-gate count that matches today's gate is fine",
              c == [(1136, "fresh-ok")], str(c))

        c = grows("`pio test -e native` exit 0, 568 cases")
        expect("an env-scoped gate count is accepted too (the docs quote both "
               "styles)", c == [(568, "fresh-ok")], str(c))

        c = grows("| `pio test -e native -e native_o2` | **exit 0, 1284 cases "
                  "PASSED** (1266 at `994025d`; +7 gate cases) |")
        expect("the drift this audit actually found: an undated 1284 claim beside "
               "a commit-pinned figure — the live number is graded, the pinned one "
               "carries no unit word and is not reported",
               c == [(1284, "fresh-stale")], str(c))

        c = grows("`pio test -e native -e native_o2` 1284 cases (measured 2026-12-05)")
        expect("an OLDER date beside a gate count makes it a dated figure",
              c == [(1284, "provenance")], str(c))

        c = grows("## 2026-12-05 — the split\n`pio test -e native -e native_o2` "
                  "1284 cases")
        expect("a gate count inside an older dated section is a dated figure",
              c == [(1284, "provenance")], str(c))

        c = grows(f"`pio test -e native -e native_o2` 1284 cases (re-measured {date.today().isoformat()})")
        expect("a gate count dated TODAY is a live claim: it must match today's gate",
              c == [(1284, "fresh-stale")], str(c))

        def frows6(text, helps):
            return audit_tool_flags({"BENCH.md": text}, helps)

        def frows(text, helps):
            return [(r[3], r[4]) for r in frows6(text, helps)]

        c = frows("`tools/hw_accept.py --dive-persist --expect-web`",
                  {"hw_accept": "… --dive-persist … --expect-web …"})
        expect("a flag the named tool documents is fine",
               c == [("--dive-persist", "ok"), ("--expect-web", "ok")], str(c))

        c = frows("`tools/hw_accept.py --dive-persist2`",
                  {"hw_accept": "… --dive-persist …"})
        expect("a planted flag the tool does NOT take reddens: the runbook lies "
               "and the operator finds out in the one metal window",
               c == [("--dive-persist2", "unknown-flag")], str(c))

        c = frows("`tools/hw_accept.py --dive-persist`", {"hw_accept": None})
        expect("a tool that answers no --help: reported, not graded (never a "
               "silent pass and never a false red)",
               c == [("--dive-persist", "ungradeable")], str(c))

        c = frows("`tools/gone_tool.py --x`", {"gone_tool": MISSING})
        expect("the docs naming a tool that is not on disk reddens, twice over: "
               "the tool row and the flag it cannot document",
               c == [("(tool)", "missing-tool"), ("--x", "unknown-flag")], str(c))

        c = frows("`pio run -e esp32 -t upload --upload-port /dev/ttyUSB0` "
                  "then `tools/port_id.py`", {"port_id": "… --listen …"})
        expect("another program's flag on the same line is reported as foreign, "
               "not scored against our tool's help",
               c == [("--upload-port", "foreign")], str(c))

        c = frows("`tools/hw_accept.py --expext-web` <!-- audit-quoted: planted "                  "typo, mutation witness -->", {"hw_accept": "--dive-persist"})
        expect("a line MARKED as quoting a broken command is reported, not graded "               "(the alternative is the tool reddening on its own evidence log)",
               c == [("(line)", "quoted")], str(c))

        c = frows("`tools/hw_accept.py --expext-web` <!-- -->", {"hw_accept": "--x"})
        expect("a marker that does not say what it is excusing does NOT exempt the "               "line: an empty comment must not become a get-out",
               c == [("--expext-web", "unknown-flag")], str(c))

        bad = frows6("`tools/hw_accept.py --expext-web`", {"hw_accept": "--dive-persist"})
        expect("the STATUS becomes a FAIL: a typo'd flag in the runbook reddens "
               "the run, not just the row (this loop was once untested and a "
               "weakening of it escaped)", flag_failures(bad) != [], str(bad))
        good = frows6("`tools/hw_accept.py --dive-persist`",
                      {"hw_accept": "--dive-persist"})
        expect("a correct runbook line produces no failure",
               flag_failures(good) == [], str(good))

        c = grows("`pio test -e native -f test_cycleprobe` | exit 0, 16 cases |")
        expect("per-suite claims are not graded by the whole-gate measurement "
               "(a suite count belongs to its own run: absorbed into the gate "
               "pass, this 16 would read stale)", c == [], str(c))

    print(f"--- selftest: {len(fails)} failure(s) ---")
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--python", default=sys.executable,
                    help="interpreter used to run the tools' --selftest "
                         "(default: this one; the bench convention is "
                         "~/.platformio/penv/bin/python)")
    ap.add_argument("--native", action="store_true",
                    help="also measure `pio test -e native -e native_o2` (~55 s, "
                         "host-only) and grade the host-gate case counts the docs "
                         "cite; without it, those claims are not graded")
    ap.add_argument("--pio", default="pio", help="PlatformIO executable")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    return run_audit(REPO, DOCS, a.python, a.native, a.pio)


if __name__ == "__main__":
    sys.exit(main())
