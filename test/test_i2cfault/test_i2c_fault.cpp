// ============================================================================
// test_i2c_fault — the sentence a bus fault prints, pinned before it prints.
//
// Why (docs/REVIEW.md §1 P10). The Arduino core's bus-error line —
//     requestFrom(): i2cWriteReadNonStop returned Error -1
// names no bus and no address, so a boot-time probe NACK and an eight-hours-in
// wet-harness fault look identical, and a bench that learns to ignore the line
// tunes out real faults. The core line cannot be edited; the fix is the
// sentence this repo prints beside it, naming bus, pins, chip and failed call.
// The two call sites are Arduino-only files the native build never compiles,
// so this suite grades the formatter byte for byte AND reads the two sources
// to pin that both sites actually use it — the same source-reading precedent as
// test_flaglabels reading FLAGNAMES.
//
// What this suite grades:
//   * the exact sentence, including 0x%02X address padding;
//   * the widest real arguments still fit kLineCap — a silently truncated
//     fault line is a fault the bench cannot grep;
//   * a buffer too small is REFUSED (returns 0), never half-written;
//   * both transport call sites route their read-path failures through this
//     formatter, so deleting one is a test failure, not a console regression.
// ============================================================================
#include <unity.h>

#include <cstdio>
#include <cstring>
#include <string>

#include "sensors/i2c_fault.h"

static std::string readFile(const char* path) {
    FILE* f = std::fopen(path, "rb");
    if (!f) return {};
    std::string out;
    char buf[4096];
    size_t n;
    while ((n = std::fread(buf, 1, sizeof buf, f)) > 0) out.append(buf, n);
    std::fclose(f);
    return out;
}

static bool has(const std::string& hay, const char* needle) {
    return hay.find(needle) != std::string::npos;
}

void test_sentence_is_exact(void) {
    char line[i2cfault::kLineCap];
    const size_t n = i2cfault::formatLine(line, sizeof line, "Wire1", 19, 18,
                                          0x5C, "requestFrom", 1);
    TEST_ASSERT_EQUAL_STRING(
        "I2C FAULT bus=Wire1 sda=19 scl=18 addr=0x5C op=requestFrom len=1",
        line);
    TEST_ASSERT_EQUAL_UINT(64, n);  // the pinned sentence's length, no NUL
}

void test_address_is_always_two_hex_digits(void) {
    char line[i2cfault::kLineCap];
    i2cfault::formatLine(line, sizeof line, "Wire", 21, 22, 0x08, "read", 2);
    TEST_ASSERT_NOT_NULL(std::strstr(line, "addr=0x08"));
    i2cfault::formatLine(line, sizeof line, "Wire", 21, 22, 0xFF, "read", 2);
    TEST_ASSERT_NOT_NULL(std::strstr(line, "addr=0xFF"));
}

void test_widest_real_arguments_fit_the_cap(void) {
    // Widest every field can get on this board: 3-digit pins, 2-digit address,
    // the longest op this repo prints, 3-digit len.
    char line[i2cfault::kLineCap];
    const size_t n = i2cfault::formatLine(line, sizeof line, "Wire1", 255, 255,
                                          0xFF, "endTransmission", 255);
    TEST_ASSERT_NOT_EQUAL(0u, n);           // refused at the real cap = a bug
    TEST_ASSERT_TRUE(n < i2cfault::kLineCap);
    TEST_ASSERT_NOT_NULL(std::strstr(line, "op=endTransmission"));
}

void test_small_cap_is_refused_not_truncated(void) {
    char line[16];
    std::memset(line, 'X', sizeof line);
    const size_t n = i2cfault::formatLine(line, sizeof line, "Wire1", 19, 18,
                                          0x5C, "requestFrom", 1);
    TEST_ASSERT_EQUAL_UINT(0, n);
    // The caller is told "nothing usable": it prints nothing rather than half
    // a sentence, and the buffer stays NUL-terminated even when snprintf had
    // to truncate inside it.
    TEST_ASSERT_EQUAL_UINT(15, std::strlen(line));
    TEST_ASSERT_EQUAL_UINT(0, std::memcmp(line, "I2C FAULT bus=", 14));
}

// The Arduino-only half, pinned by source: the review's two requestFrom call
// sites (wire_transport.h and ads1115_bus.cpp) must actually print through
// this formatter. Neither file is compiled natively — without these reads a
// deleted call site changes no test result, and "the line again" goes back to
// being unattributable with nothing failing.
void test_depth_transport_prints_the_sentence(void) {
    const std::string src = readFile("src/sensors/wire_transport.h");
    TEST_ASSERT_MESSAGE(!src.empty(),
                        "cannot read src/sensors/wire_transport.h — run from "
                        "the project root");
    TEST_ASSERT_TRUE_MESSAGE(has(src, "#include \"sensors/i2c_fault.h\""),
                            "wire_transport.h no longer includes the formatter");
    // The exact site §1 P10 names, and the two write-side paths beside it.
    TEST_ASSERT_TRUE_MESSAGE(has(src, "fail(addr, \"requestFrom\", n)"),
                             "the requestFrom site stopped printing the sentence");
    TEST_ASSERT_TRUE(has(src, "fail(addr, \"endTransmission\", 1)"));
    TEST_ASSERT_TRUE(has(src, "fail(addr, \"read\", n)"));
    // And every failure path goes through fail(): ok(false) may appear
    // exactly once in the file, inside fail() itself.
    size_t okFalse = 0, at = 0;
    while ((at = src.find("ok(false)", at)) != std::string::npos) { ++okFalse; ++at; }
    TEST_ASSERT_EQUAL_UINT_MESSAGE(1, okFalse,
        "a requestFrom/write path went back to the silent ok(false)");
}

void test_cell_transport_prints_the_sentence(void) {
    const std::string src = readFile("src/sensors/ads1115_bus.cpp");
    TEST_ASSERT_MESSAGE(!src.empty(),
                        "cannot read src/sensors/ads1115_bus.cpp — run from "
                        "the project root");
    TEST_ASSERT_TRUE_MESSAGE(has(src, "#include \"sensors/i2c_fault.h\""),
                             "ads1115_bus.cpp no longer includes the formatter");
    // The exact site §1 P10 names (the ADS1115's 2-byte register read), and
    // the two write-side paths beside it.
    TEST_ASSERT_TRUE_MESSAGE(has(src, "reportBusFault(\"requestFrom\", 2)"),
                             "the ADS requestFrom site stopped printing the sentence");
    TEST_ASSERT_TRUE(has(src, "reportBusFault(\"endTransmission\", 1)"));
    TEST_ASSERT_TRUE(has(src, "reportBusFault(\"endTransmission\", 3)"));
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_sentence_is_exact);
    RUN_TEST(test_address_is_always_two_hex_digits);
    RUN_TEST(test_widest_real_arguments_fit_the_cap);
    RUN_TEST(test_small_cap_is_refused_not_truncated);
    RUN_TEST(test_depth_transport_prints_the_sentence);
    RUN_TEST(test_cell_transport_prints_the_sentence);
    return UNITY_END();
}
