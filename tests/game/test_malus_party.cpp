// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Tools of the Trade's log (FUN_00591d30 -> FUN_00591cd0): the Horadric
// Malus counts when the player holds it, or with a party (FUN_00554630 not
// 0xffff) when any member does (FUN_00540510 -> LAB_00591ca0). No game data.
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

int main() try {
    GameData data;
    World world(&data, -1, -1);
    auto& other = world.add_player();
    auto malus = d2d::d2s::Item{};
    malus.code = "hdm";
    other.character.items.push_back(std::move(malus));
    assert(!world.holding_malus() && !world.malus_party());    // no party
    world.actor->party = 0;
    other.party = 1;
    assert(!world.malus_party());                               // another party
    other.party = 0;
    assert(world.malus_party() && !world.holding_malus());      // the same party: the log's, not the talk's
    std::puts("OK: a party member's malus counts in Tools of the Trade's log");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_malus_party: %s\n", error.what());
    return 1;
}
