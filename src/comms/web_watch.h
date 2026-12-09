// ============================================================================
// web_watch.h — cumulative web-side witnesses, appended to the beat as
// `wreq=` and `wchurn=` (§1 P29, visibility ruling 2026-12-09).
//
// Why: the P29 crash was witnessed from lwIP's side — an accept-failure storm
// (`tcp_accept(): _accept failed: pcb is NULL`) with one streaming response in
// flight, then core-0 starvation — and the handset wire saw NONE of it. HB
// carried no web field at all: the crash class was invisible until someone
// tailed the console. These counters put the two signals that mattered on the
// five-second beat.
//
//   wreq=   requests whose headers completed — the middleware in
//           web_server.cpp counts every request that reached our routing.
//   wchurn= the P29 precursor signal itself: the vendor's accept-failure line,
//           counted where it can be seen WITHOUT patching the vendor library —
//           AsyncTCP's own CONFIG_ASYNC_TCP_LOG_CUSTOM hook point
//           (comms/AsyncTCPLoggingCustom.h), a shim around its log macros.
//           Fragile by nature: if a vendor update changes that wording the
//           counter silently dies. Two guards: test_webwatch pins the lib
//           versions and scans the vendor source for the literal whenever
//           libdeps is materialized, and the metal witness (the repro driver
//           walking wchurn on the board) is a BENCH leg. The esp_log vprintf-
//           hook route was tried FIRST and is witnessed dead on the wire:
//           core 2.12's log_e bypasses esp_log entirely (see the shim's own
//           header comment).
//
// NOT included, deliberately: a live-connections counter. This fork
// (ESPAsyncWebServer 3.12.1) exposes no public per-request end/disconnect
// hook, so a started-minus-ended heuristic would leak and lie on every
// mid-request RST. A real live counter needs a vendor hook — that belongs to
// the P29 hardening decision (owner's call), not to the visibility pass.
//
// Task-safety: each counter has EXACTLY ONE writing path — churn_ is written
// only by the AsyncTCP log shim, whose E-level call sites live on the lwIP
// thread (tcp_accept logs the churn line); requests_ only from the
// async_tcp middleware. The beat reads them from the control task; aligned
// 32-bit loads are single instructions on Xtensa, so the beat reads lock-free.
// ============================================================================
#pragma once

#include <stdint.h>

// The ONE definition of what counts as churn — the vendor's accept-failure
// sentence (substring, because the vendor prefixes func/line to its format).
// The shim (AsyncTCPLoggingCustom.h) matches this macro and test_webwatch
// anchors on the same name: they cannot drift apart.
#define WEBWATCH_CHURN_LITERAL "pcb is NULL"

namespace proto {

class WebWatch {
public:
    // one writer each — see the task-safety note above.
    void requestSeen() { requests_++; }
    void acceptChurn() { churn_++; }

    uint32_t requests() const { return requests_; }
    uint32_t churn() const { return churn_; }

private:
    volatile uint32_t requests_ = 0;
    volatile uint32_t churn_ = 0;
};

}  // namespace proto

extern proto::WebWatch g_webWatch;
