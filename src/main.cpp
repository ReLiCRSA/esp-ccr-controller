// ============================================================================
// main.cpp — task layer: sensors, HUD, supervisor and the ControlTask.
//
// All the control *decisions* live in ctrl::Loop (control/loop.{h,cpp}), the
// same code the PC simulator runs its fault scenarios against. This file only
// moves data between hardware and that chain, and keeps it alive.
//
// Watchdog stack (PLAN.md 2.1):
//   1. TWDT (ESP-IDF task watchdog): diagnostic dumps when a task stops
//      feeding — it warns, the supervisor below acts.
//   2. Supervisor task: SensorTask / HudTask / ControlTask each post a
//      heartbeat; if any goes STALL_MS silent, the supervisor writes a fault
//      record into .noinit DRAM (survives software restart) and esp_restart()s
//      the MCU. A stalled controller is the most dangerous stall there is, so
//      it gets the tightest budget.
//   3. Post-reset policy: any watchdog-driven or brownout boot comes up in
//      SAFE mode: solenoid pin left failsafe-low (never taken over as an
//      output), HB double-beat, ERR solid. Handset ACK (M5) leaves SAFE.
// ============================================================================
#include <Arduino.h>
#include <new>
#include <atomic>
#include <esp_heap_caps.h>
#include <esp_system.h>
#include <esp_task_wdt.h>

#include "config/pins.h"
#include "config/defaults.h"
#include "control/calibration.h"
#include "control/configbox.h"
#include "control/loop.h"
#include "sensors/ads1115_bus.h"
#include "sensors/battery.h"
#include "sensors/rail.h"
#include "sensors/depth_announce.h"
#include "sensors/depth_manager.h"
#include "sensors/lps28.h"
#include "sensors/ms5837.h"
#include "sensors/wire_transport.h"
#include "comms/heapwatch.h"
#include "comms/cal_store.h"
#include "comms/nvs_store.h"
#include "comms/settings.h"
#include "comms/settings_apply.h"
#include "comms/telemetry_bridge.h"
#include "comms/session.h"

#include "util/depthscale.h"
#include "util/numfmt.h"
#include "util/stackwatch.h"
#include "util/bootstack.h"   // §1 P21 probe; compiles to nothing unless -DBOOTSTACK
#include "util/cycleprobe.h"  // §1 P22 probe; compiles to nothing unless -DCYCLEPROBE
#include "util/warmup.h"
#include "control/cellhist.h"
#include "comms/uart2_task.h"
#include "comms/web_server.h"
#include "comms/web_watch.h"
#include "log/rowfill.h"
#include "log/continuity.h"   // H1: the dive-start verdict line + snapshot stamping
#include <esp_timer.h>
#include "util/pinfuse.h"
#include "hud.h"

// ---------------------------------------------------------------------------
// Fault record: .noinit DRAM is not zeroed on software reset, so this struct
// tells the next boot WHY we rebooted. The magic guards against garbage.
// ---------------------------------------------------------------------------
struct FaultRecord {
    uint32_t magic;
    uint32_t code;       // 0 = none, 1 = sensor stall, 2 = hud stall,
                         // 3 = brownout seen, 4 = twdt dump then stall
    uint32_t uptimeMs;
    uint32_t espReason;
};
constexpr uint32_t FAULT_MAGIC = 0x52424654; // "RBFT"

static FaultRecord g_fault __attribute__((section(".noinit")));

#if defined(TEST_TWDT_PANIC) || defined(TEST_TWDT_MASKED)
// ---------------------------------------------------------------------------
// Bench-only TWDT probe record (env:esp32_twdtmeasure / env:esp32_twdtmask).
//
// The interval the watchdog review asked about — stall to expiry — cannot be
// read off the console by subtracting the two lines' stamps: the `E (<ms>)`
// prefix ESP_LOG prints is NOT on the same epoch as millis() or
// esp_timer_get_time() in this build (the first version of this probe
// subtracted them and reported 14 s for a 3 s gap). So the firmware measures it
// itself, on one clock, and hands the number across the reset the panic causes:
// the ISR user hook the SDK calls from task_wdt_isr writes the expiry instant
// into .noinit DRAM, which survives a software reset (the same trick
// FaultRecord above uses), and setup() prints it on the next boot.
//
// The handler runs in interrupt context, so it does two 32-bit stores and
// nothing else — no printf, no Serial.
// ---------------------------------------------------------------------------
struct TwdtProbeRecord {
    uint32_t magic;
    uint32_t lastFeedEspMs;   // esp_timer ms of the sensor task's last fed loop
    uint32_t expiredEspMs;    // esp_timer ms when task_wdt_isr ran
};
constexpr uint32_t TWDTPROBE_MAGIC = 0x54574450;  // "TWDP"

static TwdtProbeRecord g_twdtProbe __attribute__((section(".noinit")));
static volatile uint32_t g_twdtLastFeedEspMs;

extern "C" void esp_task_wdt_isr_user_handler(void) {
    g_twdtProbe.lastFeedEspMs = g_twdtLastFeedEspMs;
    g_twdtProbe.expiredEspMs = (uint32_t)(esp_timer_get_time() / 1000);
    g_twdtProbe.magic = TWDTPROBE_MAGIC;
}
#endif

// ---------------------------------------------------------------------------
// Heartbeats: written by watched tasks, read by the supervisor.
// ---------------------------------------------------------------------------
struct Heartbeat { volatile uint32_t seq; };
static Heartbeat g_hbSensor{0};
static Heartbeat g_hbHud{0};

static Ads1115Bus  g_ads;
// Not static: `VBAT_MIN` is written at runtime, and the apply path lives in
// session_wiring.cpp — the floor this object warns on has to be the one the
// diver set, so the applier has to reach it (same reason g_loop/g_settings are
// plain globals).
Battery     g_battery;
// Series packs only, and 0 means "not sensed". The pack sense reads the whole
// stack, and a whole stack can read fine with one cell in it dead (6.80 V is
// 4.00 + 2.80), so this is the second half of the pre-dive battery verdict —
// sampled beside the pack sample so the two numbers come from the same instant.
// Never read while VBAT_CELLS is 1, which is why it stays 0 there and the
// pre-dive step skips the comparison instead of judging an unwired pin.
static float       g_vbatMidV = 0.0f;
// The ~12 V the valve actually runs on. Whether this pin is read at all is a
// build decision (VRAIL_SENSE in defaults.h); the divider is fitted and the
// verdict is a FIRE WITNESS as of 2026-12-03. What must not happen is the
// silent version of the flag — the boot line, HB's `railstate=3` and the
// pre-dive step all say the rail is not judged, because "no number" is exactly
// how a dead boost stage used to look healthy (docs/REVIEW.md 1 P9).
static Rail        g_rail;
static volatile bool g_sensorStale = false;
static HudState    g_systemState = HudState::STANDBY;

// ---------------------------------------------------------------------------
// Control chain. ctrl::Loop holds every control decision (and is what the PC
// simulator exercises); this file feeds it and actuates the result.
// ---------------------------------------------------------------------------
// Non-static (internal-linkage-free): the handset/web command tasks reference
// these through externs. The linker — not a comment — enforces the wiring;
// a static here would leave those externs unresolved and the map file would
// grow a undefined-weak hole nobody notices until a task dereferences NULL.
//
// What is NOT here anymore is the applied configuration. It used to be
// `ctrl::Config g_ctrlCfg`, written field by field by the settings path while
// three other tasks read it, so a reader could catch a pair mid-update — a new
// ALLO_HIGH beside the old ALLO_CUTOFF, a lowered GF_LOW beside the old GF_HIGH
// — which is a combination settings_apply.cpp guarantees cannot exist, handed
// back by the global. The applied rules are a published generation now
// (control/configbox.h); this file reads one per cycle and the settings path
// publishes one when it has finished applying.
ctrl::Loop* g_loop = nullptr;   // constructed in setup(): needs config
static Heartbeat      g_hbControl{0};
static volatile bool  g_controlRunning = false;

// Cell calibration: raw ADC counts -> ppO2 bar. Seeded with a factory slope so
// an uncalibrated rig still shows plausible numbers; CAL AIR (and the pre-dive
// air check) is what makes those numbers trustworthy.
static cal::Cal g_cellCal[3];

// CAL AIR sampler (cal::AirCal): the command path only raises a request
// flag; the window runs here, in ControlTask, which owns the raw snapshot,
// the dive state and the solenoid.
static cal::AirCal g_airCal{cal::AirCal::Cfg{
    CAL_AIR_PERIOD_MS, static_cast<uint8_t>(CAL_AIR_SAMPLES),
    CAL_AIR_SPREAD_MAX, CAL_AIR_DRIFT_MAX_PS, CAL_AIR_OUTLIER_MAX,
    CAL_AIR_TIMEOUT_MS}};

// CAL O2 span sequencer (cal::O2Sequencer) — the §1 P6 decision, wired
// 2026-11-30: the same split as AirCal above. The command path only raises a
// request flag; the arm gate, the enrichment, the ceiling and the solver all
// run here, in ControlTask, which owns the raw snapshot, the dive state and
// the valve. Parameters arrive through the applied ctrl::Config (the four
// CAL_O2_* settings keys, clamped in order by settings_apply). The valve
// enrichment rides the injector's non-AUTO pulse path — the one the pre-dive
// solenoid step and `TEST CELLS` already use — so walls, cutoff, duty and gap
// are enforced where they live, not re-implemented here.
static cal::O2Sequencer g_o2Seq{cal::Config{}};
// "no numbers for that verdict": refusals carry no raw point (the record must
// state the refusal, not invent counts).
static const float kCalO2NoRaw[3] = {0.0f, 0.0f, 0.0f};

#if PRESSURE_ENABLE
// Depth lives on its own hardware I2C port (Wire1, pins.h): a wet-harness
// fault or a latched depth chip can never wedge the bus feeding ppO2, and
// each bus recovers (bit-bang clocks + STOP) on its own pins.
// The arbiter picks the source at boot by identity — dive-rated MS5837
// preferred, bench LPS28DFW as fallback — and the choice is LOCKED until
// the next power cycle. Nothing swaps the depth source mid-dive.
static press::WireTransport g_pBus(Wire1, PIN_I2C1_SDA, PIN_I2C1_SCL, "Wire1");
static press::Ms5837        g_ms5837(g_pBus);
static press::Lps28         g_lps28(g_pBus);
static press::DepthArbiter  g_depth(g_ms5837, g_lps28);
#endif
static volatile float g_depthM = 0.0f;
static volatile bool  g_depthValid = false;

// Telemetry snapshot published by ControlTask, read by HUD / handset / web
// bridges. Scalars only, so no lock is needed: 32-bit loads and stores are
// atomic on this core, and a status line is allowed to catch last cycle's
// value. What must never happen is a reader dereferencing the loop's own
// state while the controller is mid-update — hence the copy. The struct and
// the event ring live in comms/telemetry_bridge.h (host-tested).
bridge::Telemetry g_bridgeTel{};
bridge::EventRing g_bridgeEvents;
bridge::DiveTotals g_bridgeTotals;
// The last CAL AIR verdict (running / OK / refused, with the raw numbers).
// ControlTask writes it — it owns the sampler — and the command path reads it
// for `GET CALAIR`; the terminal verdicts also go out as `E,<t>,7,<code>`.
// Until 2026-11-24 this fact existed only as console text.
bridge::CalAir g_calAirStatus;
// The last CAL O2 verdict, same single-writer discipline (bridge::CalO2).
bridge::CalO2 g_calO2Status;
// Which chip owns depth, published by SensorTask (it owns the arbiter and the
// drivers) and read by `GET DS` on either transport. A copy, not a pointer into
// the driver: `identity()` is a char array the driver rewrites with snprintf each
// time it re-identifies after a bus fault, and a command task that read it
// mid-write could print an unterminated prefix.
bridge::DepthSource g_depthSrc;

// Rolling per-cell ppO2 histograms for the web histogram page (PLAN 9).
// One writer: ControlTask, on the control thread, once per cycle -- the
// same single-writer discipline as the chain itself. The command path only
// reads this for display (GET HIST), which the A5e rules allow.
cellhist::Hist g_cellHist;

// Settings + command surface (referenced by comms/uart2_task.cpp).
settings::Registry g_settings;
volatile bool g_calAirRequest = false;
// `CAL AIR CLEAR` (§1 P19, 2026-12-04): the command task raises it; ControlTask
// erases the flash record and resets the RAM cell map on ITS cycle, because the
// cell map is ControlTask's to write (the command tasks only ever read the
// published view). Declared volatile for the same cross-task reason as below.
volatile bool g_calAirClearRequest = false;
// §1 P19 item 3 (2026-12-04): a point this boot LOADED from flash, waiting to be
// published. setup() reads the record; ControlTask publishes it, because the
// CalAir struct is ControlTask's single-writer state and the command tasks only
// read the published view. The latch is not read once at task start: setup() and
// the task's first cycle have no order between them, so the publish happens on
// the first cycle that FINDS the latch set, whenever setup() set it.
volatile bool g_calAirStoredPending = false;
cal::AirPoint g_calAirStoredPoint;
// CAL O2 request flags (2026-11-30): the command task raises, ControlTask
// reads/clears — the g_calAirRequest discipline, declared volatile for the
// same cross-task reason (see session_wiring.cpp).
volatile bool g_calO2ArmRequest = false;
volatile bool g_calO2ConfirmRequest = false;

static void setSystemState(HudState s) {
    if (g_systemState == s) return;
    g_systemState = s;
    hudSetState(s);
}

// Task-private snapshots of the published generation (control/configbox.h).
// STATICS, not locals: the payload is 284 bytes, and the supervisor runs on a
// 3072-byte stack whose measured headroom was exactly the bench's 512-byte
// warning threshold — putting a generation on that stack failed the acceptance
// run on its first try (HB stk= fell to 320). What makes a static here a
// per-task copy rather than the shared global this replaced is that exactly one
// task writes and reads each of them: the settings path never touches these, it
// publishes a generation and each task takes its own.
static ctrl::Config g_sensorRules;      // sensorTask only
static ctrl::Config g_controlRules;     // controlTask only
static ctrl::Config g_supervisorRules;  // supervisorTask only

// Which generation ControlTask last read, for the heartbeat's `cfggen=` field.
// Written only by controlTask and read only by hudTask: a 32-bit load is atomic
// on this core, the same rule comms/telemetry_bridge.h states for its scalars.
// It exists because "the chain is running the rules I just set" is a claim, and
// the box makes it checkable — the pair `<published>/<chain>` on HB says whether
// the two are the same number without anyone having to reason about task order.
static volatile uint32_t g_chainCfgGen;

// ---------------------------------------------------------------------------
// heapwatch's device read (comms/heapwatch.h). Declared there, defined HERE
// because this is the translation unit that has the platform headers: comms/
// heapwatch.cpp keeps the tracking and the `HEAP,` formatting host-testable, and
// the native build links neither this file nor comms/web_server.cpp, so the one
// ESP-IDF call sits with the one owner of the beat.
//
// `MALLOC_CAP_DEFAULT` is what `std::malloc` allocates from, so the block this
// reports is the block the two web export routes would have got. Reporting total
// free instead would have been the number that lies: 150 KB free with no 64 KB
// block still refuses an export.
// ---------------------------------------------------------------------------
namespace comms {
namespace heapwatch {
void sampleDevice() {
    note(static_cast<uint32_t>(ESP.getFreeHeap()),
         static_cast<uint32_t>(heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT)));
}
}  // namespace heapwatch
}  // namespace comms

// ---------------------------------------------------------------------------
// SensorTask — core 0, high priority. Never blocks beyond one Wire timeout.
// ---------------------------------------------------------------------------
static void sensorTask(void*) {
    esp_task_wdt_add(NULL); // diagnostics: TWDT dumps backtraces on stall
    vTaskDelay(pdMS_TO_TICKS(200)); // let boot/serial settle
    uint32_t lastBat = 0;
#if defined(TEST_TWDT_PANIC) || defined(TEST_TWDT_MASKED)
    bool twdtAnnounced = false;   // one announce line, then stay quiet and unfed
    uint32_t twdtLastLoop = 0;    // the last iteration that DID feed TWDT
#endif
    // One generation of the applied rules per sample. Depth is converted with
    // the diver's water density, and that number lives in the published
    // config; reading the field off the shared struct while the settings path
    // was mid-update was how a sample could be measured with a ruler the deco
    // engine was not using (control/configbox.h). setup() publishes the boot
    // config before it creates this task, so the first read always answers;
    // the fallback is the compile-time default, kept as the belt rather than
    // the route — a density of 0.0 divides the conversion to infinity, and an
    // infinite depth reads as a sensor reading rather than as a bug.
    if (!ctrl::configRead(g_sensorRules)) g_sensorRules.deco.waterDensity = WATER_DENSITY_KGL;
    for (;;) {
        stackwatch::sample(stackwatch::SLOT_SENSOR);
        const uint32_t now = millis();
        ctrl::configRead(g_sensorRules);   // newest generation; keeps the last on a miss

#ifdef TEST_SENSOR_STALL
        // Livelock simulation: keeps feeding TWDT (so the diagnostic layer
        // stays quiet) but stops advancing the heartbeat — only the
        // supervisor can catch this class of failure.
        if (now > 8000 && now < 15000) {
            esp_task_wdt_reset();
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
#endif
#if defined(TEST_TWDT_PANIC) || defined(TEST_TWDT_MASKED)
        // Bench-only watchdog probe (env:esp32_twdtmeasure / env:esp32_twdtmask).
        // The difference from TEST_SENSOR_STALL above is the whole point: this
        // stall does NOT feed TWDT, so the hardware countdown is allowed to run.
        //
        //   TEST_TWDT_PANIC  — the hud, control and uart2 tasks are not
        //       subscribed either (see their sites below). SensorTask is then the
        //       only subscription, so the ONE hardware timer has nobody re-arming
        //       it and the expiry is the SDK's own timeout arithmetic. This run
        //       measures the stall -> panic interval.
        //   TEST_TWDT_MASKED — every task keeps its subscription, which is what
        //       the diver's build does. The question this run asks is whether a
        //       healthy neighbour's esp_task_wdt_reset() re-arms the countdown on
        //       behalf of the stalled task and hides it. Answered on the bench
        //       2026-11-27: NO. hud, control and uart2 kept feeding and the timer
        //       still expired 3059 / 3019 ms after the sensor task's last feed,
        //       and the panic dump named `- sensor (CPU 0)` alone. A reset sets
        //       the calling task's bit; the ISR runs on the timer's own period and
        //       reports the bits that were not set. The masked interval matches the
        //       single-subscription one (3061 / 3011 ms) to within tens of ms,
        //       which is the console dump's cost, not a difference in the timeout.
        //
        // Both builds also compile out the supervisor's heartbeat-stall restarts
        // (see supervisorTask), otherwise the supervisor wins the race at 1500 ms
        // and the measurement is about the supervisor, which is already graded by
        // env:esp32_stalltest.
        if (now > 8000 && !twdtAnnounced) {
            twdtAnnounced = true;
            // BOTH clocks on one line: the panic line's `E (<ms>)` stamp is
            // esp_timer milliseconds (the timer starts before the bootloader
            // hands over), while millis() starts at the app, so the interval is
            // ONLY comparable across the two lines when this line carries the
            // esp_timer stamp too. The first version of this probe subtracted
            // millis() from the panic stamp and got 14 s out of a 3 s gap.
            const unsigned long espMs = (unsigned long)(esp_timer_get_time() / 1000);
            Serial.printf("TWDTPROBE: sensor stalled at espMs=%lu (last fed millis=%lu, that loop started %u ms ago), %s\n",
                          espMs, (unsigned long)twdtLastLoop, (unsigned)(now - twdtLastLoop),
#ifdef TEST_TWDT_PANIC
                          "sensor is the ONLY TWDT subscription: expect a task_wdt expiry"
#else
                          "ALL tasks still subscribed: expect no expiry if a neighbour's feed re-arms it"
#endif
            );
        }
        if (now > 8000) {
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
#endif
#if defined(TEST_TWDT_PANIC) || defined(TEST_TWDT_MASKED)
        // Only reached by iterations that go on to feed TWDT at the end of the
        // loop, so this is the last iteration that fed: the panic line's own
        // timestamp minus this number is the stall -> expiry interval, with at
        // most one SENSOR_TASK_PERIOD_MS of quantization (printed in the announce
        // line so the arithmetic is checkable from the capture).
        twdtLastLoop = now;
        g_twdtLastFeedEspMs = (uint32_t)(esp_timer_get_time() / 1000);
#endif
        g_ads.tick(now);

#if PRESSURE_ENABLE
        // Depth is polled by the SAME task that owns the ADC driver, even
        // though depth sits on Wire1: one task owns both buses, transactions
        // are strictly sequential, each capped by its Wire timeout. The
        // arbiter holds the boot-locked source and drives its state machine.
        g_depth.begin(now);      // arbitrates until locked; then re-inits on fault
        g_depth.start(now);      // no-ops unless the cycle is idle
        bool depthSane = false;
        if (g_depth.poll(now)) {
            const float p = g_depth.pressureBar();
            if (p > 0.2f) {      // a sane absolute pressure before deriving depth
                // The same conversion the deco engine uses, from the same
                // density the diver set (`WATER_DENSITY`): a depth on the wire
                // and a ceiling/NDL must be measured with one ruler. See
                // util/depthscale.h for why this line used to be its own
                // arithmetic and what that cost.
                g_depthM = static_cast<float>(depthscale::depthFromSensorBar(
                    p, SURFACE_PRESSURE_BAR, g_sensorRules.deco.waterDensity));
                g_depthValid = true;
                depthSane = true;
            }
        }
        // locked() first: there is no source to go stale before boot-lock.
        if (g_depth.locked() && now - g_depth.lastGoodMs() > PRESSURE_STALE_MS)
            g_depthValid = false;
        // Say it once, and say it about a READING rather than about a lock. The
        // drivers report READY the instant the chip is IDENTIFIED (WHO_AM_I,
        // PROM CRC) — the first conversion comes later, paced by the driver's
        // own sample window — so an announce wired to the lock printed
        // `ready, 0.0 hPa`, and that line is the bench's evidence for which
        // sensor, at which address, reading what (BENCH.md C3-a). `depthSane`
        // is the same `p > 0.2f` gate the control path uses, so there is one
        // rule about what counts as a reading. And a source that identifies but
        // never produces one now says so: "no sensor fitted" and "identified,
        // no data" are different facts, and silence reads like the first one.
        static press::Announcer depthAnnouncer;
        const press::Announcer::Action depthAct = depthAnnouncer.update(
            now, g_depth.locked(), depthSane,
            g_depth.locked() ? g_depth.pressureBar() : 0.0f);
        if (depthAct != press::Announcer::Action::NONE) {
            char dline[160];
            const size_t dn = depthAnnouncer.line(depthAct, g_depth.sourceName(),
                                                  dline, sizeof(dline));
            if (dn) Serial.write(dline, dn);
            else Serial.println("depth: ** announce line would not fit");
        }
        // Publish the depth source for `GET DS`, every cycle. The boot announce
        // states the choice once, to the console, before any client is listening;
        // a handset that connects later, or a diver who wants to know whether the
        // metres are still being measured rather than held, asks this.
        //
        // The rules (name only while locked, bounded copy, no age from "never")
        // live in bridge::publishDepthSource, not here: main.cpp is excluded from
        // the native build, so rules written at this call site would be rules no
        // test could see. The arguments are the arbiter's own facts — and
        // g_depthValid is the same flag that decides whether the control path uses
        // a sample at all, so `used` cannot drift from the thing it describes.
        //
        // A locked source that has gone quiet keeps its name and shows the truth
        // in used/healthy/age: it is still the chip holding the slot, which is
        // exactly what the arbiter's boot-lock promises.
        bridge::publishDepthSource(g_depthSrc, g_depth.locked(), g_depthValid,
                                   g_depth.healthy(),
                                   g_depth.locked() ? g_depth.lastGoodMs() : 0u,
                                   g_depth.sourceName());
#endif

        if (now - lastBat >= VBAT_SAMPLE_INTERVAL_MS) {
            lastBat = now;
            for (int i = 0; i < 8; ++i)
                g_battery.addSample(analogReadMilliVolts(PIN_VBAT_SENSE));
#if VBAT_CELLS >= 2
            // Same divider ratio on the midpoint as on the pack, so the two
            // numbers are comparable as volts. One sample, not a burst: this
            // feeds a 0.3 V agreement check, not a spike-sensitive gate, and a
            // second 8-sample burst in this task would push the sensor cycle's
            // I2C-free window out for no verdict gain.
            g_vbatMidV = analogReadMilliVolts(PIN_VBAT_MID_SENSE) * 1e-3f
                         * VBAT_DIVIDER_RATIO * VBAT_CAL;
#endif
            // The coil rail is NOT sampled here. It used to be — one read in the
            // 1 Hz battery burst — and that is the shape that could not see a
            // drive window: six commanded 900 ms fires in 26 s moved neither HB's
            // `vrail=` nor its verdict (BENCH.md C3-c, logs/p9_vrail_pair_20261203
            // .log). The CONTROL task owns this pin now, at the solenoid write,
            // because that is the only place that knows when the valve is being
            // driven. The idle sentence below stayed here for two years because
            // that is where the sampling used to be.
        }

        g_sensorStale = g_ads.anyStale(now);

        // The two battery faults need different words, even though they raise the
        // same marker: "flat" and "blind" are different things to fix, and HB's
        // number plus `batlow=1` leaves a reader doing arithmetic to find out
        // which. Edges only, like every other console statement here.
        //
        // No float format specifier, not even for the two compile-time limits:
        // this runs on SensorTask, a fixed-stack task, and newlib's float path is
        // what put this controller into SAFE mode twice (tools/float_audit.py
        // gates the rule). The chemistry limits are constants, so they render
        // once through numfmt — which means they still follow VBAT_CELLS rather
        // than being typed out again here.
        static bool lastBlind = false;
        if (g_battery.implausible() != lastBlind) {
            lastBlind = g_battery.implausible();
            static char floorTxt[12], ceilTxt[12];
            static bool limitsRendered = false;
            if (!limitsRendered) {
                limitsRendered = true;
                numfmt::fixed(floorTxt, sizeof floorTxt, VBAT_MIN_V, 2);
                numfmt::fixed(ceilTxt, sizeof ceilTxt, VBAT_IMPLAUSIBLE_V, 2);
            }
            char mv[12];
            const char* reading = numfmt::fixed(mv, sizeof mv, g_battery.volts(), 2);
            if (lastBlind) {
                Serial.printf("battery: sense IMPLAUSIBLE: %s V cannot be a %u-cell pack "
                              "of this chemistry (floor %s V, ceiling %s V). BATTERY stays "
                              "up: an unreadable pack is not a good pack.\n",
                              reading, (unsigned)VBAT_CELLS, floorTxt, ceilTxt);
            } else {
                Serial.printf("battery: sense is back inside the plausible band for a "
                              "%u-cell pack (floor %s V, ceiling %s V)\n",
                              (unsigned)VBAT_CELLS, floorTxt, ceilTxt);
            }
        }

        // The coil rail's words live with the code that samples it — the control
        // task, at the solenoid write. See the note above where the sampling was.
        g_hbSensor.seq++;
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(SENSOR_TASK_PERIOD_MS));
    }
}

// Worst ControlTask cycle since the last HB beat, ms (declared here so the
// HB printer below can publish it; controlTask updates and hudTask resets —
// the same one-writer-per-side split as every other HB field). This is the
// H2 observability layer: the supervisor's stall budget stops being folklore
// the moment the bench can read the margin.
uint32_t g_worstCycleMs = 0;

// The deco picture ControlTask computes and publishes every cycle
// (deco/view.h). One writer: controlTask. Readers take seqlock snapshots of
// the bridge slot (g_bridgeTel.view), never this object and never deco_.
deco::View g_decoView;

// ---------------------------------------------------------------------------
// HudTask — core 1. Owns LED patterns and the periodic serial status line
// (the status line keeps printing even if the sensor path is in trouble —
// that asymmetry is intentional for soak debugging).
// ---------------------------------------------------------------------------
static void hudTask(void*) {
#ifdef TEST_TWDT_PANIC
    // Bench-only (env:esp32_twdtmeasure): NOT subscribed, so the hud task's
    // healthy feed cannot re-arm the single hardware timer on behalf of the
    // stalled sensor task.
#else
    esp_task_wdt_add(NULL);
#endif
    for (;;) {
        stackwatch::sample(stackwatch::SLOT_HUD);
        const uint32_t now = millis();
        hudUpdate(now);
        // Captive DNS rides here, not on the handset task: UART2 may be
        // unwired on the bench (task never created), and a phone that cannot
        // resolve anything is a "page does not load" bug report every time.
        comms::web::service();

        // Dive continuity (H1): the FLASH half, here rather than in ControlTask on
        // purpose (contgate.h). ControlTask posts a snapshot; this task takes the
        // log mutex and commits it, because its stall budget (3000 ms) is twice
        // the control task's and one 86-byte record is worth 20 ms of waiting, not
        // more. A snapshot the store refused outright is said once here and counted
        // on HB (`contskip=`): the older record on flash still stands, so the
        // diver is not in danger — but the bench has to be able to see that the
        // picture it is restoring is one snapshot older than it thinks.
        if (g_loop) {
            const comms::ContDrain cd =
                comms::continuityDrain(*g_loop, CONTINUITY_DRAIN_BUDGET_MS);
            if (cd == comms::CONT_LOST)
                Serial.println("continuity: ** snapshot REFUSED by the store - the older "
                               "record still stands, this one is gone (contskip= on HB)");
        }

        // Surface verdict records (surfgate.h): the FLASH half of CAL AIR / CAL O2
        // / pre-dive / continuity-loss, here rather than in ControlTask on purpose
        // and with a number attached — one full-ring append of this log metered
        // 305-530 ms of compaction plus 165-180 ms of record write on the task
        // carrying the 1500 ms stall budget (§1 P25, 2026-12-05). HudTask's stall
        // budget is twice that, and these records are a handful per power-up.
        // One pass drains the queue (cap = its depth); the announce rides the
        // WRITE because `seq` exists only once the store stamps it, and that line
        // is the join key the battery proves console<->file agreement with.
        for (int pass = 0; pass < logfmt::SURFACE_PENDING_SLOTS; ++pass) {
            logfmt::SurfaceRecord landed{};
            const comms::SurfDrain d =
                comms::surfaceLogDrain(SURFACE_DRAIN_BUDGET_MS, landed);
            if (d == comms::SURF_DRAINED) {
                Serial.printf("surface: record %lu id %u value %u\n",
                              (unsigned long)landed.seq,
                              static_cast<unsigned>(landed.id),
                              static_cast<unsigned>(landed.value));
                continue;
            }
            // Only one of the other three answers is news, and the gate names it
            // directly: SURF_DROPPED means a record is gone and already counted in
            // HB `surfskip=`, and `landed` holds THAT record, so it can be named.
            // (Naming it by diffing the counter instead would be a race: the dive
            // closer drains this same queue on the command task, and its loss would
            // be reported here against a `landed` that is not the record it lost.)
            if (d == comms::SURF_DROPPED)
                Serial.printf("surface: record LOST id %u value %u - the store would not take "
                              "it back (surfskip= on HB)\n",
                              static_cast<unsigned>(landed.id),
                              static_cast<unsigned>(landed.value));
            break;       // BUSY or EMPTY: nothing more to do this pass
        }

        static uint32_t lastStatus = 0;
        if (now - lastStatus >= 5000) {
            lastStatus = now;
            const auto& st = g_ads.stats();
            char vb[16], vt[16], sp[16];
            uint8_t stackSlot = 0;
            const uint32_t stackFree = stackwatch::worstFree(&stackSlot);
            // uart2 gets its own field rather than being folded into the
            // minimum: the minimum belongs to the smallest task (supervisor,
            // 3072 B) and stays flat no matter what a client asks for, so a
            // command-path spike in the task that actually crashed on
            // 2026-11-23 would hide behind it. Appended, per the HB rule.
            const uint32_t uart2Free = stackwatch::freeFor(stackwatch::SLOT_UART2);
            // NOTE: the leading fields are the format soak_logger.py parses.
            // New fields are appended, never reordered or renumbered. `stk=` is
            // appended for exactly that reason, and it is there because of the
            // uart2 panic of 2026-11-23: a stack overflow was invisible on the
            // host and invisible on the bench until it rebooted the controller.
            // Free bytes left in the tightest task is now a number we watch.
            //
            // What `stk=` IS, stated where the bench will read it (§1 P21,
            // 2026-12-04): stackwatch::worstFree() — the MINIMUM over all six
            // task slots — not the control task's number. It read as control's
            // for every capture on file because control was the tightest task;
            // after the P21 stack raise (6144 B) the floor moved to another
            // task, and a reader that assumed "control" would grade the wrong
            // question. `stkslot=`, appended at the end of the beat from the
            // same day, names whose number it is.
            //
            // The H2 fields follow the same precedent, appended:
            //   worst=    worst ControlTask cycle since the last beat, ms. The
            //             supervisor reboots at 1500 ms of silence; this is the
            //             margin, so hw_accept can GRADE it instead of assuming
            //             the control loop is fast enough.
            //   logskip=  30 s dive-file rows this boot lost to a busy log
            //             (rowgate.h deferral ran out of road). A silent skip
            //             would edit the dive; this counts the edit out loud.
            //   surfskip= same policy for surface verdict records (CAL AIR,
            //             pre-dive). Cumulative since boot, like stk's worst.
            //   contskip= dive-continuity snapshots that came due and never
            //             reached /continuity.bin (H1). The counter is the point:
            //             a dive seeded from an OLDER record than the diver's
            //             tissues is a dive whose ceiling is computed from a
            //             stale picture, and that has to be visible on the bench
            //             rather than inferred after the fact from the record's
            //             own seq. Cumulative, like the two above.
            //   cfggen=  the APPLIED rules as a generation pair (control/
            //             configbox.h): `<published>/<chain>` — how many generations
            //             the settings path has published since boot, and which one
            //             ControlTask last read. Equal means the chain is running
            //             exactly what the last SET produced. `published` ahead of
            //             `chain` by one is normal and bounded: a SET lands between
            //             ControlTask's read and the solenoid pin fuse of the next
            //             100 ms cycle. Ahead by MORE than one means a control cycle
            //             is not reading, which is the same failure the supervisor
            //             reboots for — now visible on the beat before it happens.
            //
            // Batch E (docs/REVIEW.md 1 P9): `railstate=<n>` after cfggen=. The
            // pair published with batch E was `vrail=<volts> railstate=<n>`;
            // RE-SPECIFIED 2026-12-03 from a standing band check to a FIRE
            // WITNESS (the boost is fed through the injection relay, so an idle
            // node at 0 V is correct, and a 1 Hz sweep cannot see a 300 ms drive
            // window; see sensors/rail.h), and the owner took `vrail=` out the
            // same day: it judged nothing, and on correct wiring its idle value
            // is the ADC floor through an 11:1 divider (~1.56 "V") — a number
            // that reads as a fault to anyone who has not metered the floor.
            // The diagnostic reading lives in the console `rail:` sentence, in
            // integer pin millivolts. Captures taken before this change carry
            // `vrail=` and the graders must still parse them. Verdict codes:
            //   0 sense path alive, no fault witnessed
            //   1 FIRE WITHOUT RAIL — a commanded window whose node never reached
            //     VRAIL_FIRE_MIN_MV (dead boost, relay contact, broken lead)
            //   2 above the coil's rating — divider fault, not a strong supply
            //   3 NOT SENSED — this build does not read the pin (VRAIL_SENSE=0),
            //     or the input has never produced a reading
            //   4 rail at drive level with NOTHING commanded — output stage not
            //     failing closed
            // Appended after the heap tail (§1 P12/P15) on 2026-12-03: the fire
            // witness counters — `rfires=` windows judged since boot, `rmiss=`
            // of them that never reached the pull-in line, `rmax=` the peak of
            // the last judged window in pin millivolts. This is what makes
            // `pulses=` a witnessed claim instead of a count of commands:
            // pulses=3 next to rfires=3 rmiss=0 is the console saying the valve
            // was actually fed when it was commanded.
            //   rblind= appended 2026-12-04 (docs/REVIEW.md §1 P22): windows that
            //             closed with NO sample inside them — a drive shorter than
            //             the control period, or a period longer than the drive
            //             (metered: 445-662 ms beats beside INJ_PULSE_MS 300). A
            //             blind window is neither a pass nor a fault: the node may
            //             have come up fine and this task simply never looked.
            //             Without this field the beat cannot explain its own
            //             arithmetic — a capture ending `pulses=9 rfires=6 rmiss=0`
            //             has three drives no field accounts for. With it,
            //             `pulses >= rfires + rblind` is an identity a bench can
            //             grade — judged and blind are disjoint halves of every
            //             commanded window — and `rmiss <= rfires` its companion,
            //             because a miss is a KIND of judged window (rail.h
            //             fireEnd). The additive `+rmiss` wording that stood here
            //             double-counted; it reddened a real relay-open battery
            //             on 2026-12-06, the first capture ever with rmiss>0, and
            //             the fault was this comment, not the board. Usefulness is an open question
            //             (owner, 2026-12-04); the accounting is not.
            //
            // docs/REVIEW.md §1 P12, appended after railstate= on 2026-11-29:
            //   heap=     total free bytes at this beat.
            //   heapmin=  the lowest total this boot has been seen to hold, at the
            //             beat, at the web layer's connect/after-command points, or
            //             AT a refused export — whichever came first.
            //   heapbig=  the biggest CONTIGUOUS free block. This was the number an
            //             export decision turned on: until 2026-11-29 both web routes
            //             malloc'd one 64 KB block (comms/heapwatch.h's kExportBlock),
            //             so a board with 150 KB free in fragments refused the
            //             download that heap= says it can afford — §1 P12's 503s and
            //             §1 P13's nine flood legs are that sentence measured. Before
            //             this field existed the 503 count was the entire heap
            //             telemetry available here, and it arrived only after the
            //             allocation had lost. The routes stream now (§1 P15), so
            //             this field describes the flood rather than predicting a
            //             refusal, and kExportBlock survives as the ruler the
            //             artifacts are graded against, not as an allocation.
            //   expref=   web exports refused for want of memory since this boot —
            //             the §1 P12 failure, visible on a console capture from a
            //             soak that never opened a browser. The handset's
            //             `LOG EXPORT n` streams through a sink and cannot add to
            //             this count; that asymmetry is the finding, not a quirk.
            //             After §1 P15 the routes ask for no block, so a non-zero
            //             value here means the response object itself would not
            //             allocate — the count staying 0 under a flood is the claim.
            //   expab=    exports CUT SHORT after they started — the streamed web
            //             route stopped because a dive opened under it, or a flash
            //             read failed partway (docs/REVIEW.md §1 P15). Appended
            //             2026-11-29, after `expref=`, because a download that dies
            //             in flight is a different fact from one that was never
            //             started, and the diver's browser sees only a short file.
            // All five are comms/heapwatch.cpp's counters, read once per beat.
            comms::heapwatch::sampleDevice();
            const comms::heapwatch::Snapshot mem = comms::heapwatch::snapshot();
            const uint32_t worstCycleMs = g_worstCycleMs;
            g_worstCycleMs = 0;  // "since the last HB beat": the bench grades
                                 // per-beat margin, not an ever-climbing max
            Serial.printf("HB st=%d c0=%d c1=%d c2=%d fresh=%d%d%d "
                          "smp=%lu i2cerr=%lu rec=%lu vbat=%s "
                          "stale=%d batlow=%d"
                          " vote=%s sp=%s al=0x%04x mode=%d pulses=%lu sol=%d ctrl=%d"
                          " stk=%u u2stk=%u worst=%u logskip=%u surfskip=%u contskip=%u"
                          " cfggen=%u/%u"
                          " railstate=%d"
                          " heap=%lu heapmin=%lu heapbig=%lu expref=%lu expab=%lu"
                          " rfires=%u rmiss=%u rmax=%u rblind=%u stkslot=%s"
                          // D3: the surface ring's state, appended after stkslot= per
                          // the append-only rule. `surfpend=` is how many verdict
                          // records are waiting on HudTask, `surfill=` how many readable
                          // records are on flash (cached: never a scan on the beat),
                          // `surfcomp=` how many full-ring rewrites this boot has done.
                          // Together they let a capture witness the condition behind
                          // section 1 P25 instead of inferring it from a VFS complaint.
                          " surfpend=%u surfill=%d surfcomp=%u"
                          // §1 P24 option (iii): the stuck latch's own witness,
                          // appended per the HB rule. A capture that ever shows
                          // railstate=4 can now read railumax= and see the readings
                          // that latched it (or prove they were < 800 mV, which would
                          // be a firmware bug in the latch itself).
                          " railumax=%u"
                          // §1 P25 closure item (c), seq-range half, ruled 2026-12-07:
                          // `surflo=` is the lowest sequence still readable on flash,
                          // so a live capture sees the ring's seq range beat by beat
                          // instead of only at boot. -1 = no pass over the file yet;
                          // the cache rides passes the firmware already makes (see
                          // SurfaceStore::seqLoCached). Appended last, per the rule —
                          // until §1 P29's visibility pass appended the web witnesses
                          // after it (append-only: wreq= requests that reached routing,
                          // wchurn= the vendor's accept-failure lines; see
                          // comms/web_watch.h for why each exists).
                          " surflo=%d wreq=%lu wchurn=%lu"
                          // §1 P25 closure item (c), ratio half, 2026-12-10:
                          // `surfpost=` verdict records posted into the surface
                          // gate since boot, `surfdrain=` drain passes attempted.
                          // The ratio is the claim the 100 ms budget made but
                          // never witnessed: ~1 drain per post means every post
                          // landed on a first pass, no pending retry ever needed.
                          // Appended last, per the HB rule.
                          " surfpost=%lu surfdrain=%lu\n",
                          static_cast<int>(g_systemState),
                          g_ads.raw(0), g_ads.raw(1), g_ads.raw(2),
                          g_ads.fresh(0, now), g_ads.fresh(1, now),
                          g_ads.fresh(2, now),
                          (unsigned long)st.samples,
                          (unsigned long)st.i2cErrors,
                          (unsigned long)st.recoveries,
                          numfmt::fixed(vb, sizeof(vb), g_battery.volts(), 2),
                          g_sensorStale, g_battery.low(),
                          numfmt::fixed(vt, sizeof(vt), g_bridgeTel.shownPpo2, 3),
                          numfmt::fixed(sp, sizeof(sp), g_bridgeTel.setpointBar, 2),
                          g_bridgeTel.alarmBits,
                          (int)g_bridgeTel.voteMode, (unsigned long)g_bridgeTel.pulses,
                          (int)g_bridgeTel.solenoid, (int)g_controlRunning,
                          (unsigned)stackFree, (unsigned)uart2Free,
                          (unsigned)worstCycleMs,
                          (unsigned)comms::diveLogSkippedRows(),
                          (unsigned)comms::surfaceSkippedRecords(),
                          (unsigned)comms::continuitySkipped(),
                          (unsigned)ctrl::configGeneration(),
                          (unsigned)g_chainCfgGen,
                          VRAIL_SENSE ? g_rail.state() : Rail::kNotSensed,
                          (unsigned long)mem.freeHeap, (unsigned long)mem.minFreeHeap,
                          (unsigned long)mem.largestBlock, (unsigned long)mem.exportRefusals,
                          (unsigned long)mem.exportAborts,
                          (unsigned)g_rail.fires(), (unsigned)g_rail.fireMisses(),
                          (unsigned)g_rail.lastFireMaxMv(), (unsigned)g_rail.blind(),
                          // §1 P21's residual: stk= is the MINIMUM over all six
                          // task slots, so the number alone does not say which
                          // task is tight. Until 2026-12-04 control always was,
                          // which let a bare `stk=` read as "control's floor";
                          // with control at 6144 B it is not. Appended last, per
                          // the HB rule. "none" while nothing has sampled yet
                          // (worstOf leaves the index at 0 with a 0 reading —
                          // printing "sensor" there would be a lie).
                          (stackFree ? stackwatch::name(stackSlot) : "none"),
                          comms::surfacePendingRecords(), comms::surfaceRecordsCached(),
                          comms::surfaceLogCompactions(),
                          (unsigned)g_rail.undrivenMaxMv(),
                          (int)comms::surfaceSeqLoCached(),
                          (unsigned long)g_webWatch.requests(),
                          (unsigned long)g_webWatch.churn(),
                          (unsigned long)comms::surfaceGatePosts(),
                          (unsigned long)comms::surfaceGateDrains());
            // Shout for the machine overall AND for the handset task by name, so
            // a command-path regression is named instead of averaged away.
            if (stackFree != 0 && stackFree < stackwatch::kWarnFreeBytes) {
                Serial.printf("** stack low: %u bytes free in '%s'\n",
                              (unsigned)stackFree, stackwatch::name(stackSlot));
            }
            if (uart2Free != 0 && uart2Free < stackwatch::kWarnFreeBytes) {
                Serial.printf("** stack low: %u bytes free in 'uart2'\n", (unsigned)uart2Free);
            }
        }

        g_hbHud.seq++;
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

// ---------------------------------------------------------------------------
// Surface log records (PLAN 16) — the durable copy of a verdict
//
// A calibration verdict and a pre-dive result are facts about the machine, not
// about a dive, so they cannot live in a dive file: the dive that a failed
// pre-dive check prevents never gets a file to hold the row. They get a record in
// /surface.bin, which the web can export. The handset sees them live
// (`E,<t>,7,<code>`) but has no command to ask for the history — a stated cost,
// recorded in docs/HANDSET_PROTOCOL.md §8, not an oversight.
//
// Two or three flash writes per power-up, never one per control cycle — and
// since 2026-12-06 not a flash write ON the control cycle at all: these callers
// post a 24 B copy into the verdict queue and HudTask commits it (log/surfgate.h,
// owner ruling on §1 P25's measurement — the inline commit ran 305-530 ms of
// compaction + 165-180 ms of record write on a full ring, a quarter of this
// task's stall budget). CAL AIR aborted by a dive (code 4) still lands mid-dive;
// the dive's own grid rows are already being written there, so this adds a
// record, not a new kind of risk.
// ---------------------------------------------------------------------------

// CONTROL-TASK CALLER, shared by all four verdict edges (CAL AIR, CAL O2,
// pre-dive, continuity-lost): post, never write. Nothing is said here on success
// — the console line for a record rides the DRAIN, because the seq it carries is
// assigned by the store at write time (2026-11-26: a gate that announced its own
// unstamped copy printed `surface: record 0` and broke the console<->file join the
// battery grades). What IS said here is the one failure a post can see — the queue
// was full — and it NAMES the record that died: §1 P25's diagnosability gap was
// that the old "DEFERRED - store busy" sentence said a record was parked and never
// which one was lost.
static void surfaceQueueRecord(logfmt::SurfaceRecord& r) {
    logfmt::SurfaceRecord gone{};
    if (comms::surfaceLogAppendBounded(r, &gone) == comms::SURF_LOST)
        Serial.printf("surface: record LOST id %u value %u - queue full, the oldest "
                      "waiting record is gone (surfskip= on HB)\n",
                      static_cast<unsigned>(gone.id),
                      static_cast<unsigned>(gone.value));
}

static void surfaceCalAir(uint8_t code, const cal::AirCalOutput& a) {
    logfmt::SurfaceRecord r{};
    r.id = logfmt::EVT_CAL_AIR;
    // The code, not a boolean: "it failed" is not a diagnosis, and the diver does
    // something different for warm-up, for a dive that started under it and for
    // cells that never settled. Same numbers as `CALAIR,` and `E,*,7,`.
    r.value = code;
    r.samples = a.samples;
    int16_t spread = 0, raw[3] = {0, 0, 0};
    bool nums = logfmt::countsFromFloat(a.spreadWorst, spread);
    for (int i = 0; i < 3; i++)
        nums = logfmt::countsFromFloat(a.rawAvg[i], raw[i]) && nums;
    if (nums) {
        // narrow, not a cast: the column is uint16 and countsFromFloat hands back
        // an int16, so a negative spread — which the sampler cannot produce, a
        // worst-spread is a magnitude — would wrap into a huge one and look like a
        // dead cell rather than an absence.
        r.spread = numfmt::narrow<uint16_t>(spread);
        for (int i = 0; i < 3; i++) r.raw[i] = raw[i];
    }
    // The seconds left in the warm-up gate are deliberately NOT recorded: they
    // count down, so a reader months later cannot act on them. The record says a
    // calibration was refused for warm-up at this instant, which is the fact that
    // stays true. `GET CALAIR` still carries the countdown for whoever asks now.
    // CONTROL-TASK CALLER (H2 + owner ruling 2026-12-06): post, never write. A
    // 24 B copy into the verdict queue; the store, the log mutex and the LittleFS
    // commit live on HudTask (`surfgate.h`), because this append metered
    // 305-530 ms of compaction + 165-180 ms of record write on a full ring — a
    // quarter of this task's 1500 ms stall budget for one verdict (§1 P25).
    surfaceQueueRecord(r);
}

static void surfaceCalO2(uint8_t code, const float raw[3]) {
    logfmt::SurfaceRecord r{};
    r.id = logfmt::EVT_CAL_O2;
    // The code, not a boolean, for the same reason as id 7: warm-up-style
    // refusals, a dive that started under the run, a ceiling breach and a
    // timeout each call for a different reaction from whoever reads this back.
    r.value = code;
    int16_t ir[3] = {0, 0, 0};
    bool nums = true;
    for (int i = 0; i < 3; i++)
        nums = logfmt::countsFromFloat(raw[i], ir[i]) && nums;
    if (nums)
        for (int i = 0; i < 3; i++) r.raw[i] = ir[i];
    surfaceQueueRecord(r);   // post only — see surfaceQueueRecord; the console line
                             // for id 8 rides the drain, seq stamped by the store
}

static void surfacePredive(bool passed, uint16_t failedStep) {
    logfmt::SurfaceRecord r{};
    r.id = passed ? logfmt::EVT_PREPASS : logfmt::EVT_PREFAIL;
    // Which step, for a failure: 0 warm-up, 1 air, 2 solenoid (the fire check),
    // 3 depth, 4 battery, 5 inject (the rise check) — the addresses the `PRE,`
    // line prints its fields in, so a diver reading the CSV and a handset reading
    // PRE, are counting the same list. These numbers are ADDRESSES, not the order
    // the steps run in: the schedule is predive::kOrder, and reordering it must
    // never re-label a dive record that is already on flash.
    r.value = passed ? 0u : failedStep;
    surfaceQueueRecord(r);   // post only — CONTROL-TASK CALLER, see surfaceQueueRecord
}

// ---------------------------------------------------------------------------
// Dive continuity (H1): the dive-start verdict, and the snapshots that make the
// next dive's ceiling real.
//
// Two sentences per dive start — one to the console, one to flash — and both say
// what the machine did to the diver's deco picture. The SENTENCES live in
// logfmt (continuity.h), because main.cpp is not compiled for the native env:
// wording written in a file no test can read is wording nobody checks. What is
// here is only which sentence to say, and where.
//
// Why the loss case is a durable record and not just a line: a dive that starts
// from clean tissues because the carried record was lost is a dive whose ceiling
// was wrong from the first minute, and the dive file — if one is ever written —
// will not say so. It may never be written at all (a power cut on the ascent),
// which is exactly the situation the record is about: surface records live
// outside the dive FIFO for that reason (divelog.h).
// ---------------------------------------------------------------------------
static void continuityAnnounceStart() {
    // What THIS dive start consumed, read off the chain's own memory of applying
    // it — not off the store mirror, which a later snapshot may have moved on
    // from (that would print a verdict about a record the dive never used).
    const ctrl::Loop::DiveSeed s = g_loop->lastSeed();
    char line[320];
    logfmt::SurfaceRecord v{};
    if (s.applied) {
        logfmt::ContinuityRecord r{};
        r.seq = s.recordSeq;
        r.epoch = s.recordEpoch;
        r.kind = s.kind;
        const logfmt::SurfaceInterval iv{s.creditS, s.creditS > 0u, s.creditWhy};
        logfmt::continuitySeedText(line, sizeof(line), &r, comms::clockEpoch(), iv);
        v.id = logfmt::EVT_CONT_RESTORED;
        // The interval credited, saturated: a reader comparing this row with the
        // dive's own T, rows wants the number that produced the ceiling, and a
        // three-month surface interval is not worth widening the record for.
        v.value = s.creditS > 65535u ? 65535u : static_cast<uint16_t>(s.creditS);
    } else {
        // The REASON is composed here, from the store's state, and deliberately
        // not by the chain (loop.h): "the store will not read", "a record is
        // there and does not decode" and "there is no record" are facts about the
        // STORE, and ctrl::Loop has no business claiming any of them.
        const comms::ContinuityState cs = comms::continuityState();
        uint8_t why = logfmt::CONT_LOSS_ABSENT;
        if (!cs.readable) why = logfmt::CONT_LOSS_STORE;
        else if (cs.corrupt) why = logfmt::CONT_LOSS_BAD;
        else if (cs.mirrorValid) why = logfmt::CONT_LOSS_SEED;
        logfmt::continuityLossText(line, sizeof(line), why);
        v.id = logfmt::EVT_CONT_LOST;
        v.value = why;
    }
    Serial.printf("continuity: %s\n", line);
    // CONTROL-TASK CALLER: the same queue as the CAL AIR and pre-dive verdicts
    // (post only; HB `surfskip=` counts anything the queue could not hold) — and
    // unlike those, this one can be the only trace that a diver was owed a
    // ceiling and was handed zero, which is why the dive closer drains the queue
    // before it writes the dive's totals (session_wiring.cpp, hookCloseDive).
    surfaceQueueRecord(v);
}

/// ControlTask: take the engine's numbers and POST them. That is the whole cost
/// — a struct copy (contgate.h): no store call, no log mutex, no flash, ever, on
/// the task carrying the 1500 ms stall budget. HudTask commits what is posted.
static void continuityPublishSnapshot(uint8_t kind, const char* edge) {
    logfmt::ContinuityRecord r{};
    if (!logfmt::fromTissueState(g_loop->deco().tissueState(), kind, r)) {
        // The engine produced a number this record cannot hold. Writing a clamped
        // one would be the worse answer: the next dive would be planned against a
        // loading this engine never had. So: no record, and the console says so at
        // the moment it happens.
        Serial.printf("continuity: ** no snapshot at %s - the engine's own numbers "
                      "will not fit the record\n", edge);
        return;
    }
    // The SNAPSHOT instant, not the write instant: the write is deferred to
    // HudTask, and a record stamped with the later time would make 60-second-old
    // tissues look fresher than they are — which is a surface interval credited
    // that the diver did not spend out of the water.
    r.epoch = comms::clockEpoch();
    if (r.epoch == 0u) r.flags |= logfmt::CONT_FLAG_CLOCK_UNSET;
    else if (comms::clockSource() == wallclock::CARRIED)
        r.flags |= logfmt::CONT_FLAG_CLOCK_CARRIED;
    comms::continuityPublish(r);
}

// ---------------------------------------------------------------------------
// ControlTask — core 1, priority below the sensor task (which must never be
// starved) and above the HUD. Copies the latest driver samples, runs exactly
// one ctrl::Loop cycle, writes the solenoid pin. Nothing here may block: every
// input is a snapshot the SensorTask keeps fresh.
//
// The cycle is also the heartbeat the supervisor watches: a controller that
// stops deciding is a controller that stops injecting, and the dive needs to
// know about it within 1.5 s, not 3.
//
// Two H2 layers live here (review: "unbounded schedule() math + portMAX_DELAY
// log waits + the max-on fuse evaluated only inside cycle(), all inside
// ControlTask against its 1500 ms stall budget"):
//   * the solenoid fuse is evaluated AT THE PIN, not inside cycle();
//   * every store write ControlTask makes is bounded and deferrable
//     (session.h's diveLogPostGrid / surfaceLogAppendBounded), and the worst
//     cycle since the last HB beat is published as HB `worst=` so the bench
//     GRADES the margin against the stall budget instead of assuming it.
// ---------------------------------------------------------------------------

// ---- solenoid output fuse at the pin write (H2) ----------------------------
// The injector's maxOnMs fuse lives inside ctrl::Loop::cycle(): it can only
// fire on a cycle that RETURNS. A control iteration that stalls after driving
// the pin HIGH — flash, mutex, anything — abandoned the valve open until the
// supervisor rebooted the board. The fuse must not depend on the thing it is
// a fuse FOR, so the evaluation happens where the pin is DRIVEN and wherever
// a beat exists at all (util/pinfuse.h carries the host-tested policy):
//   1. the WRITE SITE: every pin write goes through g_solFuse.drive(), which
//      refuses to re-assert HIGH once the fuse has tripped. No logic path,
//      stalled or not, gets a second HIGH past a trip through the back door.
//   2. the task-side guard at the top of each control iteration: if the pin
//      has been HIGH past max-on and this iteration is only now back, the cut
//      lands BEFORE cycle() can ask for more oxygen on top of an abandoned
//      HIGH. Covers the transient stall.
//   3. the SUPERVISOR, for the permanent one — see supervisorTask.
//
// What was evaluated and rejected: a true timer-deadline fuse armed AT the
// write. esp_timer supports ISR dispatch (ESP_TIMER_ISR), but the Arduino
// precompiled SDK for this board ships with
// CONFIG_ESP_TIMER_SUPPORTS_ISR_DISPATCH_METHOD off — the enum and the code
// path do not exist in the framework we build against, and a task-dispatched
// esp_timer is just another task the stall can starve. A hardware alarm
// (hardwareTimer/OneShot) is the Arduino-visible route to a real ISR fuse;
// it is the open upgrade path for this residual, recorded here rather than
// smuggled in unbenchmarked.
//
// Honest residual window, stated as a number: with the supervisor checking
// the fuse every SUPERVISOR_PERIOD_MS, a HIGH write abandoned by a wedged
// ControlTask is force-cut within roughly
//     maxOnMs (the fuse threshold) + SUPERVISOR_PERIOD_MS (check cadence)
//     + one sensor-loop beat of skew            ~= 900 + 500 + ~10  ms
// and the reboot backstop that also clears the latch lands within
//     TASK_STALL_CONTROL_MS + SUPERVISOR_PERIOD_MS  ~= 1500 + 500 ms.
// Both are GRADED on the bench now (HB worst=, and the supervisor's own
// margin), so the next acceptance run reports the real numbers instead of
// this paragraph.
outfuse::SolFuse g_solFuse;

// Cell-polarisation verdict for CAL AIR, latched by ControlTask every cycle
// (util/warmup.h says why a latch and not a clock subtraction).
util::WarmupGate g_warmupGate;

// Settings clamps owed an `E,19` row. The command task ORs the applier's mask
// in (handset and web both SET); ControlTask exchanges it out inside its
// staged event batch — the ring's SPSC contract (EventRing::push) says only
// this task produces, and the OR is what survives two SETs landing inside one
// control cycle. Boot clamps (NVS holds an inverted pair) feed the same latch
// in setup(), so the diver's handset sees them on connect instead of finding
// them only in a boot log nobody scrolls back through.
std::atomic<uint16_t> g_clampPending{0};

// Defined below with the boot paths, called from ControlTask's `CAL AIR CLEAR`
// branch (§1 P19): the discard returns the cell map to exactly the factory map a
// board with no point on flash has, and reusing the boot's own seeder is the
// point — two seeders would be two opinions about what "uncalibrated" means.
static void seedCellCal();

static void controlTask(void*) {
    // §1 P21's probe: the anchor is taken at the TRUE top of this task, before
    // anything the task itself runs, so every `used` number the frame trace
    // prints is measured from the shallowest frame this task will ever have.
    BOOTSTACK_BEGIN();
    BOOTSTACK_DEEP_ENTRY("boot:entry-0");   // the entry overhead, metered before any work
#ifdef TEST_TWDT_PANIC
    // Bench-only (env:esp32_twdtmeasure): NOT subscribed, so the control task's
    // feed cannot re-arm the single hardware timer for the stalled sensor task.
#else
    esp_task_wdt_add(NULL);
#endif
    // And the cost of the watchdog registration, which is the first thing this
    // task calls into the vendor for. 2026-12-10: the first watermark read of a
    // fresh control task already reported ~2 KB of its 6144 B used, and the leg
    // that measured it could not say whether that was the task-entry chain or
    // this call. Two sites, one number each, settle it.
    BOOTSTACK_DEEP_ENTRY("boot:wdt-add");
    pinMode(PIN_SOLENOID, OUTPUT);  // owned from here on; SAFE mode never gets here
    digitalWrite(PIN_SOLENOID, LOW);
    g_controlRunning = true;
    // §1 P21 probe: the first sample of this task's own watermark, taken before
    // any of its work. Every later drop is a path that ran AFTER this point.
    BOOTSTACK_ACT("boot:entry");
    CYCLEPROBE_ACT("boot:entry");
    CYCLEPROBE_BEGIN();

    int64_t cycleStartUs = (int64_t)esp_timer_get_time();
    uint32_t next = millis() + CONTROL_TASK_PERIOD_MS;
    // ONE generation of the applied rules per cycle. This iteration's solenoid
    // fuse, air-calibration window, dive-file row and totals all read
    // `g_controlRules`, so the numbers a cycle writes describe the rules that
    // cycle ran under — and those are the same numbers settings_apply.cpp
    // ordered the pair on. Read off the shared global, the fuse could see this
    // cycle's max-on while the row beside it reported the previous cycle's duty
    // (control/configbox.h).
    //
    // cycle() applies a queued SET in its step 0, on this thread, so a SET that
    // lands between the read below and that step reaches the chain this tick and
    // this iteration's record one tick later: the bound is the 100 ms command
    // latency loop.h already states, not something new. Which way that bound
    // cuts matters, and it cuts both ways depending on the SET, so it is worth
    // naming. A max-on TIGHTENED by a SET can be judged by this iteration's
    // entry fuse against the looser old value — one extra tick of HIGH, because
    // the entry fuse is the backstop for a ControlTask that is not reaching
    // cycle() at all; the fuse inside cycle() runs on the chain's own copy and
    // cuts under the new number the same tick. A max-on LOOSENED is judged
    // against the older, stricter value, which cannot miss anything. Either
    // way the entry fuse is judging the pin this iteration inherited from the
    // previous one, which is the interval it exists to police.
    if (!ctrl::configRead(g_controlRules)) {
        // setup() publishes the boot config before it creates this task, so
        // this branch is unreachable by construction. It stays because the
        // alternative is worse than unreachable: a value-initialised config is
        // `presentMask = 0` and `maxDutyPct = 0` — a chain that injects nothing
        // on a real dive, and says nothing is fitted. Seed the shipping walls.
        g_controlRules.presentMask = CELLS_PRESENT_MASK;
        g_controlRules.inj.maxDutyPct = INJ_MAX_DUTY_PCT;
        g_controlRules.inj.maxOnMs = INJ_MAX_ON_MS;
        g_controlRules.deco.waterDensity = WATER_DENSITY_KGL;
    }
    for (;;) {
        stackwatch::sample(stackwatch::SLOT_CONTROL);
        // Bench probe only (docs/REVIEW.md §1 P21, env:esp32_bootstack): the
        // cycle ladder + activity tags that attribute the control task's stack
        // floor. Nothing here exists in a shipping build. The sample goes
        // BEFORE the tag is reset, on purpose: a deep branch shows its extra
        // depth only on the NEXT iteration's watermark, so sampling first and
        // still holding the previous iteration's tag means the printed tag is
        // the last branch that iteration ended on — the drop reads as
        // "somewhere after <tag N-1> and before this sample", a bracket around
        // the named branch. Sampling after the reset would blame `cycle:top`
        // for everything, which the 2026-12-04 first run proved.
        BOOTSTACK_BEAT();
        BOOTSTACK_ACT("cycle:top");
        CYCLEPROBE_ACT("cycle:top");
        const uint32_t now = millis();
        // Latch the warm-up verdict every cycle, while `now` is small and
        // monotone; the CAL AIR path below then never compares boot epochs.
        g_warmupGate.update(PREDIVE_WARMUP_MS, now);
        uint32_t cfgGen = 0;
        CYCLEPROBE_ACT("cycle:config-read");   // an NVS read every cycle: a P22 suspect
        if (ctrl::configRead(g_controlRules, &cfgGen))
            g_chainCfgGen = cfgGen;   // newest generation; keeps the last on a miss

        // Worst-cycle tracking (HB `worst=`): the span from one iteration's
        // start to the next is precisely what the supervisor would measure as
        // a stall, so this number and the stall budget are the same quantity.
        {
            const int64_t nowUs = (int64_t)esp_timer_get_time();
            const uint32_t spanMs = (uint32_t)((nowUs - cycleStartUs) / 1000);
            if (spanMs > g_worstCycleMs) g_worstCycleMs = spanMs;
            cycleStartUs = nowUs;
            // The §1 P22 probe's iteration boundary, INSIDE the block that
            // computes HB's `worst=`: the probe's span is the same start-to-start
            // quantity the beat publishes, so an attribution line and the beat
            // quote one measurement, not two models of it.
            CYCLEPROBE_ITERATION();
        }

        if ((int32_t)(now - next) < 0) {  // not due yet
            // Named, or every idle second between control periods would be
            // blamed on whatever region ended the last iteration: §1 P22's
            // attributed/unattributed split depends on this bracket existing.
            CYCLEPROBE_ACT("cycle:idle-wait");
            vTaskDelay(pdMS_TO_TICKS(2));
            continue;
        }
        next += CONTROL_TASK_PERIOD_MS;
        if ((int32_t)(next - now) < 0) next = now + CONTROL_TASK_PERIOD_MS;  // fell behind: skip a beat, never pile up

        // H2 fuse, task-side half: if the pin has been HIGH past max-on and
        // this iteration is only now back (a transient stall — the ISR half
        // covers the permanent one), cut BEFORE cycle() gets a chance to ask
        // for more oxygen on top of an abandoned HIGH.
        if (g_solFuse.shouldCut(now, g_controlRules.inj.maxOnMs)) {
            g_solFuse.cut(now);
            digitalWrite(PIN_SOLENOID, LOW);
            Serial.println("!! SOLFUSE: pin HIGH past max-on at iteration entry — cut "
                           "before cycle(); output latched until the next dive edge");
        }

        CYCLEPROBE_ACT("cycle:fuse-check+sensorcopy");  // the fused-pin look, the
        // cell/depth/vbat copies and the rail sample: one bracket, all reads
        ctrl::SensorData sd;
        for (int i = 0; i < 3; i++) {
            sd.cells[i] = g_cellCal[i].apply(static_cast<float>(g_ads.raw(i)));
            // The conversion's own timestamp, so the control layer can tell a new
            // sample from the same sample repeated (voting's rate gates divide by
            // the sample interval, not by this 100 ms cycle).
            sd.cellSampleMs[i] = g_ads.lastSampleMs(i);
        }
        // The last depth the bus actually measured, believed or not — and
        // NOT 0.0f standing in for "unknown". 0 m is a reading (the surface):
        // it wins the depth filter's median, the setpoint engine walks to the
        // 0.40 bar surface rung, and the handset reads 0.0 m while the diver is
        // at depth. g_depthM is only ever written from a sane conversion in
        // SensorTask, and the staleness watchdog clears the flag rather than
        // the number, so this already IS the last good sample; pressureValid is
        // what tells the chain to hold instead of believe. See loop.h
        // SensorData.depthM and depthfilter.h.
        sd.depthM = g_depthM;
        sd.pressureValid = g_depthValid;
        sd.cellsFresh = !g_ads.anyStale(now);
        sd.vbat = g_battery.volts();
        // Carried unconditionally: with VBAT_CELLS == 1 it is a constant 0 the
        // pre-dive step ignores, and the one place the two pack numbers travel
        // together is worth more than an #if at the use site.
        sd.vbatMid = g_vbatMidV;
        // ---- the coil rail (docs/REVIEW.md 1 P9) --------------------------
        // Sampled HERE, not in SensorTask's 1 Hz burst, because the verdict is a
        // fire witness and only this task knows when the valve is being driven.
        // A window left open from the previous cycle's write is sampled FIRST:
        // the pin has then been high for a whole control period, so the first read
        // of a window is never measuring the relay's own pull time. With no window
        // open, the pin still gets its 1 Hz look: that is the diagnostic `vrail=`
        // (an idle node at 0 V is CORRECT here — the boost is fed through the
        // injection relay) and the stuck-relay check.
#if VRAIL_SENSE
        if (g_rail.fireWindowOpen()) {
            g_rail.fireSample(analogReadMilliVolts(PIN_VRAIL_SENSE));
#ifdef CYCLEPROBE
            // The drive-window reads, metered on the probe image too: without
            // them the decay leg cannot line up the last sample DURING a fire
            // with the first sweep after it.
            Serial.printf("cp fire_sample: node=%d mV t=%u ms state=%d\n",
                          analogReadMilliVolts(PIN_VRAIL_SENSE), (unsigned)now,
                          g_rail.state());
#endif
        } else {
            static uint32_t s_railSweepMs = 0;
            static uint32_t s_railMeterMs = 0;   // probe print cadence only
            if (now - s_railSweepMs >= 1000) {
                // The shipping diagnostic look, unchanged on both images: one
                // undriven sample per second feeds the stuck check. (P24's
                // decay question was first metered at a 200 ms sweep on the
                // probe image; that changed the check's clock, so the sweep
                // rate was reverted and the NODE — not the check — is what the
                // probe now prints more often. BENCH.md 2026-12-05.)
                s_railSweepMs = now;
                g_rail.noteUndriven(analogReadMilliVolts(PIN_VRAIL_SENSE));
            }
#ifdef CYCLEPROBE
            if (now - s_railMeterMs >= 200) {
                s_railMeterMs = now;
                // The decay leg's meter, probe image only (P24): the node's
                // own millivolts at 5 Hz plus the latch counter approaching
                // its threshold. Printed, never fed to noteUndriven — the
                // state machine keeps the shipping 1 s clock on this build
                // too, so probe verdicts stay comparable to release ones.
                Serial.printf("cp rail_sweep: node=%d mV t=%u ms stuck=%u state=%d\n",
                              analogReadMilliVolts(PIN_VRAIL_SENSE), (unsigned)now,
                              (unsigned)g_rail.stuckRuns(),
                              g_rail.state());
            }
#endif
        }
#endif

        // The coil rail and its verdict, both computed above on this thread.
        // `railUntrusted` is the ALARM's question (has this rail been witnessed
        // wrong); `railState` is the code the pre-dive step, HB and the console
        // use. They differ on purpose: an input this build has not read yet is not
        // evidence to alarm a diver about, and it is certainly not evidence the
        // coil has voltage. See sensors/rail.h. The diagnostic volts stay inside
        // g_rail: the console `rail:` sentence prints them, nothing else consumes
        // them, and a field that judges nothing is how `vrail=0.00` became P9.
        // VRAIL_SENSE gates the ALARM, not just the sampling: on a build with no
        // divider the input was never read, and answering "never read" with an
        // alarm is a phantom BIT_BATTERY on every dive for an input this board
        // never had. The not-sensed build says so at boot and in HB instead.
        sd.railUntrusted = VRAIL_SENSE && g_rail.faulted();
        sd.railState = VRAIL_SENSE ? static_cast<uint8_t>(g_rail.state())
                                   : static_cast<uint8_t>(Rail::kNotSensed);
        // The window counters, for the pre-dive FIRE step: it compares the pulses
        // it commanded against the drive windows the rail judged over the same
        // run, so it needs the counts and not just the verdict byte. Published
        // HERE, after this cycle's sampling and before Loop is called: a counter
        // that moved in the previous cycle's fireEnd() is visible on this beat,
        // which is exactly the one-cycle lag driveFireTest waits out.
        sd.railFires = VRAIL_SENSE ? g_rail.fires() : 0;
        sd.railMisses = VRAIL_SENSE ? g_rail.fireMisses() : 0;
        sd.railBlind = VRAIL_SENSE ? g_rail.blind() : 0;

        BOOTSTACK_ACT("cycle:loop");

        CYCLEPROBE_ACT("cycle:loop");
        const ctrl::State st = g_loop->cycle(sd, now);
        BOOTSTACK_ACT("cycle:fuse+pin");
        CYCLEPROBE_ACT("cycle:fuse+pin");

        // The pin write goes through the fuse: after a trip, the desired
        // level from ANY logic path is refused and LOW is driven — a stalled
        // or buggy cycle cannot re-assert HIGH through the back door.
        const bool driveHigh = g_solFuse.drive(now, st.solenoid);
        digitalWrite(PIN_SOLENOID, driveHigh ? HIGH : LOW);

        // The fire witness brackets the level the pin ACTUALLY got — the fused
        // level, not what some logic path wanted — so a stuck-valve fuse trip
        // stops the witness rather than making it cry: that fault has its own
        // marker (BIT_STUCK_OPEN). Judged when the window closes, one cycle after
        // the last sample of it, and announced on the state edge it produces.
#if VRAIL_SENSE
        if (driveHigh) {
            if (!g_rail.fireWindowOpen()) g_rail.fireBegin();
        } else if (g_rail.fireWindowOpen()) {
            g_rail.fireEnd();
        }

        static int lastRailState = -1;
        const int railState = g_rail.state();
        if (railState != lastRailState) {
            lastRailState = railState;
            // Integers only: this is a fixed-stack task and the fire verdict is
            // stated in pin millivolts anyway (tools/float_audit.py gates the rule).
            if (railState == Rail::kNotSensed) {
                Serial.println("rail: sensed build, but GPIO39 has produced no reading yet: "
                               "nothing here can vouch for the 12 V the valve runs on");
            } else if (railState == Rail::kFireMiss) {
                Serial.printf("rail: FIRE WITHOUT RAIL. The gate was high and the node never "
                              "reached %u mV (worst window peaked at %u mV; %u of %u windows "
                              "failed). Check the boost, the relay contact and the lead to the "
                              "coil - and note this says the node was not fed, not that no "
                              "current flowed.\n",
                              (unsigned)VRAIL_FIRE_MIN_MV,
                              (unsigned)g_rail.lastFireMaxMv(),
                              (unsigned)g_rail.fireMisses(), (unsigned)g_rail.fires());
            } else if (railState == Rail::kOverVolt) {
                Serial.printf("rail: a drive window peaked above %u mV, which is past this "
                              "coil's rating: check the divider at GPIO39, not the boost.\n",
                              (unsigned)VRAIL_OVERVOLT_MAX_MV);
            } else if (railState == Rail::kStuckHigh) {
                Serial.printf("rail: the node has sat above %u mV with NOTHING commanded for "
                              "%d samples: the output stage is not failing closed.\n",
                              (unsigned)VRAIL_FIRE_MIN_MV, VRAIL_STUCK_SAMPLES);
            } else {
                Serial.printf("rail: sense path alive. %u commanded drive window(s) "
                              "witnessed, none failed (last peaked %u mV; the pull-in line "
                              "is %u mV).\n",
                              (unsigned)g_rail.fires(),
                              (unsigned)g_rail.lastFireMaxMv(),
                              (unsigned)VRAIL_FIRE_MIN_MV);
            }
        }
#endif

        // CAL AIR: sample the raw cells at air, commit the air point.
        // Refused before warmup: an un-polarised cell's "average" is fiction.
        // The `OK CAL AIR` the diver got from the router meant "requested", so
        // every outcome below is published: `GET CALAIR` reads the current
        // state, and a terminal verdict also lands on the wire as E,*,7,<code>.
        // Same t base as the other E, rows (seconds since dive start, or since
        // boot at the surface — see the spec's E, section).
        // The cycle's events are STAGED, not published. ControlTask produces
        // them here and the handset task drains them on the other core; the row
        // an edge drags into the dive file must carry the deco picture this
        // cycle publishes for that edge, so the ring only becomes readable after
        // publishView below. Left unstaged, push() made the edge visible a
        // schedule() call before the plan was recomputed for it, and a drain
        // landing in that window filed "the machine decided X" beside the plan of
        // the last 30 s grid — the freshness rule stated, broken by the order of
        // two statements next to each other. Nothing between here and the commit
        // exits the iteration early (the only `continue` in this loop is above
        // the beginTx), so a staged batch never outlives the cycle that staged it.
        g_bridgeEvents.beginTx();
        // Region default for the tail of the iteration: publish/plan/log work.
        // Branch tags below override it only where the branch actually runs, so
        // an idle branch never steals the attribution.
        BOOTSTACK_ACT("cycle:publish+log");
        CYCLEPROBE_ACT("cycle:publish+log");

        const uint32_t calTSec = (now - g_bridgeTel.diveStartMs) / 1000u;
        // The point this boot loaded from flash, now on the wire (§1 P19 item 3).
        // Until today `GET CALAIR` answered code 0 after such a boot — literally
        // true ("no CAL AIR since this power-up") and misleading: the votes were
        // already running off a real point, and `CALO2,4` read as "no air point"
        // to a board that had one. Code 10 carries the record's raw counts, the
        // same numbers the boot line printed, so the two can be checked against
        // each other. No `E,` row: nothing happened, a record was read.
        static bool storedPublished = false;
        if (!storedPublished && g_calAirStoredPending) {
            g_calAirStoredPending = false;
            storedPublished = true;
            bridge::publishCalAirStored(g_calAirStatus, g_calAirStoredPoint, now);
        }
        // `CAL AIR CLEAR` (§1 P19, 2026-12-04): throw the air point away — the
        // flash record AND the RAM overlay. Both, together, because the overlay
        // is what pre-dive step 2 believes and what the cell votes apply, and the
        // record is what the next boot believes: clearing one and not the other
        // produces a board that says "no calibration" now and comes back
        // calibrated after a power cycle, which is the exact dishonesty P19 was
        // opened about. Erased here, on the control core, because g_cellCal is
        // this task's to write and the command task only ever reads the published
        // view. The dive lock is the router's (`ERR cal locked in dive`): a
        // discard mid-dive would drop the cells to the factory slope while the
        // deco engine is reading ppO2 off them.
        if (g_calAirClearRequest) {
            BOOTSTACK_ACT("aircal:clear-flash");  // a flash erase: P21's staircase
            CYCLEPROBE_ACT("aircal:clear-flash");
            g_calAirClearRequest = false;         // blames this region if it is deep
            // Name what is being thrown away, BEFORE it is gone: the boot prints
            // the raws it loaded, and a bench log that shows the SAME numbers
            // leaving is the difference between "the point was discarded" and
            // "something was discarded". Integers through numfmt, as everywhere
            // in this task (tools/float_audit.py).
            const float goneRaw[3] = {g_cellCal[0].rawAir, g_cellCal[1].rawAir,
                                      g_cellCal[2].rawAir};
            const bool hadPoint = g_cellCal[0].hasAir || g_cellCal[1].hasAir
                               || g_cellCal[2].hasAir;
            const comms::calstore::Clear got = comms::calstore::clearAirPoint();
            if (got == comms::calstore::Clear::FAILED) {
                // The one answer that must never be mistaken: the record is
                // still on flash, so the calibration is STILL ACTIVE. The RAM
                // point is left alone — it is what this board will dive on — and
                // the failure goes on the wire, not just the console, because the
                // transport already answered `OK CAL AIR CLEAR` for the request.
                Serial.println("cal air: DISCARD FAILED - the record is still on flash: "
                               "the calibration is STILL ACTIVE (retry, or reflash to clear it)");
                bridge::publishCalAirRefused(g_calAirStatus, bridge::CALAIR_CLEARFAILED,
                                             0u, now, calTSec, g_bridgeEvents);
                cal::AirCalOutput kept;
                surfaceCalAir(g_calAirStatus.code, kept);
            } else {
                // An in-flight sampling window would commit a point seconds after
                // this and resurrect exactly what the diver asked to discard, so
                // the discard wins the race and the window is cancelled out loud.
                if (g_airCal.running()) {
                    g_airCal.abort();
                    Serial.println("cal air: sampling window CANCELLED by the discard "
                                   "(it would have committed a new point after the clear)");
                }
                // An armed CAL O2 span is solved FROM the air point; with the
                // point gone the arm's reference exists nowhere, so the arm goes
                // too.
                g_o2Seq.rejectArm();
                // Back to exactly the map a board with no point on flash has — the
                // same seedCellCal() the boot runs, not a second opinion of it.
                // That drops any O2 span solved this power-up: a slope derived
                // from an air raw that has been erased is a number whose meaning
                // nobody can state, and PLAN.md already refuses to split the
                // air/O2 pair across a reboot — or across a discard.
                seedCellCal();
                char d0[16], d1[16], d2[16];
                if (got == comms::calstore::Clear::REMOVED) {
                    Serial.printf("cal air: stored point DISCARDED: flash record erased, "
                                  "read-back-verified  — factory slope until CAL AIR  "
                                  "raw cell0=%s cell1=%s cell2=%s  cells %03o%s\n",
                                  numfmt::fixed(d0, sizeof(d0), goneRaw[0], 0),
                                  numfmt::fixed(d1, sizeof(d1), goneRaw[1], 0),
                                  numfmt::fixed(d2, sizeof(d2), goneRaw[2], 0),
                                  (unsigned)g_controlRules.presentMask,
                                  hadPoint ? "  (RAM overlay reset with it)"
                                           : "  (nothing in RAM to reset either)");
                } else {
                    // Nothing was erased, so NOTHING is named as discarded numbers:
                    // the raws this task holds after the reseed are the floor seed's,
                    // and printing them beside a 'discarded' verb would show a diver
                    // counts that were never thrown away.
                    Serial.printf("cal air: no point was on flash to discard  — factory "
                                  "slope until CAL AIR  (no stored raws to name) "
                                  "cells %03o%s\n",
                                  (unsigned)g_controlRules.presentMask,
                                  hadPoint ? "  (RAM overlay reset anyway)"
                                           : "  (nothing in RAM to reset either)");
                }
                bridge::publishCalAirCleared(g_calAirStatus, now, calTSec, g_bridgeEvents);
                cal::AirCalOutput none;
                surfaceCalAir(g_calAirStatus.code, none);
            }
        }
        if (g_calAirRequest) {
            BOOTSTACK_ACT("aircal:gate");
            CYCLEPROBE_ACT("aircal:gate");
            g_calAirRequest = false;
            // The warm-up verdict is a LATCH, not a clock subtraction. The
            // original form (`now < PREDIVE_WARMUP_MS`) went true again for
            // the first warm-up budget after the 32-bit millis() wrap — 49.7
            // days of uptime, which a soak or a bench board nobody power-cycles
            // reaches — and refused a diver's air calibration with "cells
            // still warming up" on a machine two months past warm-up. Batch A
            // "fixed" this with a signed difference, which extraction and a
            // test showed was ALSO wrong: `int32_t(warmupMs - now)` wraps
            // positive once `now` passes ~24.9 days, so the signed form
            // refused even earlier than the original did, and still refused
            // after the wrap. util::WarmupGate latches the verdict in the
            // cycle above, where the clock cannot lie; test/test_warmup pins
            // all of it and fails this file if it ever compares boot epochs
            // again.
            if (!g_warmupGate.elapsed()) {
                const uint32_t left =
                    g_warmupGate.remainingSeconds(PREDIVE_WARMUP_MS, now);
                BOOTSTACK_DEEP("aircal:gate-print");   // §1 P21's residual: the frame
                Serial.printf("cal air: REFUSED - cells still warming up (%u s left)\n",
                              (unsigned)left);
                bridge::publishCalAirRefused(g_calAirStatus, bridge::CALAIR_WARMUP,
                                             left, now, calTSec, g_bridgeEvents);
                // And the durable row: this is the fact that used to exist only
                // as the console line above, which nobody keeps.
                cal::AirCalOutput none;
                surfaceCalAir(g_calAirStatus.code, none);
            } else {
                g_airCal.start(now);
                Serial.println("cal air: sampling (1 Hz x 12, trend-band-limited)");
                cal::AirCalOutput started;   // running, no samples yet
                started.running = true;
                bridge::publishCalAir(g_calAirStatus, started, now, calTSec, g_bridgeEvents);
            }
        }
        if (g_airCal.running()) {
            BOOTSTACK_ACT("aircal:sample+flash");
            CYCLEPROBE_ACT("aircal:sample+flash");
            cal::AirCalInput ai;
            ai.diving = st.diveActive;
            ai.injecting = st.solenoid;
            ai.fresh = sd.cellsFresh;
            ai.presentMask = g_controlRules.presentMask;
            for (int i = 0; i < 3; i++)
                ai.cellsRaw[i] = static_cast<float>(g_ads.raw(i));
            ai.nowMs = now;
            const cal::AirCalOutput a = g_airCal.update(ai);
            bridge::publishCalAir(g_calAirStatus, a, now, calTSec, g_bridgeEvents);
            // Terminal verdict -> the surface log too. `g_calAirStatus.code` is
            // read back rather than re-derived here: the mapping from a failure
            // reason to a published code lives in one place, so the console line,
            // the `E,` row, the `CALAIR,` answer and the flash record cannot each
            // have their own opinion of what happened.
            if (a.done || a.failed) surfaceCalAir(g_calAirStatus.code, a);
            if (a.done) {
                for (int i = 0; i < 3; i++)
                    if (g_controlRules.presentMask & (1u << i)) {
                        g_cellCal[i].rawAir = a.rawAvg[i];
                        g_cellCal[i].airBar = CAL_AIR_REF_BAR;
                        g_cellCal[i].hasAir = true;  // slope stays nominal until CAL O2
                    }
                char r0[16], r1[16], r2[16], ws[16];
                Serial.printf("cal air: OK  raw cell0=%s cell1=%s cell2=%s"
                              "  worst spread %s  (%u samples)\n",
                              numfmt::fixed(r0, sizeof(r0), a.rawAvg[0], 0),
                              numfmt::fixed(r1, sizeof(r1), a.rawAvg[1], 0),
                              numfmt::fixed(r2, sizeof(r2), a.rawAvg[2], 0),
                              numfmt::fixed(ws, sizeof(ws), a.spreadWorst, 0),
                              (unsigned)a.samples);
                // The point goes to flash, and the console says whether it got
                // there (saveAirPoint reads the record back through the same
                // reader a boot uses). A CAL AIR that committed to RAM and
                // silently lost the save would look like success now and turn
                // into an unexplained "run CAL AIR" at the next power-up — so the
                // save is part of the witness, not a background nicety.
                cal::AirPoint pt;
                pt.mask = g_controlRules.presentMask;
                pt.airBar = CAL_AIR_REF_BAR;
                for (int i = 0; i < 3; i++) pt.raw[i] = a.rawAvg[i];
                BOOTSTACK_ACT("aircal:save-flash");
                CYCLEPROBE_ACT("aircal:save-flash");
                BOOTSTACK_DEEP("aircal:save-call");    // §1 P21's residual: the frame
                if (comms::calstore::saveAirPoint(pt))
                    Serial.println("cal air: saved to flash — the next boot starts calibrated");
                else
                    Serial.println("** cal air: NOT SAVED to flash — this boot keeps the point,"
                                   " the next one starts uncalibrated");
            } else if (a.failed) {
                // The reason words come from the engine (one copy), but a refusal
                // that does not say WHICH cell and at what reading sends the bench
                // back to a multimeter to find out. Numbers only for the cells the
                // engine actually judged: the mask is the claim, and an unfitted
                // cell's raw is nobody's evidence.
                Serial.printf("cal air: FAILED (%s)", a.why);
                if (a.whyCode == cal::AirCalWhy::BADCELLS) {
                    char r0[16], r1[16];
                    Serial.printf("  floor %s counts = %s mV",
                                  numfmt::fixed(r0, sizeof(r0), CELL_AIR_MIN_COUNTS, 0),
                                  numfmt::fixed(r1, sizeof(r1), CELL_AIR_MIN_MV, 1));
                    for (int i = 0; i < 3; i++)
                        if (a.badMask & (1u << i)) {
                            char rv[16];
                            Serial.printf("  cell%d=%s", i,
                                          numfmt::fixed(rv, sizeof(rv), a.rawAvg[i], 0));
                        }
                }
                Serial.println();
            }
        }

        // CAL O2: the bench span calibration (P6 decision, wired 2026-11-30).
        // Same split as CAL AIR — the router only raised a request flag; the
        // arm gate, the enrichment and the per-cell solver run here. The
        // receipt the client got (`OK CAL O2 ARMED`) can only be honest if
        // every outcome below reaches the wire too: `GET CALO2` for the
        // current state, `E,<t>,8,<code>` per verdict, and the surface record.
        if (g_calO2ArmRequest) {
            BOOTSTACK_ACT("calo2:arm");
            CYCLEPROBE_ACT("calo2:arm");
            g_calO2ArmRequest = false;
            g_o2Seq.setConfig(g_controlRules.calO2);  // one generation, at arm
            g_o2Seq.setAirCal(g_cellCal);             // the arm gate: an air point must exist
            if (g_o2Seq.arm()) {
                Serial.println("cal o2: ARMED - send `CAL O2 CONFIRM` to start enrichment");
                bridge::publishCalO2(g_calO2Status, bridge::CALO2_ARMED, 0, 0,
                                     nullptr, now, calTSec, g_bridgeEvents);
            } else {
                Serial.println("cal o2: REFUSED at arm - no air point this power-up (run CAL AIR)");
                bridge::publishCalO2(g_calO2Status, bridge::CALO2_NOAIR, 0, 0,
                                     nullptr, now, calTSec, g_bridgeEvents);
                surfaceCalO2(bridge::CALO2_NOAIR, kCalO2NoRaw);
            }
        }
        if (g_calO2ConfirmRequest) {
            BOOTSTACK_ACT("calo2:confirm");
            CYCLEPROBE_ACT("calo2:confirm");
            g_calO2ConfirmRequest = false;
            if (g_o2Seq.confirm(now)) {
                Serial.println("cal o2: enriching - valve paced by the injector's own walls, "
                               "aborts at CAL_O2_MAX_PPO2 or the clock");
                bridge::publishCalO2(g_calO2Status, bridge::CALO2_RUNNING, 0, 0,
                                     nullptr, now, calTSec, g_bridgeEvents);
            } else {
                Serial.println("cal o2: REFUSED at confirm - nothing armed");
                bridge::publishCalO2(g_calO2Status, bridge::CALO2_NOTARMED, 0, 0,
                                     nullptr, now, calTSec, g_bridgeEvents);
                surfaceCalO2(bridge::CALO2_NOTARMED, kCalO2NoRaw);
            }
        }
        if (g_o2Seq.state() == cal::O2State::ENRICHING ||
            g_o2Seq.state() == cal::O2State::SETTLING) {
            BOOTSTACK_ACT("calo2:enrich+solve");
            CYCLEPROBE_ACT("calo2:enrich+solve");
            // The air-cal rule applies to the span point too: a stale ADC must
            // not advance the window, and a tick with no fresh cells pauses
            // both the sampling AND the gas. The sequencer's wall-clock
            // patience is unaffected — it measures against in.nowMs, which
            // keeps running across the skipped ticks.
            if (sd.cellsFresh) {
                cal::O2Input oi;
                oi.diveActive = st.diveActive;
                // The RAW vote (0.0f when the vote failed) — O2Input's own
                // contract: a held display value would end the enrich at a
                // target the loop never reached.
                oi.votedBar = g_loop->vote().votedPpo2;
                for (int i = 0; i < 3; i++)
                    oi.cellsRaw[i] = static_cast<float>(g_ads.raw(i));
                oi.nowMs = now;
                const cal::O2Output oo = g_o2Seq.update(oi);
                if (oo.requestEnrich) g_loop->requestEnrichPulses(1);
                if (oo.state == cal::O2State::DONE ||
                    oo.state == cal::O2State::FAILED) {
                    // A decision is in: any pulse still queued must not fire
                    // minutes after it (injector.h: cancel, not let-pending).
                    g_loop->cancelEnrichPulses();
                    uint8_t code;
                    // The three FAILED reasons, re-derived from the SAME
                    // inputs update() saw on this tick, in update()'s own
                    // interlock order (dive, ceiling, clock) — so the wire
                    // code and the sequencer's abortReason cannot disagree.
                    if (oo.state == cal::O2State::DONE)      code = bridge::CALO2_DONE;
                    else if (oi.diveActive)                  code = bridge::CALO2_DIVING;
                    else if (oi.votedBar > g_controlRules.calO2.o2CeilingBar)
                                                             code = bridge::CALO2_CEILING;
                    else                                     code = bridge::CALO2_TIMEOUT;
                    uint8_t passMask = 0, failMask = 0;
                    float rawO2[3] = {0.0f, 0.0f, 0.0f};
                    if (code == bridge::CALO2_DONE) {
                        const cal::Cal* solved = g_o2Seq.cal();
                        for (int i = 0; i < 3; i++)
                            if (g_controlRules.presentMask & (1u << i)) {
                                // A cell outside the sanity band KEEPS its old
                                // calibration (the solver left its entry
                                // untouched) and is reported bad — a lying
                                // calibration is worse than an old one.
                                if (oo.result.verdict[i] == cal::CV_OK) {
                                    g_cellCal[i] = solved[i];
                                    passMask |= static_cast<uint8_t>(1u << i);
                                    rawO2[i] = solved[i].rawO2;
                                } else {
                                    failMask |= static_cast<uint8_t>(1u << i);
                                }
                            }
                    }
                    bridge::publishCalO2(g_calO2Status, code, passMask, failMask,
                                         rawO2, now, calTSec, g_bridgeEvents);
                    surfaceCalO2(code, rawO2);
                    if (code == bridge::CALO2_DONE) {
                        char p0[16], p1[16], p2[16];
                        Serial.printf("cal o2: DONE  raw@O2 cell0=%s cell1=%s cell2=%s"
                                      "  pass 0%03o fail 0%03o (0 = refused cell: no stored point)\n",
                                      numfmt::fixed(p0, sizeof(p0), rawO2[0], 0),
                                      numfmt::fixed(p1, sizeof(p1), rawO2[1], 0),
                                      numfmt::fixed(p2, sizeof(p2), rawO2[2], 0),
                                      static_cast<unsigned>(passMask),
                                      static_cast<unsigned>(failMask));
                    } else {
                        Serial.printf("cal o2: ABORTED code %u "
                                      "(dive / ceiling / clock - see CALO2 codes)\n",
                                      static_cast<unsigned>(code));
                    }
                } else if (oo.state == cal::O2State::SETTLING) {
                    Serial.println("cal o2: at target - settling before the sample");
                }
            }
        }

        // History shape, not just the reading: a cell drifting or a loop
        // going foul shows in the distribution well before an alarm trips.
        // Only fresh, fitted cells count -- a frozen ADC sample would
        // reshape history with a lie.
        if (sd.cellsFresh)
            for (int i = 0; i < 3; i++)
                if (g_controlRules.presentMask & (1u << i))
                    g_cellHist.sample(i, g_loop->cellBar(i), now);

        g_bridgeTel.shownPpo2 = st.shownPpo2;
        g_bridgeTel.setpointBar = st.setpointBar;
        g_bridgeTel.depthM = st.depthSmoothedM;
        g_bridgeTel.vbat = sd.vbat;
        g_bridgeTel.alarmBits = st.alarms.bits;
        // The log view, published beside the live one so the event-driven snapshot
        // (which the command task writes from bridge scalars, never from the live
        // chain) files the same fact the 30 s grid row does. Nothing on the wire
        // reads this: `T,` FLAGS and the router answers stay on alarmBits, because
        // an ACK has to silence those.
        // Publisher bookkeeping, hoisted above the scalar publication because
        // `pulsesWindow` below is the count SINCE the previous grid row and
        // must not move the base — the grid block further down is the only
        // place lastPulseBase advances.
        static bool prevDive = false;
        static bridge::PublisherState pub;
        static uint32_t diveStartMs = 0, lastSnapMs = 0, lastPulseBase = 0;
        // The dive's own pulse total needs its OWN base (2026-11-28, bench-
        // witnessed): `totalPulses` was assigned the boot-cumulative injector
        // count with no base at all, so the first dive of a boot carried every
        // pulse that came before it — the pre-dive solenoid test's 3 pulses
        // landed in the dive file (M, said 3 while every S, window said 0).
        // A second base cannot ride on `lastPulseBase`: that one advances
        // every cycle to feed the T,/event-row window. The pack being plugged
        // in for the battery leg is what finally moved the counter off zero
        // and made the shape visible.
        static uint32_t divePulseBase = 0;

        g_bridgeTel.alarmLogBits = st.alarms.logBits;
        g_bridgeTel.voteMode = static_cast<uint8_t>(st.vote.mode);
        g_bridgeTel.pulses = g_loop->pulseCount();
        // The event-row pulses window: count since the previous grid row, raw
        // and unsigned (rowfill narrows with saturation, the same helper the
        // grid row's own window goes through — the two kinds of row cannot
        // disagree about arithmetic because there is no second one).
        g_bridgeTel.pulsesWindow = g_bridgeTel.pulses - lastPulseBase;
        g_bridgeTel.solenoid = st.solenoid;
        g_bridgeTel.haveVote = st.haveVote;
        for (int i = 0; i < 3; i++) g_bridgeTel.cellBar[i] = sd.cells[i];
        g_bridgeTel.diveActive = st.diveActive;
        g_bridgeTel.autoMode = st.autoMode;
        g_bridgeTel.cpState = static_cast<uint8_t>(st.cellproof.state);
        g_bridgeTel.proofBan = g_loop->proofExclusion();
        g_bridgeTel.unprovenMask = st.cellproof.unprovenHighMask;
        g_bridgeTel.solDutyPct = g_loop->solDutyPct(now);

        // ---- deco picture publication (reviews N1/N8/N5) ------------------
        // ControlTask owns deco_ (rowfill.h says who else may, which is no
        // one). Every cycle refreshes the CHEAP scalars — one ceiling solve
        // and the bounded NDL binary search, host worst case <=17 us — and
        // publishes the picture through the bridge's seqlock slot. The
        // schedule() plan is recomputed where the plan actually moved: the
        // 30 s grid, any E, event edge, the dive-start edge, and any
        // continuity seeding (below). The event dive row and every `D,`
        // answer then read the generation published for THEIR instant, and
        // the two agree by construction.
        {
            const double pAmb = g_loop->deco().depthToBar(st.depthSmoothedM);
            deco::viewScalars(g_decoView, g_loop->deco(), pAmb,
                              st.haveVote, st.shownPpo2);
            deco::publishView(g_bridgeTel.view, g_decoView);
        }
        bool decoPlanDirty = false;

        // Dive edges, in the chain's own clock: publisher bookkeeping, totals
        // and the snapshot grid all restart with the dive (the handset/web
        // command task opens and closes the actual file). The statics live at
        // the top of the cycle now (the scalar publication reads them).
        if (st.diveActive && !prevDive) {
            pub = bridge::PublisherState{};
            g_bridgeTotals = bridge::DiveTotals{};
            diveStartMs = now;
            lastSnapMs = now;
            lastPulseBase = g_loop->pulseCount();
            divePulseBase = lastPulseBase;
            g_bridgeTel.diveStartMs = now;
            // The pin fuse latches until accounted for: a board that cut its
            // output mid-dive rebooted (or will), and the dive-start edge is
            // the bench-visible re-entry that says the machine has been looked
            // at. SAFE boot re-arms it too (fresh boot, fresh object).
            g_solFuse.clear();
            // The dive may have been SEEDED: H1 continuity can move tissue
            // loads discontinuously at this instant, so the published deco
            // picture is stale the moment the dive starts.
            decoPlanDirty = true;
        }
        // ---- dive continuity (H1): three edges, and every one of them is a copy
        //   dive start  -> the verdict: what seeded this dive, in words on the
        //                  console and as one surface record (EVT_CONT_RESTORED /
        //                  EVT_CONT_LOST)
        //   dive end    -> the record the reviewer's scenario needs: dive 2, from
        //                  where dive 1 left the tissues
        //   60 s grid   -> the crash window, bounded (defaults.h does the maths)
        // plus a 1 Hz seed refresh while the board sits at the surface. The FLASH
        // half is HudTask's (contgate.h): nothing in this block touches the store,
        // and no call below waits on anything the command task holds.
        static uint32_t contStarts = 0, contSnapMs = 0, contRefreshAt = 0;
        const uint32_t contStartsNow = g_loop->diveStarts();
        if (contStartsNow != contStarts) {
            contStarts = contStartsNow;
            contSnapMs = now;   // the grid belongs to the dive, not to boot
            continuityAnnounceStart();
            decoPlanDirty = true;  // the seed just moved the tissues
        }
        if (st.diveActive) {
            if (now - contSnapMs >= CONTINUITY_SNAPSHOT_MS) {
                contSnapMs = now;
                continuityPublishSnapshot(logfmt::CONT_KIND_PERIODIC, "the snapshot grid");
            }
        } else if (prevDive) {
            continuityPublishSnapshot(logfmt::CONT_KIND_DIVE_END, "dive end");
        }
        if (!st.diveActive && (int32_t)(now - contRefreshAt) >= 0) {
            contRefreshAt = now + CONTINUITY_SEED_REFRESH_MS;
            comms::continuityRefreshSeed(*g_loop, comms::clockEpoch());
            // The seed refresh can replace the loads it was seeded from; at
            // the surface the plan recompute it forces is the cheap end of
            // the cost curve (schedule() work scales with measured depth).
            decoPlanDirty = true;
        }

        prevDive = st.diveActive;

        // Protocol events from the chain's transitions (alarm edges, mode,
        // cellproof, vote membership): the handset E, lines and the dive
        // log's event rows both come from this one publication.
        //
        // N1's freshness rule lives here: an edge means the machine just
        // decided something, and the event-driven snapshot rows that follow
        // must carry the deco plan OF THAT INSTANT, not one from the last
        // 30 s grid. So every cycle that publishes an edge also republishes
        // the plan — coalesced (one recompute per cycle however many edges
        // fired: an alarm storm costs one schedule(), and that is the same
        // per-cycle bound the H2 budget test pins).
        //
        // And in this order: the edges staged at the top of the cycle are
        // committed only once the picture they will be read against exists.
        // The publish and the commit are one pair; swapping them is the bug
        // they exist to prevent.
        if (bridge::publishEvents(st, (now - diveStartMs) / 1000u, g_bridgeEvents, pub) > 0)
            decoPlanDirty = true;
        // A clamp verdict the command task left in the latch (mid-flight SET,
        // or a boot clamp from an inverted stored pair) rides this same staged
        // batch, so the `E,19` row is committed beside a current deco picture
        // like every other edge (the pair below is what makes that true).
        if (const uint16_t owed = g_clampPending.exchange(0))
            bridge::publishClampVerdict(owed, (now - diveStartMs) / 1000u,
                                        g_bridgeEvents);
        if (decoPlanDirty) {
            deco::viewPlan(g_decoView, g_loop->deco(),
                           g_loop->deco().depthToBar(st.depthSmoothedM));
            deco::publishView(g_bridgeTel.view, g_decoView);
        }
        g_bridgeEvents.commitTx();   // the edges become readable beside a current plan

        // A pre-dive PASS or FAIL becomes a surface record on its rising edge.
        // Edges, not levels: the check runs once and its verdict stands until
        // someone restarts it, so a level would write a row per control cycle —
        // the same reason the `E,` rows are edges. A FAIL record carries the step
        // that failed, which is the part a diver can act on ("battery", not
        // "check failed"), and it is the only durable trace there is when the
        // dive it prevented never happened.
        static bool prevPrePass = false, prevPreFail = false;
        const bool prePass = g_loop->predivePassed();
        const bool preFail = g_loop->prediveFailed();

        // The depth grace, on the console (rising edge only — the step stays
        // RUNNING for every control cycle of the wait). On the `PRE,` line a
        // DEPTH step waiting out a silent pressure bus is byte-for-byte
        // indistinguishable from one waiting for a diver who is off the surface
        // to climb back up, and no wire field may change to tell them apart. So
        // the difference is said out loud here, in the module's own words.
        static bool prevDepthSilent = false;
        const predive::Sequencer& pseq = g_loop->prediveSeq();
        const bool depthSilent = pseq.depthBusSilent();
        if (depthSilent && !prevDepthSilent)
            Serial.printf("pre-dive depth: %s (grace %u s)\n", pseq.depthWhy(),
                          (unsigned)(g_controlRules.predive.depthGraceMs / 1000u));
        else if (!depthSilent && prevDepthSilent && !pseq.failed())
            Serial.println("pre-dive depth: bus answering again");
        prevDepthSilent = depthSilent;

        // The FIRE step's evidence, on its status edge. The `PRE,` line can only
        // say PASS or FAIL for that step; what a bench needs is the arithmetic
        // behind it — pulses delivered against drive windows witnessed — and the
        // one thing a PASS must never hide is a build that cannot sense the rail
        // at all (docs/REVIEW.md 1 P9 started as exactly that: a field that
        // judged nothing, printed as if it did). Integers only: fixed stack.
        static predive::Status prevFireStatus = predive::PENDING;
        const predive::Status fireStatus = g_loop->prediveStatus(predive::S_SOLENOID);
        if (fireStatus != prevFireStatus) {
            if (fireStatus == predive::PASS || fireStatus == predive::FAIL) {
                const predive::Sequencer& fq = g_loop->prediveSeq();
                Serial.printf("pre-dive fire: %u pulse(s) delivered, %u rail drive window(s) "
                              "witnessed, %u short of the pull-in line, %u never sampled\n",
                              (unsigned)fq.firePulsesDelivered(),
                              (unsigned)fq.fireWindowsJudged(),
                              (unsigned)fq.fireWindowsMissed(),
                              (unsigned)fq.fireWindowsBlind());
                if (fq.fireUnwitnessed())
                    Serial.println("pre-dive fire: this build does NOT sense the coil rail "
                                   "(VRAIL_SENSE=0): the pulses are counted, the volts are "
                                   "UNWITNESSED");
            }
            prevFireStatus = fireStatus;
        }

        if (preFail && !prevPreFail) {
            BOOTSTACK_ACT("predive:record+console");
            CYCLEPROBE_ACT("predive:record+console");
            uint16_t step = static_cast<uint16_t>(g_loop->prediveSeq().current());
            for (int s = 0; s < predive::S_COUNT; ++s)
                if (g_loop->prediveStatus(static_cast<predive::Step>(s)) == predive::FAIL) {
                    step = static_cast<uint16_t>(s);
                    break;
                }
            BOOTSTACK_DEEP("predive:record-post");     // §1 P21's residual: the frame
            surfacePredive(false, step);
            // The same verdict in words. The durable row carries the step number
            // only, and a depth FAIL now means exactly one thing — the bus never
            // answered — which is a repair, not something the diver can fix by
            // surfacing and retrying. The `PRE,` status word cannot say that, so
            // the console does. Each step that can fail by judging its own inputs
            // has its own sentence: FIRE (the valve or its rail), DEPTH (the bus)
            // and INJECT (the gas response); the BATTERY step is already named by
            // HB's vbat= and the batlow bit, so it has no sentence here.
            // Split in two, because §1 P22's first metal attribution put 688 ms of a
            // 692 ms control period inside this block and could not say WHICH half:
            // the durable record row, or the sentences printed to the console. They
            // cost completely different things (flash write vs blocking UART), so the
            // fix depends on which one it is.
            BOOTSTACK_ACT("predive:announce");
            CYCLEPROBE_ACT("predive:announce");
            const predive::Sequencer& pseq2 = g_loop->prediveSeq();
            const char* why = pseq2.depthWhy();
            if (!why[0]) why = pseq2.fireWhy();
            if (!why[0]) why = pseq2.injectWhy();
            if (why[0]) {
                BOOTSTACK_DEEP("predive:console-print");   // §1 P21's residual: the frame
                Serial.printf("pre-dive: FAIL step %u: %s\n", (unsigned)step, why);
            }
        } else if (prePass && !prevPrePass) {
            surfacePredive(true, 0);
        }
        prevPrePass = prePass;
        prevPreFail = preFail;

        if (st.diveActive) {
            // running totals for the dive meta (max/min/total only: cheap)
            //
            // st.depthSmoothedM is the chain's held depth while the pressure
            // bus is invalid (loop.h), so nothing recorded here can be the
            // fabricated 0 m the old main.cpp used to hand over: maxDepthCm is
            // a maximum, so a held depth can only repeat what was already
            // measured. And the grid row below carries the LOG alarm view
            // (RowInputs::alarmLogBits, written by logfmt::fillSnapshot), which
            // marks BIT_SENSOR_STALE for exactly those rows even after the diver
            // ACKed the alarm (alarms.h: bits is what the diver was told, logBits
            // is what was true). That is a guarantee, not a claim that quietly
            // lapsed the moment someone pressed ACK — and dive 9001 grades it
            // through the same fill this block calls: a held depth in the dive
            // file is a depth marked as held.
            g_bridgeTotals.durationSec = (now - diveStartMs) / 1000u;
            const int32_t dCm = numfmt::scaledInto<int32_t>(st.depthSmoothedM, 2);
            if (dCm > g_bridgeTotals.maxDepthCm) g_bridgeTotals.maxDepthCm = dCm;
            const int32_t v = numfmt::scaledInto<int32_t>(st.shownPpo2, 3);
            // The META extremes count MEASUREMENTS only, and the haveVote gate is
            // what does it: while the vote is failed, st.shownPpo2 is the held
            // display number, and re-counting it 10 times a second would inflate a
            // dive's min/max with a sample that stopped being true the cycle the
            // cells died. The grid rows below DO carry the held number, marked by
            // their alarm word — the row and the summary answer different questions
            // (what the diver was shown vs what was measured), and that difference
            // is documented in log/rowfill.h rather than accidental.
            if (st.haveVote) {
                if (v < g_bridgeTotals.minVotedX1000) g_bridgeTotals.minVotedX1000 = v;
                if (v > g_bridgeTotals.maxVotedX1000) g_bridgeTotals.maxVotedX1000 = v;
            }
            g_bridgeTotals.totalPulses = g_loop->pulseCount() - divePulseBase;
            const float cns = g_loop->cnsPct();
            const long long cnsPct = numfmt::scaled(cns, 0);   // rounded: 12.9% is 13%
            g_bridgeTotals.cnsPeakPct = cnsPct > 254 ? 254 : static_cast<uint8_t>(cnsPct);
            // The plan the dive ran on, recorded with the dive: which GF pair
            // and which setpoint ladder produced this deco schedule and these
            // doses. Read off the live config, so a dive is reviewed against the
            // settings it actually used rather than the ones on the board now.
            //
            // Rounded, not truncated, on purpose — and now through the same helper
            // the `S,` rows use, not a hand-rolled +0.5f here and a bare cast there.
            // A decimal like 0.55 is not exact in binary (0.55f is 0.54999999403...),
            // and a decimal times 1000 can land just under the integer it should be,
            // so a truncating cast prints 0.549 for a setting that reads 0.550 on
            // `GET SP2`. These columns exist to be compared with what the handset was
            // answered, so they must not be one count away from it — which is exactly
            // how the `S,` rows were wrong until 2026-11-24 (the same helper now
            // covers both, and test_numfmt fails if they ever disagree).
            g_bridgeTotals.gfLow = numfmt::scaledInto<uint8_t>(g_controlRules.deco.gfLow, 0);
            g_bridgeTotals.gfHigh = numfmt::scaledInto<uint8_t>(g_controlRules.deco.gfHigh, 0);
            for (int i = 0; i < 4; i++) {
                // scaledInto, not a hand-rolled ternary: the columns are
                // int16 and a value past the column used to wrap into a negative
                // setpoint in the dive file. The schema will not let a legal
                // configuration reach the limit, which is exactly why the guard
                // belongs in the conversion and not in the schema.
                const int16_t sv = numfmt::scaledInto<int16_t>(g_controlRules.sp.sp[i], 3);
                if (i == 0) g_bridgeTotals.sp1X1000 = sv;
                else if (i == 1) g_bridgeTotals.sp2X1000 = sv;
                else if (i == 2) g_bridgeTotals.sp3X1000 = sv;
                else g_bridgeTotals.sp4X1000 = sv;
            }

            // 30 s snapshot grid (PLAN 10). Event-driven snapshots are taken
            // by the command task alongside each E, line; ControlTask only
            // ever appends the grid row, keeping file ownership single-owner.
            //
            // The row itself is filled by logfmt::fillSnapshot (src/log/rowfill.h):
            // every conversion below is an input mapping, and the arithmetic that
            // decides what a diver's download says is compiled for the host tests
            // and graded there. This block used to hand-roll it, in a file the
            // native env does not even build, with the soak as the only "test" of
            // it — a mirror that cannot catch a drift in its original.
            //
            // H2: this block used to take the log mutex TWICE per control cycle
            // and wait on it forever (the recording() probe and the append) —
            // behind a mutex a multi-second LOG EXPORT holds on the command task. A
            // diver browsing his dive list mid-dive could stall the control loop
            // into the supervisor reboot, for a row that is worth 33 microseconds.
            // The recording probe is gone (the store re-checks under the lock);
            // the append goes through the gate: one small bounded wait at due
            // time, zero-wait retries every cycle after, and a lost row counted
            // (HB `logskip=`, rowgate.h says what a file reader can and cannot
            // tell).
            comms::diveLogRetryGrid();  // zero-wait retry of a deferred row
            BOOTSTACK_ACT("dive:log+rows");
            CYCLEPROBE_ACT("dive:log+rows");
            // Surface verdict records are NOT retried here any more: since the
            // 2026-12-06 ruling (owner, on §1 P25's measurement) the store work
            // they need does not exist on this task. ControlTask posts into
            // `surfgate.h` and HudTask commits it. `surf:post` brackets the post
            // itself inside session_wiring.cpp; it is the only surface bracket a
            // probe image should ever show here, and if it reaches three digits
            // the split has been undone.
            CYCLEPROBE_ACT("cycle:tail");
            if (now - lastSnapMs >= DIVE_SNAPSHOT_GRID_MS) {
                lastSnapMs = now;
                // The grid row is filled from the plan computed HERE, now:
                // one viewPlan() per grid tick feeds both the row and the
                // published picture, so the file's grid row and the `D,`
                // answer beside it are the same generation by construction.
                deco::viewPlan(g_decoView, g_loop->deco(),
                               g_loop->deco().depthToBar(st.depthSmoothedM));
                deco::publishView(g_bridgeTel.view, g_decoView);
                // The row's ppO2 column is the SHOWN number, which the chain holds
                // across a failed vote (loop.cpp step 2b), so the dive file says
                // what the diver was shown at this instant — and the alarm word
                // written beside it says that number is held (logfmt/rowfill.h).
                // The three cell columns stay RAW per-channel readings: they are
                // what each cell reported, hold or no hold, and they are how a
                // reader sees the "held" vote was built on cells reading nothing.
                logfmt::RowInputs ri{};
                ri.nowMs = now;
                ri.diveStartMs = diveStartMs;
                ri.smoothedDepthM = st.depthSmoothedM;
                ri.haveVote = st.haveVote;
                ri.shownPpo2 = st.shownPpo2;
                for (int i = 0; i < 3; i++) ri.cellBar[i] = sd.cells[i];
                ri.setpointBar = st.setpointBar;
                ri.diveActive = true;  // the enclosing block is inside a dive
                ri.autoMode = st.autoMode;
                ri.alarmLogBits = st.alarms.logBits;
                ri.cnsPeakPct = g_bridgeTotals.cnsPeakPct;
                ri.vbat = sd.vbat;
                const uint32_t p = g_loop->pulseCount();
                ri.pulsesNow = p;
                ri.pulsesPrev = lastPulseBase;
                lastPulseBase = p;
                // The deco picture and the flags byte, from this instant's
                // State — the same generation the row's depth/ppO2 columns
                // describe (rowfill.h owns the vocabulary; N1/N3).
                ri.hasDecoPicture = true;
                ri.deco = g_decoView;
                ri.voteMode = static_cast<uint8_t>(st.vote.mode);
                ri.spClamped = st.cellproof.state == cellproof::State::FAIL;
                logfmt::Snapshot sn{};
                logfmt::fillSnapshot(sn, ri);
                comms::diveLogPostGrid(sn);
            }
        }

        // HUD and telemetry read the chain's own state, never a guess about it.
        hudSetDeco(g_loop->haveVote() && g_loop->deco().ceilingBar() >
                                            g_loop->deco().depthToBar(st.depthSmoothedM) + 0.01);
        if (st.alarms.anyCritical) hudSetError(ErrLevel::ALARM);
        else if (st.alarms.anyWarning) hudSetError(ErrLevel::WARNING);
        else hudSetError(ErrLevel::NONE);

        // Keeps a carried clock honest across a reset: the mirror in RTC
        // no-init memory is the wall time as of this cycle, so the boot after a
        // reset resumes the same instant instead of the instant the clock was set.
        comms::clockTick();

        g_hbControl.seq++;
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(1));
    }
}

// ---------------------------------------------------------------------------
// SupervisorTask — core 0, above the watched tasks. Acts when they stall.
// ---------------------------------------------------------------------------
static void supervisorTask(void*) {
    uint32_t lastSensor = 0, lastHud = 0, lastControl = 0;
    uint32_t lastSensorChange = millis(), lastHudChange = millis(), lastControlChange = millis();
    // The published generation, read once per check. The fuse decision and the
    // line that explains it used to read the shared field twice, so a SET
    // landing between the two printed a max-on that was not the number which
    // fired the fuse — an incident report disagreeing with its own trigger
    // (control/configbox.h). setup() publishes before this task exists; the seed
    // is the belt, and its direction is the compile-time wall rather than a 0
    // that would cut the pin on the first iteration.
    if (!ctrl::configRead(g_supervisorRules)) g_supervisorRules.inj.maxOnMs = INJ_MAX_ON_MS;

    for (;;) {
        stackwatch::sample(stackwatch::SLOT_SUPERVISOR);
        vTaskDelay(pdMS_TO_TICKS(SUPERVISOR_PERIOD_MS));
        const uint32_t now = millis();
        ctrl::configRead(g_supervisorRules);   // newest generation; keeps the last on a miss

        if (g_hbSensor.seq != lastSensor) { lastSensor = g_hbSensor.seq; lastSensorChange = now; }
        if (g_hbHud.seq != lastHud) { lastHud = g_hbHud.seq; lastHudChange = now; }
        if (g_hbControl.seq != lastControl) { lastControl = g_hbControl.seq; lastControlChange = now; }

#if !defined(TEST_TWDT_PANIC) && !defined(TEST_TWDT_MASKED)
        if (now - lastSensorChange >= TASK_STALL_SENSOR_MS) {
            g_fault = {FAULT_MAGIC, 1, now, esp_reset_reason()};
            Serial.println("!! FATAL: SensorTask stalled — restart into SAFE");
            esp_restart();
        }
        if (now - lastHudChange >= TASK_STALL_HUD_MS) {
            g_fault = {FAULT_MAGIC, 2, now, esp_reset_reason()};
            Serial.println("!! FATAL: HudTask stalled — restart into SAFE");
            esp_restart();
        }
        if (g_controlRunning && now - lastControlChange >= TASK_STALL_CONTROL_MS) {
            // Tightest budget of the three: a controller that stops cycling
            // stops protecting the loop, and 1.5 s of silence is already a
            // decision we did not make.
            g_fault = {FAULT_MAGIC, 5, now, esp_reset_reason()};
            Serial.println("!! FATAL: ControlTask stalled — restart into SAFE");
            esp_restart();
        }
#else
        // Bench-only watchdog probe: the supervisor's heartbeat reboot is the
        // SHIPPING answer to a stall, and it wins the race at 1500 ms — which
        // env:esp32_stalltest already proves on hardware. Compiling it out here
        // is what lets the watchdog be measured on its own; the detection is
        // still announced, so a run that shows the supervisor acting anyway is a
        // void measurement and says so on the console.
        if (now - lastSensorChange >= TASK_STALL_SENSOR_MS)
            Serial.println("TWDTPROBE: supervisor sees SensorTask stalled (reboot suppressed)");
        if (now - lastHudChange >= TASK_STALL_HUD_MS)
            Serial.println("TWDTPROBE: supervisor sees HudTask stalled (reboot suppressed)");
        if (g_controlRunning && now - lastControlChange >= TASK_STALL_CONTROL_MS)
            Serial.println("TWDTPROBE: supervisor sees ControlTask stalled (reboot suppressed)");
#endif

        // H2 output fuse, supervisor half. The pin belongs to ControlTask,
        // but a task that owns a pin must not be the ONLY thing that can let
        // go of it: if the pin has been continuously HIGH past max-on and the
        // control task has not cut it (stalled after the write — the exact
        // shape that made the injector's in-cycle fuse unreachable), force it
        // LOW from here and latch the fuse so the write site refuses to
        // re-assert it. Cross-task digitalWrite to a pin another task "owns"
        // is safe in the direction that matters: HIGH->LOW is the fail-safe
        // edge, and a torn write race can only ever produce the safe level
        // once the latch is up. Normal pulses never reach this: pulseMs is
        // applied strictly below maxOnMs (settings_apply clamps it), so a
        // healthy chain's longest HIGH is a pulse.
        if (g_controlRunning && g_solFuse.shouldCut(now, g_supervisorRules.inj.maxOnMs)) {
            g_solFuse.cut(now);
            digitalWrite(PIN_SOLENOID, LOW);
            Serial.printf("!! SOLFUSE: pin HIGH past %u ms with ControlTask "
                          "not cutting it — supervisor forced LOW, output latched\n",
                          (unsigned)g_supervisorRules.inj.maxOnMs);
        }

        // ERR lamp: while the control chain is running it owns the alarm
        // picture (it has the votes, the walls and the latch states). Only in
        // SAFE / no-controller operation does the supervisor fall back to the
        // raw sensor signals.
        if (g_controlRunning) continue;
        if (g_sensorStale) hudSetError(ErrLevel::ALARM);
        else if (g_battery.low() || (VRAIL_SENSE && g_rail.faulted())) hudSetError(ErrLevel::WARNING);
        else if (g_ads.stats().recoveries > ADS_RECOVERY_WARN_PER_MIN) hudSetError(ErrLevel::WARNING);
        else hudSetError(ErrLevel::NONE);
    }
}

// ---------------------------------------------------------------------------
// Startup configuration. defaults.h is the source of truth until the NVS-backed
// settings registry is wired (M5); one function, so what the bench reads out
// and what the modules run cannot drift apart.
//
// Fills a CALLER's struct, not a global: the boot path and the settings path
// both apply onto a private copy and publish the result (control/configbox.h),
// so the walls this function sets — highWallBar, maxOnMs, windowMs,
// pulseTest.pulses — are carried into every later generation by the settings
// path reading the published config first. Those four are exactly the fields
// applySettings compares against the ones it writes, which is why applying onto
// the same object it reads was a decision made against a half-written config.
// ---------------------------------------------------------------------------
static void buildControlConfig(ctrl::Config& cfg) {
    cfg.presentMask = CELLS_PRESENT_MASK;

    cfg.sp.sp[0] = SP1_BAR;   cfg.sp.sp[1] = SP2_BAR;
    cfg.sp.sp[2] = SP3_BAR;   cfg.sp.sp[3] = SP4_BAR;
    cfg.sp.inWaterM = SP_IN_WATER_M;
    cfg.sp.deep1M = SP_DEEP1_M;
    cfg.sp.deep2M = SP_DEEP2_M;
    cfg.sp.hysteresisM = SP_HYST_M;

    cfg.inj.pulseMs = INJ_PULSE_MS;
    cfg.inj.maxDutyPct = INJ_MAX_DUTY_PCT;
    cfg.inj.windowMs = INJ_DUTY_WINDOW_MS;
    cfg.inj.minGapMs = INJ_MIN_GAP_MS;
    cfg.inj.dbOnBar = INJ_DB_ON_BAR;
    cfg.inj.dbOffBar = INJ_DB_OFF_BAR;
    cfg.inj.highWallBar = INJ_HIGH_WALL_BAR;
    cfg.inj.cutoffBar = INJ_CUTOFF_BAR;
    cfg.inj.maxOnMs = INJ_MAX_ON_MS;
    cfg.inj.stuckSlopeBarS = INJ_STUCK_SLOPE_BARS;
    cfg.inj.stuckRiseBar = INJ_STUCK_RISE_BAR;
    cfg.inj.stuckEvalMs = INJ_STUCK_EVAL_MS;
    cfg.inj.stuckHystBar = INJ_STUCK_HYST_BAR;

    cfg.cellproof.enabled = (CELLPROOF_ENABLED != 0);
    cfg.cellproof.depthM = CELLPROOF_DEPTH_M;
    cfg.cellproof.spBar = CELLPROOF_SP_BAR;
    cfg.cellproof.minPassBar = CELLPROOF_MIN_BAR;
    cfg.cellproof.timeoutMs = CELLPROOF_TIMEOUT_MS;
    cfg.cellproof.okMaxSpBar = CELLPROOF_MAXSP_BAR;
    cfg.cellproof.suspectGapBar = CELLPROOF_SUSPECT_GAP_BAR;
    cfg.cellproof.suspectMs = CELLPROOF_SUSPECT_MS;
    cfg.cellproof.rearmCooldownMs = CELLPROOF_REARM_COOLDOWN_MS;
    cfg.cellproof.maxAttempts = CELLPROOF_MAX_ATTEMPTS;

    cfg.alarms.lowBar = PPO2_LOW_ALARM_BAR;
    cfg.alarms.highBar = PPO2_HIGH_ALARM_BAR;
    cfg.alarms.cnsAlarmPct = CNS_ALARM_PCT;
    cfg.alarms.vbatMin = VBAT_MIN_V;
    cfg.alarms.vbatMax = VBAT_IMPLAUSIBLE_V;

    cfg.predive.warmupMs = PREDIVE_WARMUP_MS;
    cfg.predive.airTargetBar = CAL_AIR_REF_BAR;
    cfg.predive.airTolPct = PREDIVE_AIR_TOL_PCT;
    cfg.predive.airStableSamples = PREDIVE_AIR_STABLE;
    cfg.predive.depthMaxM = PREDIVE_DEPTH_MAX_M;
    cfg.predive.depthGraceMs = PREDIVE_DEPTH_GRACE_MS;
    // The FIRE step's script: how many pulses it demands, and how long it waits
    // for them and for the rail's window counters. Provenance at the defines.
    cfg.predive.firePulses = PREDIVE_FIRE_PULSES;
    cfg.predive.fireTimeoutMs = PREDIVE_FIRE_TIMEOUT_MS;

    cfg.pulseTest.pulses = PREDIVE_TEST_PULSES;
    cfg.pulseTest.baselineSamples = PREDIVE_TEST_BASELINE;
    cfg.pulseTest.riseMinBar = PREDIVE_RISE_MIN_BAR;
    cfg.pulseTest.pulseTimeoutMs = PREDIVE_PULSE_TIMEOUT_MS;
    cfg.pulseTest.recoverTimeoutMs = PREDIVE_RECOVER_TIMEOUT_MS;
    cfg.pulseTest.recoverTolBar = PREDIVE_RECOVER_TOL_BAR;

    cfg.deco.pSurfaceBar = SURFACE_PRESSURE_BAR;
    cfg.deco.waterDensity = WATER_DENSITY_KGL;
}

// Factory slope so an uncalibrated rig still shows plausible numbers. This is
// deliberately NOT marked as a cal: CAL AIR is what makes the numbers
// trustworthy, and the pre-dive air check is what gates AUTO.
static void seedCellCal() {
    for (int i = 0; i < 3; i++) {
        g_cellCal[i].slope = CELL_DEFAULT_SLOPE;
        g_cellCal[i].airBar = CAL_AIR_REF_BAR;
        g_cellCal[i].rawAir = CELL_AIR_RAW_NOMINAL;
        g_cellCal[i].hasAir = false;
        g_cellCal[i].hasO2 = false;
    }
}

// The stored air point, if this flash has one and it can be believed. Seed first,
// then overlay — and the overlay is all-or-nothing: cal::judgeAirPoint() refuses a
// WHOLE point, so the cell map is either the calibration the diver measured or the
// factory map, never a mix of the two. A half-believed calibration is the same
// class of mistake as an unmeasured depth read as "on the surface".
//
// What is deliberately NOT applied here: the O2 span. CAL O2 stays a per-power-up
// act (see comms/cal_store.h for why the pair is not split across a reboot), so
// the loaded point carries the raw counts and the air reference, the slope stays
// factory, and the boot line says so instead of implying a two-point cal.
static void loadStoredAirCal(const ctrl::Config& cfg) {
    cal::AirPoint pt;
    const comms::calstore::Load got = comms::calstore::loadAirPoint(pt);
    // Bytes first (the store's job), belief second (judgeAirPoint's job). A
    // foreign-layout record maps onto AirLoad::FORMAT so the console has one
    // list of reasons, and "absent" stays what it has always meant: no point.
    cal::AirLoadVerdict v;
    if (got == comms::calstore::Load::OK)
        v = cal::judgeAirPoint(pt, cfg.presentMask, CELL_AIR_MIN_COUNTS, CELL_AIR_MAX_COUNTS);
    else if (got == comms::calstore::Load::FORMAT) v.why = cal::AirLoad::FORMAT;

    if (got != comms::calstore::Load::OK || v.why != cal::AirLoad::OK) {
        const char* sentence =
            v.why == cal::AirLoad::FORMAT ? "point on flash is a layout this firmware cannot read"
            : v.why == cal::AirLoad::MASK ? "point on flash covers none of the fitted cells"
            : v.why == cal::AirLoad::FLOOR ? "point on flash rejected: a fitted cell's air raw is under the air floor"
            : v.why == cal::AirLoad::RANGE ? "point on flash rejected: not a believable air raw"
                                          : "no point on flash";
        char lo[16], hi[16];
        if (v.why == cal::AirLoad::FLOOR || v.why == cal::AirLoad::RANGE) {
            // Which cell, at what reading, against which line — the bench has to
            // be able to act on the line without a meter in hand first.
            Serial.printf("cal air: %s (cells %03o, worst %s counts, floor %s, mask %03o)"
                          "  — factory slope until CAL AIR\n",
                          sentence, (unsigned)v.badMask,
                          numfmt::fixed(lo, sizeof(lo), v.worst, 0),
                          numfmt::fixed(hi, sizeof(hi), CELL_AIR_MIN_COUNTS, 0),
                          (unsigned)cfg.presentMask);
        } else {
            Serial.printf("cal air: %s  — factory slope until CAL AIR\n", sentence);
        }
        return;
    }

    for (int i = 0; i < 3; i++) {
        if (!(pt.mask & (1u << i))) continue;
        g_cellCal[i].rawAir = pt.raw[i];
        g_cellCal[i].airBar = pt.airBar;
        g_cellCal[i].hasAir = true;   // slope left at factory: the span was never stored
    }
    // §1 P19 item 3: hand the loaded point to ControlTask for publication, so a
    // client can ask what the cells are running on. Set BEFORE the console line:
    // the boot line and the wire answer must carry the same raws, and a bench
    // log that shows one without the other is a graded failure, not a race to
    // explain afterwards.
    g_calAirStoredPoint = pt;
    g_calAirStoredPending = true;
    char r0[16], r1[16], r2[16], ab[16];
    Serial.printf("cal air: loaded from flash  raw cell0=%s cell1=%s cell2=%s  air=%s bar"
                  "  cells %03o  (span still nominal: CAL O2 is per power-up)\n",
                  numfmt::fixed(r0, sizeof(r0), g_cellCal[0].rawAir, 0),
                  numfmt::fixed(r1, sizeof(r1), g_cellCal[1].rawAir, 0),
                  numfmt::fixed(r2, sizeof(r2), g_cellCal[2].rawAir, 0),
                  numfmt::fixed(ab, sizeof(ab), pt.airBar, 3),
                  (unsigned)pt.mask);
}

// ---------------------------------------------------------------------------
static const char* resetReasonName(uint32_t r) {
    switch (r) {
        case ESP_RST_POWERON:  return "POWERON";
        case ESP_RST_EXT:      return "EXTERNAL";
        case ESP_RST_SW:       return "SOFTWARE";
        case ESP_RST_PANIC:    return "PANIC";
        case ESP_RST_INT_WDT:  return "INT_WDT";
        case ESP_RST_TASK_WDT: return "TASK_WDT";
        case ESP_RST_WDT:      return "WDT";
        case ESP_RST_BROWNOUT: return "BROWNOUT";
        default:               return "UNKNOWN";
    }
}

void setup() {
    Serial.begin(115200);
    delay(100);
    Serial.println();
    Serial.println("=== ESP-CCR controller M1 boot ===");
    Serial.printf("reset reason: %s\n", resetReasonName(esp_reset_reason()));
    // The first memory sample of this boot, taken before anything allocates:
    // `heapmin=` and `GET HEAP` answer from a sample from the first beat, not
    // from "never sampled". docs/REVIEW.md §1 P12.
    comms::heapwatch::sampleDevice();
#if defined(TEST_TWDT_PANIC) || defined(TEST_TWDT_MASKED)
    // The number the probe exists to produce, carried across the reset in
    // .noinit (see TwdtProbeRecord). Cleared after printing so a boot that did
    // NOT re-arm the probe cannot re-report an old interval.
    if (g_twdtProbe.magic == TWDTPROBE_MAGIC) {
        Serial.printf("TWDTPROBE: task_wdt expired %lu ms after the last fed loop "
                      "(stall->expiry interval, one clock, measured on the board)\n",
                      (unsigned long)(g_twdtProbe.expiredEspMs - g_twdtProbe.lastFeedEspMs));
        g_twdtProbe.magic = 0;
    }
#endif

    hudInit();

    // Decide boot state: fault record from the supervisor, or a watchdog /
    // brownout reset reason, forces SAFE.
    bool forceSafe = false;
    if (g_fault.magic == FAULT_MAGIC) {
        Serial.printf("PRIOR FAULT: code=%lu uptime=%lums esp=%s\n",
                      (unsigned long)g_fault.code,
                      (unsigned long)g_fault.uptimeMs,
                      resetReasonName(g_fault.espReason));
        forceSafe = true;
        g_fault.magic = 0; // one-shot
    }
    const uint32_t r = esp_reset_reason();
    if (r == ESP_RST_TASK_WDT || r == ESP_RST_INT_WDT || r == ESP_RST_WDT ||
        r == ESP_RST_BROWNOUT || r == ESP_RST_PANIC) {
        forceSafe = true;
    }

    // Task watchdog: the diagnostic layer. A registered task that stalls gets a
    // warning dump and, because panic is enabled, a reset whose reason is
    // TASK_WDT — which the boot path above reads and turns into SAFE mode. The
    // supervisor provides the deterministic reboot; this is the detector.
    //
    // THE 3 s IS THE TIMEOUT THE BOARD RUNS WITH, and that is a toolchain fact
    // rather than a code fact, so it is written down where the next reader can
    // check it instead of trusting a comment. The SDK env:esp32 compiles against
    // (arduino core 2.1.7, ESP-IDF v4.4-style — tools/sdk/esp32) defines
    // CONFIG_ESP_TASK_WDT, ..._PANIC and ..._TIMEOUT_S 5 in
    // qio_qspi/include/sdkconfig.h, and does NOT define CONFIG_ESP_TASK_WDT_INIT:
    // no header in that SDK reads the macro at all, so nothing boots a watchdog
    // before this line. Two independent checks, run on the tree 2026-11-27:
    //   * `nm -U` over every archive in tools/sdk/esp32/**/lib finds no
    //     reference to esp_task_wdt_init anywhere; firmware.map lists THIS
    //     object as the only puller of task_wdt.c.obj.
    //   * objdump of task_wdt.c.obj shows the already-initialised branch
    //     rewriting ctx->timeout and ctx->panic and re-arming the hardware
    //     (wdt_hal_disable/config_stage/enable) instead of returning early, so
    //     a second init RECONFIGURES rather than no-ops.
    // The stronger claim this bullet used to make — "no archive references
    // esp_task_wdt_init anywhere" — is too strong and was corrected on
    // 2026-11-27: libfreertos.a's port_common.c.obj DOES carry it as an
    // undefined symbol. What is true, and what matters, is about the linked
    // image: disassembling firmware.elf and searching for calls to
    // esp_task_wdt_init finds exactly one call site, inside setup(), which is
    // the line below. Nothing in the SDK's boot path runs first, so whatever
    // timeout the SDK's config declares, the timeout in force is the one this
    // call passes.
    //
    // What the SDK's 5 s decides is therefore NOTHING at all, and the sentence
    // this one replaces read the other way. The claim it carried — "5 s is the
    // interval the idle task (CPU0, CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0) is
    // subscribed with" — was checked on the tree 2026-11-27 and is wrong twice
    // over:
    //   * nothing in this SDK boots a watchdog before the line below, so there
    //     is no earlier interval for an idle subscription to have used;
    //   * esp_task_wdt_init in THIS build does not subscribe any idle task. The
    //     header sets CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0 to 1, but the
    //     prebuilt object that links does not consult it: objdump over the linked
    //     image's esp_task_wdt_init (0x400fc840..0x400fc957 in
    //     .pio/build/esp32/firmware.elf) references esp_intr_alloc and
    //     periph_module_enable and nothing else — no xTaskGetIdleTaskHandleForCPU
    //     (0x4008deec), no esp_task_wdt_add. The idle-hook machinery is there,
    //     but esp_task_wdt_add reaches it only when the handle passed IN is an
    //     idle handle, and every registration below passes NULL for a real task.
    // So the watchdog watches exactly the tasks that register, and a review
    // premised "the CPU0 idle task trips it when a pinned task hogs the core"
    // described a mechanism this firmware does not have.
    // A review premised "the framework already inits it at 5 s, so this call is
    // a no-op" was reading the v5.5 header of the OTHER installed platform
    // (arduino core 4.x, CONFIG_ESP_TASK_WDT_INIT=1, esp_task_wdt_config_t) —
    // not what this env builds. Two consequences of that reading, both avoided:
    // adding -DCONFIG_ESP_TASK_WDT_INIT=0 to build_flags would be a second
    // phantom (a macro nothing consults), and "fixing" this call to the v5
    // esp_task_wdt_config_t signature would not compile here.
    //
    // The result is checked, not discarded: an init that failed would leave the
    // detector off in silence, and then a stalled control task runs forever
    // instead of resetting into SAFE. It cannot fail today (first call, nothing
    // registered yet); the check is what stops that from becoming false without
    // anyone noticing. When this env moves to IDF v5 the call stops compiling —
    // which is the loud failure a phantom would have hidden.
    const esp_err_t wdtErr = esp_task_wdt_init(3, true);
    if (wdtErr != ESP_OK)
        Serial.printf("** TWDT init FAILED (%s): no task watchdog this boot — a stalled"
                      " sensor/hud/control/uart2 task will not be caught\n",
                      esp_err_to_name(wdtErr));
    else
        Serial.println(
#ifdef TEST_TWDT_PANIC
            // The announce names its subscriptions, so a probe build has to say
            // what it actually registered rather than repeat the shipping list:
            // a run that read "sensor, hud, control, uart2" here would be
            // measuring three tasks that are not watched.
            "TWDT: 3 s timeout, panic on  (registered: sensor ONLY — twdtmeasure probe)"
#elif defined(TEST_TWDT_MASKED)
            "TWDT: 3 s timeout, panic on  (registered: sensor, hud, control, uart2 — twdtmask probe)"
#else
            "TWDT: 3 s timeout, panic on  (registered: sensor, hud, control, uart2)"
#endif
        );

    g_ads.begin();
    // The pack divider's ADC range is set HERE, explicitly, because until today
    // nothing set it at all: the pin ran on the Arduino core's default 11 dB.
    // Metering the sense path (docs/REVIEW.md 1 P1, 2026-11-30) found the fault is
    // a CONSTANT at the pin with about 1 % of slope - 0.24 V in pack volts at every
    // voltage - while the resistors themselves meter at 11.01 against the 11.0
    // assumed. The range is part of that constant, and it was measured rather than
    // guessed: four metered points at each range, 11 dB = +27.0 mV, 6 dB =
    // +18.6 mV. 6 dB ships, because a 1S pack puts only 240-420 mV on this pin and
    // 11 dB's trustworthy region starts higher than that. 6 dB's linear region ends
    // near 1.45 V, well above the 418 mV the implausible ceiling sits at, so a
    // divider that falls open still reads out of band and is refused instead of
    // clipping into a pass. The correction itself lives in the threshold
    // (VBAT_SENSE_OPTIMISM_V): a ratio cannot cancel a constant, and `--vbat-fit`
    // reddens anyone who tries. VBAT_ADC_ATTEN_DB is the measurement knob
    // (env:esp32_adatten restores 11 dB for A/B). NOTE for VRAIL_SENSE boards: the
    // coil rail divider sits on 12 V, so a range chosen for the pack is not
    // automatically right for the rail - each divider needs its own attenuation.
#ifndef VBAT_ADC_ATTEN_DB
#define VBAT_ADC_ATTEN_DB ADC_6db
#endif
    analogSetPinAttenuation(PIN_VBAT_SENSE, VBAT_ADC_ATTEN_DB);
    // The range is compiled in, so the boot banner says which one ran: enum values
    // 0/1/2/3 are 0/2.5/6/11 dB. Printed as the enum's number, not a second string
    // that could disagree with the macro it describes.
    Serial.printf("sense: pack ADC on GPIO%u, attenuation enum %u (0=0dB 1=2.5dB "
                  "2=6dB 3=11dB)\n",
                  (unsigned)PIN_VBAT_SENSE, (unsigned)VBAT_ADC_ATTEN_DB);
    g_battery.begin();
    g_rail.begin();
#if PRESSURE_ENABLE
    g_pBus.begin();                // Wire1: 100 kHz, 50 ms cap, own pin pair
    g_depth.begin(millis());       // non-blocking; SensorTask keeps retrying
#endif

    // Boot order matters: NVS overlays the compile-time defaults, then ONE
    // applier pass (the same one the handset/web use mid-flight) puts the
    // numbers into the chain. A corrupt or schema-old NVS area falls back to
    // defaults silently — the boot log says what was loaded.
    const int loadedKeys = nvs::Store::load(g_settings);
    // A private struct: defaults, then the NVS overlay applied onto it, then ONE
    // publish. Nothing else has seen it during that pass, so the applier's
    // ordering clamps compare the injection walls the boot just set against the
    // numbers being written, not against a global another task is reading
    // (control/configbox.h).
    ctrl::Config cfg{};
    buildControlConfig(cfg);
    const uint8_t applyClamps = comms::applySettings(g_settings, cfg);
    // The Battery object's own floor follows the applied value. It has its copy
    // because it is Arduino-free and host-tested, but two thresholds for one
    // battery — the compile-time one behind HB's `batlow` and the HUD warning,
    // and the written one behind the alarm and pre-dive — is two answers to one
    // question, and a diver's `SET VBAT_MIN` used to move only one of them.
    g_battery.setMinVolts(cfg.alarms.vbatMin);
    ctrl::configPublish(cfg);   // before any task that reads it is created
    if (loadedKeys > 0) Serial.printf("settings: %d keys from NVS\n", loadedKeys);
    if (applyClamps != comms::CLAMP_NONE) {
        // A stored combination can be legal per key and inverted together, and
        // the registry keeps what the diver typed — so `GET GF_LOW` will answer
        // the number he set while the chain runs the clamped one. The names are
        // printed instead of a mask for exactly that reason: a boot log that
        // says "clamped" without saying which is a boot log nobody acts on.
        // The same mask goes to the handset as `E,<t>,19,<mask>`: ControlTask
        // drains this latch on its first cycle, so a client that connects to a
        // board booted from inverted NVS learns it on the wire, not only in a
        // boot line printed before the port existed.
        g_clampPending.fetch_or(applyClamps, std::memory_order_relaxed);
        char names[64];
        comms::clampList(applyClamps, names, sizeof names);
        Serial.printf("settings: CLAMPED %s — ordering enforced over what was stored\n",
                      names);
    }
#ifdef BENCH_AIRFLOOR_SEED
    // §1 P19 bench probe (2026-12-10, env `esp32_airfloorseed`): the FLOOR half of the
    // stored-air-point verdict is the one refusal this bench had never seen on metal,
    // and NO command can reach it — the commit path (control/calibration.cpp) refuses
    // to write a point whose fitted cells sit under `CELL_AIR_MIN_COUNTS`, so a
    // sub-floor record can only arrive from a fault or a foreign writer. This env
    // plants one deliberately so the very next line — the shipping load path, not a
    // line of it modified — has to reject it in words.
    //
    // The numbers are chosen so the FLOOR verdict is the one that fires: `640` counts
    // is positive, finite and well under the 1152-count floor, and `airBar` is a valid
    // reference, so the RANGE rule (corrupt record) must NOT outrank it. `mask` 0b111
    // covers every fitted cell, so MASK must not outrank it either.
    //
    // Bench-only by construction: the shipping env never defines the flag, the seed
    // value lives in platformio.ini and never in defaults.h, and the leg erases the
    // record and re-measures the bench's real point the same day (AGENTS.md rule 5).
    {
        cal::AirPoint bad;
        bad.mask = 0b111;
        for (int i = 0; i < 3; i++) bad.raw[i] = static_cast<float>(BENCH_AIRFLOOR_SEED);
        bad.airBar = 1.013f;
        const bool wrote = comms::calstore::saveAirPoint(bad);
        char floorbuf[16];
        Serial.printf("cal air: BENCH SEED %s — %d counts on all three cells, mask %03o "
                      "(the floor is %s counts): the load line below must reject it\n",
                      wrote ? "WRITTEN to flash" : "WRITE FAILED",
                      static_cast<int>(BENCH_AIRFLOOR_SEED),
                      static_cast<unsigned>(bad.mask),
                      numfmt::fixed(floorbuf, sizeof(floorbuf), CELL_AIR_MIN_COUNTS, 0));
    }
#endif
    seedCellCal();
    loadStoredAirCal(cfg);   // overlay the stored air point, or say in words why not
    g_loop = new (std::nothrow) ctrl::Loop(cfg);
    if (g_loop == nullptr) {
        // No control chain, no injection: the pin is never taken over.
        Serial.println("** FATAL: control chain allocation failed — SAFE");
        forceSafe = true;
    }

    if (forceSafe) {
        setSystemState(HudState::SAFE);   // solenoid pin stays INPUT_PULLDOWN
        hudSetError(ErrLevel::HARD);
        Serial.println("** SAFE MODE: acknowledge over the handset link (ACK) or power-cycle after fix");
        Serial.println("**   solenoid pin left failsafe-high-impedance, no control task");
    } else {
        setSystemState(HudState::STANDBY);
        char bs1[16], bs2[16], bs3[16], bs4[16], bwall[16], bcut[16];
        Serial.printf("control: SP=%s/%s/%s/%s cells=%d%d%d wall=%s cutoff=%s "
                      "duty=%u%% pulse=%ums warmup=%us%s\n",
                      numfmt::fixed(bs1, sizeof(bs1), cfg.sp.sp[0], 2),
                      numfmt::fixed(bs2, sizeof(bs2), cfg.sp.sp[1], 2),
                      numfmt::fixed(bs3, sizeof(bs3), cfg.sp.sp[2], 2),
                      numfmt::fixed(bs4, sizeof(bs4), cfg.sp.sp[3], 2),
                      (cfg.presentMask >> 0) & 1, (cfg.presentMask >> 1) & 1,
                      (cfg.presentMask >> 2) & 1,
                      numfmt::fixed(bwall, sizeof(bwall), cfg.inj.highWallBar, 2),
                      numfmt::fixed(bcut, sizeof(bcut), cfg.inj.cutoffBar, 2),
                      (unsigned)cfg.inj.maxDutyPct, (unsigned)cfg.inj.pulseMs,
                      (unsigned)(cfg.predive.warmupMs / 1000),
                      g_cellCal[0].hasAir ? "" : "  [CELLS UNCALIBRATED: run CAL AIR]");
    }

    // The rail verdict announced at every boot, in plain words, because the
    // absence of a complaint about the 12 V the valve runs on must never be read
    // as evidence it was checked (docs/REVIEW.md 1 P9). One line either way: the
    // judged build says what it judges, the un-judged build says that out loud.
#if VRAIL_SENSE
    Serial.println("rail: coil rail IS sensed at GPIO39, as a FIRE WITNESS: every commanded "
                   "drive window must bring the node up to the pull-in line (VRAIL_FIRE_MIN_MV "
                   "at the pin). An idle node reads 0 V here BY DESIGN - the boost is fed "
                   "through the injection relay - so no verdict is taken between pulses.");
#else
    Serial.println("rail: coil rail NOT SENSED (VRAIL_SENSE=0, no divider fitted): "
                   "no check here has looked at the 12 V the valve runs on");
#endif

    TaskHandle_t hSensor = nullptr, hHud = nullptr, hSup = nullptr, hControl = nullptr;
    xTaskCreatePinnedToCore(sensorTask,    "sensor",     4096, nullptr, 24, &hSensor, 0);
    xTaskCreatePinnedToCore(hudTask,       "hud",   TASK_STACK_HUD_BYTES, nullptr, 10, &hHud, 1);
    xTaskCreatePinnedToCore(supervisorTask,"supervisor", 3072, nullptr, 25, &hSup, 0);
    BOOTSTACK_CREATOR("sensor", 4096, hSensor != nullptr);
    BOOTSTACK_CREATOR("hud", TASK_STACK_HUD_BYTES, hHud != nullptr);
    BOOTSTACK_CREATOR("supervisor", 3072, hSup != nullptr);
    // The controller owns the valve, so it is created last and only when the
    // boot is clean: SAFE mode never starts it, and the pin stays pulled down.
    if (!forceSafe) {
        xTaskCreatePinnedToCore(controlTask, "control", TASK_STACK_CONTROL_BYTES,
                                nullptr, 22, &hControl, 1);
        BOOTSTACK_CREATOR("control", TASK_STACK_CONTROL_BYTES, hControl != nullptr);
    } else {
        g_controlRunning = false;
    }

    // The handset and web session ride on the chain: no chain, no session.
    // SAFE mode keeps the WEB offline deliberately — a board that just
    // watchdog-reset must not be accepting DIVE START from a phone before
    // anyone knows why it reset. The handset link, though, comes up with the
    // router locked out to everything but ACK: the diver needs a way to
    // acknowledge (ACK restarts the machine clean, no housing to open), and the
    // downlink is still worth watching because the sensor task is alive and the
    // T, line says SAFE. Anything other than ACK is refused with the truth,
    // "ERR safe mode". One session object, and both transports are started over
    // it, so there is no way to end up with a handset that enforces one set of
    // rules and a browser that enforces another.
    if (forceSafe) {
        if (g_loop != nullptr) {
            if (comms::initSession(*g_loop, g_settings, g_bridgeTel, g_bridgeEvents)) {
                comms::session().setHist(&g_cellHist);
                comms::session().setCalAir(&g_calAirStatus);
                comms::session().setCalO2(&g_calO2Status);
                comms::session().setDepthSource(&g_depthSrc);
                comms::session().setSafeLockout(true);
                if (!comms::startUart2Task())
                    Serial.println("** SAFE MODE: handset offline — power-cycle to clear");
                else
                    Serial.println("** SAFE MODE: handset link up, ACK only; web AP offline");
            } else {
                Serial.println("** SAFE MODE: session failed — handset offline, power-cycle to clear");
            }
        } else {
            Serial.println("** SAFE MODE: no control chain — handset and web offline");
        }
    } else if (!comms::initSession(*g_loop, g_settings, g_bridgeTel, g_bridgeEvents)) {
        Serial.println("** session NOT initialised: handset and web offline (control still runs)");
    } else {
        comms::session().setHist(&g_cellHist);   // GET HIST over either client
        comms::session().setCalAir(&g_calAirStatus);   // GET CALAIR: ControlTask's verdict
        comms::session().setCalO2(&g_calO2Status);     // GET CALO2: the same, for the span point
        comms::session().setDepthSource(&g_depthSrc);  // GET DS: SensorTask owns the slot
        if (!comms::startUart2Task())
            Serial.println("** uart2 session NOT started (task create failed)");
        if (!comms::web::start())
            Serial.println("** web AP failed to start: the controller still dives");
    }

    // GET SCHEMA is what a handset or the web page uses to put min/max on its
    // inputs, so a truncated listing is a real fault, not a cosmetic one: it is
    // reported at boot where the bench can see it. (Rendered by Session::begin;
    // see cmd_router.cpp for why it is never rendered on demand.)
    // The dive log gets its own boot line because the alternative is a silent
    // lie: with the filesystem mounted only by DIVE START, a browser's Dives tab
    // and `LOG LIST` on the handset both said "no dives" after every boot,
    // whether the ten files were on flash or not. `used=`/`total=` is the part
    // that separates an empty log from one the filesystem could not read: a
    // LittleFS mount that fails is formatted by begin(), and that is the one
    // thing about this filesystem a diver must never learn after the dive.
    char logNote[72];
    // Before the banner, and before anything can start a dive: a clock carried
    // across a reset is adopted only if its magic and range hold (a battery pull
    // leaves plausible-looking garbage in that memory).
    comms::clockBootRestore();
    char clockNote[96];
    comms::clockBootText(clockNote, sizeof(clockNote));

    const int logDives = comms::diveLogBoot(logNote, sizeof(logNote));
    if (logDives < 0)
        Serial.printf("log: ** LittleFS %s — dives will not be recorded\n", logNote);
    else {
        // `seq a..b` is the eviction evidence. A full FIFO always lists ten
        // dives, so the count alone cannot say whether the newest dive survived:
        // on 2026-11-24 it did not, and nothing on the console said so (PLAN 16).
        char seqTxt[32] = "";
        uint32_t seqLo = 0, seqHi = 0;
        if (logDives > 0 && comms::diveLogSeqRange(seqLo, seqHi))
            snprintf(seqTxt, sizeof(seqTxt), ", seq %lu..%lu",
                     (unsigned long)seqLo, (unsigned long)seqHi);
        else if (logDives > 0)
            snprintf(seqTxt, sizeof(seqTxt), ", seq n/a");   // dives predate the field
        Serial.printf("log: LittleFS mounted, %d dive%s%s, used %lu of %lu bytes%s%s\n",
                      logDives, logDives == 1 ? "" : "s", seqTxt,
                      comms::diveLogUsedBytes(), comms::diveLogTotalBytes(),
                      logNote[0] ? " ** " : "", logNote[0] ? logNote : "");
    }

    // The surface log (calibration + pre-dive records). It gets its own line even
    // when it is empty, because "no records" and "cannot read the records" are
    // different facts and a silence looks like the first one. The seq range is the
    // capacity evidence: 256 records at seq 41..300 says 44 were shed, 1..256 says
    // nothing was (the same reasoning as the dive FIFO's `seq a..b`).
    uint32_t surfLo = 0, surfHi = 0;
    const int surfRecords = comms::surfaceLogBoot(surfLo, surfHi);
    if (surfRecords < 0)
        Serial.println("surface: ** /surface.bin will not read — surface history at risk");
    else if (surfRecords == 0)
        Serial.println("surface: no records yet (GET /surface.csv will be empty)");
    else
        Serial.printf("surface: %d record%s, seq %lu..%lu\n", surfRecords,
                      surfRecords == 1 ? "" : "s",
                      (unsigned long)surfLo, (unsigned long)surfHi);

    Serial.printf("clock: %s\n", clockNote);

    // Dive continuity (H1): the record that carries a diver's tissues across a
    // power cycle. It gets its own line for the same reason the two above do —
    // "no record", "a record that does not decode" and "the store will not read"
    // are three different facts, and all three currently look like silence. The
    // difference matters more here than anywhere else on this banner: the first
    // means the next dive starts from clean tissues legitimately, the other two
    // mean it starts from clean tissues because the machine LOST the answer.
    // After surfaceLogBoot(), because that is what mounts LittleFS.
    char contNote[192];
    const int contRec = comms::continuityBoot(*g_loop, comms::clockEpoch(),
                                              contNote, sizeof(contNote));
    if (contRec < 0)
        Serial.printf("continuity: ** %s\n", contNote);
    else
        Serial.printf("continuity: %s\n", contNote);
    if (contRec >= 0)
        Serial.println("continuity: the next DIVE START seeds from that record; "
                       "ceiling, NDL and the schedule are recomputed from it under "
                       "the CURRENT gradient factors");

    size_t schemaKeys = 0;
    settings::Registry::definitions(schemaKeys);
    const size_t schemaBytes = comms::schemaLen();
    Serial.printf("schema: %u keys, %u bytes", (unsigned)schemaKeys, (unsigned)schemaBytes);
    if (schemaBytes == 0)
        Serial.printf("  ** NOT AVAILABLE: will not fit %u bytes, GET SCHEMA will refuse\n",
                      (unsigned)comms::CommandRouter::MAX_SCHEMA);
    else
        Serial.println();
}

// Console word for the radio policy's hold cause. Words, not numbers: this
// line is what a bench log and a troubleshooting diver read, and "down (3)"
// answers nothing. The numbers stay on GET WIFI, where a client switches.
static const char* wifiHoldWord(uint8_t h) {
    switch (h) {
        case comms::CommandRouter::WH_DIVER: return "diver's WIFI OFF";
        case comms::CommandRouter::WH_DIVE:  return "dive in progress";
        case comms::CommandRouter::WH_DEPTH: return "depth";
        case comms::CommandRouter::WH_IDLE:  return "idle: no station for WIFI_IDLE_MIN";
        default:                             return "clear";
    }
}

void loop() {
    // The radio comes up and down HERE, not in the task that answered the
    // command: wifi teardown is slow and races the driver's own worker
    // (comms::web::setRadio). 250 ms tick, not 1 s, because this loop is what
    // applies that deferred change, and the reason the radio comes down at DIVE
    // START (PLAN 9: milliamps, and an antenna on the loop) is defeated if the
    // request can sit pending for a second. Polling here costs a wake-up, and
    // loopTask is the only task on this machine with nothing else to do.
    for (int tick = 0; tick < 4; ++tick) {
        stackwatch::sample(stackwatch::SLOT_LOOP);
        if (comms::web::radioPending()) {
            vTaskDelay(pdMS_TO_TICKS(50));   // let the command path finish first
            comms::web::serviceRadio();
            break;                            // re-phase the tick after a teardown
        }

        // Radio policy: the depth/idle decisions (comms::CommandRouter::
        // wifiTick — off past WIFI_OFF_DEPTH, back below WIFI_ON_DEPTH after
        // WIFI_ON_HOLD_S, off after WIFI_IDLE_MIN idle minutes). They run
        // HERE because loopTask is the task the radio physically obeys, and
        // they take the session lock, which serializes them with every
        // command. Depth arrives with its used flag — the same flag GET DS
        // publishes — so a HELD depth (the used=0 case) can neither drop
        // the radio nor bring it back: stale input freezes the latch rather
        // than inventing a transition. loopTask waiting on a long LOG EXPORT
        // to release the lock delays a radio decision by that export, never
        // anything with a diver's breath on it.
        const int wc = comms::session().wifiTick(millis(), g_depthSrc.used,
                                                 g_depthM,
                                                 comms::web::stationCount());
        if (wc) {
            comms::web::setRadio(comms::session().wifiRadioWanted());
            Serial.printf("wifi: radio %s (%s)\n",
                          comms::session().wifiRadioWanted() ? "up" : "down",
                          wifiHoldWord(comms::session().wifiHoldCause()));
        }
        vTaskDelay(pdMS_TO_TICKS(250));
    }
}
