// ============================================================================
// test_bootstack — the §1 P21 attribution probe must be honest before its
// output is believed.
//
// docs/REVIEW.md §1 P21: four boots of the same image put the control task's
// free-stack floor at 384 B, 592 B and twice 1908 B, and the first shout
// arrived at t+15.5 s — before the bench had sent anything. `stk=` in HB samples
// once per 5 s window and cannot say what ran inside the window, so
// env:esp32_bootstack compiles a probe whose only claim is: the FreeRTOS
// watermark never rises within a boot, so the FIRST moment it drops names the
// activity tag that was current.
//
// That claim is only worth reading if the bookkeeping under it is graded, so
// this suite calls `bootstack::step()` — the SAME function the probe's
// `beat()` calls, header-only and free of chip and console — with a planted
// boot and asks what it would print. Plus the two facts that keep the probe out
// of a diver's dive: the shipping env must not compile it, and its call sites
// must be where it claims to measure.
// ============================================================================
#include <unity.h>

#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>

#include "util/bootstack.h"

void setUp() {}
void tearDown() {}

static std::string readFile(const char* path) {
    std::ifstream f(path);
    if (!f) return {};
    std::ostringstream ss;
    ss << f.rdbuf();
    return ss.str();
}

using bootstack::Stair;
using bootstack::StairLine;

// The planted boot: the floor set early by boot traffic, one deep path in the
// air-calibration branch, another at the pre-dive record, then idle.
struct Case { const char* tag; uint32_t hwm; uint32_t cyc; };

void test_a_planted_boot_prints_its_staircase_and_nothing_else() {
    const Case seq[] = {
        {"boot:entry",           3584, 0},     // first sample
        {"boot:entry",           3584, 1},     // unchanged: milestone only
        {"aircal:gate",          1680, 42},    // a deep path: must print once
        {"aircal:gate",          1680, 50},    // unchanged: milestone only
        {"idle",                 1680, 100},   // unchanged: milestone only
        {"predive:record",       1024, 210},   // another drop
        {"idle",                 1024, 500},   // unchanged: milestone only
    };
    Stair s;
    StairLine out[8];
    int n = 0;
    for (const Case& c : seq) {
        const StairLine l = bootstack::step(s, c.hwm, c.cyc);
        if (l.print) out[n++] = l;
    }
    // 3 drops (cyc 0, 42, 210) + 4 milestone rungs (1, 50, 100, 500) = 7. An
    // unchanged value reprinted, or a drop missed, changes these counts.
    TEST_ASSERT_EQUAL_MESSAGE(7, n, "the staircase printed the wrong number of "
                                    "lines for that boot");
    int drops = 0, miles = 0;
    for (int i = 0; i < n; ++i) {
        if (out[i].drop) ++drops;
        if (out[i].mile) ++miles;
    }
    TEST_ASSERT_EQUAL_MESSAGE(3, drops, "not three drop lines");
    TEST_ASSERT_EQUAL_MESSAGE(4, miles, "not four milestone lines");

    const StairLine* deep = nullptr;
    for (int i = 0; i < n; ++i)
        if (out[i].shown == 1680 && out[i].drop) deep = &out[i];
    TEST_ASSERT_MESSAGE(deep != nullptr,
                        "the 1680 B drop never printed: the deepest path in that "
                        "boot would be invisible in the log");
    // The tag is not carried by step() (the device half prints it), but the drop
    // must be attributed to the CYCLE it happened on, which is what lets the tag
    // be read off that cycle.
    TEST_ASSERT(deep->drop && !deep->rise);

    TEST_ASSERT_EQUAL_MESSAGE(1024u, s.hwm, "the floor does not track the lowest "
                                            "value seen");
}

void test_the_milestone_ladder_fires_once_per_rung() {
    Stair s;
    const StairLine a = bootstack::step(s, 2048, 500);
    const StairLine b = bootstack::step(s, 2048, 500);
    TEST_ASSERT(a.print);            // first sample: the floor is news once
    TEST_ASSERT(!b.print);           // same value, same rung: nothing to say
    const StairLine c = bootstack::step(s, 2048, 500);
    TEST_ASSERT(!c.print);
    const StairLine d = bootstack::step(s, 2048, 1000);
    TEST_ASSERT(d.print && d.mile && !d.drop);   // the next rung, no phantom drop
}

void test_a_rising_watermark_is_reported_as_a_probe_violation() {
    Stair s;
    bootstack::step(s, 1024, 0);           // first sample
    const StairLine up = bootstack::step(s, 3584, 12);
    TEST_ASSERT_MESSAGE(up.print && up.rise,
                        "a watermark that RISES was absorbed. FreeRTOS's high "
                        "water mark cannot rise within a boot, so a trace that "
                        "says it did means the probe sampled the wrong task or "
                        "the log stitched two boots — and every tag in it is "
                        "then worthless");
    TEST_ASSERT_EQUAL_MESSAGE(1024u, s.hwm, "a rise must not move the recorded "
                                            "floor: the floor is the lowest "
                                            "value ever seen, not the last one");
}

void test_a_drop_that_needs_the_next_rung_still_prints() {
    // The property the whole attribution rests on: a drop is printed at the
    // cycle it is seen, even on a cycle that is not a milestone rung. If a drop
    // only printed on rungs, a floor reached at cyc 210 would appear in the log
    // at cyc 500 and be blamed on whatever tag was current THERE.
    Stair s;
    bootstack::step(s, 3000, 0);
    const StairLine l = bootstack::step(s, 600, 211);
    TEST_ASSERT(l.print && l.drop && !l.mile);
    TEST_ASSERT_EQUAL_MESSAGE(600u, l.shown, "the printed value is not the new floor");
}

// The probe must be provably absent from the shipping image. It prints on the
// control task (a blocking console printf at 115200 on the task that holds the
// solenoid fuse) and it samples the stack it is measuring, so an env that
// compiled it by accident would change the very thing §1 P21 is trying to
// measure — and it would add console I/O to the dive path.
void test_the_shipping_env_does_not_compile_the_probe() {
    const std::string ini = readFile("platformio.ini");
    TEST_ASSERT_MESSAGE(!ini.empty(), "cannot read platformio.ini — run from the project root");
    const size_t probeEnv = ini.find("[env:esp32_bootstack]");
    TEST_ASSERT_MESSAGE(probeEnv != std::string::npos,
                        "the P21 probe env has gone: the attribution leg has no build");
    const size_t nextEnv = ini.find("[env:", probeEnv + 1);
    const std::string probeBody = ini.substr(probeEnv, nextEnv == std::string::npos
                                                       ? std::string::npos : nextEnv - probeEnv);
    TEST_ASSERT_MESSAGE(probeBody.find("-DBOOTSTACK") != std::string::npos,
                        "esp32_bootstack no longer defines BOOTSTACK: it builds the "
                        "shipping image under a misleading name");
    const size_t ship = ini.find("[env:esp32]");
    const std::string shipBody = ini.substr(ship, ini.find("[env:", ship + 1) - ship);
    TEST_ASSERT_MESSAGE(shipBody.find("-DBOOTSTACK") == std::string::npos,
                        "BOOTSTACK is in the SHIPPING env: the probe prints on the "
                        "control task and measures a machine being watched");
    // And no other env defines it either.
    size_t at = std::string::npos, found = 0;
    while ((at = ini.find("-DBOOTSTACK", at + 1)) != std::string::npos) ++found;
    TEST_ASSERT_EQUAL_MESSAGE(1, found,
                              "-DBOOTSTACK appears in more than one env: a probe build "
                              "that is not the named one is how a dive image drifts");

    // The no-op branch has to be real no-ops, not calls to symbols that are not
    // compiled without the probe.
    const std::string hdr = readFile("src/util/bootstack.h");
    TEST_ASSERT_MESSAGE(!hdr.empty(), "cannot read src/util/bootstack.h");
    const size_t otherwise = hdr.find("#else");
    TEST_ASSERT_TRUE(otherwise != std::string::npos);
    const std::string off = hdr.substr(otherwise, hdr.find("#endif", otherwise) - otherwise);
    TEST_ASSERT_MESSAGE(off.find("bootstack::") == std::string::npos,
                        "the non-probe branch still references bootstack:: symbols: "
                        "the shipping build would not link");
}

// The probe's sites have to exist in the task it claims to attribute — otherwise
// the log it produces is a story about a loop it never instrumented.
void test_the_control_task_actually_carries_the_probe_sites() {
    const std::string main = readFile("src/main.cpp");
    TEST_ASSERT_MESSAGE(!main.empty(), "cannot read src/main.cpp");
    const size_t task = main.find("static void controlTask(");
    TEST_ASSERT_TRUE(task != std::string::npos);
    const std::string body = main.substr(task, main.find("\n}\n", task) - task);
    for (const char* s : {"BOOTSTACK_BEGIN()", "BOOTSTACK_ACT(\"boot:entry\")",
                          "BOOTSTACK_BEAT()", "BOOTSTACK_ACT(\"cycle:loop\")"})
        TEST_ASSERT_MESSAGE(body.find(s) != std::string::npos,
                            ("controlTask no longer carries " + std::string(s) +
                             ": the P21 trace would be printed from somewhere else").c_str());
    // ORDER, not just presence: the per-cycle sample must come BEFORE the tag
    // is reset to `cycle:top`. A deep branch only shows its depth on the NEXT
    // iteration's watermark, so sampling first keeps the previous iteration's
    // tag on the drop line and the attribution stays a bracket around a named
    // branch. Swap the two lines and every drop in the log reads "cycle:top".
    const size_t beat = body.find("BOOTSTACK_BEAT()");
    const size_t top = body.find("BOOTSTACK_ACT(\"cycle:top\")");
    TEST_ASSERT_TRUE(beat != std::string::npos && top != std::string::npos);
    TEST_ASSERT_MESSAGE(beat < top,
                        "controlTask now resets the tag before sampling: the P21 "
                        "staircase would blame `cycle:top` for every drop");
    // The tag set is the vocabulary tools/bench_bootstack.py grades. A tag that
    // vanishes silently turns one attribution column into "unknown".
    for (const char* t : {"cycle:top", "cycle:loop", "cycle:publish+log",
                          "aircal:sample+flash", "predive:record+console",
                          "dive:log+rows"})
        TEST_ASSERT_MESSAGE(main.find(t) != std::string::npos,
                            ("the tag " + std::string(t) + " is gone from main.cpp").c_str());
}

// The deepest-FRAME half (§1 P21's residual): the tracker must report only real
// improvements, and must refuse to report an impossible reading at all.
void test_the_deepest_frame_tracker_reports_only_improvements() {
    bootstack::Deep d;
    const long alloc = 6144;
    // First site: printed, and it is the baseline. 400 B used of 6144, the
    // watermark says the task has been 460 B deep: 60 B of frames below here.
    auto l1 = bootstack::deepStep(d, 400, 460, alloc, "beat:cycle:top");
    TEST_ASSERT_TRUE(l1.print && l1.improved && !l1.violation);
    TEST_ASSERT_EQUAL(400, l1.usedAt);
    TEST_ASSERT_EQUAL(460, l1.floorUsed);
    TEST_ASSERT_EQUAL(60, l1.gap);
    // A shallower site in a shallower branch: nothing to say.
    auto l2 = bootstack::deepStep(d, 360, 460, alloc, "cycle:loop");
    TEST_ASSERT_TRUE(!l2.print && !l2.violation);
    // A deeper one: that is the answer the leg is hunting for.
    auto l3 = bootstack::deepStep(d, 512, 540, alloc, "numfmt:render");
    TEST_ASSERT_TRUE(l3.print && l3.improved && !l3.violation);
    TEST_ASSERT_EQUAL(512, l3.usedAt);
    TEST_ASSERT_EQUAL_STRING("numfmt:render", d.tag);
    // Equal depth is not an improvement: the first frame to reach the bottom owns
    // the line, so two branches cannot both claim it in one boot.
    auto l4 = bootstack::deepStep(d, 512, 540, alloc, "aircal:gate-print");
    TEST_ASSERT_TRUE(!l4.print);
    TEST_ASSERT_EQUAL_STRING("numfmt:render", d.tag);
}

void test_a_frame_above_the_anchor_is_a_violation() {
    // The anchor is the probe's REFERENCE frame (metal 2026-12-10: body sites read
    // used=0 exactly, never negative). A site ABOVE it by any amount means the
    // anchor is not where the probe thinks it is, and every `used` number in the
    // file is then measured from the wrong place.
    bootstack::Deep d;
    auto l = bootstack::deepStep(d, -16, 460, 6144, "aircal:store-put");
    TEST_ASSERT_MESSAGE(l.print && l.violation,
                        "a frame above the probe's own anchor was absorbed");
    TEST_ASSERT_TRUE(d.bad);
    // And the tracker stays bad: a later sane site must not launder the lie.
    auto m = bootstack::deepStep(d, 400, 460, 6144, "cycle:top");
    TEST_ASSERT_TRUE(d.bad);
    TEST_ASSERT_TRUE(!m.violation);
}

void test_a_frame_deeper_than_the_watermark_allows_is_a_violation() {
    // The watermark is the low-water point of THIS task's history, so an
    // instrumented frame below it means the probe is not reading the task it
    // claims — the same class of lie as the staircase's RISE line. Arithmetically
    // that is `gap = floor_used - used < 0`, and the sign is what makes the
    // two mechanisms cross-check each other: a site's own address arithmetic
    // cannot read deeper than the vendor's count of this task's history.
    bootstack::Deep d;
    auto l = bootstack::deepStep(d, 5000, 120, 6144, "numfmt:render");
    TEST_ASSERT_MESSAGE(l.print && l.violation,
                        "a site deeper than the task's watermark was absorbed");
    TEST_ASSERT_TRUE(d.bad);
    TEST_ASSERT_EQUAL(120 - 5000, l.gap);
    // A frame deeper than the allocation was ever sized for is the same class.
    bootstack::Deep e;
    auto m = bootstack::deepStep(e, 400, 6200, 6144, "predive:record-post");
    TEST_ASSERT_MESSAGE(m.print && m.violation,
                        "usage beyond the task's allocation was absorbed");
    TEST_ASSERT_TRUE(e.bad);
    // The edge itself is graded: gap == 0 is a reading (the site IS the deepest
    // point so far), one byte under it is a violation.
    bootstack::Deep f;
    TEST_ASSERT_TRUE(!bootstack::deepStep(f, 400, 400, 6144, "aircal:save-call")
                          .violation);
    bootstack::Deep h;
    TEST_ASSERT_TRUE(bootstack::deepStep(h, 400, 399, 6144, "aircal:save-call")
                         .violation);
}

// The sites are the question. If one of P21's three tagged deep branches loses its
// instrumented frame, the leg silently answers a different question and the log
// still looks full.
void test_the_deep_sites_sit_where_P21s_residual_asked() {
    const std::string main = readFile("src/main.cpp");
    TEST_ASSERT_MESSAGE(!main.empty(), "cannot read src/main.cpp");
    for (const char* s : {"BOOTSTACK_DEEP(\"aircal:gate-print\")",
                          "BOOTSTACK_DEEP(\"aircal:save-call\")",
                          "BOOTSTACK_DEEP(\"predive:record-post\")",
                          "BOOTSTACK_DEEP(\"predive:console-print\")"})
        TEST_ASSERT_MESSAGE(main.find(s) != std::string::npos,
                            (std::string("main.cpp no longer carries ") + s +
                             ": P21's deepest-callee leg would not see that branch")
                                .c_str());
    // The entry overhead is metered, not assumed: 2026-12-10's leg found a fresh
    // control task reporting ~2 KB of its 6144 B used at its first watermark read,
    // and a trace without these two sites cannot say what that 2 KB is.
    for (const char* s : {"BOOTSTACK_DEEP_ENTRY(\"boot:entry-0\")",
                          "BOOTSTACK_DEEP_ENTRY(\"boot:wdt-add\")"})
        TEST_ASSERT_MESSAGE(main.find(s) != std::string::npos,
                            (std::string("main.cpp no longer carries ") + s +
                             ": the entry overhead would be an assumption again")
                                .c_str());
    const std::string nf = readFile("src/util/numfmt.cpp");
    TEST_ASSERT_MESSAGE(nf.find("BOOTSTACK_DEEP(\"numfmt:render\")") != std::string::npos,
                        "numfmt::render lost its deep site: the chokepoint every "
                        "printed number crosses went uninstrumented");
    const std::string cs = readFile("src/comms/cal_store.cpp");
    TEST_ASSERT_MESSAGE(cs.find("BOOTSTACK_DEEP(\"aircal:store-put\")") != std::string::npos,
                        "calstore::saveAirPoint lost its deep site");
}

// The doorway record is the half that answers the residual: the site sampled
// while the floor was lowest was ON THE STACK when the machine got deepest, even
// if its own frame is not the deepest frame. Two sites, one inside a deep chain:
// the winner must be the one that SAW the deeper history.
void test_the_doorway_is_whoever_saw_the_deepest_history() {
    bootstack::Deep d;
    auto a = bootstack::deepStep(d, 500, 520, 6144, "numfmt:render");
    TEST_ASSERT_TRUE(a.improved && a.door);
    TEST_ASSERT_EQUAL_STRING("numfmt:render", d.door);
    // A shallower frame that is standing in front of a much deeper chain:
    auto b = bootstack::deepStep(d, 300, 2680, 6144, "aircal:store-put");
    TEST_ASSERT_TRUE(b.print && b.door && !b.improved);
    TEST_ASSERT_EQUAL_STRING("aircal:store-put", d.door);
    TEST_ASSERT_EQUAL(2680, d.floorBest);
    TEST_ASSERT_EQUAL(2380, b.gap);          // the chain this site admitted
    // And the own-frame record still says numfmt sits deepest of the marked frames:
    TEST_ASSERT_EQUAL_STRING("numfmt:render", d.tag);
    TEST_ASSERT_EQUAL(500, d.usedAt);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_a_planted_boot_prints_its_staircase_and_nothing_else);
    RUN_TEST(test_the_milestone_ladder_fires_once_per_rung);
    RUN_TEST(test_a_rising_watermark_is_reported_as_a_probe_violation);
    RUN_TEST(test_a_drop_that_needs_the_next_rung_still_prints);
    RUN_TEST(test_the_shipping_env_does_not_compile_the_probe);
    RUN_TEST(test_the_control_task_actually_carries_the_probe_sites);
    RUN_TEST(test_the_deepest_frame_tracker_reports_only_improvements);
    RUN_TEST(test_a_frame_above_the_anchor_is_a_violation);
    RUN_TEST(test_a_frame_deeper_than_the_watermark_allows_is_a_violation);
    RUN_TEST(test_the_deep_sites_sit_where_P21s_residual_asked);
    RUN_TEST(test_the_doorway_is_whoever_saw_the_deepest_history);
    return UNITY_END();
}
