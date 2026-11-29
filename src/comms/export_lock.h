// ============================================================================
// export_lock.h — one rule, one vocabulary: a dive that is still open cannot be
// exported, from either transport. Header-only on purpose: the two callers are
// `CommandRouter` (handset `LOG EXPORT n`) and `web_server.cpp`
// (`GET /dive/<n>.csv`), and only this header is host-compiled — the web module
// is ESP32-only, so the rule has to be testable somewhere.
//
// Why one owner. The handset route has been dive-locked since the 2026-11-27
// decision (docs/HANDSET_PROTOCOL.md §5). The web route was left open in the
// same sentence, with a reason: `async_tcp` is unregistered from the watchdog,
// so a web export cannot stall the handset pump. That reason is true and beside
// the point —
//
//   * the cost of an export is not the handset pump, it is the SPI flash the
//     live dive file is being written to: a whole-dive read lands in the same
//     control cycle that is appending rows, which is the number §1 P2 of the
//     review asked for and never got;
//   * the web route was protected, but by somebody else's policy, and only
//     part-time. `DIVE START` takes the radio down (cmd_router.cpp startDive:
//     `wifiOn_ = false`, restored at DIVE END only if the diver had it on) and
//     `WIFI ON` is itself refused mid-dive — but startDive posts the dive gate
//     BEFORE it raises the radio action, so a station associated at the dive edge
//     is answered for a few hundred milliseconds. Measured 2026-11-28 on this
//     bench: 409 at +146, +251 and +309 ms, no answer by +710 ms
//     (logs/webprobe_exportlock_20261128_run4.log, the `--export-lock` leg of
//     tools/web_probe.py). Before this header, those were reads of the flash the
//     live dive file is being written to, with nothing between the request and
//     the file but an asynchronous radio policy three modules away — one whose
//     `WIFI OFF DEPTH` latch is a user setting and that never claimed to be
//     guarding a dive file.
//
// So the decision is the diver's, not a measurement's: while a dive is open its
// file is not readable by anyone, over any transport. The margin question stays
// unmeasured — a whole-dive read cannot complete inside that window, so no bench
// here can put a mid-dive export under a `worst=` probe on purpose — and the
// configuration is now unreachable by policy at the route itself, which is the
// same shape that closed `LOG EXPORT` in the first place.
//
// `LOG LIST` stays open on both transports: ten slot headers is one bounded
// scan, not a stream, and a diver at the surface needs the list to know which
// dive to ask for.
// ============================================================================
#pragma once

namespace comms {
namespace exportlock {

/// What a transport owes an export request, right now.
struct Decision {
    bool locked;        // refuse it
    const char* words;  // the reason, word-for-word identical on both transports
    int httpStatus;     // the web's honest code; 200 when it is not locked
};

/// `diveActive` must be the CHAIN's state, never the client's claim: the handset
/// route reads `ControlLoop::diveActive()`, the web route asks the same
/// `CommandRouter` that took the radio down at DIVE START. A transport that
/// answered this for itself is how the two routes drifted apart once already.
///
/// The unknown is treated as diving. A caller that cannot tell whether a diver
/// is under it must not start a 64 KB read of the flash; refusing a download is
/// recoverable at the surface, a stalled control cycle is not.
inline Decision decide(bool diveActive) {
    if (diveActive) return Decision{true, "export locked in dive", 409};
    return Decision{false, "", 200};
}

/// A STREAMED export does not get away with asking once. The web routes answer
/// `/dive/<n>.csv` and `/surface.csv` chunk by chunk (web_server.cpp), which
/// spreads the flash read over seconds instead of the milliseconds the buffered
/// read took — and a dive edge can land in the middle of that. So the same rule
/// is asked again at every chunk boundary, and the unknown is the same way
/// still diving.
///
/// What happens when the answer changes mid-stream is a transport fact, not a
/// second rule: the response has already said 200, so the honest move is to
/// stop adding bytes. The file's own identity row carries the record count, and
/// the page compares it with the rows that arrived — "header says 256 records,
/// 200 delivered" — so a cut stream is visible to the diver without inventing a
/// new sentence on the wire. On the board's side each cut is counted
/// (`heapwatch::noteExportAborted()`, the `HEAP,` line's sixth field and the
/// console's `expab=`), because a stream that stops is only honest if something
/// says it stopped.
inline bool csvStreamMayContinue(bool diveActive) { return !diveActive; }

}  // namespace exportlock
}  // namespace comms
