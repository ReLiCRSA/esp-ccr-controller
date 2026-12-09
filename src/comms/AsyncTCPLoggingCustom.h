// ============================================================================
// AsyncTCPLoggingCustom.h — §1 P29 visibility shim, loaded by the vendor when
// CONFIG_ASYNC_TCP_LOG_CUSTOM=1 (platformio.ini esp32 build_flags).
// AsyncTCP's own AsyncTCPLogging.h includes THIS header BY NAME on that flag:
// it is the library's supported hook point — a wrap of its logging, not a
// patch of its source tree.
//
// Why the esp_log hook failed and this is the right shape: the first wchurn
// implementation hooked esp_log_set_vprintf, and the 2026-12-09 metal witness
// proved it dead on the wire — the console printed 12 `pcb is NULL` lines and
// the counter stayed 0. Cause, read from the pinned core source
// (espressif32@6.12.0 → arduino core 2.17.1): without USE_ESP_IDF_LOG,
// AsyncTCP's async_tcp_log_e expands to arduino's log_e → log_printf
// (cores/esp32/esp32-hal-uart.c), a direct UART write that never passes
// esp_log_write — so an esp_log vprintf hook is structurally blind to exactly
// the lines it wants to count.
//
// The macros below replicate core 2.17's ARDUHAL_LOG_FORMAT(E) output
// byte-for-byte — color + "[%6lu][E][file:line] func(): " + message + RESET
// "\r\n", timestamp computed exactly as the core's macro computes it, and
// file:line:func are the VENDOR call site's because the macro, like the
// core's, expands them in place. (A helper-function variant was tried first
// and fails to even compile: with ARDUHAL_LOG_COLORS off, the core defines
// the color macros to NOTHING — measured 2026-12-09, "expected primary-
// expression" — they only survive in string CONCATENATION, which is what
// the core's own macro does with them and what this does.)
// The only addition: asyncTcpChurnCheck() counts the P29 precursor line
// (`pcb is NULL`) into g_webWatch.churn() — published on the beat as wchurn=.
//
// Literal discipline: the match string is the SINGLE definition in
// comms/web_watch.h (WEBWATCH_CHURN_LITERAL) so the counter and the host
// test anchor can never drift apart. D/V stay no-ops, exactly as the core
// compiles them out at this project's log level; a shim that printed them
// would CHANGE the console witness.
// ============================================================================
#pragma once

#include <cstring>

#include <Arduino.h>      // log_printf, pathToFileName, esp_timer_get_time,
                          // ARDUHAL_LOG_COLOR_* / ARDUHAL_LOG_RESET_COLOR
#include "web_watch.h"    // same directory: g_webWatch, WEBWATCH_CHURN_LITERAL

static inline void asyncTcpChurnCheck(const char* fmt) {
    if (strstr(fmt, WEBWATCH_CHURN_LITERAL)) g_webWatch.acceptChurn();
}

// `format` concatenates with the prefix/suffix exactly as core 2.17's own
// log macros require — the vendor always passes literal formats.
#define async_tcp_log_e(format, ...) \
    (asyncTcpChurnCheck(format), \
     log_printf(ARDUHAL_LOG_COLOR_E "[%6lu][E][%s:%u] %s(): " format \
                ARDUHAL_LOG_RESET_COLOR "\r\n", \
                (unsigned long)(esp_timer_get_time() / 1000ULL), \
                pathToFileName(__FILE__), __LINE__, __FUNCTION__, ##__VA_ARGS__))
#define async_tcp_log_w(format, ...) \
    (asyncTcpChurnCheck(format), \
     log_printf(ARDUHAL_LOG_COLOR_W "[%6lu][W][%s:%u] %s(): " format \
                ARDUHAL_LOG_RESET_COLOR "\r\n", \
                (unsigned long)(esp_timer_get_time() / 1000ULL), \
                pathToFileName(__FILE__), __LINE__, __FUNCTION__, ##__VA_ARGS__))
#define async_tcp_log_i(format, ...) \
    log_printf(ARDUHAL_LOG_COLOR_I "[%6lu][I][%s:%u] %s(): " format \
               ARDUHAL_LOG_RESET_COLOR "\r\n", \
               (unsigned long)(esp_timer_get_time() / 1000ULL), \
               pathToFileName(__FILE__), __LINE__, __FUNCTION__, ##__VA_ARGS__)
// D/V stay silent: at this project's log level the core compiles them to
// nothing.
#define async_tcp_log_d(format, ...) do { } while (0)
#define async_tcp_log_v(format, ...) do { } while (0)
