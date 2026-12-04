// ============================================================================
// predive.h — pre-dive check sequencer with hard AUTO lockout (PLAN.md 7).
//
//   IDLE -> WARMUP -> AIR -> SOLENOID(fire) -> BATTERY -> DEPTH -> INJECT -> PASS
//
// Two lists live here and they are deliberately NOT the same thing:
//
//   * the Step ENUM (and the `PRE,` line's fields, and the surface log's
//     `pre_dive_fail` value) is an ADDRESS. Each number means what it has always
//     meant, and a new step is appended on the right — never inserted, never
//     renumbered — so a dive record from last season and a handset built last
//     season still read the same fact. The bench finding that forced this split:
//     one step was answering two questions at once ("did the valve fire and get
//     its volts?" and "did the loop respond to the gas?"), and on an open loop
//     only the second one fails (BENCH.md, 2026-12-04: pulses=3 rfires=3 rmiss=0
//     rmax=924 mV, and the step still FAILED on the rise). Splitting it needed a
//     sixth step, and inserting one in the middle would have re-labelled the
//     history.
//   * kOrder below is the SCHEDULE — the order the steps actually run. Reorder
//     that table and no stored number changes meaning.
//
// Air/depth/battery steps evaluate their own inputs; the FIRE and INJECT steps
// are executed by the control loop's pulse machinery, which reports their
// evidence back through reportFireTest() / reportInjectTest(). Any failure
// aborts the run; start() restarts from scratch. AUTO is only allowed while
// allPassed().
//
// DEPTH, BATTERY and FIRE are the three steps that can fail by judging their own
// inputs (S_AIR waits for patience the operator owns, S_INJECT's verdict is
// reported to it, S_WARMUP is pure time). DEPTH fails in exactly one way — the
// pressure bus not answering for longer than cfg_.depthGraceMs — and an
// unmeasured depth is never believed, never condemned on a single cycle, and
// never allowed to hang the sequence without a verdict.
// ============================================================================
#pragma once

#include <cstdint>

#include "config/defaults.h"

namespace predive {

// Append-only addresses. S_SOLENOID keeps its number (2) and keeps its wire name
// "solenoid" — it is still the step that drives the valve — but since 2026-12-03
// its VERDICT is the fire witness, not the gas response (see S_INJECT).
enum Step : uint8_t { S_WARMUP = 0, S_AIR, S_SOLENOID, S_DEPTH, S_BATTERY,
                      S_INJECT,   // appended 2026-12-04: inject, and ppO2 must rise
                      S_COUNT };
enum Status : uint8_t { PENDING, RUNNING, PASS, FAIL };

/// The schedule, separate from the addresses above on purpose (owner's order,
/// 2026-12-03): warm-up, the cells' air agreement, the coil's fire witness, the
/// pack, on the surface, and only then the injection + ppO2-rise test — the
/// bolus is never injected unless the rig is known to be at the surface.
inline constexpr Step kOrder[S_COUNT] = {S_WARMUP, S_AIR, S_SOLENOID, S_BATTERY,
                                         S_DEPTH, S_INJECT};

struct Config {
    // Cell polarisation. Defaulted from defaults.h rather than restating a
    // number here: the board's value comes from main.cpp wiring the same define,
    // and a second copy in this struct is how a host rig ends up testing a
    // warm-up the firmware no longer has (the budget moved 120 s -> 30 s on
    // 2026-12-03 with one edit, precisely because there is one number).
    uint32_t warmupMs = PREDIVE_WARMUP_MS;
    float airTargetBar = 0.21f;
    float airTolPct = 8.0f;          // all cells within X% of target
    uint8_t airStableSamples = 10;   // held consecutively
    float depthMaxM = 1.0f;          // must be essentially on the surface
    float vbatMin = VBAT_MIN_V;
    // How long the DEPTH step will wait for the pressure bus to answer at all,
    // measured from the first silent cycle the STEP sees (last field on purpose:
    // the same reason Inputs::depthValid is last — these structs are filled in
    // field by field by both firmware and tests, and a new optional field must not
    // re-map what a caller meant). Same patience the firmware already grants a
    // depth sample on a dive (PRESSURE_STALE_MS, main.cpp), which is why the two
    // are pinned together in defaults.h. A shared-Wire1 hiccup gets through it; a
    // bus that is really dead still ends in FAIL rather than a sequence that never
    // returns a verdict — and what the bound costs, in both shapes the fault
    // arrives in, is written at PREDIVE_DEPTH_GRACE_MS. Tuned like every other
    // pre-dive timing — a field here plus a PREDIVE_* macro in
    // include/config/defaults.h; no PREDIVE_* timing has a settings-registry key
    // (not the warm-up, not the pulse or recover timeouts), so this one doesn't
    // either. depthGraceMs = 0 is the old single-cycle verdict, and a test pins it.
    uint32_t depthGraceMs = 3000;

    // --- the battery step judges three things, not one (all three last, for
    // the same reason depthGraceMs and Inputs::depthValid are: these structs are
    // filled field by field by firmware and by tests alike).
    //
    // vbatMax: the reading's plausibility ceiling. A pre-dive gate that asks
    // only "above the floor?" is PASSED by a sense node sitting on its rail, and
    // this bench has read vbat=34.71 from exactly that. A pack the board cannot
    // read is not a pack that is fine.
    //
    // vbatCells and vbatSpreadMaxV: series only. With VBAT_CELLS == 1 there is
    // no midpoint to compare and the check is inert; with 2, one pack voltage can
    // hide one dead cell (6.80 V total is compatible with 4.00 + 2.80), which is
    // precisely the failure a voltage-only gate is otherwise built to miss.
    float vbatMax = VBAT_IMPLAUSIBLE_V;
    uint8_t vbatCells = VBAT_CELLS;
    float vbatSpreadMaxV = VBAT_CELL_SPREAD_MAX_V;

    // --- the coil rail's fire witness (docs/REVIEW.md 1 P9), and the pulses it
    // is built from. All of it last, for the same reason as everything else
    // optional here.
    //
    // MOVED 2026-12-03/04. This question used to sit inside the BATTERY step,
    // because the `PRE,` line was one status field per step followed by the
    // passed bit and `handset/handset_link.h`'s parsePre() read "passed" by
    // position — a step inserted before it would have handed a handset another
    // step's status as "this dive passed", and nothing could be appended AFTER
    // the passed bit. The line now carries the new step's status AFTER the passed
    // bit (§"Status answer lines" in docs/HANDSET_PROTOCOL.md), so the rail gets
    // its own step number and the pack's step asks about the pack again.
    //
    // It is also no longer a LEVEL question. The bench measured that the boost is
    // fed THROUGH the injection relay: an idle rail node is 0 V by design, so
    // there is no standing level to settle into and the question could never be
    // answered. What the FIRE step asks instead is: the valve was driven a known
    // number of times — did the rail's own witness account for every one of those
    // drive windows, at or above the pull-in line? That is Inputs::railState plus
    // the window counters reported through reportFireTest(), and it fails closed
    // when this build does not sense the rail at all.
    uint8_t vrailSensed = VRAIL_SENSE;

    // The FIRE step's script: how many pulses it demands and how long it will
    // wait for them to leave the valve and for the rail's counters to catch up.
    // Provenance for both is written at PREDIVE_FIRE_PULSES /
    // PREDIVE_FIRE_TIMEOUT_MS in defaults.h (the timeout is bench-derived).
    uint8_t firePulses = PREDIVE_FIRE_PULSES;
    uint32_t fireTimeoutMs = PREDIVE_FIRE_TIMEOUT_MS;
};

struct Inputs {
    float cells[3];
    uint8_t presentMask = 0b111;
    float depthM = 0.0f;
    float vbat = VBAT_MIN_V + 0.5f;
    uint32_t nowMs = 0;
    // Optional (last on purpose — structs here are aggregate-initialised in
    // tests and firmware, and inserting a field in the middle would silently
    // re-map every positional initialiser). Is `depthM` a measurement? The
    // firmware feeds the pressure bus's own health flag. Default true keeps
    // every existing caller's meaning; what it must never be is "guessed from
    // depthM", because a dead bus used to be handed to the DEPTH step as 0.0 m
    // and PASSed it: "no sensor" and "on the surface" arrived as one number.
    bool depthValid = true;

    // Series packs only: the midpoint between the cells, divider-scaled to PACK
    // volts like `vbat` — i.e. the voltage of the lower half of the stack, so
    // with two cells the pair disagrees by |2*vbatMid - vbat|. 0 means "not
    // sensed", and with VBAT_CELLS >= 2 that is a fault, not a free pass: the
    // one reason a series pack is riskier to judge by voltage is the thing this
    // input exists to check. With VBAT_CELLS == 1 the value is ignored.
    float vbatMid = 0.0f;

    // The rail's verdict code, computed where the pin is sampled (sensors/rail.h):
    // 0 sensed and no fault witnessed, 1 a commanded drive window whose node never
    // reached the pull-in line, 2 above the coil's rating (divider open), 3 never
    // sensed, 4 at drive level with nothing commanded. Default 3 on purpose — an
    // input a caller forgot to fill must fail closed, not read as healthy. Read by
    // the FIRE step (S_SOLENOID), which is where the valve is being driven.
    uint8_t railState = 3;
};

class Sequencer {
public:
    explicit Sequencer(const Config& cfg) : cfg_(cfg) { reset(); }
    void setConfig(const Config& cfg) { cfg_ = cfg; }

    void start(uint32_t nowMs);
    void update(const Inputs& in, uint32_t nowMs);

    // callbacks from the control loop's pulse machinery. The FIRE step is driven
    // by driveFireTest() (loop.cpp) and the INJECT step by cal::PulseTest; both
    // hand EVIDENCE here and the rules live in this file, where a host test can
    // grade them.

    /// The FIRE step's evidence, reported once its pulses have left the valve and
    /// the rail's window counters have caught up — or when the step's patience ran
    /// out, which reports what did happen, not what was wanted. Every value is a
    /// DELTA over that one step: pulses the injector actually delivered, drive
    /// windows the rail judged, windows that never reached the pull-in line, and
    /// windows that were never sampled at all (blind: the drive was too short to
    /// witness). No float in sight, and the comparison is integer-to-integer.
    void reportFireTest(uint16_t pulsesDelivered, uint16_t windowsJudged,
                        uint16_t windowsMissed, uint16_t windowsBlind);

    /// The INJECT step's verdict: every fitted cell rose when the valve injected.
    void reportInjectTest(bool riseOk, uint32_t pulsesUsed);

    Status status(Step s) const { return st_[s]; }
    Step current() const { return current_; }
    bool running() const { return state_ == 1; }
    bool allPassed() const { return state_ == 2; }
    bool failed() const { return state_ == 3; }

    // What the FIRE step actually got, for the console to print (integers, so the
    // sentence costs no float conversion on a small-stack task).
    uint16_t firePulsesDelivered() const { return firePulses_; }
    uint16_t fireWindowsJudged() const { return fireWindows_; }
    uint16_t fireWindowsMissed() const { return fireMisses_; }
    uint16_t fireWindowsBlind() const { return fireBlind_; }
    /// True when the FIRE step passed on pulses alone because this build does not
    /// sense the coil rail — the electrical half is then UNWITNESSED, and the
    /// console has to say so instead of the PASS implying it.
    bool fireUnwitnessed() const { return fireUnwitnessed_; }

    /// Why the FIRE step failed, in words; "" when it did not. Three different
    /// repairs live here ("the valve never moved", "it moved and the rail did not
    /// come up", "the witness itself is not telling the truth"), so the reason is
    /// a code, not a bool, and the console prints the one it is reporting. Same
    /// idiom as cal::AirCal's `why`: a verdict carries the reason a diver can act
    /// on. The step NUMBER carried by the surface record and the `PRE,` line is
    /// unchanged either way.
    const char* fireWhy() const {
        if (st_[S_SOLENOID] != FAIL) return "";
        if (railFault_)
            switch (railFault_) {
                case 3: return "coil rail never sensed: the sense input has produced no reading";
                case 1: return "coil rail stayed below its pull-in line while the valve was driven";
                case 2: return "coil rail read above this coil's rating: check the divider";
                case 4: return "coil rail was at drive level with nothing commanded: relay or drive path";
            }
        switch (fireFault_) {
            case 1: return "solenoid delivered no pulses: the valve never fired";
            case 2: return "the rail's fire witness does not account for every pulse delivered";
            default: return "";
        }
    }

    /// Why the INJECT step failed; the rise verdict has one meaning and the open
    /// loop that cannot hold a bolus is the common bench cause, so the sentence
    /// says which of the two the diver is looking at.
    const char* injectWhy() const {
        if (st_[S_INJECT] != FAIL) return "";
        return "injected oxygen did not raise every fitted cell: check the cell, "
               "the loop seal and the injection line";
    }

    /// The DEPTH step is waiting on a bus that is not answering: it is RUNNING and
    /// has been given `depthGraceMs` of patience. The console has to say so out
    /// loud, because on the `PRE,` line this looks exactly like an ordinary
    /// pending wait — and no wire field may change to tell them apart.
    bool depthBusSilent() const { return depthSilent_ && st_[S_DEPTH] == RUNNING; }

    /// Why the DEPTH step is waiting, or why it failed, in words; "" when the
    /// depth bus is not involved. Same idiom as cal::AirCal's `why`: a verdict
    /// carries the reason a diver can act on. The step number carried by the
    /// surface record and the `PRE,` line is unchanged.
    const char* depthWhy() const {
        if (st_[S_DEPTH] == FAIL)
            // The grace is the only thing that can fail this step today; the
            // other wording is here so a future second failure mode can never be
            // reported to the diver as a grace expiry.
            return depthGraceExpired_ ? "depth bus never answered (grace expired)"
                                      : "depth check failed";
        if (depthSilent_) return "depth bus silent, waiting";
        return "";
    }

private:
    void reset();
    void advance(Step done);
    void fail(Step s);
    Config cfg_;
    Status st_[S_COUNT];
    Step current_ = S_WARMUP;
    uint8_t state_ = 0;          // 0 idle, 1 running, 2 passed, 3 failed
    uint32_t warmStart_ = 0;
    uint8_t airStable_ = 0;
    // The FIRE step's evidence, as reported by the loop (deltas over that step —
    // see reportFireTest). Reported evidence waits here one cycle for update() to
    // decide, the same way the INJECT step's verdict does: every st_ transition
    // happens in update(), so a step cannot change state behind the sequencer's
    // back.
    bool fireReported_ = false;
    uint16_t firePulses_ = 0, fireWindows_ = 0, fireMisses_ = 0, fireBlind_ = 0;
    // Which half of the FIRE step refused: 1 nothing left the valve, 2 the pulses
    // left but the rail's witness does not account for them. Kept as a code, not a
    // bool, because they are two different repairs.
    uint8_t fireFault_ = 0;
    // The FIRE step passed on pulses alone (a VRAIL_SENSE=0 build): true says the
    // electrical half of that PASS is unwitnessed, and the console says so.
    bool fireUnwitnessed_ = false;
    // The INJECT step's reported rise verdict.
    bool injReported_ = false, injOk_ = false;
    // The DEPTH step's carried silence (see cfg_.depthGraceMs): the timestamp of
    // the first silent cycle the step saw, and whether it was the grace that
    // eventually failed it.
    uint32_t depthSilentSinceMs_ = 0;
    bool depthSilent_ = false, depthGraceExpired_ = false;
    // The FIRE step's rail verdict code at the moment it refused (see
    // predive::Inputs::railState), 0 when the rail code did not decide this step.
    // Kept as a code, not a bool, because "there is no reading", "the node never
    // came up when the valve was driven" and "the node is high with nothing
    // commanded" are three different repairs, and the console has to say which
    // one it is reporting.
    uint8_t railFault_ = 0;
};

} // namespace predive
