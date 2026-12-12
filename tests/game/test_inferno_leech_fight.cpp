// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hits 31 and 55 of a monster's missile against the REAL Fight, on synthetic rows (no game data):
// - hit 31 (firehead, FUN_005abd70) heals the shooter FUN_00552fd0 finds: a wild Vampire, or a revived one
//   (a player's pet), up to its max; a dead one is left (Fight::leech_shooter).
// - hit 55 (baal inferno, FUN_005acb60) writes the mana before FUN_005adf10 rolls its record (FUN_005a89a0), and
//   FUN_0057c6c0 runs a record whole before the next: under Energy Shield each record's drain comes off the mana the
//   earlier records' charges left, then its own charge (Fight::absorb, through Fight::hurt_side). A record that finds
//   no mana deals nothing (it returns 1). With no shield the frame's drain comes off as it was taken.

#include <ai/units.hpp>
#include <combat.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <missile_hits.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <utility>

using namespace d2d::game;
namespace rules = d2d::rules;

int main() try {
    d2d::test::TestData fixture;
    constexpr int kShieldId = 58;
    const rules::CalcNames names{};
    auto& shield_skill = fixture.skill(kShieldId, "Energy Shield");
    shield_skill.aurastate = "energyshield";
    shield_skill.calc[0] = rules::compile_calc("100", names);   // the whole field while the mana lasts
    shield_skill.calc[1] = rules::compile_calc("16", names);    // one mana point a point
    fixture.state("energyshield");
    auto& data = fixture.data;
    Level arena;
    arena.id = 2;
    arena.ds1 = d2d::ds1::Map(30, 30, 0, 1);
    arena.walk.resize(150 * 150);
    const Level* level = &arena;
    rules::Rng random{ 7 };
    Cues cues;
    cues.game_data = &data;
    Loot loot{ &data, level, random, cues };
    loot.ground_level = level;
    Fight fight{ &data, level, random, loot, cues };
    Fight::Hero hero;
    fight.heroes.push_back(&hero);
    fight.act_as(hero);
    constexpr std::uint32_t kNow = 1200;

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

    // Hit 55: one frame's physical blows of `points` each on the player, the Infernos' sHitPar1 on them (0: a plain blow),
    // the drain the flight took by the frame's running mana; the life lost and the mana left, in 256ths.
    constexpr std::int64_t kLife = std::int64_t{ 2000 } << 8;   // enough that no blow kills
    auto run = [&](std::int64_t mana, bool shield, std::initializer_list<std::pair<int, int>> blows) {
        std::array side{ fight.player_foe(kNow), fight.merc_foe(kNow) };
        auto& foe = side[0];
        foe.fighter.dr_pct = 0; foe.fighter.dr_flat = 0; foe.fighter.mdr = 0;
        int running = int(mana);
        for (const auto& [points, pct] : blows) {
            rules::MonStats attacker;
            attacker.level = 1;
            for (auto& element_row : attacker.elements) element_row.type = -1;
            attacker.a1_min = attacker.a1_max = points;
            rules::Rng rng(12345);
            foe.take(rules::monster_blow(foe.fighter, 1, rules::Motion::running, attacker, false, rng, false, true, true));
            if (pct == 0) continue;
            foe.blows.back().inferno_pct = pct;
            const auto left = rules::inferno_mana(true, running, pct);
            assert(left);
            foe.mana_drop += running - *left;
            running = *left;
        }
        hero.self_states.clear();
        if (shield) hero.self_states.push_back({ kShieldId, 1, ~0u });
        hero.absorb_pool = 0; hero.absorb_skill = -1;
        hero.character.stats.values[d2d::d2s::kMaxLife] = kLife;
        hero.character.stats.values[d2d::d2s::kLife] = kLife;
        hero.character.stats.values[d2d::d2s::kMana] = mana;
        hero.self_hurt = 0;
        hero.pmode = -1;
        fight.hurt_side(side, kNow);
        return std::pair{ kLife - hero.character.stats.values[d2d::d2s::kLife], hero.character.stats.values[d2d::d2s::kMana] };
    };
    // One Inferno of 50 % on 100 mana, then a shielded 200: the same as that blow on 50 mana with no drain.
    {
        const auto drained = run(100 << 8, true, { { 200, 50 } });
        const auto plain = run(50 << 8, true, { { 200, 0 } });
        assert(drained == plain);
        assert(drained.second == 0 && drained.first == (200 - 50) << 8);
    }
    // Two in one frame: 100 -> 50 by the first drain, its 50 charged -> 0; the second finds none and deals nothing.
    {
        const auto [lost, mana] = run(100 << 8, true, { { 50, 50 }, { 50, 50 } });
        assert(lost == 0 && mana == 0);
    }
    // Two in one frame, the second finding some: 100 -> 50, 30 charged -> 20; 20 -> 10, 10 of its 30 charged, 20 through.
    {
        const auto [lost, mana] = run(100 << 8, true, { { 30, 50 }, { 30, 50 } });
        assert(lost == 20 << 8 && mana == 0);
    }
    // No shield: the drains as the flight took them (50, then 25), the blows whole.
    {
        const auto [lost, mana] = run(100 << 8, false, { { 30, 50 }, { 30, 50 } });
        assert(lost == 60 << 8 && mana == 25 << 8);
    }
    std::puts("OK: hit 31 heals a revived shooter; hit 55's drains come off record by record before Energy Shield (FUN_005abd70, FUN_005acb60)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_inferno_leech_fight: %s\n", error.what());
    return 1;
}
