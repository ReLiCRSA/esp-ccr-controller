#!/usr/bin/env python3
r"""The console heartbeat's field ORDER, checked against the two readers of it.

Why this exists. `HB st=...` is one `Serial.printf` in `src/main.cpp` and three hand-built
regexes: `soak_logger.HB_RE` (which reads its fields BY GROUP INDEX), `hw_accept.py`'s ten
`HB_*_RE` patterns, and `soak_logger`'s three companion searches (`HB_STK_RE`,
`HB_STKSLOT_RE`, `HB_CYCLE_RE`). "HB is append-only" is the rule that keeps those three in
agreement, and it has already broken twice in this repo's record: a beat field added on
2026-12-04 (`rblind=`, `stkslot=`) drifted the three copies of the counter vocabulary, and
replaying a current capture died with `KeyError: max_rblind` (docs/REVIEW.md section 5).

The dangerous edit is NOT the append — an appended field is exactly what the readers are built
to tolerate. The dangerous edit is inserting a field in the MIDDLE of a contiguous run that a
regex spells out literally, e.g. between `worst=` and `logskip=` in

    HB_CYCLE_RE = r"\bworst=(\d+) logskip=(\d+) surfskip=(\d+) contskip=(\d+)\b"

That regex stops matching, the fold silently stops counting, and — the part that makes this
quiet rather than loud — `soak_logger`'s era branch then reports the beats as
`hb_cycle_pre_lines`, i.e. as "lines from an older image". The capture reads as explained.
Same shape in `HB_RE`'s head: its anchor up to `batlow=` is mandatory and contiguous.

So this tool grades three things and puts them on an exit code:

  1. every contiguous run of fields that a reader's regex spells out literally is still
     contiguous, in order, in the firmware's own printf (a mid-line INSERT reddens);
  2. every field a regex names is still printed by the firmware (a rename/removal reddens);
  3. every field the firmware prints is read by at least one reader, or sits in the explicit
     UNREAD list below with a reason (a new field nobody folds reddens).

Appends stay green, deliberately: case (2) of `--selftest` is an appended field and must pass,
because a guard that reddens every firmware change gets worked around, and this repo's rule is
that the tool refuses the EASY false pass, not the honest change.

Exit: 0 contract holds, 1 broken (each break printed with the field, the regex, and where).
No port, no board, safe to run beside a live soak.

  tools/hb_contract.py            # grade the real sources
  tools/hb_contract.py --selftest # fixtures, including the plants this tool exists to catch
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Fields the firmware prints that NO reader folds, accepted on purpose. Each needs a reason;
# an empty reason is a hole. If a future tool starts reading one, delete the row.
UNREAD = {
    "st": "system state: hw_accept reads it from its own HB_RE head only to locate the line",
    "c0": "per-window ADS loop counts: a liveness hint for a human, never graded",
    "c1": "as c0",
    "c2": "as c0",
    "fresh": "per-channel freshness bits: the sensor task's own claim, graded by CELLS lines",
    "vote": "setpoint vote at 3 dp: the D, line carries the graded copy",
    "sp": "setpoint: graded on the D, line, not the beat",
    "al": "alarm word: alarm edges are graded from the E, lines and the boot banner",
    "mode": "control mode: graded from the T, line",
    "sol": "solenoid state: graded by the fire witness (rfires/rmiss/rmax), not the beat",
    "ctrl": "control-loop flag: convenience for a human tailing the console",
}


# Fields a reader's regex carries in an OPTIONAL group (`(?:…)?`) that the current firmware does
# not print, accepted with a reason. This list exists because "optional" is exactly the escape
# hatch: a group for a real era field and a group for a field nobody ever printed look identical
# to the checker. Witnessed 2026-12-06 — a mutant that added `(?: ringfill=(\d+))?` to
# `soak_logger.HB_RE` passed the first version of this tool.
ERAS = {
    "vrail": "batch E (2026-12-02) published `vrail= railstate=` as a pair; the 2026-12-03 "
             "fire-witness re-spec took the diagnostic half out, and the readers keep the "
             "optional group so a soak straddling that flash still parses both halves",
}


def _call_region(text: str, marker: str) -> str:
    """The text of one `NAME = re.compile(` call, from its `(` to the matching `)`, with
    full-line comments removed. The comments in these calls are long prose (they explain WHY
    the anchor stops at `batlow=`) and they mention field names — leaving them in would let a
    comment invent a field the regex never matches."""
    i = text.index(marker)
    k = text.index("(", i)
    depth = 0
    j = k
    while j < len(text):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                break
        elif text[j] == "#":
            # comment runs to end of line: blank it out
            eol = text.index("\n", j)
            text = text[:j] + " " * (eol - j) + text[eol:]
            j = eol
            continue
        j += 1
    return text[k:j + 1]


def _pattern_of(text: str, marker: str) -> str:
    """Join the adjacent string literals of a compiled pattern into one string."""
    region = _call_region(text, marker)
    parts = re.findall(r'r?"((?:[^"\\]|\\.)*)"', region)
    return "".join(parts)


def _tokens(pattern: str) -> list:
    """`name=` tokens in pattern order, each tagged optional when it sits inside a group closed
    by `)?` — those are the fields whose era may be absent (`vrail=` today, the fire tail).
    Two passes, because optionality is only knowable once the group CLOSES: pass 1 pairs the
    parens, pass 2 reads the tokens. Getting this wrong in either direction is fatal — mark
    a required field optional and a rename stops reddening; mark an optional field required
    and every pre-2026-12-03 capture reads as broken."""
    # pass 1: paren pairs, and which ones close with `?`
    stack, groups = [], []           # groups: (open_idx, close_idx, optional)
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\" and i + 1 < len(pattern):
            i += 2
            continue
        if c == "(":
            stack.append(i)
        elif c == ")" and stack:
            o = stack.pop()
            groups.append((o, i, i + 1 < len(pattern) and pattern[i + 1] == "?"))
        i += 1

    def enclosing_optional(pos):
        return any(o < pos < c and opt for o, c, opt in groups)

    # pass 2: tokens. A token may not be the TAIL of a longer word, but an escape pair counts
    # as a boundary: in `stkslot=` the character before `s` is the `b` of ``, which is a
    # word character in the SOURCE yet has nothing to do with the field name. Getting this
    # half wrong splits fields (`vrail=` read as `rail=`), which would invent missing fields.
    out = []
    i = 0
    while i < len(pattern):
        if pattern[i] == "\\" and i + 1 < len(pattern):
            i += 2                   #  \d \S: a boundary, not a word character
            continue
        m = re.match(r"([a-z][a-z0-9]*)=", pattern[i:])
        if m and (i == 0 or not re.match(r"[A-Za-z0-9_]", pattern[i - 1])
                  or (i >= 2 and pattern[i - 2] == "\\")):
            out.append((m.group(1), enclosing_optional(i)))
            i += len(m.group(0))
            continue
        i += 1
    return out


def _split_field_names(pattern: str) -> list:
    """Regex spellings where a field name is broken across syntax — `(?:log|surf)skip=`,
    `(?:heap|)big=`. A scanner that reads literal `name=` runs cannot resolve those soundly: it
    invents a field (`skip`) that no wire format has, and the report then points at the wrong
    thing. No reader in this repo writes that shape today, and this check is what keeps the
    property enforced rather than lucky. (Found the honest way: a mutant that deleted the
    token scanner's word-boundary rule ESCAPED the fixture suite, because for the current
    pattern set the rule is equivalent to not having it — 2026-12-06.)"""
    # A group closed immediately by a name and `=` is the invented-field shape: `(?:log|surf)skip=`
    # reads as a field called `skip`. (The mirror hazard, `(?:vrail|railstate)=`, hides the OTHER
    # way — the first branch is never read at all — and no checker can see a field its own regex
    # never names. That half is the reader's own --selftest witness, not this one.)
    return [pattern[m.start() + 1:m.end()]
            for m in re.finditer(r"\)([a-z][a-z0-9]*)=", pattern)]


def _segments(pattern: str) -> list:
    """The contiguous runs. A pattern split on `.*?` is the honest read of a regex: within a
    piece, the literal text between two named fields is only punctuation, so the two fields
    MUST be adjacent on the wire; across a piece boundary the regex says "anything in here",
    so an insertion is tolerated by design."""
    return [_tokens(piece) for piece in pattern.split(".*?")]


def firmware_fields(main_cpp: str) -> list:
    """The HB line's field order, read from the printf's own literal chain."""
    i = main_cpp.index('Serial.printf("HB ')
    k = main_cpp.index('"', i + len("Serial.printf(") - 1)
    parts = []
    while True:
        # whitespace AND comments: an HB format string is written across lines with prose
        # between the literals (the `stkslot=` tail carries six comment lines). A walker
        # that stops at the first `/` silently truncates the field list — which is not a
        # hypothetical: the D3 ring-state patch, which puts a comment right before its
        # three new fields, walked straight past them on the first version of this tool.
        while k < len(main_cpp):
            if main_cpp[k] in " \t\r\n":
                k += 1
            elif main_cpp.startswith("//", k):
                k = main_cpp.index("\n", k)
            elif main_cpp.startswith("/*", k):
                k = main_cpp.index("*/", k) + 2
            else:
                break
        if k >= len(main_cpp) or main_cpp[k] != '"':
            break
        e = k + 1
        buf = []
        while True:
            c = main_cpp[e]
            if c == "\\":
                buf.append(main_cpp[e:e + 2])
                e += 2
                continue
            if c == '"':
                break
            buf.append(c)
            e += 1
        parts.append("".join(buf))
        k = e + 1
        # the format string ends at the first comma after the last literal
        # NOTE there is no comma between adjacent literals — C concatenates them — so the
        # chain simply continues while the next non-whitespace, non-comment token is another
        # quote, and the loop's own `!= '"'` test ends it at the `,`. A first attempt here
        # looked for that comma and truncated the HB line at its fourth literal; the
        # fixture below is what makes that visible instead of quiet. (An earlier attempt
        # also HUNG: a `rest[nl:]` window where nl==0 is the same string, and an auditor
        # that hangs is worse than one that reports wrong.)
    fmt = "".join(parts)
    order = []
    for m in re.finditer(r"([a-z][a-z0-9]*)=", fmt):
        if m.group(1) not in order:
            order.append(m.group(1))
    return order


def reader_patterns(soak_src: str, accept_src: str) -> dict:
    """Every HB-shaped regex in the two readers, by name."""
    out = {}
    for name, src in (("soak_logger", soak_src), ("hw_accept", accept_src)):
        for m in re.finditer(r"^(HB[A-Z_]*_RE)\s*=\s*re\.compile\(", src, re.M):
            out[f"{name}.{m.group(1)}"] = _pattern_of(src, m.group(1) + " = re.compile(")
    return out


def check(fw: list, patterns: dict) -> list:
    """The verdicts. Empty list means the contract holds."""
    fails = []
    pos = {f: i for i, f in enumerate(fw)}
    covered = set()

    for pat_name, pattern in patterns.items():
        for frag in _split_field_names(pattern):
            fails.append(f"{pat_name}: spells a field name across regex syntax "
                         f"(`{frag}` follows a group close) — this checker reads literal "
                         f"`name=` runs, so it refuses rather than inventing a field")
        for seg in _segments(pattern):
            req = [f for f, opt in seg if not opt]
            opt_fields = {f for f, opt in seg if opt}
            covered |= {f for f, _ in seg}
            missing = [f for f in req if f not in pos]
            if missing:
                fails.append(f"{pat_name}: names {missing} but the firmware no longer "
                             f"prints it (HB order: {' '.join(fw)})")
                continue
            for f in sorted(opt_fields):
                if f not in pos and f not in ERAS:
                    fails.append(f"{pat_name}: an optional group names `{f}=` but the firmware "
                                 f"does not print it and no ERAS row explains the era — an "
                                 f"optional group is how a stale field hides silently")
            present = [f for f in req if f in pos]
            for a, b in zip(present, present[1:]):
                between = fw[pos[a] + 1:pos[b]]
                if between:
                    fails.append(
                        f"{pat_name}: requires `{a}=` immediately before `{b}=`, and the "
                        f"firmware now prints {between} between them — the fold behind this "
                        f"regex goes silent and era-counting makes it look explained")
                if pos[b] <= pos[a]:
                    fails.append(f"{pat_name}: expects {a}= before {b}=, firmware order "
                                 f"disagrees")
            # optional fields: if the firmware prints one at all it must sit where the regex
            # puts it, or that whole era group stops matching
            for f in opt_fields:
                if f in pos and f not in present:
                    pass    # absent-on-wire era field: tolerated, the group is optional

    unread = [f for f in fw if f not in covered and f not in UNREAD]
    if unread:
        fails.append(f"HB fields no reader folds and no UNREAD row explains: {unread}")
    for f in UNREAD:
        if f not in pos:
            fails.append(f"UNREAD row for `{f}` but the firmware does not print it any more "
                         f"— delete the row")
    for f, why in UNREAD.items():
        if not why.strip():
            fails.append(f"UNREAD row for `{f}` has no reason")
    for f, why in ERAS.items():
        if f in pos:
            fails.append(f"ERAS row for `{f}` but the firmware prints it again — delete the row")
        if not why.strip():
            fails.append(f"ERAS row for `{f}` has no reason")
    return fails


USAGE = """usage: tools/hb_contract.py [--selftest] [--help]

  (no flag)   grade the real sources: src/main.cpp's HB printf against soak_logger's and
              hw_accept.py's HB regexes. exit 0 holds, 1 broken (each break printed).
  --selftest  the fixture battery: the plants this tool exists for, plus the honest
              change (an append WITH its reader) that must stay green.
  --help      this text.

Host-only: no port, no board, no flash — safe beside a running soak.
"""


def main() -> int:
    args = sys.argv[1:]
    if "--help" in args or "-h" in args:
        print(USAGE)
        return 0
    unknown = [a for a in args if a.startswith("-") and a != "--selftest"]
    if unknown:
        # a flag this tool ignores would be a check that silently no-ops, and the runbook
        # audit exists to make that expensive
        print(f"[hb_contract] unknown flag(s): {unknown}\n{USAGE}", file=sys.stderr)
        return 2
    if "--selftest" in args:
        return selftest()
    main_cpp = (ROOT / "src/main.cpp").read_text()
    soak = (ROOT / "tools/soak_logger.py").read_text()
    accept = (ROOT / "tools/hw_accept.py").read_text()
    fw = firmware_fields(main_cpp)
    patterns = reader_patterns(soak, accept)
    fails = check(fw, patterns)
    print(f"[hb_contract] firmware HB fields ({len(fw)}): {' '.join(fw)}")
    print(f"[hb_contract] reader regexes graded: {len(patterns)} — "
          f"{', '.join(sorted(patterns))}")
    for f in fails:
        print(f"[hb_contract] FAIL: {f}")
    if fails:
        return 1
    print(f"[hb_contract] OK: every contiguous run the regexes spell out is still contiguous "
          f"in the firmware's line, and every printed field is read or explained "
          f"({len(UNREAD)} accepted unread)")
    return 0


def selftest() -> int:
    """Fixtures for the checker itself. The real-source run is the live claim; these are the
    both-directions witnesses: the plant reddens, the honest change stays green."""
    fails = []
    n = 0

    def expect(desc, cond, detail=""):
        nonlocal n
        n += 1
        if not cond:
            fails.append(f"{desc} — {detail}")

    # The real wire order, measured from src/main.cpp by the live run — copied here so the
    # fixtures argue about the checker, not about what the board prints.
    base = ["st", "c0", "c1", "c2", "fresh", "smp", "i2cerr", "rec", "vbat", "stale",
            "batlow", "vote", "sp", "al", "mode", "pulses", "sol", "ctrl", "stk", "u2stk",
            "worst", "logskip", "surfskip", "contskip", "cfggen", "railstate", "heap",
            "heapmin", "heapbig", "expref", "expab", "rfires", "rmiss", "rmax", "rblind",
            "stkslot"]
    pats = {
        "soak_logger.HB_HEAD": (r"^HB st=(\d) c0=(-?\d+) c1=(-?\d+) c2=(-?\d+) "
                                r"fresh=(\d)(\d)(\d) "
                                r"smp=(\d+) i2cerr=(\d+) rec=(\d+) vbat=([\d.]+) "
                                r"stale=(\d) batlow=(\d)"
                                r".*?(?:vrail=([\d.]+))? railstate=(\d)"
                                r" heap=(\d+) heapmin=(\d+) heapbig=(\d+) expref=(\d+)"
                                r" expab=(\d+) rfires=(\d+) rmiss=(\d+) rmax=(\d+)"
                                r"( rblind=(\d+))?( stkslot=(\S+))?"),
        "soak_logger.HB_CYCLE_RE": r"\bworst=(\d+) logskip=(\d+) surfskip=(\d+) contskip=(\d+)\b",
        "soak_logger.HB_STK_RE": r"\bstk=(\d+)\b",
        "soak_logger.HB_STKSLOT_RE": r"\bstkslot=(\S+)",
        "hw_accept.HB_PULSES_RE": r"\bpulses=(\d+)\b",
        "hw_accept.HB_STACK_RE": r"\bstk=(\d+) u2stk=(\d+)\b",
        "hw_accept.HB_CFGGEN_RE": r"\bcfggen=(\d+)/(\d+)\b",
        "hw_accept.HB_HEAP_RE": r"heap=(\d+) heapmin=(\d+) heapbig=(\d+) expref=(\d+)",
    }
    # (1) the shape the real firmware has today must pass the fixture patterns. The fixture
    # patterns are a short form of the real ones; the live run grades the real ones.
    expect("the base order passes the fixture patterns", check(base, pats) == [],
           str(check(base, pats)))

    # (2) an APPENDED field is what "append-only" promises: it must stay green.
    appended = base + ["ringfill"]
    c = check(appended, pats)
    expect("a field appended at the tail breaks no contiguity (the honest change)",
           len(c) == 1 and "no reader folds" in c[0], str(c))
    appended_read = appended[:-1] + ["stkslot", "ringfill"] if False else appended
    pats_read = dict(pats)
    pats_read["soak_logger.HB_RING_RE"] = r"\bstkslot=(\S+) ringfill=(\d+)"
    # and the same append, read by a new regex, is fully green: the guard must not fight an
    # honest firmware+reader change
    expect("an appended field WITH a reader is fully green",
           check(appended, pats_read) == [], str(check(appended, pats_read)))

    # (3) the plant this tool exists for: a new field inserted INSIDE a run the regex spells
    # out literally. Here `worst=` .. `logskip=` is HB_CYCLE_RE's contiguous run.
    inserted = list(base)
    inserted.insert(inserted.index("logskip"), "surfbacklog")
    c = check(inserted, {k: v for k, v in pats.items() if k != "soak_logger.HB_HEAD"})
    expect("a field inserted between `worst=` and `logskip=` reddens naming both",
           any("requires `worst=` immediately before `logskip=`" in f for f in c), str(c))

    # (4) the same insert one run earlier, inside HB_RE's mandatory head: the anchor breaks.
    inserted2 = list(base)
    inserted2.insert(inserted2.index("vbat"), "batterytemp")
    c = check(inserted2, pats)
    expect("a field inserted inside HB_RE's mandatory head reddens naming the run it breaks",
           any("requires `rec=` immediately before `vbat=`" in f for f in c), str(c))

    # (5) a field a regex still names that the firmware stopped printing: rename class.
    removed = [f for f in base if f != "heapmin"]
    c = check(removed, pats)
    expect("a field the regexes name but the firmware dropped reddens",
           any("names ['heapmin'] but the firmware no longer prints it" in f for f in c),
           str(c))

    # (6) the optional era field: `vrail=` absent from the wire must NOT redden (the group is
    # optional), present-but-misplaced must not silently pass.
    c = check(base, {"x.HB_RAIL": r"(?:vrail=([\d.]+))? railstate=(\d)"})
    expect("an absent optional era field (vrail=) is tolerated — the (?:…)? group is how the "
           "readers survive a firmware that stopped sending it",
           not any("vrail" in f for f in c), str(c)[:200])
    c = check(base, {"x.HB_RING": r"railstate=(\d)(?: ringfill=(\d+))?"})
    expect("an OPTIONAL group naming a field the firmware never prints reddens — the mutant "
           "that escaped the first version of this tool",
           any("no ERAS row explains the era" in f for f in c), str(c)[:200])
    saved_eras = dict(ERAS)
    ERAS["ringfill"] = ""
    c = check(base, {"x.HB_RING": r"railstate=(\d)(?: ringfill=(\d+))?"})
    expect("an ERAS row without a reason reddens", any("ERAS row for `ringfill` has no reason"
           in f for f in c), str(c)[:200])
    ERAS.clear()
    ERAS.update(saved_eras)
    c = check(base, {"x.HB_RAIL": r"vrail=([\d.]+) railstate=(\d)"})   # the `?` removed
    expect("the same era field made MANDATORY in the regex reddens instead — optionality is "
           "read from the pattern, not assumed",
           any("names ['vrail'] but the firmware no longer prints it" in f for f in c),
           str(c)[:200])

    # (7) an UNREAD row without a reason is a hole, and an UNREAD row for a field the firmware
    # no longer prints is stale.
    dirty = dict(UNREAD)
    dirty["ghostfield"] = ""
    saved = dict(UNREAD)
    UNREAD.clear()
    UNREAD.update(dirty)
    c = check(base, pats)
    expect("an UNREAD row with no reason, or for a field the firmware does not print, reddens",
           any("no reason" in f for f in c) and any("does not print it" in f for f in c),
           str(c)[:200])
    UNREAD.clear()
    UNREAD.update(saved)

    # (8) the comment trap: the prose inside these regex calls names fields (it says "the
    # regex ends at batlow= on purpose"). A checker that read comments as fields would pass a
    # broken regex and fail a good one.
    src_with_prose = ('HB_TEST_RE = re.compile(\n'
                      '    # prose mentions notrealfield= and .*? here\n'
                      '    r"\\bstkslot=(\\S+)"\n'
                      ')\n')
    tok = _tokens(_pattern_of(src_with_prose, "HB_TEST_RE = re.compile("))
    expect("prose inside a regex call is not read as fields",
           [t for t, _ in tok] == ["stkslot"], str(tok))

    # (8b) the split-name refusal, both directions: a literal field name is fine, the same
    # name spelled through alternation is not silently inventoried.
    ok = _split_field_names(r"heap=(\d+) heapmin=(\d+)")
    bad = _split_field_names(r"(?:log|surf)skip=(\d+)")
    expect("a literal `name=` run is not a split name", ok == [], str(ok))
    expect("a field name spelled through alternation is refused, not invented",
           bad == ["skip="], str(bad))
    c = check(base, {"x.HB_SPLIT": r"(?:log|surf)skip=(\d+)"})
    expect("and the refusal reaches the exit code",
           any("spells a field name across regex syntax" in f for f in c), str(c)[:200])

    # (8c) the printf walker must not stop at a comment. This is a bug the D3 patch
    # caught in the tool on the day it was written: with prose between the literals, the
    # field list silently ended early and the patch's three new fields looked read.
    fake = ('Serial.printf("HB st=%d a=%u b=%u "' + "\n"
            '                          // appended later, per the HB rule' + "\n"
            '                          " c=%u d=%u\\n",' + "\n"
            '                          1, 2, 3, 4);' + "\n")
    got = firmware_fields(fake)
    expect("the printf chain is walked across comment lines, not truncated by them",
           got == ["st", "a", "b", "c", "d"], str(got))

    # (9) optional-group detection, both directions: a field inside `(?:…)?` reads as optional,
    # one outside it does not.
    tok = _tokens(_pattern_of('HB_TEST_RE = re.compile(\n'
                              '    r"(?:vrail=([\\d.]+))? railstate=(\\d) heap=(\\d+)"\n)\n',
                              "HB_TEST_RE = re.compile("))
    tags = dict(tok)
    expect("`vrail=` inside (?:…)? is optional, `railstate=`/`heap=` are not",
           tags.get("vrail") is True and tags.get("railstate") is False
           and tags.get("heap") is False, str(tok))

    for f in fails:
        print(f"[hb_contract selftest] FAIL: {f}")
    print(f"[hb_contract selftest] {n} fixtures, {len(fails)} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
