// ============================================================================
// uart2_task.cpp — the Serial2 shim for the handset (PIN_UART_H_TX/RX, 115200).
//
// All protocol behaviour lives in comms::Session / UartLink / CommandRouter
// (host-tested); all hardware side effects live in session_wiring.cpp. This
// file moves bytes and nothing else: it feeds them to proto::LineReader (the
// length cap and the overflow rule, host-tested), runs the periodic downlink,
// and feeds the watchdog.
//
// Hang rules for this task: the read never blocks past the stream timeout, an
// overlong burst gets one ERR and its whole line is dropped (no echo storm, no
// unbounded buffer, no truncated command executed), the published command-rate
// limit (proto::CommandRateGate, P28 ruling 2026-12-08) drops over-limit
// commands before they reach the router, and the watchdog is fed once per pump
// AND once per completed command line. The per-line feed (util/wdtfeed.h,
// review M-1's rule: a feed AFTER finished work is evidence) landed because
// §1 P28's metal witness showed the once-per-pump feed alone mistook a
// busy-but-progressing drain loop for a hang: this loop digests every arrived
// byte before the pump-end feed, so an intake faster than the bridge crossed
// the 3 s budget inside one never-draining pump. One command still does not
// get to skip a budget either: `LOG EXPORT` streams the whole dive through the
// sink below, and the link feeds from inside that row loop as each row reaches
// the wire (review M-1). Neither feed is a way to survive a hang: if Serial2
// wedges, or one command wedges, the feeds stop being reached, and this task
// dies into the supervisor's SAFE policy — logging dies before control, never
// the other way round.
// ============================================================================
#include "uart2_task.h"

#include <Arduino.h>
#include <esp_task_wdt.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include <cstdio>

#include "comms/session.h"
#include "util/stackwatch.h"
#include "util/wdtfeed.h"   // per-command feeds: the P28 pump-batch fix (review M-1 pattern)
#include "util/bootstack.h"   // §1 P21 probe; compiles to nothing unless -DBOOTSTACK
#include "comms/uart_proto.h"
#include "config/pins.h"

namespace comms {

namespace {

void sinkWrite(const char* line, void*) { Serial2.print(line); }

void uart2Task(void*) {
#ifdef TEST_TWDT_PANIC
    // Bench-only (env:esp32_twdtmeasure): NOT subscribed, so the handset task's
    // feed cannot re-arm the single hardware timer for the stalled sensor task.
#else
    esp_task_wdt_add(NULL);
#endif
    Serial2.begin(115200, SERIAL_8N1, PIN_UART_H_RX, PIN_UART_H_TX);
    Serial2.setTimeout(20);   // read() never blocks longer than this

    if (!session().ready()) {   // no chain: nothing to talk to
        Serial.println("** uart2 session not initialised");
        esp_task_wdt_delete(NULL);
        vTaskDelete(NULL);
        return;
    }

    proto::LineReader rx;
    proto::CommandRateGate rxGate;   // P28 ruling 2026-12-08: the published
                                     // command-rate limit, enforced here before
                                     // the line can reach the router at all

    for (;;) {
        while (Serial2.available()) {
            const int c = Serial2.read();
            if (c < 0) break;
            // Line assembly is proto::LineReader (host-tested): an over-long
            // line is dropped WHOLE, so a truncated command can never reach the
            // router. See PLAN 16 and test_uart_proto's overflow cases.
            switch (rx.push(c, millis())) {
                case proto::LineReader::Out::LINE:
                    // Rate verdict first, host-tested in test_rategate: an
                    // over-limit command is dropped UNEXECUTED — it never
                    // reaches the router, the store door, or the flash. The
                    // notice is the first drop of each 2 s window only.
                    switch (rxGate.admit(millis())) {
                        case proto::CommandRateGate::Verdict::EXECUTE:
                            session().handleLine(rx.line(), millis(), sinkWrite, nullptr);
                            break;
                        case proto::CommandRateGate::Verdict::DROP_NOTICE:
                            Serial2.print(rxGate.notice());
                            break;
                        case proto::CommandRateGate::Verdict::DROP:
                        default:
                            break;
                    }
                    // §1 P28 metal witness 2026-12-08: the crash shape was the
                    // PUMP BATCH — this inner loop digests every arrived byte
                    // between the once-per-pump feeds, so an intake faster than
                    // the bridge (a dive edge + a handset flood) crosses the
                    // 3 s budget inside one never-draining pump. A completed
                    // command line is exactly the unit of work util/wdtfeed.h
                    // is for (review M-1, the export rows): feed AFTER it, so
                    // backlog costs the diver latency, never a life — and a
                    // command genuinely wedged inside one call still never
                    // feeds, so the watchdog still kills the hang it exists
                    // for. (P28's dumps: the snapshot caught a flash handshake
                    // mid-batch, not one 3 s call — single commands at the
                    // dive edge came back clean x3.)
                    util::wdtFeed();
                    break;
                case proto::LineReader::Out::TOO_LONG:
                    Serial2.print(rx.errText());
                    break;
                case proto::LineReader::Out::NOTHING:
                default:
                    break;
            }
        }
        session().pump(sinkWrite, nullptr, millis());
        // The task that overflowed on 2026-11-23 now reports its own headroom
        // every 5 s (util/stackwatch.h), so the next one shows up in HB before
        // it becomes a panic.
        stackwatch::sample(stackwatch::SLOT_UART2);
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

} // namespace

bool startUart2Task() {
    if (!session().ready()) return false;
    TaskHandle_t hUart2 = nullptr;
    const bool ok = pdTRUE == xTaskCreatePinnedToCore(uart2Task, "uart2", 6144, nullptr, 12,
                                                      &hUart2, 1);
    BOOTSTACK_CREATOR("uart2", 6144, hUart2 != nullptr);
    return ok;
}

} // namespace comms
