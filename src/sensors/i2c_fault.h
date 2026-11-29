// ============================================================================
// i2c_fault.h — one attributable sentence per failed I2C transaction.
//
// The Arduino core prints its own bus errors as
//     requestFrom(): i2cWriteReadNonStop returned Error -1
// which names no bus and no address (docs/REVIEW.md §1 P10): a probe NACK at
// boot and a wet-harness fault eight hours in print the identical line, and a
// bench that learns to ignore that line tunes out real faults. The core's
// message is not editable (Wire.cpp:499 in this core), so the transports print
// OURS beside it — same fault, but naming which of this board's two buses,
// which pins, which chip, and which Wire call failed. The pair reads:
//     I2C FAULT bus=Wire1 sda=19 scl=18 addr=0x5C op=requestFrom len=1
//     requestFrom(): i2cWriteReadNonStop returned Error -1
//
// Pure formatting, no Arduino include: the native build compiles this, so a
// host test pins the exact sentence and it cannot drift from what the console
// graders look for. Whether the line ever fires is a console question
// (tools/soak_logger.py), which no host test can answer.
// ============================================================================
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdio>

namespace i2cfault {

// Buffer callers declare. The fixed text plus one 4-char bus name, two 3-digit
// pins and four 2-digit numbers never reaches this; formatLine() still refuses
// to write past `cap`.
constexpr size_t kLineCap = 96;

// Formats exactly:
//   I2C FAULT bus=<bus> sda=<n> scl=<n> addr=0x<hex2> op=<call> len=<n>
// `op` is the name of the Wire call that failed (endTransmission /
// requestFrom / read), so the sentence pairs with the core's own line by
// call, and with a bus by name. Returns the character count written
// (excluding NUL), or 0 when `cap` was too small — a caller that sees 0
// prints nothing rather than half a sentence.
inline size_t formatLine(char* buf, size_t cap, const char* bus, int sda,
                         int scl, uint8_t addr, const char* op, uint8_t len) {
    const int n = std::snprintf(buf, cap,
                                "I2C FAULT bus=%s sda=%d scl=%d addr=0x%02X "
                                "op=%s len=%u",
                                bus, sda, scl, addr, op, len);
    if (n < 0 || static_cast<size_t>(n) >= cap) return 0;
    return static_cast<size_t>(n);
}

}  // namespace i2cfault
