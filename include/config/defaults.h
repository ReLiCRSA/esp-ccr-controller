// ============================================================================
// defaults.h — startup defaults. Registry-backed settings (NVS) arrive in M2/M5;
// until then these constants are the source of truth.
// See PLAN.md sections 2, 3, 5, 11.
// ============================================================================
#pragma once

// --- ADS1115 ------------------------------------------------------------------
// PGA=16: full scale +/-0.256 V, LSB = 7.8125 uV.
// Nominal cell output: 11 mV at 0.21 bar O2 (air) -> ~1408 counts.
#define ADS_PGA_GAIN                16
#define ADS_PGA_FULLSCALE_V         0.256f
#define ADS_LSB_UV                  (ADS_PGA_FULLSCALE_V * 1e6f / 32768.0f) // 7.8125
#define ADS_DATA_RATE_16SPS         // config bit 0b100
#define ADS_CONVERSION_MS           62.5f          // 16 SPS
// Timing margins: conversion slot + small gap for the config write.
#define ADS_SLOT_MS                 65             // >= conversion time + margin
#define ADS_SETUP_GAP_MS            5
// A present cell whose last valid sample is older than this is STALE
// (driver hang, dead bus, dead channel) -> sensor-health fault.
#define ADS_STALE_MS                1000
// Consecutive I2C transaction failures before a bus recovery attempt.
#define ADS_FAULTS_BEFORE_RECOVERY  2
// Bus recoveries per minute before we raise the warning lamp.
#define ADS_RECOVERY_WARN_PER_MIN   3
// Cell presence: bench today = 2 cells on AIN0/AIN1, AIN2 empty.
// Bit per channel: bit0=AIN0 ... Auto-detection (air cal plausible) lands in M2.
// Three cells fitted on the bench as of 2026-11-22 (A0/A1/A2). This mask is
// what "fitted" means everywhere: ADS polling, voting membership, the
// dashboard's cell rows and the histogram feed. A wired-but-unmasked cell is
// invisible BY DESIGN — update this (and CAL AIR) when the rig changes.
#define CELLS_PRESENT_MASK          0x07

// --- Sensor task ----------------------------------------------------------------
#define SENSOR_TASK_PERIOD_MS       10

// --- Heartbeat / stall supervision (PLAN.md 2.1) --------------------------------
// A watched task must advance its heartbeat within STALL_MS or the supervisor
// fault-logs and restarts the MCU into SAFE mode.
#define TASK_STALL_SENSOR_MS        3000
#define TASK_STALL_HUD_MS           3000
#define SUPERVISOR_PERIOD_MS        500

// --- Battery ---------------------------------------------------------------------
// Chemistry is ONE number here, and every battery threshold in the machine is
// derived from it. That is not tidiness: the pack changed under the firmware
// (a 12 V-style `VBAT_MIN_V 10.5` sat here while the rig ran on a single 3.7 V
// Li-ion with a step-up to 12 V for the solenoid), and that one literal was
// copied into five places — `defaults.h`, `predive.h`'s `Config::vbatMin`,
// `alarms.h`'s `Config::vbatMin`, the `VBAT_MIN` settings default, and
// `tools/pulse_witness.py` — with the settings *range* (3.0..30.0) wide enough to
// keep all of them loaded, and a test fixture asserting 10.5 as the correct
// answer. Moving them one at a time is how the old value survived: at 10.5 V a
// charged 1S pack failed the pre-dive BATTERY step permanently (`vbat=4.92
// batlow=1` on the bench, 2026-11-27), so `AUTO` could never unlock, and nobody
// had written that down anywhere. If the pack becomes two cells in series, change
// VBAT_CELLS and nothing else — except the one published row that follows the
// chemistry, `docs/HANDSET_PROTOCOL.md` §6's `VBAT_MIN` band, and the new
// settings-table join reddens that by key name if it is left behind. Witnessed
// both directions on 2026-11-27: at `2` the tree gives 448/448 native, 896/896
// across both optimisation levels and a clean `env:esp32` link; back at `1`, the
// same counts and the same clean link.
//
//   pack (measured on the bench, 2026-11-27): 1S Li-ion, 3.7 V nominal,
//   4.2 V full, divider top leg on the PACK rail, so `vbat` says nothing at all
//   about whether the 12 V the solenoid needs is actually there. That gap is
//   docs/REVIEW.md 1 P9, not a constant to tune.
#define VBAT_DIVIDER_RATIO          11.0f   // (100k+10k)/10k
// NOTE: the bench multimeter check this line promised was done on 2026-11-30 and
// the answer is DO NOT TRIM. The resistors meter 11.01 against the 11.0 assumed;
// the error is a constant at the ADC pin, which a ratio cannot cancel. See the
// chemistry block below (VBAT_SENSE_OPTIMISM_V) for where the correction lives.
#define VBAT_CAL                    1.00f

// --- chemistry ------------------------------------------------------------------
// The per-cell floor the pack must clear to start a dive. Chosen for the pack,
// not for the cells' datasheet: 3.40 V under the injection pulse is where a
// small 1S cell still has margin left, and the whole point of the gate is that
// a dive must not begin on a pack whose next pulse can brown the board out.
// The diver's own warning margin is the alarm, which reads the same number.
//
// THE FLOOR IS TWO TERMS NOW, AND BOTH ARE NAMED. `vbat=` on this board reads HIGH
// by a metered amount, so the decision has to carry the correction:
//
//   2026-11-30, this bench, four points metered at the ADC pin with a multimeter
//   (221 / 353 / 423 / 1114 mV, `tools/hw_accept.py --vbat-meter`, points kept in
//   logs/p1_points_6db-adatten.jsonl): the conversion fits gain +1.4 mV and offset
//   +18.6 mV at the pin with 1.8 mV of residual, so `vbat=` is
//   (18.6 + 1.4 + 1.8) mV x 11 = 0.24 V optimistic AT EVERY VOLTAGE the pack
//   occupies. The divider is not the fault - its resistors meter 100.1 k / 10.0 k
//   = 11.01 against the 11.0 this file assumes - and two candidate fixes were
//   measured and rejected: a `VBAT_CAL` trim (a ratio cannot cancel a constant, and
//   `--vbat-fit` reddens it and says so), and the ADC range, which helped without
//   fixing it (11 dB measured +27.0 mV, 6 dB +18.6 mV). So the correction lives in
//   the THRESHOLD and the READING stays wrong on purpose: `vbat=` is still about a
//   quarter of a volt high, and anything that displays it has to say so
//   (docs/HANDSET_PROTOCOL.md 6, handset/README.md). Making the number look right
//   instead would put this fault back to sleep.
//
// The rounding is UP (0.24 measured, 0.25 absorbed): what is left over fails
// closed - a pack slightly worse than the absorbed error is refused when it
// technically need not be, which is the safe direction, not the other way round.
#define VBAT_CELLS                          1
#define VBAT_CELL_TRUE_MIN_V                3.40f   // what the pack must actually be
#define VBAT_SENSE_OPTIMISM_V               0.25f   // how much too high vbat= reads
#define VBAT_CELL_MIN_V                     (VBAT_CELL_TRUE_MIN_V + VBAT_SENSE_OPTIMISM_V)
#define VBAT_MIN_V                          (VBAT_CELLS * VBAT_CELL_MIN_V)

// Fail closed on the reading itself, not just on it being low. The divider is
// two resistors on a connector: it can fall open, and the ADC pin then drifts to
// its rail and reports a *healthy* pack. `vbat=34.71` was once actually seen on
// this bench from a pinned sense pin, and a pre-dive gate that only asks "is it
// above the floor?" passes that. Any reading above this is a broken sense node,
// and a broken sense node is a refusal, never a pass.
//
// With the optimism above this fires at a TRUE 4.60 - 0.25 = 4.35 V, still above
// the 4.2 V a full 1S cell reaches: the upper gate refuses slightly early, never
// late. Deliberately left uncorrected, because refusing early on a voltage the
// chemistry cannot produce costs nothing.
#define VBAT_CELL_IMPLAUSIBLE_V             4.60f
#define VBAT_IMPLAUSIBLE_V                  (VBAT_CELLS * VBAT_CELL_IMPLAUSIBLE_V)

// The writable range for VBAT_MIN. Deliberately chemistry-shaped, and tighter
// than the old 3.0..30.0: a range that admits 10.5 V also *keeps* a stored 10.5,
// and the NVS on every board on this bench has one. nvs_store range-checks on
// load, so tightening the range is also the migration that clears the stale
// value instead of letting it outvote the new default forever.
#define VBAT_CELL_RANGE_MIN_V               2.80f
#define VBAT_CELL_RANGE_MAX_V               4.50f
#define VBAT_RANGE_MIN_V                    (VBAT_CELLS * VBAT_CELL_RANGE_MIN_V)
#define VBAT_RANGE_MAX_V                    (VBAT_CELLS * VBAT_CELL_RANGE_MAX_V)

// Series only: two cells whose midpoint is not sensed are one number, and one
// number can be 6.80 V with one cell at 4.00 V and the other at 2.80 V — a pack
// that passes a voltage gate with a dead cell in it. When VBAT_CELLS goes to 2
// the midpoint tap becomes a pre-dive input and this is the refusal.
#define VBAT_CELL_SPREAD_MAX_V              0.30f

#define VBAT_SAMPLE_INTERVAL_MS     1000

// --- The coil rail (docs/REVIEW.md 1 P9) --------------------------------------
// `vbat` is the PACK. The valve does not run on the pack: it runs on a boost
// stage off the pack, and until this block existed nothing in the machine could
// see that second rail at all. The one battery number in `T,`, in HB, in the dive
// file, behind BIT_BATTERY and behind the pre-dive BATTERY step was a verdict
// about a cell — and a pack reading 3.9 V with a dead boost stage passes every
// check this firmware has, starts the dive, and injects nothing.
//
// The rig as the builder described it on 2026-11-28 (PLAN.md 1 "Power
// architecture" is the written form; these constants come from that):
//
//   pack     one protected 18650 (protection board visible on the bench)
//   logic    pack -> its OWN 5 V regulator -> the board. Not from the boost, so a
//            dead boost leaves the controller alive and the coil dead. That is the
//            whole reason a rail sense is worth adding: the failure is silent in
//            `vbat` and invisible in `pulses=`, which counts what the firmware
//            commanded, not what the valve did.
//   coil     boost module marked "TEAYUEW mini boost module 0260508" (Amazon
//            generic), ~12 V out, feeding the valve coil only
//   valve    Heschen 2V025-08, DC 12 V coil = the AirTAC 2V family's `F` voltage
//            code. Family figures from the catalogue page cited in PLAN.md: direct
//            acting, normally closed, 2.5 mm orifice, Cv 0.25, working pressure
//            0-1.0 MPa, activating time <= 0.05 s, permitted coil voltage
//            variation +/-15%.
//
// MEASURED on the bench 2026-12-03 (BENCH.md C3-c, logs/p9_rail_leg_20261203.md):
// the coil meters 23.0 ohm both polarities (0.52 A at 12 V, ~1.7-2.1 A pack-side
// through the boost), the relay fails closed (0 V at the coil and at the sense
// node with the gate open), and the divider's tap, ratio and pin are proven by a
// raw 5 Hz pin trace during three 900 ms fires. STILL UNMEASURED: the boost
// module's input range and switch-current limit, its no-load output, and the sag
// of the shipping 300 ms pulse (only the 900 ms case has been metered). Dive-length
// margin and boost input current are computable now; expected 300 ms sag is not.
//
// Same discipline as VBAT_CELLS: ONE rated number, everything else derived.
#define VRAIL_NOMINAL_V                     12.0f   // the coil's rated voltage

// The diagnostic band, and the implausible ceiling. NOTE what this is NOT any
// more: it is not the verdict. See VRAIL_FIRE_MIN_MV — the boost is fed THROUGH
// the injection relay, so with the relay open the boost output node is 0 V by
// design (measured twice, 2026-12-03), and a standing "is the rail inside its
// band" check therefore has nothing to pass between pulses. What survives here is
// the HIGH side, which is a sense-path fault either way: an open bottom leg parks
// the pin on its rail and reads tens of volts through an 11:1 divider — the exact
// failure `vbat=34.71` was on the pack side (1 P1).
#define VRAIL_TOLERANCE_PCT                 15.0f
#define VRAIL_MIN_V                         (VRAIL_NOMINAL_V * (100.0f - VRAIL_TOLERANCE_PCT) * 0.01f)
#define VRAIL_IMPLAUSIBLE_V                 (VRAIL_NOMINAL_V * (100.0f + VRAIL_TOLERANCE_PCT) * 0.01f)

// THE VERDICT: a fire witness, not a standing level. Owner's decision 2026-12-03,
// after the divider was moved to the boost OUT node and traced on metal. Each
// commanded drive window, did the node come up to this line? That is the question
// P9 was written about: `pulses=` counts what the firmware commanded the valve,
// not what the valve was given, and this is the field that tells them apart.
//
// The line is a PULL-IN margin, not a presence detector: below 8.0 V at a DC12
// coil the valve may simply not open, so a window that never reaches it is a fault
// whether or not something knocked. It is stated in PIN MILLIVOLTS, not rail
// volts, deliberately: the ADC's own zero floor is a pin-domain constant (142 mV,
// dead steady at a true 0 V node, measured the same day) and the divider's two
// legs are still unmetered, so the judgement happens in the domain that was
// actually measured. VRAIL_DIVIDER_RATIO only scales the console `rail:`
// diagnostic — the divider-scaled volts left HB with the band verdict
// (2026-12-03, see §1 P9), and nothing that judges reads the ratio now.
//
// MARGIN, and the run this constant still owes. The 5 Hz trace (metal, fresh 4.06
// V pack, 900 ms pulses) put the node at 860-898 mV inside every fire: this line
// sits 60 mV under the worst fire metered so far, which is the widest, most
// pack-hungry case this bench has run. A weak or cold pack may sit under 800 mV
// and still click fine. If that run shows nuisance trips, THIS number moves — the
// alarm shape does not.
//
// What 800 mV is AT THE COIL, honestly: the arithmetic branch is
// (800-142)*ratio, not 800*ratio, because the floor sits in the conversion rather
// than on the pin — metered 2026-12-05: a meter at GPIO39 read 0.00 V at idle while
// the ADC reported 142 mV for the same pin (BENCH.md, "2026-12-05"). What is still
// not metered is `ratio` itself on the divider as fitted now: the one loaded pair
// taken that day (meter 9.6 V, an average caught between pulses, against
// rmax=928 mV at the pin) implies about 10.3 if the meter was on the node, and it
// cannot have been on the pin at that value. So this stays a pull-in-line check in
// pin millivolts, and no document here claims the line is exactly 8.00 V at the
// coil: at the coded 11.0 the offset branch puts the line at 7.24 V at the node
// ((800-142)*11) and the no-offset branch at 8.80 V (800*11) — the earlier prose in
// this comment said "7.2 V and 8.0 V", which does not match either product; the
// numbers here are the ones that multiply out.
#define VRAIL_FIRE_MIN_MV                   800

// The ADC's own floor at a TRUE 0 V node, measured at the pin (2026-12-03: 142
// mV steady across 26 idle reads and most of a 324-sample trace, on an 11 dB
// attenuated input). A constant in the conversion, which a divider ratio cannot
// cancel — the same lesson the pack block writes about. It is NOT a voltage on the
// pin: metered 2026-12-05, the pin itself sat at 0.00 V while the ADC reported 142
// (BENCH.md, "2026-12-05"). It is written down because the sim has to model it for
// the idle node to read what the bench sees, and because any future VRAIL_CAL trim
// has to account for it.
#define VRAIL_ADC_FLOOR_MV                  142

// The same line used the other way round: the node above the pull-in line while
// NOTHING is commanded means the relay is closed or the drive path has failed
// closed-side-up. Debounced by 1 Hz samples rather than judged on one — the coil
// and the boost's output capacitance hold the node up for a short while after the
// gate goes low (measured: back to the floor inside 200 ms), and a stuck relay is
// a steady condition that no amount of patience hides.
//
// That 200 ms figure is owed a re-meter on the current rig: on 2026-12-05 this
// verdict latched for the first time on metal, four seconds into a round of 800 ms
// pulses, and nothing clears `stuck_` — so the decay time and whether the sample
// landed in a drive gap are §1 P24's open questions, not settled here. What the
// same day DID witness is the quiet case: a fresh boot watched 355 s with nothing
// commanded held `railstate=0` through roughly 355 undriven sweeps
// (logs/railidle_20261205_console.log, BENCH.md), so this debounce is not firing on
// ADC noise at idle and the standing-rail explanation is out.
#define VRAIL_STUCK_SAMPLES                 2

// §1 P24 (2026-12-05): one latched stuck-high verdict used to be write-once, so
// two odd samples — provenance unverified in the one sighting this rig has
// produced — locked the pre-dive solenoid step for the whole boot with no path
// back. Owner ruling 2026-12-09, option (ii): the latch RETIRES after this many
// CONSECUTIVE clean undriven sweeps, symmetric with the fire-miss retirement
// below — a condition verifiably gone should not sentence the boot, and the
// retirement must itself be debounced: any high sample restarts the count. At
// the 1 Hz sweep rate this is ~5 s of witnessed clean idle; the event is NOT
// erased — HB `railumax=` keeps the peak that caused it for the whole boot.
// What this rule does NOT retire: over-volt/divider faults (latched until boot
// by plan) and fire-miss (retired by its own good-fire rule).
#define VRAIL_STUCK_CLEAR_SAMPLES           5

// How many clean windows retire a witnessed fire-miss. One sag-shaped window on a
// cold or half-drained pack is not a permanent fault, and a battery marker that
// can never be retired without a power cycle is how a diver learns to ignore the
// bit. Five is "a whole pulse test went well", not one lucky fire.
#define VRAIL_FIRE_CLEAR_FIRES              5

// Is the rail sensed at all? 0 = the pin is not read anywhere in the machine.
// This is the same switch shape as VBAT_CELLS guarding the midpoint tap: a check
// that reads a pin with nothing on it judges an artifact, and the answer must not
// be "PASS". With 0 the rail is not judged anywhere, the boot line says so out
// loud, HB reports `vrail=0.00 railstate=3`, and host tests pin those sentences so
// nobody reads the absence of a complaint as evidence the rail was checked.
//
// 1 from 2026-12-03: the divider IS fitted (100k/10k, top leg on the boost OUTPUT)
// and the whole path is proven on metal — idle floor 142 mV steady, 860-898 mV
// inside three commanded fires, matching the operator's meter at the node. The
// reason the flip is safe now and was not before is the verdict above: the shipped
// band verdict would have raised BIT_BATTERY on every idle second of a correctly
// wired board, because an idle boost OUT is 0 V by design here.
#define VRAIL_SENSE                         1

// 100k/10k: the same pair, and the same ratio, as the pack sense — so the two
// numbers arrive with the same scale error and the same ~9.1k Thevenin, and one
// metering procedure covers both. 12 V at 11:1 is 1.09 V at the pin, against the
// ~3.1 V usable top of the default 11 dB attenuation: a 12 V rail occupies the
// middle of the range instead of its edge, which is where a sense node that has
// fallen open can still be told apart from a rail that has really over-volted.
// The legs are metered now: the owner checked BOTH divider pairs (this one and the
// pack's) with a DMM on 2026-12-05 and reports them OK as fitted. The ohm values were
// not written down, and the check covers two resistors only — not the ADC's own gain,
// not the VRAIL_ADC_FLOOR_MV idle offset, not the node itself. It also covers nothing
// taken before the divider was fitted correctly: the 2026-12-04 `rmax=3155` beats are
// void by the owner's ruling, an instrument fault rather than a node voltage, and this
// ratio must not be used to turn them into volts (docs/REVIEW.md 5).
#define VRAIL_DIVIDER_RATIO                 11.0f   // (100k/10k + 1) — pairs metered OK, 2026-12-05
#define VRAIL_CAL                           1.00f   // trim with the pack divider, on the meter

// A window peak above the coil's rating is not a strong rail: it is the divider's
// bottom leg open, or a supply outside the coil's rating. Derived from the same
// rated number as the band, so it moves with it.
#define VRAIL_OVERVOLT_MAX_MV               ((int)(VRAIL_IMPLAUSIBLE_V * 1000.0f / VRAIL_DIVIDER_RATIO + 0.5f))

// WHERE the rail is sampled, and why the old place could not work. SensorTask's
// 1 Hz eight-sample burst structurally cannot see a drive window: a 300 ms pulse
// lands in about one sweep in seven, and six commanded 900 ms fires in 26 s moved
// neither HB's `vrail=` nor its verdict on metal (logs/p9_vrail_pair_20261203.log).
// So the CONTROL task owns this pin now, at the solenoid pin write: the window is
// bracketed by the fused drive level, sampled on every later cycle while it is
// high (a 300 ms pulse = 2-3 reads, a 900 ms pulse = 9), and only the cycles with
// nothing commanded feed the old 1 Hz burst — which is now a diagnostic reading of
// a node that is legitimately at 0 V, plus the stuck-relay check. The sample is
// taken at the TOP of a cycle, never in the same cycle as the drive write, so the
// first read of a window is at least one control period (100 ms) after the gate
// went high and is not measuring the relay's own pull time.

// --- Cell calibration (raw -> ppO2) ------------------------------------------
// Factory-fallback slope so an uncalibrated rig still shows plausible numbers;
// it is NOT a substitute for CAL AIR, which the pre-dive/AUTO path requires.
// Bench cells read ~1490 counts in air at PGA=16.
#define CELL_AIR_RAW_NOMINAL        1490.0f
#define CAL_AIR_REF_BAR             0.21f
#define CELL_DEFAULT_SLOPE          (CAL_AIR_REF_BAR / CELL_AIR_RAW_NOMINAL)

// The air floor — the least signal a fitted cell may show IN AIR and still be
// allowed to define an air point. Owner's call, 2026-12-03: "cells below 9 mV
// should fail air cal with the reason bad cells".
//
// Stated in millivolts at the ADC input, on purpose: that is the domain a
// multimeter on a cell confirms and the domain a dead cell fails, and it does not
// depend on the divider/ADC bookkeeping that everything downstream does. What it
// means in counts is derived from the ADC setup, not guessed: at PGA=16 the LSB is
// `ADS_LSB_UV` (7.8125 uV), so 9 mV is 1152 counts. A healthy cell on this bench
// reads ~1490 counts = 11.6 mV in air (the nominal above), and the air reference
// the cell contract is written against is ~11 mV at 21% O2 — so 9 mV sits at ~78%
// of a live air signal: below it a cell is tired, shorted, not connected, or on
// the wrong input, and an air point written from it would silently mis-scale every
// ppO2 the machine then votes with and injects against.
//
// What this does is REFUSE, with a name (`bad cells`, `AirCalWhy::BADCELLS` ->
// `CALAIR_BADCELLS`), and it does NOT commit the air point, does not clamp the
// reading up, and does not raise a diver alarm: it is a gate on writing a
// calibration, not a verdict about the loop. An absent cell (not in the present
// mask) is never judged by this floor — there is nothing fitted there to be bad.
#define CELL_AIR_MIN_MV             9.0f
#define CELL_AIR_MIN_COUNTS         (CELL_AIR_MIN_MV * 1000.0f / ADS_LSB_UV)  // 1152 at PGA=16

// The other side of the air gate, added 2026-12-04 for the point that now
// survives power-up (comms/cal_store.cpp): a stored air raw has to be BELIEVABLE
// as well as sample-able. 2x the bench's nominal air raw = 2980 counts = 23 mV =
// ~0.42 bar at the nominal slope: no sea-level air fill produces that, so a
// record above it is either a corrupt record or a CAL AIR that ran on oxygen,
// and in both cases writing its numbers into every later ppO2 is the wrong
// answer. Provenance: the same ~1490-count bench air reading as the nominal
// above; the factor of two is a sanity ceiling, not a measured cell property.
#define CELL_AIR_MAX_COUNTS         (2.0f * CELL_AIR_RAW_NOMINAL)

// --- CAL AIR sampling window (cal::AirCal) ---------------------------------
// 1 Hz x 12 raw samples. The cells are not solid constants — a little drift,
// hysteresis, and the odd momentary excursion (a cell crosses a neighbour's
// level for one sample and comes back) is what electrochemical cells do —
// so stability is judged against each PRESENT cell's own trend across the
// window, not a flat line: samples must sit within CAL_AIR_SPREAD_MAX ADC
// counts of the fitted trend, up to CAL_AIR_OUTLIER_MAX of them per cell may
// step outside, and the trend itself must not move faster than
// CAL_AIR_DRIFT_MAX_PS counts/s. A true warm-up ramp breaks the rate limit;
// sustained band-crossing is not wander — averaging either would commit a
// lie as the air point. Every reading counts in the mean, outliers included.
#define CAL_AIR_SAMPLES             12
#define CAL_AIR_PERIOD_MS           1000
#define CAL_AIR_SPREAD_MAX          40.0f
#define CAL_AIR_DRIFT_MAX_PS        10.0f
#define CAL_AIR_OUTLIER_MAX         2
#define CAL_AIR_TIMEOUT_MS          90000

// --- Control task -------------------------------------------------------------
// One control cycle every 100 ms. The cycle is what feeds the supervisor
// heartbeat, so a stalled controller reboots the MCU into SAFE.
#define CONTROL_TASK_PERIOD_MS      100
// Control task stack, bytes. Raised 4096 -> 6144 on 2026-12-04 (§1 P21, owner
// decision) after the bootstack probe named the deep paths on metal: the CAL
// AIR refusal print, the CAL AIR save-to-flash, and the pre-dive record +
// console path each reach ~3.7 KB of the old 4096 B, leaving a measured floor
// of 384 B — under stackwatch's 512 B shout line, on this task that drives
// the solenoid pin and holds the software fuse. 6144 B puts the floor back at
// ~2.4 KB. Owner's call: the deep paths are ordinary once-per-command work,
// not something to restructure the console model around; the margin moves.
#define TASK_STACK_CONTROL_BYTES    6144
// HUD task stack, bytes. RULED (owner's D1) and adopted 2026-12-06: the
// surface-log commit now runs on hudTask (the storage split), and §1 P21
// metered that path at ~3.7 KB when it ran on the 4096 B control task. hud
// held the GLOBAL floor all day: 2076 B idle, falling to **588 B at
// 12:35:46 under a dive-edge window** (2026-12-05 soak, stk= beside
// stkslot=hud, held for 434 beats) — the commit path's depth on hud had
// never been metered, and 4096 B proved too tight to leave it that way.
// 6144 B costs 2048 B of DRAM against a 181 104 B heap floor (same soak,
// ~1.1%). Closure witness: the post-flash capture must show hud's floor
// ≥ 2048 B (owner's gate, 2026-12-06) — graded tonight, not claimed yet.
#define TASK_STACK_HUD_BYTES        6144
#define TASK_STALL_CONTROL_MS       1500
// Software fuse on the output path: the solenoid pin may not stay HIGH longer
// than this, whatever the control logic asked for. A pulse is 300 ms, so this
// only fires if something above the driver has gone wrong.
#define INJ_MAX_ON_MS               900

// --- Setpoints (PLAN.md 5) -----------------------------------------------------
#define SP1_BAR                     0.40f   // surface / in water < 2 m
#define SP2_BAR                     0.70f   // in water
#define SP3_BAR                     1.00f   // deeper than SP_DEEP1_M
#define SP4_BAR                     1.30f   // deeper than SP_DEEP2_M
#define SP_IN_WATER_M               2.0f
#define SP_DEEP1_M                  30.0f
#define SP_DEEP2_M                  50.0f
#define SP_HYST_M                   0.5f

// --- Injection -----------------------------------------------------------------
#define INJ_PULSE_MS                300
// Rolling-window cap. It must leave room for the pre-dive cell test's pulses
// (see the static_assert below): the injector may not START a pulse whose own
// width would push the window over the cap, so a cap that is too tight leaves
// the cell test with one pulse and its verdict falls back to a timeout — a
// silently degraded pre-dive check. Values still pending solenoid bench
// calibration; 10% of a 10 s window = 3 x 300 ms, exactly the test's need.
#define INJ_MAX_DUTY_PCT            10
#define INJ_DUTY_WINDOW_MS          10000   //   under-report rich, never over
#define INJ_MIN_GAP_MS              2000
#define INJ_DB_ON_BAR               0.03f
#define INJ_DB_OFF_BAR              0.02f
#define INJ_HIGH_WALL_BAR           1.45f   // never START a pulse at/above
#define INJ_CUTOFF_BAR              1.60f   // force off, latched until < wall
#define INJ_STUCK_SLOPE_BARS        0.05f
#define INJ_STUCK_RISE_BAR          0.06f
#define INJ_STUCK_EVAL_MS           5000
#define INJ_STUCK_HYST_BAR          0.02f

// --- CellProof (PLAN.md 4) ------------------------------------------------------
#define CELLPROOF_ENABLED           1
#define CELLPROOF_DEPTH_M           10.0f
#define CELLPROOF_SP_BAR            1.10f
#define CELLPROOF_MIN_BAR           1.00f
#define CELLPROOF_TIMEOUT_MS        60000
#define CELLPROOF_MAXSP_BAR         0.90f
// Re-arm: cells honest at 10 m can fail at 40 m, and a proof that only runs on
// first descent cannot see it. The trigger is the machine's own evidence - a
// cell it has REJECTED reading this much above the vote, held this long. The
// 50-dive soak showed why it matters: a lying pair stuck above the setpoint
// keeps the valve shut and starves the loop at depth (vote 0.82, real 0.12).
#define CELLPROOF_SUSPECT_GAP_BAR   0.10f   // 2x drift bar: contested, not wobbling
#define CELLPROOF_SUSPECT_MS        20000
#define CELLPROOF_REARM_COOLDOWN_MS 300000
#define CELLPROOF_MAX_ATTEMPTS      3

// --- Alarms --------------------------------------------------------------------
#define PPO2_LOW_ALARM_BAR          0.18f
// Order matters: ALARM (1.40) < INJ_HIGH_WALL (1.45) < INJ_CUTOFF (1.60).
// With the alarm at the wall value the wall silently caps enrichment — the
// loop sits at 1.45 with the diver never told. Found by the 50-dive soak.
#define PPO2_HIGH_ALARM_BAR         1.40f
#define CNS_ALARM_PCT               80.0f

// --- Pre-dive (PLAN.md 7) -------------------------------------------------------
// "Are the cells polarised yet?" — the budget in front of the pre-dive WARMUP
// step and in front of CAL AIR (util/warmup.h latches it once; the `CALAIR,`
// refusal's warmup_left_s is the same number, so the bench leg that waits for
// the gate waits what the machine says rather than what this file says).
//
// 120 s -> 30 s on 2026-12-03, by the owner: "nothing needs 120 to settle before
// we start checks". Stated as the owner's bench judgement, NOT as a metered
// settling curve — this repo has no cold-start polarisation curve on file, and
// the 120 s it replaces had no provenance beyond "cell polarisation, real cells".
// The one settling observation that exists is a WARM reset trace (the 21:44 boot
// of 2026-12-03, logs/hypoxia_hunt_20261203.log): the three raw cell counts sit
// within +/-20 counts (0.3% of the air reading) from the first beat 5 s after
// boot and do not drift across 200 s. That witnesses a warm restart, not a cell
// that has been unpowered for a week — the cold-start curve is owed, and if it
// shows the air point still moving at 30 s, this define is the one line to move.
// Nothing else keys off the 120 s: it is not an alarm delay, not a proof window,
// and the sequence's own patience (AIR/DEPTH/PULSE timeouts) is separate.
#define PREDIVE_WARMUP_MS           30000   // cell polarisation, real cells (owner 2026-12-03)
#define PREDIVE_AIR_TOL_PCT         8.0f
#define PREDIVE_AIR_STABLE          10
#define PREDIVE_DEPTH_MAX_M         1.0f
// How long S_DEPTH waits for the pressure bus to answer AT ALL before it FAILs.
// An invalid depth sample no longer condemns the step on the cycle it lands (a
// one-cycle verdict let a shared-Wire1 hiccup abort a 2-minute sequence), but a
// bus that never answers still ends in FAIL — never a silent hang. The bound is
// the patience a dive already grants a depth sample (PRESSURE_STALE_MS below,
// pinned equal by the static_assert there).
//
// What it costs, on the real firmware, in the two shapes the fault arrives in:
//   * bus dies mid-pre-dive: main.cpp only clears depthValid once
//     PRESSURE_STALE_MS has passed without a sample, so the sequence now waits
//     3 s + 3 s = 6 s from the last measurement before the FAIL. ms5837's backoff
//     tops out at 4 s, so a driver in backoff survives this — the case the grace
//     exists for.
//   * bus never answered (nothing locked, or locked and never converting):
//     depthValid is false from boot, so S_DEPTH's own 3 s grace is the whole
//     wait, and a driver sitting at the 4 s backoff cap can be silent past it and
//     take a FAIL it would have survived with a longer bound. Deliberate: a
//     verdict beats a sequence that never returns one. It is a Config field
//     (predive::Config::depthGraceMs), so the bound is tunable without touching
//     the state machine.
#define PREDIVE_DEPTH_GRACE_MS      3000
// The cell (pulse) test: pulse the valve, every fitted cell must react. The
// verdict is only trustworthy if the requested pulses actually left the valve,
// which is why the duty window is checked against them below.
#define PREDIVE_TEST_PULSES         3
#define PREDIVE_TEST_BASELINE       6       // samples of quiet before pulsing
#define PREDIVE_RISE_MIN_BAR        0.03f
#define PREDIVE_PULSE_TIMEOUT_MS    20000
#define PREDIVE_RECOVER_TIMEOUT_MS  30000
#define PREDIVE_RECOVER_TOL_BAR     0.05f
// The FIRE step (the old SOLENOID step, re-specified by the owner 2026-12-03):
// drive the valve a known number of times and require the rail's fire witness to
// account for every one of them — window-for-window, no misses, no blind drives.
// Separate from PREDIVE_TEST_PULSES because it answers a different question: this
// count is what the witness is compared against pulse-by-pulse, while the cell
// test's count is what the ppO2-rise verdict is built on. Same number today.
#define PREDIVE_FIRE_PULSES         3
// How long the FIRE step waits for those pulses to leave the valve and for the
// rail's window counters to catch up, before it judges what actually happened.
// Bench-derived, not guessed: at the compiled defaults (duty 10 %, 300 ms pulse)
// the injector spaced TEST CELLS pulses ~5 s apart — pulses=2 at t+29.5 s,
// pulses=3 at t+34.5 s (logs/rail_fire_duty10_20261204.log) — so three pulses
// cost ~15 s of gap/duty spacing, plus a control cycle for the last window to
// close and be judged. 30 s is ~2x that, and it is a patience bound only: the
// verdict at the bound is a FAIL naming the shortfall, never a pass.
#define PREDIVE_FIRE_TIMEOUT_MS     30000

static_assert((INJ_MAX_DUTY_PCT * INJ_DUTY_WINDOW_MS / 100) >=
                  PREDIVE_TEST_PULSES * INJ_PULSE_MS,
              "injection duty window cannot hold the pre-dive cell-test pulses");

// --- Dive log ----------------------------------------------------------------
// 30 s snapshot grid (PLAN 10); event-driven snapshots ride the E, lines.
#define DIVE_SNAPSHOT_GRID_MS       30000

// --- Dive continuity (H1): the crash-window grid ------------------------------
// One record carries the diver's tissues across a power cycle. The record is
// written at DIVE END plus on this grid during a dive, and the grid's period IS
// the crash window: restore uses the newest WRITTEN record and fast-forwards it
// across the surface interval exactly, so the worst a reset during a dive can
// cost is one period of depth time that the restore then credits as surface
// off-gassing. Sized against that, not against flash:
//   * at 60 s and 40 m, the tissue error that window can hide is bounded by
//     (ppN2_depth - ppN2_surface) * (1 - e^(-ln2*60/300)) = 3.54 * 0.129 =
//     0.46 bar on the FASTEST (5 min) compartment — every slower compartment
//     moves less in 60 s — which is a few metres of ceiling. The 5 min the
//     reviewer suggested would put that at ~1.8 bar and ~15 m for the same
//     depth, for a 5x saving in writes that this partition does not need.
//   * flash: 60 records/hour, against the dive log's 120 grid rows/hour on the
//     same partition — 10x less traffic than what already ships, and the writes
//     happen on HudTask, never on the control task (contgate.h).
// Seed refresh: how often the surface interval is recomputed while the board
// sits on the surface, so a dive started two days after boot is credited two
// days. One second of granularity against intervals of minutes to days.
#define CONTINUITY_SNAPSHOT_MS      60000
#define CONTINUITY_SEED_REFRESH_MS  1000
// How long HudTask may wait for the log mutex to commit one record. Its stall
// budget is 3000 ms (TASK_STALL_HUD_MS); a record is not worth anywhere near it.
#define CONTINUITY_DRAIN_BUDGET_MS  20
// The same bounded store wait for the surface verdict queue (log/surfgate.h,
// owner ruling 2026-12-06: the commit moved off ControlTask and onto HudTask).
// Sized against the measurement, not a feeling: §1 P25 metered one full-ring
// append at 305-530 ms of compaction + 165-180 ms of record write, so this is the
// wait to get IN behind another writer (an export, a dive row), and 100 ms is
// enough to win the door on the first pass in the ordinary case while staying
// under a fifth of HudTask's 3000 ms stall budget and well under the 5 s beat.
// A verdict that misses the door is not lost: it stays queued (3 slots) and the
// next pass takes it. Only a FULL queue at post time costs a record, and that
// count is HB `surfskip=`.
#define SURFACE_DRAIN_BUDGET_MS     100

// --- Depth ---------------------------------------------------------------------
// Depth source is decided at boot by identity, not by build: the dive-rated
// MS5837-30bar is preferred, the LPS28DFW (Adafruit #6067) is the bench and
// interim wet-test fallback; both drivers live on Wire1 (pins.h) so a wet
// harness fault cannot reach the cell bus. The BMP085 that once held this
// role never ACKed once and was removed 2026-11-23. Depth is derived from
// absolute pressure and a water density, both below.
//
// Absolute pressure -> depth. 1 bar of sea water (1.025 kg/l) = 9.948 m, so
// 100 hPa of weather is about 1 m of water.
//
// There is no conversion constant here any more, and that is deliberate. The
// formula lives in one place — `src/util/depthscale.h` — and BOTH paths call
// it: the control path that turns the sensor's bar reading into the depth on
// the `T,` row, and the deco engine that turns depths into ambient pressure for
// tissue modelling. The comment used to read "kept as one constant because the
// depth the control chain sees and the depth the deco engine converts must
// agree" while the deco engine quietly carried its own copy of the arithmetic
// in three places, written out with a different type and a different density
// source. That is how a 1000x error survived: the constant here was wrong and
// the engine's copy was right, so no comparison the machine could make with
// itself showed anything.
//
// UNITS MATTER, and getting them wrong is silent: rho*g is Pa/m only if rho is
// in kg/m3, and 1 bar = 100 000 Pa, so a density given in kg/L converts to bar/m
// as density * g / 100. Written as / 100000 with a kg/L density — as this was
// until 2026-11-24 — the constant is 1000x too small and every depth is 1000x
// too deep: with the depth sensor live for the first time the bench reported
// `T,37.04` at the surface (ambient 1016.7 hPa against SURFACE_PRESSURE_BAR
// 1013.0) and the setpoint engine walked from SP1 0.40 bar to SP3 1.00 bar while
// the machine was sitting on a table. Depth had never been valid on any bench
// before that day, so nothing downstream had ever seen a non-zero number to
// disbelieve. The scale is now pinned against literals in
// `test/test_depthscale` — not derived from this file, which would inherit an
// error here rather than catch one.
//
// The density below is the COMPILE-TIME default for the `WATER_DENSITY`
// setting; that setting is what both paths actually use at run time, so a diver
// switching between sea and fresh moves the depth on the wire and the deco
// plan together, on one ruler.
#define PRESSURE_ENABLE             1
#define WATER_DENSITY_KGL           1.025f
#define SURFACE_PRESSURE_BAR        1.013f
#define PRESSURE_STALE_MS           3000
// The pre-dive's DEPTH step grants this same bus the same patience before it
// FAILs the sequence (PREDIVE_DEPTH_GRACE_MS). One policy, pinned: waiting on a
// depth bus longer than a dive is willing to wait on it would leave the diver
// watching a pre-dive that is politely polling something the rest of the
// firmware has already called dead. A shorter pre-dive grace is allowed.
static_assert(PREDIVE_DEPTH_GRACE_MS <= PRESSURE_STALE_MS,
              "pre-dive depth grace must not outlast the dive's depth staleness watchdog");

// --- HUD pattern timing (ms) ------------------------------------------------------
#define HB_AUTO_ON_MS               500     // 1 Hz
#define HB_AUTO_OFF_MS              500
#define HB_STANDBY_ON_MS            1000    // slow blink
#define HB_STANDBY_OFF_MS           1000
#define HB_DOUBLE_ON_MS             100     // double-beat: degraded / SAFE
#define HB_DOUBLE_OFF_MS            100
#define HB_DOUBLE_GAP_MS            700
