// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The client's copy of a skill's unit filter (FUN_004c5960): rules::aura_filter_takes against stock 1.14d's own
// answers on a monster and on a player (tools/emu/client_unit_filter.py). No game data needed at runtime.
#include <aura_filter.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { std::uint32_t filter; int mode, undead, boss, prime, ally, npc, flag4, flag8, town, melee, just_hit, line, taken; };

const Case kCases[] = {
#include "client_unit_filter_cases.inc"
};

const Case kPlayerCases[] = {
#include "client_unit_filter_player_cases.inc"
};

// Whether d2d answers the case as game.exe did.
bool agrees(const Case& one, bool player) {
    const d2d::rules::AuraFilterMonster unit{ .player = player, .dead = one.mode == 2, .dying = one.mode == 1, .undead = one.undead != 0, .boss = one.boss != 0,
                                              .prime_evil = one.prime != 0, .ally = one.ally != 0, .npc = one.npc != 0, .unit_flag_4 = one.flag4 != 0,
                                              .unit_flag_8 = one.flag8 != 0, .in_town = one.town != 0, .in_melee = one.melee != 0, .just_hit = one.just_hit != 0,
                                              .clear_line = one.line != 0 };
    return d2d::rules::aura_filter_takes(one.filter, unit) == (one.taken != 0);
}

}  // namespace

// Every frozen case, monsters then players.
int main() try {
    for (const auto& one : kCases) assert(agrees(one, false));
    for (const auto& one : kPlayerCases) assert(agrees(one, true));
    std::printf("OK: %zu cases as FUN_004c5960\n", std::size(kCases) + std::size(kPlayerCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_client_unit_filter: %s\n", error.what());
    return 1;
}
