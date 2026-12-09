// ============================================================================
// test_webwatch — the P29 visibility witnesses on the beat (owner ruling
// 2026-12-09: "visibility + repro first" after the soak caught a web-path
// core-0 starvation the handset wire could not see at all).
//
// Two counters, published as `wreq=` and `wchurn=` (comms/web_watch.h):
// requests that reached routing (middleware in web_server.cpp), and the
// vendor's accept-failure lines — the P29 precursor itself — counted by the
// AsyncTCP custom-logging shim (comms/AsyncTCPLoggingCustom.h, enabled by
// -DCONFIG_ASYNC_TCP_LOG_CUSTOM=1 in the esp32 env).
//
// Failure shapes this suite grades, both directions:
//   * counters that do not count (dead witnesses);
//   * HB that stops printing the fields (the wire goes blind again);
//   * the middleware or the shim unwired (counter alive, never fed —
//     the repo's oldest failure mode; the esp_log-hook version of exactly
//     this died on the 2026-12-09 metal witness while printing PASS-look-
//     ing console traffic);
//   * the churn literal drifting from the pinned vendor library it matches
//     (a silent death by upstream rewording): the lib versions are pinned as
//     the contract, ONE literal definition in web_watch.h feeds the shim and
//     this suite, and the vendor source is scanned for the literal whenever
//     libdeps is materialized.
// ============================================================================
#include <unity.h>

#include <cstdio>
#include <string>
#include <vector>

#include "comms/web_watch.h"

using namespace proto;

void setUp() {}
void tearDown() {}

// ---- the counters themselves ----------------------------------------------

void test_boot_zero_then_count_independently() {
    WebWatch w;
    TEST_ASSERT_EQUAL_UINT32(0, w.requests());
    TEST_ASSERT_EQUAL_UINT32(0, w.churn());
    w.requestSeen(); w.requestSeen(); w.requestSeen();
    w.acceptChurn();
    TEST_ASSERT_EQUAL_UINT32(3, w.requests());
    TEST_ASSERT_EQUAL_UINT32(1, w.churn());
    for (int i = 0; i < 1000; i++) w.acceptChurn();
    TEST_ASSERT_EQUAL_UINT32(1001, w.churn());
    TEST_ASSERT_EQUAL_UINT32(3, w.requests());   // writers are independent
}

// ---- source-scan helpers (same discipline as test_rategate) ----------------
// A substring find can be satisfied by a COMMENTED-OUT call — that mutation
// class was proven on the rategate anchor. Effective = a line containing the
// token that does not begin with a comment marker.

static std::string readRepoFile(const char* rel) {
    std::string path = std::string(".") + rel;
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
        if (lines[i].compare(first, 2, "//") == 0) continue;
        return static_cast<int>(i);
    }
    return -1;
}

// ---- HB prints the fields, appended after surflo= (append-only rule) -------

void test_hb_prints_the_web_fields() {
    const std::string src = readRepoFile("/src/main.cpp");
    const std::vector<std::string> lines = splitLines(src);
    const int fmt = findEffectiveLine(lines, "surflo=%d wreq=%lu wchurn=%lu");
    TEST_ASSERT_TRUE_MESSAGE(fmt >= 0,
        "HB printf lost the web fields (or reordered them off the append-only tail)");
    const int aReq = findEffectiveLine(lines, "(unsigned long)g_webWatch.requests()");
    const int aChurn = findEffectiveLine(lines, "(unsigned long)g_webWatch.churn()");
    TEST_ASSERT_TRUE_MESSAGE(aReq > fmt, "wreq= has no argument after the fmt tail");
    TEST_ASSERT_TRUE_MESSAGE(aChurn > fmt, "wchurn= has no argument after the fmt tail");
}

// ---- the wiring: middleware feeds wreq; the shim feeds wchurn --------------
// Anchors are name-shaped, not layout-shaped (the first helper-function form
// of this shim would not even compile — the core's empty color macros only
// survive in string concatenation — and a layout-pinned anchor would have
// reddened on that honest rewrite instead of on a lost witness).

void test_web_server_wires_the_request_witness() {
    const std::string src = readRepoFile("/src/comms/web_server.cpp");
    const std::vector<std::string> lines = splitLines(src);
    const int mw = findEffectiveLine(lines, "addMiddleware(");
    const int seen = findEffectiveLine(lines, "g_webWatch.requestSeen();");
    TEST_ASSERT_TRUE_MESSAGE(mw >= 0, "the request middleware was unwired");
    TEST_ASSERT_TRUE_MESSAGE(seen >= 0, "the middleware lost its requestSeen() feed");
    TEST_ASSERT_TRUE_MESSAGE(seen > mw, "requestSeen() is not inside the middleware");
}

void test_churn_shim_is_wired() {
    // The shim counts where the vendor's own log macro runs — AsyncTCP pulls
    // this file in BY NAME on CONFIG_ASYNC_TCP_LOG_CUSTOM (esp32 build_flags).
    const std::string ini = readRepoFile("/platformio.ini");
    TEST_ASSERT_TRUE_MESSAGE(
        ini.find("-DCONFIG_ASYNC_TCP_LOG_CUSTOM=1") != std::string::npos,
        "the custom-logging config flag was dropped: the shim is dead code");
    const std::string shim = readRepoFile("/src/comms/AsyncTCPLoggingCustom.h");
    const std::vector<std::string> lines = splitLines(shim);
    const int map = findEffectiveLine(lines, "#define async_tcp_log_e");
    const int feed = findEffectiveLine(lines, "g_webWatch.acceptChurn();");
    const int lit = findEffectiveLine(lines, "strstr(fmt, WEBWATCH_CHURN_LITERAL)");
    TEST_ASSERT_TRUE_MESSAGE(map >= 0, "the shim no longer defines async_tcp_log_e");
    TEST_ASSERT_TRUE_MESSAGE(feed >= 0, "the shim lost its acceptChurn() feed");
    TEST_ASSERT_TRUE_MESSAGE(lit >= 0,
        "the shim stopped matching the shared WEBWATCH_CHURN_LITERAL "
        "(an inline literal can drift from the test's view of the contract)");
    TEST_ASSERT_EQUAL_MESSAGE(lit, feed,
        "the churn match and the churn count are no longer the SAME statement — "
        "a counter that counts something else, or a match that counts nothing");
    const std::string ww = readRepoFile("/src/comms/web_watch.h");
    TEST_ASSERT_TRUE_MESSAGE(
        ww.find("#define WEBWATCH_CHURN_LITERAL \"pcb is NULL\"") != std::string::npos,
        "the churn literal's ONE definition moved or changed wording");
}

// ---- the churn literal is pinned to a version, and to the vendor source ----

void test_vendor_literal_pinned() {
    // The pin in platformio.ini is the contract; the vendor file is scanned
    // when libdeps is materialized (it is, after any esp32 build).
    const std::string ini = readRepoFile("/platformio.ini");
    TEST_ASSERT_TRUE_MESSAGE(
        ini.find("ESP32Async/AsyncTCP @ 3.6.1") != std::string::npos,
        "AsyncTCP version pin moved: the churn literal must be re-verified against "
        "the new vendor source before this suite can be trusted to pass");
    std::string vsrc;
    {
        FILE* f = std::fopen(".pio/libdeps/esp32/AsyncTCP/src/AsyncTCP.cpp", "rb");
        if (!f) f = std::fopen("../.pio/libdeps/esp32/AsyncTCP/src/AsyncTCP.cpp", "rb");
        if (f) {   // libdeps present: the literal must still exist verbatim
            char buf[4096];
            size_t n;
            while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) vsrc.append(buf, n);
            std::fclose(f);
            TEST_ASSERT_TRUE_MESSAGE(
                vsrc.find("_accept failed: pcb is NULL") != std::string::npos,
                "the vendor reworded the accept-failure line: the wchurn shim "
                "literal died silently");
        }
        // No libdeps at all: the version pin above is the enforceable guard; the
        // metal witness (BENCH: the repro driver walking wchurn) is its dated twin.
    }
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_boot_zero_then_count_independently);
    RUN_TEST(test_hb_prints_the_web_fields);
    RUN_TEST(test_web_server_wires_the_request_witness);
    RUN_TEST(test_churn_shim_is_wired);
    RUN_TEST(test_vendor_literal_pinned);
    return UNITY_END();
}
