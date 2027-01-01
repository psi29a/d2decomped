// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A kick's physical damage (FUN_005d54b0) in rules::player_blow, its range and
// its one draw, against game.exe's answers (tools/emu/kick_damage.py).

#include <combat.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>

namespace {

struct KickCase { const char* line; const char* answer; };
#include "kick_damage_cases.inc"

}  // namespace

int main() try {
    for (const auto& [line, answer] : kDamageCases) {
        d2d::rules::Swing swing;
        d2d::rules::Fighter fighter;
        std::uint32_t seed = 0, want = 0, end_low = 0, end_high = 0;
        std::istringstream input(line);
        input >> swing.ed_pct >> swing.skill_lo >> swing.skill_hi >> fighter.kick_lo >> fighter.kick_hi >> fighter.kick_pct >> seed;
        std::istringstream(answer) >> want >> end_low >> end_high;
        swing.kick = true;
        swing.sure_hit = true;
        d2d::rules::Rng rng{ 1 }, unit{ seed };
        const auto blow = d2d::rules::player_blow(fighter, {}, 1, rng, swing, &unit);
        assert(blow.hit && blow.rolled == want);
        assert(unit.low == end_low && unit.high == end_high);
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_kick_damage: %s\n", error.what());
    return 1;
}
