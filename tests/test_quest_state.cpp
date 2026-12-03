// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A quest record's state write: FUN_00544350 keeps EDX's low byte at
// +0xc, frozen from tools/emu/quest_state.py.

#include <quests.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { std::uint32_t passed; int kept; };

constexpr Case kCases[] = {
#include "quest_state_cases.inc"
};

}  // namespace

int main() try {
    for (const auto& test : kCases) {
        int state = -1;
        d2d::rules::quest::state_to(state, static_cast<int>(test.passed));
        assert(state == test.kept);
    }
    std::printf("OK: %zu quest state writes match game.exe\n", std::size(kCases));
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_state: %s\n", error.what());
    return 1;
}
