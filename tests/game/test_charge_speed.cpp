// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Charge's run (FUN_005cf6b0, 0x5cf833..0x5cf864): RunVelocity x
// (max(stat 0x43, 50) + Param1) / 100, including FUN_00620e80's integer
// run bonus and chill's -50. Its path keeps the player's mask with the units'
// 0x1000, so it goes round a monster in its line.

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

    const auto small = std::ranges::find_if(data->monsters.types, [](const MonType& row) { return row.size == 1 && row.is_att; });
    assert(small != data->monsters.types.end());
    const auto charge_at = [&](float apart, int type) {
        Monster target;
        target.type = type;
        target.id = 0x7ffff1;
        target.hit_points = target.stats.hit_points = 100000;
        target.stats.armor_class = -1000;
        target.mode = "NU";
        target.stun_until = ~0u;
        fight.monsters.clear();
        fight.monsters.push_back(std::move(target));
        fight.monsters[0].unit.x = hero.player.x + apart;
        fight.monsters[0].unit.y = hero.player.y;
        for (int wait = 0; wait < 200 && hero.pmode >= 0; ++wait) {     // the last swing played out
            now += kTickMs;
            world.tick({}, now, now - kTickMs);
        }
        hero.character.stats.values[d2d::d2s::kMana] = 100 << 8;
        const Order order_at{ hero.id, cmd::UseSkill{ charge->id, fight.monsters[0].unit.x, fight.monsters[0].unit.y, fight.monsters[0].id, true, -1, false } };
        world.tick({ &order_at, 1 }, now, now - kTickMs);
        assert(hero.swing_skill == charge->id && hero.smove.active);
    };
    // A run its path cuts short out of reach turns to the next unit within 3 (FUN_0056bd10 flags 3, radius 3) when
    // FUN_00622c40 has it in reach (0x5cfa2d..0x5cfa57), but no do is left to strike it (bugs.md #150).
    charge_at(5.f, int(small - data->monsters.types.begin()));
    const float stop_x = hero.player.x + 2.f - 0.65f;               // where the wall below stops the run
    const int wall_x = int(std::floor((hero.player.x + 2.f) * 5));
    const int width = open.ds1.width() * 5;
    for (int row = int(std::floor(hero.player.y * 5)) - 6; row <= int(std::floor(hero.player.y * 5)) + 6; ++row)
        open.walk[std::size_t(row) * std::size_t(width) + std::size_t(wall_x)] = 1;
    auto& beside = fight.monsters.emplace_back(fight.monsters[0]);
    beside.id = 0x7ffff2;
    beside.unit.x = stop_x; beside.unit.y = hero.player.y + 0.5f;
    int picked = -2;
    for (int frame = 1; frame < 200 && hero.pmode >= 0; ++frame) {
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
        if (picked == -2 && !hero.smove.active) picked = hero.attack_mon;
    }
    assert(picked == 1 && hero.pmode < 0 && fight.monsters[1].hit_points == 100000 && fight.monsters[0].hit_points == 100000);
    std::printf("OK: a Charge cut short takes the next unit within 3 in reach, and doesn't strike it\n");

    // Its path keeps the player's mask (0x1c09, the units' 0x1000: FUN_005cf6b0 calls no FUN_00648ce0), so a
    // monster standing on the line is gone round, never run through, and the charge still reaches its target.
    {
        std::ranges::fill(open.walk, std::uint16_t(0));               // the wall above gone
        fight.monsters.resize(1);
        fight.monsters[0].hit_points = fight.monsters[0].stats.hit_points = 100000;
        for (int wait = 0; wait < 200 && hero.pmode >= 0; ++wait) {     // the last swing played out
            now += kTickMs;
            world.tick({}, now, now - kTickMs);
        }
        hero.player.x = std::floor(hero.player.x * 5) / 5 + 0.1f;
        hero.player.y = std::floor(hero.player.y * 5) / 5 + 0.1f;
        auto& target = fight.monsters[0];
        target.unit.x = hero.player.x + 4.f; target.unit.y = hero.player.y;
        Monster blocker = target;
        blocker.id = 0x7ffff1;
        blocker.unit.x = hero.player.x + 2.f;
        fight.monsters.push_back(std::move(blocker));
        const float line_y = hero.player.y;
        now += 100 * kTickMs;
        hero.character.stats.values[d2d::d2s::kMana] = 100 << 8;
        const Order around{ hero.id, cmd::UseSkill{ charge->id, fight.monsters[0].unit.x, fight.monsters[0].unit.y, fight.monsters[0].id, true, -1, false } };
        world.tick({ &around, 1 }, now, now - kTickMs);
        assert(hero.swing_skill == charge->id && hero.smove.active && !hero.smove.route.empty());
        bool through = false, struck = false;
        float off_line = 0;
        for (int frame = 1; frame < 400 && !struck; ++frame) {
            now += kTickMs;
            world.tick({}, now, now - kTickMs);
            struck = !hero.smove.active;
            Crowd in_way;
            in_way.units.push_back(&fight.monsters[1].unit);
            through = through || in_way.at(hero.player.x, hero.player.y, &hero.player);
            off_line = std::max(off_line, std::abs(hero.player.y - line_y));
        }
        assert(struck && !through && off_line > 0.15f && fight.melee_reach_to(fight.monsters[0], false, false));
        std::printf("OK: Charge goes round a monster in its line (%.1f cells off it) and reaches its target\n", double(off_line));
    }

    // A target farther than one pass of the sequence: the run goes on until FUN_00622c40 has it in reach, the
    // swing's frames don't end it.
    {
        fight.monsters.resize(1);
        charge_at(8.f, int(small - data->monsters.types.begin()));
        const std::uint32_t started = now, pass = std::uint32_t(hero.seq.size()) * hero.seq_frame_ms;
        bool arrived = false;
        for (int frame = 1; frame < 400 && hero.pmode >= 0 && !arrived; ++frame) {
            now += kTickMs;
            world.tick({}, now, now - kTickMs);
            arrived = !hero.smove.active && fight.melee_reach_to(fight.monsters[0], false, false);
        }
        assert(arrived && now - started > pass);
        std::printf("OK: Charge runs %u ms to a far target, past one pass of its frames (%u ms)\n", now - started, pass);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
