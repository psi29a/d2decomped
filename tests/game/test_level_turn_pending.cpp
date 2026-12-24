// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Missiles queued in one level's turn stay with that level (Fight::take_turn), a change of level drops them
// (Fight::enter), and a monster's cast-start sight joins its level's missiles in the tick it's made.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kCurseId = 66;
constexpr int kCasterRow = 1;
constexpr int kMapCells = 16;
constexpr std::size_t kSubtiles = std::size_t(kMapCells) * 5;
constexpr std::uint32_t kNow = 4000;

Level open_level(int level_id) {
    Level level;
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
    level.walk.assign(kSubtiles * kSubtiles, 0);
    return level;
}

void queue(Fight& fight, float at_x) {
    auto& missile = fight.pending.emplace_back();
    missile.x = at_x;
}

void check_turns(World& world, const Level& first, const Level& second) {
    auto& fight = world.fight;
    fight.enter(&first);
    queue(fight, 3.f);
    fight.take_turn(&second);
    assert(fight.pending.empty() && fight.missiles.empty());
    queue(fight, 7.f);
    fight.take_turn(&first);
    assert(fight.pending.size() == 1 && fight.pending[0].x == 3.f);
    fight.take_turn(&second);
    assert(fight.pending.size() == 1 && fight.pending[0].x == 7.f);
    fight.enter(&first);
    assert(fight.pending.empty());
}

void check_sight(World& world, const Level& level) {
    auto& fight = world.fight;
    world.level = &level;
    fight.enter(&level);
    fight.pending.clear();
    world.actor->player.x = world.actor->player.y = 8.f;
    Monster caster;
    caster.id = 5;
    caster.type = kCasterRow;
    caster.hit_points = 10;
    caster.unit.x = caster.unit.y = 9.f;
    caster.sounded = true;
    caster.last_mode = caster.mode;
    caster.skill_sound = kCurseId;
    fight.monsters.clear();
    fight.monsters.push_back(std::move(caster));
    fight.world(true, kNow, 0.04f, {});
    assert(fight.pending.empty());
    assert(std::ranges::count_if(fight.missiles, [](const Missile& made) { return made.info && made.info->name == "cursecast" && made.sound != 0; }) == 1);
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.monster(kCasterRow, "caster");
    auto& curse = test.skill(kCurseId, "Curse");
    curse.clt_st_func = 18;
    curse.clt_missile_abc[2] = "cursecast";
    auto& flash = test.data.missiles["cursecast"];
    flash.name = "cursecast";
    flash.range = 10;
    World world(&test.data, -1, -1);
    const Level first = open_level(d2d::rules::level_ids::kBloodMoor), second = open_level(d2d::rules::level_ids::kBloodMoor + 1);
    check_turns(world, first, second);
    check_sight(world, first);
    std::printf("OK: queued missiles stay with their level, a cast's sight shows in its own tick\n");
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
