// ============================================================================
// test_cycleprobe — the §1 P22 period-attribution probe's decision table,
// graded on the host.
//
// Same discipline as test_bootstack: the table under test is the SAME code the
// device half runs (cycleprobe::mark()/step() in the header), so there is no
// second model to drift. And the same guard: the probe must be provably absent
// from the shipping image, because it prints on the task it measures.
// ============================================================================
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

#include <unity.h>

#include "util/cycleprobe.h"

using cycleprobe::Report;
using cycleprobe::Trace;
using cycleprobe::kMaxRegions;
using cycleprobe::kNameLen;

static std::string readFile(const char* path) {
    FILE* f = std::fopen(path, "rb");
    if (!f) return {};
    std::string out;
    char buf[4096];
    size_t got;
    while ((got = std::fread(buf, 1, sizeof buf, f)) > 0) out.append(buf, got);
    std::fclose(f);
    return out;
}

void setUp() {}
void tearDown() {}

// A name in the report's top list? Names are kept in the trace; the report
// carries indices into it.
static bool namesTag(const Trace& t, const Report& r, const char* tag) {
    for (int i = 0; i < r.topN; ++i)
        if (r.topIdx[i] >= 0 && std::strcmp(t.r[r.topIdx[i]].name, tag) == 0) return true;
    return false;
}

// The instrumented iteration: brackets tile the iteration, then the boundary
// closes it. Times in microseconds.
static Report runIteration(Trace& t, uint64_t startUs,
                           const std::vector<std::pair<const char*, uint64_t>>& regions) {
    // Brackets tile the iteration: each mark opens the named region at `now` and
    // closes the previous one there; step() closes the last one at the end.
    uint64_t now = startUs;
    for (const auto& reg : regions) {
        cycleprobe::mark(t, reg.first, now);
        now += reg.second;
    }
    return cycleprobe::step(t, now, startUs);
}

// A stretch with a NAME is a call to fix: the report must attribute it and print.
void test_an_attributed_stretch_names_the_region_that_owns_it() {
    Trace t;
    // 662 ms iteration: 400 in the publish/log tail, 200 in the pre-dive runner,
    // 60 ms of un-bracketed time.
    const Report r = runIteration(t, 1000000,
                                  {{"cycle:top", 5000},
                                   {"cycle:config-read", 5000},
                                   {"cycle:loop", 20000},
                                   {"cycle:publish+log", 400000},
                                   {"predive:record+console", 200000}});
    TEST_ASSERT_TRUE_MESSAGE(r.print, "a 662 ms iteration printed nothing");
    TEST_ASSERT_TRUE_MESSAGE(r.newWorst, "the first iteration is the boot's record");
    TEST_ASSERT_EQUAL_UINT32(630u, r.spanMs);   // 5+5+20+400+200 = 630 ms
    TEST_ASSERT_EQUAL_UINT32(630u, r.attributedMs);
    TEST_ASSERT_EQUAL_UINT32(0u, r.unattributedMs);
    TEST_ASSERT_TRUE_MESSAGE(namesTag(t, r, "cycle:publish+log"),
                             "the longest bracket was not named");
    TEST_ASSERT_TRUE_MESSAGE(namesTag(t, r, "predive:record+console"),
                             "the second-longest bracket was not named");
    // Longest FIRST: the line is read top-down.
    TEST_ASSERT_TRUE(r.topN >= 2);
    // LONGEST first, not registration order: the 400 ms tail beats the 200 ms
    // runner even though the runner is registered later and the loop is first.
    TEST_ASSERT_TRUE(r.topIdx[0] >= 0 && r.topIdx[1] >= 0);
    TEST_ASSERT_EQUAL_STRING_MESSAGE("cycle:publish+log", t.r[r.topIdx[0]].name,
                                     "the report does not lead with the longest bracket");
    TEST_ASSERT_EQUAL_STRING_MESSAGE("predive:record+console", t.r[r.topIdx[1]].name,
                                     "the second-longest bracket is not second");
    TEST_ASSERT_EQUAL_STRING_MESSAGE("cycle:loop", t.r[r.topIdx[2]].name,
                                     "third place is wrong");
}

// Brackets TILE between iteration boundaries, so the only time that is NOT
// attributed is the head before the first ACT and the tail after the last. That
// head is where an unscheduled or preempted iteration lives, and the probe must
// show it as unattributed instead of folding it into the first bracket.
void test_time_outside_the_brackets_stays_unattributed() {
    Trace t;
    const uint64_t start = 2000000;
    // Nothing marked for the first 680 ms of the iteration: that is the wait, or
    // this task not being scheduled. Then a 20 ms bracket, then the boundary.
    cycleprobe::mark(t, "cycle:loop", start + 680000);
    const Report r = cycleprobe::step(t, start + 700000, start);
    TEST_ASSERT_TRUE(r.print);
    TEST_ASSERT_EQUAL_UINT32(700u, r.spanMs);
    TEST_ASSERT_EQUAL_UINT32(20u, r.attributedMs);
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(680u, r.unattributedMs,
                                     "the probe folded 680 ms outside any bracket into one");
    TEST_ASSERT_TRUE(namesTag(t, r, "cycle:loop"));
    // And the boot's total knows the same region ran, so a later line cannot
    // claim the whole boot was idle.
    TEST_ASSERT_TRUE(t.r[0].totalUs >= 20000u);
}

// Coherence with HB: the probe's span must be the same quantity `worst=` is, and
// the boot's record must be tracked so a quiet boot still states its worst.
void test_the_worst_span_is_tracked_across_the_boot() {
    Trace t;
    uint64_t start = 0;
    for (int i = 0; i < 5; ++i) {
        cycleprobe::mark(t, "cycle:top", start + 1000);
        const uint32_t spanUs = 20000u + 5000u * static_cast<uint32_t>(i);   // growing
        const Report r = cycleprobe::step(t, start + spanUs, start);
        TEST_ASSERT_TRUE_MESSAGE(r.newWorst, "a longer iteration did not set the record");
        TEST_ASSERT_TRUE_MESSAGE(r.print, "a record-setting iteration printed nothing");
        start += spanUs;
    }
    // A shorter iteration must NOT set the record and must NOT print.
    cycleprobe::mark(t, "cycle:top", start + 1000);
    const Report r = cycleprobe::step(t, start + 5000, start);
    TEST_ASSERT_FALSE_MESSAGE(r.newWorst, "a shorter iteration set the boot's record");
    TEST_ASSERT_FALSE_MESSAGE(r.print, "a quiet short iteration printed anyway");
    TEST_ASSERT_EQUAL_UINT32(40u, t.worstSpanUs / 1000u);   // 20+5*4 = 40 ms
    TEST_ASSERT_EQUAL_UINT32(5u, t.worstIter);
}

// Impossible arithmetic is reported, not absorbed — the same rule bootstack
// applies to a watermark that rises. A bracket longer than the iteration, or a
// boundary that moves backwards, means the probe is lying.
void test_impossible_bookkeeping_is_a_violation_not_a_zero() {
    Trace t;
    const uint64_t start = 5000000;
    cycleprobe::mark(t, "cycle:top", start + 900000);     // opened AFTER the start
    cycleprobe::mark(t, "cycle:loop", start + 100000);    // boundary moves backwards
    const Report r = cycleprobe::step(t, start + 950000, start);
    TEST_ASSERT_TRUE_MESSAGE(r.clockBad,
                             "a clock boundary moving backwards was absorbed silently");
    TEST_ASSERT_TRUE(r.print);
}

// The table is bounded; a tag that does not fit must never be mapped onto
// another region's slot — that would attribute one region's time to another's
// name, which is worse than saying nothing.
void test_a_full_table_reports_instead_of_misattributing() {
    // Distinct tags until the table is full, then -1 and a reported condition.
    Trace f;
    char name[8];
    for (int i = 0; i < kMaxRegions; ++i) {
        std::snprintf(name, sizeof name, "r%d", i);
        TEST_ASSERT_NOT_EQUAL(-1, cycleprobe::slotFor(f, name));
    }
    TEST_ASSERT_EQUAL(-1, cycleprobe::slotFor(f, "r99"));
    TEST_ASSERT_NOT_EQUAL(-1, cycleprobe::slotFor(f, "r0"));   // a known tag still resolves
    const uint64_t start = 7000000;
    cycleprobe::mark(f, "r0", start);
    const Report r = cycleprobe::step(f, start + 400000, start);
    TEST_ASSERT_TRUE_MESSAGE(r.tableFull,
                             "a dropped tag was absorbed: some time would be unaccounted "
                             "without the line saying so");
    TEST_ASSERT_TRUE(r.print);
    TEST_ASSERT_EQUAL_INT(kMaxRegions, f.n);
}

// A tag that ran on a task other than the measured one is not this task's time.
// The storage split of 2026-12-06 (§1 P22, owner ruling B: the LittleFS commit
// left ControlTask) put the surface store's brackets on HudTask, so the probe
// will meet foreign calls now by design — and the count has to reach the print,
// because a probe that silently drops work is the failure mode this whole file
// exists to catch.
void test_foreign_work_is_counted_and_published_never_attributed() {
    Trace t;
    const uint64_t start = 9000000;
    cycleprobe::mark(t, "cycle:loop", start);
    t.foreign = 3;                       // what act() does for an off-task tag
    const Report r = cycleprobe::step(t, start + 50000, start);
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(3u, r.foreign,
                                     "the probe swallowed foreign tags without saying so");
    TEST_ASSERT_TRUE_MESSAGE(r.print,
                             "a probe that had to leave work unexplained printed nothing");
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(0u, t.r[0].iterUs,
                                     "foreign work was charged into a region's total");
    // Reported once, like every other violation: the next iteration starts clean.
    const Report again = cycleprobe::step(t, start + 100000, start + 50000);
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(0u, again.foreign,
                                     "the foreign count leaked into the next iteration");
}

// The probe is a bench build. It prints on the control task it measures, so an
// env that compiled it by accident would change the thing §1 P22 is measuring
// — and the shipping image must not carry an iteration counter it never reads.
void test_the_shipping_env_does_not_compile_the_probe() {
    const std::string ini = readFile("platformio.ini");
    TEST_ASSERT_MESSAGE(!ini.empty(), "cannot read platformio.ini — run from the project root");
    const size_t probeEnv = ini.find("[env:esp32_cycleprobe]");
    TEST_ASSERT_MESSAGE(probeEnv != std::string::npos,
                        "the P22 probe env has gone: the attribution leg has no build");
    const size_t nextEnv = ini.find("[env:", probeEnv + 1);
    const std::string body = ini.substr(probeEnv, nextEnv == std::string::npos
                                                    ? std::string::npos : nextEnv - probeEnv);
    TEST_ASSERT_MESSAGE(body.find("-DCYCLEPROBE") != std::string::npos,
                        "esp32_cycleprobe no longer defines CYCLEPROBE: it builds the "
                        "shipping image under a misleading name");

    const size_t ship = ini.find("[env:esp32]");
    const std::string shipBody = ini.substr(ship, ini.find("[env:", ship + 1) - ship);
    TEST_ASSERT_MESSAGE(shipBody.find("-DCYCLEPROBE") == std::string::npos,
                        "CYCLEPROBE is in the SHIPPING env: the probe prints on the "
                        "control task and measures a machine being watched");
    size_t at = std::string::npos, found = 0;
    while ((at = ini.find("-DCYCLEPROBE", at + 1)) != std::string::npos) ++found;
    TEST_ASSERT_EQUAL_MESSAGE(1, found,
                              "-DCYCLEPROBE appears in more than one env: a probe build "
                              "that is not the named one is how a dive image drifts");

    const std::string hdr = readFile("src/util/cycleprobe.h");
    TEST_ASSERT_MESSAGE(!hdr.empty(), "cannot read src/util/cycleprobe.h");
    const size_t otherwise = hdr.rfind("#else");
    TEST_ASSERT_TRUE(otherwise != std::string::npos);
    const std::string off = hdr.substr(otherwise, hdr.find("#endif", otherwise) - otherwise);
    TEST_ASSERT_MESSAGE(off.find("cycleprobe::") == std::string::npos,
                        "the non-probe branch still references cycleprobe:: symbols: "
                        "the shipping build would not link");
}

// One vocabulary, two probes: every region the stack probe names is timed too,
// so a §1 P21 attribution and a §1 P22 attribution can be read side by side —
// and a site added to one and forgotten in the other is caught here.
void test_the_two_probes_share_one_region_vocabulary() {
    const std::string main = readFile("src/main.cpp");
    TEST_ASSERT_MESSAGE(!main.empty(), "cannot read src/main.cpp");
    size_t at = std::string::npos;
    int stackSites = 0, paired = 0;
    while ((at = main.find("BOOTSTACK_ACT(\"", at + 1)) != std::string::npos) {
        ++stackSites;
        const size_t end = main.find("\")", at);
        TEST_ASSERT_TRUE(end != std::string::npos);
        const std::string tag = main.substr(at + 15, end - at - 15);
        if (main.find("CYCLEPROBE_ACT(\"" + tag + "\")") != std::string::npos) ++paired;
    }
    TEST_ASSERT_MESSAGE(stackSites >= 10,
                        "the control task's stack-probe sites vanished: this test can no "
                        "longer compare the two vocabularies");
    TEST_ASSERT_EQUAL_MESSAGE(stackSites, paired,
                              "a region is tagged for the stack probe but not timed by the "
                              "period probe: the two attributions no longer describe the "
                              "same iteration");
    TEST_ASSERT_TRUE_MESSAGE(main.find("CYCLEPROBE_ITERATION()") != std::string::npos,
                             "the period probe lost its iteration boundary: spans would "
                             "never close");
    TEST_ASSERT_TRUE_MESSAGE(main.find("CYCLEPROBE_BEGIN()") != std::string::npos,
                             "the period probe is never started");
}

// The probe prints on the task it measures, so its printf is itself time inside a
// bracket. It must open a NAMED bracket before printing: without one, every printed
// iteration blames the probe's own cost on whichever firmware region happened to be
// open, which is the exact mistake this probe exists to avoid. The bench grader
// counts that region on neither side of the split, so the two names have to agree.
void test_the_probe_names_its_own_print_cost() {
    const std::string dev = readFile("src/util/cycleprobe.cpp");
    TEST_ASSERT_MESSAGE(!dev.empty(), "cannot read src/util/cycleprobe.cpp");
    TEST_ASSERT_MESSAGE(dev.find("cycle:probe-print") != std::string::npos,
                        "the device half no longer brackets its own printf: the probe's "
                        "print cost would be attributed to a firmware region");
    const std::string tool = readFile("tools/bench_cycleprobe.py");
    TEST_ASSERT_MESSAGE(!tool.empty(), "cannot read tools/bench_cycleprobe.py — the "
                                       "capture grader is part of this leg's witness");
    TEST_ASSERT_MESSAGE(tool.find("cycle:probe-print") != std::string::npos,
                        "the grader does not know the probe's print region: a span the "
                        "probe caused itself would be accepted as an answer");
}

// The table is bounded, so the vocabulary has to fit: a full table REPORTS and
// leaves time unattributed, which means the probe goes blind on the exact question
// §1 P22 asks. This counts what main.cpp actually states and fails when it outgrows
// the table, so the overflow is caught on the host instead of in a bench capture.
void test_the_region_table_holds_the_whole_vocabulary() {
    const std::string main = readFile("src/main.cpp");
    TEST_ASSERT_MESSAGE(!main.empty(), "cannot read src/main.cpp");
    const std::string dev = readFile("src/util/cycleprobe.cpp");
    TEST_ASSERT_MESSAGE(dev.find("cycle:probe-print") != std::string::npos,
                        "the device half no longer brackets its own print");
    std::vector<std::string> tags{"cycle:probe-print"};
    // The 2026-12-05 P25 leg tagged the surface append path where it actually
    // lives — session_wiring.cpp's seams and surface_store.cpp's internals —
    // so the vocabulary test scans every file that states tags, not main.cpp
    // alone. A tag outside main.cpp would overflow the table unnoticed
    // otherwise, and an overflowing probe reports instead of attributing.
    const char* tagged[] = {"src/main.cpp", "src/comms/session_wiring.cpp",
                            "src/log/surface_store.cpp"};
    for (const char* file : tagged) {
        const std::string src = (std::string(file) == "src/main.cpp")
                                    ? main : readFile(file);
        TEST_ASSERT_MESSAGE(!src.empty(),
                            (std::string("cannot read ") + file).c_str());
        size_t at = std::string::npos;
        while ((at = src.find("CYCLEPROBE_ACT(\"", at + 1)) != std::string::npos) {
            const size_t end = src.find("\")", at);
            if (end == std::string::npos) break;
            const std::string tag = src.substr(at + 16, end - at - 16);
            bool seen = false;
            for (const auto& t : tags)
                if (t == tag) { seen = true; break; }
            if (!seen) tags.push_back(tag);
        }
    }
    TEST_ASSERT_MESSAGE(static_cast<int>(tags.size()) <= cycleprobe::kMaxRegions,
                        (std::string("the control task names ") + std::to_string(tags.size())
                         + " regions and the probe's table holds "
                         + std::to_string(cycleprobe::kMaxRegions)
                         + ": raise kMaxRegions, or the probe reports an overflow "
                         "instead of attributing the stretch").c_str());
}

// A tag longer than the name table is REFUSED and reported. This is not a
// hypothetical: the probe's first metal build sized the table at 24 chars, the tag
// "cycle:fuse-check+sensorcopy" is 27, and the truncation made every ACT of that
// region register a NEW slot until the table filled — the probe blind mid-leg. A
// truncated name is worse than a refused one because it silently mis-attributes.
void test_a_tag_too_long_for_the_name_table_is_refused_not_truncated() {
    Trace t;
    const char* longTag = "cycle:this-region-name-is-far-too-long-to-fit";
    TEST_ASSERT_EQUAL_MESSAGE(-1, cycleprobe::slotFor(t, longTag),
                              "an over-long tag was accepted: its name would be cut, and "
                              "the next ACT of it would look like a different region");
    TEST_ASSERT_EQUAL_INT(0, t.n);
    const uint64_t start = 9000000;
    cycleprobe::mark(t, longTag, start);
    const Report r = cycleprobe::step(t, start + 300000, start);
    TEST_ASSERT_TRUE_MESSAGE(r.nameBad,
                             "the refused tag left no trace: its time would simply vanish");
    TEST_ASSERT_TRUE(r.print);
    TEST_ASSERT_EQUAL_UINT32(0u, r.attributedMs);
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(300u, r.unattributedMs,
                                     "a refused tag's time must land in unattributed, "
                                     "never in a stranger's bracket");
}

// Every tag in the vocabulary has to FIT the name table and the region table —
// caught on the host, not in a bench capture that goes blind half-way through.
void test_every_region_tag_fits_the_tables() {
    const std::string main = readFile("src/main.cpp");
    TEST_ASSERT_MESSAGE(!main.empty(), "cannot read src/main.cpp");
    size_t at = std::string::npos, longest = 0;
    int sites = 0;
    while ((at = main.find("CYCLEPROBE_ACT(\"", at + 1)) != std::string::npos) {
        const size_t end = main.find("\")", at);
        if (end == std::string::npos) break;
        const std::string tag = main.substr(at + 16, end - at - 16);
        ++sites;
        if (tag.size() > longest) longest = tag.size();
        TEST_ASSERT_MESSAGE(tag.size() < static_cast<size_t>(kNameLen),
                            (std::string("region tag ") + tag + " is "
                             + std::to_string(tag.size()) + " chars; the name table holds "
                             + std::to_string(kNameLen - 1)).c_str());
    }
    TEST_ASSERT_MESSAGE(sites >= 10, "no cycleprobe sites found in main.cpp");
}

// The attribution line's numbers have to ride IN the report. The probe's first
// metal capture printed `attr=508ms` with four regions listed as `=0ms`: the
// printer read the live table, which step() has already zeroed for the next
// iteration. A line whose total and whose parts disagree is worse than no line.
void test_the_report_carries_its_own_numbers() {
    Trace t;
    const uint64_t start = 10000000;
    cycleprobe::mark(t, "cycle:top", start);
    cycleprobe::mark(t, "cycle:publish+log", start + 20000);
    const Report r = cycleprobe::step(t, start + 508000, start);
    TEST_ASSERT_TRUE(r.print);
    TEST_ASSERT_EQUAL_UINT32(508u, r.spanMs);
    TEST_ASSERT_TRUE_MESSAGE(r.topN >= 1, "no bracket was listed for a 508 ms iteration");
    TEST_ASSERT_TRUE_MESSAGE(r.topUs[0] > 0u,
                             "the listed bracket carries no number: the printer would "
                             "print a 0 ms region beside a 508 ms total");
    uint32_t sum = 0;
    for (int i = 0; i < r.topN; ++i) {
        TEST_ASSERT_TRUE(r.topIdx[i] >= 0);
        sum += r.topUs[i] / 1000u;
    }
    TEST_ASSERT_TRUE_MESSAGE(sum <= r.attributedMs,
                             "the listed brackets add up past the attributed total");
    // And the table really is cleared by then — which is exactly why the copy
    // above is load-bearing.
    TEST_ASSERT_EQUAL_UINT32(0u, t.r[r.topIdx[0]].iterUs);
}

// Two regions whose tags share a prefix must stay SEPARATE rows. main.cpp really
// does carry `cycle:fuse-check+sensorcopy` and `cycle:fuse+pin`, and the first metal
// build of this probe looked up names with strncmp over the fixed width: the moment a
// name was truncated, the lookup missed and every ACT registered a brand-new slot
// until the table filled — the probe blind mid-leg. Prefix matching is the bug.
void test_two_region_tags_sharing_a_prefix_stay_separate_regions() {
    Trace t;
    const int a = cycleprobe::slotFor(t, "cycle:fuse-check+sensorcopy");
    const int b = cycleprobe::slotFor(t, "cycle:fuse+pin");
    TEST_ASSERT_TRUE_MESSAGE(a >= 0 && b >= 0, "a real region tag was refused");
    TEST_ASSERT_TRUE_MESSAGE(a != b, "two different regions share one slot");
    const uint64_t start = 4000000;
    cycleprobe::mark(t, "cycle:fuse-check+sensorcopy", start);
    cycleprobe::mark(t, "cycle:loop", start + 10000);
    cycleprobe::mark(t, "cycle:fuse+pin", start + 20000);
    const Report r = cycleprobe::step(t, start + 30000, start);
    TEST_ASSERT_EQUAL_UINT32(30u, r.attributedMs);
    int same = 0;
    for (int i = 0; i < t.n; ++i)
        if (t.r[i].totalUs == 10000) ++same;
    TEST_ASSERT_EQUAL_MESSAGE(3, same,
                              "the two prefixed regions' times merged into one bracket");
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_an_attributed_stretch_names_the_region_that_owns_it);
    RUN_TEST(test_time_outside_the_brackets_stays_unattributed);
    RUN_TEST(test_the_worst_span_is_tracked_across_the_boot);
    RUN_TEST(test_impossible_bookkeeping_is_a_violation_not_a_zero);
    RUN_TEST(test_a_full_table_reports_instead_of_misattributing);
    RUN_TEST(test_foreign_work_is_counted_and_published_never_attributed);
    RUN_TEST(test_the_shipping_env_does_not_compile_the_probe);
    RUN_TEST(test_the_two_probes_share_one_region_vocabulary);
    RUN_TEST(test_the_probe_names_its_own_print_cost);
    RUN_TEST(test_the_region_table_holds_the_whole_vocabulary);
    RUN_TEST(test_a_tag_too_long_for_the_name_table_is_refused_not_truncated);
    RUN_TEST(test_every_region_tag_fits_the_tables);
    RUN_TEST(test_the_report_carries_its_own_numbers);
    RUN_TEST(test_two_region_tags_sharing_a_prefix_stay_separate_regions);
    return UNITY_END();
}
