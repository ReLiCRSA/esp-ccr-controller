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
// Same divider DSP as the pack (sensors/dividersense.h, graded above through
// Battery), different verdicts: LOW needs patience, HIGH does not, and an input
// that was never read is neither healthy nor condemned until a build decision
// says it exists at all.
// ---------------------------------------------------------------------------

static constexpr int railPinMv(float railVolts) {
    return static_cast<int>(std::lround(railVolts * 1000.0f / VRAIL_DIVIDER_RATIO));
}

static void railBurst(Rail& r, int mv) {
    for (int i = 0; i < 8; ++i) r.addSample(mv);
}

// One sweep below the band is a measurement of a pulse, not of the supply:
// SensorTask's 1 Hz burst lands on a 300 ms pulse roughly one sweep in seven,
// and a mid-dive nuisance alarm on BIT_BATTERY is how a diver learns to ignore
// the marker that means "do not trust this power". So LOW is a RUN COUNT, and
// the run only counts sweeps whose processed reading is genuinely out of band —
// the EMA lag means a single sag-shaped sweep does not even start the count.
void test_rail_low_needs_consecutive_low_sweeps() {
    Rail r;
    for (int i = 0; i < 3; ++i) railBurst(r, railPinMv(VRAIL_NOMINAL_V));
    TEST_ASSERT_FALSE(r.low());
    TEST_ASSERT_TRUE(r.sensed());

    // A supply held below the band. The assertion is an equivalence, checked on
    // EVERY sweep: the alarm is up exactly when the processed reading has been
    // out of band for VRAIL_LOW_SAMPLES sweeps in a row. That pins the run
    // counter itself — a test that only asked "does it eventually alarm, and
    // not on sweep 1?" survived the debounce being deleted outright, because
    // the EMA alone takes two or three sweeps to cross a band, which mimics
    // the count well enough to fool a loose window.
    int belowRun = 0;
    for (int sweep = 1; sweep <= 20; ++sweep) {
        railBurst(r, railPinMv(VRAIL_MIN_V - 1.0f));
        if (r.volts() < VRAIL_MIN_V) ++belowRun; else belowRun = 0;
        TEST_ASSERT_EQUAL_INT_MESSAGE(belowRun >= VRAIL_LOW_SAMPLES, r.low(),
                                      "the alarm left the rule 'out of band for "
                                      "VRAIL_LOW_SAMPLES sweeps in a row' on some sweep");
    }
    TEST_ASSERT_TRUE(r.low());
    TEST_ASSERT_TRUE_MESSAGE(belowRun >= VRAIL_LOW_SAMPLES,
                             "the fixture must actually drive the reading out of band");

    // And recovery releases it. The same equivalence, run backwards: the run
    // counter zeroes on the first PROCESSED sweep back inside the band — which
    // is not the first burst fed, because the EMA takes a sweep or two to come
    // back — and the alarm must leave exactly when the rule says it does, not
    // after an extra grace and not still lingering.
    for (int sweep = 1; sweep <= 12; ++sweep) {
        railBurst(r, railPinMv(VRAIL_NOMINAL_V));
        if (r.volts() < VRAIL_MIN_V) ++belowRun; else belowRun = 0;
        TEST_ASSERT_EQUAL_INT_MESSAGE(belowRun >= VRAIL_LOW_SAMPLES, r.low(),
                                      "the release left the same rule the raise used");
    }
    TEST_ASSERT_FALSE(r.low());
}

// HIGH has no run counter — an open bottom leg parks the pin on its rail and
// that is steady, and a steady fault needs no patience. The EMA still kills one
// spurious burst, which is a spike filter, not a debounce.
void test_rail_high_needs_no_run_counter() {
    Rail r;
    railBurst(r, railPinMv(VRAIL_NOMINAL_V));
    TEST_ASSERT_FALSE(r.implausible());

    // Open divider: the pin sits on its ~3.3 V rail, which through 11:1 is
    // tens of rail volts — one processed sweep puts the reading past the ceiling.
    railBurst(r, railPinMv(VRAIL_IMPLAUSIBLE_V + 20.0f));
    TEST_ASSERT_TRUE_MESSAGE(r.implausible(),
                             "a sense node on its rail must be implausible at once");
    TEST_ASSERT_TRUE(r.untrustworthy());

    // One clean sweep back does not clear it instantly — that is the EMA, not a
    // debounce — but it does not need a run either: the same number of bursts
    // that took LOW off the band take this one back inside.
    for (int i = 0; i < 12; ++i) railBurst(r, railPinMv(VRAIL_NOMINAL_V));
    TEST_ASSERT_FALSE(r.implausible());
}

// Never-sensed is its own state, and it is untrustworthy without being "low":
// with VRAIL_SENSE=0 nothing feeds this object, and "no reading" must not
// silently mean "healthy" — HB's vrail=0.00 railstate=3 is the honest answer.
void test_rail_never_sensed_is_untrustworthy_but_not_low() {
    Rail r;
    TEST_ASSERT_FALSE_MESSAGE(r.low(), "no reading is not a LOW reading: the alarm "
                                       "path is gated by VRAIL_SENSE, not by faking a level");
    TEST_ASSERT_FALSE(r.implausible());
    TEST_ASSERT_FALSE(r.sensed());
    TEST_ASSERT_TRUE(r.untrustworthy());
}

// The band follows the coil's rated voltage and its published supply tolerance,
// exactly the way the pack band follows VBAT_CELLS: one rated number, the rest
// derived. If anyone hardcodes 10.2 or 13.8 somewhere, this leg reddens.
void test_rail_band_follows_the_rated_voltage() {
    TEST_ASSERT_FLOAT_WITHIN(0.001f, VRAIL_NOMINAL_V * 0.85f, VRAIL_MIN_V);
    TEST_ASSERT_FLOAT_WITHIN(0.001f, VRAIL_NOMINAL_V * 1.15f, VRAIL_IMPLAUSIBLE_V);
    TEST_ASSERT_TRUE(VRAIL_MIN_V < VRAIL_IMPLAUSIBLE_V);

    // Inside near both edges, outside past them — derived from the same two
    // numbers, so a change to VRAIL_NOMINAL_V or the tolerance moves the
    // fixtures with it and this still means the same thing.
    Rail inLo, inHi, outHi;
    for (int i = 0; i < 12; ++i) {
        railBurst(inLo, railPinMv(VRAIL_MIN_V + 0.05f));
        railBurst(inHi, railPinMv(VRAIL_IMPLAUSIBLE_V - 0.05f));
    }
    TEST_ASSERT_FALSE(inLo.low());
    TEST_ASSERT_FALSE(inHi.implausible());
    TEST_ASSERT_FALSE(inHi.low());
    for (int i = 0; i < 12; ++i) railBurst(outHi, railPinMv(VRAIL_IMPLAUSIBLE_V + 0.05f));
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
    RUN_TEST(test_rail_low_needs_consecutive_low_sweeps);
    RUN_TEST(test_rail_high_needs_no_run_counter);
    RUN_TEST(test_rail_never_sensed_is_untrustworthy_but_not_low);
    RUN_TEST(test_rail_band_follows_the_rated_voltage);
    RUN_TEST(test_the_adc_range_is_chosen_not_inherited);
    RUN_TEST(test_the_floor_carries_the_metered_sense_optimism);
    return UNITY_END();
}
