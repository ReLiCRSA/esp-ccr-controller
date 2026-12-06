// ============================================================================
// surfgate.h — the surface record queue: who posts (ControlTask) and who writes
// (a lower-priority task). Owner rulings, 2026-12-06, on the measurements of
// 2026-12-05 (§1 P25 and §1 P22's storage half):
//
//   A: the queue holds 3 records, not 1 (`SURFACE_PENDING_SLOTS`, `log/divelog.h`).
//   B: the LittleFS commit moves OFF ControlTask.
//
// Why the split is what it is, in numbers (2026-12-05, `env:esp32_cycleprobe`,
// `logs/accept_20261205_205246_*`, `bench_cycleprobe.py` exit 0): a full-ring
// surface append costs 305-530 ms of `compact()` + 165-180 ms of record write +
// 63-96 ms of `count()`, and all of it ran on the task carrying the 1500 ms
// stall budget. Four control iterations of 540/593/630/792 ms, every one of them
// this path, `unattr=0 ms`. The dive-edge verdicts that collide with it arrive
// ~30 ms apart, so a store that is busy for a quarter second cannot be waited
// out by a one-tick try (`logLockTry(2u)`) and cannot be survived by ONE pending
// slot — that is §1 P25's lost record.
//
// So the two halves are split exactly as contgate.h splits the continuity
// record, and for the same reason:
//
//   * post() — ControlTask. A struct copy under the gate's own mutex (24 B) and
//     NOTHING else: no store call, no log mutex, no flash. ControlTask publishes;
//     it never writes.
//   * drain() — a lower-priority task (HudTask on the board, whose stall budget
//     `TASK_STALL_HUD_MS` is twice ControlTask's). The bounded store wait and the
//     LittleFS commit live there. The store is called with NO gate mutex held:
//     the mutex covers only the copy in and the queue word-keeping, which is what
//     makes a control-task wait on it impossible in practice.
//
// What a full queue costs: the OLDEST waiting record is the one lost, and
// `lost()` counts it — the HB `surfskip=` field, unchanged in name, position and
// meaning. Oldest-first is not a preference here, it is the inherited rule: the
// one-slot gate this replaces already lost the older record
// (`session_wiring.cpp:536`, "a record displaced is a record lost"), the surface
// ring's own eviction policy is oldest-first (`divelog.h:413`), and the newest
// verdict is the one a reader most recently asked for. Draining is FIFO, so the
// file keeps arrival order (the bench grades `the verdict rows are in the order
// they happened`).
//
// What a refused write costs: a store that took the lock and still could not
// write is not retried forever — the record is dropped and counted, per the
// contgate.h reasoning (retrying a refusal does not make the flash work, and a
// dead record at the head blocks the queue behind it). A store that never gave
// the lock is BUSY: the record goes back at the head and waits for the next
// drain, and the count does not move.
//
// Sequence numbers are assigned by the STORE at write time — the file is the only
// durable counter — so a posted record has no seq until it lands, and the
// console line `surface: record <seq> id <id> value <value>` rides the drain,
// not the post. That line is the join key the bench proves console<->file
// agreement with (2026-11-26: printing the caller's pre-append copy said
// `record 0` and broke the join), so `take()` hands the record out and the
// writer stamps it, and `drain()` returns the stamped copy for the announce.
// ============================================================================
#pragma once

#include <cstdint>
#include <cstring>
#include <functional>
#include <mutex>

#include "log/divelog.h"  // logfmt::SurfaceRecord, logfmt::SURFACE_MAX_RECORDS

namespace logfmt {

class SurfaceGate {
public:
    enum Result : uint8_t {
        WRITTEN = 0,   // the store took the lock and the record
        BUSY = 1,      // the store lock was not granted inside the budget
        FAILED = 2,    // the store took the lock and still could not write
        EMPTY = 3,     // nothing queued: not a failure, and not a write
    };

    /// `kWaitForever` asks the firmware's writer seam for the unbounded store
    /// wait — legal ONLY on the command task (e.g. the dive closer, which wants
    /// its verdict rows in the file before the totals). It is never a ControlTask
    /// argument, and the host tests can tell when it is used.
    static constexpr uint32_t kWaitForever = 0xFFFFFFFFu;

    /// The seam the native tests drive, exactly as GridGate's appender and
    /// ContinuityGate's writer are: the firmware's version wraps a bounded
    /// xSemaphoreTake + SurfaceStore::append; the tests substitute a store that
    /// lies about being busy, or refuses. Non-const because the store stamps
    /// `seq` into the record it takes, and the announce needs that stamp.
    using Writer = std::function<Result(SurfaceRecord&, uint32_t budgetMs)>;

    void setWriter(Writer w) { writer_ = std::move(w); }

    /// ControlTask: a verdict record is due. A copy, and never the writer.
    /// Returns false when the queue was full and this post displaced a record —
    /// `displaced`, when given, comes back holding the record that was lost, so
    /// the caller can NAME it on the console (the one-slot gate it replaces said
    /// only that something was deferred, never what was lost: §1 P25's
    /// diagnosability gap).
    bool post(const SurfaceRecord& r, SurfaceRecord* displaced = nullptr) {
        std::lock_guard<std::mutex> g(mux_);
        bool evicted = false;
        SurfaceRecord gone{};
        if (count_ == kCap) {                      // oldest goes first
            gone = q_[head_];
            head_ = (head_ + 1u) % kCap;
            count_--;
            evicted = true;
            lost_++;
        }
        q_[(head_ + count_) % kCap] = r;
        count_++;
        posts_++;
        if (evicted && displaced) *displaced = gone;
        return !evicted;
    }

    /// The lower-priority task: write what is queued, `budgetMs` as the caller's
    /// bound on waiting for the STORE lock. The writer runs with no gate mutex
    /// held. On WRITTEN the stamped copy comes back in `landed` for the console
    /// announce; on BUSY the record is back at the head, unwritten and uncounted;
    /// on FAILED it is dropped and counted.
    Result drain(uint32_t budgetMs, SurfaceRecord* landed = nullptr) {
        SurfaceRecord rec{};
        if (!take(rec)) return EMPTY;
        attempts_++;
        const Result r = writer_ ? writer_(rec, budgetMs) : FAILED;
        if (r == WRITTEN) {
            std::lock_guard<std::mutex> g(mux_);
            written_++;
            if (landed) *landed = rec;
            return WRITTEN;
        }
        if (r == BUSY) {
            SurfaceRecord dropped{};
            bool droppedAny = false;
            if (!requeueHead(rec, &dropped)) droppedAny = true;
            if (droppedAny) {
                if (landed) *landed = dropped;    // the caller names what it lost
                return FAILED;
            }
            return BUSY;
        }
        // FAILED: counted and gone (see the header comment).
        {
            std::lock_guard<std::mutex> g(mux_);
            lost_++;
        }
        if (landed) *landed = rec;
        return FAILED;
    }

    /// How many records are waiting to be written. Diagnostics, and the number a
    /// bench wants next to `surfskip=` when it asks why a record landed late.
    uint32_t pending() const {
        std::lock_guard<std::mutex> g(mux_);
        return count_;
    }
    /// Verdict records that were posted and never reached the store: the HB
    /// `surfskip=` field.
    uint32_t lost() const { return lost_; }
    /// Diagnostics: posts, writes, and the attempts they needed.
    uint32_t posted() const { return posts_; }
    uint32_t writtenThroughGate() const { return written_; }
    uint32_t drainAttempts() const { return attempts_; }

    static constexpr uint32_t capacity() { return kCap; }

private:
    /// Remove the oldest waiting record. False when the queue is empty.
    bool take(SurfaceRecord& out) {
        std::lock_guard<std::mutex> g(mux_);
        if (count_ == 0) return false;
        out = q_[head_];
        head_ = (head_ + 1u) % kCap;
        count_--;
        return true;
    }

    /// Put a record back at the head — it waited longest, so it keeps its place.
    /// False means the queue filled up while the write was running and THIS
    /// record is the one that could not go back: it is the oldest, so it is the
    /// one lost, and it is reported in `dropped` for the caller to name.
    bool requeueHead(const SurfaceRecord& r, SurfaceRecord* dropped) {
        std::lock_guard<std::mutex> g(mux_);
        if (count_ == kCap) {
            lost_++;
            if (dropped) *dropped = r;
            return false;
        }
        head_ = (head_ + kCap - 1u) % kCap;
        q_[head_] = r;
        count_++;
        return true;
    }

    static constexpr uint32_t kCap = SURFACE_PENDING_SLOTS;

    Writer writer_;
    mutable std::mutex mux_;
    SurfaceRecord q_[kCap]{};
    uint32_t head_ = 0;
    uint32_t count_ = 0;
    uint32_t lost_ = 0;
    uint32_t posts_ = 0;
    uint32_t written_ = 0;
    uint32_t attempts_ = 0;
};

}  // namespace logfmt
