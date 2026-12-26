// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// FUN_00452580's gate on the monster bar's unique label: none with the side-panel state 3 (FUN_0045ae90) or
// while FUN_004b3230 (an NPC talk open, DAT_007c0d29) is set.
#include <panel_view.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string_view>

// Checks the gate over every state and talk flag (FUN_00452580); --oracle prints them for the emu oracle.
int main(int argc, char** argv) try {
    using namespace d2d::rules;
    if (argc == 2 && std::string_view(argv[1]) == "--oracle") {      // "state talk made" for tools/emu/monster_label_gate.py
        for (int state = 0; state <= panel_view::kCovered; ++state)
            for (int talk = 0; talk <= 1; ++talk) std::printf("%d %d %d\n", state, talk, int(unique_label_made(state, talk != 0)));
        return 0;
    }
    assert(unique_label_made(panel_view::kWhole, false));
    assert(unique_label_made(panel_view::kRightOpen, false));
    assert(unique_label_made(panel_view::kLeftOpen, false));
    assert(!unique_label_made(panel_view::kCovered, false));                     // both panels, or a store / stash / cube
    assert(!unique_label_made(panel_view::kWhole, true));                        // a talk open
    assert(!unique_label_made(panel_view::kCovered, true));
    assert(!unique_label_made(panel_view_state(true, true, false), false));      // both sides up
    assert(unique_label_made(panel_view_state(true, false, false), false));
    std::puts("test_unique_label_gate: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_unique_label_gate: %s\n", error.what());
    return 1;
}
