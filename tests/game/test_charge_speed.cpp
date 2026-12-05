// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Charge's run (FUN_005cf6b0, 0x5cf833..0x5cf864): RunVelocity x
// (max(stat 0x43, 50) + Param1) / 100, including FUN_00620e80's integer
// run bonus and chill's -50.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kPaladin = 3;
    auto made = new_character(*data, kPaladin, "Charger", false, true, rng);
    Character character;
    character.character_class = kPaladin;
    character.name = "Charger";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& hero = *world.actor;

    const auto* charge = data->skills.get(data->skills.by_name.at("Charge"));
    assert(charge);
    const auto speed_at = [&](int bonus, bool chilled) {
        hero.player_combat.velocity_pct = bonus;
        hero.chilled = chilled ? 3000 * kTickMs : 0;
        world.fight.start_move(*charge, 2000 * kTickMs);
        return hero.smove.speed;
    };
    const auto expected = [&](int bonus, bool chilled) {
        const int velocity = d2d::rules::charge_velocity(data->walk_velocity[kPaladin], data->run_velocity[kPaladin], bonus, chilled, charge->par[0]);
        return cells_per_sec(float(velocity) / 256.f);
    };
    for (const int bonus : { -200, -80, 0, 40 })
        for (const bool chilled : { false, true })
            assert(std::abs(speed_at(bonus, chilled) - expected(bonus, chilled)) < 1e-6f);
    std::printf("OK: Charge includes its integer run bonus and chill, at least 50\n");

    // Its run turns into the attack when FUN_00622c40(charger, target, 0) says so (FUN_005cf900 0x5cf9c5): the unit
    // distance with the target's size against the weapon's range, not the distance between the centres.
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    fight.skill_level = [](int) { return 1; };
    std::uint32_t now = 3000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    hero.player_combat.velocity_pct = 0;
    hero.chilled = 0;
    using MonType = decltype(data->monsters.types)::value_type;
    const auto large = std::ranges::find_if(data->monsters.types, [](const MonType& row) { return row.size >= 3 && row.is_att; });
    assert(large != data->monsters.types.end());
    Monster foe;
    foe.type = int(large - data->monsters.types.begin());
    foe.id = 0x7ffff0;
    foe.hit_points = foe.stats.hit_points = 100000;
    foe.mode = "NU";
    foe.stun_until = ~0u;                                           // it stands: no walk at him, no blow to cut the run
    fight.monsters.clear();
    fight.monsters.push_back(std::move(foe));
    fight.monsters[0].unit.x = hero.player.x + 6.f;
    fight.monsters[0].unit.y = hero.player.y;
    hero.character.stats.values[d2d::d2s::kMana] = 100 << 8;
    const Order order{ hero.id, cmd::UseSkill{ charge->id, fight.monsters[0].unit.x, fight.monsters[0].unit.y, fight.monsters[0].id, true, -1, false } };
    world.tick({ &order, 1 }, now, now - kTickMs);
    assert(hero.swing_skill == charge->id && hero.smove.active);
    bool attacked = false, reached = false, ran_out_of_reach = true;
    float apart_at_attack = -1.f;
    for (int frame = 1; frame < 200 && !attacked; ++frame) {
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
        attacked = !hero.smove.active;
        reached = fight.melee_reach_to(fight.monsters[0], false, false);
        if (attacked) apart_at_attack = std::hypot(fight.monsters[0].unit.x - hero.player.x, fight.monsters[0].unit.y - hero.player.y);
        else ran_out_of_reach = ran_out_of_reach && !reached;       // still running only out of reach
    }
    std::printf("Charge at a size-%d monster: the attack at %.2f cells\n", large->size, double(apart_at_attack));
    assert(attacked && reached && ran_out_of_reach);                // it turned on the frame FUN_00622c40 said in reach
    std::printf("OK: Charge turns to its attack on FUN_00622c40's reach\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
