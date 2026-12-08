// ============================================================================
// test_rategate — the published command-rate limit (P28, owner ruling
// 2026-12-08: "publish a command-rate limit; the flood is out-of-spec").
//
// The numbers this suite grades: 3 cmd/s sustained, burst 10, notice at most
// one per 2 s (proto::CommandRateGate). Provenance: the same-night rate-ladder
// (logs/p28_ladder_20261208_*) — 2 Hz survived a dive, 4 Hz jammed `uart2`
// twice ~4 s into the flood; the handset's real envelope is human cadence.
//
// The failure shapes this suite exists to catch, in both directions:
//   * a gate that drops IN-SPEC traffic (denies a diver's legal commands);
//   * a gate that reports refusal but still executes the command;
//   * a notice stream that becomes its own reply storm on the task it
//     protects (the same reason the overflow ERR is rate limited);
//   * silence that never re-notices (a stuck client learns nothing);
//   * idle time banking credits that fund a later flood;
//   * a millis() wrap mis-refilling the bucket;
//   * and the wiring itself: a gate that exists but never runs, or runs
//     AFTER handleLine, is the repo's oldest failure mode.
// ============================================================================
#include <unity.h>

#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include "comms/uart_proto.h"

using namespace proto;

void setUp() {}
void tearDown() {}

// Derived, not reached into: the class documents 1000/kSustainedPerS as the
// token period, and the test recomputes it the same way.
static constexpr uint32_t kPeriod = 1000u / CommandRateGate::kSustainedPerS;  // 333 ms

// ---- in-spec traffic must ALL execute --------------------------------------

void test_at_limit_everything_executes() {
    // Exactly the published sustained rate (one command per period + 1 ms of
    // slack, comfortably inside the refill): 60 s of it, every command runs.
    CommandRateGate g;
    uint32_t t = 1000;
    for (int i = 0; i < 180; i++) {
        TEST_ASSERT_EQUAL_MESSAGE(
            CommandRateGate::Verdict::EXECUTE,
            g.admit(t), "in-spec command dropped");
        t += kPeriod + 1;
    }
}

void test_burst_capacity_executes() {
    // kBurst commands at one instant are IN spec (a fast key burst): all run.
    CommandRateGate g;
    for (uint32_t i = 0; i < CommandRateGate::kBurst; i++)
        TEST_ASSERT_EQUAL(CommandRateGate::Verdict::EXECUTE, g.admit(5000));
}

// ---- out-of-spec streams lose exactly the excess, unexecuted ----------------

void test_ladder_shape_4hz_loses_exactly_the_excess() {
    // The measured jam rate from the ladder: a steady 4 Hz (one per 250 ms).
    // Burst first, then the ~1/s excess drops. Arithmetic is pinned: over
    // 200 commands the token math executes 10 burst + (199 * 250 ms of
    // refill) / 333 ms ≈ 159; a gate that refuses whole (denial of service
    // on the diver's session) or accepts whole (the crash shape) both fail.
    CommandRateGate g;
    int exec = 0, drops = 0;
    uint32_t t = 0;
    for (int i = 0; i < 200; i++) {   // 50 s at 4 Hz
        if (g.admit(t) == CommandRateGate::Verdict::EXECUTE) exec++;
        else drops++;
        t += 250;
    }
    TEST_ASSERT_EQUAL_INT_MESSAGE(200, exec + drops, "every command got exactly one verdict");
    TEST_ASSERT_TRUE_MESSAGE(drops > 0, "the 4 Hz ladder rate was NOT refused");
    TEST_ASSERT_TRUE_MESSAGE(exec >= 150 && exec <= 168,
                             "over-refused: only the excess may be dropped");
}

void test_dropped_never_re_executes_later() {
    // A dropped line stays dropped: the gate has no queue. The bucket is dry,
    // one dry-window attempt (DROP), then the refill buys exactly one token —
    // the next command runs on ITS OWN credit, and only one does.
    CommandRateGate g;
    for (uint32_t i = 0; i < CommandRateGate::kBurst + 3; i++) g.admit(0);
    TEST_ASSERT_EQUAL(CommandRateGate::Verdict::DROP, g.admit(10));    // still dry
    TEST_ASSERT_EQUAL(CommandRateGate::Verdict::EXECUTE, g.admit(kPeriod));
    TEST_ASSERT_EQUAL(CommandRateGate::Verdict::DROP, g.admit(kPeriod + 10));
}

// ---- the notice: first drop tells, same-window drops stay silent, the next
// ---- window tells again — and the notice never becomes its own storm --------

void test_notice_cadence_under_a_steady_flood() {
    // A steady 4 Hz stream, exactly the ladder shape. Requirements graded:
    // * the first ten (the burst) are never refused — refusal starts late;
    // * drops carry at most one notice per 2 s window;
    // * notices keep re-appearing (permanent silence is its own failure);
    // * notice text is the published sentence.
    CommandRateGate g;
    std::vector<uint32_t> notices;
    int firstDropIdx = -1;
    uint32_t t = 0;
    for (int i = 0; i < 200; i++) {
        const auto v = g.admit(t);
        if (v != CommandRateGate::Verdict::EXECUTE && firstDropIdx < 0) firstDropIdx = i;
        if (v == CommandRateGate::Verdict::DROP_NOTICE) notices.push_back(t);
        t += 250;
    }
    TEST_ASSERT_TRUE_MESSAGE(firstDropIdx >= 10, "refusal started before the burst was spent");
    TEST_ASSERT_TRUE_MESSAGE(notices.size() >= 3, "notices must keep re-appearing");
    for (size_t i = 1; i < notices.size(); i++)
        TEST_ASSERT_TRUE_MESSAGE(notices[i] - notices[i - 1] >= CommandRateGate::kNoticeGapMs,
                                 "two notices inside one 2 s window — the notice is its own storm");
    TEST_ASSERT_EQUAL_STRING("ERR rate limit\n", g.notice());
}

void test_idle_does_not_fund_a_flood() {
    // Idling must refill, never bank past the burst capacity: after ten idle
    // minutes the bucket is exactly full (kBurst), no more.
    CommandRateGate g;
    g.admit(0);                                   // set the clock (spends one)
    TEST_ASSERT_EQUAL(CommandRateGate::Verdict::EXECUTE, g.admit(600000));  // idle 10 min
    for (uint32_t i = 1; i < CommandRateGate::kBurst; i++)                  // ...full bucket
        TEST_ASSERT_EQUAL(CommandRateGate::Verdict::EXECUTE, g.admit(600000));
    TEST_ASSERT_NOT_EQUAL(CommandRateGate::Verdict::EXECUTE, g.admit(600000));
}

// ---- a millis() wrap is a non-event -----------------------------------------

void test_millis_wrap_refills_correctly() {
    // Drain at the top of the 32-bit range, then cross the wrap. The bucket
    // arithmetic is unsigned subtraction, so 400 ms after 0xFFFFFFFF is 400 ms
    // — not a frozen bucket (a client hangs forever) and not a flooded one
    // (the crash shape).
    CommandRateGate g;
    const uint32_t nearMax = 0xFFFFFFFFu - 100u;
    for (uint32_t i = 0; i < CommandRateGate::kBurst; i++) g.admit(nearMax);
    TEST_ASSERT_NOT_EQUAL(CommandRateGate::Verdict::EXECUTE, g.admit(nearMax + 100));
    TEST_ASSERT_EQUAL(CommandRateGate::Verdict::EXECUTE, g.admit(nearMax + kPeriod + 1));
}

// ---- the wiring anchor: a gate that never runs is the oldest failure mode ----
//
// Same style as the doc-parsing suites: read the shipping transport source and
// grade that the gate's verdict gates handleLine(), not decorates it.

static std::string readRepoFile(const char* rel) {
    std::string path = std::string(".") + rel;
    // Tests run from the project root under pio test; fall back to ../ for
    // harnesses that start inside test/.
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) { path = std::string("..") + rel; f = std::fopen(path.c_str(), "rb"); }
    TEST_ASSERT_MESSAGE(f != nullptr, ("cannot open " + std::string(rel)).c_str());
    std::string out;
    char buf[4096];
    size_t n;
    while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) out.append(buf, n);
    std::fclose(f);
    return out;
}

void test_uart2_task_wires_the_gate_before_the_router() {
    const std::string src = readRepoFile("/src/comms/uart2_task.cpp");
    const size_t decl = src.find("CommandRateGate rxGate");
    const size_t gate = src.find("rxGate.admit(");
    const size_t call = src.find("session().handleLine(");
    TEST_ASSERT_MESSAGE(decl != std::string::npos, "uart2_task never declares a rate gate");
    TEST_ASSERT_MESSAGE(gate != std::string::npos, "uart2_task never asks the gate");
    TEST_ASSERT_MESSAGE(call != std::string::npos, "uart2_task lost its router call entirely");
    TEST_ASSERT_TRUE_MESSAGE(gate < call,
        "the gate runs AFTER handleLine — over-limit commands would still reach the router");
    // The EXECUTE arm owns the router call (a gate whose EXECUTE branch is
    // empty, or whose router call sits outside the switch, is graded too):
    const size_t execute = src.find("Verdict::EXECUTE");
    TEST_ASSERT_MESSAGE(execute != std::string::npos, "no EXECUTE arm in the gate switch");
    TEST_ASSERT_TRUE_MESSAGE(execute < call,
        "handleLine is not inside the EXECUTE arm (EXECUTE marker appears after it)");
    // Both refusal shapes exist and neither can reach the router:
    TEST_ASSERT_MESSAGE(src.find("Verdict::DROP_NOTICE") != std::string::npos,
                        "DROP_NOTICE arm missing — the published sentence would never be said");
    TEST_ASSERT_MESSAGE(src.find("Verdict::DROP:") != std::string::npos, "DROP arm missing");
}

// Line-level source scan helpers: a substring find can be satisfied by a
// COMMENTED-OUT call — the first mutation run on this very anchor proved it
// (feed commented, suite stayed green). Effective = a line that contains the
// token and does not begin with a comment marker.
static std::vector<std::string> splitLines(const std::string& s) {
    std::vector<std::string> out;
    size_t pos = 0;
    while (pos <= s.size()) {
        size_t nl = s.find('\n', pos);
        if (nl == std::string::npos) { out.push_back(s.substr(pos)); break; }
        out.push_back(s.substr(pos, nl - pos));
        pos = nl + 1;
    }
    return out;
}

static int findEffectiveLine(const std::vector<std::string>& lines, const char* tok) {
    for (size_t i = 0; i < lines.size(); i++) {
        if (lines[i].find(tok) == std::string::npos) continue;
        size_t first = lines[i].find_first_not_of(" \t");
        if (first == std::string::npos) continue;
        if (lines[i].compare(first, 2, "//") == 0) continue;   // commented out: not effective
        return static_cast<int>(i);
    }
    return -1;
}

void test_drain_loop_feeds_after_each_command() {
    // §1 P28 fix anchor: the pump-batch crash shape died because the drain
    // loop feeds the watchdog AFTER each completed command line (M-1's rule).
    // Positional grading on EFFECTIVE lines, not presence-only: the feed must
    // follow handleLine (a feed before the work is an excuse, and would keep a
    // wedged command alive forever — the very hang this task exists to catch).
    const std::string src = readRepoFile("/src/comms/uart2_task.cpp");
    const std::vector<std::string> lines = splitLines(src);
    const int call = findEffectiveLine(lines, "session().handleLine(");
    const int feed = findEffectiveLine(lines, "util::wdtFeed();");
    const int pumpFeed = findEffectiveLine(lines, "esp_task_wdt_reset();");
    TEST_ASSERT_TRUE_MESSAGE(call >= 0, "transport lost its router call");
    TEST_ASSERT_TRUE_MESSAGE(feed >= 0, "the drain loop lost its per-command feed");
    TEST_ASSERT_TRUE_MESSAGE(pumpFeed >= 0, "transport lost its pump-end feed");
    TEST_ASSERT_TRUE_MESSAGE(feed > call, "the per-command feed sits BEFORE handleLine — an excuse, not evidence");
    TEST_ASSERT_TRUE_MESSAGE(feed < pumpFeed,
        "the per-command feed sits after the pump-end feed — it is not inside the drain loop");
}

void test_notice_text_matches_the_published_sentence() {
    // docs/HANDSET_PROTOCOL.md publishes `ERR rate limit`; a firmware sentence
    // that drifts from the contract is caught here AND on metal by the leg.
    CommandRateGate g;
    for (uint32_t i = 0; i < CommandRateGate::kBurst; i++) g.admit(0);
    TEST_ASSERT_EQUAL(CommandRateGate::Verdict::DROP_NOTICE, g.admit(1));
    TEST_ASSERT_EQUAL_STRING("ERR rate limit\n", g.notice());
    const std::string doc = readRepoFile("/docs/HANDSET_PROTOCOL.md");
    TEST_ASSERT_MESSAGE(doc.find("ERR rate limit") != std::string::npos,
                        "the protocol no longer publishes ERR rate limit");
    TEST_ASSERT_MESSAGE(doc.find("Command rate limit") != std::string::npos,
                        "the protocol no longer names the command-rate rule");
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_at_limit_everything_executes);
    RUN_TEST(test_burst_capacity_executes);
    RUN_TEST(test_ladder_shape_4hz_loses_exactly_the_excess);
    RUN_TEST(test_dropped_never_re_executes_later);
    RUN_TEST(test_notice_cadence_under_a_steady_flood);
    RUN_TEST(test_idle_does_not_fund_a_flood);
    RUN_TEST(test_millis_wrap_refills_correctly);
    RUN_TEST(test_uart2_task_wires_the_gate_before_the_router);
    RUN_TEST(test_drain_loop_feeds_after_each_command);
    RUN_TEST(test_notice_text_matches_the_published_sentence);
    return UNITY_END();
}
