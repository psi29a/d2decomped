// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Hadriel's lines and "!" (FUN_005b6940, FUN_005b69f0): the Hellforge while it's ahead, then Diablo while he lives.

#include <act4/hadriel.hpp>
#include <quest.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

int main() try {
    QuestBits bits{};
    const auto line = [&](bool diablo_dead) {
        const auto lines = Hadriel::talk(bits, Hadriel::kNpc, diablo_dead);
        assert(lines.size() <= 1 && (lines.empty() || lines[0].greet));
        return lines.empty() ? 0 : lines[0].string;
    };
    assert(line(false) == 668 && Hadriel::alert(bits, Hadriel::kNpc));
    assert(Hadriel::talk(bits, 251, false).empty() && !Hadriel::alert(bits, 251));
    for (const int done : { 0, 1, 13 }) {
        bits = {};
        quest::set(bits, 0x1b, done);
        assert(line(false) == 669 && line(true) == 0 && Hadriel::alert(bits, Hadriel::kNpc));
        quest::set(bits, 0x1a, done == 1 ? 0 : 13);
        assert(!Hadriel::alert(bits, Hadriel::kNpc));
    }
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hadriel: %s\n", error.what());
    return 1;
}
