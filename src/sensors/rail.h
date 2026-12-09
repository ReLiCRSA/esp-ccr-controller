// ============================================================================
// rail.h — the coil rail's divider input (the ~12 V the valve actually runs on).
//
// This input exists because of docs/REVIEW.md §1 P9: `vbat` is the pack, and the
// one battery verdict in the machine was a verdict about a cell. A pack at 3.9 V
// with a dead boost stage — or a boost that current-limits the moment the coil
// asks for current — passes every check the firmware had, unlocks AUTO, and
// produces a dive file that looks like a working loop with no oxygen in it,
// because `pulses=` counts what the firmware commanded the valve, not what the
// valve did.
//
// WHAT THIS MODULE JUDGES, and why it changed on 2026-12-03. The first shape of
// this verdict asked "is the rail inside the coil's rated band?" — and the bench
// then measured the hardware: the boost is fed THROUGH the injection relay, so an
// idle boost-output node is 0 V BY DESIGN, and the band verdict would have raised
// BIT_BATTERY on every idle second of a correctly wired board. Worse, the 1 Hz
// burst it judged on cannot see a drive window at all: six commanded 900 ms fires
// in 26 s moved neither HB's `vrail=` nor `railstate=` (BENCH.md C3-c,
// logs/p9_vrail_pair_20261203.log). So the verdict is now a FIRE WITNESS: the
// control task brackets each commanded drive window and asks, in pin millivolts,
// did the node reach the pull-in line (VRAIL_FIRE_MIN_MV) while the gate was
// high? That is the question P9 was written about, and it is answerable.
//
// Two faults are now nameable that used to be invisible:
//   fire without rail  — a window was commanded and the node never came up: dead
//                        boost, burnt relay contact, broken lead. The P9 failure.
//   rail without fire  — the node is at drive level while nothing is commanded:
//                        a relay that has not failed closed. The witness for the
//                        fail-closed rule.
// What it still does NOT prove, and no reading here can: the sense node is
// UPSTREAM of the coil, so a snapped coil wire looks exactly like a good fire.
// This witnesses "the coil's supply node was energized to its pull-in line for a
// commanded window", not "coil current flowed". Coil current needs a series
// element; that is a PLAN decision, not a gap to paper over.
//
// Whether this input is READ AT ALL is a build decision: VRAIL_SENSE in
// config/defaults.h, and the point of that constant is that "not judged" stays a
// statement the firmware makes out loud (boot line, HB `vrail=0.00 railstate=3`)
// rather than an absence a reader mistakes for a pass.
//
// Callers: the CONTROL task owns this object (see the sampling note in
// defaults.h). FireBegin/FireSample/FireEnd bracket the fused drive level; the
// 1 Hz undriven sample feeds the diagnostic pipeline and the stuck-relay check.
// ============================================================================
#pragma once

#include <cstdint>

#include "config/defaults.h"
#include "sensors/dividersense.h"

class Rail : public DividerSense {
public:
    Rail() : DividerSense(VRAIL_DIVIDER_RATIO, VRAIL_CAL, VRAIL_MIN_V,
                          VRAIL_IMPLAUSIBLE_V) {}

    // Published verdict code (HB `railstate=`, the pre-dive reason, the console
    // edge). Codes 0-2 and 3 keep the meanings hw_accept grades; 4 is new.
    static constexpr int kOk = 0;         // read, and no fault witnessed
    static constexpr int kFireMiss = 1;   // driven, and the node never reached the line
    static constexpr int kOverVolt = 2;   // above the coil's rating: divider open / supply wrong
    static constexpr int kNotSensed = 3;  // no reading at all (un-judged build, or nothing read yet)
    static constexpr int kStuckHigh = 4;  // at drive level with nothing commanded

    // ---- the drive-window witness (ControlTask) ----------------------------
    // Call order matters and is the caller's contract: Begin when the fused
    // drive level goes high, Sample on each LATER cycle while it stays high
    // (never in the same cycle as the write — see defaults.h), End when it drops.
    void fireBegin() {
        windowOpen_ = true;
        winMaxMv_ = 0;
        winSamples_ = 0;
    }
    bool fireWindowOpen() const { return windowOpen_; }

    /// One read taken inside an open window. Peak, not mean: a window that
    /// reaches the line at any point fed the coil what it is rated for.
    void fireSample(int adcMilliVolts) {
        if (!windowOpen_) return;  // a sample with no window is not evidence
        if (reads_ < 65535u) ++reads_;
        if (winSamples_ < 255) ++winSamples_;
        if (adcMilliVolts > winMaxMv_) winMaxMv_ = adcMilliVolts;
    }

    /// Close and JUDGE the window. A window with no sample inside it is blind,
    /// not a pass and not a fault: it says this drive was too short (or this
    /// control period too slow) to witness, and `blind()` counts those.
    void fireEnd() {
        if (!windowOpen_) return;
        windowOpen_ = false;
        if (winSamples_ == 0) {
            if (blind_ < 65535u) ++blind_;
            return;
        }
        if (fires_ < 65535u) ++fires_;
        lastMaxMv_ = winMaxMv_;
        if (winMaxMv_ > VRAIL_OVERVOLT_MAX_MV) {
            overVolt_ = true;
            return;
        }
        if (winMaxMv_ < VRAIL_FIRE_MIN_MV) {
            miss_ = true;
            goodRun_ = 0;
            if (misses_ < 65535u) ++misses_;
            return;
        }
        // A good window. Enough good windows in a row retire an earlier miss: a
        // pack that sagged once under an unusual load is not a permanent fault,
        // and a battery marker that cannot be retired is how a diver learns to
        // ignore the bit that means "do not trust this power".
        if (goodRun_ < 255) ++goodRun_;
        if (miss_ && goodRun_ >= VRAIL_FIRE_CLEAR_FIRES) miss_ = false;
    }

    // ---- the undriven diagnostic sample (ControlTask, ~1 Hz) --------------
    // Feeds the divider pipeline (so HB's `vrail=` still says something) and the
    // relay check. An idle node at 0 V is CORRECT here, so nothing in this path
    // may call a low reading a fault.
    void noteUndriven(int adcMilliVolts) {
        if (reads_ < 65535u) ++reads_;
        addSample(adcMilliVolts);
        if (adcMilliVolts > undrivenMaxMv_)
            undrivenMaxMv_ = static_cast<uint16_t>(adcMilliVolts);
        if (adcMilliVolts >= VRAIL_FIRE_MIN_MV) {
            if (stuckRun_ < 255) ++stuckRun_;
            if (stuckRun_ >= VRAIL_STUCK_SAMPLES) stuck_ = true;
            stuckClean_ = 0;   // any high sample restarts the retirement count
        } else {
            stuckRun_ = 0;
            // §1 P24, owner ruling 2026-12-09 (ii): the latch retires after
            // VRAIL_STUCK_CLEAR_SAMPLES consecutive clean undriven sweeps —
            // symmetric with the fire-miss retirement in fireEnd(). A verdict
            // whose condition is verifiably gone stops refusing pre-dive; a
            // condition that persists, or returns inside the run, keeps the
            // refusal. The EVIDENCE is not retired: undrivenMaxMv_ keeps the
            // peak for the whole boot, so a retired latch is still nameable
            // from the beat (`railumax >= 800` with railstate back to 0).
            if (stuckClean_ < 255) ++stuckClean_;
            if (stuck_ && stuckClean_ >= VRAIL_STUCK_CLEAR_SAMPLES) stuck_ = false;
        }
    }

    // ---- what has been seen ----------------------------------------------
    /// True once anything has been read at all — an undriven sweep sample or a
    /// sample inside a drive window. Either is evidence the pin is wired; neither
    /// is a pass. Counted at the read, not at the median: waiting for the DSP to
    /// warm up would report a stuck relay as "no reading" for its first seconds.
    bool witnessed() const { return reads_ > 0; }
    bool sensed() const { return witnessed(); }
    bool implausible() const { return aboveBand(); }
    bool fireMissSeen() const { return miss_; }
    bool stuckHigh() const { return stuck_; }
    /// The consecutive-undriven-samples counter behind the latch — published so
    /// a probe run can watch the latch APPROACH (P24's decay half is metered
    /// against the sample interval, not the verdict). Read-only.
    uint8_t stuckRuns() const { return stuckRun_; }
    /// The mirror counter: consecutive CLEAN undriven sweeps since the last high
    /// one. It is what retires a latched stuck verdict (P24 ruling (ii));
    /// published so a metal leg can watch the retirement APPROACH too.
    uint8_t stuckCleans() const { return stuckClean_; }
    /// Peak node mV on the UNDRIVEN path since boot — the input that WOULD be
    /// evidence if stuck_ latches. §1 P24's latch has never been able to witness
    /// its own cause (the readings that tripped it were never published); this is
    /// published on HB as `railumax=` so the next latch names itself. Deliberately
    /// undriven-path only: a drive-window peak of 3000 mV is normal and would make
    /// the field useless. Reads never go negative on this ADC; the initial 0 means
    /// "nothing read yet", which witnessed()/state() already report honestly.
    uint16_t undrivenMaxMv() const { return undrivenMaxMv_; }
    bool overVolts() const { return overVolt_; }
    uint16_t fires() const { return fires_; }      // windows actually judged
    uint16_t fireMisses() const { return misses_; }
    uint16_t blind() const { return blind_; }      // drives too short to witness
    uint16_t lastFireMaxMv() const { return lastMaxMv_; }

    /// The ALARM's question: has this rail actually been seen to be wrong?
    /// "Never read" is deliberately NOT here — on a fitted board that has just
    /// booted that would latch BIT_BATTERY at every start, and a nuisance alarm
    /// on this marker costs the diver's trust in the one bit that means "this
    /// power is not to be trusted". The pre-dive step asks the harder question
    /// through state(), which does treat an unread input as a refusal.
    bool faulted() const { return miss_ || stuck_ || overVolt_ || implausible(); }

    /// The pre-dive/HB verdict: an unread input refuses, a witnessed fault refuses.
    int state() const {
        if (!witnessed()) return kNotSensed;
        if (miss_) return kFireMiss;
        if (stuck_) return kStuckHigh;
        if (overVolt_ || implausible()) return kOverVolt;
        return kOk;
    }

    /// Kept for callers that ask the old question; on a fitted build this is
    /// state() != kOk, i.e. "I cannot vouch for this rail right now".
    bool untrustworthy() const { return state() != kOk; }

private:
    void onProcessed() override {}

    bool windowOpen_ = false;
    uint16_t winMaxMv_ = 0;
    uint16_t undrivenMaxMv_ = 0;   // HB `railumax=`: peak of noteUndriven() only
    uint8_t winSamples_ = 0;
    uint16_t reads_ = 0;     // any pin read that reached this object, either path

    uint16_t fires_ = 0, misses_ = 0, blind_ = 0;
    uint16_t lastMaxMv_ = 0;
    uint8_t goodRun_ = 0;
    uint8_t stuckRun_ = 0;
    uint8_t stuckClean_ = 0;   // consecutive clean sweeps: retires stuck_ (P24 ii)
    bool miss_ = false, stuck_ = false, overVolt_ = false;
};
