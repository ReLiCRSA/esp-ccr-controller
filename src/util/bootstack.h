// ============================================================================
// bootstack — WHO costs the control task its stack, and WHEN. Bench probe only.
//
// Why (docs/REVIEW.md §1 P21, opened 2026-12-04). Four boots of the same image
// gave control-task free-stack floors of 384 B, 592 B and twice 1908 B — a 1.5 KB
// spread — and the deepest two shouted `** stack low:` from the firmware's own
// tripwire. Two single-command attributions ruled out `TEST CELLS` and `CHECK`
// as the deepest caller, so the deep path is somewhere in the boot traffic, and
// nothing in the tree can name it: `stk=` in HB is one number per 5 s window,
// and the window does not say what ran inside it.
//
// What the probe does is exploit the one property FreeRTOS's watermark already
// has: `uxTaskGetStackHighWaterMark()` only ever gets SMALLER. So the first
// moment it drops is the first moment the deepest path in the machine's history
// ran, and whatever activity tag this module was holding at that moment is the
// attribution. The output is a monotone staircase of `BOOTSTACK:` lines, each
// naming the tag, the elapsed time, the new watermark and the cycle count — plus
// a milestone line at named cycle counts so a boot with NO drop still says what
// its floor was and when it was already fixed.
//
// THE SPLIT THAT KEEPS THIS HOST-TESTABLE: the staircase's decision table —
// `bootstack::step()`, below, header-only and free of chip and console — is
// what BOTH the device half (`beat()` in bootstack.cpp) and the host fixtures
// (test/test_bootstack) run. So the graded code and the running code are the
// same code; there is no second model to drift.
//
// WHAT IT CANNOT PROVE, stated here so its output is not over-read:
//   * the tag is the activity THIS task believed it was running. It is a bracket
//     (the drop happened between two tagged points), not a call graph;
//   * the watermark is per-task, so a drop can only be attributed to work the
//     control task itself did. Other tasks' stacks are registered separately
//     (`noteCreator`) and reported as creator steps, not as control-task cost;
//   * the probe's own frames add a few bytes of depth at the moments it samples.
//     It is a probe, so it measures a machine that is being watched — which is
//     why the shipping build never compiles the device half
//     (env:esp32_bootstack only; test/test_bootstack fails if that changes).
// ============================================================================
#pragma once
#include <cstdint>

namespace bootstack {

// ---- the pure half: the staircase's decision table -------------------------
// No chip, no console, no allocation. `hwm` is whatever the caller read from
// FreeRTOS; `cyc` is the control iteration count.
struct Stair {
    uint32_t hwm = 0;        // lowest watermark seen; 0 = never sampled
    uint32_t lastMile = 0;   // highest milestone rung already reported
};

struct StairLine {
    bool print = false;
    bool drop = false;       // the floor moved down (or the first sample)
    bool mile = false;       // a milestone rung, so a quiet boot has a history
    bool rise = false;       // IMPOSSIBLE within a boot: the probe is lying
    uint32_t shown = 0;      // the watermark value to print
};

// Milestone ladder: dense early (the §1 P21 floor is set in the first seconds),
// sparse later. A boot whose floor never moves still gets its history.
inline bool isMilestone(uint32_t cyc) {
    static const uint32_t kMiles[] = {1, 2, 3, 5, 10, 20, 50, 100, 200, 500,
                                      1000, 2000, 5000, 10000, 20000, 50000};
    for (uint32_t m : kMiles)
        if (cyc == m) return true;
    return false;
}

inline StairLine step(Stair& s, uint32_t hwm, uint32_t cyc) {
    StairLine out;
    const bool first = (s.hwm == 0);
    out.drop = first || (hwm < s.hwm);
    out.mile = isMilestone(cyc) && (cyc > s.lastMile);
    // A watermark that goes UP cannot happen within one boot — FreeRTOS's high
    // water mark only ever falls. So a rise is printed as a violation instead of
    // absorbed: tools/bench_bootstack.py grades its absence, because a rise means
    // this probe sampled a task other than the one it claims, or the capture
    // stitched two boots together, and every tag in the file is then worthless.
    out.rise = (!first) && (hwm > s.hwm);
    out.print = out.drop || out.mile || out.rise;
    if (out.drop) s.hwm = hwm;
    if (out.mile) s.lastMile = cyc;
    out.shown = out.drop ? s.hwm : hwm;
    return out;
}

}  // namespace bootstack

// ---- the device half: compiled only into the probe build --------------------
#ifdef BOOTSTACK

#include <cstddef>

namespace bootstack {

// Call once, as early as the console exists, from inside the task whose stack is
// being attributed (ControlTask's).
void begin();

// Set the activity tag the next drop will be blamed on. Short literals only:
// the tag is printed as-is and grep'd by tools/bench_bootstack.py.
void setActivity(const char* tag);

// Sample at a control-cycle boundary and print if the staircase has anything to
// say. The probe counts the iterations itself: the shipping build must not carry
// a counter variable it never reads.
void beat();

// Register another task's creation, so the boot's task-allocation steps appear
// in the trace beside the control task's floor instead of being guessed at.
void noteCreator(const char* name, uint32_t stackBytes, bool ok);

}  // namespace bootstack

// The macros main.cpp uses.
#define BOOTSTACK_BEGIN()         bootstack::begin()
#define BOOTSTACK_ACT(tag)        bootstack::setActivity(tag)
#define BOOTSTACK_BEAT()          bootstack::beat()
#define BOOTSTACK_CREATOR(n, s, ok) bootstack::noteCreator((n), (s), (ok))

#else

// Shipping build: every site vanishes. test/test_bootstack fails if this branch
// ever names a real symbol again — the device half is not compiled here, so a
// real call in this branch would leave the shipping image unlinked.
#define BOOTSTACK_BEGIN()         do {} while (0)
#define BOOTSTACK_ACT(tag)        do {} while (0)
#define BOOTSTACK_BEAT()          do {} while (0)
#define BOOTSTACK_CREATOR(n, s, ok) do {} while (0)

#endif  // BOOTSTACK
