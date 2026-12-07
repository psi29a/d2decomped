// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for FUN_0056bad0 / FUN_0056b7e0 area walks
// across Fight::area, Fight::burst (hit 20, Lightning Fury), Fight::foes_within
// (Strafe / Charge), Fight::corpse_blast (Corpse Explosion), Fight::cast_on
// (Static Field), and Fight::in_aura: replays frozen Game.exe 1.14d oracle
// cases from tests/area_damage_walk_cases.inc.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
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

struct TargetSpec {
    int dx, dy, align, mode, targetable, in_town, clear_line;
};

struct AreaWalkCase {
    const char* name;
    std::uint32_t aurafilter;
    int cx, cy, radius, target_count;
    TargetSpec targets[4];
    std::uint32_t want_hit_mask;
};

constexpr AreaWalkCase kCases[] = {
#include "../area_damage_walk_cases.inc"
};

constexpr int kFallenRow = 1;
constexpr int kGridCells = 24;
constexpr int kGridSubtiles = kGridCells * 5;
constexpr int kStartLifePoints = 50000;

constexpr float subtile_center(int subtile) {
    return (float(subtile) + 0.5f) / 5.f;
}

Monster make_monster(int id, float pos_x, float pos_y, const TargetSpec& spec) {
    Monster monster;
    monster.type = kFallenRow;
    monster.id = id;
    monster.align = spec.align;
    monster.mode = spec.mode == 12 ? "DD" : "NU";
    monster.buried = spec.targetable == 0;
    monster.stats.level = 10;
    monster.stats.hit_points = kStartLifePoints;
    monster.set_life_fine(spec.mode == 12 ? 0 : kStartLifePoints * 256);
    monster.unit.x = pos_x;
    monster.unit.y = pos_y;
    monster.npc.size_x = 1;
    monster.npc.size_y = 1;
    return monster;
}

Level make_level(int level_id) {
    Level level;
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(kGridCells, kGridCells, 0, 1);
    level.walk.assign(std::size_t(kGridSubtiles) * std::size_t(kGridSubtiles), 0);
    level.rooms.push_back({ .x = 0, .y = 0, .width = kGridCells, .height = kGridCells });
    return level;
}

void block_line_mid(Level& level, int from_x, int from_y, int to_x, int to_y) {
    const int step_x = to_x > from_x ? 1 : (to_x < from_x ? -1 : 0);
    const int step_y = to_y > from_y ? 1 : (to_y < from_y ? -1 : 0);
    const int wall_x = to_x - step_x;
    const int wall_y = to_y - step_y;
    level.walk[std::size_t(wall_y) * std::size_t(kGridSubtiles) + std::size_t(wall_x)] |= 0x04;
}

void init_actor(World& world, Character& character) {
    world.enter(character);
    world.fight.skill_level = [](int) { return 1; };
    world.actor->character.stats.values[d2d::d2s::kLevel] = 30;
    world.actor->character.stats.values[d2d::d2s::kMaxLife] = 500 << 8;
    world.actor->character.stats.values[d2d::d2s::kLife] = 500 << 8;
}

void populate_targets(Fight& fight, Level& level, const AreaWalkCase& row, bool reverse_order = false) {
    fight.monsters.clear();
    for (int step = 0; step < row.target_count; ++step) {
        const int idx = reverse_order ? (row.target_count - 1 - step) : step;
        const auto& spec = row.targets[idx];
        const int target_x = row.cx + spec.dx;
        const int target_y = row.cy + spec.dy;
        if (spec.clear_line == 0) block_line_mid(level, row.cx, row.cy, target_x, target_y);
        fight.monsters.push_back(make_monster(100 + idx, subtile_center(target_x), subtile_center(target_y), spec));
    }
}

void setup_data(d2d::test::TestData& test) {
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    auto& fallen = test.monster(kFallenRow, "fallen1", -1, { 10, 10, 10 });
    fallen.is_att = true;
    fallen.can_walk = true;
    fallen.can_get_hit = true;
    fallen.size = 2;
    fallen.no_ratio = true;
    for (auto& diff : fallen.diff) {
        diff.res = {};
        diff.min_hp = 200;
        diff.max_hp = 200;
    }
    test.mon_level(10, 200, 0, 0, 0);

    auto& fire_ball = test.skill(47, "Fire Ball");
    fire_ball.aura_filter = 0;
    fire_ball.etype = 0;
    fire_ball.emin = 80;
    fire_ball.emax = 120;
    fire_ball.hitshift = 8;

    auto& tornado = test.skill(245, "Tornado");
    tornado.aura_filter = 0xA583u;
    tornado.etype = 0;
    tornado.emin = 100;
    tornado.emax = 100;
    tornado.hitshift = 8;

    auto& fury = test.skill(35, "Lightning Fury");
    fury.aura_filter = 0xA583u;
    fury.etype = 1;
    fury.emin = 50;
    fury.emax = 50;
    fury.hitshift = 8;

    auto& static_field = test.skill(42, "Static Field");
    static_field.srvdofunc = d2d::rules::ServerDoFunction::kStaticField;
    static_field.aura_filter = 0x8783u;
    static_field.etype = 1;
    static_field.calc[0].code = { { d2d::rules::Calc::Const, 25 } };
    static_field.calc[1].code = { { d2d::rules::Calc::Const, 0 } };

    auto& corpse_explosion = test.skill(74, "Corpse Explosion");
    corpse_explosion.srvdofunc = d2d::rules::ServerDoFunction::kCorpseExplosion;
    corpse_explosion.aura_filter = 0;
    corpse_explosion.etype = 0;
    corpse_explosion.calc[0].code = { { d2d::rules::Calc::Const, 60 } };
    corpse_explosion.calc[1].code = { { d2d::rules::Calc::Const, 60 } };
    corpse_explosion.calc[2].code = { { d2d::rules::Calc::Const, 50 } };

    auto& conviction = test.skill(123, "Conviction");
    conviction.aura = true;
    conviction.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    conviction.aura_filter = 0xA583u;

    auto& might = test.skill(98, "Might");
    might.aura = true;
    might.srvdofunc = d2d::rules::ServerDoFunction::kFriendlyAura;
    might.aura_filter = 0x12003u;

    GameData::MissileInfo ball_info;
    ball_info.id = 1;
    ball_info.name = "fireball";
    ball_info.skill = "Fire Ball";
    ball_info.hit_func = 1;
    ball_info.etype = 0;
    ball_info.emin = 80;
    ball_info.emax = 120;
    ball_info.hitshift = 8;
    test.data.missiles.emplace(ball_info.name, ball_info);

    GameData::MissileInfo tornado_info;
    tornado_info.id = 2;
    tornado_info.name = "tornado";
    tornado_info.skill = "Tornado";
    tornado_info.srv_do = 27;
    tornado_info.etype = 0;
    tornado_info.emin = 100;
    tornado_info.emax = 100;
    tornado_info.hitshift = 8;
    test.data.missiles.emplace(tornado_info.name, tornado_info);

    GameData::MissileInfo fury_bolt;
    fury_bolt.id = 3;
    fury_bolt.name = "lightningbolt";
    fury_bolt.vel = 16;
    fury_bolt.range = 20;
    test.data.missiles.emplace(fury_bolt.name, fury_bolt);

    GameData::MissileInfo fury_info;
    fury_info.id = 4;
    fury_info.name = "lightningfury";
    fury_info.hit_func = 20;
    fury_info.hit_sub = fury_bolt.name;
    fury_info.etype = 1;
    test.data.missiles.emplace(fury_info.name, fury_info);
}

std::uint32_t mask_by_id_damage(const Fight& fight, const AreaWalkCase& row, int start_life) {
    std::uint32_t mask = 0;
    for (const auto& monster : fight.monsters) {
        const int idx = monster.id - 100;
        if (idx >= 0 && idx < row.target_count) {
            const int before = row.targets[idx].mode == 12 ? 0 : start_life;
            if (monster.life_fine() < before || monster.struck_by >= 0) mask |= 1u << idx;
        }
    }
    return mask;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    setup_data(test);

    Character character;
    character.character_class = d2d::d2s::kAmazon;
    character.name = "Amazon";
    character.stats.values[d2d::d2s::kLevel] = 30;
    character.stats.values[d2d::d2s::kMaxLife] = 500 << 8;
    character.stats.values[d2d::d2s::kLife] = 500 << 8;

    World world(&test.data, -1, -1);
    init_actor(world, character);
    auto& fight = world.fight;
    auto& actor = *world.actor;

    // 1. Replay frozen Game.exe cases against the corresponding Fight walks.
    int checked = 0;
    for (const auto& row : kCases) {
        const bool in_town = row.target_count > 0 && row.targets[0].in_town != 0;
        Level level = make_level(in_town ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor);
        world.level = &level;
        fight.enter(&level);
        actor.player.x = subtile_center(row.cx);
        actor.player.y = subtile_center(row.cy);
        actor.aura = -1;

        if (row.aurafilter == 0u) {
            populate_targets(fight, level, row);
            auto& ball = test.data.missiles.at("fireball");
            Missile missile{ &ball, subtile_center(row.cx), subtile_center(row.cy), 0, 0, 0, 1000, 2000, {} };
            missile.friendly = true;
            missile.caster = actor.id;
            missile.skill = 47;
            missile.level = 1;
            fight.area(missile, subtile_center(row.cx), subtile_center(row.cy), row.radius, 1000);
            const std::uint32_t got = mask_by_id_damage(fight, row, kStartLifePoints * 256);
            if (got != row.want_hit_mask) {
                std::fprintf(stderr, "Fight::area(0x8583) case=%s got=0x%x want=0x%x\n", row.name, got, row.want_hit_mask);
            }
            assert(got == row.want_hit_mask);
            ++checked;
        } else if (row.aurafilter == 0xA583u) {
            // Tornado (Fight::area with skill aurafilter 0xA583).
            populate_targets(fight, level, row);
            auto& tornado_info = test.data.missiles.at("tornado");
            Missile missile{ &tornado_info, subtile_center(row.cx), subtile_center(row.cy), 0, 0, 0, 1000, 2000, {} };
            missile.friendly = true;
            missile.caster = actor.id;
            missile.skill = 245;
            missile.level = 1;
            fight.area(missile, subtile_center(row.cx), subtile_center(row.cy), row.radius, 1000);
            const std::uint32_t area_got = mask_by_id_damage(fight, row, kStartLifePoints * 256);
            assert(area_got == row.want_hit_mask);

            // Synthetic Tornado check distinguishing skill->aura_filter (0x8783 clear line) from 0x8583 fallback.
            {
                Level los_level = make_level(d2d::rules::level_ids::kBloodMoor);
                world.level = &los_level;
                fight.enter(&los_level);
                fight.monsters.clear();
                block_line_mid(los_level, 50, 50, 54, 50);
                fight.monsters.push_back(make_monster(401, subtile_center(54), subtile_center(50), TargetSpec{ 4, 0, 0, 1, 1, 0, 0 }));
                fight.monsters.push_back(make_monster(402, subtile_center(50), subtile_center(54), TargetSpec{ 0, 4, 0, 1, 1, 0, 1 }));
                test.data.skills.rows[245].aura_filter = 0x8783u;
                Missile los_tornado{ &tornado_info, subtile_center(50), subtile_center(50), 0, 0, 0, 1000, 2000, {} };
                los_tornado.friendly = true;
                los_tornado.caster = actor.id;
                los_tornado.skill = 245;
                los_tornado.level = 1;
                fight.area(los_tornado, subtile_center(50), subtile_center(50), 6, 1000);
                test.data.skills.rows[245].aura_filter = 0xA583u;
                assert(fight.monsters[0].life_fine() == kStartLifePoints * 256);
                assert(fight.monsters[1].life_fine() < kStartLifePoints * 256);
                world.level = &level;
                fight.enter(&level);
            }

            // Lightning Fury (Fight::burst case 20, reverse pack order -> room order).
            populate_targets(fight, level, row, true);
            fight.pending.clear();
            auto& fury_skill = test.data.skills.rows[35];
            fury_skill.aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
            fury_skill.calc[0].code = { { d2d::rules::Calc::Const, 10 } };
            auto& fury_info = test.data.missiles.at("lightningfury");
            fury_info.hit_par1 = row.radius;
            fury_info.hit_par2 = 10;
            Missile fury_missile{ &fury_info, subtile_center(row.cx), subtile_center(row.cy), 0, 0, 0, 1000, 2000, {} };
            fury_missile.friendly = true;
            fury_missile.caster = actor.id;
            fury_missile.skill = 35;
            fury_missile.level = 1;
            fight.burst(fury_missile, 1000);
            std::uint32_t fury_got = 0;
            for (const auto& shot : fight.pending) {
                const float speed = std::hypot(shot.velocity_x, shot.velocity_y);
                assert(speed > 0);
                for (int idx = 0; idx < row.target_count; ++idx) {
                    const float aim_x = float(row.targets[idx].dx);
                    const float aim_y = float(row.targets[idx].dy);
                    const float span = std::hypot(aim_x, aim_y);
                    if (span > 0 && std::abs(shot.velocity_x / speed - aim_x / span) < 1e-4f && std::abs(shot.velocity_y / speed - aim_y / span) < 1e-4f) {
                        fury_got |= 1u << idx;
                    }
                }
            }
            if (fury_got != row.want_hit_mask) {
                std::fprintf(stderr, "Fight::burst(fury) case=%s got=0x%x want=0x%x\n", row.name, fury_got, row.want_hit_mask);
            }
            assert(fury_got == row.want_hit_mask);

            // Conviction in_aura (0xA583).
            test.data.skills.rows[123].aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
            actor.aura = 123;
            std::uint32_t aura_got = 0;
            for (const auto& monster : fight.monsters) {
                const int idx = monster.id - 100;
                if (monster.alive() && fight.in_aura(monster)) aura_got |= 1u << idx;
            }
            assert(aura_got == row.want_hit_mask);
            ++checked;
        } else if (row.aurafilter == 0x8783u) {
            populate_targets(fight, level, row);
            test.data.skills.rows[42].aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
            const auto& static_skill = test.data.skills.rows[42];
            fight.spot(static_skill, 1000, fight.player_caster(static_skill.id));
            const std::uint32_t got = mask_by_id_damage(fight, row, kStartLifePoints * 256);
            if (got != row.want_hit_mask) {
                std::fprintf(stderr, "StaticField case=%s got=0x%x want=0x%x\n", row.name, got, row.want_hit_mask);
            }
            assert(got == row.want_hit_mask);
            ++checked;
        } else if (row.aurafilter == 0xA783u) {
            populate_targets(fight, level, row);
            const auto found = fight.foes_within(row.radius);
            std::uint32_t got = 0;
            for (const int idx : found) got |= 1u << (fight.monsters[std::size_t(idx)].id - 100);
            if (got != row.want_hit_mask) {
                std::fprintf(stderr, "foes_within case=%s got=0x%x want=0x%x\n", row.name, got, row.want_hit_mask);
            }
            assert(got == row.want_hit_mask);
            ++checked;
        } else if (row.aurafilter == 0x12003u) {
            populate_targets(fight, level, row);
            test.data.skills.rows[98].aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
            actor.aura = 98;
            std::uint32_t got = 0;
            for (const auto& monster : fight.monsters) {
                const int idx = monster.id - 100;
                if (monster.alive() && fight.in_aura(monster)) got |= 1u << idx;
            }
            if (got != row.want_hit_mask) {
                std::fprintf(stderr, "in_aura(Might) case=%s got=0x%x want=0x%x\n", row.name, got, row.want_hit_mask);
            }
            assert(got == row.want_hit_mask);
            ++checked;
        }
    }
    assert(checked == std::ssize(kCases));

    // 2. Integer-subtile check inside Fight::area, Fight::burst (Lightning Fury), Fight::in_aura, and Fight::enemy_auras:
    //    missile/caster near subtile (50, 50) west edge (10.02, 10.02), target at (55, 50) east edge (11.18, 10.02):
    //    float std::hypot * 5 = 5.8 > 5 (float missed), integer subtile dx = 5 <= 5 (hits).
    {
        Level level = make_level(d2d::rules::level_ids::kBloodMoor);
        world.level = &level;
        fight.enter(&level);
        fight.monsters.clear();
        const float edge_origin = 10.02f;
        const float edge_far = 11.18f;
        actor.player.x = edge_origin;
        actor.player.y = edge_origin;
        test.data.skills.rows[123].aurarange.code = { { d2d::rules::Calc::Const, 5 } };
        actor.aura = 123;

        Monster exact_subtile = make_monster(201, edge_far, edge_origin, TargetSpec{ 5, 0, 0, 1, 1, 0, 1 });
        fight.add_monster(std::move(exact_subtile));
        assert(fight.in_aura(fight.monsters[0]));
        assert(fight.enemy_auras(fight.monsters[0]).size() == 1);

        auto& ball = test.data.missiles.at("fireball");
        Missile ball_missile{ &ball, edge_origin, edge_origin, 0, 0, 0, 1000, 2000, {} };
        ball_missile.friendly = true;
        ball_missile.caster = actor.id;
        ball_missile.skill = 47;
        ball_missile.level = 1;
        fight.area(ball_missile, edge_origin, edge_origin, 5, 1000);
        assert(fight.monsters[0].life_fine() < kStartLifePoints * 256);

        // Nonzero damage span advances fight.rng when entering strike() on a hostile target,
        // so leaving fight.rng unchanged for an align == 2 ally proves strike() was skipped.
        fight.monsters.clear();
        fight.monsters.push_back(make_monster(202, subtile_center(51), subtile_center(50), TargetSpec{ 1, 0, 0, 1, 1, 0, 1 }));
        const auto hostile_rng_before = fight.rng;
        Missile span_missile{ &ball, subtile_center(50), subtile_center(50), 0, 0, 0, 1000, 2000, {} };
        span_missile.friendly = true;
        span_missile.caster = actor.id;
        span_missile.skill = 47;
        span_missile.level = 1;
        fight.area(span_missile, subtile_center(50), subtile_center(50), 5, 1000);
        assert(fight.rng.low != hostile_rng_before.low || fight.rng.high != hostile_rng_before.high);

        fight.monsters.clear();
        fight.monsters.push_back(make_monster(203, subtile_center(51), subtile_center(50), TargetSpec{ 1, 0, 2, 1, 1, 0, 1 }));
        const auto ally_rng_before = fight.rng;
        Missile ally_missile{ &ball, subtile_center(50), subtile_center(50), 0, 0, 0, 1000, 2000, {} };
        ally_missile.friendly = true;
        ally_missile.caster = actor.id;
        ally_missile.skill = 47;
        ally_missile.level = 1;
        fight.area(ally_missile, subtile_center(50), subtile_center(50), 5, 1000);
        assert(fight.rng.low == ally_rng_before.low && fight.rng.high == ally_rng_before.high);
        assert(fight.monsters[0].struck_by == -1);
        assert(!fight.in_aura(fight.monsters[0]));
        assert(fight.enemy_auras(fight.monsters[0]).empty());
        fight.monsters.clear();
        fight.add_monster(make_monster(201, edge_far, edge_origin, TargetSpec{ 5, 0, 0, 1, 1, 0, 1 }));

        fight.pending.clear();
        auto& fury_skill = test.data.skills.rows[35];
        fury_skill.aurarange.code = { { d2d::rules::Calc::Const, 5 } };
        fury_skill.calc[0].code = { { d2d::rules::Calc::Const, 4 } };
        auto& fury_info = test.data.missiles.at("lightningfury");
        fury_info.hit_par1 = 5;
        fury_info.hit_par2 = 4;
        Missile fury_missile{ &fury_info, edge_origin, edge_origin, 0, 0, 0, 1000, 2000, {} };
        fury_missile.friendly = true;
        fury_missile.caster = actor.id;
        fury_missile.skill = 35;
        fury_missile.level = 1;
        fight.burst(fury_missile, 1000);
        assert(fight.pending.size() == 1);
    }

    // 3. Fight::corpse_blast skips converted allies (align == 2) and hits nothing when aurarange == 0.
    {
        Level level = make_level(d2d::rules::level_ids::kBloodMoor);
        world.level = &level;
        fight.enter(&level);
        fight.monsters.clear();
        actor.aura = -1;

        Monster corpse = make_monster(301, subtile_center(50), subtile_center(50), TargetSpec{ 0, 0, 0, 12, 1, 0, 1 });
        Monster hostile = make_monster(302, subtile_center(52), subtile_center(50), TargetSpec{ 2, 0, 0, 1, 1, 0, 1 });
        Monster ally = make_monster(303, subtile_center(51), subtile_center(50), TargetSpec{ 1, 0, 2, 1, 1, 0, 1 });
        fight.add_monster(std::move(corpse));
        fight.add_monster(std::move(hostile));
        fight.add_monster(std::move(ally));

        test.data.skills.rows[74].aurarange.code = { { d2d::rules::Calc::Const, 10 } };
        fight.corpse_blast(test.data.skills.rows[74], 1, 0, 30, 0, 1000);
        assert(fight.monsters[1].life_fine() < kStartLifePoints * 256);
        assert(fight.monsters[2].life_fine() == kStartLifePoints * 256);

        // aurarange == 0 -> walk == 0 -> hits nothing (even at offset 0).
        fight.monsters.clear();
        Monster zero_corpse = make_monster(304, subtile_center(50), subtile_center(50), TargetSpec{ 0, 0, 0, 12, 1, 0, 1 });
        Monster zero_hostile = make_monster(305, subtile_center(50), subtile_center(50), TargetSpec{ 0, 0, 0, 1, 1, 0, 1 });
        fight.add_monster(std::move(zero_corpse));
        fight.add_monster(std::move(zero_hostile));
        test.data.skills.rows[74].aurarange.code = { { d2d::rules::Calc::Const, 0 } };
        fight.corpse_blast(test.data.skills.rows[74], 1, 0, 30, 0, 1000);
        assert(fight.monsters[1].life_fine() == kStartLifePoints * 256);
    }

    std::puts("test_area_ally_filter: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_area_ally_filter: %s\n", error.what());
    return 1;
}
