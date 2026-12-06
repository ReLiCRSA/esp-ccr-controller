// ============================================================================
// cycleprobe.cpp — the §1 P22 probe's device half, and nothing else.
//
// Everything here needs the chip (esp_timer, the console), so it is compiled
// ONLY under -DCYCLEPROBE (env:esp32_cycleprobe). The decision table it prints
// from — mark()/step() — lives in the header, is pure, and is graded on the host
// by test/test_cycleprobe, which calls THAT code rather than a copy of it. With
// CYCLEPROBE undefined this file is an empty translation unit, which is how the
// shipping image stays free of the probe while the header's no-op macros keep
// main.cpp's call sites compiling unchanged.
//
// The line it prints is one per iteration worth explaining:
//
//   CYCLEPROBE it=137 span=662ms attr=180ms unattr=482ms top: \
//       cycle:publish+log=150ms predive:record+console=30ms
//
// `attr` is the sum of the named brackets inside that iteration, `unattr` is the
// rest — the head before the first ACT and the tail after the last. That split is
// the whole point: a stretch with a name is a call to fix, a stretch without one
// is scheduling, and the two have different remedies.
//
// This build prints on the task it measures, so the print is itself time inside a
// bracket: every printed iteration opens `cycle:probe-print` BEFORE printing, so
// the probe's own cost is named instead of landing on whichever firmware region
// happened to be open. tools/bench_cycleprobe.py quotes that region apart for the
// same reason.
// ============================================================================
#include "util/cycleprobe.h"

#ifdef CYCLEPROBE

#include <Arduino.h>
#include <esp_timer.h>

#include <cstdio>

namespace cycleprobe {
namespace {

Trace g;
bool g_started = false;
uint64_t g_iterStartUs = 0;   // this probe's own copy of the iteration start
TaskHandle_t g_measured = nullptr;  // the task begin() ran on: the measured one

}  // namespace

void begin() {
    g = Trace{};
    g_started = false;
    g_iterStartUs = 0;
    // The measured task is whoever started the probe. Everything else that
    // reaches act() is FOREIGN work and must not be attributed to a control
    // iteration: the 2026-12-06 storage ruling moved the surface store's LittleFS
    // commit to HudTask, and those `surf:store-*` brackets run there now. Without
    // this filter a HudTask compaction would be charged to whichever control
    // iteration happened to be open, which is precisely the lie this probe exists
    // to prevent (§1 P22).
    g_measured = xTaskGetCurrentTaskHandle();
    // The banner states what this build does with another task's tags, so a
    // capture knows its own vintage: tools/bench_cycleprobe.py grades the
    // store-bracket rule only against a build that claims the filter, and the
    // pre-split captures this repo cites (2026-12-05, §1 P25 Leg 1) stay green.
    Serial.println("CYCLEPROBE: control-iteration time attribution (-DCYCLEPROBE; "
                   "NOT a dive image: this prints on the task it measures). "
                   "span = iteration start to start, the same quantity HB calls "
                   "worst=; attr = inside named brackets; unattr = not running. "
                   "Tags from another task are counted, never attributed.");
}

void act(const char* tag) {
    if (!g_started) return;
    if (xTaskGetCurrentTaskHandle() != g_measured) {
        // Counted, never attributed: a probe that ignores work has to say it did.
        // `step()` publishes the count as `foreign=` on the iteration line.
        g.foreign++;
        return;
    }
    mark(g, tag, static_cast<uint64_t>(esp_timer_get_time()));
}

void iterationBoundary() {
    if (!g_started) {
        // The first boundary seen is the start of the first measured iteration;
        // there is nothing to close yet.
        g_iterStartUs = static_cast<uint64_t>(esp_timer_get_time());
        g_started = true;
        return;
    }
    const uint64_t now = static_cast<uint64_t>(esp_timer_get_time());
    const Report rep = step(g, now, g_iterStartUs);
    g_iterStartUs = now;

    if (rep.foreign) {
        // Printed BEFORE the print gate, because it is not an attribution: it is
        // the probe saying what it deliberately did NOT attribute. A tag that ran
        // on another task is not this task's time, and the split of 2026-12-06
        // (§1 P22, owner ruling B) put the surface store's brackets on HudTask —
        // so this line is how a bench SEES the split working instead of trusting
        // that it did.
        Serial.printf("CYCLEPROBE-FOREIGN it=%lu: %lu tag(s) ran on a task other than the "
                      "measured one; their time is not attributed here and is not this "
                      "task's to explain\n",
                      (unsigned long)rep.iter, (unsigned long)rep.foreign);
    }

    // This build prints on the task it measures, so the print itself is time this
    // task spends inside a bracket. Opening a named bracket BEFORE printing keeps
    // the probe's own cost out of whichever firmware region happened to be open —
    // without it, every printed iteration would blame its print on the region that
    // ends the cycle, which is exactly the mistake this probe exists to avoid.
    if (rep.print) mark(g, "cycle:probe-print", static_cast<uint64_t>(esp_timer_get_time()));
    else return;
    if (rep.clockBad) {
        // Never absorbed: a boundary that moved backwards, or brackets that sum
        // past the span, mean every number on this line is worthless. Say so.
        Serial.printf("CYCLEPROBE-VIOLATION it=%lu span=%luus: a clock boundary moved "
                      "backwards or the brackets exceed the span — this probe is lying, "
                      "its attributions cannot be used\n",
                      (unsigned long)rep.iter, (unsigned long)rep.spanMs);
    }
    if (rep.tableFull) {
        Serial.printf("CYCLEPROBE-VIOLATION it=%lu: the region table is full (%d slots) — "
                      "a tag arrived with nowhere to go, so some time is unattributed "
                      "rather than mis-attributed\n",
                      (unsigned long)rep.iter, kMaxRegions);
    }
    if (rep.nameBad) {
        Serial.printf("CYCLEPROBE-VIOLATION it=%lu: a region tag is longer than %d chars — "
                      "refused, not truncated, so its time is unattributed\\n",
                      (unsigned long)rep.iter, kNameLen);
    }
    if (rep.clockBad || rep.tableFull || rep.nameBad) return;

    char tops[240];
    int o = 0;
    for (int i = 0; i < rep.topN; ++i) {
        const Region& r = g.r[rep.topIdx[i]];
        // snprintf's return is what it WOULD have written, so it must be checked
        // before it is added to the offset — a naive `o +=` walks off the buffer.
        // The NUMBER comes from the report, not the table: step() has already
        // zeroed the per-iteration totals by the time this prints.
        const int w = std::snprintf(tops + o, sizeof tops - o, "%s%s=%lums",
                                    i ? " " : "", r.name,
                                    (unsigned long)(rep.topUs[i] / 1000u));
        if (w < 0 || static_cast<size_t>(w) >= sizeof tops - o) break;
        o += w;
    }
    tops[o] = '\0';
    Serial.printf("CYCLEPROBE%s it=%lu span=%lums attr=%lums unattr=%lums top: %s\n",
                  rep.newWorst ? "*" : "",   // * marks the boot's record span
                  (unsigned long)rep.iter, (unsigned long)rep.spanMs,
                  (unsigned long)rep.attributedMs, (unsigned long)rep.unattributedMs,
                  tops);
}

}  // namespace cycleprobe

#endif  // CYCLEPROBE
