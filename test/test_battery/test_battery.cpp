#include <unity.h>

#include <cmath>
#include <cstdio>
#include <string>

#include "sensors/battery.h"
#include "sensors/rail.h"

void setUp() {}
void tearDown() {}

// Everything fed to this class is millivolts AT THE PIN, because that is what
// the caller hands in (analogReadMilliVolts). The pack volts are what comes out
// after the divider, so the helper converts in the same direction the firmware
// does and the fixtures below can be written as pack volts — the thing the
// thresholds are about.
//
// The numbers are derived from the chemistry block in defaults.h rather than
// hardcoded, for the same reason the thresholds are: the pack in this project
// changed once already (a 12 V-style floor sat in defaults.h while the rig ran a
// 3.7 V cell), and fixtures frozen at the old rail are how that mismatch hid.
// VBAT_CELLS is the one line that moves, so these legs must still mean
// something after it moves — see test_chemistry_derived_fixtures_still_mean_the_same_thing.
static constexpr int pinMv(float packVolts) {
    return static_cast<int>(std::lround(packVolts * 1000.0f / VBAT_DIVIDER_RATIO));
}

static void burst(Battery& b, int mv) {
    for (int i = 0; i < 8; ++i) b.addSample(mv);
}

// A charged pack: half a cell-volt above the floor, and neither fault.
void test_divider_scaling_and_gate() {
    Battery b;
    const float good = VBAT_MIN_V + 0.5f;
    burst(b, pinMv(good));
    TEST_ASSERT_TRUE(b.initialized());
    TEST_ASSERT_FLOAT_WITHIN(0.02f, good, b.volts());
    TEST_ASSERT_FALSE(b.low());
    TEST_ASSERT_FALSE(b.implausible());

    // sag below the floor must gate, and must still be called what it is: flat,
    // not blind.
    const float flat = VBAT_MIN_V - 0.30f;
    for (int i = 0; i < 40; ++i) burst(b, pinMv(flat));
    TEST_ASSERT_TRUE(b.low());
    TEST_ASSERT_FALSE(b.implausible());
}

// The reading's upper bound is the fail-closed half of this class, and it is the
// half that was missing: a gate that only asks "above the floor?" is PASSED by a
// divider that fell open and left the ADC sitting on its rail. vbat=34.71 was
// read that way on this bench, and pre-dive called it healthy.
void test_implausible_reading_is_never_healthy() {
    Battery b;
    for (int i = 0; i < 40; ++i) burst(b, pinMv(VBAT_MIN_V + 3.0f));
    TEST_ASSERT_TRUE_MESSAGE(b.implausible(), "a pack volts this high is not this chemistry");
    TEST_ASSERT_TRUE_MESSAGE(b.low(), "an unreadable pack must not read as healthy");

    // The boundary, from both sides: the ceiling is a fault detector, not a
    // charge limit, so the top of a real charge must pass and a reading just
    // above it must not. 20 mV of margin on each side, because one LSB at the
    // pin is VBAT_DIVIDER_RATIO mV at the pack — a tighter gap would be testing
    // the rounding of this fixture, not the bound.
    Battery at;
    for (int i = 0; i < 40; ++i) burst(at, pinMv(VBAT_IMPLAUSIBLE_V - 0.02f));
    TEST_ASSERT_FALSE(at.implausible());
    TEST_ASSERT_FALSE(at.low());

    Battery over;
    for (int i = 0; i < 40; ++i) burst(over, pinMv(VBAT_IMPLAUSIBLE_V + 0.02f));
    TEST_ASSERT_TRUE(over.implausible());
    TEST_ASSERT_TRUE(over.low());
}

// Two thresholds for one battery is two answers to one question. `VBAT_MIN` is
// writable, and the alarm/pre-dive path read the written value while HB's
// `batlow` and the HUD warning read the compile-time one — so a diver's own
// setting could disagree with the board's own warning light.
void test_written_floor_is_the_floor_the_class_uses() {
    Battery b;
    const float good = VBAT_MIN_V + 0.5f;
    for (int i = 0; i < 40; ++i) burst(b, pinMv(good));
    TEST_ASSERT_FALSE(b.low());

    const float raised = VBAT_MIN_V + 0.60f;
    b.setMinVolts(raised);
    TEST_ASSERT_FLOAT_WITHIN(0.001f, raised, b.minVolts());
    TEST_ASSERT_TRUE_MESSAGE(b.low(), "a written floor above the pack must gate");

    b.setMinVolts(VBAT_MIN_V);
    TEST_ASSERT_FALSE_MESSAGE(b.low(), "and a floor written back down must release it");
}

void test_median_rejects_spike() {
    Battery b;
    const float good = VBAT_MIN_V + 0.5f;
    burst(b, pinMv(good));
    const float before = b.volts();

    // one monstrous spike inside an otherwise clean burst: median kills it
    const int spike = pinMv(VBAT_MIN_V + 3.0f);
    const int samples[8] = {pinMv(good), pinMv(good), pinMv(good), pinMv(good),
                            pinMv(good), pinMv(good), pinMv(good), spike};
    for (int v : samples) b.addSample(v);
    TEST_ASSERT_FLOAT_WITHIN(0.05f, before, b.volts());
}

void test_ema_converges_monotonically() {
    Battery b;
    const float start = VBAT_MIN_V + 0.5f;
    burst(b, pinMv(start));
    const float v0 = b.volts();
    const float sag = VBAT_MIN_V - 0.10f;
    burst(b, pinMv(sag));
    const float first = b.volts();
    TEST_ASSERT_TRUE(first < v0);
    TEST_ASSERT_TRUE(first > sag);   // one burst does not teleport the reading
    for (int i = 0; i < 60; ++i) burst(b, pinMv(sag));
    TEST_ASSERT_FLOAT_WITHIN(0.02f, sag, b.volts());
}

void test_uninitialised_is_not_low() {
    // `low()` before the first burst must be false: the alarm and the pre-dive
    // gate would otherwise fire at boot from a value that was never measured.
    Battery b;
    TEST_ASSERT_FALSE(b.low());
    TEST_ASSERT_FALSE(b.implausible());
}

// The promise made in defaults.h is that VBAT_CELLS is the only line a series
// pack changes. This leg is the witness, and it is the one that fails if anyone
// hardcodes a threshold anywhere in this class: it runs the SAME relative
// fixture — half a volt above the floor, then the ceiling — against whatever the
// chemistry says, so a 1-cell and a 2-cell build must answer identically.
void test_chemistry_derived_fixtures_still_mean_the_same_thing() {
    TEST_ASSERT_FLOAT_WITHIN(0.001f, VBAT_CELLS * VBAT_CELL_MIN_V, VBAT_MIN_V);
    TEST_ASSERT_FLOAT_WITHIN(0.001f, VBAT_CELLS * VBAT_CELL_IMPLAUSIBLE_V, VBAT_IMPLAUSIBLE_V);
    TEST_ASSERT_TRUE_MESSAGE(VBAT_MIN_V < VBAT_IMPLAUSIBLE_V,
                             "a floor at or above the ceiling makes every reading a fault");

    Battery healthy;
    burst(healthy, pinMv(VBAT_MIN_V + 0.5f));
    TEST_ASSERT_FALSE(healthy.low());

    Battery tooHigh;
    for (int i = 0; i < 40; ++i) burst(tooHigh, pinMv(VBAT_IMPLAUSIBLE_V + 0.20f));
    TEST_ASSERT_TRUE(tooHigh.low());
    TEST_ASSERT_TRUE(tooHigh.implausible());

    // A reading that is fine for this many cells and would be nonsense for one
    // more: proves the bound tracks the cell count instead of being a constant.
    Battery mid;
    for (int i = 0; i < 40; ++i) burst(mid, pinMv(VBAT_CELL_IMPLAUSIBLE_V + 0.20f));
    if (VBAT_CELLS == 1) {
        TEST_ASSERT_TRUE_MESSAGE(mid.implausible(),
                                 "5.0 V cannot be one Li-ion cell — if this fails, the "
                                 "ceiling stopped being per-cell");
    } else {
        TEST_ASSERT_FALSE(mid.implausible());
    }
}

// ---------------------------------------------------------------------------
// The rail input (sensors/rail.h) — the ~12 V the valve actually runs on.
//
// RE-SPECIFIED 2026-12-03, and these tests moved with it. The verdict used to be
// a standing level ("inside the coil's rated band, with a sweep run counter for
// patience"); the bench then measured that the boost is fed THROUGH the injection
// relay, so an idle node at 0 V is correct, and that a 1 Hz burst cannot see a
// 300 ms drive window at all. What is judged now is a FIRE WITNESS: each commanded
// window, did the node reach the pull-in line? Everything below tests that shape,
// including the two shapes that must NOT be believed: an idle 0 V that is not a
// fault, and a window nobody sampled that is not a pass.
// ---------------------------------------------------------------------------

static constexpr int railPinMv(float railVolts) {
    return static_cast<int>(std::lround(railVolts * 1000.0f / VRAIL_DIVIDER_RATIO));
}

static void railBurst(Rail& r, int mv) {
    for (int i = 0; i < 8; ++i) r.noteUndriven(mv);
}

// One commanded drive window: `peak` reached on `samples` control cycles.
static void fireWindow(Rail& r, int peakMv, int samples = 3) {
    r.fireBegin();
    for (int i = 0; i < samples; ++i) r.fireSample(peakMv);
    r.fireEnd();
}

// A window reaches the line or it did not, and the test is the PEAK: a supply
// that got there at any moment in the window fed the coil. The boundary is
// inclusive at VRAIL_FIRE_MIN_MV and the assertion walks both sides of it, so
// moving the line by one millivolt is a decision with a record rather than a
// silent re-rounding.
void test_fire_witness_judges_the_peak_against_the_line() {
    Rail r;
    TEST_ASSERT_EQUAL_INT_MESSAGE(Rail::kNotSensed, r.state(),
                                  "nothing has been read: the verdict is 'no reading'");

    fireWindow(r, VRAIL_FIRE_MIN_MV);          // exactly on the line: reaches it
    TEST_ASSERT_EQUAL_INT(1, r.fires());
    TEST_ASSERT_EQUAL_INT(0, r.fireMisses());
    TEST_ASSERT_EQUAL_INT(Rail::kOk, r.state());
    TEST_ASSERT_FALSE(r.faulted());

    fireWindow(r, VRAIL_FIRE_MIN_MV - 1);      // one mV under: a fire without rail
    TEST_ASSERT_EQUAL_INT(2, r.fires());
    TEST_ASSERT_EQUAL_INT_MESSAGE(1, r.fireMisses(),
                                  "a window under the pull-in line must be witnessed as a miss");
    TEST_ASSERT_EQUAL_INT(Rail::kFireMiss, r.state());
    TEST_ASSERT_TRUE(r.faulted());
    TEST_ASSERT_TRUE(r.untrustworthy());

    // Peak, not mean: rising through the line mid-window still counts, and the
    // recorded peak is what HB prints as `rmax=`.
    Rail r2;
    r2.fireBegin();
    r2.fireSample(VRAIL_ADC_FLOOR_MV);
    r2.fireSample(VRAIL_FIRE_MIN_MV + 60);
    r2.fireSample(VRAIL_FIRE_MIN_MV + 95);
    r2.fireEnd();
    TEST_ASSERT_EQUAL_INT(1, r2.fires());
    TEST_ASSERT_EQUAL_INT(0, r2.fireMisses());
    TEST_ASSERT_EQUAL_INT(Rail::kOk, r2.state());
    TEST_ASSERT_EQUAL_INT(VRAIL_FIRE_MIN_MV + 95, r2.lastFireMaxMv());
}

// A drive window with no sample inside it is BLIND. It is not a miss — nothing
// was measured, so nothing may be concluded — and it is certainly not a pass.
// `blind()` keeps the count visible so "the pulse is shorter than the control
// period" is a fact on the console instead of a silent gap in the witness.
void test_window_with_no_sample_is_blind_not_a_pass() {
    Rail r;
    r.fireBegin();
    r.fireEnd();                        // never sampled
    TEST_ASSERT_EQUAL_INT(1, r.blind());
    TEST_ASSERT_EQUAL_INT(0, r.fires());
    TEST_ASSERT_EQUAL_INT(0, r.fireMisses());
    TEST_ASSERT_EQUAL_INT_MESSAGE(Rail::kNotSensed, r.state(),
                                  "a blind window proves the pin is read, not that the coil was fed");
    TEST_ASSERT_FALSE_MESSAGE(r.faulted(),
                              "no measurement is not a fault measurement");
    TEST_ASSERT_TRUE(r.untrustworthy());   // and it is still not a vouch
}

// A witnessed miss stays witnessed until the machine has seen a run of clean
// windows — enough to say the sag was a load, not a supply. The count is pinned
// here so the clearing rule cannot be quietly lengthened or shortened.
void test_fire_miss_retires_only_after_a_clean_run() {
    Rail r;
    fireWindow(r, VRAIL_FIRE_MIN_MV - 200);
    TEST_ASSERT_TRUE(r.fireMissSeen());
    TEST_ASSERT_EQUAL_INT(Rail::kFireMiss, r.state());

    for (int i = 1; i < VRAIL_FIRE_CLEAR_FIRES; ++i) {
        fireWindow(r, VRAIL_FIRE_MIN_MV + 40);
        TEST_ASSERT_EQUAL_INT_MESSAGE(i + 1, r.fires(), "window count moved under the run");
        TEST_ASSERT_EQUAL_INT(Rail::kFireMiss, r.state());
    }
    fireWindow(r, VRAIL_FIRE_MIN_MV + 40);
    TEST_ASSERT_FALSE_MESSAGE(r.fireMissSeen(),
                              "the clean run is what retires a one-off sag: assert the exact count");
    TEST_ASSERT_EQUAL_INT(Rail::kOk, r.state());
    TEST_ASSERT_EQUAL_INT_MESSAGE(1, r.fireMisses(),
                                  "retiring the verdict does not erase the count of what was seen");
}

// Rail WITHOUT fire: the node sitting at drive level while nothing is commanded
// is an output stage that has not failed closed — the exact rule the safety
// skeleton starts from, now with a witness. Debounced (the coil and the boost's
// output capacitance hold the node up briefly after the gate drops), and the
// debounce restarts on any low sample.
void test_rail_high_with_nothing_commanded_is_a_fault() {
    Rail r;
    r.noteUndriven(VRAIL_ADC_FLOOR_MV);           // the correct idle reading
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);       // one high sample: not yet a verdict
    TEST_ASSERT_FALSE(r.stuckHigh());
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);       // VRAIL_STUCK_SAMPLES in a row
    TEST_ASSERT_TRUE_MESSAGE(r.stuckHigh(),
                             "a node held high with nothing commanded must be named");
    TEST_ASSERT_EQUAL_INT(Rail::kStuckHigh, r.state());
    TEST_ASSERT_TRUE(r.faulted());

    // Interleaved: high, low, high, low never reaches the run count.
    Rail r2;
    for (int i = 0; i < 20; ++i)
        r2.noteUndriven((i % 2) ? VRAIL_FIRE_MIN_MV + 10 : VRAIL_ADC_FLOOR_MV);
    TEST_ASSERT_FALSE_MESSAGE(r2.stuckHigh(),
                              "the stuck-high run must restart on any low sample");
}

// §1 P24, owner ruling 2026-12-09 (ii): the stuck latch RETIRES after
// VRAIL_STUCK_CLEAR_SAMPLES consecutive clean undriven sweeps — graded in all
// three shapes the rule can get wrong: it must retire at N, must NOT retire
// below N, and any high sample must restart the retirement count. And the
// evidence must survive the retirement: the latch stays nameable from the beat.
void test_rail_stuck_latch_retires_after_clean_sweeps() {
    // The N itself is the owner's ruling (2026-12-09), asserted as a literal so
    // widening the constant cannot silently walk the suite green (the same rule
    // that pinned the ReplyWindow bound).
    TEST_ASSERT_EQUAL_INT_MESSAGE(5, VRAIL_STUCK_CLEAR_SAMPLES,
        "the retirement count moved away from the ruling — PLAN.md's rail-verdict "
        "row and this assertion must be re-ruled together");
    Rail r;
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);        // latches
    TEST_ASSERT_TRUE(r.stuckHigh());
    TEST_ASSERT_EQUAL_INT(Rail::kStuckHigh, r.state());

    for (int i = 1; i < VRAIL_STUCK_CLEAR_SAMPLES; i++) {
        r.noteUndriven(VRAIL_ADC_FLOOR_MV);
        TEST_ASSERT_TRUE_MESSAGE(r.stuckHigh(),
            "the latch retired BEFORE N clean sweeps — the retirement must be "
            "debounced exactly like the latch is");
    }
    r.noteUndriven(VRAIL_ADC_FLOOR_MV);            // the Nth clean sweep
    TEST_ASSERT_FALSE_MESSAGE(r.stuckHigh(),
                              "N consecutive clean undriven sweeps must retire the latch");
    TEST_ASSERT_EQUAL_INT(Rail::kOk, r.state());
    TEST_ASSERT_FALSE(r.faulted());
    // The EVIDENCE is not retired: the peak that caused the latch is still on
    // the beat, so a retired verdict is still nameable after the fact.
    TEST_ASSERT_TRUE_MESSAGE(r.undrivenMaxMv() >= VRAIL_FIRE_MIN_MV,
        "retirement erased the readings behind the latch — railumax= must keep them");

    // A high sample inside the retirement run restarts it (both counters).
    Rail r2;
    r2.noteUndriven(VRAIL_FIRE_MIN_MV + 10);
    r2.noteUndriven(VRAIL_FIRE_MIN_MV + 10);       // latches
    for (int i = 0; i < VRAIL_STUCK_CLEAR_SAMPLES - 2; i++)
        r2.noteUndriven(VRAIL_ADC_FLOOR_MV);       // almost enough
    r2.noteUndriven(VRAIL_FIRE_MIN_MV + 10);       // the condition is back: reset
    TEST_ASSERT_EQUAL_UINT8_MESSAGE(0, r2.stuckCleans(),
        "a high sample did not restart the retirement count");
    for (int i = 0; i < VRAIL_STUCK_CLEAR_SAMPLES - 1; i++)
        r2.noteUndriven(VRAIL_ADC_FLOOR_MV);
    TEST_ASSERT_TRUE_MESSAGE(r2.stuckHigh(),
                             "one short of N clean sweeps must NOT retire the latch");
    r2.noteUndriven(VRAIL_ADC_FLOOR_MV);           // now N in a row
    TEST_ASSERT_FALSE(r2.stuckHigh());
}

// Retirement must touch ONLY the stuck verdict: an over-volt (divider) fault
// and a fire-miss keep their own rules, so a run of idle sweeps cannot silence
// the fire witness or the rated-band complaint.
void test_clean_sweeps_retire_stuck_but_nothing_else() {
    Rail r;
    fireWindow(r, VRAIL_OVERVOLT_MAX_MV + 1);      // divider-class fault
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);        // stuck latches on top
    TEST_ASSERT_EQUAL_INT(Rail::kStuckHigh, r.state());   // precedence unchanged
    for (int i = 0; i < VRAIL_STUCK_CLEAR_SAMPLES + 5; i++)
        r.noteUndriven(VRAIL_ADC_FLOOR_MV);        // far past the retirement
    TEST_ASSERT_FALSE(r.stuckHigh());
    TEST_ASSERT_EQUAL_INT_MESSAGE(Rail::kOverVolt, r.state(),
        "the stuck retirement leaked into the over-volt verdict");
    TEST_ASSERT_TRUE(r.faulted());
}

// §1 P24 option (iii): the latch's inputs on the wire. The field is the peak of the
// UNDRIVEN path only — a drive-window peak is normal and would make it useless — and
// the latch case can now be read off the publish instead of inferred.
void test_undriven_peak_is_published_and_undriven_only() {
    Rail r;
    r.noteUndriven(VRAIL_ADC_FLOOR_MV);
    TEST_ASSERT_EQUAL_UINT16(VRAIL_ADC_FLOOR_MV, r.undrivenMaxMv());
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);
    r.noteUndriven(VRAIL_FIRE_MIN_MV + 10);        // this latches stuck-high
    TEST_ASSERT_TRUE(r.stuckHigh());
    TEST_ASSERT_EQUAL_UINT16_MESSAGE(
        VRAIL_FIRE_MIN_MV + 10, r.undrivenMaxMv(),
        "the latch must be able to name the readings behind it");
    // A drive window at full coil voltage must NOT move it.
    fireWindow(r, 3000);
    TEST_ASSERT_EQUAL_UINT16_MESSAGE(
        VRAIL_FIRE_MIN_MV + 10, r.undrivenMaxMv(),
        "the field is the undriven-path peak; drive-window samples stay out of it");
}

// Above the coil's rating is not "a strong rail": it is a divider that has fallen
// open, or a supply outside the coil's rating. Derived from the same rated number
// as the diagnostic band — if anyone hardcodes a ceiling, this reddens.
void test_overvolt_window_is_a_divider_fault() {
    TEST_ASSERT_EQUAL_INT_MESSAGE(
        static_cast<int>(VRAIL_IMPLAUSIBLE_V * 1000.0f / VRAIL_DIVIDER_RATIO + 0.5f),
        VRAIL_OVERVOLT_MAX_MV,
        "the ceiling stopped being derived from the coil's rated voltage");

    Rail r;
    fireWindow(r, VRAIL_OVERVOLT_MAX_MV + 1);
    TEST_ASSERT_EQUAL_INT(Rail::kOverVolt, r.state());
    TEST_ASSERT_TRUE(r.faulted());
    TEST_ASSERT_EQUAL_INT_MESSAGE(0, r.fireMisses(),
                                  "an over-volt window reached the line: it is not a miss");
}

// An idle node at 0 V is CORRECT on this wiring. This is the regression the whole
// re-spec exists to prevent: judged against a standing band, a perfectly wired
// board screamed BIT_BATTERY between every two pulses.
void test_idle_zero_is_not_a_fault() {
    Rail r;
    for (int i = 0; i < 40; ++i) r.noteUndriven(VRAIL_ADC_FLOOR_MV);
    TEST_ASSERT_TRUE(r.sensed());
    TEST_ASSERT_FALSE_MESSAGE(r.faulted(),
                              "the relay is open: the boost output node is 0 V by design");
    TEST_ASSERT_EQUAL_INT(Rail::kOk, r.state());
    TEST_ASSERT_FALSE(r.fireMissSeen());
    TEST_ASSERT_EQUAL_INT(0, r.fires());
    // The diagnostic reading is the floor times the ratio — a constant at the pin,
    // which no ratio cancels. Written as a number so nobody re-derives it as 0.
    TEST_ASSERT_TRUE_MESSAGE(r.volts() > 1.0f && r.volts() < 2.0f,
                             "the idle phantom is the ADC floor through an 11:1 divider");
}

// Never read is its own state, and it splits in two: the ALARM must not fire for
// it (a build that has just booted, or never had the input, is not evidence to
// alarm a diver about), and the pre-dive step must refuse for it (an input nobody
// read is not evidence the coil has voltage). HB's `railstate=3` is that second
// answer written as a number.
void test_never_read_refuses_pre_dive_without_alarming_the_diver() {
    Rail r;
    TEST_ASSERT_EQUAL_INT(Rail::kNotSensed, r.state());
    TEST_ASSERT_FALSE(r.sensed());
    TEST_ASSERT_FALSE_MESSAGE(r.faulted(),
                              "no reading must not raise BIT_BATTERY at boot");
    TEST_ASSERT_TRUE_MESSAGE(r.untrustworthy(),
                             "no reading must not reach a PASS either");
    TEST_ASSERT_FALSE(r.implausible());
}

// The band follows the coil's rated voltage and its published supply tolerance,
// exactly the way the pack band follows VBAT_CELLS: one rated number, the rest
// derived. Since 2026-12-03 the LOW edge is a diagnostic only (see
// test_idle_zero_is_not_a_fault); the ceiling still decides.
void test_rail_band_follows_the_rated_voltage() {
    TEST_ASSERT_FLOAT_WITHIN(0.001f, VRAIL_NOMINAL_V * 0.85f, VRAIL_MIN_V);
    TEST_ASSERT_FLOAT_WITHIN(0.001f, VRAIL_NOMINAL_V * 1.15f, VRAIL_IMPLAUSIBLE_V);
    TEST_ASSERT_TRUE(VRAIL_MIN_V < VRAIL_IMPLAUSIBLE_V);

    // Inside near the top edge, outside past it — derived from the same two
    // numbers, so a change to VRAIL_NOMINAL_V or the tolerance moves the fixtures
    // with it and this still means the same thing.
    Rail inHi, outHi;
    for (int i = 0; i < 12; ++i) {
        railBurst(inHi, railPinMv(VRAIL_IMPLAUSIBLE_V - 0.05f));
        railBurst(outHi, railPinMv(VRAIL_IMPLAUSIBLE_V + 0.05f));
    }
    TEST_ASSERT_FALSE(inHi.implausible());
    TEST_ASSERT_TRUE(outHi.implausible());
}

// A substring pin on a call site is only worth what its name says: a call behind
// a `//` still contains the substring, so "the range is chosen" would survive being
// commented out. This walks back from the call over spaces and refuses a site that
// starts with a line comment. (Mutation-checked: deleting the call AND commenting it
// out both redden this test.)
static bool activeCall(const std::string& src, const std::string& call) {
    size_t at = 0;
    while ((at = src.find(call, at)) != std::string::npos) {
        size_t i = at;
        while (i > 0 && (src[i - 1] == ' ' || src[i - 1] == '\t')) --i;
        const bool commented = (i >= 2 && src[i - 2] == '/' && src[i - 1] == '/');
        const bool block = (i >= 2 && src[i - 2] == '*' && src[i - 1] == '/');
        if (!commented && !block) return true;
        at += call.size();
    }
    return false;
}

// The ADC range behind the pack reading, pinned by source (docs/REVIEW.md 1 P1,
// metered 2026-11-30). Three metered points 761 mV apart at the pin fit gain
// +1.2 % and offset +24.1 mV, worst residual 1.5 mV: the sense path is about
// +0.27 V high at EVERY voltage, while the divider's own resistors meter at 11.01
// against the 11.0 this class multiplies by. A constant that size, that flat, is a
// property of the ESP32's ADC range — and the range had never been chosen: the pin
// ran on the Arduino core's default 11 dB, whose trustworthy region starts well
// above the 309 mV the 3.40 V floor puts on the pin. main.cpp is not compiled by
// any host suite, so without this read, deleting the call back to "whatever the
// core defaults to" changes no test result while putting the whole P1 finding back
// to sleep.
void test_the_adc_range_is_chosen_not_inherited(void) {
    FILE* f = std::fopen("src/main.cpp", "rb");
    TEST_ASSERT_MESSAGE(f != nullptr, "cannot read src/main.cpp - run from the "
                                      "project root");
    std::string src;
    if (f) {
        char buf[4096];
        size_t n;
        while ((n = std::fread(buf, 1, sizeof buf, f)) > 0) src.append(buf, n);
        std::fclose(f);
    }
    TEST_ASSERT_TRUE_MESSAGE(
        activeCall(src, "analogSetPinAttenuation(PIN_VBAT_SENSE, VBAT_ADC_ATTEN_DB)"),
        "the pack pin's ADC range is back to the core's default: the metered "
        "+24 mV offset belongs to that range, so the range has to be a decision");
    // 6 dB ships, measured: four metered points at each range, 11 dB = +27.0 mV at
    // the pin, 6 dB = +18.6 mV. Pinning the value is what makes moving it back an
    // act with a record, and `env:esp32_adatten` is where the old range lives.
    TEST_ASSERT_TRUE_MESSAGE(
        src.find("#define VBAT_ADC_ATTEN_DB ADC_6db") != std::string::npos,
        "the default range moved without this suite learning why");

    f = std::fopen("platformio.ini", "rb");
    TEST_ASSERT_MESSAGE(f != nullptr, "cannot read platformio.ini - run from the "
                                      "project root");
    std::string ini;
    if (f) {
        char buf[4096];
        size_t n;
        while ((n = std::fread(buf, 1, sizeof buf, f)) > 0) ini.append(buf, n);
        std::fclose(f);
    }
    TEST_ASSERT_TRUE_MESSAGE(ini.find("-DVBAT_ADC_ATTEN_DB=") != std::string::npos,
        "the range question is no longer answerable from a build env, so it could "
        "only be answered by editing shipping source");
}

// The fire witness only exists where the pin is actually driven, and main.cpp is
// compiled by no host suite — so this reads the source, the same way the ADC-range
// leg above does (docs/REVIEW.md 1 P9, re-specified 2026-12-03). Four things have
// to stay true together or the whole finding goes back to sleep: the window is
// opened/closed on the FUSED drive level (not on what some logic path wanted), the
// sample is taken on a LATER cycle than the write, the pin is not sampled in
// SensorTask's 1 Hz burst any more, and the rail is judged at all.
void test_the_fire_witness_is_bracketed_at_the_drive_write(void) {
    FILE* f = std::fopen("src/main.cpp", "rb");
    TEST_ASSERT_MESSAGE(f != nullptr, "cannot read src/main.cpp - run from the "
                                      "project root");
    std::string src;
    if (f) {
        char buf[4096];
        size_t n;
        while ((n = std::fread(buf, 1, sizeof buf, f)) > 0) src.append(buf, n);
        std::fclose(f);
    }

    TEST_ASSERT_TRUE_MESSAGE(activeCall(src, "g_rail.fireSample("),
        "the drive window stopped being sampled: `pulses=` is an un-witnessed "
        "counter again, which is the exact P9 defect");
    const size_t write = src.find("digitalWrite(PIN_SOLENOID");
    TEST_ASSERT_TRUE_MESSAGE(write != std::string::npos,
                             "the solenoid pin write moved somewhere this suite cannot see");
    const size_t begin = src.find("g_rail.fireBegin()");
    const size_t sample = src.find("g_rail.fireSample(");
    const size_t end = src.find("g_rail.fireEnd()");
    TEST_ASSERT_TRUE_MESSAGE(begin != std::string::npos && end != std::string::npos,
                             "the window stopped being bracketed");
    TEST_ASSERT_TRUE_MESSAGE(begin > write && end > write,
                             "the window must be bracketed on the FUSED level, after the write");
    TEST_ASSERT_TRUE_MESSAGE(sample < begin || sample > end,
                             "the window's sample must come from a cycle AFTER the drive "
                             "write, not the same one: the first read of a window is one "
                             "control period after the gate went high");

    TEST_ASSERT_FALSE_MESSAGE(activeCall(src, "g_rail.addSample("),
        "SensorTask is sampling the rail again: a 1 Hz burst cannot see a drive "
        "window (witnessed: six fires in 26 s moved nothing)");

    f = std::fopen("include/config/defaults.h", "rb");
    TEST_ASSERT_MESSAGE(f != nullptr, "cannot read include/config/defaults.h");
    std::string dh;
    if (f) {
        char buf[4096];
        size_t n;
        while ((n = std::fread(buf, 1, sizeof buf, f)) > 0) dh.append(buf, n);
        std::fclose(f);
    }
    TEST_ASSERT_TRUE_MESSAGE(dh.find("#define VRAIL_SENSE                         1")
                                 != std::string::npos,
                             "the shipping build stopped judging the coil rail: that is "
                             "a decision, and it should be written down before it happens");
}

// The floor is two terms since 2026-11-30, and this is the leg that keeps both of
// them load-bearing (docs/REVIEW.md §1 P1, metered that day). `vbat=` on this board
// reads HIGH by about a quarter of a volt at every voltage the pack occupies — four
// multimeter points at the ADC pin, fit offset +18.6 mV with 1.8 mV of residual —
// so the DECISION carries the correction while the READING stays wrong on purpose.
// If someone "fixes" this by moving the optimism term into a comment, or by
// restating VBAT_CELL_MIN_V as a single number, the gate silently moves back down
// to a voltage this board reports while the pack is already below the chemistry's
// floor. That is the original P1 fault, rewritten as a tidy constant.
// Re-rounding is up (0.24 measured, 0.25 absorbed), so the remainder fails
// closed. Note what this suite does NOT guard: the SIZE of the optimism term.
// Shrink it to 0.02 V and every assertion above still passes, because the suite
// pins the STRUCTURE of the decision — the magnitude is graded by the bench
// (`tools/hw_accept.py --vbat-fit` re-reads these same two terms off this header
// and refuses a floor it cannot account for). Writing that here rather than
// pretending otherwise is the difference between a pin and a decoration.
void test_the_floor_carries_the_metered_sense_optimism(void) {
    // Derived, not restated: the floor is the chemistry's floor plus the metered
    // optimism of the sense path, and the terms are named separately precisely so
    // this assertion can tell them apart.
    TEST_ASSERT_FLOAT_WITHIN(0.001f,
                             VBAT_CELL_TRUE_MIN_V + VBAT_SENSE_OPTIMISM_V,
                             VBAT_CELL_MIN_V);
    TEST_ASSERT_TRUE_MESSAGE(VBAT_SENSE_OPTIMISM_V > 0.0f,
                             "the optimism term went to zero: either the sense path "
                             "was re-metered and found honest (then say so here) or "
                             "the correction was quietly dropped");

    // The decision this encodes, in one pair of readings: a pack that READS at the
    // chemistry's own floor is truly that much below it, and must be refused.
    //
    // `pinMv` takes PACK volts, so every cell-scale fixture here is multiplied by
    // VBAT_CELLS. At 1 cell the two scales are numerically identical — which is
    // precisely how a cell-scale fixture can sit in this file, green, while
    // secretly meaning "1S only". The 2026-11-30 at-2 rebuild caught exactly that:
    // this fixture read 3.40 V into a 2S gate whose floor is 7.30, which is low
    // for a boring reason (an absurd reading) and not the reason the test says.
    // If a future edit re-drops a `× VBAT_CELLS` here, the at-2 leg of
    // BENCH.md's chemistry item goes red — that leg is what keeps this honest.
    Battery readsAtTrueFloor;
    for (int i = 0; i < 40; ++i)
        burst(readsAtTrueFloor, pinMv(VBAT_CELLS * VBAT_CELL_TRUE_MIN_V));
    TEST_ASSERT_TRUE_MESSAGE(
        readsAtTrueFloor.low(),
        "a reading at the true floor is a pack already below it: the metered "
        "optimism has to be in the threshold, not in a comment");

    // And the boundary sits exactly where the two terms put it — not a volt lower,
    // not a volt higher. Fail-closed on the remainder is the chosen direction, so
    // the side just under the floor must refuse.
    Battery justUnder;
    for (int i = 0; i < 40; ++i) burst(justUnder, pinMv(VBAT_MIN_V - 0.03f));
    TEST_ASSERT_TRUE(justUnder.low());
    Battery justOver;
    for (int i = 0; i < 40; ++i) burst(justOver, pinMv(VBAT_MIN_V + 0.03f));
    TEST_ASSERT_FALSE(justOver.low());

    // The ceiling deliberately does NOT carry the optimism: it fires at a reading
    // of 4.60 V, i.e. a true 4.35 V, which is still above what a 1S cell reaches.
    // Refusing slightly early on a voltage the chemistry cannot produce costs
    // nothing, and moving the ceiling down with the floor would shrink the band
    // until a full cell started tripping the fault detector.
    TEST_ASSERT_TRUE_MESSAGE(
        VBAT_CELL_IMPLAUSIBLE_V - VBAT_CELL_MIN_V >= 0.70f,
        "the band between floor and ceiling got too narrow to hold a real charge: "
        "the ceiling is a fault detector, not a charge limit");
    Battery fullCell;
    for (int i = 0; i < 40; ++i)
        burst(fullCell, pinMv(VBAT_CELLS *
                              (VBAT_CELL_IMPLAUSIBLE_V - VBAT_SENSE_OPTIMISM_V - 0.02f)));
    TEST_ASSERT_FALSE_MESSAGE(fullCell.implausible(),
                              "a full cell plus the metered optimism must still be a "
                              "reading this board calls normal");
    TEST_ASSERT_FALSE(fullCell.low());
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_divider_scaling_and_gate);
    RUN_TEST(test_implausible_reading_is_never_healthy);
    RUN_TEST(test_written_floor_is_the_floor_the_class_uses);
    RUN_TEST(test_median_rejects_spike);
    RUN_TEST(test_ema_converges_monotonically);
    RUN_TEST(test_uninitialised_is_not_low);
    RUN_TEST(test_chemistry_derived_fixtures_still_mean_the_same_thing);
    RUN_TEST(test_fire_witness_judges_the_peak_against_the_line);
    RUN_TEST(test_window_with_no_sample_is_blind_not_a_pass);
    RUN_TEST(test_fire_miss_retires_only_after_a_clean_run);
    RUN_TEST(test_rail_high_with_nothing_commanded_is_a_fault);
    RUN_TEST(test_rail_stuck_latch_retires_after_clean_sweeps);
    RUN_TEST(test_clean_sweeps_retire_stuck_but_nothing_else);
    RUN_TEST(test_undriven_peak_is_published_and_undriven_only);
    RUN_TEST(test_overvolt_window_is_a_divider_fault);
    RUN_TEST(test_idle_zero_is_not_a_fault);
    RUN_TEST(test_never_read_refuses_pre_dive_without_alarming_the_diver);
    RUN_TEST(test_rail_band_follows_the_rated_voltage);
    RUN_TEST(test_the_adc_range_is_chosen_not_inherited);
    RUN_TEST(test_the_fire_witness_is_bracketed_at_the_drive_write);
    RUN_TEST(test_the_floor_carries_the_metered_sense_optimism);
    return UNITY_END();
}
