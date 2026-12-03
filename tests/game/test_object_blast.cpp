// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for object blasts (FUN_00584240 -> FUN_00641890,
// FUN_005dfa00 -> FUN_0057c1e0 -> FUN_0057c6c0 / FUN_0057a980) against frozen
// Game.exe 1.14d oracle vectors (tools/emu/object_blast.py -> tests/object_blast_cases.inc).

#include "../object_blast_cases.inc"

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/internal.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kZombieId = 1;
constexpr int kAmpDamageId = 66;
constexpr int kMapCells = 12;
constexpr int kSubtilesPerCell = 5;
constexpr int kMapWidth = kMapCells * kSubtilesPerCell;

d2d::rules::Rng find_hit_seed(std::int64_t life, int level, int dex, int defense) {
    for (std::uint32_t seed_val = 1; seed_val < 10000; ++seed_val) {
        d2d::rules::Rng probe{ seed_val };
        if (d2d::rules::object_blast(life, level, dex, defense, probe) > 0)
            return d2d::rules::Rng{ seed_val };
    }
    return d2d::rules::Rng{ 1 };
}

void build_single_room(Level& area) {
    area.id = d2d::rules::level_ids::kBloodMoor;
    area.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
    area.walk.assign(std::size_t(kMapWidth) * std::size_t(kMapWidth), 0);
    area.rooms.push_back({ .x = 0, .y = 0, .width = kMapCells, .height = kMapCells });
}

void run_barrel_reach_cases() {
    const auto hit_seed = find_hit_seed(400LL << 8, 5, 0, 0);
    for (const auto& row : kBarrelReachCases) {
        d2d::test::TestData test;
        test.monster(kZombieId, "zombie").size = 1;

        Level area;
        build_single_room(area);
        Npc barrel;
        barrel.root = "objects";
        barrel.object_id = d2d::rules::object_ids::kExplodingBarrel;
        barrel.x = 4.0f;  // subtile 20
        barrel.y = 4.0f;  // subtile 20
        barrel.size_x = 1;
        barrel.seed = hit_seed;
        area.npcs.push_back(std::move(barrel));

        World world(&test.data, -1, -1);
        world.level = &area;
        world.fight.mon_level = &area;
        world.actor->player.x = 1.0f;
        world.actor->player.y = 1.0f;
        world.actor->character.stats.values[d2d::d2s::kLife] = 0;

        auto& mon = world.fight.monsters.emplace_back();
        mon.type = kZombieId;
        mon.id = 500;
        mon.hit_points = mon.stats.hit_points = 400;
        mon.stats.level = 5;
        mon.mode = "NU";
        mon.unit.x = (20.0f + float(row.dx) + 0.5f) / float(kSubtilesPerCell);
        mon.unit.y = (20.0f + float(row.dy) + 0.5f) / float(kSubtilesPerCell);

        world.explode(0, 1000);
        const int got_hit = mon.life_fine() < (400 << 8) ? 1 : 0;
        if (got_hit != row.expected_hit)
            std::printf("FAIL reach %s: got=%d want=%d\n", row.name, got_hit, row.expected_hit);
        assert(got_hit == row.expected_hit);
    }

    // Integer-subtile FUN_00641890 vs float std::hypot: barrel at (20, 20),
    // monster at (22.99/5, 22.99/5) -> subtile (22, 22), 2^2 + 2^2 = 8 <= 9 (hit),
    // whereas float std::hypot(2.99, 2.99) = 4.23 > 3 (would have missed).
    d2d::test::TestData test;
    test.monster(kZombieId, "zombie").size = 1;
    Level area;
    build_single_room(area);
    Npc barrel;
    barrel.root = "objects";
    barrel.object_id = d2d::rules::object_ids::kExplodingBarrel;
    barrel.x = 4.0f;
    barrel.y = 4.0f;
    barrel.size_x = 1;
    barrel.seed = hit_seed;
    area.npcs.push_back(std::move(barrel));

    World world(&test.data, -1, -1);
    world.level = &area;
    world.fight.mon_level = &area;
    world.actor->player.x = 1.0f;
    world.actor->player.y = 1.0f;
    world.actor->character.stats.values[d2d::d2s::kLife] = 0;

    auto& mon = world.fight.monsters.emplace_back();
    mon.type = kZombieId;
    mon.id = 501;
    mon.hit_points = mon.stats.hit_points = 400;
    mon.stats.level = 5;
    mon.mode = "NU";
    mon.unit.x = 22.99f / float(kSubtilesPerCell);
    mon.unit.y = 22.99f / float(kSubtilesPerCell);

    world.explode(0, 1000);
    assert(mon.life_fine() < (400 << 8));
}

void run_blast_life_cases() {
    for (const auto& row : kBlastLifeCases) {
        std::int64_t life = row.life;
        if (row.kind == 0) {
            const int taken = d2d::rules::blast_taken(row.damage, row.flat, row.res);
            take_blast(life, taken);
        } else {
            take_fire_blast(life, row.max_life, row.damage, row.flat, row.res, row.abs_pct, row.abs_flat);
        }
        if (life != row.expected_life)
            std::printf("FAIL blast %s: got=%lld want=%d\n", row.name, static_cast<long long>(life), row.expected_life);
        assert(life == row.expected_life);
    }
}

void run_soul_burn_absorb_heal_check() {
    d2d::test::TestData test;
    test.monster(kZombieId, "zombie");
    Level area;
    build_single_room(area);

    constexpr std::int64_t kStartLife = 20000;
    constexpr std::int64_t kMaxLife = 30000;
    const auto hit_seed = find_hit_seed(kStartLife, 10, 0, 0);

    Npc soul;
    soul.root = "objects";
    soul.object_id = 354;
    soul.x = 4.0f;
    soul.y = 4.0f;
    soul.size_x = 1;
    soul.parm[0] = 4;
    soul.seed = hit_seed;

    World world(&test.data, -1, -1);
    world.level = &area;
    world.actor->player.x = 4.2f;
    world.actor->player.y = 4.0f;
    world.actor->character.stats.values[d2d::d2s::kLevel] = 10;
    world.actor->character.stats.values[d2d::d2s::kLife] = kStartLife;
    world.actor->character.stats.values[d2d::d2s::kMaxLife] = kMaxLife;
    world.actor->player_combat.res[0] = 75;
    world.actor->player_combat.absorb_flat[0] = 20;

    auto probe = hit_seed;
    const int rolled = d2d::rules::object_blast(kStartLife, 10, 0, 0, probe);
    assert(rolled > 0);
    std::int64_t want_life = kStartLife;
    take_fire_blast(want_life, kMaxLife, rolled, 0, 75, 0, 20);
    assert(want_life > kStartLife);  // flat fire absorb heals net life

    world.soul_burn(soul);
    assert(world.actor->character.stats.values[d2d::d2s::kLife] == want_life);
}

void run_cursed_monster_barrel_check() {
    d2d::test::TestData test;
    test.monster(kZombieId, "zombie").size = 1;
    auto& amp = test.skill(kAmpDamageId, "Amplify Damage");
    amp.auratarget = "amplifydamage";
    amp.aurastat[0] = d2d::d2s::kDamageResist;
    amp.aura_calc[0].code = { { d2d::rules::Calc::Const, -100 } };

    constexpr int kStartHp = 500;
    const auto hit_seed = find_hit_seed(std::int64_t(kStartHp) << 8, 5, 0, 0);
    auto probe = hit_seed;
    const int rolled = d2d::rules::object_blast(std::int64_t(kStartHp) << 8, 5, 0, 0, probe);
    assert(rolled > 0);

    Level area;
    build_single_room(area);
    Npc barrel;
    barrel.root = "objects";
    barrel.object_id = d2d::rules::object_ids::kExplodingBarrel;
    barrel.x = 4.0f;
    barrel.y = 4.0f;
    barrel.size_x = 1;
    barrel.seed = hit_seed;
    area.npcs.push_back(std::move(barrel));

    World world(&test.data, -1, -1);
    world.level = &area;
    world.fight.mon_level = &area;
    world.actor->player.x = 1.0f;
    world.actor->player.y = 1.0f;
    world.actor->character.stats.values[d2d::d2s::kLife] = 0;

    auto& mon = world.fight.monsters.emplace_back();
    mon.type = kZombieId;
    mon.id = 600;
    mon.hit_points = mon.stats.hit_points = kStartHp;
    mon.stats.level = 5;
    mon.mode = "NU";
    mon.unit.x = 4.2f;
    mon.unit.y = 4.0f;
    mon.curse = { kAmpDamageId, 1, 9000 };

    world.explode(0, 1000);
    // Under Amplify Damage (-100% physical resist), barrel blast deals 2x rolled damage.
    const int want_life = (kStartHp << 8) - d2d::rules::blast_taken(rolled, 0, -100);
    assert(mon.life_fine() == want_life);

    // An expired curse (now_ms >= until) is ignored by target_of(..., now_ms).
    mon.hit_points = mon.stats.hit_points = kStartHp;
    mon.life_frac = 0;
    mon.curse = { kAmpDamageId, 1, 2000 };
    area.npcs[0].seed = hit_seed;
    world.operated.clear();
    world.explode(0, 2000);
    const int want_unamplified = (kStartHp << 8) - d2d::rules::blast_taken(rolled, 0, 0);
    assert(mon.life_fine() == want_unamplified);
}

}  // namespace

int main() try {
    run_barrel_reach_cases();
    run_blast_life_cases();
    run_soul_burn_absorb_heal_check();
    run_cursed_monster_barrel_check();
    std::puts("ok: object blasts, barrel subtile reach, and fire absorb heal match Game.exe");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_object_blast: %s\n", error.what());
    return 1;
}
