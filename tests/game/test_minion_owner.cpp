// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A unique's or superunique's minion is attached to it (FUN_005a0c00 0x5a0ca6
// -> FUN_0058f030: AI control +0x28 / +0x2c its leader's id), and so is the
// company FUN_005a49b0 makes through FUN_005b24e0 (Shenk's, Nihlathak's,
// Baal Subject 2's), not Radament's: Fight::add_monster sets
// Monster::party_owner from the leader. A champion's pack and a plain group
// have none. Over an empty GameData.

#include <ai/units.hpp>
#include <cues.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <rules.hpp>
#include <uniques.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;
using d2d::rules::Boss;

int main() try {
    const GameData game_data;
    Level wild;
    const Level* level = &wild;
    d2d::rules::Rng rng{ 1 };
    Cues cues;
    Loot loot{ &game_data, level, rng, cues };
    Fight fight{ &game_data, level, rng, loot, cues };
    // Each placement: its leader first, the rest naming its index.
    const auto place = [&](Boss lead_kind, int super, Boss rest_kind) {
        Monster lead;
        lead.boss = lead_kind;
        lead.super = super;
        lead.leader = int(fight.monsters.size());                   // its group's first: itself
        const int slot = fight.add_monster(lead);
        Monster rest;
        rest.boss = rest_kind;
        rest.leader = slot;
        fight.add_monster(rest);
        return std::pair{ fight.monsters[std::size_t(slot)], fight.monsters.back() };
    };
    const auto [unique, minion] = place(Boss::unique, -1, Boss::minion);
    assert(minion.party_owner == unique.id && unique.party_owner == -1);
    const auto [shenk, company] = place(Boss::superunique, 0x2a, Boss::none);
    assert(company.party_owner == shenk.id);
    assert(place(Boss::superunique, 10, Boss::none).second.party_owner == -1);   // Radament's: FUN_005b23c0 alone, no attach
    const auto [bishibosh, own_minion] = place(Boss::superunique, 0, Boss::minion);
    assert(own_minion.party_owner == bishibosh.id);
    assert(place(Boss::champion, -1, Boss::champion).second.party_owner == -1);
    assert(place(Boss::none, -1, Boss::none).second.party_owner == -1);
    std::puts("OK: a unique's or superunique's minion names it as its owner (FUN_005a0c00, FUN_005b24e0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_minion_owner: %s\n", error.what());
    return 1;
}
