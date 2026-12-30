// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Tyrael's last portal (object 565, OperateFn 72, FUN_0058e740): with word 0x28 bit 13, bit 10 and
// cinematic 7 (0x58e7ea) to the taker's client; without it nothing but "I can't" (0x58e80e), and a
// player busy (FUN_00535060: an item in the hand) gets neither. A co-op partner's ending is theirs;
// a LAN joiner's is left for the host to send (test_lan). Act 4's Tyrael's portal sends cinematic 5 likewise. Made-up rows (test_data.hpp).

#include <character.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <quests.hpp>
#include <quests_act4.hpp>
#include <quests_act5.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;
namespace q = d2d::rules::quest;

// FUN_0058e740: who gets bit 10 and cinematic 7.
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

    constexpr int kEnding = d2d::rules::EveQuest::kEndMovie;
    // Without bit 13 (a repeat clear): no movie, no bit 10.
    world.act_as(lead);
    world.act5_operate(0, 1000);
    assert(lead.movie == -1 && !q::bit(bits(lead), kQuest, 10));

    // Busy, an item in the hand: home, neither the movie nor bit 10.
    q::set(bits(partner), kQuest, 13);
    world.act_as(partner);
    partner.held.emplace();
    world.act5_operate(0, 1500);
    assert(partner.movie == -1 && !q::bit(bits(partner), kQuest, 10));
    partner.held.reset();

    // The partner's first clear: their own ending, bit 10; the lead's is not set.
    world.act_as(partner);
    world.act5_operate(0, 2000);
    assert(partner.movie == kEnding && partner.cutscene && lead.movie == -1 && q::bit(bits(partner), kQuest, 10));
    assert(world.take_movie() == std::pair(kEnding, partner.id));

    // The lead's, with another movie pending on the partner: the ending first.
    q::set(bits(lead), kQuest, 13);
    partner.movie = 3;
    world.act_as(lead);
    world.act5_operate(0, 3000);
    assert(lead.movie == kEnding && q::bit(bits(lead), kQuest, 10));
    assert(world.take_movie() == std::pair(kEnding, lead.id));
    assert(world.take_movie() == std::pair(3, partner.id));

    // A LAN joiner's: bit 10 and the movie, which the host's screen doesn't take (the LAN host sends it on).
    partner.own_screen = true;
    partner.cutscene = false;
    d2d::rules::quest::set(bits(partner), kQuest, 10, false);
    world.act_as(partner);
    world.act5_operate(0, 4000);
    assert(partner.movie == kEnding && partner.cutscene && q::bit(bits(partner), kQuest, 10));
    assert(world.take_movie() == std::pair(-1, -1));

    // Act 4's, Tyrael's portal (OperateFn 73, FUN_005b5880): the first time, bits 0 and 13 of word 0x1c and
    // cinematic 5 to a player not busy, a LAN joiner too. Harrogath isn't built here, so nobody moves.
    Level fortress{};
    fortress.id = d2d::rules::level_ids::kPandemoniumFortress;
    fortress.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    auto& way = fortress.npcs.emplace_back();
    way.root = "objects"; way.object_id = d2d::rules::object_ids::kLastPortal; way.operate_fn = 73;
    world.level = &fortress;
    world.fight.enter(&fortress);
    constexpr int kTerror = d2d::rules::TerrorQuest::kQuest;
    q::set(bits(partner), kTerror, 0);
    const auto take_way = [&] {
        q::set(bits(partner), 0x1c, 0, false);
        partner.movie = -1; partner.cutscene = false;
        static_cast<void>(world.act4_operate(0, 5000));
        assert(q::bit(bits(partner), 0x1c, 0) && q::bit(bits(partner), 0x1c, 13));
    };
    world.act_as(partner);
    take_way();
    assert(partner.movie == 5 && partner.cutscene);
    partner.held.emplace();                                     // an item in the hand: neither
    take_way();
    assert(partner.movie == -1 && !partner.cutscene);
    std::puts("last portal: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_last_portal: %s\n", error.what());
    return 1;
}
