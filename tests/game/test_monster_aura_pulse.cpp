// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for Fight::monster_auras against frozen Game.exe 1.14d
// oracle vectors (tools/emu/monster_aura_pulse.py -> tests/monster_aura_pulse_cases.inc):
//   - FUN_0056b7e0 walk: radius <= 0 rejected, integer-subtile area_reach,
//     aurafilter default 0x583, kClearLine (0x200) LOS mask 0x04, kNotInTown (0x100)
//     and kSkipTownRooms (0x2000).
//   - FUN_0056c8e0 -> FUN_0057c1e0 -> FUN_0057bf80 / FUN_0057bf10 pulse damage:
//     MDR before elemental resistance, 256ths fractional precision, % absorb (capped at 40%)
//     and flat absorb, signed absorbed heal applied through Fight::hurt_side.

#include "../monster_aura_pulse_cases.inc"

#include <ai/units.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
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
#include <span>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kZombieId = 1;
constexpr int kAuraSkillId = 102;
constexpr int kFriendlySkillId = 122;
constexpr int kMapCells = 16;
constexpr int kSubtilesPerCell = 5;
constexpr int kMapWidth = kMapCells * kSubtilesPerCell;

void build_open_level(Level& level, int level_id, bool add_wall) {
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
    level.walk.assign(std::size_t(kMapWidth) * std::size_t(kMapWidth), 0);
    if (add_wall) {
        // Vertical LOS-blocking wall (mask 0x04) at subtile x = 42, between boss (40, 40) and foe (44, 40).
        for (int row_y = 30; row_y <= 50; ++row_y)
            level.walk[std::size_t(row_y) * std::size_t(kMapWidth) + 42u] = 0x04;
    }
}

void run_walk_cases() {
    for (const auto& row : kAuraWalkCases) {
        d2d::test::TestData test;
        test.monster(kZombieId, "zombie");
        auto& aura = test.skill(kAuraSkillId, "TestAura");
        aura.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
        aura.aura = true;
        aura.aura_filter = row.aurafilter;
        aura.aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
        aura.etype = 0;
        aura.hitshift = 0;
        aura.emin = aura.emax = 2560;

        World world(&test.data, -1, -1);
        Level area;
        build_open_level(area, row.in_town != 0 ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor, row.wall_blocks != 0);
        world.level = &area;
        auto& fight = world.fight;
        fight.enter(&area);
        world.actor->player.x = 8.0f;
        world.actor->player.y = 8.0f;

        auto& boss = fight.monsters.emplace_back();
        boss.type = kZombieId;
        boss.id = 500;
        boss.stats.hit_points = boss.hit_points = 100;
        boss.mode = "NU";
        boss.unit.x = 8.0f;
        boss.unit.y = 8.0f;
        boss.aura = kAuraSkillId;
        boss.aura_lvl = 1;
        boss.aura_next = 0;

        std::vector<Foe> foes(1);
        foes[0].alive = true;
        foes[0].x = (40.0f + float(row.dx) + 0.5f) / float(kSubtilesPerCell);
        foes[0].y = (40.0f + float(row.dy) + 0.5f) / float(kSubtilesPerCell);
        fight.monster_auras(foes, 1000);

        const int got_hit = foes[0].blows.empty() ? 0 : 1;
        if (got_hit != row.expected_hit)
            std::printf("FAIL walk %s: got %d expected %d\n", row.name, got_hit, row.expected_hit);
        assert(got_hit == row.expected_hit);
    }

    // Integer-subtile area_reach vs float std::hypot: boss at (40, 40), radius 10,
    // foe at (46.99/5, 48.99/5) -> subtile (46, 48), 6^2 + 8^2 = 100 <= 100 (hit),
    // whereas float std::hypot(6.99, 8.99) = 11.39 > 10 (would have missed).
    d2d::test::TestData test;
    test.monster(kZombieId, "zombie");
    auto& aura = test.skill(kAuraSkillId, "HolyFire");
    aura.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    aura.aura = true;
    aura.aura_filter = 0xA783u;
    aura.aurarange.code = { { d2d::rules::Calc::Const, 10 } };
    aura.etype = 0;
    aura.hitshift = 0;
    aura.emin = aura.emax = 2560;

    World world(&test.data, -1, -1);
    Level area;
    build_open_level(area, d2d::rules::level_ids::kBloodMoor, false);
    world.level = &area;
    auto& fight = world.fight;
    fight.enter(&area);
    world.actor->player.x = 8.0f;
    world.actor->player.y = 8.0f;

    auto& boss = fight.monsters.emplace_back();
    boss.type = kZombieId;
    boss.id = 501;
    boss.stats.hit_points = boss.hit_points = 100;
    boss.mode = "NU";
    boss.unit.x = 8.0f;
    boss.unit.y = 8.0f;
    boss.aura = kAuraSkillId;
    boss.aura_lvl = 1;
    boss.aura_next = 0;

    std::vector<Foe> foes(1);
    foes[0].alive = true;
    foes[0].x = 46.99f / float(kSubtilesPerCell);
    foes[0].y = 48.99f / float(kSubtilesPerCell);
    fight.monster_auras(foes, 1000);
    assert(foes[0].blows.size() == 1);
}

void run_pulse_damage_cases() {
    for (const auto& row : kAuraPulseDmgCases) {
        d2d::test::TestData test;
        test.monster(kZombieId, "zombie");
        auto& aura = test.skill(kAuraSkillId, "PulseAura");
        aura.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
        aura.aura = true;
        aura.aura_filter = 0xA783u;
        aura.aurarange.code = { { d2d::rules::Calc::Const, 20 } };
        aura.etype = row.etype;
        aura.hitshift = 0;
        aura.emin = aura.emax = row.rolled;

        World world(&test.data, -1, -1);
        Level area;
        build_open_level(area, d2d::rules::level_ids::kBloodMoor, false);
        world.level = &area;
        auto& fight = world.fight;
        fight.enter(&area);
        world.actor->player.x = 8.0f;
        world.actor->player.y = 8.0f;

        auto& boss = fight.monsters.emplace_back();
        boss.type = kZombieId;
        boss.id = 600;
        boss.stats.hit_points = boss.hit_points = 100;
        boss.mode = "NU";
        boss.unit.x = 8.0f;
        boss.unit.y = 8.0f;
        boss.aura = kAuraSkillId;
        boss.aura_lvl = 1;
        boss.aura_next = 0;

        std::vector<Foe> foes(1);
        const auto slot = std::size_t(row.etype);
        foes[0].alive = true;
        foes[0].pet = row.target_type != 0;
        foes[0].x = 8.4f;
        foes[0].y = 8.0f;
        foes[0].fighter.mdr = row.mdr;
        foes[0].fighter.res[slot] = row.res;
        foes[0].fighter.res_total[slot] = row.res;
        foes[0].fighter.res_max[slot] = row.target_type != 0 ? 100 : 75;
        foes[0].fighter.absorb_pct[slot] = row.abs_pct;
        foes[0].fighter.absorb_flat[slot] = row.abs_flat;

        fight.monster_auras(foes, 1000);
        assert(foes[0].blows.size() == 1);
        const auto& blow = foes[0].blows[0];
        const int got_total = blow.sum.value_or(-999999);
        const int got_took = blow.parts[slot].took;
        const int want_clamped = std::max(row.expected_total, 0);
        if (got_total != row.expected_total || got_took != row.expected_took)
            std::printf("FAIL pulse %s: total=%d (want %d) took=%d (want %d)\n",
                        row.name, got_total, row.expected_total, got_took, row.expected_took);
        assert(got_total == row.expected_total);
        assert(got_took == row.expected_took);
        assert(foes[0].damage == (want_clamped >> 8));
        assert(foes[0].frac == (want_clamped & 255));
        assert(blow.raw == 0);
        assert(blow.marked == (row.expected_total > 0));
    }
}

void run_hurt_side_absorb_heal_check() {
    auto life_after_case = [](const AuraPulseDmgOracleCase& row, std::int64_t start_life, std::int64_t max_life) {
        d2d::test::TestData test;
        test.monster(kZombieId, "zombie");
        auto& aura = test.skill(kAuraSkillId, "PulseAura");
        aura.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
        aura.aura = true;
        aura.aura_filter = 0xA783u;
        aura.aurarange.code = { { d2d::rules::Calc::Const, 20 } };
        aura.etype = row.etype;
        aura.hitshift = 0;
        aura.emin = aura.emax = row.rolled;

        World world(&test.data, -1, -1);
        Level area;
        build_open_level(area, d2d::rules::level_ids::kBloodMoor, false);
        world.level = &area;
        auto& fight = world.fight;
        fight.enter(&area);
        world.actor->player.x = 8.0f;
        world.actor->player.y = 8.0f;
        world.actor->character.stats.values[d2d::d2s::kMaxLife] = max_life;
        world.actor->character.stats.values[d2d::d2s::kLife] = start_life;

        auto& boss = fight.monsters.emplace_back();
        boss.type = kZombieId;
        boss.id = 700;
        boss.stats.hit_points = boss.hit_points = 100;
        boss.mode = "NU";
        boss.unit.x = 8.0f;
        boss.unit.y = 8.0f;
        boss.aura = kAuraSkillId;
        boss.aura_lvl = 1;
        boss.aura_next = 0;

        std::vector<Foe> foes(2);
        const auto slot = std::size_t(row.etype);
        foes[0].alive = true;
        foes[0].x = 8.4f;
        foes[0].y = 8.0f;
        foes[0].fighter.mdr = row.mdr;
        foes[0].fighter.res[slot] = row.res;
        foes[0].fighter.res_total[slot] = row.res;
        foes[0].fighter.res_max[slot] = 75;
        foes[0].fighter.absorb_pct[slot] = row.abs_pct;
        foes[0].fighter.absorb_flat[slot] = row.abs_flat;
        foes[1].alive = false;

        fight.monster_auras(foes, 1000);
        fight.hurt_side(std::span<Foe>(foes), 1000);
        return world.actor->character.stats.values[d2d::d2s::kLife];
    };

    constexpr std::int64_t kStartLife = 500LL << 8;
    constexpr std::int64_t kMaxLife = 1000LL << 8;
    // ltng_absorb_flat_20 (index 5): total = 0, took = 3584 -> net heal +3584.
    const std::int64_t after_flat_abs = life_after_case(kAuraPulseDmgCases[5], kStartLife, kMaxLife);
    assert(after_flat_abs == kStartLife + 3584);
    // fire_absorb_pct_15 (index 3): total = 8160, took = 1440 -> heal +1440, then -8160.
    const std::int64_t after_pct_abs = life_after_case(kAuraPulseDmgCases[3], kStartLife, kMaxLife);
    assert(after_pct_abs == kStartLife + 1440 - 8160);
    // cold_mdr_exceeds_rolled (index 7): total = 0, took = -2560 -> no heal, no damage.
    const std::int64_t after_neg_took = life_after_case(kAuraPulseDmgCases[7], kStartLife, kMaxLife);
    assert(after_neg_took == kStartLife);
}

void run_friendly_aura_walk_check() {
    d2d::test::TestData test;
    test.monster(kZombieId, "zombie");
    auto& fanat = test.skill(kFriendlySkillId, "Fanaticism");
    fanat.srvdofunc = d2d::rules::ServerDoFunction::kFriendlyAura;
    fanat.aura = true;
    fanat.aura_filter = 0x12003u;
    fanat.aurarange.code = { { d2d::rules::Calc::Const, 10 } };
    fanat.aurastat[0] = 68;
    fanat.aura_calc[0].code = { { d2d::rules::Calc::Const, 25 } };

    World world(&test.data, -1, -1);
    Level area;
    build_open_level(area, d2d::rules::level_ids::kBloodMoor, false);
    world.level = &area;
    auto& fight = world.fight;
    fight.enter(&area);
    world.actor->player.x = 8.0f;
    world.actor->player.y = 8.0f;

    auto add_mon = [&](int mon_id, float pos_x, float pos_y, int align) -> Monster& {
        auto& mon = fight.monsters.emplace_back();
        mon.type = kZombieId;
        mon.id = mon_id;
        mon.stats.hit_points = mon.hit_points = 100;
        mon.mode = "NU";
        mon.unit.x = pos_x;
        mon.unit.y = pos_y;
        mon.align = align;
        return mon;
    };
    auto& boss = add_mon(800, 8.0f, 8.0f, 0);
    boss.aura = kFriendlySkillId;
    boss.aura_lvl = 1;
    add_mon(801, 46.0f / float(kSubtilesPerCell), 48.0f / float(kSubtilesPerCell), 0);  // dx=6, dy=8 -> in range
    add_mon(802, 47.0f / float(kSubtilesPerCell), 48.0f / float(kSubtilesPerCell), 0);  // dx=7, dy=8 -> out of range
    add_mon(803, 42.0f / float(kSubtilesPerCell), 40.0f / float(kSubtilesPerCell), 2);  // converted -> not ally

    std::vector<Foe> foes;
    fight.monster_auras(foes, 1000);
    assert(fight.monsters[0].aura_rate == 25);
    assert(fight.monsters[1].aura_rate == 25);
    assert(fight.monsters[2].aura_rate == 0);
    assert(fight.monsters[3].aura_rate == 0);

    // FUN_005cf010 still self-applies to the caster via FUN_0056b740, while kSkipTownRooms (0x2000) skips allies in town.
    area.id = d2d::rules::level_ids::kRogueEncampment;
    fight.monster_auras(foes, 1000);
    assert(fight.monsters[0].aura_rate == 25);
    assert(fight.monsters[1].aura_rate == 0);
}

}  // namespace

int main() try {
    run_walk_cases();
    run_pulse_damage_cases();
    run_hurt_side_absorb_heal_check();
    run_friendly_aura_walk_check();
    std::puts("ok: Fight::monster_auras walk, LOS, town filter, MDR-before-resist, and gear absorb match Game.exe");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_monster_aura_pulse: %s\n", error.what());
    return 1;
}
