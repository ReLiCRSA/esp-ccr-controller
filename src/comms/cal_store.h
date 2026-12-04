// ============================================================================
// cal_store.h — the one air calibration point CAL AIR measured, on flash.
//
// CAL AIR's result used to live in RAM only (main.cpp's `g_cellCal`): every boot
// reseated the cells to the factory slope + nominal air raw and printed
// "[CELLS UNCALIBRATED: run CAL AIR]". Honest, but it threw away a point the
// diver measured minutes ago and it made the pre-dive's AIR step the only air
// check a cold boot had. The owner's 2026-12-03 pre-dive order asks step 2
// "is there a valid calibration?" first, and that question needs a point that
// survived the power cycle.
//
// THE SPLIT THAT KEEPS THIS HOST-TESTABLE: whether a stored point may be
// BELIEVED is `cal::judgeAirPoint()` in control/calibration.{h,cpp} — pure code,
// graded by the native suite. This file is bytes: read a blob, write a blob, and
// say whether a record matches the layout this firmware writes. It is excluded
// from the native build exactly like nvs_store.cpp, because its only dependency
// is Preferences.
//
// WHAT IS STORED AND WHAT IS NOT: the AIR point only. The O2 span (CAL O2) stays
// RAM-only, as it has always been — a two-point calibration that survives boot on
// one half and not the other is a calibration whose slope changes meaning
// depending on when you look at it, so the pair stays all-RAM and CAL O2 stays a
// per-power-up act. That is a decision, not an omission: PLAN.md.
//
// NOT WIRED TO A DIVE. Writing flash is a slow, failing-prone act; CAL AIR is a
// pre-dive act on the surface and nothing here runs mid-dive.
// ============================================================================
#pragma once

#include <cstdint>

#include "control/calibration.h"

namespace comms {

namespace calstore {

/// The record layout version this firmware writes. Any other value on flash is
/// reported as FORMAT: the caller seeds the factory defaults and says so. A
/// layout change must bump this rather than re-read old records and hope.
constexpr uint8_t kVersion = 1;

/// Write the point. false = the flash write itself failed (the caller then keeps
/// the point it had in RAM and must say the save failed — a CAL AIR that
/// committed to RAM and quietly lost it on flash is the failure mode here).
bool saveAirPoint(const cal::AirPoint& p);

/// The record's fate, as the bytes say, before any belief rule runs. Three
/// answers, and the middle one matters: "no point here" is the state every board
/// was in before this existed, while "a point exists and this firmware cannot
/// read it" is what a firmware upgrade does to a diver's calibration — he should
/// be told that, not told he never made one.
enum class Load : uint8_t {
    NONE = 0,    // absent, or shorter than this record
    FORMAT = 1,  // present but unreadable: foreign version byte or failed checksum
    OK = 2,      // bytes read and matched their own checksum (belief NOT judged)
};

/// Read the raw record. `out` is only meaningful when this returns OK; every
/// other path leaves it at its defaults. The caller then runs cal::judgeAirPoint()
/// on the OK payload — checksum is not calibration.
Load loadAirPoint(cal::AirPoint& out);

/// Discard the record (§1 P19, 2026-12-04): `CAL AIR CLEAR`. Removes the key,
/// then RE-READS through the same loadAirPoint() the boot uses and requires
/// NONE — the mirror of saveAirPoint's write-then-verify. Without the read-back
/// a "cleared" answer would rest on erase() reporting success while a stale
/// record still greets the next boot, which is the exact bug this command exists
/// to avoid.
/// Three answers because "nothing was there" is not a failure: nvs_erase_key
/// reports NOT_FOUND for an absent key, and a board whose point was already
/// gone has reached exactly the state the diver asked for. FAILED means the
/// record is STILL on flash — the caller keeps its RAM point and must say so,
/// because a discard that did not happen cannot be reported as one that did.
enum class Clear : uint8_t {
    NONE = 0,     // no record on flash to discard (idempotent)
    REMOVED = 1,  // the record was there and is gone (read-back-verified)
    FAILED = 2,   // still there: erase or verification failed
};
Clear clearAirPoint();

} // namespace calstore
} // namespace comms
