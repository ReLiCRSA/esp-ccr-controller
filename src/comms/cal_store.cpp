// ============================================================================
// cal_store.cpp — see cal_store.h. Bytes in, bytes out; the BELIEF rule lives in
// cal::judgeAirPoint() and is tested there, not here.
// ============================================================================
#include "cal_store.h"

#include <Preferences.h>
#include <cstring>

#include "util/bootstack.h"   // probe-build sites only; no-ops in every other build

namespace comms {
namespace calstore {

namespace {

// Keys are capped at 15 characters by the NVS API; this namespace is separate
// from the settings store's on purpose — the wipe nvs_store.cpp does on a schema
// mismatch (its only wipe; there is no factory-reset command on this firmware)
// must not silently throw away a calibration the diver measured, and the other
// way round: recalibrating must not be what resets his setpoints. Erasing THIS
// namespace is a deliberate, commanded act only: `CAL AIR CLEAR` (§1 P19,
// closed 2026-12-04) removes the air key through clearAirPoint() below. There
// is still no factory-reset command on this firmware, and a settings-schema
// wipe never touches a calibration.
const char kNamespace[] = "cellcal";
const char kAirKey[] = "air";

// The record, byte for byte. Fixed widths, explicit order, one version byte:
// what the version is FOR is that a future layout change is a detectable fact
// rather than a plausible-looking misread.
constexpr size_t kRecordSize = 1 + 1 + 3 * 4 + 4 + 2;  // ver, mask, raw[3], airBar, sum

uint16_t payloadSum(const uint8_t* b, size_t n) {
    // A 16-bit running sum, not a CRC: the job is to notice a torn or foreign
    // record, not to correct one. Anything that survives NVS's own per-page
    // handling and still mis-here is a layout change, and the version byte plus
    // this sum is what turns that into a refusal instead of a wrong ppO2.
    uint16_t s = 0;
    for (size_t i = 0; i < n; ++i) s = static_cast<uint16_t>(s + b[i] + (s << 3));
    return s;
}

void putFloat(uint8_t* p, float v) { std::memcpy(p, &v, 4); }
float getFloat(const uint8_t* p) { float v = 0.0f; std::memcpy(&v, p, 4); return v; }

} // namespace

bool saveAirPoint(const cal::AirPoint& p) {
    uint8_t rec[kRecordSize];
    std::memset(rec, 0, sizeof rec);
    size_t o = 0;
    rec[o++] = kVersion;
    rec[o++] = p.mask;
    for (int i = 0; i < 3; ++i) putFloat(rec + o + i * 4, p.raw[i]);
    o += 3 * 4;
    putFloat(rec + o, p.airBar);
    o += 4;
    const uint16_t sum = payloadSum(rec, o);
    rec[o++] = static_cast<uint8_t>(sum >> 8);
    rec[o++] = static_cast<uint8_t>(sum & 0xFFu);

    Preferences prefs;
    // §1 P21's residual: the CAL AIR save branch is one of the three tagged deep
    // paths, and the frame question does not stop at this file — the NVS/stdio
    // frames below it stay unattributed, which is what the probe's `gap` prints.
    BOOTSTACK_DEEP("aircal:store-put");
    if (!prefs.begin(kNamespace, false)) return false;
    const size_t written = prefs.putBytes(kAirKey, rec, sizeof rec);
    prefs.end();
    if (written != sizeof rec) return false;  // 0 on failure; a partial write is a failure

    // Write-then-read-back, the same discipline the mutating handset commands
    // use: putBytes reporting the length is not evidence the bytes in flash are
    // the bytes we intended. Re-read through the SAME reader the boot uses, so
    // the version + checksum gate is on the path and a save that would not
    // survive a reboot reports false here, at the moment the diver can still act
    // on it, instead of surfacing as a mystery next power-up.
    cal::AirPoint back;
    if (loadAirPoint(back) != Load::OK) return false;
    if (back.mask != p.mask || back.airBar != p.airBar) return false;
    for (int i = 0; i < 3; ++i)
        if (back.raw[i] != p.raw[i]) return false;
    return true;
}

Load loadAirPoint(cal::AirPoint& out) {
    out = cal::AirPoint{};
    Preferences prefs;
    if (!prefs.begin(kNamespace, true)) return Load::NONE;
    uint8_t rec[kRecordSize];
    const size_t got = prefs.getBytes(kAirKey, rec, sizeof rec);
    prefs.end();
    if (got != sizeof rec) return Load::NONE;  // absent or short: no point here
    if (rec[0] != kVersion) return Load::FORMAT;   // another firmware's layout
    const size_t body = sizeof rec - 2;
    const uint16_t want = payloadSum(rec, body);
    const uint16_t have = static_cast<uint16_t>((rec[body] << 8) | rec[body + 1]);
    if (want != have) return Load::FORMAT;         // torn or foreign bytes

    out.mask = rec[1];
    for (int i = 0; i < 3; ++i) out.raw[i] = getFloat(rec + 2 + i * 4);
    out.airBar = getFloat(rec + 2 + 12);
    return Load::OK;
}

Clear clearAirPoint() {
    // Was there anything to discard? Asked separately from the erase because
    // nvs_erase_key answers NOT_FOUND for an absent key, and that answer must
    // not become a false failure for a board that is already in the state the
    // diver asked for. getBytesLength is enough here: it reports the stored
    // length without a decode, and "some record of any shape is present" is the
    // question — a FOREIGN-layout record is exactly what a diver may want gone.
    Preferences probe;
    bool present = false;
    if (probe.begin(kNamespace, true)) {
        present = probe.getBytesLength(kAirKey) > 0;
        probe.end();
    }
    if (!present) return Clear::NONE;

    Preferences prefs;
    if (!prefs.begin(kNamespace, false)) return Clear::FAILED;
    const bool erased = prefs.remove(kAirKey);
    prefs.end();
    (void)erased;  // not believed on its own: the state, not the call, is graded

    // The mirror of saveAirPoint's read-back: the ONLY evidence the point is
    // gone is that the boot's own reader now finds nothing. A remove() that
    // returned true while the record survived would otherwise answer `OK CAL
    // AIR CLEAR` to a diver whose next boot still calibrates off the dead point.
    cal::AirPoint back;
    if (loadAirPoint(back) != Load::NONE) return Clear::FAILED;
    return Clear::REMOVED;
}

} // namespace calstore
} // namespace comms
