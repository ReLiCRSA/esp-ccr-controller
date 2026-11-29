// ============================================================================
// test_exportlock — a dive that is open cannot be exported, from either
// transport, and both transports say the same sentence.
//
// `LOG EXPORT n` on the handset has been dive-locked since 2026-11-27 and
// test_router grades that. The web's `GET /dive/<n>.csv` was left OPEN in the
// same sentence, with a reason ("async_tcp is unregistered from the watchdog").
// The reason is about the handset pump; the cost of an export is the SPI flash
// the live dive file is being written to. And the route was only ever closed by
// somebody else's policy: DIVE START takes the radio down and `WIFI ON` is
// refused mid-dive, so on the board today an open dive has no AP under it — the
// window is shut three modules away, by a radio policy free to change, while
// this route's own comment said it was open. The review asked for a `worst=`
// number there (§1 P2) and never got one, so the configuration is closed by
// policy at the route itself instead — the same shape that closed the handset
// route.
//
// `src/comms/web_server.cpp` is excluded from the host build (it needs
// AsyncWebServer and LittleFS), so the web half cannot be executed here. What
// CAN be graded, and is:
//
//   * the rule itself, executed — comms/export_lock.h is header-only and is the
//     only place the decision and its words exist;
//   * that both callers actually ask it, and neither re-types the sentence. A
//     literal that survives in a caller is a second rule that drifts: the two
//     routes already drifted once, and the drift was written down as a design
//     choice in four documents;
//   * ordering inside serveDiveCsv: the refusal must precede opening the file
//     and reading its first row, or "refused" still pays the seek;
//   * that a STREAMED export asks the rule again per chunk (export_lock.h's
//     csvStreamMayContinue), treats unknown as diving there too, and ends
//     through a counted abort — the read is spread over seconds now, so one
//     decision at the request cannot cover a dive edge in the middle;
//   * that a cut stream is visible on both sides: the page compares the file's
//     promised row count with what arrived, and the board counts the cut.
//   * the page renders the refusal as a verdict. A 409 body fed to the CSV
//     parser reads as "no readable records" — an empty dive instead of the
//     reason the board gave.
//
// What the bench witnesses, and how narrowly. The mid-dive refusal has a metal
// artifact, but the window is a few hundred milliseconds wide: DIVE START posts the
// dive gate before it raises the radio action, so a station associated at the edge
// is answered until the AP comes down — measured 2026-11-28: 409 at +146/+251/+309 ms,
// silence by +710 ms. `tools/web_probe.py --handset <port> --dive-cycle
// --export-lock` drives that race and grades it four ways (the artifacts are
// logs/webprobe_exportlock_20261128_run3.log and _run4.log), and reports NOT
// EVALUATED when a run catches no window, because a PASS here must not be cheap.
// The surface half — the same URL answering rows for a closed dive — is the claim
// that this lock did not also close the case that matters, and it is in the same leg.
//
// The scans fail loudly when a file cannot be read: a missing file is a red
// test, not a skipped one (same rule as test_numfmt and test_flaglabels).
// ============================================================================
#include <unity.h>

#include <cstdio>
#include <cstring>
#include <string>

#include "comms/export_lock.h"

namespace {

std::string readFile(const char* path) {
    FILE* f = std::fopen(path, "rb");
    if (!f) return "";
    std::string out;
    char buf[8192];
    size_t n = 0;
    while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) out.append(buf, n);
    std::fclose(f);
    return out;
}

// The body of one function, from its definition to the next top-level
// definition. Enough to order statements inside one route without pretending
// to be a parser. `stop` narrows the window when the region is a switch arm:
// without it, a scan of one `case` runs on into the next one and every check
// over it passes or fails together.
std::string body(const std::string& src, const char* header, const char* stop = "\nvoid ") {
    const size_t at = src.find(header);
    if (at == std::string::npos) return "";
    const size_t next = src.find(stop, at + std::strlen(header));
    return src.substr(at, next == std::string::npos ? std::string::npos : next - at);
}

// The sentence on the wire. docs/HANDSET_PROTOCOL.md §5 publishes it, the
// handset parses it, and it is append-only vocabulary: changing a word here is
// a protocol change, so it is pinned to the document that owns it as well as
// asserted as a value.
const char* const kWords = "export locked in dive";

// Counts occurrences, not lines: one line can carry two of them, and a check
// that only asks "does this string exist somewhere" passes when half of a pair
// is deleted — measured, see logs/exportlock_mutation_20261128.log M9.
int count(const std::string& s, const char* what) {
    int n = 0;
    for (size_t at = s.find(what); at != std::string::npos; at = s.find(what, at + 1)) ++n;
    return n;
}

}  // namespace

void setUp() {}
void tearDown() {}

// The rule, executed. Surface: an export is allowed. Dive open: refused, with
// the handset's words and an HTTP code that is not a silent 200-with-text.
void test_the_rule_surface_allows_and_a_dive_refuses() {
    const comms::exportlock::Decision s = comms::exportlock::decide(false);
    TEST_ASSERT_FALSE_MESSAGE(s.locked,
                              "a surface export was refused: a closed dive must "
                              "stay readable from the browser, that is how the "
                              "dive gets looked at after the dive");
    TEST_ASSERT_EQUAL_INT_MESSAGE(200, s.httpStatus,
                                  "an allowed export must not answer an error code");

    const comms::exportlock::Decision d = comms::exportlock::decide(true);
    TEST_ASSERT_TRUE_MESSAGE(d.locked,
                             "a mid-dive export was allowed: the live dive file "
                             "and a whole-dive read would share one SPI flash");
    TEST_ASSERT_EQUAL_INT_MESSAGE(409, d.httpStatus,
                                  "the web's refusal must be 409 Conflict, not 404 "
                                  "('no such dive' is a lie about the dive) and not "
                                  "a 200 carrying a sentence the CSV parser eats");
}

// One vocabulary, in one file. The handset replies `ERR <words>` and the web
// answers HTTP <code> <words>; a client on either transport should learn the
// same fact.
void test_the_words_are_the_published_protocol_sentence() {
    TEST_ASSERT_EQUAL_STRING(kWords, comms::exportlock::decide(true).words);

    const std::string doc = readFile("docs/HANDSET_PROTOCOL.md");
    TEST_ASSERT_MESSAGE(!doc.empty(),
                        "cannot read docs/HANDSET_PROTOCOL.md — run from the project root");
    const std::string want = std::string("ERR ") + kWords;
    TEST_ASSERT_MESSAGE(doc.find(want) != std::string::npos,
                        "docs/HANDSET_PROTOCOL.md no longer publishes this ERR text: "
                        "the refusal the board gives is not the refusal a handset is built against");
}

// Both callers ask the rule; neither re-types it. A literal left in a caller is
// a second copy of the rule, and copies drift — which is exactly what happened
// to these two routes.
void test_both_transports_ask_the_rule_and_neither_owns_the_words() {
    const std::string router = readFile("src/comms/cmd_router.cpp");
    const std::string web = readFile("src/comms/web_server.cpp");
    TEST_ASSERT_MESSAGE(!router.empty(), "cannot read src/comms/cmd_router.cpp");
    TEST_ASSERT_MESSAGE(!web.empty(), "cannot read src/comms/web_server.cpp");

    TEST_ASSERT_MESSAGE(body(router, "case Kind::LOG_EXPORT", "case Kind::WIFI").find("exportlock::decide")
                            != std::string::npos,
                        "the handset's LOG EXPORT no longer asks exportlock::decide: "
                        "it has its own copy of the rule again");
    TEST_ASSERT_MESSAGE(body(web, "void serveDiveCsv").find("exportlock::decide")
                            != std::string::npos,
                        "GET /dive/<n>.csv no longer asks exportlock::decide: the web "
                        "route is open during a dive again");

    const char* errLiteral = "\"export locked in dive\"";
    TEST_ASSERT_MESSAGE(router.find(errLiteral) == std::string::npos,
                        "src/comms/cmd_router.cpp re-types the refusal: the words belong "
                        "to export_lock.h, and two copies are how they drift");
    TEST_ASSERT_MESSAGE(web.find(errLiteral) == std::string::npos,
                        "src/comms/web_server.cpp re-types the refusal: same reason");
}

// Ordering inside the web route. A refusal that happens after the file is
// opened and the first row is read refuses the ANSWER and still pays the cost:
// the seek, and the flash read this decision exists to avoid.
void test_the_web_refusal_happens_before_it_pays_for_an_export() {
    const std::string f = body(readFile("src/comms/web_server.cpp"), "void serveDiveCsv");
    TEST_ASSERT_MESSAGE(!f.empty(), "cannot find serveDiveCsv in src/comms/web_server.cpp");

    const size_t decideAt = f.find("exportlock::decide");
    const size_t openAt = f.find("diveLogStreamOpen");
    const size_t readAt = f.find("logfmt::csvRowNext");
    TEST_ASSERT_TRUE_MESSAGE(decideAt != std::string::npos, "serveDiveCsv does not decide");
    TEST_ASSERT_TRUE_MESSAGE(openAt != std::string::npos,
                             "serveDiveCsv changed shape: no diveLogStreamOpen to order "
                             "against — update this test deliberately, not by deleting it");
    TEST_ASSERT_TRUE_MESSAGE(readAt != std::string::npos, "serveDiveCsv does not read the dive");
    TEST_ASSERT_TRUE_MESSAGE(decideAt < openAt && decideAt < readAt,
                             "the lock moved after the file open or the first row read: a "
                             "refused export must cost no seek and no flash read");

    // The state is the chain's, asked from the router that took the radio down
    // at DIVE START. And an absent router is treated as diving: not knowing is
    // not a licence to read the flash. This string is deliberately exact.
    TEST_ASSERT_MESSAGE(f.find("rt ? rt->diving() : true") != std::string::npos,
                        "serveDiveCsv no longer asks the router and treats 'unknown' as "
                        "diving: inferring dive state from a live socket is how this route "
                        "would quietly depend on the radio policy instead of on the dive");
}

// A streamed export is not one decision at the request: the read now runs over
// seconds, so the same rule has to be asked again at every chunk boundary. This
// grades the three things that make that true — the filler asks the header's rule
// (not its own copy), it treats the unknown as diving for the same reason the
// request-time decision does, and the two routes both do it.
void test_a_streamed_export_asks_the_rule_again_at_every_chunk() {
    const std::string web = readFile("src/comms/web_server.cpp");
    TEST_ASSERT_MESSAGE(!web.empty(), "cannot read src/comms/web_server.cpp");

    const std::string f = body(web, "size_t fillDive(", "\nsize_t fillSurface(");
    TEST_ASSERT_MESSAGE(!f.empty(), "cannot find fillDive in src/comms/web_server.cpp");
    TEST_ASSERT_MESSAGE(f.find("exportlock::csvStreamMayContinue") != std::string::npos,
                        "the dive CSV filler no longer re-asks the export rule per chunk: "
                        "a dive opening mid-download would leave a whole-dive flash read "
                        "running over the live dive file — the exposure §1 P2 was closed "
                        "as a policy precisely because it was never measurable");
    TEST_ASSERT_MESSAGE(f.find("rt ? rt->diving() : true") != std::string::npos,
                        "the per-chunk recheck stopped treating 'unknown' as diving: the "
                        "chunk path would be the one place the unknown is allowed to read "
                        "the flash");
    // The chunk path may not invent its own sentence or its own idea of what a
    // cut stream means: it ends through the route's abort helper.
    TEST_ASSERT_MESSAGE(f.find("abortDive(") != std::string::npos,
                        "fillDive stopped ending the stream through abortDive: an uncounted "
                        "cut is a truncated download with nothing saying it was cut");
    TEST_ASSERT_MESSAGE(web.find("\"export locked in dive\"") == std::string::npos,
                        "src/comms/web_server.cpp re-types the refusal again: the chunk "
                        "path would be a second owner of the sentence");

    // The surface route has no dive lock — its records are about the machine, not
    // an open dive — but it must still stop when the file is rewritten under it,
    // and end through its own counted abort.
    const std::string sf = body(web, "size_t fillSurface(");
    TEST_ASSERT_MESSAGE(!sf.empty(), "cannot find fillSurface in src/comms/web_server.cpp");
    TEST_ASSERT_MESSAGE(sf.find("surfaceLogCompactions()") != std::string::npos,
                        "the surface CSV filler no longer watches the store's compaction "
                        "counter: a compaction moves records, and a download spanning one "
                        "would send rows from two generations of the same file");
    TEST_ASSERT_MESSAGE(sf.find("abortSurface(") != std::string::npos,
                        "fillSurface stopped ending the stream through abortSurface");
}

// A stream that is cut cannot change its status code: the 200 is on the wire.
// So the honesty has to come from the two places that CAN see it — the file's
// identity row on the client, the board's counter on the console — and neither
// may be quietly replaced by a new sentence nobody asked for.
void test_a_cut_stream_is_visible_on_both_sides() {
    const std::string web = readFile("src/comms/web_server.cpp");
    const std::string page = readFile("src/comms/web_page.h");
    TEST_ASSERT_MESSAGE(!web.empty() && !page.empty(), "cannot read the web module");

    // Client side: both views compare the file's own promised counts with the
    // rows that arrived. The surface view compares its identity row (the only
    // row with a count); the dive view compares the M, trailer's snapshot and
    // event counts, and flags a missing trailer as truncation in its own right.
    // Without those comparisons a cut download reads as a legitimately short file.
    TEST_ASSERT_MESSAGE(page.find("header says") != std::string::npos &&
                            page.find("arrived: file truncated") != std::string::npos,
                        "the surface view no longer compares the identity row's count with "
                        "what arrived");
    TEST_ASSERT_MESSAGE(page.find("trailer says") != std::string::npos,
                        "the dive view no longer compares the M, trailer's promised counts "
                        "with the rows that arrived");
    TEST_ASSERT_MESSAGE(page.find("no trailer row: file truncated") != std::string::npos,
                        "the dive view stopped treating a missing M, trailer as a truncated "
                        "download: a stream cut before the last row would render as a "
                        "complete short dive");

    // Board side: the abort helpers count, and no route ends a stream by
    // returning zero without going through one.
    TEST_ASSERT_EQUAL_INT_MESSAGE(2, count(web, "heapwatch::noteExportAborted()"),
                                  "a cut export stream is no longer counted where the "
                                  "console and GET HEAP can see it");
    for (const char* fn : {"size_t fillDive(", "size_t fillSurface("}) {
        const std::string f = body(web, fn);
        TEST_ASSERT_MESSAGE(f.find("releaseDive(") != std::string::npos ||
                                f.find("releaseSurface(") != std::string::npos,
                            (std::string(fn) + " ends a stream without releasing its file "
                                              "handle through the route's release helper: a "
                                              "leaked handle is a download slot lost for the "
                                              "rest of the boot").c_str());
    }
}

// The page must render a refusal as the board's verdict. Before this, a 409
// body went to the CSV parser and the diver read "no readable records".
void test_the_page_shows_the_refusal_instead_of_parsing_it_as_a_file() {
    const std::string page = readFile("src/comms/web_page.h");
    const std::string flashed = readFile("data/index.html");
    TEST_ASSERT_MESSAGE(!page.empty(), "cannot read src/comms/web_page.h");
    TEST_ASSERT_MESSAGE(!flashed.empty(), "cannot read data/index.html — the flashed page copy");

    // Non-200 is branched on, not fed to the parser.
    TEST_ASSERT_MESSAGE(body(page, "function showDive").find("res.ok") != std::string::npos,
                        "showDive no longer branches on the HTTP status: the refusal body "
                        "goes back into the CSV parser");
    // The controls carry the lock the board enforces, and BOTH of them do: the
    // dive row has a `view` button and a `csv` link, and a row where only one of
    // them carries the state is a row that lies about half the exports.
    TEST_ASSERT_EQUAL_INT_MESSAGE(2, count(page, "class='act diveexport'"),
                                  "the dive list's export controls no longer both carry the "
                                  "dive-lock state (the view button and the csv link)");
    // The tooltip's words are the board's, not a paraphrase. The page is a string
    // literal and cannot include the header, so this is where that join is graded.
    const std::string decl = std::string("var EXPORTLOCKED=\"") + kWords + "\"";
    TEST_ASSERT_MESSAGE(page.find(decl) != std::string::npos,
                        "the page's dive-lock tooltip no longer carries export_lock.h's "
                        "sentence: a client on either transport should learn the same fact");
    // Both copies agree — src/comms/web_page.h is the only served copy and
    // data/index.html is its generated twin (tools/sync_webdata.py).
    TEST_ASSERT_MESSAGE(flashed.find(decl) != std::string::npos,
                        "data/index.html does not carry the same sentence: regenerate it "
                        "with tools/sync_webdata.py");
    TEST_ASSERT_EQUAL_INT_MESSAGE(2, count(flashed, "class='act diveexport'"),
                                  "data/index.html is stale: regenerate it with tools/sync_webdata.py");
    TEST_ASSERT_MESSAGE(body(flashed, "function showDive").find("res.ok") != std::string::npos,
                        "the flashed page does not branch on the status either — regenerate "
                        "data/index.html with tools/sync_webdata.py");
}

// `LOG LIST` stays open on both transports, and that is a decision worth a
// red test: a reader that locks the list too leaves a diver unable to find the
// dive they just closed. Graded where it is implemented — the router answers
// LOG LIST without consulting the lock.
void test_the_list_stays_open_while_the_export_is_locked() {
    const std::string router = readFile("src/comms/cmd_router.cpp");
    const std::string list = body(router, "case Kind::LOG_LIST", "case Kind::LOG_EXPORT");
    TEST_ASSERT_MESSAGE(!list.empty(), "cannot find the LOG LIST case in cmd_router.cpp");
    TEST_ASSERT_MESSAGE(list.find("exportlock::decide") == std::string::npos,
                        "LOG LIST now consults the export lock too: ten slot headers is one "
                        "bounded scan, not a stream, and refusing it strands a diver at the "
                        "surface with no way to find their dive");
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_the_rule_surface_allows_and_a_dive_refuses);
    RUN_TEST(test_the_words_are_the_published_protocol_sentence);
    RUN_TEST(test_both_transports_ask_the_rule_and_neither_owns_the_words);
    RUN_TEST(test_the_web_refusal_happens_before_it_pays_for_an_export);
    RUN_TEST(test_a_streamed_export_asks_the_rule_again_at_every_chunk);
    RUN_TEST(test_a_cut_stream_is_visible_on_both_sides);
    RUN_TEST(test_the_page_shows_the_refusal_instead_of_parsing_it_as_a_file);
    RUN_TEST(test_the_list_stays_open_while_the_export_is_locked);
    return UNITY_END();
}
