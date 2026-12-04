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

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_a_planted_boot_prints_its_staircase_and_nothing_else);
    RUN_TEST(test_the_milestone_ladder_fires_once_per_rung);
    RUN_TEST(test_a_rising_watermark_is_reported_as_a_probe_violation);
    RUN_TEST(test_a_drop_that_needs_the_next_rung_still_prints);
    RUN_TEST(test_the_shipping_env_does_not_compile_the_probe);
    RUN_TEST(test_the_control_task_actually_carries_the_probe_sites);
    return UNITY_END();
}
