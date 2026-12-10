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

// ---- the pure half of the deepest-FRAME question (P21's residual) -----------
// The staircase says which BRANCH held the tag when the floor moved. §1 P21's
// one residual is what sits DEEPER inside those branches: the tag is a bracket,
// not a call graph. This tracker answers it at the granularity this tree can
// instrument: every instrumented site reports how far BELOW the control task's
// own shallowest frame it ran, and the site that ran deepest is the deepest
// frame this tree can name. Frames inside third-party code (Arduino's Print,
// newlib's vsnprintf, Preferences, the NVS) are deeper still and stay
// unattributed — the printed `gap` is exactly how much deeper, so the limit
// sits in the output, not under it.
//
// Units: BYTES OF STACK USED, measured DOWNWARD from an anchor frame the probe
// took at the top of controlTask (`used`) — never an absolute address, because
// this core gives the probe no way to ask FreeRTOS for a task's stack
// allocation: `vTaskGetInfo` and `uxTaskGetSystemState` are declared but not
// compiled (configUSE_TRACE_FACILITY=0), which was checked on 2026-12-10 by
// `nm --defined-only .../sdk/esp32/lib/libfreertos.a`, where only
// `uxTaskGetStackHighWaterMark` appears. So the scale is anchored by one real
// frame address and cross-checked against a second, independent mechanism:
// FreeRTOS's watermark minus the allocation size the create site asked for
// (`floor_used = alloc - watermark`). The two must agree, and the rows that
// make them agree are graded by tools/bench_bootstack.py.
//
// The same metal run states the anchor's exact standing: the anchor is taken
// inside begin(), and a site in controlTask's own BODY reads `used=0`
// (boot:entry-0 and boot:wdt-add both did, twice), because deep()'s frame called
// from the body sits at the same depth as begin()'s frame. The anchor is the
// reference frame, not "the shallowest frame this task will ever have".
//
// Three readings are impossible and are flagged instead of absorbed, because a
// tracker that cannot lie is worth nothing:
//   * a site ABOVE the anchor frame (a negative `used`) — the anchor is not where
//     this probe thinks it is, or the sample came from elsewhere;
//   * a site deeper than the watermark says this task has ever been — the
//     watermark is the low-water point of THIS task's history, so a deeper
//     frame means this probe is reading a task other than the one it claims;
//   * a watermark below zero usage of the allocation it was created with.
struct Deep {
    long usedAt = 0;          // bytes below the anchor at the deepest site seen
    long floorUsed = 0;       // the watermark-based usage read at that moment
    const char* tag = nullptr;
    long floorBest = 0;       // deepest floor_used ever sampled, and WHO saw it:
    const char* door = nullptr;   // the doorway of the deepest chain in the machine
    bool seen = false;
    bool bad = false;         // an impossible reading happened; numbers worthless
};

struct DeepLine {
    bool print = false;       // the deepest site moved (or something is broken)
    bool violation = false;
    bool improved = false;    // this site's OWN frame is the deepest yet
    bool door = false;        // this site saw the deepest history yet
    long usedAt = 0;
    long floorUsed = 0;
    long gap = 0;             // floorUsed - usedAt: frames below this site
    const char* tag = "";
};

// The sign of `gap` is not a matter of taste, it is the cross-check. Write the
// allocation as [base, top], size `alloc`. The watermark says the LOWEST address
// this task has ever used, so the deepest usage from the top is exactly
// `floor_used = alloc - watermark`. A site sits at `anchor - used`, and the
// anchor sits some overhead BELOW the top (the entry frame FreeRTOS set up plus
// controlTask's own frame), so for any real frame in this task:
//
//     gap = floor_used - used  =  overhead + (frames below this site)  >=  0
//
// A NEGATIVE gap therefore cannot happen: the site would be below the lowest
// point the watermark has ever seen. So it is printed as a violation, the same
// class of lie as the staircase's RISE line — this probe is reading a task other
// than the one it claims, or the anchor is not on this stack. How large `gap`
// may legitimately be is a separate, leg-level question: it is the un-instrumented
// chain below the site (the probe's own frame, Arduino Print, newlib, the NVS),
// and the anchor's overhead bounds for it come from the boot's own `anchor_join`
// number, graded by tools/bench_bootstack.py against DEEP_JOIN_TOL.
constexpr uint32_t DEEP_JOIN_TOL = 512;

inline DeepLine deepStep(Deep& d, long used, long floorUsed, long alloc,
                         const char* tag) {
    DeepLine out;
    out.tag = tag ? tag : "?";
    out.usedAt = used;
    out.floorUsed = floorUsed;
    out.gap = floorUsed - used;
    if (used < 0 || floorUsed > alloc || out.gap < 0) {
        d.bad = true;                     // once bad, stays bad: no laundering
        out.violation = true;
        out.print = true;
        return out;
    }
    if (!d.seen || used > d.usedAt) {
        d.seen = true;
        d.usedAt = used;
        d.floorUsed = floorUsed;
        d.tag = out.tag;
        out.improved = true;
    }
    // The second record is the one that answers P21's residual. `used` says whose
    // OWN frame sits deepest — useful, but it is not the chain that cost the
    // depth, because the chain runs through vendor frames this tree cannot mark.
    // The watermark only ever falls, so the site sampled while the floor was at
    // its lowest is the site that was ON THE STACK when the machine got deepest:
    // its `gap` is the depth of the chain it admitted.
    if (!d.seen || floorUsed > d.floorBest) {
        d.floorBest = floorUsed;
        d.door = out.tag;
        out.door = true;
    }
    if (out.improved || out.door || out.violation) out.print = true;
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

// Report THIS frame as a candidate for the deepest frame in the machine (the §1
// P21 residual). Cheap: one address, one watermark read, one compare — and a line
// only when the deepest site moves. `force` prints the line anyway: the boot-entry
// sites are a decomposition of the entry overhead, and a site that turns out NOT
// to deepen the task still has to appear in the log, or its absence would read as
// a missing instrument rather than as a measurement.
void deep(const char* tag, bool force = false);

}  // namespace bootstack

// The macros main.cpp uses.
#define BOOTSTACK_BEGIN()         bootstack::begin()
#define BOOTSTACK_ACT(tag)        bootstack::setActivity(tag)
#define BOOTSTACK_BEAT()          bootstack::beat()
#define BOOTSTACK_CREATOR(n, s, ok) bootstack::noteCreator((n), (s), (ok))
#define BOOTSTACK_DEEP(tag)       bootstack::deep(tag)
#define BOOTSTACK_DEEP_ENTRY(tag) bootstack::deep((tag), true)

#else

// Shipping build: every site vanishes. test/test_bootstack fails if this branch
// ever names a real symbol again — the device half is not compiled here, so a
// real call in this branch would leave the shipping image unlinked.
#define BOOTSTACK_BEGIN()         do {} while (0)
#define BOOTSTACK_ACT(tag)        do {} while (0)
#define BOOTSTACK_BEAT()          do {} while (0)
#define BOOTSTACK_CREATOR(n, s, ok) do {} while (0)
#define BOOTSTACK_DEEP(tag)       do {} while (0)
#define BOOTSTACK_DEEP_ENTRY(tag) do {} while (0)

#endif  // BOOTSTACK
