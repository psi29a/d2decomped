// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Akara's reset takes a skill's node off (FUN_00646fd0), so a hand on it goes to Attack; Throw and a skill an item
// still gives keep theirs. Made-up rows (test_data.hpp).

#include <character.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <protocol.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

int main() try {
    constexpr int kThrow = 2, kFireBall = 47, kWarmth = 37;
    d2d::test::TestData test;
    test.skill(0, "Attack");
    test.skill(kThrow, "Throw");
    test.skill(kFireBall, "Fire Ball").cls = "sor";
    test.skill(kWarmth, "Warmth").cls = "sor";
    Level camp;
    camp.id = d2d::rules::level_ids::kRogueEncampment;
    camp.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    camp.walk.assign(1600, 0);
    Npc akara;
    akara.hc_idx = d2d::rules::monster_ids::kAkara;
    camp.npcs.push_back(std::move(akara));

    const auto hands_after = [&](std::uint32_t left, std::uint32_t right, int from_items) {
        World world(&test.data, -1, -1);
        world.level = &camp;
        world.fight.skill_level = [from_items](int skill) { return skill == from_items ? 1 : 0; };
        auto& header = world.actor->character.header;
        header.left_skill = left;
        header.right_skill = right;
        world.actor->aura = int(right);
        d2d::rules::quest::set(world.quests(), d2d::rules::kRespecQuest, 1);
        world.apply(cmd::Respec{ 0 }, 1000);
        assert(d2d::rules::quest::bit(world.quests(), d2d::rules::kRespecQuest, 0));
        return std::pair{ header.left_skill, header.right_skill };
    };
    assert(hands_after(kThrow, kFireBall, -1) == (std::pair<std::uint32_t, std::uint32_t>{ kThrow, 0 }));
    assert(hands_after(kWarmth, kFireBall, kFireBall) == (std::pair<std::uint32_t, std::uint32_t>{ 0, kFireBall }));
    std::puts("OK: a reset leaves no hand on a skill that's gone");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_respec_hands: %s\n", error.what());
    return 1;
}
