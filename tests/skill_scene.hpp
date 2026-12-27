// SPDX-License-Identifier: GPL-3.0-or-later
// One open level of one room with the player in it, over made-up rows (test_data.hpp), for the tests that cast a
// skill through Fight and read what it did to the monsters. No game data.
#pragma once

#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <outdoor.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cstddef>
#include <cstdint>
#include <string>
#include <utility>

namespace d2d::test {

inline constexpr int kZombie = 1, kSceneTiles = 100;   // 500 x 500 subtiles

// A subtile's middle, in map cells.
inline float at_subtile(int subtile) { return (float(subtile) + 0.5f) / 5; }

// `test`'s rows in one open level. The one monster row is a walking, swappable zombie (MonStats2 mWL, switchai).
struct SkillScene {
    TestData test;
    d2d::game::World world{ &test.data, -1, -1 };
    d2d::game::Level open;
    std::uint32_t now = 400000;

    // Take the rows, open the level and point the fight at it.
    explicit SkillScene(TestData&& rows) : test(std::move(rows)) {
        auto& zombie = test.monster(kZombie, "zombie1");
        zombie.can_walk = true;
        zombie.switch_ai = true;
        open.ds1 = d2d::ds1::Map(kSceneTiles, kSceneTiles, 1, 1);
        open.walk.assign(std::size_t(kSceneTiles * 5 * kSceneTiles * 5), 0);
        open.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kSceneTiles, .height = kSceneTiles });
        world.level = &open;
        world.fight.enter(&open);
    }

    // A live zombie standing at subtile (x, y); the reference holds till the next add.
    d2d::game::Monster& add(int x, int y) {
        auto& monsters = world.fight.monsters;
        auto& monster = monsters.emplace_back();
        monster.type = kZombie;
        monster.id = 900 + int(monsters.size());
        monster.stats.hit_points = monster.hit_points = 100;
        monster.mode = "NU";
        monster.unit.x = at_subtile(x);
        monster.unit.y = at_subtile(y);
        return monster;
    }

    // The player stands at subtile (x, y).
    void stand(int x, int y) {
        world.actor->player.x = at_subtile(x);
        world.actor->player.y = at_subtile(y);
    }

    // Skill `id`'s do at `level`, cast at monster `clicked` (-1: none) with the target point at subtile (x, y).
    void cast(int id, int level, int clicked, int x, int y) {
        auto& fight = world.fight;
        fight.skill_level = [id, level](int asked) { return asked == id ? level : 0; };
        world.actor->attack_mon = clicked;
        world.actor->cast_x = at_subtile(x);
        world.actor->cast_y = at_subtile(y);
        now += 100000;                             // past every earlier cast's states
        fight.spot(*test.data.skills.get(id), now, fight.player_caster(id));
    }
};

}  // namespace d2d::test
