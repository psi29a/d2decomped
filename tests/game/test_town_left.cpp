// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The vendors as players leave a town (FUN_00537230): emptied, their stocks go; with somebody still there, one rolled
// over 240,000 ms ago is marked for its next opening. Leaving the game does it too, but in Harrogath (FUN_00537580).
// Another's town portal asks for the far level's quest of whoever takes it (0x584990). Made-up levels (test_data.hpp).

#include <character.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quests.hpp>
#include <test_data.hpp>
#include <vendor.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

Level town_of(int id) {
    Level town;
    town.id = id;
    town.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    town.walk.assign(1600, 0);
    return town;
}

}  // namespace

int main() try {
    namespace ids = d2d::rules::level_ids;
    d2d::test::TestData test;
    const Level lut = town_of(ids::kLutGholein), harrogath = town_of(ids::kHarrogath), field = town_of(ids::kBloodMoor);
    Character character;
    character.name = "Trader";
    // Two players in a town, a stock rolled at 1000: one goes at `when`, by the game's door or on foot; then the other.
    const auto stock_after = [&](const Level& town, std::uint32_t when, bool quits, bool both) {
        World world(&test.data, -1, -1);
        world.level = &town;
        world.actor->character = character;
        world.split_levels = true;
        const int second = world.join(character, true).id, third = world.join(character, true).id;
        for (auto& player : world.players) player->on_level = &town;
        world.lead().on_level = &field;
        world.now = when;
        world.stocks[{ town.id, 0 }].filled_ms = 1000;
        const auto goes = [&](int id) {
            if (quits) { (void)world.leave(id); return; }
            world.player_by_id(id)->on_level = &field;
            world.town_left(town);
        };
        goes(second);
        if (both) goes(third);
        const auto kept = world.stocks.find({ town.id, 0 });
        return std::pair{ kept != world.stocks.end(), kept != world.stocks.end() && kept->second.restock };
    };
    for (const bool quits : { true, false }) {
        assert(stock_after(lut, 241000, quits, false) == std::pair(true, false));
        assert(stock_after(lut, 241001, quits, false) == std::pair(true, true));
        assert(!stock_after(lut, 2000, quits, true).first);
        assert(stock_after(harrogath, 2000, quits, true).first == quits);
    }
    std::puts("OK: an emptied town's stocks go, an old one is marked");

    Level keep = town_of(ids::kWorldstoneKeepLevel1);
    test.data.level_quest.resize(std::size_t(keep.id) + 1);
    test.data.level_quest[std::size_t(keep.id)] = { 0, 39 };
    World world(&test.data, -1, -1);
    world.level = &harrogath;
    world.actor->character = character;
    auto& friend_in_keep = world.join(character, true);
    const auto pair = friend_in_keep.portal_pair;
    world.portal[pair] = { &keep, 3, 3, 1 };
    world.portal[pair + 1] = { &harrogath, 3, 3, 1 };
    world.act_as(world.lead());
    const bool stranger_to_it = world.portal_lets_in(pair + 1, 9000);
    world.fight.game_expansion = false;
    const bool classic = world.portal_lets_in(pair + 1, 9000);
    world.fight.game_expansion = true;
    d2d::rules::quest::set(world.quests(), 39, 0);
    const bool done = world.portal_lets_in(pair + 1, 9000);
    assert(!stranger_to_it && classic && done);
    world.act_as(friend_in_keep);
    assert(world.portal_lets_in(pair + 1, 9000));                         // one's own
    std::puts("OK: another's portal asks for the quest of its level");

    // FUN_00545b80 (tools/emu/quest_warp.py).
    using d2d::rules::quest_blocks_warp;
    assert(quest_blocks_warp(66, 73, { .tomb_shut = true }) && !quest_blocks_warp(66, 73, {}));
    assert(quest_blocks_warp(83, 100, { .orb_whole = true }) && !quest_blocks_warp(101, 100, { .orb_whole = true }));
    assert(quest_blocks_warp(120, 118, { .ancients_up = true }) && quest_blocks_warp(120, 128, { .ancients_up = true }) && !quest_blocks_warp(117, 118, { .ancients_up = true }));
    assert(quest_blocks_warp(131, 132, { .baal_out = true }) && !quest_blocks_warp(131, 130, { true, true, true, true }));
    std::puts("OK: a quest keeps a warp shut");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_town_left: %s\n", error.what());
    return 1;
}
