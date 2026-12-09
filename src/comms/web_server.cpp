// ============================================================================
// web_server.cpp — AP + WebSocket + static pages (PLAN.md 9).
//
// Why it is shaped this way:
//   * A frame in is one handset protocol line through comms::session(). There
//     is no JSON command layer, no REST resource for "set the setpoint": a
//     browser reaches the identical CommandRouter the handset does, so the
//     pre-dive AUTO lockout, the dive-locked settings and the two-step CAL O2
//     confirm cannot be stepped around from a phone.
//   * Everything socket-facing stays in the async task's own callback. No
//     other task ever touches a socket, so the library's client objects are
//     only ever used from one place.
//   * The radio is turned off physically (softAPdisconnect + WIFI_OFF), never
//     by "closing the server": PLAN 9 counts the milliamps and the antenna.
//   * Sockets are NOT closed from the command path. A web client that sends
//     DIVE START must not have its own connection destroyed inside its own
//     callback (that is a use-after-free in most async stacks); the radio
//     going down kills the connections on its own schedule, and start() runs
//     cleanupClients() afterwards.
//
// Framing (WebSocket only, documented in PLAN 9): the protocol is line-based
// and some commands answer with many lines (GET *, LOG EXPORT, DECO), so the
// bridge ends every command with a control line "#<n>" — n reply lines
// followed. A browser can therefore know an answer is complete without
// guessing. '#' can never begin a protocol line, so nothing collides.
// ============================================================================
#include "comms/web_server.h"

#include <Arduino.h>
#include <DNSServer.h>
#include <ESPAsyncWebServer.h>
#include <LittleFS.h>
#include <WiFi.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "comms/session.h"
#include "comms/export_lock.h"
#include "comms/heapwatch.h"
#include "comms/settings.h"
#include "comms/uart_proto.h"
#include "comms/web_watch.h"
#include "web_page.h"

#include <esp_log.h>

// §1 P29 visibility witness (owner ruling 2026-12-09, "visibility first"):
// the accept-churn counter is taken from the vendor's own log line because
// that signal exists nowhere else short of patching AsyncTCP. tcp_accept() —
// which runs on the lwIP thread — logs a CONSTANT string for every aborted
// half-connection; counting it from an esp_log vprintf hook costs one strstr
// on a constant format and hands the line straight to the previously
// installed printer. If a vendor update ever rewords the sentence the
// counter dies silently, and two guards exist for that: test_webwatch pins
// the lib versions (and scans the vendor source for the literal when
// libdeps is materialized), and the BENCH metal witness — the repro driver
// walking wchurn on the wire — is a dated leg.
static vprintf_like_t g_prevVlog = nullptr;
static bool g_vlogHooked = false;

static int webWatchVprintf(const char* fmt, va_list args) {
    if (fmt && strstr(fmt, "pcb is NULL")) g_webWatch.acceptChurn();
    return g_prevVlog ? g_prevVlog(fmt, args) : vprintf(fmt, args);
}

extern settings::Registry g_settings;

namespace comms {
namespace web {

namespace {

AsyncWebServer* g_server = nullptr;
AsyncWebSocket* g_ws = nullptr;
DNSServer* g_dns = nullptr;
bool g_on = false;
uint32_t g_framesIn = 0, g_framesOut = 0;

/// Per-client receive buffer: command lines are short, and a fragmenting or
/// overlong client cannot make this grow. Allocated on connect, freed on
/// disconnect (the library does not manage _tempObject for WS clients).
/// The verdict — an over-long line is DROPPED WHOLE, never truncated-and-run —
/// is the same one the UART path takes via `proto::LineReader` (see PLAN 16);
/// a WebSocket frame arrives whole, so "whole" is decided here by a flag rather
/// than by swallowing to the next terminator.
struct ClientLine {
    size_t len = 0;
    bool overflow = false;
    char text[proto::MAX_LINE + 2];
};

// The heap is NOT watched here. This module used to keep its own private minimum
// and export a getter for it, and nothing in the tree ever called that getter —
// so the only heap telemetry the bench had was a refused export. comms/heapwatch.h
// owns the number now: it is sampled here at connect, after every command and
// after every export, and it reaches the console beat, `GET HEAP` on both
// transports, and the refusal count. (docs/REVIEW.md §1 P12)

// ---- the sink: protocol lines out to one client ----------------------------

/// Reply batching. The link hands over whole replies — GET SCHEMA is 32
/// protocol lines in one call — and one WebSocket frame per line used to put
/// 33 tiny TCP segments on the wire at once. On the bench that burst stalls
/// AsyncTCP's output for seconds (observed: a >13 s hole mid-telemetry after
/// a SCHEMA), and the page correctly calls any silence over 3 s "NO DATA".
/// So lines accumulate into whole frames (the page splits frames on newlines
/// anyway — protocol unchanged), and the marker after each reply flushes the
/// batch. Frames per SCHEMA: ~2, not 33.
struct SinkCtx {
    uint32_t id;
    uint16_t lines = 0;     // PROTOCOL lines emitted (the marker's count)
    char batch[1024];
    size_t blen = 0;

    void flush() {
        if (!blen) return;
        g_ws->text(id, batch, blen);
        g_framesOut++;
        blen = 0;
    }
    void add(const char* data, size_t n) {
        if (!n) return;
        if (blen + n > sizeof(batch)) flush();
        if (n > sizeof(batch)) {          // pathological single line: own frame
            g_ws->text(id, data, n);
            g_framesOut++;
            return;
        }
        std::memcpy(batch + blen, data, n);
        blen += n;
    }
};

void wsSink(const char* text, void* vctx) {
    if (!g_ws || !text || !*text) return;
    SinkCtx& s = *static_cast<SinkCtx*>(vctx);
    const char* p = text;
    while (*p) {
        const char* nl = std::strchr(p, '\n');
        const size_t n = nl ? static_cast<size_t>(nl - p) : std::strlen(p);
        if (n > 0) {
            s.add(p, n);
            s.add("\n", 1);
            s.lines++;
        }
        if (!nl) break;
        p = nl + 1;
        while (*p == '\r') p++;
    }
}

void sendStatusMarker(uint32_t id, uint16_t lines, bool dropped) {
    if (!g_ws) return;
    char marker[32];
    const size_t n = formatReplyMarker(marker, sizeof(marker), lines, dropped);
    if (n) g_ws->text(id, marker, n);
}

void runCommand(uint32_t id, const char* line, size_t len, bool overflow) {
    g_framesIn++;
    SinkCtx out;
    out.id = id;
    if (overflow) {
        char buf[48];
        const size_t n = proto::formatErr("line too long", buf, sizeof(buf));
        if (n) {
            buf[n] = '\0';
            g_ws->text(id, buf, n);
            out.lines++;
        }
        sendStatusMarker(id, out.lines, true);
        return;
    }
    // The shared session: same router, same lockouts, same dive file owner as
    // the handset. millis() because dive edges must land on the chain's clock.
    session().handleLine(line, millis(), wsSink, &out);
    out.flush();   // the reply's tail leaves as one frame, then the marker
    sendStatusMarker(id, out.lines, false);
    heapwatch::sampleDevice();
}

// ---- WebSocket plumbing ----------------------------------------------------

void onWsEvent(AsyncWebSocket* /*server*/, AsyncWebSocketClient* client, AwsEventType type,
               void* arg, uint8_t* data, size_t len) {
    switch (type) {
        case WS_EVT_CONNECT: {
            ClientLine* cl = new (std::nothrow) ClientLine();
            client->_tempObject = cl;
            heapwatch::sampleDevice();
            // Greeting carries the clock and heap: the UI shows both, and a
            // phone that connects after a reboot sees that immediately.
            char hello[64];
            const int n = std::snprintf(hello, sizeof(hello), "#boot %lu %lu\n",
                                        (unsigned long)millis(),
                                        (unsigned long)ESP.getFreeHeap());
            if (n > 0) g_ws->text(client->id(), hello, static_cast<size_t>(n));
            return;
        }
        case WS_EVT_DISCONNECT: {
            delete static_cast<ClientLine*>(client->_tempObject);
            client->_tempObject = nullptr;
            return;
        }
        case WS_EVT_ERROR:
        case WS_EVT_PING:
        case WS_EVT_PONG:
            return;

        case WS_EVT_DATA: {
            AwsFrameInfo* info = static_cast<AwsFrameInfo*>(arg);
            if (info->opcode != WS_TEXT && info->message_opcode != WS_TEXT) return;

            ClientLine* cl = static_cast<ClientLine*>(client->_tempObject);
            if (cl == nullptr) {
                cl = new (std::nothrow) ClientLine();
                client->_tempObject = cl;
                if (cl == nullptr) return;   // no buffer: ignore, do not crash
            }
            if (info->index == 0) {  // first fragment (or the whole message)
                cl->len = 0;
                cl->overflow = false;
            }
            for (size_t i = 0; i < len; i++) {
                const char c = static_cast<char>(data[i]);
                if (c == '\n' || c == '\r') break;   // one command per frame
                if (cl->len < sizeof(cl->text) - 1) cl->text[cl->len++] = c;
                else cl->overflow = true;
            }
            cl->text[cl->len] = '\0';

            const bool complete = info->final && (info->index + len >= info->len);
            if (!complete) return;
            if (cl->len == 0 && !cl->overflow) return;   // blank frame: ignore
            runCommand(client->id(), cl->text, cl->len, cl->overflow);
            cl->len = 0;
            cl->overflow = false;
            return;
        }
    }
}

// ---- static pages ---------------------------------------------------------

bool assetInstalled(const char* path) {
    // Never mount from a network callback: LittleFS is owned by the dive log.
    // If it is not mounted the answer is simply "not installed".
    return LittleFS.exists(path);
}

void serveIndex(AsyncWebServerRequest* req) {
    // The page always comes out of app flash, never out of LittleFS. That used
    // to be the fallback and the filesystem copy won whenever one was installed —
    // and once the dive log mounts at boot, it always is. Two ways that loses: an
    // installed copy is a generation behind the firmware that serves it (the page
    // a diver reads is not the page this build was tested with), and the only way
    // to refresh it is `pio run -t uploadfs`, which rewrites the partition that the
    // dive files live on — erasing dive history to update a stylesheet. The
    // built-in copy ships in the firmware image, so it cannot be stale, cannot be
    // half-written, and costs the diver nothing when the filesystem is broken.
    //
    // Phone browsers cache aggressively; a stale cached page after a firmware
    // fix is an "I fixed it but nothing changed" bug report every time.
    AsyncWebServerResponse* rsp = req->beginResponse_P(200, "text/html", kIndexHtml);
    rsp->addHeader("Cache-Control", "no-store");
    req->send(rsp);
}

void serveAsset(AsyncWebServerRequest* req, const char* path, const char* type) {
    // Optional escape hatch for a file someone installs deliberately (the
    // built-in page references nothing, so nothing here is required: /style.css
    // and /app.js answer 404 on a normal board, and `web_probe.py` asserts that).
    if (assetInstalled(path)) req->send(LittleFS, path, type);
    else req->send(404, "text/plain", "not installed");
}

void serveFavicon(AsyncWebServerRequest* req) { req->send(204); }

// ---- dive CSV and surface CSV downloads: streamed --------------------------
// Both downloads answer a whole file, and until 2026-11-29 both built that file
// in memory first: one `std::malloc(heapwatch::kExportBlock)` — 65 536 bytes of
// contiguous heap — then one 200 response with the whole body. Under a flood
// that ask lost often and said almost nothing: docs/REVIEW.md §1 P12 counted the
// 503s (6 of 62 dive answers at 8 clients, and the surface route refusing at 12
// and 24), and §1 P13's nine legs measured the biggest contiguous block at
// 12 276…65 524 bytes across a graded leg while the board served every other
// route fine. Behind the web layer's block, DiveStore::exportCsv malloc'd the
// whole dive file again — a second ask, and a cap: a dive file over 48 KB was
// refused with `no such dive` for a file that sat there readable.
//
// The handset has never had that failure, because `LOG EXPORT n` streams one row
// at a time through a sink callback, and the bench's own legs say the streamed
// transport never refused in a window where the buffered one did. So the web
// routes now stream from the same row pump (logfmt::csvRowNext /
// logfmt::surfaceCsvRowNext) through AsyncWebServer's chunked response: the
// library calls the filler when the socket can take more, one row per call, at
// most logfmt::CSV_WINDOW_BYTES of file bytes and one 192 B row held at a time.
// What that buys, in order of how much it matters:
//
//   * no export asks for a big contiguous block at all, so the 503 class the
//     diver actually hits — tapping "download dive" on a busy board and reading
//     "no memory for export" — is gone rather than measured;
//   * a dive longer than the old 48 KB file cap downloads instead of vanishing;
//   * neither route holds the log mutex while the browser is reading, which is
//     the same H2 stall shape the control task's grid rows were moved behind
//     (rowgate.h). The dive file is closed — the export lock says so — and the
//     surface log's identity row is read under the mutex at open, after which
//     appends only ever land past the count the download describes.
//
// What streaming costs, stated rather than hidden. A download is no longer
// atomic: the flash read is spread over seconds, and the export lock's decision
// — taken once at the request — cannot cover a dive edge that lands mid-file.
// So every chunk asks the same rule again (exportlock::csvStreamMayContinue),
// and a dive edge ends the response where it stands. The status code is already
// 200 by then, so no new sentence goes on the wire: the file's own identity row
// carries the record count, and the page already compares it with the rows that
// arrived ("header says 256 records, 200 arrived: file truncated"), for the dive
// list and the surface log alike. On the board's side each cut is counted and
// printed — heapwatch's `expab=` — because a short file is only honest if
// something says it was cut.
//
// One bounded answer stays: at most two dive downloads and two surface
// downloads are in flight at a time, because that is how many stream slots this
// module has. A third request answers `503 export already streaming`, which is
// a capacity answer with its own sentence and deliberately does NOT add to
// `expref=`, the memory-refusal count §1 P12 published.

// One download in flight. Static, in a fixed pool: the whole point of the
// change is that a download costs a window of the file and a row buffer, not a
// block, so nothing here is allocated per request.
struct DiveStream {
    bool live = false;
    int handle = 0;        // the wiring layer's file slot (see session.h)
    int diveSlot = 0;
    size_t fileLen = 0;
    uint32_t rows = 0;     // rows handed to the transport, for the cut-short line
    size_t holdLen = 0;    // a row produced but too big for the last chunk
    logfmt::ByteReader rd;
    logfmt::DiveCsvState st;
    char line[192];        // the widest row the codec produces
};

struct SurfaceStream {
    bool live = false;
    int handle = 0;
    uint32_t rows = 0;
    size_t holdLen = 0;
    uint32_t compactions = 0;   // the store's counter at open
    logfmt::ByteReader rd;
    logfmt::SurfaceCsvState st;
    char line[192];
};

// Handles are partitioned, not shared: a dive stream owns 0 or 1 and a surface
// stream owns 2 or 3, and a live handle is never re-taken. Re-taking one would
// leave the earlier response's filler reading the new file and sending its rows
// down the old socket — wrong bytes on the wrong connection, which is the one
// failure mode a shared slot would buy for the sake of two bytes.
constexpr int kDiveStreams = 2;
constexpr int kSurfaceStreams = 2;
constexpr int kSurfaceHandleBase = kDiveStreams;
DiveStream g_dive[kDiveStreams];
SurfaceStream g_surf[kSurfaceStreams];

// Lets go of the file and makes the slot free again. Idempotent: a stream ends
// from its own last chunk, from an abort, and from the socket closing, in
// whichever of those orders happens.
void releaseDive(DiveStream& s) {
    if (!s.live) return;
    exportStreamClose(s.handle);
    s = DiveStream{};
}

void releaseSurface(SurfaceStream& s) {
    if (!s.live) return;
    exportStreamClose(s.handle);
    s = SurfaceStream{};
}

// A stream that ended before the file did. `why` is for the console only: the
// browser's evidence is its own row-count check, and inventing a second
// sentence for the wire is how two transports drift.
void abortDive(DiveStream& s, const char* why) {
    if (!s.live) return;
    heapwatch::noteExportAborted();
    Serial.printf("** /dive/%d.csv cut short (%s) after %lu rows\n",
                  s.diveSlot, why, static_cast<unsigned long>(s.rows));
    releaseDive(s);
}

void abortSurface(SurfaceStream& s, const char* why) {
    if (!s.live) return;
    heapwatch::noteExportAborted();
    Serial.printf("** /surface.csv cut short (%s) after %lu rows\n",
                  why, static_cast<unsigned long>(s.rows));
    releaseSurface(s);
}

// One chunk of the dive file. Returning 0 ends the chunked response, so 0 means
// something specific every time: the file ended, or the stream was cut on
// purpose. A socket with no room is not one of those — AsyncWebServer does not
// call this filler until the socket can take a chunk, and the row held in
// `holdLen` comes back first on the next call.
size_t fillDive(DiveStream& s, uint8_t* data, size_t len) {
    if (!s.live) return 0;
    // The route decided at the request; a dive edge may have landed since, and
    // the rule is the same rule, asked again (export_lock.h). Unknown is diving.
    CommandRouter* rt = session().router();
    if (!exportlock::csvStreamMayContinue(rt ? rt->diving() : true)) {
        abortDive(s, "a dive opened over the download");
        return 0;
    }
    size_t out = 0;
    while (out < len) {
        size_t n = s.holdLen;
        if (n == 0) {
            if (!logfmt::csvRowNext(s.st, s.fileLen, s.rd, s.line, sizeof(s.line))) {
                if (s.st.readError) abortDive(s, "the flash read failed");
                else if (s.st.truncated) abortDive(s, "a record would not decode");
                else releaseDive(s);   // the file ended: this download is complete
                return out;
            }
            s.rows++;
            n = std::strlen(s.line);
        }
        if (n > len - out) {
            if (out == 0) {
                // A whole row larger than the transport asked for: the response
                // would stop here and read as a truncated file, which is the
                // same outcome as an abort and must be counted as one.
                abortDive(s, "a row did not fit the chunk");
                return 0;
            }
            s.holdLen = n;   // hand this row to the next chunk, byte-identical
            return out;
        }
        std::memcpy(data + out, s.line, n);
        out += n;
        s.holdLen = 0;
    }
    return out;
}

size_t fillSurface(SurfaceStream& s, uint8_t* data, size_t len) {
    if (!s.live) return 0;
    // The surface log has no dive lock — a calibration verdict is about the
    // machine, not about an open dive — but it does get rewritten when it fills
    // up, and a rewrite moves records the download has already described. Stop
    // rather than mix two generations of one file.
    if (surfaceLogCompactions() != s.compactions) {
        abortSurface(s, "the log was compacted under the download");
        return 0;
    }
    size_t out = 0;
    while (out < len) {
        size_t n = s.holdLen;
        if (n == 0) {
            if (!logfmt::surfaceCsvRowNext(s.st, s.rd, s.line, sizeof(s.line))) {
                if (s.st.readError) abortSurface(s, "the flash read failed");
                else releaseSurface(s);   // every record the count promised
                return out;
            }
            s.rows++;
            n = std::strlen(s.line);
        }
        if (n > len - out) {
            if (out == 0) {
                abortSurface(s, "a row did not fit the chunk");
                return 0;
            }
            s.holdLen = n;
            return out;
        }
        std::memcpy(data + out, s.line, n);
        out += n;
        s.holdLen = 0;
    }
    return out;
}

// AsyncWebServer's filler is a bare function pointer: it carries no context, so
// the slot is chosen by which trampolines exist. Two per route is the pool.
size_t fillDive0(uint8_t* d, size_t l, size_t) { return fillDive(g_dive[0], d, l); }
size_t fillDive1(uint8_t* d, size_t l, size_t) { return fillDive(g_dive[1], d, l); }
size_t fillSurface0(uint8_t* d, size_t l, size_t) { return fillSurface(g_surf[0], d, l); }
size_t fillSurface1(uint8_t* d, size_t l, size_t) { return fillSurface(g_surf[1], d, l); }

void serveDiveCsv(AsyncWebServerRequest* req, int slot) {
    if (slot < 1 || slot > 10) {
        req->send(400, "text/plain", "dive number 1..10");
        return;
    }
    // Dive-locked (decision 2026-11-28), same rule and same words as the
    // handset's `LOG EXPORT n` (comms/export_lock.h). Before any file is opened:
    // a refused export must not cost a seek.
    // The state is asked from the router — the same object that took the radio
    // down at DIVE START — never inferred from the socket being alive. The radio
    // policy narrows this route's exposure to a few hundred milliseconds after the
    // dive edge; it does not close it, and export_lock.h's header carries the
    // measurements. Asking the router is what makes the route refuse on the dive
    // rather than on whether a radio policy in another module got the connection
    // down first. No router means no way to know, and the unknown is
    // treated as diving.
    CommandRouter* rt = session().router();
    const exportlock::Decision xdec = exportlock::decide(rt ? rt->diving() : true);
    if (xdec.locked) {
        req->send(xdec.httpStatus, "text/plain", xdec.words);
        return;
    }
    int idx = -1;
    for (int i = 0; i < kDiveStreams; ++i) {
        if (!g_dive[i].live) { idx = i; break; }
    }
    if (idx < 0) {
        req->send(503, "text/plain", "export already streaming");
        return;
    }
    DiveStream& s = g_dive[idx];
    s = DiveStream{};
    s.handle = idx;
    s.diveSlot = slot;
    if (!diveLogStreamOpen(slot, s.handle, &s.rd, &s.fileLen)) {
        req->send(404, "text/plain", "no such dive");
        return;
    }
    s.live = true;
    // The file's header is read before the response starts, because the header
    // is what says this dive exists: once the 200 is on the wire the answer
    // cannot become a 404. A dive whose header will not decode is the same 404
    // the buffered route gave, and is not counted as a cut stream — nothing was
    // cut, there was nothing to read.
    if (!logfmt::csvRowNext(s.st, s.fileLen, s.rd, s.line, sizeof(s.line))) {
        releaseDive(s);
        req->send(404, "text/plain", "no such dive");
        return;
    }
    s.holdLen = std::strlen(s.line);
    AsyncWebServerResponse* r =
        req->beginChunkedResponse("text/csv", idx == 0 ? fillDive0 : fillDive1);
    if (!r) {
        // The only memory this route asks for now, and it is a response object,
        // not a 64 KB block. Sample first, count second: the number that reaches
        // the console beat and `GET HEAP` must say what the board had when it
        // said no (§1 P12).
        releaseDive(s);
        heapwatch::sampleDevice();
        heapwatch::noteExportRefusal();
        req->send(503, "text/plain", "no memory for export");
        return;
    }
    char name[24];
    std::snprintf(name, sizeof(name), "dive%d.csv", slot);
    r->addHeader("Content-Disposition", String("attachment; filename=") + name);
    // The client hanging up mid-download must not leave a file handle open or a
    // slot marked live forever. Not counted: a browser that went away is not a
    // stream the board cut.
    req->onDisconnect([idx] { releaseDive(g_dive[idx]); });
    req->send(r);
    heapwatch::sampleDevice();
}

void serveSurfaceCsv(AsyncWebServerRequest* req) {
    // /surface.csv: the calibration and pre-dive records, the same rows the
    // log's own formatter produces. This is the ONLY export path for that log —
    // there are no handset commands for it — so a wired handset cannot read its
    // own machine's history, which the spec states rather than leaves to be
    // discovered.
    int idx = -1;
    for (int i = 0; i < kSurfaceStreams; ++i) {
        if (!g_surf[i].live) { idx = i; break; }
    }
    if (idx < 0) {
        req->send(503, "text/plain", "export already streaming");
        return;
    }
    SurfaceStream& s = g_surf[idx];
    s = SurfaceStream{};
    s.handle = kSurfaceHandleBase + idx;
    int records = -1;
    uint32_t lo = 0, hi = 0;
    size_t len = 0;
    if (!surfaceLogStreamOpen(s.handle, &s.rd, &len, &records, &lo, &hi, &s.compactions)) {
        req->send(503, "text/plain", "surface log will not read");
        return;
    }
    s.live = true;
    s.st.total = records;
    s.st.seqLo = lo;
    s.st.seqHi = hi;
    // Prime the identity row: it is the download's own claim about how many
    // records the file held, and the reader compares it with what arrives.
    if (!logfmt::surfaceCsvRowNext(s.st, s.rd, s.line, sizeof(s.line))) {
        releaseSurface(s);
        req->send(503, "text/plain", "surface log will not read");
        return;
    }
    s.holdLen = std::strlen(s.line);
    AsyncWebServerResponse* r =
        req->beginChunkedResponse("text/csv", idx == 0 ? fillSurface0 : fillSurface1);
    if (!r) {
        releaseSurface(s);
        heapwatch::sampleDevice();
        heapwatch::noteExportRefusal();
        req->send(503, "text/plain", "no memory for export");
        return;
    }
    r->addHeader("Content-Disposition", "attachment; filename=surface.csv");
    req->onDisconnect([idx] { releaseSurface(g_surf[idx]); });
    req->send(r);
    heapwatch::sampleDevice();
}

void onNotFound(AsyncWebServerRequest* req) {
    // Phones type half a URL; send them to the page rather than an error.
    req->redirect("/");
}

} // namespace

bool start() {
    if (g_on) return true;

    const int ssidIdx = g_settings.find("AP_SSID");
    const int passIdx = g_settings.find("AP_PASS");
    const String base = ssidIdx >= 0 ? String(g_settings.getString(ssidIdx)) : String("ESP-CCR");
    const String pass = passIdx >= 0 ? String(g_settings.getString(passIdx)) : String("diveonly");

    WiFi.persistent(false);   // a soft AP must never wear flash for a reconnect
    WiFi.mode(WIFI_AP);       // must precede the MAC read below

    // Suffix with the MAC tail: on a bench with three boards, "which AP is
    // mine" must be answerable without a label, and a phone that joined once has
    // to be able to rejoin after every dive.
    //
    // Read after WiFi.mode() because that is the order that is defined to work,
    // and remember it once so the name cannot drift. Measured on the bench
    // 2026-11-23 rather than assumed: reading the MAC before or after the mode
    // call makes NO observable difference, because WiFi.macAddress() returns the
    // core's cached address without touching a stopped driver. So this is not
    // what causes "esp_wifi_get_mac failed with 12289" on the console — that
    // line is ESP-IDF's own read inside esp_wifi_stop(); the Arduino WiFi library
    // never calls esp_wifi_get_mac at all.
    static String tail;
    if (tail.length() == 0) {
        const String mac = WiFi.macAddress();      // "AA:BB:CC:DD:EE:FF"
        if (mac.length() >= 5) {
            String hex = mac.substring(mac.length() - 5);
            hex.replace(":", "");
            tail = "-" + hex;
        }
    }
    const String ssid = base + tail;
    if (!WiFi.softAP(ssid, pass, 1, false, 4)) {
        WiFi.mode(WIFI_OFF);
        Serial.println("** web: softAP failed");
        return false;
    }

    // Captive DNS: a joined phone resolves NOTHING until something answers
    // port 53, so typing any name fails and only a raw IP would work. Answer
    // every query with the AP itself; onNotFound() then turns the visit into
    // the page. One query per service() poll — the handset task's 20 ms loop
    // keeps that responsive, and the radio is off during dives anyway.
    if (g_dns == nullptr) g_dns = new (std::nothrow) DNSServer();
    if (g_dns) {
        g_dns->setErrorReplyCode(DNSReplyCode::NoError);
        // "*" is the library's wildcard token — an empty domain does NOT
        // match and answers come back empty (verified on the wire).
        if (!g_dns->start(53, "*", WiFi.softAPIP())) {
            Serial.println("** web: captive DNS failed to bind :53");
            delete g_dns;
            g_dns = nullptr;
        }
    }

    if (g_server == nullptr) {
        g_server = new (std::nothrow) AsyncWebServer(80);
        g_ws = new (std::nothrow) AsyncWebSocket("/ws");
        if (g_server == nullptr || g_ws == nullptr) {
            Serial.println("** web: server allocation failed");
            WiFi.softAPdisconnect(true);
            WiFi.mode(WIFI_OFF);
            return false;
        }
        g_ws->onEvent(onWsEvent);
        g_server->addHandler(g_ws);
        // §1 P29 visibility: one counter at the one place EVERY request
        // passes — headers complete, before routing. Middleware, not a
        // handler list: it cannot be bypassed by path. (wreq= on HB.)
        g_server->addMiddleware([](AsyncWebServerRequest* r, ArMiddlewareNext next) {
            (void)r;
            g_webWatch.requestSeen();
            next();
        });
        g_server->on("/", HTTP_GET, serveIndex);
        g_server->on("/style.css", HTTP_GET, [](AsyncWebServerRequest* r) {
            serveAsset(r, "/style.css", "text/css");
        });
        g_server->on("/app.js", HTTP_GET,
                     [](AsyncWebServerRequest* r) { serveAsset(r, "/app.js", "text/javascript"); });
        g_server->on("/favicon.ico", HTTP_GET, serveFavicon);
        g_server->on("/dive/1.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 1); });
        g_server->on("/dive/2.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 2); });
        g_server->on("/dive/3.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 3); });
        g_server->on("/dive/4.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 4); });
        g_server->on("/dive/5.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 5); });
        g_server->on("/dive/6.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 6); });
        g_server->on("/dive/7.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 7); });
        g_server->on("/dive/8.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 8); });
        g_server->on("/dive/9.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 9); });
        g_server->on("/dive/10.csv", HTTP_GET, [](AsyncWebServerRequest* r) { serveDiveCsv(r, 10); });
        g_server->on("/surface.csv", HTTP_GET, serveSurfaceCsv);
        g_server->onNotFound(onNotFound);
    }
    if (!g_vlogHooked) {   // install once, survive web restarts across dives
        g_prevVlog = esp_log_set_vprintf(webWatchVprintf);
        g_vlogHooked = true;
    }
    g_server->begin();
    g_ws->cleanupClients();   // sockets that died with the radio on the last dive
    g_on = true;
    heapwatch::sampleDevice();
    Serial.printf("web: AP \"%s\" on %s (heap %lu)\n", ssid.c_str(),
                  WiFi.softAPIP().toString().c_str(), (unsigned long)ESP.getFreeHeap());
    return true;
}

void stop() {
    if (!g_on) return;
    // No closeAll() here: the command path may be inside a client's own
    // callback, and destroying a socket underneath its own handler is how
    // async stacks get use-after-frees. The radio going down ends the
    // connections; start() cleans the leftovers up.
    if (g_dns) {
        g_dns->stop();
        delete g_dns;
        g_dns = nullptr;  // :53 belongs to nobody while the radio is down
    }
    WiFi.softAPdisconnect(true);
    // Drain, then stop. The deauth of any associated station is asynchronous:
    // the driver's worker (ppTask) is still inside an ioctl when this returns.
    // esp_wifi_stop() across that window asserts inside the driver —
    // `spinlock_acquire` in semphr_give_wrapper — and that is a reboot, not a
    // warning. Observed on the bench 2026-11-23 from the dive-start radio drop.
    // The pause belongs here rather than in the caller: this runs on loopTask,
    // which has no control duty, and never in the task answering a client.
    delay(250);
    WiFi.mode(WIFI_OFF);
    g_on = false;
    // Deliberately nothing here touches g_ws. Its client list keeps the dead
    // sockets until start() runs cleanupClients() on the way back up, and
    // AsyncWebSocket::enable() is NOT a way to close them (in 3.12.1 it only
    // gates canHandle(), i.e. whether a new upgrade is accepted), so a call to
    // it here would be a no-op dressed up as teardown.
    // No reason suffix here: since the radio policy (2026-11-26) this teardown
    // runs for depth and idle just as much as for dives, and this module does
    // not know which. The policy prints the one reason-bearing line per
    // transition on loopTask (main.cpp: `wifi: radio down (<cause>)`).
    Serial.println("web: radio off");
}

// Radio intent is state; the action belongs on loopTask. See web_server.h.
volatile bool g_radioWanted = true;
volatile bool g_radioChange = false;

void setRadio(bool on) {
    g_radioWanted = on;
    g_radioChange = true;
}

bool radioPending() { return g_radioChange && (g_radioWanted != g_on); }

void serviceRadio() {
    if (!g_radioChange) return;
    g_radioChange = false;
    if (g_radioWanted == g_on) return;
    if (g_radioWanted) start();
    else stop();
}

void service() {
    // Polled by the handset task (its loop is the firmware's one general
    // 20 ms poller). Non-blocking: parsePacket() only moves a datagram if
    // one is actually waiting, so an idle radio costs one select here.
    if (g_dns) g_dns->processNextRequest();
}

bool isOn() { return g_on; }

size_t clientCount() { return g_ws ? g_ws->count() : 0; }

uint8_t stationCount() {
    // The driver's answer, capped to uint8_t (an AP this tiny will never see
    // 255 stations; the cap is for the policy's signature, not the hardware).
    // Read on loopTask only — the same task that performs radio teardowns,
    // so this ioctl never lands on a task with control duty.
    if (!g_on) return 0;
    const uint8_t n = static_cast<uint8_t>(WiFi.softAPgetStationNum());
    return n > 10u ? 10u : n;
}

} // namespace web
} // namespace comms
