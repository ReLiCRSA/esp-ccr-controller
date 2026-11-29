// ============================================================================
// heapwatch.cpp — the counters behind heapwatch.h. Pure integer bookkeeping: no
// platform header is included here, which is what lets test_heapwatch drive the
// tracking, the refusal count and the `HEAP,` line on the host.
// ============================================================================
#include "comms/heapwatch.h"

#include <atomic>
#include <cstdio>

namespace comms {
namespace heapwatch {
namespace {

// "Never sampled since this boot". The wire answer for an unsampled field is 0,
// and 0 is honest only because the flag says so: a board that has taken a sample
// and has genuinely run out of memory is a board that reboots long before it
// prints 0 free bytes. Same shape as `GET TIME`'s epoch 0 = "there is no clock",
// not "the clock says 1970".
constexpr uint32_t kNoSample = 0u;

std::atomic<uint32_t> g_free{kNoSample};
std::atomic<uint32_t> g_min{0xFFFFFFFFu};
std::atomic<uint32_t> g_big{kNoSample};
std::atomic<uint32_t> g_refused{0u};
std::atomic<uint32_t> g_aborted{0u};
std::atomic<bool> g_sampled{false};

}  // namespace

void reset() {
    g_free.store(kNoSample, std::memory_order_relaxed);
    g_min.store(0xFFFFFFFFu, std::memory_order_relaxed);
    g_big.store(kNoSample, std::memory_order_relaxed);
    g_refused.store(0u, std::memory_order_relaxed);
    g_aborted.store(0u, std::memory_order_relaxed);
    g_sampled.store(false, std::memory_order_relaxed);
}

void note(uint32_t freeNow, uint32_t largestBlock) {
    g_free.store(freeNow, std::memory_order_relaxed);
    g_big.store(largestBlock, std::memory_order_relaxed);
    // Compare-exchange, not `if (f < min) min = f`. The beat task, the web task
    // at connect/after-command and a refused export all call this, and the plain
    // form loses a lower sample whenever two updates interleave — which is
    // exactly the sample the §1 P12 finding cares about. A CAS loop cannot raise
    // the floor: the worst a race can do here is make one writer retry.
    uint32_t prev = g_min.load(std::memory_order_relaxed);
    while (freeNow < prev &&
           !g_min.compare_exchange_weak(prev, freeNow, std::memory_order_relaxed)) {
    }
    g_sampled.store(true, std::memory_order_relaxed);
}

Snapshot snapshot() {
    if (!g_sampled.load(std::memory_order_relaxed))
        return Snapshot{kNoSample, kNoSample, kNoSample,
                        g_refused.load(std::memory_order_relaxed),
                        g_aborted.load(std::memory_order_relaxed)};
    // Deliberately not a transaction: these are independent samples, and a
    // line can mix two beats — mid-update it can even carry `min` above `free`,
    // because a lower sample may be stored before its floor lands. Nothing that
    // reads this line infers a cause from one line's ordering; the bench grades
    // floors and counts across a window of beats, where mixing one beat is noise
    // of a few kilobytes, not the tens-of-kilobytes signal §1 P12 is about.
    return Snapshot{g_free.load(std::memory_order_relaxed),
                    g_min.load(std::memory_order_relaxed),
                    g_big.load(std::memory_order_relaxed),
                    g_refused.load(std::memory_order_relaxed),
                    g_aborted.load(std::memory_order_relaxed)};
}

void noteExportRefusal() { g_refused.fetch_add(1u, std::memory_order_relaxed); }

uint32_t exportRefusals() { return g_refused.load(std::memory_order_relaxed); }

void noteExportAborted() { g_aborted.fetch_add(1u, std::memory_order_relaxed); }

uint32_t exportAborts() { return g_aborted.load(std::memory_order_relaxed); }

size_t format(const Snapshot& s, char* buf, size_t n) {
    // "HEAP,4294967295,4294967295,4294967295,4294967295,4294967295\n" is the
    // worst case; refuse rather than emit half a protocol line, which a client
    // would parse as a shorter answer, not a broken one.
    const int w = std::snprintf(buf, n, "HEAP,%u,%u,%u,%u,%u\n",
                                static_cast<unsigned>(s.freeHeap),
                                static_cast<unsigned>(s.minFreeHeap),
                                static_cast<unsigned>(s.largestBlock),
                                static_cast<unsigned>(s.exportRefusals),
                                static_cast<unsigned>(s.exportAborts));
    if (w < 0 || static_cast<size_t>(w) >= n) return 0;
    return static_cast<size_t>(w);
}

size_t format(char* buf, size_t n) { return format(snapshot(), buf, n); }

}  // namespace heapwatch
}  // namespace comms
