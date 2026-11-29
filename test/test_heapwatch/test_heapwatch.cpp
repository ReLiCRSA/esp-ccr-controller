// ============================================================================
// test_heapwatch — the machine's memory as a number on the wire, and the joins
// that keep that number from meaning more than it says.
//
// Why (docs/REVIEW.md §1 P12). Both web export routes malloc one 64 KB block and
// answer `503 "no memory for export"` when it fails. Under an 8-client flood on
// 2026-11-28 that was 6 refusals in 62 answers, and under the 12- and 24-client
// floods of 2026-11-29 it was the surface route that refused
// (logs/webprobe_p11_{flood,heavy}_20261129.log). The board said nothing else:
// the `HB` beat carried no heap field, and the web layer's private minimum was
// exported as `minFreeHeap()` which nothing called. The 503 count was the whole
// telemetry, and it arrived after the allocation lost.
//
// What this suite grades:
//   * the tracking, executed: the floor only goes down, an unsampled field says
//     "never sampled" instead of inventing one, and a concurrent sampler cannot
//     lose the lowest value (the CAS in heapwatch.cpp — the naive `if (f<min)`
//     form loses exactly the sample this finding cares about);
//   * the wire line, byte for byte, and that a buffer too small for a whole line
//     is REFUSED: half a `HEAP,` line parses as a shorter answer, not a broken one;
//   * `kExportBlock` is one constant, malloc'd by both routes, and neither route
//     re-types 64 * 1024 — the bench grade reads the firmware's number out of the
//     header, so a literal in a caller is a second number to drift;
//   * ordering at a refusal: the sample must be taken BEFORE the count, or the
//     number on the wire is what the board held at the last beat, not when it said
//     no;
//   * the console beat appends the four fields after `railstate=` — never in the
//     middle, because soak_logger.py parses the leading fields and the append-only
//     rule is what keeps a soak straddling a reflash readable;
//   * the web layer no longer keeps its own minimum, and the bench parsers know
//     the new fields;
//   * docs/HANDSET_PROTOCOL.md publishes the `HEAP,` line, so the vocabulary on
//     the wire and the document a handset is built against cannot drift apart.
//
// What it cannot grade: whether the fragmentation comes from the web layer's own
// buffers or from the socket table. That is the question this telemetry makes
// answerable, and the answer is a bench measurement (web_storm's window report),
// not a unit test.
// ============================================================================
#include <unity.h>

#include <atomic>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

#include "comms/heapwatch.h"

using comms::heapwatch::Snapshot;
namespace hw = comms::heapwatch;

namespace {

std::string readFile(const char* path) {
    FILE* f = std::fopen(path, "rb");
    if (!f) return "";
    std::string out;
    char buf[8192];
    size_t n = 0;
    while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) out.append(buf, n);
    std::fclose(f);
    return out;
}

// The body of one function, definition to the next top-level definition — the
// same deliberately-not-a-parser helper test_exportlock uses.
std::string body(const std::string& src, const char* header, const char* stop = "\nvoid ") {
    const size_t at = src.find(header);
    if (at == std::string::npos) return "";
    const size_t next = src.find(stop, at + std::strlen(header));
    return src.substr(at, next == std::string::npos ? std::string::npos : next - at);
}

int count(const std::string& s, const char* what) {
    int n = 0;
    for (size_t at = s.find(what); at != std::string::npos; at = s.find(what, at + 1)) ++n;
    return n;
}

}  // namespace

void setUp() { hw::reset(); }
void tearDown() {}

// An unsampled board answers 0 and means "no sample since this boot" — the same
// shape as GET TIME's epoch 0. A floor of 0xFFFFFFFF on the wire is a number a
// client reads as an enormous value; a missing field it reads as a short answer.
void test_unsampled_says_it_does_not_know() {
    const Snapshot s = hw::snapshot();
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(0u, s.freeHeap,
                                     "an unsampled board invented a free-heap number");
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(0u, s.minFreeHeap,
                                     "an unsampled board invented a floor: this is the "
                                     "field §1 P12 is about, so an invented value here "
                                     "is the finding still un-fixed, wearing a number");
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(0u, s.largestBlock,
                                     "an unsampled board invented a biggest-block number");
    TEST_ASSERT_EQUAL_UINT32(0u, s.exportRefusals);
}

// The floor is a minimum, not the last sample. A sample that is HIGHER than the
// floor may move freeHeap, and must never move the floor.
void test_the_floor_only_goes_down() {
    hw::note(180000u, 96000u);
    hw::note(120000u, 60000u);
    Snapshot s = hw::snapshot();
    TEST_ASSERT_EQUAL_UINT32(120000u, s.minFreeHeap);
    TEST_ASSERT_EQUAL_UINT32(120000u, s.freeHeap);
    TEST_ASSERT_EQUAL_UINT32(60000u, s.largestBlock);

    hw::note(200000u, 140000u);
    s = hw::snapshot();
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(200000u, s.freeHeap, "the last sample must be reported");
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(120000u, s.minFreeHeap,
                                     "a recovering sample raised the floor: the low "
                                     "point of a flood is the point of the measurement");
    TEST_ASSERT_EQUAL_UINT32(140000u, s.largestBlock);
}

// The four fields are one owner's, and `largestBlock` is NOT min-tracked here on
// purpose: the bench takes the window minimum itself, over the beats it has
// seen, and heapwatch reporting an all-boot floor for it would answer a question
// nobody asked (and hide which window it happened in).
void test_largest_block_is_the_last_sample_not_a_floor() {
    hw::note(180000u, 96000u);
    hw::note(175000u, 40000u);
    hw::note(170000u, 120000u);
    const Snapshot s = hw::snapshot();
    TEST_ASSERT_EQUAL_UINT32(120000u, s.largestBlock);
    TEST_ASSERT_EQUAL_UINT32(170000u, s.minFreeHeap);
}

// Concurrent samplers: the beat task, the web task at connect / after every
// command, and every refused export all call note(). With the naive
// `if (f < min) min = f`, two updates interleaving drop the lower one — the
// dropped sample is exactly the flood's floor. A compare-exchange loop cannot
// lose it: a writer whose floor moved under it re-reads and retries.
//
// Honest about its limits: this pins the invariant over 6400 planted samples with
// the CAS in place, and it is NOT a race detector — a naive implementation can
// pass it on a lucky run. The mutation log for this item
// (logs/heapwatch_mutation_20261129.log) is what shows the case has teeth when
// the CAS is removed; the thread shape is what makes removing it unsafe rather
// than merely unfashionable.
void test_a_concurrent_sampler_cannot_lose_the_lowest_sample() {
    // The lowest value this shape can plant: every thread walks the whole i
    // range, so t = 7 and i = 799 is the bottom of it, and it is planted.
    constexpr uint32_t kTop = 100000u;
    constexpr uint32_t kBottom = kTop - (799u / 4u + 7u * 37u);
    std::atomic<uint32_t> lowest{0xFFFFFFFFu};
    std::vector<std::thread> workers;
    for (int t = 0; t < 8; ++t) {
        workers.emplace_back([t, &lowest] {
            for (int i = 0; i < 800; ++i) {
                // Distinct, overlapping ranges per thread: every thread plants
                // values the others are also planting, so any lost update is a
                // lost MINIMUM, not a lost duplicate.
                const uint32_t v = kTop - static_cast<uint32_t>(i / 4 + t * 37);
                hw::note(v, v / 2u);
                uint32_t l = lowest.load(std::memory_order_relaxed);
                while (v < l && !lowest.compare_exchange_weak(l, v)) {}
            }
        });
    }
    for (auto& th : workers) th.join();
    const Snapshot s = hw::snapshot();
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(lowest.load(), s.minFreeHeap,
                                     "the floor is not the lowest sample planted: a "
                                     "racing writer dropped one, and that one was the "
                                     "number §1 P12 exists to catch");
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(kBottom, s.minFreeHeap,
                                     "the floor is not the bottom of the planted range: "
                                     "either the test shape or the CAS loop broke");
}

// The wire line, byte for byte. This is append-only protocol vocabulary
// (docs/HANDSET_PROTOCOL.md): the field ORDER is the contract.
void test_the_wire_line_is_the_published_shape() {
    char buf[64];
    const Snapshot s{181234u, 96000u, 70000u, 3u};
    const size_t n = hw::format(s, buf, sizeof(buf));
    TEST_ASSERT_EQUAL_STRING_MESSAGE("HEAP,181234,96000,70000,3\n", buf,
                                     "the HEAP, line changed shape: field order is "
                                     "append-only vocabulary, and a handset parses it "
                                     "positionally");
    TEST_ASSERT_EQUAL_UINT(n, std::strlen(buf));
    TEST_ASSERT_EQUAL_STRING("HEAP,0,0,0,0\n", [&] {
        hw::reset();
        hw::format(buf, sizeof(buf));
        return buf;
    }());
}

// A formatter that ran out of room returns 0, and the router turns that into
// `ERR reply overflow` — never half a line. A client that gets `HEAP,1812` sees a
// three-field answer, not a broken five-field one, and would report a healthy
// board with wrong numbers.
void test_a_small_buffer_is_refused_not_truncated() {
    hw::note(181234u, 70000u);
    char tight[12];
    tight[0] = 'X';
    TEST_ASSERT_EQUAL_UINT_MESSAGE(0u, hw::format(tight, sizeof(tight)),
                                   "format() wrote into a buffer too small for the "
                                   "whole line: the router's reply invariant exists "
                                   "because a partial protocol line parses as a real one");
    const Snapshot big{0xFFFFFFFFu, 0xFFFFFFFFu, 0xFFFFFFFFu, 0xFFFFFFFFu};
    char exact[32];
    TEST_ASSERT_EQUAL_UINT(0u, hw::format(big, exact, sizeof(exact)));
    char roomy[56];
    TEST_ASSERT_TRUE(hw::format(big, roomy, sizeof(roomy)) > 0);
}

// Refusals are counted per boot and are visible without a browser: this is the
// §1 P12 failure becoming a number on a console capture.
void test_refusals_count_and_a_reset_is_a_boot() {
    TEST_ASSERT_EQUAL_UINT32(0u, hw::exportRefusals());
    hw::noteExportRefusal();
    hw::noteExportRefusal();
    TEST_ASSERT_EQUAL_UINT32(2u, hw::exportRefusals());
    TEST_ASSERT_EQUAL_UINT32(2u, hw::snapshot().exportRefusals);
    hw::reset();
    TEST_ASSERT_EQUAL_UINT32(0u, hw::exportRefusals());
}

// The block is one constant. The web routes malloc it, and the bench grade reads
// it out of this header — a second `64 * 1024` in a caller is a number the tools
// are not grading.
void test_the_export_block_is_one_constant_both_routes_malloc() {
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(65536u, hw::kExportBlock,
                                     "kExportBlock moved: tools/web_storm.py grades a "
                                     "flood's biggest block against this number");

    const std::string web = readFile("src/comms/web_server.cpp");
    TEST_ASSERT_MESSAGE(!web.empty(), "cannot read src/comms/web_server.cpp");
    TEST_ASSERT_EQUAL_INT_MESSAGE(2, count(web, "heapwatch::kExportBlock"),
                                  "a web export route stopped asking heapwatch for its "
                                  "block: the two exports no longer want the same size, "
                                  "and the storm grade is an unanchored number");
    TEST_ASSERT_MESSAGE(web.find("64 * 1024") == std::string::npos,
                        "src/comms/web_server.cpp re-types the block size as a literal: "
                        "the constant belongs to heapwatch.h");
}

// Ordering AT the refusal. Sampling after counting reports what the board held at
// the last 5 s beat, which is not the moment that matters: the whole point of
// `heapbig=` is to be able to say, after a 503, "it had 41 KB in one block, and
// it needed 64 KB".
void test_a_refused_export_samples_before_it_counts() {
    const std::string web = readFile("src/comms/web_server.cpp");
    for (const char* route : {"void serveDiveCsv", "void serveSurfaceCsv"}) {
        const std::string f = body(web, route);
        TEST_ASSERT_MESSAGE(!f.empty(),
                            (std::string("cannot find ") + route +
                             " in src/comms/web_server.cpp — this test is grading a "
                             "route that no longer exists under that name").c_str());
        const size_t sample = f.find("heapwatch::sampleDevice()");
        const size_t counted = f.find("heapwatch::noteExportRefusal()");
        const size_t send = f.find("\"no memory for export\"");
        TEST_ASSERT_TRUE_MESSAGE(sample != std::string::npos,
                                 (std::string(route) + " no longer samples the heap at a "
                                                      "refusal: the floor on the wire is "
                                                      "the last beat's, not the failure's")
                                     .c_str());
        TEST_ASSERT_TRUE_MESSAGE(counted != std::string::npos,
                                 (std::string(route) +
                                  " refuses an export without counting it: expref= and "
                                  "GET HEAP go back to not knowing an export ever failed")
                                     .c_str());
        TEST_ASSERT_TRUE_MESSAGE(sample < counted,
                                 (std::string(route) +
                                  " counts the refusal before sampling it: §1 P12's "
                                  "sentence needs the memory AT the refusal")
                                     .c_str());
        TEST_ASSERT_TRUE_MESSAGE(counted < send,
                                 (std::string(route) + " answers the client before it "
                                                      "records the refusal — a 503 that "
                                                      "is not counted is the invisible "
                                                      "failure this item is about")
                                     .c_str());
    }
}

// The console beat: the four fields are APPENDED, after railstate=. soak_logger.py
// and hw_accept.py parse the leading fields, and the append-only rule is what
// keeps a 24 h soak readable across a reflash.
void test_the_console_beat_appends_the_four_fields() {
    const std::string main = readFile("src/main.cpp");
    TEST_ASSERT_MESSAGE(!main.empty(), "cannot read src/main.cpp");
    TEST_ASSERT_MESSAGE(main.find("\" cfggen=%u/%u\"") != std::string::npos,
                        "the HB format string moved: this test locates the beat by its "
                        "appended tail — update it deliberately, not by deleting it");
    const size_t rail = main.find("vrail=%s railstate=%d");
    TEST_ASSERT_TRUE(rail != std::string::npos);
    const std::string tail = main.substr(rail, 400);
    for (const char* f : {"heap=%lu", "heapmin=%lu", "heapbig=%lu", "expref=%lu"})
        TEST_ASSERT_MESSAGE(tail.find(f) != std::string::npos,
                            (std::string("HB no longer carries ") + f +
                             ": the memory trace a soak reads is gone").c_str());
    // Appended, not interleaved: the four must come after railstate= and before
    // the newline that ends the line.
    TEST_ASSERT_TRUE(tail.find("heap=%lu") < tail.find("heapmin=%lu"));
    TEST_ASSERT_TRUE(tail.find("heapbig=%lu") < tail.find("expref=%lu"));
    // The beat must take a sample, and the device read must be the block malloc
    // actually allocates from — MALLOC_CAP_DEFAULT is what std::malloc uses.
    TEST_ASSERT_MESSAGE(main.find("comms::heapwatch::sampleDevice()") != std::string::npos,
                        "the beat no longer samples: heapmin= would go stale and GET HEAP "
                        "would answer only what the web layer happened to see");
    TEST_ASSERT_MESSAGE(main.find("heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT)")
                            != std::string::npos,
                        "the biggest block is being read from a capability other than "
                        "MALLOC_CAP_DEFAULT: that is not the block std::malloc — and the "
                        "export routes — would get");
}

// The web layer must not grow its own minimum again. It had one, exported a
// getter, and nothing called the getter; the number now lives in heapwatch and
// the web layer only samples.
void test_the_web_layer_samples_and_does_not_own_a_minimum() {
    const std::string web = readFile("src/comms/web_server.cpp");
    const std::string hdr = readFile("src/comms/web_server.h");
    TEST_ASSERT_MESSAGE(!hdr.empty(), "cannot read src/comms/web_server.h");
    TEST_ASSERT_MESSAGE(web.find("g_minHeap") == std::string::npos,
                        "web_server.cpp keeps its own heap minimum again: that is the "
                        "second copy of the number that drifted from every reader");
    TEST_ASSERT_MESSAGE(hdr.find("minFreeHeap") == std::string::npos,
                        "web_server.h still exports minFreeHeap(): the getter nothing "
                        "called is how the web layer's heap stayed invisible");
    TEST_ASSERT_TRUE_MESSAGE(count(web, "heapwatch::sampleDevice()") >= 4,
                             "the web layer samples the heap at too few points: connect, "
                             "after each command, after each export and at each refusal "
                             "are where the floor actually moves");
}

// Cross-language join, pinned in the firmware's own test: a field on the wire
// that no parser knows is a field nobody reads. Four tools parse the HB tail;
// web_probe.py parses the `HEAP,` ANSWER instead, and grades the refusal against
// the block read out of this header — which is why its check is different, and
// why it must import the number rather than type 65536 itself.
void test_the_bench_parsers_know_the_new_fields() {
    for (const char* tool : {"tools/soak_logger.py", "tools/hw_accept.py",
                             "tools/web_storm.py", "tools/heap_fragment.py"}) {
        const std::string t = readFile(tool);
        TEST_ASSERT_MESSAGE(!t.empty(), (std::string("cannot read ") + tool).c_str());
        TEST_ASSERT_MESSAGE(t.find("heapbig=") != std::string::npos,
                            (std::string(tool) + " does not parse heapbig=: the wire has "
                                                "the field, the bench does not read it, "
                                                "and §1 P12 is unfixed on the reading "
                                                "side").c_str());
    }
    // The two tools that read the beat WITHOUT owning a regex must import the one
    // owner AND apply it. A fourth regex for the same tail is how a flood's memory
    // story stops being read (the §1 P12 finding, one level up), and an import
    // that is never applied is the same failure with a cleaner diff.
    for (const char* tool : {"tools/web_storm.py", "tools/heap_fragment.py"}) {
        const std::string t = readFile(tool);
        TEST_ASSERT_MESSAGE(t.find("HB_HEAP_RE") != std::string::npos,
                            (std::string(tool) + " types its own copy of the HB heap tail "
                                                "instead of importing hw_accept's: four "
                                                "parsers of one wire format drift").c_str());
        TEST_ASSERT_MESSAGE(t.find("HB_HEAP_RE.search") != std::string::npos,
                            (std::string(tool) + " imports the heap tail and never applies "
                                                "it: the beat arrives and the memory in it "
                                                "is still thrown away").c_str());
        TEST_ASSERT_MESSAGE(t.find("FIRMWARE_EXPORT_BLOCK") != std::string::npos,
                            (std::string(tool) + " grades memory without the block this "
                                                "header publishes").c_str());
        // And they must not grow their own copy of the tail. This asks for the
        // SHAPE of a private regex (`heapmin=(` ) rather than for the field names,
        // which these tools legitimately write in prose and in the caution they
        // print about what a beat cannot say.
        TEST_ASSERT_MESSAGE(t.find("heapmin=(") == std::string::npos,
                            (std::string(tool) + " compiles a heap tail of its own: the "
                                                "beat's wire format now has two owners, "
                                                "and §1 P12 removed exactly that").c_str());
    }
    const std::string probe = readFile("tools/web_probe.py");
    TEST_ASSERT_MESSAGE(!probe.empty(), "cannot read tools/web_probe.py");
    TEST_ASSERT_MESSAGE(probe.find("HEAP,") != std::string::npos,
                        "tools/web_probe.py does not parse a HEAP, answer: a refused web "
                        "export would still be the only heap telemetry it can see");
    TEST_ASSERT_MESSAGE(probe.find("FIRMWARE_EXPORT_BLOCK") != std::string::npos,
                        "tools/web_probe.py grades a refusal without the block this header "
                        "publishes: a remembered 64 KB stops meaning anything the day the "
                        "constant moves");
    TEST_ASSERT_MESSAGE(probe.find("from hw_accept import") != std::string::npos
                        && probe.find("FIRMWARE_EXPORT_BLOCK") != std::string::npos,
                        "tools/web_probe.py grades a refusal without importing the block "
                        "hw_accept.py reads out of this header: a remembered 64 KB stops "
                        "meaning anything the day the constant moves");
}

// The document a handset is built against publishes the line. Same join rule as
// the export-lock words.
void test_the_protocol_document_publishes_the_line() {
    const std::string doc = readFile("docs/HANDSET_PROTOCOL.md");
    TEST_ASSERT_MESSAGE(!doc.empty(),
                        "cannot read docs/HANDSET_PROTOCOL.md — run from the project root");
    TEST_ASSERT_MESSAGE(doc.find("HEAP,<free>,<min>,<big>,<refusals>") != std::string::npos,
                        "docs/HANDSET_PROTOCOL.md no longer publishes the HEAP, line: the "
                        "answer on the wire is not the answer a handset is built against");
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_unsampled_says_it_does_not_know);
    RUN_TEST(test_the_floor_only_goes_down);
    RUN_TEST(test_largest_block_is_the_last_sample_not_a_floor);
    RUN_TEST(test_a_concurrent_sampler_cannot_lose_the_lowest_sample);
    RUN_TEST(test_the_wire_line_is_the_published_shape);
    RUN_TEST(test_a_small_buffer_is_refused_not_truncated);
    RUN_TEST(test_refusals_count_and_a_reset_is_a_boot);
    RUN_TEST(test_the_export_block_is_one_constant_both_routes_malloc);
    RUN_TEST(test_a_refused_export_samples_before_it_counts);
    RUN_TEST(test_the_console_beat_appends_the_four_fields);
    RUN_TEST(test_the_web_layer_samples_and_does_not_own_a_minimum);
    RUN_TEST(test_the_bench_parsers_know_the_new_fields);
    RUN_TEST(test_the_protocol_document_publishes_the_line);
    return UNITY_END();
}
