// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A guided missile's frame (pSrvDoFunc 7: Guided Arrow, Bone Spirit), as tools/emu/guided.py runs game.exe's
// FUN_005ae780: `--guided` reads its cases (`owner town flags target param1 left apart`) and prints each with
// `ends`, `turns` or `flies` (rules::guided_frame). Without arguments: the rule on a few frames (no game data).

#include <missiles.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>

namespace {

int guided_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int owner = 0, town = 0, flags = 0, target = 0, param1 = 0, left = 0, apart = 0;
        if (!(fields >> owner >> town >> flags >> target >> param1 >> left >> apart)) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        // The case's owner 1 is alive; its target 1 alive and the owner's foe, with flags bit 1 (it has one).
        const auto frame = d2d::rules::guided_frame(owner == 1, town != 0, (flags & 1) != 0 && target == 1, param1, left, apart);
        std::printf("%s | %s\n", line.c_str(), frame == d2d::rules::GuidedFrame::ends ? "ends" : frame == d2d::rules::GuidedFrame::turns ? "turns" : "flies");
    }
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--guided") return guided_cases();
    using d2d::rules::guided_frame;
    using d2d::rules::GuidedFrame;
    // Bone Spirit (Param1 5, Range 128): it turns on frames left 125, 120 ..., not on its age's multiples of 5.
    assert(guided_frame(true, false, true, 5, 125, 10) == GuidedFrame::turns);
    assert(guided_frame(true, false, true, 5, 128, 10) == GuidedFrame::flies);
    // Only 4..24 off; Param1 0 is 5; no foe, no turn; a dead owner or a town ends it.
    assert(guided_frame(true, false, true, 5, 125, 3) == GuidedFrame::flies && guided_frame(true, false, true, 5, 125, 25) == GuidedFrame::flies);
    assert(guided_frame(true, false, true, 0, 125, 24) == GuidedFrame::turns && guided_frame(true, false, false, 5, 125, 10) == GuidedFrame::flies);
    assert(guided_frame(false, false, true, 5, 125, 10) == GuidedFrame::ends && guided_frame(true, true, true, 5, 125, 10) == GuidedFrame::ends);
    std::puts("OK: a guided missile turns, flies on or ends as FUN_005ae780 has it");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_guided_turn: %s\n", error.what());
    return 1;
}
