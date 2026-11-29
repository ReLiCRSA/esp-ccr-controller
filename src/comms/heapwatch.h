// ============================================================================
// heapwatch.h — the machine's memory, as a number a client can ask for.
//
// Why this module exists (docs/REVIEW.md §1 P12, 2026-11-28/29). Both web export
// routes ask for one 64 KB block before reading any flash, and both refuse with
// `503 "no memory for export"` when the malloc fails. That refusal is the
// designed degradation. What was missing is the memory itself: under an 8-client
// flood the board refused 6 of 62 dive-CSV answers and said NOTHING about its
// heap — not how low it went, not whether it recovered, not whether the next
// export would fail. The web layer already kept a private minimum
// (`web_server.cpp`'s `g_minHeap`) and even exported it as `minFreeHeap()`, and
// nothing in the tree called it. One refused export was the entire heap
// telemetry this bench had, and it arrived only after the allocation lost.
//
// So the number lives here, in one owner, and reaches three readers:
//   * the console heartbeat's `heap=/heapmin=/heapbig=/expref=/expab=` fields —
//     the line soak_logger.py and hw_accept.py already parse, so a 24 h soak gets
//     the memory trace whether or not anyone was exporting;
//   * `GET HEAP` on the command path, which handset UART2 and the web
//     WebSocket answer identically, because it is the same router (PLAN 8/9);
//   * the export routes themselves, which COUNT their refusals instead of only
//     answering them.
//
// What each number is NOT, stated because a telemetry number that is believed
// too broadly does damage:
//   * `freeHeap`/`minFreeHeap` are TOTAL free bytes. A 64 KB malloc needs one
//     contiguous 64 KB block, so a board with 150 KB free can still refuse an
//     export — which is why `largestBlock` is sampled alongside, and why the
//     honest predictor of an export refusal is that third number, not the first.
//     Whether the fragmentation here comes from the web layer's own buffers or
//     from the socket table is NOT settled by this module; it only makes the
//     question answerable.
//   * `minFreeHeap`/`largestBlock` are SAMPLES, not a continuous record: the
//     lowest value between two samples is not reported, so a floor that only
//     dips inside a 5 s window can hide. The samples come from the console beat
//     (every 5 s), from the web layer at connect/after-command/after-export, and
//     from every refused export — the last one on purpose, so the moment of
//     failure is in the record and not only near it.
//   * `exportRefusals` counts refusals this boot. Since 2026-11-29 neither web
//     route asks for a block any more (§1 P15: they stream, like the handset's
//     `LOG EXPORT n`, which has always streamed through a sink callback), so the
//     count is expected to stay 0 and a non-zero value now means the response
//     object itself would not allocate. The field stays published because every
//     artifact before that date is graded against it.
//   * `exportAborts` counts the streams this boot cut short on purpose — the
//     dive edge that lands mid-download, a flash read that failed partway. It
//     is the second half of the honesty the streaming change bought: a partial
//     file is only honest if the board says a stream ended early.
//
// `kExportBlock` is a constant, not a comment. It used to be the block both web
// export routes malloc'd, and `tools/web_storm.py` / `tools/heap_fragment.py`
// read it OUT OF THIS HEADER so the grade "a flood whose biggest block is under
// the export block must produce 503s" is anchored to the firmware's own number
// instead of a remembered 65536. Same join as the stall budget
// (`TASK_STALL_CONTROL_MS`) in hw_accept.py.
//
// Since 2026-11-29 the web routes no longer malloc it — they stream the rows
// (web_server.cpp, docs/REVIEW.md §1 P15) — and the constant stays for exactly
// one reason: it is the ruler every heap artifact in logs/ is graded against,
// and §1 P13's nine legs quote it. test_heapwatch grades that no route asks for
// it any more, so it cannot quietly come back as a live allocation while still
// looking like a measuring stick.
//
// Host-compiled and hardware-free: `note()` takes the two numbers as arguments,
// so the tracking, the counters and the `HEAP,` formatting are all unit-tested
// on the host. The only place that READS the chip is `sampleDevice()`, declared
// here and defined in `main.cpp` — the same split that keeps `main.cpp`,
// `web_server.cpp` and the flash adapters out of the native build.
// ============================================================================
#pragma once

#include <cstddef>
#include <cstdint>

namespace comms {
namespace heapwatch {

/// The one block both web export routes ask for, in bytes. Change it here and
/// both routes change; the bench grade reads it from here.
constexpr uint32_t kExportBlock = 64u * 1024u;

/// What the machine last knew about its memory.
struct Snapshot {
    uint32_t freeHeap;        /// total free bytes at the last sample
    uint32_t minFreeHeap;     /// lowest `freeHeap` kept since boot
    uint32_t largestBlock;    /// biggest contiguous free block at the last sample
    uint32_t exportRefusals;  /// web exports refused for want of memory, this boot
    uint32_t exportAborts;    /// streamed exports cut short, this boot
};

/// Back to the fresh-boot state. The counters are per boot: soaks and acceptance
/// runs read them as "since this boot", and a reset is the only thing that
/// clears them. Host tests call this between cases.
void reset();

/// One sample. `freeNow` and `largestBlock` come from the chip, through
/// `sampleDevice()`; the min-tracking and the storage are this module's.
void note(uint32_t freeNow, uint32_t largestBlock);

/// Reads the chip and calls `note()`. Defined in main.cpp (the ESP-IDF call
/// lives where the platform headers do) and declared here so the web layer can
/// sample at connect and after every export without owning the include.
void sampleDevice();

/// The current picture, for `GET HEAP` and for the heartbeat.
Snapshot snapshot();

/// One export refused for want of memory. Call it AT the refusal, with the
/// sample taken first, so the number on the wire says what the board had when it
/// said no.
///
/// After the 2026-11-29 streaming change (§1 P15) the routes ask for a response
/// object instead of a 64 KB block, so this now counts "the web layer could not
/// even start the response". It is NOT the slot-capacity answer — three dive
/// downloads at once answers `503 export already streaming`, which is a
/// different fact with a different sentence and is deliberately not added to
/// this count.
void noteExportRefusal();
uint32_t exportRefusals();

/// One streamed export cut short: the dive edge that stops a download in
/// progress (export_lock.h's `csvStreamMayContinue`), a flash read that failed
/// partway, or a row the codec refused to complete. Counted on the board because
/// the client's only evidence is a file shorter than its own identity row, and
/// "the diver's browser went away" is deliberately NOT counted here — that
/// leaves no byte on the wire and is not this counter's fact.
void noteExportAborted();
uint32_t exportAborts();

/// Renders `HEAP,<free>,<min>,<big>,<refusals>,<aborts>\n` — the answer
/// `GET HEAP` gives on both transports. Returns the length written, 0 if `buf`
/// was too small: a truncated protocol line is worse than a missing one, so the
/// caller is told. `<aborts>` was appended on 2026-11-29; a client built against
/// five fields reads the first five and stops, which is what
/// docs/HANDSET_PROTOCOL.md §5 promises for an appended field.
size_t format(const Snapshot& s, char* buf, size_t n);
size_t format(char* buf, size_t n);  // from the live snapshot

}  // namespace heapwatch
}  // namespace comms
