// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// d2d's World beside game.exe's frozen cases (each .inc's oracle in tools/emu):
// a waypoint touched (FUN_00584e30, the player not busy) and travelled from
// (FUN_00584f60), a monster at a door (FUN_00584540), the Countess's chest
// (FUN_00585e00) and a coded extra drop (FUN_00585970).
// Made-up rows (test_data.hpp) on synthetic levels.

#include <act1/tower.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <loot.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <memory>
#include <string>
#include <string_view>
#include <utility>
#include <variant>

using namespace d2d::game;

namespace {

constexpr int kHere = 40, kIndex = 7;                     // the level the object is on, its waypoint index
constexpr std::uint32_t kNow = 1000 * kTickMs;

struct TouchCase { int diff, index, mode, bit, lit, menu; };
constexpr TouchCase kTouchCases[] = {
#include "waypoint_operate_cases.inc"
};
struct TravelCase { int object, operate, to, has_index, bit, moved; };
constexpr TravelCase kTravelCases[] = {
#include "waypoint_travel_cases.inc"
};
struct GateCase { int object, monster_ok, reach, operated; };
constexpr GateCase kGateCases[] = {
#include "unit_operate_gate_cases.inc"
};
struct ChestCase { int mode, difficulty; const char* codes; };
constexpr ChestCase kChestCases[] = {
#include "countess_chest_cases.inc"
};
struct DropCase { int known, floor, area_level, made, ilvl; };
constexpr DropCase kDropCases[] = {
#include "quest_extra_drop_cases.inc"
};

// An open level `id` of 16 x 16 cells.
std::unique_ptr<Level> open_level(int id) {
    auto level = std::make_unique<Level>();
    level->id = id;
    level->ds1 = d2d::ds1::Map(16, 16, 1, 1);
    level->walk.assign(80 * 80, 0);
    return level;
}

// An object of `operate_fn` at (x, y) cells on `level`, its index.
int add_object(Level& level, int operate_fn, float x, float y) {
    auto& object = level.npcs.emplace_back();
    object.root = "objects";
    object.mode = "NU";
    object.operate_fn = operate_fn;
    object.x = x; object.y = y;
    object.size_x = object.size_y = 2;
    return int(level.npcs.size()) - 1;
}

// A player in a game on `level`, on `difficulty`.
std::unique_ptr<World> world_on(const GameData& data, const Level& level, int difficulty = 0) {
    Character character;
    character.name = "Headless";
    character.header.difficulty[std::size_t(difficulty)] = 0x80;
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    world->level = &level;
    world->fight.enter(&level);
    world->loot.enter(&level);
    return world;
}

// A waypoint touched: the level's bit, the object starting to light, the menu.
int check_touch() {
    int wrong = 0;
    for (const auto& touch : kTouchCases) {
        d2d::test::TestData fixture;
        auto here = open_level(kHere);
        const int npc = add_object(*here, d2d::rules::operate_fn::kWaypoint, 8.1f, 8.1f);
        if (touch.mode == 2) here->npcs[std::size_t(npc)].mode = "ON";
        if (touch.index >= 0) fixture.data.waypoint_levels[0].push_back({ touch.index, kHere, "here" });
        auto world = world_on(fixture.data, *here, touch.diff);
        const std::pair key{ static_cast<const Level*>(here.get()), npc };
        if (touch.mode == 1) world->operated.try_emplace(key, kNow - kTickMs);   // lighting already
        world->actor->player.x = 7.7f; world->actor->player.y = 8.1f;
        world->actor->events.clear();
        world->apply(cmd::Interact{ npc }, kNow);
        world->tick({}, kNow, kNow - kTickMs);
        const auto& header = world->actor->character.header;
        const bool bit = touch.index >= 0 && header.waypoint(touch.diff, touch.index);
        const bool lit = touch.mode != 1 && world->operated.contains(key);
        bool menu = false;
        for (const auto& event : world->actor->events)
            if (const auto* open = std::get_if<ev::OpenUI>(&event)) menu |= open->kind == ev::OpenUI::waypoint;
        if (int(bit) != touch.bit || int(lit) != touch.lit || int(menu) != touch.menu) {
            if (++wrong <= 5)
                std::fprintf(stderr, "touch diff %d index %d mode %d: d2d %d %d %d\n", touch.diff, touch.index, touch.mode, int(bit), int(lit), int(menu));
        }
    }
    return wrong;
}

// Travel: whether the player ends up on the destination level.
int check_travel() {
    int wrong = 0;
    for (const auto& travel : kTravelCases) {
        d2d::test::TestData fixture;
        fixture.data.town.id = d2d::rules::level_ids::kRogueEncampment;
        fixture.data.town.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        fixture.data.town.walk.assign(80 * 80, 0);
        for (const auto& listed : kTravelCases)
            if (listed.to != 0 && listed.to != fixture.data.town.id && !fixture.data.levels.contains(listed.to))
                fixture.data.levels[listed.to] = open_level(listed.to);
        if (!fixture.data.levels.contains(kHere)) fixture.data.levels[kHere] = open_level(kHere);
        Level& here = *fixture.data.levels[kHere];
        const int npc = add_object(here, travel.operate, 8.1f, 8.1f);
        if (travel.has_index != 0) fixture.data.waypoint_levels[0].push_back({ kIndex, travel.to, "to" });
        auto world = world_on(fixture.data, here);
        if (travel.bit != 0) world->actor->character.header.waypoints[0][kIndex >> 3] |= std::uint8_t(1 << (kIndex & 7));
        world->apply(cmd::Waypoint{ travel.object != 0 ? npc : -1, travel.to }, kNow);
        const bool moved = world->level != &here;
        if (int(moved) != travel.moved && ++wrong <= 5)
            std::fprintf(stderr, "travel object %d fn %d to %d index %d bit %d: d2d %d\n", travel.object, travel.operate, travel.to, travel.has_index,
                         travel.bit, int(moved));
    }
    return wrong;
}

// A monster at a closed door: opened or not.
int check_gate() {
    int wrong = 0;
    for (const auto& gate : kGateCases) {
        d2d::test::TestData fixture;
        fixture.monster(1, "opener").size = 2;
        auto here = open_level(kHere);
        if (gate.object != 0) {
            const int door = add_object(*here, 8, 8.1f, 8.1f);
            here->npcs[std::size_t(door)].door = true;
            here->npcs[std::size_t(door)].monster_ok = gate.monster_ok != 0;
        }
        auto world = world_on(fixture.data, *here);
        Monster monster;
        monster.type = 1;
        monster.unit.x = gate.reach != 0 ? 7.7f : 6.1f;
        monster.unit.y = 8.1f;
        static_cast<void>(world->monster_door(monster, kNow));   // whether a door was found, not whether it opened
        const bool operated = !world->doors.empty();
        if (int(operated) != gate.operated && ++wrong <= 5)
            std::fprintf(stderr, "gate object %d ok %d reach %d: d2d %d\n", gate.object, gate.monster_ok, gate.reach, int(operated));
    }
    return wrong;
}

// The codes of the items on `level`'s floor, in drop order, spaces between.
std::string floor_codes(const World& world, const Level& level) {
    std::string codes;
    const auto add = [&](const auto& items) {
        for (const auto& item : items) codes += (codes.empty() ? "" : " ") + item.item.code;
    };
    if (world.loot.ground_level == &level) add(world.loot.ground);
    else if (const auto found = world.loot.kept.find(&level); found != world.loot.kept.end()) add(found->second);
    return codes;
}

// The chest's spawner at the frame it opens: the potions dropped, once.
int check_chest() {
    using Tower = d2d::rules::TowerQuest;
    int wrong = 0;
    for (const auto& chest_case : kChestCases) {
        d2d::test::TestData fixture;
        for (const auto* code : { "hp1", "hp3", "mp1", "mp3" }) fixture.data.rules.item_info[code].flippy = "made";
        auto cellar = open_level(Tower::kCellar);
        const int npc = add_object(*cellar, 0, 8.1f, 8.1f);
        auto world = world_on(fixture.data, *cellar, chest_case.difficulty);
        world->treasure.push_back({ cellar.get(), npc, Tower::kTreasureFrames - Tower::kTreasureOpen, d2d::rules::Rng{ 7 } });
        if (chest_case.mode != 0) world->operated.try_emplace({ cellar.get(), npc }, 0u);
        world->tower_treasure(kNow);
        const auto codes = floor_codes(*world, *cellar);
        if (codes != chest_case.codes && ++wrong <= 5)
            std::fprintf(stderr, "chest mode %d difficulty %d: game.exe '%s', d2d '%s'\n", chest_case.mode, chest_case.difficulty, chest_case.codes, codes.c_str());
    }
    return wrong;
}

// A coded extra drop: an item or none, and its level.
int check_drop() {
    int wrong = 0;
    for (const auto& drop : kDropCases) {
        d2d::test::TestData fixture;
        fixture.data.rules.item_info["thg"].flippy = "made";
        auto here = open_level(kHere);
        auto world = world_on(fixture.data, *here);
        const float x = drop.floor != 0 ? 8.1f : -4000.f;    // off every room: FUN_00555da0 finds none
        static_cast<void>(world->loot.put({ .code = drop.known != 0 ? "thg" : "no0" }, x, 8.1f, drop.area_level,
                                          world->fight.spawning.game, kNow));
        const auto& ground = world->loot.ground;
        const bool made = !ground.empty();
        const int ilvl = made ? ground.front().item.ilvl : 0;
        if ((int(made) != drop.made || ilvl != drop.ilvl) && ++wrong <= 5)
            std::fprintf(stderr, "drop known %d floor %d level %d: game.exe %d %d, d2d %d %d\n", drop.known, drop.floor, drop.area_level,
                         drop.made, drop.ilvl, int(made), ilvl);
    }
    return wrong;
}

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& [name, check] : { std::pair<std::string_view, int (*)()>{ "waypoint touch", check_touch },
                                       std::pair<std::string_view, int (*)()>{ "waypoint travel", check_travel },
                                       std::pair<std::string_view, int (*)()>{ "monster at a door", check_gate },
                                       std::pair<std::string_view, int (*)()>{ "Countess's chest", check_chest },
                                       std::pair<std::string_view, int (*)()>{ "extra drop", check_drop } }) {
        const int off = check();
        std::printf("%s %.*s: %d cases differ\n", off == 0 ? "OK" : "FAIL", int(name.size()), name.data(), off);
        std::fflush(stdout);                              // kept when the assert aborts
        wrong += off;
    }
    assert(wrong == 0);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_object_oracles: %s\n", error.what());
    return 1;
}
