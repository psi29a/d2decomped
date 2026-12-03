// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for Cloak of Shadows (FUN_005d6630 / FUN_005d6520 /
// FUN_0056b7e0) and unit defense (FUN_006223f0) against frozen Game.exe 1.14d
// oracle vectors (tools/emu/cloak_of_shadows.py -> tests/cloak_of_shadows_cases.inc).

#include "../cloak_of_shadows_cases.inc"

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kZombieId = 1;
constexpr int kCloakId = 264;
constexpr int kShoutId = 138;
constexpr int kOverrideId = 139;
constexpr int kMapCells = 24;
constexpr int kSubtilesPerCell = 5;
constexpr int kMapWidth = kMapCells * kSubtilesPerCell;

void build_level(Level& area, int level_id, bool add_wall) {
    area.id = level_id;
    area.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
    area.walk.assign(std::size_t(kMapWidth) * std::size_t(kMapWidth), 0);
    if (add_wall) {
        for (int row_y = 40; row_y <= 80; ++row_y)
            area.walk[std::size_t(row_y) * std::size_t(kMapWidth) + 62u] = 0x04;
    }
}

void setup_cloak_skill(d2d::test::TestData& test, int radius, int auralen, int caster_def_pct, int enemy_def_pct) {
    test.data.states["cloaked"].curse = true;
    auto& cloak = test.skill(kCloakId, "Cloak of Shadows");
    cloak.srvdofunc = d2d::rules::ServerDoFunction::kCloakOfShadows;
    cloak.aura_filter = 0xE003u;
    cloak.aurastate = "cloak_of_shadows";
    cloak.auratarget = "cloaked";
    cloak.aurarange.code = { { d2d::rules::Calc::Const, radius } };
    cloak.auralen.code = { { d2d::rules::Calc::Const, auralen } };
    cloak.aurastat[0] = d2d::d2s::kSkillArmorPercent;
    cloak.aura_calc[0].code = { { d2d::rules::Calc::Const, enemy_def_pct } };
    cloak.passive_stat[0] = d2d::d2s::kArmorPercent;
    cloak.passive_calc[0].code = { { d2d::rules::Calc::Const, caster_def_pct } };
}

void equip_base_armor(World& world, int armor_def) {
    d2d::d2s::Item armor;
    armor.code = "qui";
    armor.location = d2d::d2s::item_location::kEquipped;
    armor.slot = d2d::d2s::body_location::kTorso;
    armor.defense = armor_def;
    armor.durability = armor.max_durability = 20;
    world.actor->character.items.push_back(std::move(armor));
}

void run_cast_cases() {
    for (const auto& row : kCloakCastCases) {
        d2d::test::TestData test;
        auto& mon_type = test.monster(kZombieId, "zombie");
        mon_type.can_walk = true;
        mon_type.switch_ai = true;
        mon_type.boss_column = row.target_is_boss != 0;
        setup_cloak_skill(test, row.radius, row.auralen, row.caster_def_pct, row.enemy_def_pct);

        World world(&test.data, -1, -1);
        Level area;
        build_level(area, row.in_town != 0 ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor, row.wall_blocks != 0);
        world.level = &area;
        auto& fight = world.fight;
        fight.enter(&area);
        world.actor->character.character_class = 6;
        world.actor->character.stats.values[d2d::d2s::kDex] = 0;
        equip_base_armor(world, 200);
        world.actor->player.x = 12.0f;  // subtile 60
        world.actor->player.y = 12.0f;  // subtile 60

        auto& mon = fight.monsters.emplace_back();
        mon.type = kZombieId;
        mon.id = 500;
        mon.stats.hit_points = mon.hit_points = 100;
        mon.stats.armor_class = 200;
        mon.mode = "NU";
        mon.unit.x = (60.0f + float(row.dx) + 0.5f) / float(kSubtilesPerCell);
        mon.unit.y = (60.0f + float(row.dy) + 0.5f) / float(kSubtilesPerCell);
        mon.align = row.target_is_ally != 0 ? 2 : 0;
        if (row.can_swap_ai == 0) mon.boss = d2d::rules::Boss::unique;

        constexpr std::uint32_t kPriorUntil = 5000;
        if (row.already_cloaked != 0)
            world.actor->self_states.push_back({ kCloakId, row.level, kPriorUntil });

        const auto* cloak_skill = test.data.skills.get(kCloakId);
        assert(cloak_skill != nullptr);
        const bool started = fight.start_state(*cloak_skill, row.level, 1000);
        const int got_ret = started ? 1 : 0;
        if (got_ret != row.expected_ret)
            std::printf("FAIL cast %s: ret=%d want=%d\n", row.name, got_ret, row.expected_ret);
        assert(got_ret == row.expected_ret);

        if (row.already_cloaked != 0) {
            assert(world.actor->self_states.size() == 1);
            assert(world.actor->self_states[0].until == kPriorUntil);
            assert(fight.cloaks.empty());
        } else {
            assert(fight.cloaks.size() == 1 && fight.cloaks[0] == row.auralen);
            fight.update_fighters(1000);
            const int expected_player_def = 200 + (200 * row.expected_caster_val / 100);
            assert(world.actor->player_combat.defense == expected_player_def);
            assert(world.actor->character.panel.defense == expected_player_def);
        }

        const int got_cloaked = mon.curse.skill == kCloakId ? 1 : 0;
        if (got_cloaked != row.expected_target_cloaked)
            std::printf("FAIL cast %s: target_cloaked=%d want=%d\n", row.name, got_cloaked, row.expected_target_cloaked);
        assert(got_cloaked == row.expected_target_cloaked);

        const int got_toggled = mon.special == 10 ? 1 : 0;
        assert(got_toggled == row.expected_ai_toggled);

        const auto target = fight.target_of(0);
        const int expected_mon_def = row.expected_target_cloaked != 0 ? 200 + (200 * row.expected_target_val / 100) : 200;
        assert(target.armor_class == expected_mon_def);
    }

    // Integer-subtile area_reach vs float std::hypot: radius 30, dx=18, dy=24 (18^2 + 24^2 = 900 <= 900)
    // with .99 subtile offsets where float std::hypot(18.99, 24.99) = 31.39 > 30.
    d2d::test::TestData test;
    auto& mon_type = test.monster(kZombieId, "zombie");
    mon_type.can_walk = true;
    mon_type.switch_ai = true;
    setup_cloak_skill(test, 30, 200, 10, -15);
    World world(&test.data, -1, -1);
    Level area;
    build_level(area, d2d::rules::level_ids::kBloodMoor, false);
    world.level = &area;
    auto& fight = world.fight;
    fight.enter(&area);
    world.actor->player.x = 12.0f;
    world.actor->player.y = 12.0f;
    auto& mon = fight.monsters.emplace_back();
    mon.type = kZombieId;
    mon.id = 501;
    mon.stats.hit_points = mon.hit_points = 100;
    mon.mode = "NU";
    mon.unit.x = 78.99f / float(kSubtilesPerCell);
    mon.unit.y = 84.99f / float(kSubtilesPerCell);
    const auto* cloak_skill = test.data.skills.get(kCloakId);
    assert(cloak_skill != nullptr);
    const bool started = fight.start_state(*cloak_skill, 1, 1000);
    assert(started);
    assert(mon.curse.skill == kCloakId);
}

void run_unit_defense_cases() {
    for (const auto& row : kUnitDefenseCases) {
        d2d::test::TestData test;
        test.monster(kZombieId, "zombie");
        setup_cloak_skill(test, 30, 200, row.unit_item_armor_pct, row.skill_armor_pct);

        auto& shout = test.skill(kShoutId, "Shout");
        shout.srvdofunc = d2d::rules::ServerDoFunction::kSelfState;
        shout.aurastate = "shout";
        shout.aurastat[0] = d2d::d2s::kSkillArmorPercent;
        shout.aura_calc[0].code = { { d2d::rules::Calc::Const, row.skill_armor_pct } };

        auto& over = test.skill(kOverrideId, "Override");
        over.srvdofunc = d2d::rules::ServerDoFunction::kSelfState;
        over.aurastate = "over";
        over.aurastat[0] = d2d::d2s::kArmorOverridePercent;
        over.aura_calc[0].code = { { d2d::rules::Calc::Const, row.override_pct } };

        World world(&test.data, -1, -1);
        Level area;
        build_level(area, d2d::rules::level_ids::kBloodMoor, false);
        world.level = &area;
        auto& fight = world.fight;
        fight.enter(&area);
        world.actor->character.character_class = 6;
        world.actor->character.stats.values[d2d::d2s::kDex] = row.dex;
        equip_base_armor(world, row.armorclass);

        if (row.unit_item_armor_pct != 0) world.actor->self_states.push_back({ kCloakId, 1, 9000 });
        if (row.skill_armor_pct != 0) world.actor->self_states.push_back({ kShoutId, 1, 9000 });
        if (row.override_pct != 0) world.actor->self_states.push_back({ kOverrideId, 1, 9000 });

        fight.update_fighters(1000);
        if (world.actor->player_combat.defense != row.expected_defense)
            std::printf("FAIL def %s: got=%d want=%d\n", row.name, world.actor->player_combat.defense, row.expected_defense);
        assert(world.actor->player_combat.defense == row.expected_defense);
        assert(world.actor->character.panel.defense == row.expected_defense);
    }
}

void run_shadow_cloak_buff_check() {
    d2d::test::TestData test;
    test.monster(kZombieId, "zombie");
    setup_cloak_skill(test, 30, 200, 37, -42);

    World world(&test.data, -1, -1);
    Level area;
    build_level(area, d2d::rules::level_ids::kBloodMoor, false);
    world.level = &area;
    auto& fight = world.fight;
    fight.enter(&area);

    Fight::Pet shadow;
    shadow.where = &area;
    shadow.monster.type = kZombieId;
    shadow.monster.id = 900;
    shadow.monster.stats.hit_points = shadow.monster.hit_points = 100;
    shadow.monster.stats.armor_class = 200;
    shadow.monster.mode = "NU";
    shadow.buffs.push_back({ kCloakId, 10, 9000 });

    fight.pet_buffs(shadow);
    const auto foe = fight.pet_foe(shadow);
    // +37% from passivestat1 item_armor_percent, NOT -42% from aurastat1 skill_armor_percent.
    assert(foe.fighter.defense == 274);
}

}  // namespace

int main() try {
    run_cast_cases();
    run_unit_defense_cases();
    run_shadow_cloak_buff_check();
    std::puts("ok: Cloak of Shadows recast, caster passivestat, enemy walk, and FUN_006223f0 defense match Game.exe");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_cloak_of_shadows: %s\n", error.what());
    return 1;
}
