#!/usr/bin/env python3
"""legacy_pre_read — point a REAL old client at this board (§1 P20's last owed half).

What it proves: the 2026-12-04 sequence split appended INJECT's status AFTER the
passed bit of the `PRE,` line. The claim — "a client built against the old six
fields reads `passed` from field 6 and sees byte-for-byte what it saw before" —
was graded on the host (test_handset) and against fixtures, but no old client
was ever pointed at this board. This tool fixes that by NOT modelling the old
client: it checks the pre-split header out of git
(`abc5a76:handset/handset_link.h`, blob pinned below), compiles it with g++ into
a native client that calls the old `hs::parsePre` verbatim, feeds it the live
`PRE,` answers pulled off the handset bridge, and grades on exit code:

  1  the capture carries live `PRE,` answers;
  2  the old client was built from the pinned pre-split blob (a moved "old" is
     not old);
  3  the old grammar ACCEPTS every live line — the appended tail does not break
     it (the old split() caps at 7 fields and returns 7, so 7 < 7 is false);
  4  the passed bit is STILL field 6: the old client's verdict equals the
     contract's for every live line;
  5  steps 1-5 land in the same positions the old client reads them from;
  6  the board was CHECKed in this capture and the old client read the same
     final verdict the wire carries (not a pending snapshot);
  7  that verdict line carries the appended inject field on the wire, and the
     old client got `passed` right WITHOUT it.

What it does NOT settle: the handset's display/UX layer (this grades the wire
parser the shipped library uses), and a handset physically built in 2026 from
the old library flashing its own firmware — the client here is the library's
parse verbatim, native, not the C6 sketch.

Run:
    python3 tools/legacy_pre_read.py --selftest
    python3 tools/legacy_pre_read.py --hs /dev/ttyACM1 [--seconds 240] LOGFILE
    python3 tools/legacy_pre_read.py --replay LOGFILE
Exit 0 only when every row passes. Ports named by tools/port_id.py first.
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time

OLD_REV = "abc5a76"                       # last handset-lib commit BEFORE the split
OLD_BLOB = "c064af85eb946ffa8ffdd0cdc54799acc2a41664"
TOOL = "legacy_pre_read"

PRE_RE = re.compile(r"^PRE,(\d+),(\d+),(\d+),(\d+),(\d+),(\d+)(?:,(\d+))?$")

HARNESS = r"""
#include "handset_link.h"
#include <cstdio>
#include <cstring>
int main() {
    char line[160];
    while (std::fgets(line, sizeof line, stdin)) {
        std::size_t n = std::strlen(line);
        while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = '\0';
        if (!n) continue;
        if (!hs::starts(line, "PRE,")) continue;
        hs::PreStatus p{};
        if (!hs::parsePre(line, p)) { std::printf("REJECT\n"); continue; }
        std::printf("OK %d %d %d %d %d %d\n", p.passed ? 1 : 0,
                    p.step[0], p.step[1], p.step[2], p.step[3], p.step[4]);
    }
    return 0;
}
"""


def git_show(rev, path):
    r = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"git show {rev}:{path}: {r.stderr.decode(errors='replace')}")
    return r.stdout


def old_header():
    data = git_show(OLD_REV, "handset/handset_link.h")
    got = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    return data, got


def build_old_client(tmpdir):
    hdr = os.path.join(tmpdir, "handset_link.h")
    with open(hdr, "wb") as fh:
        fh.write(old_header()[0])
    src = os.path.join(tmpdir, "harness.cpp")
    with open(src, "w") as fh:
        fh.write(HARNESS)
    exe = os.path.join(tmpdir, "oldclient")
    r = subprocess.run(["g++", "-std=c++17", "-O1", "-I", tmpdir, src, "-o", exe],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("old client compile failed: " + r.stderr)
    return exe


def run_old_client(exe, lines):
    """Return {line: (accepted, passed|None, steps|None)} for PRE, lines."""
    inp = "\n".join(lines) + "\n"
    r = subprocess.run([exe], input=inp, capture_output=True, text=True)
    out = r.stdout.splitlines()
    if len(out) != len(lines):
        raise RuntimeError(f"old client answered {len(out)} lines for {len(lines)} fed")
    res = {}
    for ln, o in zip(lines, out):
        if o.startswith("REJECT"):
            res[ln] = (False, None, None)
        else:
            v = [int(x) for x in o.split()[1:]]
            res[ln] = (True, v[0], v[1:6])
    return res


def new_parse(line):
    m = PRE_RE.match(line)
    if not m:
        return None
    g = m.groups()
    return {"steps5": [int(x) for x in g[0:5]], "passed": int(g[5]),
            "inject": int(g[6]) if g[6] is not None else None}


def pre_lines(text):
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        m = re.search(r"(PRE,\d.*?)\s*$", ln)
        if m and PRE_RE.match(m.group(1)):
            out.append(m.group(1))
    return out


def grade(text):
    checks = []

    def g(name, ok, ev):
        checks.append((name, bool(ok), ev))

    blob_line = re.search(r"old_blob=([0-9a-f]{40})", text)
    lines = pre_lines(text)
    g("1 the capture carries live `PRE,` answers", lines,
      f"{len(lines)} PRE lines")
    g("2 the old client was built from the pinned pre-split blob "
      f"({OLD_REV})", blob_line and blob_line.group(1) == OLD_BLOB,
      f"capture says old_blob={blob_line.group(1) if blob_line else None}, "
      f"pin is {OLD_BLOB}")
    # The old client's own verdicts are recorded in the capture; replay re-checks
    # them, metal mode computes them live. A capture WITHOUT them grades red.
    old_verdicts = re.findall(r"OLDC (\S+) (REJECT|OK \d \d \d \d \d \d)", text)
    paired = {}
    for ln, v in old_verdicts:
        paired[ln] = v
    if not old_verdicts:
        g("3 the old grammar accepts every live line (the appended tail does not "
          "break it)", False, "no OLDC records in this capture: no old-client read")
        g("4 the passed bit is still field 6 for the old client", False,
          "no old-client read to join against")
        g("5 steps 1-5 land where the old client reads them", False,
          "no old-client read to join against")
        g("6 the board was CHECKed and the old client read the same final verdict",
          False, "no old-client read")
        g("7 the verdict line carries the inject tail and the old client did not "
          "need it", False, "no old-client read")
        return checks
    bad = [ln for ln in lines if ln in paired and paired[ln] == "REJECT"]
    g("3 the old grammar accepts every live line (the appended tail does not "
      "break it)", not bad, f"rejected: {bad[:2]}" if bad else
      f"{len(paired)} lines fed to the pinned old parser")
    mism = []
    for ln, v in paired.items():
        np = new_parse(ln)
        if np is None or not v.startswith("OK "):
            continue
        ov = [int(x) for x in v.split()[1:]]
        if ov[0] != np["passed"]:
            mism.append((ln, "passed", ov[0], np["passed"]))
        elif ov[1:6] != np["steps5"]:
            mism.append((ln, "steps", ov[1:6], np["steps5"]))
    g("4 the passed bit is still field 6 for the old client",
      not [m for m in mism if m[1] == "passed"],
      f"verdict mismatches: {mism[:2]}" if any(m[1] == 'passed' for m in mism)
      else "old passed == contract passed on every paired line")
    g("5 steps 1-5 land where the old client reads them",
      not [m for m in mism if m[1] == "steps"],
      f"step mismatches: {mism[:2]}" if any(m[1] == 'steps' for m in mism)
      else "old steps == contract steps on every paired line")
    verdict = None
    for ln, v in paired.items():
        np = new_parse(ln)
        if np is None or not v.startswith("OK "):
            continue
        if (np["passed"] == 1 or any(int(x) >= 3 for x in np["steps5"])
                or (np["inject"] is not None and np["inject"] >= 3)):
            verdict = (ln, np)
    g("6 the board was CHECKed and the old client read the same final verdict",
      verdict is not None and paired[verdict[0]].split()[1] == str(verdict[1]["passed"]),
      f"verdict line {verdict[0] if verdict else None} read by the old client as "
      f"passed={paired[verdict[0]].split()[1] if verdict else None}")
    g("7 the verdict line carries the inject tail and the old client did not "
      "need it", verdict is not None and verdict[1]["inject"] is not None,
      f"{verdict[0] if verdict else None} carries inject="
      f"{verdict[1]['inject'] if verdict else None} past the passed bit")
    return checks


def metal(args):
    import serial
    data, blob = old_header()
    if blob != OLD_BLOB:
        print(f"FAIL: {OLD_REV}:handset/handset_link.h hash {blob} != pin {OLD_BLOB}")
        return 2
    tmp = tempfile.mkdtemp(prefix="legacy_pre_")
    exe = build_old_client(tmp)
    hs = serial.Serial(args.hs, 115200, timeout=0.05)
    log = open(args.log, "w")

    def emit(s):
        print(s)
        log.write(s + "\n")
        log.flush()

    def ask(cmd):
        hs.write((cmd + "\r\n").encode())
        hs.flush()

    def drain(seconds):
        end = time.time() + seconds
        while time.time() < end:
            ln = hs.readline().decode(errors="replace").strip()
            if not ln:
                continue
            emit("RX " + ln)

    emit(f"# {TOOL} hs={args.hs} old_rev={OLD_REV} old_blob={blob} start=now")
    time.sleep(0.6)
    hs.reset_input_buffer()
    for _ in range(2):
        ask("GET PRE")
        drain(2.0)
    emit("# --- CHECK, then poll GET PRE until the sequence reaches a verdict")
    ask("CHECK")
    deadline = time.time() + args.seconds
    last_pre = None
    while time.time() < deadline:
        drain(4.0)
        ask("GET PRE")
        drain(2.0)
        # the newest PRE line seen:
        seen = _recent(log.name)
        if seen and seen[-1] != last_pre:
            last_pre = seen[-1]
        # stop at a verdict: passed=1, or a failed step (status 3) or inject fail
        m = PRE_RE.match(last_pre or "")
        if m and (int(m.group(6)) == 1 or int(m.group(7) or 0) >= 3
                  or any(int(g) == 3 for g in m.groups()[:5])):
            break
    ask("GET PRE")
    drain(2.0)
    hs.close()
    # pair every PRE line with the pinned old parser's own verdict, then grade
    text = open(args.log).read()
    lines = pre_lines(text)
    res = run_old_client(exe, lines)
    with open(args.log, "a") as fh:
        for ln in lines:
            ok, passed, steps = res[ln]
            fh.write(f"OLDC {ln} " + ("REJECT" if not ok else
                     "OK %d %d %d %d %d %d" % ((1 if passed else 0), *steps)) + "\n")
    log.close()
    checks = grade(open(args.log).read())
    log = open(args.log, "a")
    emit("--- P20 old-client read grade ---")
    fails = 0
    for name, ok, ev in checks:
        emit(f"  [{'PASS' if ok else 'FAIL'}] {name}\n        {ev}")
        fails += 0 if ok else 1
    emit(f"{len(checks)} checks, {fails} failure(s)")
    return 1 if fails else 0


def _recent(path):
    out = []
    with open(path) as fh:
        for ln in fh:
            m = re.match(r"RX (PRE,\d.*)\s*$", ln)
            if m:
                out.append(m.group(1))
    return out[-1:] if out else []


def selftest():
    fails = []

    def expect(name, ok, ev=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"\n        {ev}" if not ok and ev else ""))
        if not ok:
            fails.append(name)

    hdr, blob = old_header()
    expect("the pre-split header still hashes to the pin", blob == OLD_BLOB,
           f"got {blob}")
    tmp = tempfile.mkdtemp(prefix="legacy_pre_st_")
    exe = build_old_client(tmp)
    fixtures = ["PRE,0,0,0,0,0,0",            # the old 7-token shape, all pending
                "PRE,2,2,2,2,2,1",            # old shape, passed
                "PRE,2,2,2,2,2,0,3",          # NEW shape: inject appended after passed
                "PRE,1,2,2,2,2,0,1"]          # mid-run, new shape
    res = run_old_client(exe, fixtures)
    expect("the old parser accepts the OLD 7-token lines",
           res[fixtures[0]][0] and res[fixtures[1]][0])
    expect("the old parser accepts the NEW 8-token lines (cap-at-7 split)",
           res[fixtures[2]][0] and res[fixtures[3]][0])
    expect("the old parser reads passed from field 6 on a NEW line",
           res[fixtures[2]] == (True, 0, [2, 2, 2, 2, 2]), str(res[fixtures[2]]))
    expect("the old parser ignores the injected tail as data it never reads",
           res[fixtures[3]][1] == 0 and res[fixtures[3]][2] == [1, 2, 2, 2, 2])
    short = run_old_client(exe, ["PRE,2,2,2,2,2", "PRE,,2,2,2,2,0,3"])
    expect("a line missing the passed bit is REJECTED by the old parser (the "
           "grader is not grading a parser that accepts garbage)",
           not short["PRE,2,2,2,2,2"][0])
    # Honest about the old parser's leniency: an empty field still parses (strtol
    # gives 0) — the grader's teeth are the field-count rule and the live-line
    # joins, not pretending the 2026 client was strict.
    expect("the old parser tolerates an empty field on a 7-token line (documented "
           "old leniency, so the fixtures do not flatter it)",
           short["PRE,,2,2,2,2,0,3"][0])
    # grading a full fixture capture
    cap = [f"# {TOOL} hs=fixture old_rev={OLD_REV} old_blob={OLD_BLOB} start=fixture",
           "RX PRE,0,0,0,0,0,0,0",
           "RX PRE,1,2,2,2,2,0,1",
           "RX PRE,2,2,2,2,2,0,3",
           "OLDC PRE,0,0,0,0,0,0,0 OK 0 0 0 0 0 0",
           "OLDC PRE,1,2,2,2,2,0,1 OK 0 1 2 2 2 2",
           "OLDC PRE,2,2,2,2,2,0,3 OK 0 2 2 2 2 2"]
    names = {n: ok for n, ok, _ in grade("\n".join(cap))}
    expect("a good capture grades every row green", all(names.values()), str(names))
    tampered = [l.replace(OLD_BLOB, "d" * 40) for l in cap]
    n2 = {n: ok for n, ok, _ in grade("\n".join(tampered))}
    expect("a capture claiming a different 'old' blob reddens the pin row",
           not n2["2 the old client was built from the pinned pre-split blob "
                  f"({OLD_REV})"])
    disagree = cap + ["OLDC PRE,2,2,2,2,2,0,3 OK 1 2 2 2 2 2"]  # old says passed=1
    n3 = {n: ok for n, ok, _ in grade("\n".join(disagree))}
    expect("an old client that reads a DIFFERENT verdict reddens the field-6 join",
           not n3["4 the passed bit is still field 6 for the old client"], str(n3))
    expect("...and the verdict row independently refuses to vouch for it",
           not n3["6 the board was CHECKed and the old client read the same "
                  "final verdict"], str(n3))
    stepbad = cap + ["RX PRE,1,2,2,2,2,0,1", "OLDC PRE,1,2,2,2,2,0,1 OK 0 2 2 2 2 2"]
    ns = {n: ok for n, ok, _ in grade("\n".join(stepbad))}
    expect("an old client that reads step 1 out of position reddens the steps join",
           not ns["5 steps 1-5 land where the old client reads them"], str(ns))
    rejectcap = cap + ["RX PRE,2,2,2,2,2,0,3", "OLDC PRE,2,2,2,2,2,0,3 REJECT"]
    nr = {n: ok for n, ok, _ in grade("\n".join(rejectcap))}
    expect("an old-client REJECT on a live line reddens the acceptance row",
           not nr["3 the old grammar accepts every live line (the appended tail "
                  "does not break it)"], str(nr))
    norefuse = [l for l in cap if ",0,3" not in l]
    n4 = {n: ok for n, ok, _ in grade("\n".join(norefuse))}
    expect("a capture with only pending snapshots cannot claim the verdict row",
           not n4["6 the board was CHECKed and the old client read the same final verdict"])
    oldshape = [f"# {TOOL} hs=fixture old_rev={OLD_REV} old_blob={OLD_BLOB} start=fixture",
                "RX PRE,2,2,2,2,2,1",
                "OLDC PRE,2,2,2,2,2,1 OK 1 2 2 2 2 2"]
    n7 = {n: ok for n, ok, _ in grade("\n".join(oldshape))}
    expect("a verdict read from an OLD-shape (7-token) line cannot claim the "
           "appended-tail row",
           not n7["7 the verdict line carries the inject tail and the old client "
                  "did not need it"], str(n7))
    noold = [l for l in cap if not l.startswith("OLDC")]
    n5 = {n: ok for n, ok, _ in grade("\n".join(noold))}
    expect("a capture with NO old-client read reddens the joins instead of passing",
           all(not v for k, v in n5.items() if k[0] in "34567"), str(n5))
    n6 = {n: ok for n, ok, _ in grade("nothing here")}
    expect("an empty capture reddens row 1", not n6["1 the capture carries live "
                                                   "`PRE,` answers"])
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--replay", metavar="LOG")
    ap.add_argument("--hs", help="handset bridge port (port_id.py names it)")
    ap.add_argument("--seconds", type=int, default=240)
    ap.add_argument("log", nargs="?")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.replay:
        checks = grade(open(args.replay).read())
        fails = 0
        for name, ok, ev in checks:
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}\n        {ev}")
            fails += 0 if ok else 1
        print(f"{len(checks)} checks, {fails} failure(s)")
        return 1 if fails else 0
    if not args.hs or not args.log:
        print("metal mode needs --hs PORT and a LOG path (or --selftest/--replay)")
        return 2
    return metal(args)


if __name__ == "__main__":
    sys.exit(main())
