// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Quest objects as players come and go: the Horadric orifice shut again when whoever has its panel open leaves it
// (FUN_005854d0), the Arcane Sanctuary's far portal opened by the first trip (FUN_0059baf0), Izual's ghost gone once
// heard with nobody by it (FUN_005e73a0 -> FUN_005b4440), and the Chaos Sanctuary's seals noted for its rooms
// (FUN_0054ebc0). Made-up levels (test_data.hpp).

#include <act4/izual.hpp>
#include <ai.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <utility>

using namespace d2d::game;

namespace {

Level& add_level(GameData& data, int id) {
    auto level = std::make_unique<Level>();
    level->id = id;
    level->ds1 = d2d::ds1::Map(16, 16, 1, 1);
    level->walk.assign(6400, 0);
    level->rooms.push_back({ .x = 0, .y = 0, .width = 16, .height = 16 });
    return *(data.levels[id] = std::move(level));
}

Npc object_at(int operate_fn, float x) {
    Npc object;
    object.operate_fn = operate_fn;
    object.object_id = 100 + operate_fn;
    object.x = x; object.y = 8.1f;
    return object;
}

}  // namespace

int main() try {
    namespace ids = d2d::rules::level_ids;
    constexpr std::uint32_t kNow = 4000;
    d2d::test::TestData test;
    auto& tomb = add_level(test.data, 66);
    tomb.npcs.push_back(object_at(d2d::rules::operate_fn::kOrifice, 8.1f));
    for (const bool dropped : { true, false }) {
        World world(&test.data, -1, -1);
        world.level = &tomb;
        world.fight.enter(&tomb);
        world.npc_states = npc_start(tomb);
        world.actor->character.items.push_back({ .code = "hst" });
        world.operate(0, kNow, -1);
        assert(world.operated.contains({ &tomb, 0 }));
        if (dropped) world.drop_talker(world.actor->id);
        else world.object_item(cmd::ObjectItem{ .npc = 0, .place = false }, kNow);
        assert(!world.operated.contains({ &tomb, 0 }));
    }
    std::puts("OK: the orifice shuts with its panel");

    auto& cellar = add_level(test.data, ids::kPalaceCellarLevel3);
    auto& sanctuary = add_level(test.data, ids::kArcaneSanctuary);
    cellar.npcs.push_back(object_at(d2d::rules::operate_fn::kSanctuaryPortal, 5.1f));
    sanctuary.npcs.push_back(object_at(d2d::rules::operate_fn::kSanctuaryPortal, 9.1f));
    {
        World world(&test.data, -1, -1);
        world.level = &cellar;
        world.fight.enter(&cellar);
        world.npc_states = npc_start(cellar);
        world.operate(0, kNow, -1);
        assert(world.level == &cellar && !world.operated.contains({ &sanctuary, 0 }));   // shut: it opens
        world.operate(0, kNow + 1000, -1);
        assert(world.level == &sanctuary && world.operated.contains({ &sanctuary, 0 }));
    }
    std::puts("OK: the Sanctuary's far portal opens");

    auto& plains = add_level(test.data, ids::kPlainsOfDespair);
    Npc ghost;
    ghost.hc_idx = d2d::rules::IzualQuest::kGhost;
    ghost.x = 8.1f; ghost.y = 8.1f;
    plains.npcs.push_back(std::move(ghost));
    {
        World world(&test.data, -1, -1);
        world.level = &plains;
        world.fight.enter(&plains);
        world.npc_states = npc_start(plains);
        const auto left = [&](float x) {
            world.actor->player.x = x; world.actor->player.y = 8.1f;
            world.act4_update(kNow);
            return world.npc_states[0].mode == "DT";
        };
        const bool unheard = left(12.f);
        world.izual.ghost_told = true;
        const bool beside = left(8.9f), alone = left(12.f);
        assert(!unheard && !beside && alone);
        assert(!world.fight.spawning.seals_broken);
        world.diablo_release(kNow);
        assert(world.fight.spawning.seals_broken);
    }
    std::puts("OK: Izual's ghost goes, the seals are kept");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_objects_shut: %s\n", error.what());
    return 1;
}
