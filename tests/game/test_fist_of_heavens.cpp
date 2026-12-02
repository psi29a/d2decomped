// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for Fist of the Heavens missile hit function 22
// (FUN_005add20 -> FUN_005adcd0 + FUN_0056b7e0(check_no_aura=0) -> FUN_005ab630):
// replays frozen game.exe 1.14d oracle cases from tests/fist_of_heavens_cases.inc
// against Fight::burst.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <bit>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <utility>

using namespace d2d::game;

namespace {

#include "../fist_of_heavens_cases.inc"

void block_line_mid(Level& level, int from_x, int from_y, int to_x, int to_y) {
    const int width = level.ds1.width() * 5;
    const int step_x = to_x > from_x ? 1 : (to_x < from_x ? -1 : 0);
    const int step_y = to_y > from_y ? 1 : (to_y < from_y ? -1 : 0);
    const int wall_x = to_x - step_x;
    const int wall_y = to_y - step_y;
    level.walk[std::size_t(wall_y * width + wall_x)] |= 0x04;
}

void run_case(const FohHitCase& row) {
    d2d::test::TestData test;
    auto& living = test.monster(1, "living");
    living.undead = false;
    auto& undead = test.monster(2, "undead");
    undead.undead = true;
    auto& no_aura_undead = test.monster(3, "noaura_undead");
    no_aura_undead.undead = true;
    no_aura_undead.no_aura = true;

    constexpr int kFohSkill = 121;
    auto& skill = test.skill(kFohSkill, "Fist of the Heavens");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kFistOfTheHeavens;
    skill.aura_filter = row.aurafilter;
    skill.aurarange.code = { { d2d::rules::Calc::Const, row.aurarange } };
    skill.calc[3].code = { { d2d::rules::Calc::Const, row.calc4 } };
    skill.etype = 1;   // lightning

    GameData::MissileInfo bolt_info;
    bolt_info.id = 2;
    bolt_info.name = "fistoftheheavensbolt";
    bolt_info.vel = 12;
    bolt_info.range = 50;
    bolt_info.hit_func = 7;
    bolt_info.hit_par1 = 1;
    bolt_info.hit_par2 = 1;
    test.data.missiles.emplace(bolt_info.name, bolt_info);

    GameData::MissileInfo delay_info;
    delay_info.id = 1;
    delay_info.name = "fistoftheheavensdelay";
    delay_info.range = 10;
    delay_info.hit_func = 22;
    delay_info.hit_par1 = row.hit_par1;
    delay_info.hit_par2 = row.hit_par2;
    delay_info.etype = 1;
    if (row.has_sub) delay_info.hit_sub = bolt_info.name;
    test.data.missiles.emplace(delay_info.name, delay_info);

    Level level;
    level.id = row.in_town ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);
    level.rooms.push_back({ .x = 0, .y = 0, .width = 40, .height = 40 });

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &level;
    fight.enter(&level);
    fight.skill_level = [](int) { return 1; };

    constexpr int kOrigin = 100;
    constexpr int kOwnerX = 95;
    actor.player.x = (float(kOwnerX) + 0.5f) / 5.f;
    actor.player.y = (float(kOrigin) + 0.5f) / 5.f;

    for (int idx = 0; idx < row.mon_count; ++idx) {
        const auto& spec = row.mons[idx];
        Monster monster;
        monster.type = spec.undead ? (spec.no_aura ? 3 : 2) : 1;
        monster.hit_points = spec.alive ? 1000 : 0;
        monster.stats.hit_points = 1000;
        monster.stats.level = 10;
        monster.mode = spec.alive ? "NU" : "DD";
        monster.align = spec.align;
        const int sub_x = kOrigin + spec.dx, sub_y = kOrigin + spec.dy;
        monster.unit.x = (float(sub_x) + 0.5f) / 5.f;
        monster.unit.y = (float(sub_y) + 0.5f) / 5.f;
        monster.unit.room_seen = 0;
        monster.unit.room_level = &level;
        monster.unit.room_stamp = std::uint32_t(100 - idx);
        if (spec.wall) block_line_mid(level, kOwnerX, kOrigin, sub_x, sub_y);
        fight.monsters.push_back(std::move(monster));
    }

    Missile delay;
    delay.info = &test.data.missiles.at(delay_info.name);
    delay.x = (float(kOrigin) + 0.5f) / 5.f;
    delay.y = (float(kOrigin) + 0.5f) / 5.f;
    delay.friendly = true;
    delay.caster = row.has_owner ? actor.id : (actor.id + 999);
    delay.skill = kFohSkill;
    delay.level = 1;
    delay.target = row.target_idx;
    delay.fixed = 100 << 8;
    delay.frame = -1;

    fight.pending.clear();
    fight.burst(delay, 1000);

    unsigned int got_hit_mask = 0;
    for (int idx = 0; idx < row.mon_count; ++idx) {
        const int initial_hp = row.mons[idx].alive ? 1000 : 0;
        if (fight.monsters[std::size_t(idx)].hit_points < initial_hp) got_hit_mask |= 1u << idx;
    }

    if (got_hit_mask != row.want_hit_mask) {
        std::fprintf(stderr, "FAIL %s: hit_mask got=%#x want=%#x\n", row.name, got_hit_mask, row.want_hit_mask);
        assert(false);
    }

    const std::size_t want_bolts = std::size_t(std::popcount(row.want_bolt_mask));
    if (fight.pending.size() != want_bolts) {
        std::fprintf(stderr, "FAIL %s: bolt count got=%zu want=%zu (want_mask=%#x)\n",
                     row.name, fight.pending.size(), want_bolts, row.want_bolt_mask);
        assert(false);
    }

    std::size_t bolt_idx = 0;
    for (int idx = 0; idx < row.mon_count; ++idx) {
        if ((row.want_bolt_mask & (1u << idx)) == 0) continue;
        const auto& spawned = fight.pending[bolt_idx++];
        assert(spawned.info == &test.data.missiles.at(bolt_info.name));
        assert(std::fabs(spawned.x - delay.x) < 1e-4f && std::fabs(spawned.y - delay.y) < 1e-4f);
        const float expect_dx = fight.monsters[std::size_t(idx)].unit.x - delay.x;
        const float expect_dy = fight.monsters[std::size_t(idx)].unit.y - delay.y;
        const float expect_len = std::hypot(expect_dx, expect_dy);
        const float got_len = std::hypot(spawned.velocity_x, spawned.velocity_y);
        if (expect_len > 1e-3f) {
            assert(got_len > 1e-3f);
            const float dot = (spawned.velocity_x * expect_dx + spawned.velocity_y * expect_dy) / (got_len * expect_len);
            if (dot < 0.999f) {
                std::fprintf(stderr, "FAIL %s: bolt %zu aimed wrong way (dot=%.4f for mon %d)\n",
                             row.name, bolt_idx - 1, double(dot), idx);
                assert(false);
            }
        } else {
            assert(got_len < 1e-4f);
        }
    }
}

}  // namespace

int main() try {
    for (const auto& row : kFohHitCases) run_case(row);
    std::printf("OK: %zu Fist of the Heavens (FUN_005add20) cases match game.exe\n", std::size(kFohHitCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_fist_of_heavens: %s\n", error.what());
    return 1;
}
