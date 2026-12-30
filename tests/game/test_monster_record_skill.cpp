// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Whose skill a missile's record takes and the owner's share in it, on game.exe's own answers over every stock
// Missiles.txt row with a Skill (FUN_0064b860; tools/emu/monster_missile_record.py inc). No game data needed.
#include <ai.hpp>
#include <gamedata.hpp>
#include <skills.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>

namespace {

struct Case { int row_skill, missile_skill, caster, src_damage, srcdam, taken, share_low, share_high; };

constexpr Case kCases[] = {
#include "monster_missile_record_cases.inc"
};

}  // namespace

// record_skill's pick and skill_missile_blow's physical against each frozen record.
int main() try {
    using d2d::game::record_skill;
    d2d::rules::SkillTables skills;
    skills.rows.resize(400);
    for (int id = 0; id < int(skills.rows.size()); ++id) {
        skills.rows[std::size_t(id)].id = id;
        skills.rows[std::size_t(id)].hitshift = 8;
        skills.by_name["skill " + std::to_string(id)] = id;
    }
    for (const auto& row : kCases) {
        d2d::game::GameData::MissileInfo info;
        if (row.row_skill > 0) info.skill = "skill " + std::to_string(row.row_skill);
        info.missile_skill = row.missile_skill != 0;
        info.src_damage = row.src_damage;
        const auto* taken = record_skill(skills, info, skills.get(row.caster));
        assert((taken ? taken->id : 0) == row.taken);
        if (!taken) continue;
        auto damaging = *taken;                       // no physical of its own: the owner's share alone
        damaging.srcdam_raw = row.srcdam;
        const auto blow = d2d::game::skill_missile_blow(skills, info, damaging, 1, 1, { 10, 20 });
        assert(blow.a2_min == row.share_low >> 8 && blow.a2_max == row.share_high >> 8);
    }
    std::printf("OK: %zu records as FUN_0064b860\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_record_skill: %s\n", error.what());
    return 1;
}
