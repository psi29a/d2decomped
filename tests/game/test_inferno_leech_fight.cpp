// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hits 31 and 55 of a monster's missile against the REAL Fight:
// - hit 31 (firehead, FUN_005abd70) heals the shooter FUN_00552fd0 finds: a wild Vampire, or a revived one
//   (a player's pet), up to its max; a dead one is left (Fight::leech_shooter).
// - hit 55 (baal inferno, FUN_005acb60) writes the mana before FUN_005adf10 rolls the damage (FUN_005a89a0), so
//   Energy Shield's absorb pays from what the drain left (Fight::hurt_side): a drain of 50 from 100 mana
//   then a blow lands as the same blow on 50 mana with no drain, and the mana never goes under 0.
// Needs the game data; SKIPs without it.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <span>
#include <utility>

using namespace d2d::game;
namespace rules = d2d::rules;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::printf("FAIL: load_game_data failed\n"); return 1; }
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    rules::Rng made_rng(7);
    auto made = new_character(*data, 4, "Headless", false, true, made_rng);
    Character character;
    character.character_class = 4;   // not a Sorceress: the shield's sound cue needs no cue table
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    constexpr std::uint32_t kTick = 40;
    for (std::uint32_t tick = 1; tick <= 25; ++tick) world.tick({}, tick * kTick, (tick - 1) * kTick);
    auto& fight = world.fight;
    auto& hero = *world.actor;
    const std::uint32_t now = 30 * kTick;

    // Hit 31: a revived Vampire (a pet) at 40 of 100 life takes 30, then is capped at its max; a dead one takes none.
    {
        auto& pet = hero.pets.emplace_back();
        pet.monster.id = 90001;
        pet.monster.stats.hit_points = 100;
        pet.monster.hit_points = 40;
        fight.leech_shooter(90001, 30 * 256);
        assert(hero.pets.back().monster.hit_points == 70);
        fight.leech_shooter(90001, 500 * 256);
        assert(hero.pets.back().monster.hit_points == 100);
        hero.pets.back().monster.hit_points = 0;
        fight.leech_shooter(90001, 30 * 256);
        assert(hero.pets.back().monster.hit_points == 0);
        hero.pets.pop_back();
    }

    // Hit 55 then Energy Shield: one physical blow of 200 under a level-40 shield.
    int es_id = -1;
    for (int id = 0; id < 400 && es_id < 0; ++id)
        if (const auto* skill = data->skills.get(id); skill && skill->aurastate == "energyshield") es_id = id;
    assert(es_id >= 0);
    const auto states = hero.self_states;
    const std::int64_t life_before = std::int64_t{ 2000 } << 8;   // enough that the blow kills no one
    hero.character.stats.values[d2d::d2s::kMaxLife] = life_before;
    auto run = [&](std::int64_t mana, int drop) {
        rules::MonStats attacker;
        attacker.level = 1;
        for (auto& element_row : attacker.elements) element_row.type = -1;
        attacker.a1_min = attacker.a1_max = 200;
        std::array side{ fight.player_foe(now), fight.merc_foe(now) };
        auto& foe = side[0];
        foe.fighter.dr_pct = 0; foe.fighter.dr_flat = 0; foe.fighter.mdr = 0;
        rules::Rng rng(12345);
        foe.take(rules::monster_blow(foe.fighter, 1, rules::Motion::running, attacker, false, rng, false, true, true));
        foe.mana_drop = drop;
        hero.self_states = states;
        hero.self_states.push_back({ es_id, 40, ~0u });
        hero.absorb_pool = 0; hero.absorb_skill = -1;
        hero.character.stats.values[d2d::d2s::kMana] = mana;
        hero.character.stats.values[d2d::d2s::kLife] = life_before;
        hero.self_hurt = 0;
        hero.pmode = -1;
        fight.hurt_side(side, now);
        return std::pair{ hero.character.stats.values[d2d::d2s::kLife], hero.character.stats.values[d2d::d2s::kMana] };
    };
    const auto drained = run(100 << 8, 50 << 8);
    const auto plain = run(50 << 8, 0);
    std::printf("inferno 50 of 100 mana, then 200 under the shield: life %lld mana %lld (no drain on 50: life %lld mana %lld)\n",
                static_cast<long long>(drained.first), static_cast<long long>(drained.second),
                static_cast<long long>(plain.first), static_cast<long long>(plain.second));
    assert(drained == plain);
    assert(drained.second >= 0);
    hero.self_states = states;
    std::puts("OK: hit 31 heals a revived shooter; hit 55's drain comes off before Energy Shield (FUN_005abd70, FUN_005acb60)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_inferno_leech_fight: %s\n", error.what());
    return 1;
}
