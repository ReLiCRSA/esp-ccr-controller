// ============================================================================
// test_stackwatch — the decision half of the stack-headroom report.
//
// The sampling itself needs FreeRTOS, so it is one #ifdef deep in stackwatch.cpp.
// What can be tested on the host, and what actually decides whether the bench
// sees a warning, is the reduction: which task is tightest, and what "we know
// nothing yet" must never be mistaken for "there is plenty of room".
// ============================================================================
#include <unity.h>

#include <cstddef>
#include <cstdlib>
#include <fstream>
#include <sstream>

#include "util/stackwatch.h"

void setUp() {}
void tearDown() {}

void test_unsampled_is_not_plenty_of_room() {
    const uint32_t none[stackwatch::SLOT_COUNT] = {0, 0, 0, 0, 0, 0};
    size_t at = 99;
    // Everything reads 0 until each task has sampled: the answer must be 0
    // ("unknown"), never a large number that would look like a healthy margin.
    TEST_ASSERT_EQUAL_UINT32(0, stackwatch::worstOf(none, stackwatch::SLOT_COUNT, &at));
}

void test_picks_the_tightest_task() {
    const uint32_t free[stackwatch::SLOT_COUNT] = {
        1400, 300, 900, 2000, 120, 800};
    size_t at = 99;
    TEST_ASSERT_EQUAL_UINT32(120, stackwatch::worstOf(free, stackwatch::SLOT_COUNT, &at));
    TEST_ASSERT_EQUAL_UINT8(stackwatch::SLOT_UART2, at);
}

void test_ignores_tasks_that_have_not_sampled_yet() {
    // A task that has not reported must not drag the minimum to 0: that would
    // shout "stack low" on every boot before the tasks have had a turn.
    const uint32_t partial[stackwatch::SLOT_COUNT] = {900, 0, 0, 0, 0, 0};
    size_t at = 99;
    TEST_ASSERT_EQUAL_UINT32(900, stackwatch::worstOf(partial, stackwatch::SLOT_COUNT, &at));
    TEST_ASSERT_EQUAL_UINT8(stackwatch::SLOT_SENSOR, at);
}

void test_the_minimum_hides_the_task_you_care_about() {
    // Why HB carries u2stk= as well as stk=. The supervisor runs on 3072 bytes
    // and its headroom is flat no matter what a client asks for; the uart2 task
    // has 6144 and is where the command path lives. Reporting only the minimum
    // means the number on the bench belongs to a task that cannot regress, and
    // the one that overflowed on 2026-11-23 is invisible behind it.
    const uint32_t both[stackwatch::SLOT_COUNT] = {
        1600, 1900, 1700, 2132, 900, 3000};
    size_t at = 99;
    const uint32_t worst = stackwatch::worstOf(both, stackwatch::SLOT_COUNT, &at);
    TEST_ASSERT_EQUAL_UINT32(900, worst);
    TEST_ASSERT_EQUAL_UINT8(stackwatch::SLOT_UART2, at);

    // Now the reported situation on the board: uart2 has room, so the minimum
    // is the supervisor's, and a uart2 reading of 900 would never surface.
    const uint32_t healthy[stackwatch::SLOT_COUNT] = {
        1600, 1900, 1700, 2132, 4500, 3000};
    TEST_ASSERT_EQUAL_UINT32(1600, stackwatch::worstOf(healthy, stackwatch::SLOT_COUNT, &at));
    TEST_ASSERT_EQUAL_UINT8(stackwatch::SLOT_SENSOR, at);
    // ...which is exactly why freeFor(SLOT_UART2) needs its own field in HB.
}

void test_names_are_defined_for_every_slot() {
    for (int i = 0; i < stackwatch::SLOT_COUNT; ++i) {
        const char* n = stackwatch::name(static_cast<uint8_t>(i));
        TEST_ASSERT_NOT_NULL(n);
        TEST_ASSERT_NOT_EQUAL(0, n[0]);
    }
    TEST_ASSERT_NOT_EQUAL(0, stackwatch::name(200)[0]);   // out of range: "?"
}

// §1 P21's remedy, kept single-owner in the same breath the finding closed in:
// the control task's stack is ONE define, sized from the metered floor, and
// the site that allocates it reads that define — not a literal. Before 2026-12-04
// the size was a bare `4096` in main.cpp while the measured depth of the CAL
// AIR and pre-dive branches reached ~3.7 KB, leaving 384 B free on the task
// that holds the solenoid fuse. A literal that comes back is how the next
// deep branch goes unnoticed until it panics.
void test_the_control_stack_is_one_define_sized_from_the_measurement() {
    std::ifstream f("include/config/defaults.h");
    TEST_ASSERT_MESSAGE(f.is_open(), "cannot read include/config/defaults.h");
    std::stringstream ss;
    ss << f.rdbuf();
    const std::string def = ss.str();
    const size_t at = def.find("#define TASK_STACK_CONTROL_BYTES");
    TEST_ASSERT_MESSAGE(at != std::string::npos,
                        "the control task's stack size left defaults.h: it is the "
                        "one number §1 P21's remedy moved, and it must have a home "
                        "with the measurement that sized it");
    const std::string line = def.substr(at, def.find('\n', at) - at);
    const long bytes = std::atol(line.c_str() + line.find_last_of(" \t") + 1);
    // 3712 B is the deepest control-task usage metered on metal (a 4096 B task
    // with a 384 B floor, logs/bootstack_cmds2_20261204.log). Anything under
    // depth + the 512 B shout margin + another 512 B is re-opening P21.
    TEST_ASSERT_MESSAGE(bytes >= 3712 + 512 + 512,
                        "TASK_STACK_CONTROL_BYTES is under depth+margin: §1 P21's "
                        "measured floor sits under stackwatch's shout line again");

    std::ifstream m("src/main.cpp");
    TEST_ASSERT_MESSAGE(m.is_open(), "cannot read src/main.cpp");
    std::stringstream ms;
    ms << m.rdbuf();
    const std::string main = ms.str();
    const size_t create = main.find("xTaskCreatePinnedToCore(controlTask");
    TEST_ASSERT_TRUE(create != std::string::npos);
    const std::string site = main.substr(create, main.find(';', create) - create);
    TEST_ASSERT_MESSAGE(site.find("TASK_STACK_CONTROL_BYTES") != std::string::npos,
                        "the control task is allocated with a literal again: two "
                        "owners for one safety number, the shape that hid P21");
}

// The other half of §1 P21's residual: `stk=` is the minimum over ALL tasks, so
// without a name on it the number says "something is tight" but not what. The
// beat already holds the slot index (worstFree reports it); publishing it costs
// one appended field, and the value must come from stackwatch::name() — the one
// vocabulary — not from a second list of task names typed into main.cpp.
void test_the_beat_names_which_task_holds_the_stack_floor() {
    std::ifstream m("src/main.cpp");
    TEST_ASSERT_MESSAGE(m.is_open(), "cannot read src/main.cpp");
    std::stringstream ms;
    ms << m.rdbuf();
    const std::string main = ms.str();
    TEST_ASSERT_MESSAGE(main.find("stkslot=%s") != std::string::npos,
                        "stk= lost its name: the beat publishes a floor with no "
                        "task on it, which is how P21's floor got read as the "
                        "control task's when it was not");
    const size_t at = main.find("stkslot=%s");
    // The argument that answers it is somewhere down the printf's argument
    // list — the list is long (this beat prints 39 fields), so the search
    // window is the rest of the file rather than a slice that could cut it.
    const std::string after = main.substr(at);
    TEST_ASSERT_MESSAGE(after.find("stackwatch::name(") != std::string::npos,
                        "stkslot= is printed from something other than stackwatch::name(): "
                        "two vocabularies for one slot index");
    // An unsampled beat must not name a task: worstOf leaves the index at 0
    // when nothing has reported, and printing "sensor" there is a lie about
    // the task that has the smallest stack.
    TEST_ASSERT_MESSAGE(after.find("\"none\"") != std::string::npos,
                        "stkslot= has no none-case: before the first sample the "
                        "slot index is 0 by default, and 0 is a real task name");
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_unsampled_is_not_plenty_of_room);
    RUN_TEST(test_picks_the_tightest_task);
    RUN_TEST(test_ignores_tasks_that_have_not_sampled_yet);
    RUN_TEST(test_the_minimum_hides_the_task_you_care_about);
    RUN_TEST(test_names_are_defined_for_every_slot);
    RUN_TEST(test_the_control_stack_is_one_define_sized_from_the_measurement);
    RUN_TEST(test_the_beat_names_which_task_holds_the_stack_floor);
    return UNITY_END();
}
