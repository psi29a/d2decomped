// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Tyrael's last portal (object 565, OperateFn 72, FUN_0058e740): with word 0x28 bit 13, bit 10 and
// cinematic 7 (0x58e7ea); without it nothing but "I can't" (0x58e80e). game.exe sends the 0x61 to the
// taker's client alone; d2d has one movie for the session, so only the lead's portal sets it, and a
// co-op partner's takes them home without ending the game. Made-up rows (test_data.hpp).

#include <character.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <quests.hpp>
#include <quests_act5.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;
namespace q = d2d::rules::quest;

int main() try {
    constexpr int kQuest = d2d::rules::EveQuest::kQuest;
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    Level chamber{};
    chamber.id = d2d::rules::EveQuest::kChamber;
    chamber.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    auto& portal = chamber.npcs.emplace_back();
    portal.root = "objects"; portal.object_id = d2d::rules::EveQuest::kLastPortal;
    world.level = &chamber;
    world.fight.enter(&chamber);
    const auto prepare = [](Character& hero) {
        hero.header.status = 0x20;                                   // Lord of Destruction
        hero.header.difficulty = {};
        hero.header.difficulty[0] = 0x84;                            // Normal, Act 5
    };
    prepare(world.actor->character);
    Character partner_character;
    partner_character.name = "Partner";
    prepare(partner_character);
    auto& lead = *world.actor;
    auto& partner = world.join(partner_character);
    auto bits = [](World::Player& player) -> d2d::rules::QuestBits& { return player.character.header.quests[0]; };

    // Without bit 13 (a repeat clear): no movie, no bit 10.
    world.act_as(lead);
    world.act5_operate(0, 1000);
    assert(world.movie == -1 && !q::bit(bits(lead), kQuest, 10));

    // The partner's first clear: home, bit 10, the session goes on.
    q::set(bits(partner), kQuest, 13);
    world.act_as(partner);
    world.act5_operate(0, 2000);
    assert(world.movie == -1 && q::bit(bits(partner), kQuest, 10));

    // The lead's: cinematic 7, the leave and the endgame screen (main.cpp).
    q::set(bits(lead), kQuest, 13);
    world.act_as(lead);
    world.act5_operate(0, 3000);
    assert(world.movie == d2d::rules::EveQuest::kEndMovie && q::bit(bits(lead), kQuest, 10));
    std::puts("last portal: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_last_portal: %s\n", error.what());
    return 1;
}
