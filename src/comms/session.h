// ============================================================================
// session.h — THE command session. One CommandRouter, one UartLink, one
// dive-log owner, one lock; every transport (handset UART2, web WebSocket,
// a future button menu) calls handleLine() on this one object.
//
// That sharing is the point. Two transports with their own routers would each
// keep their own memory of what the diver asked for — the handset would turn
// the radio back on at dive end because *its* copy of the router did not know
// the diver had switched WiFi off from the phone first. Diver-visible state
// exists once, and it is reached through one code path, which is also the
// only place the pre-dive AUTO lockout and the dive-locked settings live.
//
// Concurrency: the handset task (core 1) and the async network task (core 0)
// can both execute a line. The lock serialises them; it is never held across
// anything that can block indefinitely (sinks enqueue, they do not wait) and
// nothing inside a hook calls back into handleLine().
//
// Hardware-free: the transport hooks and the lock are injected at init, so
// the whole session — including the cross-transport state sharing above — is
// unit-tested on the host (test/test_session/).
// ============================================================================
#pragma once

#include <cstdint>

#include "comms/cmd_router.h"
#include "comms/settings.h"
#include "comms/telemetry_bridge.h"
#include "comms/uart_link.h"
#include "control/loop.h"
#include "log/continuity.h"   // ContinuityState (H1): the record travels by value

namespace comms {

class Session {
public:
    // Owns placement-new'd members inside its own storage: copying a Session
    // would leave the copy pointing at the original's objects.
    Session() = default;
    Session(const Session&) = delete;
    Session& operator=(const Session&) = delete;

    /// Lock pair injected by the firmware (a FreeRTOS mutex on the board).
    /// Null on the host: the tests are single-threaded and must exercise the
    /// same code path, so a missing lock means "no synchronisation needed",
    /// never "different behaviour".
    struct Lock {
        void (*acquire)(void* ctx) = nullptr;
        void (*release)(void* ctx) = nullptr;
        void* ctx = nullptr;
    };

    bool begin(ctrl::Loop& loop, settings::Registry& reg, bridge::Telemetry& tel,
               bridge::EventRing& events, const UartLink::Hardware& hw, const Lock& lock);
    bool ready() const { return link_ != nullptr; }

    /// Executes one complete command line and answers through `sink`. The sink
    /// belongs to the calling transport (Serial2 print, WebSocket frame...) and
    /// runs on the caller's task, inside the lock. `nowMs` is the caller's
    /// reading of the chain's clock (millis() on the board): dive edges and the
    /// pre-dive sequence have to land on the same timeline the controller uses,
    /// so the transport that saw the command supplies it.
    void handleLine(const char* line, uint32_t nowMs, UartLink::Sink sink, void* sinkCtx);

    /// Periodic downlink (T,/D,/E,) for the handset. Only the handset task
    /// pumps: a second pumper would steal the event ring's E, lines, and a
    /// browser asks for its own state instead of being pushed it.
    void pump(UartLink::Sink sink, void* sinkCtx, uint32_t nowMs, uint32_t telemetryMs = 500);

    /// Radio bookkeeping shared by every transport (WIFI ON|OFF, dive edges).
    bool wifiEnabled() const { return router_ ? router_->wifiEnabled() : false; }
    /// Optional histogram source (see CommandRouter::setHist). Safe before or
    /// after begin(); a session without one answers GET HIST with ERR.
    void setHist(const cellhist::Hist* h) { if (router_) router_->setHist(h); }

    /// The last CAL AIR verdict, published by ControlTask (see bridge::CalAir):
    /// `GET CALAIR` answers from it over either transport. Null answers code 0,
    /// "no calibration since this power-up".
    void setCalAir(const bridge::CalAir* c) { if (router_) router_->setCalAir(c); }
    /// The last CAL O2 verdict (see bridge::CalO2): `GET CALO2` answers from it.
    void setCalO2(const bridge::CalO2* c) { if (router_) router_->setCalO2(c); }

    /// Wall clock source for `GET TIME` (see comms/wallclock.h). Optional: with
    /// no clock wired up the answer is epoch 0, meaning "there is no clock",
    /// rather than a date invented out of a zero.
    void setClock(const wallclock::State* c) { if (router_) router_->setClock(c); }

    /// Which chip owns depth (see CommandRouter::setDepthSource). SensorTask
    /// publishes the snapshot; both transports read the same copy.
    void setDepthSource(const bridge::DepthSource* d) {
        if (router_) router_->setDepthSource(d);
    }

    /// SAFE mode: refuse every command but ACK (see CommandRouter::setSafeLockout).
    void setSafeLockout(bool on) { if (router_) router_->setSafeLockout(on); }

    /// One radio-policy step (see CommandRouter::wifiTick). Called from
    /// loopTask, under the same session lock that serializes every command —
    /// the policy has one writer at a time because it shares the transport's
    /// lock, not because two writers agreed on a field. Never call from
    /// ControlTask: control must not wait on the task that answers clients.
    /// Returns 0 no change, +1 radio should come up, -1 should go down.
    int wifiTick(uint32_t nowMs, bool depthUsed, float depthM, uint8_t stations) {
        if (!router_) return 0;
        if (lock_.acquire) { lock_.acquire(lock_.ctx); lockWaits_++; }
        router_->setNowMs(nowMs);
        const int c = router_->wifiTick(nowMs, depthUsed, depthM, stations);
        if (lock_.release) lock_.release(lock_.ctx);
        return c;
    }
    /// Post-tick verdicts for the caller to apply and print. Plain bool/enum
    /// reads of state that only the (locked) tick and command paths write: no
    /// lock needed for a word, and loopTask must not print under the lock.
    bool wifiRadioWanted() const { return router_ && router_->wifiRadioWanted(); }
    uint8_t wifiHoldCause() const {
        return router_ ? router_->wifiHold()
                       : static_cast<uint8_t>(CommandRouter::WH_DIVER);
    }

    /// Runs `fn` with the session lock held, for work that touches the same
    /// hardware the commands touch (a dive-file export answering an HTTP
    /// request, say). Anything that must not race with DIVE START|END belongs
    /// in here; the handler then never needs to know a lock exists.
    void withLock(void (*fn)(void*), void* ctx);

    CommandRouter* router() { return router_; }
    UartLink* link() { return link_; }

    /// Lock statistics: a transport that blocks here is a transport that is
    /// waiting for someone else's command, and the count makes that visible
    /// on the serial console instead of looking like a hang.
    uint32_t lockWaits() const { return lockWaits_; }

private:
    // Static storage, per instance: no heap on the path that answers a diver,
    // and no shared scratch that a second Session could alias by accident.
    alignas(CommandRouter) unsigned char routerMem_[sizeof(CommandRouter)];
    alignas(UartLink) unsigned char linkMem_[sizeof(UartLink)];
    CommandRouter* router_ = nullptr;
    UartLink* link_ = nullptr;
    Lock lock_;
    uint32_t lockWaits_ = 0;
};

/// The one session, created by initSession() during setup(). Returns a
/// reference even before that (ready() is false) so callers never dereference
/// null: a session-less controller still dives.
Session& session();

/// Builds the session over the firmware's own chain, registry, bridge and
/// hardware hooks. Returns false if allocation failed.
bool initSession(ctrl::Loop& loop, settings::Registry& reg, bridge::Telemetry& tel,
                 bridge::EventRing& events);

/// The WebSocket-only end-of-answer marker. The protocol is line-based and a
/// command may answer with many lines (GET *, LOG EXPORT, DECO), so a browser
/// needs to know the answer ended; '#' can never begin a protocol line, so it
/// cannot collide with one. Kept here (not in web_server.cpp) because it is
/// wire-visible and host-tested.
size_t formatReplyMarker(char* out, size_t cap, uint16_t lines, bool dropped);

/// Dive-log accessors for ControlTask's 30 s grid. The file itself is opened
/// and closed by diver commands (DIVE START|END), so the control task only
/// hands rows over to the single owner. No-ops when nothing is recording.
/// (diveLogRecording/diveLogAppendGrid wait portMAX_DELAY and are COMMAND-TASK
/// entry points only — nothing on the control task's call path may block on
/// the log. The native source-scan test in test/test_controlplane pins that;
/// review H2.)
bool diveLogRecording();
void diveLogAppendGrid(const logfmt::Snapshot& s);

/// The CONTROL-TASK entry points: bounded waits, deferral instead of stalling,
/// and an honest counter when a row is lost. rowgate.h carries the policy and
/// what a dive-file reader can and cannot tell from these numbers.
void diveLogPostGrid(const logfmt::Snapshot& s);  // one due row; small bounded wait
void diveLogRetryGrid();                          // every cycle: zero-wait retry
uint32_t diveLogSkippedRows();                    // the HB `logskip=` field

/// Surface-record QUEUE for the control task (CAL AIR / pre-dive / continuity
/// verdict edges). ControlTask posts a copy and returns: no store call, no log
/// mutex, no flash, on the task carrying the 1500 ms stall budget (log/surfgate.h
/// + §1 P22's storage half, owner ruling 2026-12-06). SURF_LOST means the queue
/// was full and this post displaced a record — `displaced` comes back holding the
/// record that was lost (the OLDEST waiting one), so the caller can name it on
/// the console; every lost record is the HB `surfskip=` counter.
enum SurfAppend : uint8_t { SURF_QUEUED = 0, SURF_LOST = 1 };
SurfAppend surfaceLogAppendBounded(logfmt::SurfaceRecord& r,
                                   logfmt::SurfaceRecord* displaced = nullptr);
/// The OTHER task's half: write what is queued, `budgetMs` bounding the wait for
/// the STORE lock (HudTask on the board; `SurfaceGate::kWaitForever` only from
/// the command task, e.g. the dive closer). Four answers, named separately on
/// purpose: a caller that folds BUSY and EMPTY into "lost" either prints a loss
/// that never happened or counts one, and §1 P25's whole diagnosability half is
/// that the counter and the console sentence agree about whether anything went.
/// SURF_DRAINED lands with `landed` carrying the STORE-STAMPED copy, because
/// `seq` exists only after the append and the console line `surface: record <seq>
/// id <id> value <value>` is the join key the bench proves console<->file
/// agreement with (2026-11-26: printing a pre-append copy said `record 0` and
/// broke that join). SURF_DROPPED means a record is gone and already counted, and
/// `landed` names it.
enum SurfDrain : uint8_t { SURF_DRAINED = 0, SURF_BUSY = 1, SURF_EMPTY = 2,
                           SURF_DROPPED = 3 };
SurfDrain surfaceLogDrain(uint32_t budgetMs, logfmt::SurfaceRecord& landed);
uint32_t surfaceSkippedRecords();                 // the HB `surfskip=` field
uint32_t surfaceQueuedRecords();                  // queue depth, for the bench

int diveLogList(int* slots, uint32_t* mtimes, uint32_t* seqs, int max);

/// The dive-sequence range on the partition, for the boot banner: false when no
/// dive carries one (a board whose dives all predate the sequence field). This
/// is the bench's only view of the eviction order — `10 dives` and
/// `10 dives, seq 3..12` are different facts, and only the second one says the
/// newest dive survived.
bool diveLogSeqRange(uint32_t& lo, uint32_t& hi);

/// Mounts the dive log at boot and reports what is on it. Until 2026-11-23 the
/// filesystem was only mounted by DIVE START, so on the surface `LOG LIST`
/// answered `OK` with nothing in it and `/dive/<n>.csv` answered `no such dive`
/// while the dive files sat intact on flash — an empty list and an unmounted
/// log were indistinguishable from the handset and from the browser. Returns the
/// readable dive count, or -1 when the log could not be mounted at all; `note`
/// carries why, for the boot banner.
int diveLogBoot(char* note, size_t cap);

// ---- surface log: calibration and pre-dive records (PLAN 16) ---------------
// A calibration verdict and a pre-dive result are facts about the machine, not
// about a dive, so they cannot live in a dive file: the dive that a failed
// pre-dive check prevents never gets a file to hold the row. They get their own
// record stream (/surface.bin), read over the web and nowhere else — no handset
// commands exist for it, which is a stated cost of not re-publishing `LOG LIST`
// with a second class of record welded onto it (docs/HANDSET_PROTOCOL.md §8).

/// Appends one record. The caller fills the payload (id, value, raw counts);
/// the epoch, the clock-carried flag and the sequence are filled here, because
/// only this file knows the wall clock's state and only the log itself knows the
/// sequence — the same division the dive header uses, for the same reason: a
/// record dated from a caller's guess is worse than one dated 0 and exported as
/// `clock-unset`. `r.seq` comes back filled, so the console line and the
/// exported row cannot disagree about which record they describe.
bool surfaceLogAppend(logfmt::SurfaceRecord& r);

/// What the boot banner prints: readable record count, plus the sequence range
/// (0/0 when empty). Call after diveLogBoot(), which is what mounts LittleFS.
/// A surface log that cannot be read is reported by the banner's count being
/// absent, never by a silence that looks like an empty log.
int surfaceLogBoot(uint32_t& seqLo, uint32_t& seqHi);


// ---- streamed export seams (docs/REVIEW.md §1 P15) -------------------------
// The web answers a CSV download chunk by chunk, so the file has to stay open
// across callbacks and be read in bounded windows instead of malloc'd whole —
// the shape behind §1 P12's 503s, which §1 P13's nine flood legs measured.
// `handle` is one of `kExportStreamHandles` slots owned by the wiring layer: it
// names the open file, opening twice on the same handle closes whatever was
// streaming there first, and the route that took a handle closes it — when the
// stream ends, when it is aborted, and when the client hangs up.
constexpr int kExportStreamHandles = 4;

/// Opens dive `diveSlot` for a chunked read through `handle`. On true, `rd`
/// reads the file from its first byte and `fileLen` is its length in bytes.
/// False means no such dive, an empty file, or no open: the route answers 404.
bool diveLogStreamOpen(int diveSlot, int handle, logfmt::ByteReader* rd, size_t* fileLen);

/// Opens the surface log through `handle`, with the record count and sequence
/// range read off the file AT OPEN, under the log mutex: the identity row and
/// the rows must describe the same file. `compactions` is the store's rewrite
/// counter at that same moment — a reader that sees it move has had the file
/// rewritten under it, and stops instead of mixing rows from two generations.
bool surfaceLogStreamOpen(int handle, logfmt::ByteReader* rd, size_t* fileLen,
                          int* records, uint32_t* seqLo, uint32_t* seqHi,
                          uint32_t* compactions);

/// Closes whatever `handle` holds. Always safe, including when it is already
/// closed: a route reaches this from the stream ending and from the socket
/// closing, in either order.
void exportStreamClose(int handle);

/// Surface-log rewrites since this boot (SurfaceStore::compactions). A streamed
/// /surface.csv read watches this against the value it got at open: compaction
/// moves records, and a download that spans one would send rows from two
/// generations of the same file.
uint32_t surfaceLogCompactions();
uint32_t surfacePendingRecords();                 // the HB `surfpend=` field: gate depth
int surfaceRecordsCached();                       // the HB `surfill=` field: -1 = unknown
int surfaceSeqLoCached();                         // the HB `surflo=` field: -1 = unknown
/// §1 P25 closure item (c), ratio half, owed since the 2026-12-07 ruling and
/// landed in the 2026-12-10 bench batch: the HB `surfpost=`/`surfdrain=` pair — verdict records posted
/// into the surface gate, and drain passes attempted against them, both since
/// boot. Their ratio is the "100 ms budget wins the first pass" claim: ~1 drain
/// per post means no drain ever needed a retry while pending. Plain counter
/// reads, no mutex, no store call — same beat rule as the two lines above.
uint32_t surfaceGatePosts();
uint32_t surfaceGateDrains();

// ---- dive continuity: carrying a diver's tissues across a power cycle (H1) --
// Every startDive() used to reset the tissues, so dive 2 an hour after dive 1
// was planned as if dive 1 had never happened. The record, its two-slot store and
// the surface-interval arithmetic live in log/continuity.h (host-tested); the
// LittleFS adapter is log/continuity_store.{h,cpp}; the split between "who
// publishes" (ControlTask) and "who writes" (a lower-priority task) is
// log/contgate.h. What lives here is the wiring, and nothing else.

/// The store's state plus the newest record it holds, for the boot banner, the
/// dive-start console line and the EVT_CONT_RESTORED / EVT_CONT_LOST verdict
/// record. `readable` false and "no record" are different facts, and the banner
/// must not collapse them (the same rule as the surface log's count).
struct ContinuityState {
    bool readable = false;
    bool corrupt = false;      // a file is present and nothing in it decodes
    bool mirrorValid = false;  // this boot knows a record that decodes
    logfmt::ContinuityRecord rec{};
};
ContinuityState continuityState();

/// Boot: reads /continuity.bin and publishes the seed the first dive will use.
/// Call after diveLogBoot(), which is what mounts LittleFS. Returns 1 when a
/// record was found, 0 when there is none, -1 when the file will not read and
/// -2 when a file is there and nothing in it decodes; `text` receives the
/// sentence for the banner ("continuity: ...").
int continuityBoot(ctrl::Loop& loop, uint32_t nowEpoch, char* text, size_t cap);

/// CONTROL-TASK entry point (H2 discipline): publish the current continuity
/// state. A copy under the gate's own mutex — never a store call, never flash,
/// never the log mutex (contgate.h). `r` arrives without a sequence: the store
/// assigns that, because the records are the only durable counter.
void continuityPublish(const logfmt::ContinuityRecord& r);

/// The other half: write what is pending, on a LOWER-priority task, with a
/// bounded wait on the log mutex. CONT_WRITTEN re-seeds the chain from what is
/// now on flash; CONT_LOST means the store refused it outright (the older record
/// on the partition still stands, and `contskip=` counted the new one).
enum ContDrain : uint8_t { CONT_IDLE = 0, CONT_WRITTEN = 1, CONT_BUSY = 2, CONT_LOST = 3 };
ContDrain continuityDrain(ctrl::Loop& loop, uint32_t budgetMs);

/// HB `contskip=`: snapshots that came due and never reached the store.
uint32_t continuitySkipped();

/// ControlTask, about 1 Hz while no dive is running: keep the seed the next dive
/// will use current — the newest record, plus the surface interval AS OF NOW.
/// That is what makes the credit honest for a board that boots and sits for two
/// days before diving: the interval is decided at the dive start, not frozen
/// when the record was written. Waits at most zero ticks for the mirror mutex: a
/// skipped refresh retries on the next tick.
void continuityRefreshSeed(ctrl::Loop& loop, uint32_t nowEpoch);

// ---- wall clock: the dive log's timestamp ---------------------------------
// No RTC chip, no NTP through an AP with no uplink: the time comes from a client
// at the surface (`TIME SET <epoch>`, or the built-in page posting the phone's
// clock). The carry in RTC no-init memory survives the resets the firmware does
// to itself; an EN cycle or a battery pull loses it (measured on the bench: EN
// boots as POWERON_RESET) — which is the whole design: set it at the surface,
// and say out loud, in the boot banner, when it has not been set.

/// Adopts a clock carried in RTC no-init memory if, and only if, it can be
/// trusted (magic + range). Call before the boot banner.
void clockBootRestore();

/// Mirrors the running clock into RTC no-init memory. Call once per control
/// cycle: without the mirror the carried value would freeze at the instant it
/// was set, and a reset eight hours later would resume eight hours in the past.
/// A RAM write, not flash.
void clockTick();

/// Renders the clock for the boot banner: either the UTC instant plus how it got
/// here, or an explicit "unset". The banner is the instrument on this bench, so
/// "no clock" has to be as readable as a date is.
void clockBootText(char* out, size_t cap);

/// The wall clock as everything outside this file has to see it: the current
/// epoch, or 0 meaning "there is no clock" — the same value the dive header and
/// the surface records are stamped with, from one place. `clockSource()` is
/// wallclock::Source (SET / CARRIED): a date carried across a reset is not a
/// verified date, and a record has to say which one it is.
uint32_t clockEpoch();
uint8_t clockSource();

long unsigned diveLogUsedBytes();
long unsigned diveLogTotalBytes();
bool diveLogMountFormatted();

} // namespace comms
