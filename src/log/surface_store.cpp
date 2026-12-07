// ============================================================================
// surface_store.cpp — see surface_store.h.
// ============================================================================
#include "surface_store.h"

#include <LittleFS.h>

#include "util/cycleprobe.h"   // CYCLEPROBE_ACT: no-op unless -DCYCLEPROBE (env:esp32_cycleprobe)

namespace {

constexpr size_t kStride = logfmt::SURFACE_RECORD_SIZE;

} // namespace

// Stops at the first record that fails its CRC or carries a version this build
// does not know, and does not skip it: a record that fails is where writing
// stopped, and anything after it is bytes nobody asked the machine to store.
int SurfaceStore::records(uint32_t* seqLo, uint32_t* seqHi) const {
    if (!LittleFS.exists(kPath)) return 0;
    File f = LittleFS.open(kPath, "r");
    if (!f) return -1;

    int n = 0;
    uint32_t a = 0, b = 0;
    uint8_t buf[kStride];
    logfmt::SurfaceRecord r{};
    while (f.read(buf, sizeof(buf)) == (int)sizeof(buf)) {
        if (!logfmt::unpackSurface(buf, r)) break;
        if (n == 0) { a = b = r.seq; }
        else {
            if (r.seq < a) a = r.seq;
            if (r.seq > b) b = r.seq;
        }
        n++;
    }
    f.close();
    if (seqLo) *seqLo = a;
    if (seqHi) *seqHi = b;
    fill_ = n;      // the cache rides this pass: HB's `surfill=` never scans the file
    // P25 (c): the seq-range cache rides the SAME pass, so no beat ever pays a
    // second scan for it, and the two caches cannot disagree about which pass
    // they describe. Empty file clears the knowledge: there is no lowest seq.
    seqLoKnown_ = (n > 0);
    if (n > 0) seqLo_ = a;
    return n;
}

int SurfaceStore::count() const {
    // -1 propagates on purpose: "the file exists and will not read" must not
    // arrive at the boot banner as "no records yet", which is what an empty log
    // says. The two are different facts and only one of them is harmless.
    return records(nullptr, nullptr);
}

bool SurfaceStore::seqRange(uint32_t& lo, uint32_t& hi) const {
    uint32_t a = 0, b = 0;
    const bool any = records(&a, &b) > 0;
    lo = a;
    hi = b;
    return any;
}

uint32_t SurfaceStore::lastSeq() const {
    uint32_t hi = 0;
    records(nullptr, &hi);
    return hi;
}

bool SurfaceStore::compact(int drop) {
    if (drop <= 0) return true;
    // A /surface.tmp left by an earlier failure is stale: it would be renamed
    // over the live log with records the live log no longer has.
    if (LittleFS.exists(kTmpPath)) LittleFS.remove(kTmpPath);

    File in = LittleFS.open(kPath, "r");
    if (!in) return false;
    if (!in.seek((off_t)drop * kStride)) { in.close(); return false; }

    File out = LittleFS.open(kTmpPath, "w");
    if (!out) { in.close(); return false; }
    uint8_t buf[kStride];
    size_t moved = 0;
    bool ok = true;
    while (in.read(buf, sizeof(buf)) == (int)sizeof(buf)) {
        if (out.write(buf, sizeof(buf)) != (int)sizeof(buf)) { ok = false; break; }
        moved++;
    }
    out.flush();
    out.close();
    in.close();
    if (!ok || moved == 0) {
        LittleFS.remove(kTmpPath);
        return false;   // live log untouched: the append that follows just overflows
    }
    // The swap. This is the one window in which a power cut loses the surface
    // history, and it is metadata only (no data is copied here); it is also the
    // reason the copy went to a staging file first — an interrupted rewrite of
    // /surface.bin in place would have destroyed the history long before this
    // point. Stated cost of a web-only convenience log: it can never cost a dive.
    LittleFS.remove(kPath);
    if (!LittleFS.rename(kTmpPath, kPath)) {
        LittleFS.remove(kTmpPath);   // nothing better to do; the log is already gone
        return false;
    }
    return true;
}

bool SurfaceStore::append(logfmt::SurfaceRecord& r) {
    // §1 P25 Leg 1 (2026-12-05): on a full ring every append is a `count()`
    // scan plus, when it says the ring is full, a 255-record rewrite through
    // /surface.tmp — all of it inside the log lock the control task holds.
    // These brackets separate the three costs on the probe image only; the
    // shipping build compiles them to nothing.
    CYCLEPROBE_ACT("surf:store-count");
    // D2 (2026-12-06): compactSurface now evicts a BATCH, so at ring-full this
    // branch runs 1 time in 8 instead of every append; count() still runs every
    // append. The closure witness is the surf:store-compaction bracket totals
    // dropping ~8x per append on the same dive battery.
    const int held = count();
    const int drop = logfmt::compactSurface(held, kMaxRecords);
    if (drop > 0) {
        CYCLEPROBE_ACT("surf:store-compaction");
        if (compact(drop)) {
            compactions_++;
            if (fill_ >= 0) fill_ -= drop;   // the rewrite dropped `drop` records
            // The front of the live range moved up by exactly what was shed:
            // the file is append-ordered with increasing seq, so the dropped
            // records are the drop lowest. A failed compaction leaves the file
            // (and the cache) alone, which is why this sits inside the success
            // branch next to the fill_ update.
            if (seqLoKnown_) seqLo_ += static_cast<uint32_t>(drop);
        }
        else
            Serial.printf("surface: compaction failed, log grows past %d for now\n",
                          kMaxRecords);
    }

    CYCLEPROBE_ACT("surf:store-write");
    r.seq = lastSeq() + 1u;   // the file is the only durable counter
    if (r.seq > logfmt::SEQ_MAX) r.seq = logfmt::SEQ_MAX;

    File f = LittleFS.open(kPath, "a");
    if (!f) return false;
    uint8_t buf[kStride];
    logfmt::packSurface(r, buf);
    const bool ok = f.write(buf, sizeof(buf)) == (int)sizeof(buf);
    f.flush();      // per record, as for the dive files: a reset costs this row only
    f.close();
    if (ok && fill_ >= 0) fill_++;          // and this record is now in it
    CYCLEPROBE_ACT("surf:store-return");
    return ok;
}

bool SurfaceStore::openRead(File& out, size_t& len) const {
    out = LittleFS.open(kPath, "r");
    if (!out) return false;
    len = static_cast<size_t>(out.size());
    return true;   // len 0 is "no records yet", an honest empty export
}
