// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The client's use mark (FUN_00487740 -> FUN_004c21f0): a stat list of flags 2 whose +0x18 is 0xc,
// counted down a client frame at a time by FUN_00480810 -> FUN_00627460(unit, 0) (-1, gone below 1):
// the item is refused and red for the 12 frames after its use, and a second use meanwhile marks nothing anew.

#include <use_marks.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    using namespace d2d::rules;
    std::vector<UseMark> marks;
    assert(!use_marked(marks, 7));
    use_mark(marks, 7);
    for (int frame = 1; frame < kUseMarkFrames; ++frame) {
        use_marks_frame(marks);
        assert(use_marked(marks, 7));   // frames 1..11: still on
        if (frame == 5) use_mark(marks, 7);   // FUN_006256b0 finds it: no new list, the countdown keeps
    }
    use_marks_frame(marks);
    assert(!use_marked(marks, 7) && marks.empty());   // the 12th frame takes it off
    std::printf("use marks ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_use_marks: %s\n", error.what());
    return 1;
}
