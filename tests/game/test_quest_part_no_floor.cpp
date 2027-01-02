// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Tainted Sun's altar (FUN_0059a7e0, 0x59ab46) and the shaft's chest set
// a part's identified flag (0x10) on the item FUN_00559a30 made, none when it
// found no floor: what lies on the ground already stays as it was. No game data.
#include <act2/tainted_sun.hpp>
#include <items/loot.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <quest_party.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <string_view>

using namespace d2d::game;

namespace {
// An object with `operate_fn` used once: on the level's floor, or off every room. Whether `part` landed.
bool used(int operate_fn, std::string_view part, bool floor) {
    using Sun = d2d::rules::TaintedSunQuest;
    d2d::test::QuestParty party(Sun::kQuest, { Sun::kTemple, d2d::rules::level_ids::kLutGholein, d2d::rules::level_ids::kLutGholein });
    auto& world = party.world;
    for (const char* code : { "vip", "msf", "gld" }) party.test.data.rules.item_info[code].flippy = "flp";
    party.levels[0].rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    auto& object = party.levels[0].npcs.emplace_back();
    object.root = "objects";
    object.operate_fn = operate_fn;
    object.x = object.y = floor ? 10.f : -4000.f;
    auto& lying = world.loot.ground.emplace_back();
    lying.item.code = "hp1";
    world.operate(0, 1000);
    assert(!world.loot.ground.front().item.identified);
    const auto found = std::ranges::find(world.loot.ground, part, [](const auto& dropped) { return std::string_view(dropped.item.code); });
    assert(found == world.loot.ground.end() || found->item.identified);
    return found != world.loot.ground.end();
}
}  // namespace

int main() try {
    namespace operate_fn = d2d::rules::operate_fn;
    const bool altar_lands = used(operate_fn::kSunAltar, "vip", true);
    const bool chest_lands = used(operate_fn::kShaftChest, "msf", true);
    const bool altar_off_floor = used(operate_fn::kSunAltar, "vip", false);
    const bool chest_off_floor = used(operate_fn::kShaftChest, "msf", false);
    assert(altar_lands && chest_lands);
    assert(!altar_off_floor && !chest_off_floor);
    std::printf("OK: a part with no floor marks nothing identified\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
