// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A quest that takes an NPC away resets its talkers first (FUN_00573180, flag 0): the list is
// emptied and each talker's interaction ends (FUN_00554190). Nihlathak's leave of Harrogath
// (FUN_005893e0 -> FUN_00589340) goes whoever is listed; the frozen Anya (FUN_005890b0) stays while
// anyone is; Jerhyn stays outside while anyone is listed on him (FUN_0059ef70); Tristram's Cain
// goes with the rescue's end unless anyone is listed on him (FUN_005928c0). The real World on made-up levels.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <npc_talkers.hpp>
#include <quests.hpp>
#include <quests_act5.hpp>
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

// Each quest's leave on made-up levels: the talkers reset (FUN_00573180), the unit's fate as game.exe's.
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
    // The frozen Anya, listed: Malah's scroll (20132) sends Anya home (+0x84 2); the frozen one's talkers
    // reset and she stays; unlisted she goes.
    for (const bool listed : { true, false }) {
        GameData frozen_data;
        auto river = std::make_unique<Level>();
        with_npc(*river, d2d::rules::act5_detail::kFrozenRiver, d2d::rules::PrisonQuest::kFrozen);
        const Level* river_at = river.get();
        frozen_data.levels[d2d::rules::act5_detail::kFrozenRiver] = std::move(river);
        World home(&frozen_data, -1, -1);
        home.level = river_at;
        home.npc_states.assign(1, UnitState{});
        if (listed) list_talker(home, *river_at, 0);
        home.prison = {};
        home.prison.anya = 1;
        d2d::rules::quest::set(home.quests(), d2d::rules::PrisonQuest::kQuest, 1);
        home.act5_said(d2d::rules::PrisonQuest::kMalah, d2d::rules::PrisonQuest::kScroll);
        assert(home.prison.anya == 2);
        assert(home.npc_talkers.empty());
        assert(home.npc_states[0].hidden == !listed);
        if (listed) assert(home.actor->talking[0] == -1);
    }
    // The scroll heard in Harrogath, not on the river: the listed frozen Anya is still kept when her level comes up.
    for (const bool listed : { true, false }) {
        GameData remote_data;
        auto river = std::make_unique<Level>();
        with_npc(*river, d2d::rules::act5_detail::kFrozenRiver, d2d::rules::PrisonQuest::kFrozen);
        const Level* river_at = river.get();
        remote_data.levels[d2d::rules::act5_detail::kFrozenRiver] = std::move(river);
        auto harrogath_level = std::make_unique<Level>();
        harrogath_level->id = d2d::rules::level_ids::kHarrogath;
        const Level* harrogath_at = harrogath_level.get();
        remote_data.levels[d2d::rules::level_ids::kHarrogath] = std::move(harrogath_level);
        World remote(&remote_data, -1, -1);
        remote.level = harrogath_at;
        if (listed) list_talker(remote, *river_at, 0);
        remote.prison = {};
        remote.prison.anya = 1;
        d2d::rules::quest::set(remote.quests(), d2d::rules::PrisonQuest::kQuest, 1);
        remote.act5_said(d2d::rules::PrisonQuest::kMalah, d2d::rules::PrisonQuest::kScroll);
        assert(remote.prison.anya == 2);
        remote.level = river_at;
        remote.npc_states.assign(1, UnitState{});
        remote.act5_hide();
        assert(remote.npc_states[0].hidden == !listed);
    }
    // Jerhyn outside (palace 1) and in the palace (3): the Seven Tombs' state 2 moves him in, unless listed.
    for (const bool listed : { true, false }) {
        GameData palace_data;
        auto lut = std::make_unique<Level>();
        with_npc(*lut, d2d::rules::level_ids::kLutGholein, d2d::rules::ArcaneQuest::kJerhyn);
        lut->npcs.back().palace = 1;
        lut->npcs.emplace_back(lut->npcs.back()).palace = 3;
        const Level* lut_at = lut.get();
        palace_data.levels[d2d::rules::level_ids::kLutGholein] = std::move(lut);
        World palace(&palace_data, -1, -1);
        palace.level = lut_at;
        palace.npc_states.assign(2, UnitState{});
        palace.tombs.open = true;
        palace.tombs.state = 0;
        palace.show_palace();
        assert(!palace.npc_states[0].hidden && palace.npc_states[1].hidden);   // outside
        if (listed) list_talker(palace, *lut_at, 0);
        palace.tombs.state = 2;
        palace.show_palace();
        assert(palace.npc_states[0].hidden == !listed && palace.npc_states[1].hidden == listed);
        assert(palace.npc_talkers.empty());
        if (listed) assert(palace.actor->talking[0] == -1);
    }
    // Tristram's Cain, out of his cage and walking, as a player who missed the rescue reaches Lut Gholein
    // (FUN_00596ca0 -> FUN_005928c0): he goes, unless listed: then his talkers reset and he stays.
    for (const bool listed : { true, false }) {
        GameData cain_data;
        auto tristram = std::make_unique<Level>();
        with_npc(*tristram, d2d::rules::CainQuest::kTristram, d2d::rules::monster_ids::kCain);
        const Level* tristram_at = tristram.get();
        cain_data.levels[d2d::rules::CainQuest::kTristram] = std::move(tristram);
        Level from, into;
        from.id = d2d::rules::level_ids::kRogueEncampment;
        into.id = d2d::rules::level_ids::kLutGholein;
        World rogues(&cain_data, -1, -1);
        rogues.level = tristram_at;
        rogues.npc_states.assign(1, UnitState{});
        rogues.cain_walk.npc = 0;
        rogues.cain_walk.stage = 0;
        if (listed) list_talker(rogues, *tristram_at, 0);
        rogues.act1_enter(from, into);
        assert(rogues.cain.state == 7);
        assert(rogues.npc_talkers.empty());
        assert((rogues.cain_walk.npc == 0) == listed);
        assert(rogues.npc_states[0].hidden == !listed);
        if (listed) assert(rogues.actor->talking[0] == -1);
    }
    std::printf("OK: a quest that takes an NPC away resets its talkers\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_talkers: %s\n", error.what());
    return 1;
}
