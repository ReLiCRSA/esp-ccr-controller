// ============================================================================
// bootstack.cpp — the §1 P21 probe's device half, and nothing else.
//
// Everything this file does needs the chip (FreeRTOS watermarks, the console,
// the heap sampler), so it is compiled ONLY under -DBOOTSTACK
// (env:esp32_bootstack). The decision table it prints from is
// `bootstack::step()` in the header — pure, and graded on the host by
// test/test_bootstack, which calls THAT function rather than a copy of it.
// With BOOTSTACK undefined this file is an empty translation unit, which is how
// the shipping image stays free of the probe while the header's no-op macros
// keep main.cpp's call sites compiling unchanged.
// ============================================================================
#include "util/bootstack.h"

#ifdef BOOTSTACK

#include <Arduino.h>
#include <esp_system.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include <cstdio>

#include "comms/heapwatch.h"
#include "config/defaults.h"   // TASK_STACK_CONTROL_BYTES: the same number the
                               // create site asks xTaskCreate for

namespace bootstack {
namespace {

Stair g;
Deep g_deep;
char g_tag[24] = "init";
uint32_t g_cyc = 0;
bool g_started = false;
uintptr_t g_anchor = 0;        // shallowest frame this probe ever takes
long g_alloc = 0;              // control task's allocation, as requested
const char* g_deep_how = "none";
TaskHandle_t g_control = nullptr;   // only THIS task's frames are comparable
uint32_t g_deep_skip = 0;      // deep() calls made by other tasks, dropped

}  // namespace

void begin() {
    g = Stair{};
    g_deep = Deep{};
    g_cyc = 0;
    g_started = true;
    g_control = xTaskGetCurrentTaskHandle();
    g_deep_skip = 0;
    // The frame scale has to come from somewhere the vendor does not hand us:
    // this core compiles neither vTaskGetInfo nor uxTaskGetSystemState
    // (configUSE_TRACE_FACILITY=0; checked 2026-12-10 with
    // `nm --defined-only .../sdk/esp32/lib/libfreertos.a`, where the only
    // stack-symbol present is uxTaskGetStackHighWaterMark). So the anchor is one
    // REAL frame — this function's, taken from the first statement of
    // controlTask — and every other site is measured downward from it. The
    // cross-check that keeps the anchor honest is printed here: the watermark at
    // this instant says how deep the task has already been, and the difference
    // between that and this anchor is the entry-frame overhead. Overhead above a
    // few hundred bytes means the anchor does not belong to this task's stack,
    // and tools/bench_bootstack.py reddens that.
    volatile uintptr_t here = reinterpret_cast<uintptr_t>(&here);
    g_anchor = here;
    g_alloc = static_cast<long>(TASK_STACK_CONTROL_BYTES);
    // ESP-IDF's uxTaskGetStackHighWaterMark() answers in BYTES — that is why the
    // staircase's `hwm=` matches HB's `stk=` to the byte — so no word scaling.
    const long used_now = static_cast<long>(g_alloc) -
        static_cast<long>(uxTaskGetStackHighWaterMark(NULL));
    g_deep_how = "controlTask-anchor";
    Serial.printf("BOOTSTACK probe: control-task stack attribution (-DBOOTSTACK; "
                  "not a dive image). Each drop of the watermark is printed with "
                  "the activity tag that was current. anchor=0x%08lx alloc=%ld B "
                  "anchor_src=%s anchor_join=%ld B join_tol=%lu\n",
                  (unsigned long)g_anchor, g_alloc, g_deep_how, used_now,
                  (unsigned long)DEEP_JOIN_TOL);
    // The anchor's own sample, so the entry overhead is a MEASURED number in the
    // same units as every later frame, not a value assumed by the grader.
    deep("probe:anchor");
}

void setActivity(const char* tag) {
    snprintf(g_tag, sizeof g_tag, "%s", tag ? tag : "?");
}

void deep(const char* tag, bool force) {
    if (!g_started) return;
    // Only the control task's frames share the scale anchored at begin(). A
    // sample from another task would be a real frame at a meaningless depth, so
    // it is dropped and COUNTED: the staircase line prints `deepskip=`, and a leg
    // that instrumented a helper every task calls (numfmt is exactly that) can
    // see how much of its traffic was never comparable.
    if (xTaskGetCurrentTaskHandle() != g_control) { ++g_deep_skip; return; }
    // The address is THIS function's frame, a constant distance below the frame
    // of whoever called the macro. That constant is the same on every line, so
    // sites stay comparable to each other; the printed `gap` is how much deeper
    // the chain went than this instrumented site — the probe's own frame plus any
    // frame this tree does not instrument (Arduino Print, newlib, Preferences).
    volatile uintptr_t site = reinterpret_cast<uintptr_t>(&site);
    const long used = static_cast<long>(g_anchor) - static_cast<long>(site);
    const long floor_used = g_alloc -
        static_cast<long>(uxTaskGetStackHighWaterMark(NULL));
    const DeepLine l = deepStep(g_deep, used, floor_used, g_alloc, tag);
    if (!l.print && !force) return;
    Serial.printf("BOOTSTACK-DEEP t=%lu cyc=%lu site=%s used=%ld floor_used=%ld "
                  "gap=%ld%s%s%s%s\n",
                  (unsigned long)millis(), (unsigned long)g_cyc, l.tag,
                  l.usedAt, l.floorUsed, l.gap,
                  l.improved ? " NEW" : "",
                  l.door ? " DOOR" : "",
                  force ? " ENTRY" : "",
                  l.violation ? " BAD-PROBE-LIES" : "");
}

void noteCreator(const char* name, uint32_t stackBytes, bool ok) {
    Serial.printf("BOOTSTACK-creator name=%s stack=%lu ok=%d heap=%lu\n",
                  name ? name : "?", (unsigned long)stackBytes, ok ? 1 : 0,
                  (unsigned long)esp_get_free_heap_size());
}

void beat() {
    if (!g_started) return;
    ++g_cyc;
    // The cycle top is the baseline every instrumented site is compared against, so
    // it is sampled too — under a `beat:` prefix, so the grader can tell a baseline
    // sample from a frame inside one of P21's three deep branches.
    char top[32];
    snprintf(top, sizeof top, "beat:%s", g_tag);
    deep(top);
    // Self-sampling costs frames of ITS OWN on the task being measured; keeping
    // it to one call per cycle bounds that to a constant the same on every line,
    // so the staircase's STEPS stay attributable.
    const StairLine l = step(g, static_cast<uint32_t>(uxTaskGetStackHighWaterMark(NULL)),
                             g_cyc);
    if (!l.print) return;
    comms::heapwatch::sampleDevice();
    const comms::heapwatch::Snapshot mem = comms::heapwatch::snapshot();
    Serial.printf("BOOTSTACK t=%lu cyc=%lu tag=%s hwm=%lu heap=%lu deepskip=%lu%s%s%s\n",
                  (unsigned long)millis(), (unsigned long)g_cyc, g_tag,
                  (unsigned long)l.shown, (unsigned long)mem.freeHeap,
                  (unsigned long)g_deep_skip,
                  l.drop ? " DROP" : "", l.mile ? " MILE" : "",
                  l.rise ? " RISE-PROBE-LIES" : "");
}

}  // namespace bootstack

#endif  // BOOTSTACK
