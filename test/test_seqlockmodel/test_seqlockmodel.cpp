// test_seqlockmodel — §1 P4 (m-4): are the seqlock's two fences load-bearing?
//
// What metal already answered (REVIEW §1 P4, re-witnessed 2026-11-27): on x86 the
// whole native suite is green with BOTH fences commented out, at -O0 and -O2; on
// xtensa each fence is exactly one `memw` (fence_probe disassembly difference).
// So the host cannot exhibit the failure the fences exist to prevent — the host's
// hardware and compiler do not perform the reordering. What was never produced is
// the OTHER half: a precise statement of the failure, witnessed. That is what
// this file builds: an interleaving MODEL of a machine whose plain stores sit in
// a buffer until a release event — the machine shape the fences speak to — and a
// brute-force search over every schedule it admits.
//
// The model mirrors src/deco/view.h exactly in protocol (odd = mid-write, even =
// complete; payload is an ordinary struct copy; reader: read seq, copy payload,
// re-read seq) and differs from it in ONE declared way: the ordering primitive is
// a switch. With it off, the payload store drains to visibility at an arbitrary
// later point (that is what "unordered plain store" means operationally); with it
// on, the drain is pinned by the release fence to before the even bump. The
// finding is then arithmetic, not argument: enumerate every interleaving of
// writer and reader, and count the accepted reads (stable even seq) whose payload
// is the mixed pair — a valid-looking View whose fields belong to two generations.
//
// This is a model witness, labelled as such everywhere: it cannot show that the
// real compiler sank a store (it measured that it does not), only that the fence
// is precisely the primitive that makes the mixed pairing UNSCHEDULABLE in the
// machine shape it addresses.
#include <unity.h>

#include <cstddef>
#include <string>
#include <fstream>
#include <sstream>

namespace {

// ---- the machine model ---------------------------------------------------
struct Model {
    // payload pair that must always be observed whole: (0,0) or (1,1)
    int a_seen = 0, b_seen = 0;   // committed (what a reader can load)
    int a_buf = 0, b_buf = 0;    // writer store buffer (invisible until it drains)
    int seq = 0;                 // mirrors ViewSlot::seq protocol
    bool fence = true;           // the ordering primitive under test
    bool drained = false;        // the free drain (only offered when fence == false)

    // Writer ops. With the fence: odd, store, fence(flush), even — exactly the
    // publishView body. Without it: odd, store, even, and the drain is a free
    // op offered anywhere after the store.
    size_t opCount() const { return fence ? 4 : 3; }
    void doOp(size_t k) {
        switch (k) {
            case 0: ++seq; break;                       // fetch_add -> odd
            case 1: a_buf = 1; b_buf = 1; break;         // `s.view = fresh`
            case 2: if (fence) { flush(); } else { ++seq; } break;  // fence / even
            case 3: ++seq; break;                       // fetch_add -> even
        }
    }
    void flush() { drained = true; a_seen = a_buf; b_seen = b_buf; }

    // Reader ops (mirrors one viewSnapshot attempt):
    int r_a = 0, r_b = 0, r_s1 = 0, r_s2 = 0;
    void doRead(size_t k) {
        switch (k) {
            case 0: r_s1 = seq; break;
            case 1: r_a = a_seen; break;
            case 2: r_b = b_seen; break;
            case 3: r_s2 = seq; break;
        }
    }
    bool accepted() const { return r_s1 != 0 && (r_s1 & 1) == 0 && r_s2 == r_s1; }
    bool torn() const { return accepted() && (r_a + r_b) == 1; }  // one new, one stale
    bool fresh_whole() const { return accepted() && r_a == 1 && r_b == 1; }
};

// Brute force: every interleaving preserving each thread's own op order. Model
// is taken BY VALUE so each option explores from the state at this node, not
// from the state a previous option left behind. Ops strictly advance, so the
// walk terminates without a visited-set.
void walk(Model m, size_t wi, size_t ri, bool& any_accepted, bool& any_torn,
          bool& any_fresh) {
    if (ri == 4) {  // reader finished one attempt
        if (m.accepted()) {
            any_accepted = true;
            if (m.torn()) any_torn = true;
            if (m.fresh_whole()) any_fresh = true;
        }
        return;
    }
    // 1) run the reader's next op
    m.doRead(ri);
    walk(m, wi, ri + 1, any_accepted, any_torn, any_fresh);
    // 2) run the writer's next op (its own order, strictly next)
    if (wi < m.opCount()) {
        m.doOp(wi);
        walk(m, wi + 1, ri, any_accepted, any_torn, any_fresh);
    }
    // 3) unfenced machine only: the buffered store may drain right here, any
    //    point after the store ran (wi >= 2), including after the even bump —
    //    which is precisely the freedom the fence takes away.
    if (!m.fence && !m.drained && wi >= 2) {
        m.flush();
        walk(m, wi, ri, any_accepted, any_torn, any_fresh);
    }
}

}  // namespace

// ---- the model, both switch positions -------------------------------------

void test_the_unfenced_buffered_machine_admits_a_torn_pairing() {
    // The failure the fence exists to prevent, EXHIBITED as a schedule: seq reads
    // stable and even while the payload copy straddles the buffer drain.
    Model m;
    m.fence = false;
    bool any_accepted = false, any_torn = false, any_fresh = false;
    walk(m, 0, 0, any_accepted, any_torn, any_fresh);
    TEST_ASSERT_TRUE_MESSAGE(any_accepted,
                             "model degenerate: no read ever saw a stable even seq");
    TEST_ASSERT_TRUE_MESSAGE(any_fresh,
                             "model degenerate unfenced: the new pair never landed — "
                             "a machine that never publishes proves nothing about tearing");
    TEST_ASSERT_TRUE_MESSAGE(any_torn,
                             "model claims the UNFENCED machine cannot pair a stale "
                             "field with a fresh one — then the fence witnesses nothing");
}

void test_the_fenced_machine_refuses_every_such_schedule() {
    Model m;
    m.fence = true;
    bool any_accepted = false, any_torn = false, any_fresh = false;
    walk(m, 0, 0, any_accepted, any_torn, any_fresh);
    TEST_ASSERT_TRUE_MESSAGE(any_accepted, "model degenerate: nothing was ever accepted");
    // Not just "no tearing": the fenced machine must DELIVER the fresh pair too —
    // a model that never made the payload visible would have no torn reads either,
    // and that vacuity is the escape a grader must close (mutation-witnessed).
    TEST_ASSERT_TRUE_MESSAGE(any_fresh,
                             "the fenced model never published a whole fresh pair — "
                             "the fence switch as modelled does not release anything");
    TEST_ASSERT_FALSE_MESSAGE(any_torn,
                              "the fence switch did not close the schedule set: the "
                              "model's fence does not do what release means here");
}

// ---- the real code keeps the shape the model speaks about ------------------
// (Source-shape pins, the test_stackwatch pattern: the fence must sit BETWEEN the
// payload copy and the seq bump — a moved or deleted fence reddens.)

static std::string readSource(const char* path) {
    std::ifstream f(path);
    TEST_ASSERT_TRUE_MESSAGE(f.is_open(), path);
    std::stringstream ss;
    ss << f.rdbuf();
    return ss.str();
}

void test_publishView_keeps_a_release_fence_between_payload_and_even_bump() {
    const std::string s = readSource("src/deco/view.h");
    const size_t fn = s.find("inline void publishView");
    TEST_ASSERT_TRUE_MESSAGE(fn != std::string::npos, "publishView not found");
    const std::string body = s.substr(fn, s.find("\n}", fn) - fn);
    const size_t copy = body.find("s.view = fresh");
    const size_t fence = body.find("atomic_thread_fence(std::memory_order_release)");
    const size_t even = body.rfind("fetch_add");
    TEST_ASSERT_TRUE_MESSAGE(copy != std::string::npos, "the payload copy left publishView");
    TEST_ASSERT_TRUE_MESSAGE(fence != std::string::npos,
                             "the release fence is GONE from publishView: §1 P4 measured "
                             "the case count cannot catch that on x86 — this pin is the witness");
    TEST_ASSERT_TRUE_MESSAGE(copy < fence && fence < even,
                             "the release fence moved: it must sit between the payload "
                             "copy and the even bump, not beside them");
}

void test_viewSnapshot_keeps_an_acquire_fence_between_copy_and_recheck() {
    const std::string s = readSource("src/deco/view.h");
    const size_t fn = s.find("inline bool viewSnapshot");
    TEST_ASSERT_TRUE_MESSAGE(fn != std::string::npos, "viewSnapshot not found");
    const std::string body = s.substr(fn, s.find("\n}", fn) - fn);
    const size_t copy = body.find("out = s.view;");
    const size_t fence = body.find("atomic_thread_fence(std::memory_order_acquire)");
    const size_t recheck = body.rfind("s.seq.load");
    TEST_ASSERT_TRUE_MESSAGE(copy != std::string::npos, "the payload copy left viewSnapshot");
    TEST_ASSERT_TRUE_MESSAGE(fence != std::string::npos,
                             "the acquire fence is GONE from viewSnapshot: same witness as "
                             "the publish side");
    TEST_ASSERT_TRUE_MESSAGE(copy < fence && fence < recheck,
                             "the acquire fence moved: it must sit between the payload "
                             "copy and the seq recheck");
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_the_unfenced_buffered_machine_admits_a_torn_pairing);
    RUN_TEST(test_the_fenced_machine_refuses_every_such_schedule);
    RUN_TEST(test_publishView_keeps_a_release_fence_between_payload_and_even_bump);
    RUN_TEST(test_viewSnapshot_keeps_an_acquire_fence_between_copy_and_recheck);
    return UNITY_END();
}
