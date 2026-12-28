// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What the real monster_update makes on the action frame of a Finger Mage's Spider (FUN_005ccfa0: one srvmissilea
// at the target, at the skill's level whatever its calc1 says) and of Diablo's DiabWall (FUN_005cd1c0: calc1 wall
// makers at the target, each with its index), as tools/emu/monsk_missile_casts.py has game.exe do. Made-up rows.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kSkill = 100, kRow = 0x20, kSkillLevel = 20;
constexpr std::uint32_t kStart = 4000;

// A monster casting a skill of do-func `does` (FUN_005ccfa0 / FUN_005cd1c0) till its action frame makes missiles.
std::vector<Missile> cast(d2d::rules::ServerDoFunction does, const std::string& calc1, float foe_x, float foe_y) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.monsters.types.resize(0x40);
    data.mon_npc.resize(0x40);
    fixture.mon_level(1, 100, 10, 10, 10);
    auto& skill = fixture.skill(kSkill, "Cast");
    skill.srvdofunc = does;
    skill.srvmissilea = "bolt";
    skill.calc[0] = d2d::rules::compile_calc(calc1, data.skills.names);
    auto& bolt = data.missiles["bolt"];
    bolt.vel = 8;
    bolt.range = 100;
    auto& type = fixture.monster(kRow, "caster");
    type.skill[0] = "Cast";
    type.sk_mode[0] = "SC";
    type.sk_lvl[0] = kSkillLevel;
    Level level;
    level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    level.walk.assign(80 * 80, 0);
    d2d::rules::Rng spawn{ 0x5eed }, game_rng{ 7 };
    auto caster = make_monster(data, kRow, 4.1f, 4.1f, spawn, 0);
    caster.npc.root = "monsters"; caster.npc.code = "XX"; caster.npc.base_w = "HTH";
    std::string key = "monsters/XX/SC/HTH";
    for (const auto& component : caster.npc.comp) key += "/" + component;
    data.npc_timings.emplace(key, GameData::AnimTiming{ .name = "XXSCHTH", .speed = 256, .frames = 16, .action = 5 });
    caster.aware = true;
    caster.next_act = kStart + 100000;
    set_mode(data, caster, "SC", kStart);
    caster.skill = kSkill;
    std::vector<Foe> foes(1);
    foes.front().x = foe_x; foes.front().y = foe_y; foes.front().id = 77; foes.front().alive = true;
    const Crowd crowd;
    std::vector<Missile> missiles;
    for (std::uint32_t tick = 0; tick <= 16 && missiles.empty(); ++tick)
        monster_update(data, level, caster, foes, game_rng, kStart + tick * 40, 0.04f, crowd, missiles);
    return missiles;
}

}  // namespace

int main() try {
    using Does = d2d::rules::ServerDoFunction;
    constexpr float kFoeX = 7.1f, kFoeY = 6.1f;
    const auto spider = cast(Does::kFingerMageSpider, "7", kFoeX, kFoeY);
    assert(spider.size() == 1);
    assert(spider.front().level == kSkillLevel);                             // not calc1
    assert(spider.front().target == 0 && spider.front().target_id == 77);
    // At the target from the caster: the flight's direction.
    const float cross = spider.front().velocity_x * (kFoeY - 4.1f) - spider.front().velocity_y * (kFoeX - 4.1f);
    assert(std::fabs(cross) < 0.01f && spider.front().velocity_x > 0);

    for (const int count : { 0, 1, 9 }) {
        const auto wall = cast(Does::kDiabWall, std::to_string(count), kFoeX, kFoeY);
        assert(int(wall.size()) == count);
        for (std::size_t index = 0; index < wall.size(); ++index) {
            assert(wall[index].wall_maker && wall[index].bolt == int(index) && wall[index].level == kSkillLevel);
            assert(wall[index].velocity_x > 0 && wall[index].velocity_y > 0);
        }
    }
    std::puts("OK: the Spider goes at its target at the skill's level; DiabWall makes calc1 makers");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_missile_casts: %s\n", error.what());
    return 1;
}
