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

namespace bootstack {
namespace {

Stair g;
char g_tag[24] = "init";
uint32_t g_cyc = 0;
bool g_started = false;

}  // namespace

void begin() {
    g = Stair{};
    g_cyc = 0;
    g_started = true;
    Serial.println("BOOTSTACK probe: control-task stack attribution "
                   "(-DBOOTSTACK; not a dive image). Each drop of the watermark "
                   "is printed with the activity tag that was current.");
}

void setActivity(const char* tag) {
    snprintf(g_tag, sizeof g_tag, "%s", tag ? tag : "?");
}

void noteCreator(const char* name, uint32_t stackBytes, bool ok) {
    Serial.printf("BOOTSTACK-creator name=%s stack=%lu ok=%d heap=%lu\n",
                  name ? name : "?", (unsigned long)stackBytes, ok ? 1 : 0,
                  (unsigned long)esp_get_free_heap_size());
}

void beat() {
    if (!g_started) return;
    ++g_cyc;
    // Self-sampling costs frames of ITS OWN on the task being measured; keeping
    // it to one call per cycle bounds that to a constant the same on every line,
    // so the staircase's STEPS stay attributable.
    const StairLine l = step(g, static_cast<uint32_t>(uxTaskGetStackHighWaterMark(NULL)),
                             g_cyc);
    if (!l.print) return;
    comms::heapwatch::sampleDevice();
    const comms::heapwatch::Snapshot mem = comms::heapwatch::snapshot();
    Serial.printf("BOOTSTACK t=%lu cyc=%lu tag=%s hwm=%lu heap=%lu%s%s%s\n",
                  (unsigned long)millis(), (unsigned long)g_cyc, g_tag,
                  (unsigned long)l.shown, (unsigned long)mem.freeHeap,
                  l.drop ? " DROP" : "", l.mile ? " MILE" : "",
                  l.rise ? " RISE-PROBE-LIES" : "");
}

}  // namespace bootstack

#endif  // BOOTSTACK
