// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A quest that takes an NPC away resets its talkers first (FUN_00573180, flag 0): the list is
// emptied and each talker's interaction ends (FUN_00554190). Nihlathak's leave of Harrogath
// (FUN_005893e0 -> FUN_00589340) goes whoever is listed. The real World on made-up levels.

#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <npc_talkers.hpp>
#include <quests.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <memory>
#include <utility>

using namespace d2d::game;

namespace {

// A level of one NPC of `hc_idx`, its state up.
void with_npc(Level& level, int id, int hc_idx) {
    level.id = id;
    level.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    level.walk.assign(std::size_t(8 * 5) * std::size_t(8 * 5), 0);
    auto& npc = level.npcs.emplace_back();
    npc.hc_idx = hc_idx;
    npc.x = 3; npc.y = 3;
}

// The acting player listed as `npc`'s talker on `level`, talking to it.
void list_talker(World& world, const Level& level, int npc) {
    const auto joined = world.npc_talkers[std::pair{ level.id, npc }].add(world.actor->id, d2d::rules::TalkGate{});
    assert(joined == d2d::rules::Join::added);
    world.actor->talking = { npc, -1, -1 };
}

}  // namespace

int main() try {
    GameData data;
    auto harrogath = std::make_unique<Level>();
    with_npc(*harrogath, d2d::rules::level_ids::kHarrogath, d2d::rules::act5_detail::kNihlathak);
    const Level* town = harrogath.get();
    data.levels[d2d::rules::level_ids::kHarrogath] = std::move(harrogath);

    // Nihlathak, listed: the "no potion" line (20131) sends him away (+0x88), his talkers reset.
    World world(&data, -1, -1);
    world.level = town;
    world.npc_states.assign(1, UnitState{});
    list_talker(world, *town, 0);
    world.prison = {};
    assert(!world.prison.town_left);
    world.act5_said(d2d::rules::act5_detail::kLarzuk, d2d::rules::PrisonQuest::kNoPotion);
    assert(world.prison.town_left);
    assert(world.npc_talkers.find(std::pair{ town->id, 0 }) == world.npc_talkers.end());
    assert(world.actor->talking[0] == -1);
    assert(world.npc_states[0].hidden);
    std::printf("OK: a quest that takes an NPC away resets its talkers\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_talkers: %s\n", error.what());
    return 1;
}
