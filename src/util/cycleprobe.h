// ============================================================================
// cycleprobe — WHICH REGION costs the control task its cycle, and WHEN.
// Bench probe only (env:esp32_cycleprobe).
//
// Why (docs/REVIEW.md §1 P22, opened 2026-12-04). HB publishes `worst=` — the
// span from one control iteration's start to the next — and this bench has
// metered spans of 662 ms, 751 ms and worse against a 50 ms period and a 300 ms
// pulse. The number is honest (it is exactly what the supervisor would call a
// stall) but it is not an explanation: it names no work. §1 P22's remaining
// half is precisely that — "neither half has been measured against a call yet".
//
// What the probe does: it reuses the region tags ControlTask already states for
// §1 P21's stack probe (`cycle:top`, `cycle:loop`, `predive:record+console`,
// ...), and TIMES them. One control iteration is a sequence of bracketed
// regions: every region boundary closes the previous region and opens the next,
// and the iteration boundary closes the last one. Then
//
//     span         = iteration start to iteration start  (HB's `worst=`)
//     attributed   = sum of the region spans inside the iteration
//     unattributed = span - attributed
//
// and the third number is the question the finding cannot ask today.
//
// BRACKETS TILE: every boundary closes the previous bracket and opens the next,
// so `attributed` is the span from the first ACT of the iteration to the last,
// and `unattributed` is the head (iteration boundary to the first ACT) plus the
// tail (last ACT to the next boundary). That is why main.cpp carries a bracket
// for the deliberate not-due wait (`cycle:idle-wait`): without it, an idle
// second would be blamed on whatever branch happened to end the iteration.
//
// So a large `attributed` under a named tag says the stretch sits INSIDE that
// region — a call to go read, the thing §1 P22 asks for. A large
// `unattributed` says the wait/scheduling owns it. One caveat, stated because it
// cannot be measured here: a bracket's span is WALL time. If this task is
// preempted in the middle of a bracket, that time stays under the bracket's
// name; separating "this call was slow" from "we were not running inside it"
// needs task runtime stats, which this build does not carry. The tags narrow a
// stretch to a region; they do not settle preemption.
//
// THE SPLIT THAT KEEPS THIS HOST-TESTABLE: the decision table below — `mark()`
// and `step()` — is header-only, needs no chip, and is graded by
// test/test_cycleprobe, which calls THAT code rather than a copy of it. The
// device half (cycleprobe.cpp) only reads the clock and prints; with CYCLEPROBE
// undefined that file is an empty translation unit and every macro here expands
// to nothing, so the shipping image carries no counter it never reads.
// test/test_cycleprobe fails if that changes.
//
// WHAT IT CANNOT PROVE, stated so its output is not over-read:
//   * a region is a BRACKET, not a call graph: the tag owns the time between two
//     of its own boundaries, which may hold several calls;
//   * the probe prints on the task it measures (a blocking console printf at
//     115200), so a probe run is NOT a shipping control-period measurement —
//     that is also true of §1 P21's probe and is said in BENCH.md. It exists to
//     attribute stretches the shipping build already metered;
//   * one free-running clock (esp_timer) is used for every boundary, so no
//     cross-core skew enters; a boundary that moves BACKWARDS is a bug in this
//     probe and is printed as a violation instead of absorbed.
// ============================================================================
#pragma once
#include <cstdint>
#include <cstring>

namespace cycleprobe {

constexpr int kMaxRegions = 32;      // distinct region tags in one boot. main.cpp
                                     // carries 17 of them today and
                                     // test/test_cycleprobe fails when the vocabulary
                                     // outgrows this table: a full table REPORTS and
                                     // leaves time unattributed, which is the probe
                                     // going blind on the very question it answers.
constexpr int kNameLen = 32;         // longest tag on this firmware is
                                     // "cycle:fuse-check+sensorcopy" (27 + NUL). On the
                                     // first metal capture this was 24, the tag was
                                     // silently truncated, every ACT of that region
                                     // then registered a NEW slot, and the table
                                     // filled: the probe went blind mid-leg and said so
                                     // instead of lying. test/test_cycleprobe now
                                     // refuses any tag that does not fit.
constexpr int kTopPrint = 4;         // regions named per report line
constexpr uint32_t kReportSpanMs = 200;  // a span this long is worth explaining

struct Region {
    char name[kNameLen] = {0};
    uint64_t totalUs = 0;   // whole boot
    uint32_t maxUs = 0;     // longest single bracket in the boot
    uint32_t iterUs = 0;    // the iteration being closed
};

struct Trace {
    Region r[kMaxRegions];
    int n = 0;                // regions registered
    int current = -1;         // open region, -1 = none open
    uint64_t openUs = 0;      // clock at the boundary that opened `current`
    uint32_t iter = 0;        // iterations closed
    uint32_t worstSpanUs = 0; // boot's worst span so far
    uint32_t worstIter = 0;
    bool clockBad = false;    // a boundary moved backwards: this probe is lying
    bool tableFull = false;   // a tag arrived with no slot left
    bool nameBad = false;     // a tag longer than kNameLen: refused, never truncated
    // Tags that reached act() from a task other than the measured one (the
    // storage split of 2026-12-06 put the surface store's brackets on HudTask).
    // They are never attributed — charging another task's flash work to a control
    // iteration is the exact error this probe was built to avoid — and the count
    // is published so the blindness is on the record, not under it.
    uint32_t foreign = 0;
};

struct Report {
    bool print = false;
    bool newWorst = false;    // this iteration set the boot's record
    bool clockBad = false;    // printed as a violation, never absorbed
    bool tableFull = false;
    bool nameBad = false;     // a tag too long for the name table: refused
    uint32_t foreign = 0;     // tags that ran on another task: counted, not attributed
    uint32_t iter = 0;
    uint32_t spanMs = 0;
    uint32_t attributedMs = 0;
    uint32_t unattributedMs = 0;
    int topIdx[kTopPrint] = {-1, -1, -1, -1};  // longest bracket first
    int topN = 0;
    // The SAME regions' iteration totals, in microseconds, copied out before
    // step() zeroes them. The first metal capture printed `attr=508ms` beside
    // four `=0ms` names because the printer read the live table AFTER that reset
    // — a report that quotes a table it has already cleared is not a report.
    uint32_t topUs[kTopPrint] = {0, 0, 0, 0};
};

// Find or register the slot for `tag`; -1 when the table is full. Full is a
// condition that gets REPORTED: a tag mapped onto a stranger's slot would
// attribute one region's time to another's name, which is worse than no answer.
inline int slotFor(Trace& t, const char* tag) {
    if (!tag) tag = "?";
    // strcmp, NOT strncmp over the fixed name width: strncmp would read past the
    // end of the literal it is handed (the stored buffer is NUL-padded, the
    // literal is not), and on metal that read produced a fresh slot for every
    // ACT until the table filled and the probe went blind.
    for (int i = 0; i < t.n; ++i)
        if (std::strcmp(t.r[i].name, tag) == 0) return i;
    if (t.n >= kMaxRegions) { t.tableFull = true; return -1; }
    // A tag that does not fit is REFUSED and reported, never truncated: the first
    // metal capture of this probe used a 24-byte width, silently cut that region's
    // name, and every ACT of it registered a fresh slot until the table filled —
    // the probe blind, and its own truncation the reason.
    if (std::strlen(tag) >= static_cast<size_t>(kNameLen)) { t.nameBad = true; return -1; }
    const int i = t.n++;
    size_t p = 0;
    while (p + 1 < static_cast<size_t>(kNameLen) && tag[p] != '\0') {
        t.r[i].name[p] = tag[p];
        ++p;
    }
    t.r[i].name[p] = '\0';
    return i;
}

// Close the open bracket at `nowUs`. A boundary before the one that opened it
// cannot happen with one clock; it is recorded as a violation and the bracket is
// dropped rather than counted as a negative (or a zero that hides the bug).
inline void closeBracket(Trace& t, uint64_t nowUs) {
    if (t.current < 0) return;
    if (nowUs >= t.openUs) {
        const uint32_t span = static_cast<uint32_t>(nowUs - t.openUs);
        Region& prev = t.r[t.current];
        prev.iterUs += span;
        prev.totalUs += span;
        if (span > prev.maxUs) prev.maxUs = span;
    } else {
        t.clockBad = true;
    }
    t.current = -1;
}

// A region boundary naming the region that STARTS here.
inline void mark(Trace& t, const char* tag, uint64_t nowUs) {
    closeBracket(t, nowUs);
    const int idx = slotFor(t, tag);
    if (idx >= 0) {
        t.current = idx;
        t.openUs = nowUs;
    }
}

// The iteration boundary: close the last bracket, account for the iteration,
// and decide what to print. `spanUs` must be measured by the caller exactly the
// way HB measures `worst=` — iteration start to iteration start — so the
// attribution and the published number are the same quantity.
inline Report step(Trace& t, uint64_t nowUs, uint64_t iterStartUs) {
    Report rep;
    closeBracket(t, nowUs);

    uint64_t spanUs = 0;
    if (nowUs >= iterStartUs) spanUs = nowUs - iterStartUs;
    else t.clockBad = true;

    uint64_t attributed = 0;
    for (int i = 0; i < t.n; ++i) attributed += t.r[i].iterUs;

    ++t.iter;
    const bool worst = spanUs > t.worstSpanUs;
    if (worst) {
        t.worstSpanUs = static_cast<uint32_t>(spanUs);
        t.worstIter = t.iter;
    }

    rep.iter = t.iter;
    rep.spanMs = static_cast<uint32_t>(spanUs / 1000u);
    rep.attributedMs = static_cast<uint32_t>(attributed / 1000u);
    // A span cannot be SHORTER than the brackets inside it. If it is, this probe
    // double-counted or the clock jumped; that is reported as a violation, not
    // folded into 0, because a plausible-looking 0 would hide a broken
    // attribution — the same rule bootstack applies to an impossible rise.
    const bool spanBad = attributed > spanUs;
    rep.unattributedMs = spanBad ? 0u
                                 : static_cast<uint32_t>((spanUs - attributed) / 1000u);

    // This iteration's longest brackets first (not the boot's: the line answers
    // "where did THIS iteration go").
    for (int i = 0; i < t.n; ++i) {
        if (t.r[i].iterUs == 0) continue;
        int at = rep.topN;
        if (at < kTopPrint) {
            ++rep.topN;
        } else {
            // Keep the four longest: displace the shortest kept entry if this
            // one beats it, otherwise drop it.
            int shortIdx = 0;
            for (int p = 1; p < kTopPrint; ++p)
                if (t.r[rep.topIdx[p]].iterUs < t.r[rep.topIdx[shortIdx]].iterUs)
                    shortIdx = p;
            if (t.r[i].iterUs <= t.r[rep.topIdx[shortIdx]].iterUs) continue;
            at = shortIdx;
            for (int p = at; p + 1 < kTopPrint; ++p) rep.topIdx[p] = rep.topIdx[p + 1];
            rep.topIdx[at] = i;
            // Re-sort the kept four, longest first.
            for (int a = 0; a < kTopPrint; ++a)
                for (int b = a + 1; b < kTopPrint; ++b)
                    if (t.r[rep.topIdx[b]].iterUs > t.r[rep.topIdx[a]].iterUs) {
                        const int tmp = rep.topIdx[a];
                        rep.topIdx[a] = rep.topIdx[b];
                        rep.topIdx[b] = tmp;
                    }
            continue;
        }
        // Insert at `at`, shifting the shorter ones right — and the insertion
        // point is where the shift STOPPED, not where it started, or the entry
        // lands at the end of the list and the line reads shortest-last.
        int p = at;
        while (p > 0 && t.r[rep.topIdx[p - 1]].iterUs < t.r[i].iterUs) {
            rep.topIdx[p] = rep.topIdx[p - 1];
            --p;
        }
        rep.topIdx[p] = i;
    }

    rep.newWorst = worst;
    rep.clockBad = t.clockBad || spanBad;
    // Copy the iteration's numbers into the report BEFORE the reset below: the
    // printer reads the report, not the table.
    for (int i = 0; i < rep.topN; ++i) rep.topUs[i] = t.r[rep.topIdx[i]].iterUs;
    rep.tableFull = t.tableFull;
    rep.nameBad = t.nameBad;
    rep.foreign = t.foreign;
    // Print when the iteration is worth explaining, when it set the boot's
    // record (so a quiet boot still states its worst), or when the probe caught
    // itself lying.
    rep.print = rep.newWorst || rep.spanMs >= kReportSpanMs || rep.clockBad
             || rep.tableFull || rep.nameBad;

    for (int i = 0; i < t.n; ++i) t.r[i].iterUs = 0;
    t.clockBad = false;    // each violation is reported once
    t.tableFull = false;
    t.nameBad = false;
    t.foreign = 0;
    return rep;
}

}  // namespace cycleprobe

// The macros main.cpp uses. Region tags are the SAME vocabulary as bootstack's:
// one vocabulary, two probes — stack depth (§1 P21) and time (§1 P22) — because
// both ask which named region of the control iteration owns something.
#ifdef CYCLEPROBE
namespace cycleprobe {
void begin();
void act(const char* tag);
void iterationBoundary();
}  // namespace cycleprobe
#define CYCLEPROBE_BEGIN()        cycleprobe::begin()
#define CYCLEPROBE_ACT(tag)       cycleprobe::act(tag)
#define CYCLEPROBE_ITERATION()    cycleprobe::iterationBoundary()
#else
// Shipping build: every site vanishes. test/test_cycleprobe fails if this branch
// ever names a real symbol again — the device half is not compiled here, so a
// real call in this branch would leave the shipping image unlinked.
#define CYCLEPROBE_BEGIN()        do {} while (0)
#define CYCLEPROBE_ACT(tag)       do {} while (0)
#define CYCLEPROBE_ITERATION()    do {} while (0)
#endif  // CYCLEPROBE
