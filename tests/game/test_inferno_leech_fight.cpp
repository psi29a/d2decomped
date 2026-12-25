// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hits 31 and 55 of a monster's missile against the REAL Fight, on synthetic rows (no game data):
// - hit 31 (firehead, FUN_005abd70) heals the shooter FUN_00552fd0 finds: a wild Vampire, or a revived one
//   (a player's pet), up to its max; a dead one whose unit stays takes it too (no mode test in FUN_005abd70 or
//   FUN_00552f60's hash walk) and stays a corpse: Monster::alive() reads the mode (Fight::leech_shooter).
// - hit 55 (baal inferno, FUN_005acb60) writes the mana before FUN_005adf10 rolls its record (FUN_005a89a0), and
//   FUN_0057c6c0 runs a record whole before the next: under Energy Shield each record's drain comes off the mana the
//   earlier records' charges left, then its own charge (Fight::absorb, through Fight::hurt_side). A record that finds
//   no mana makes no record (it returns 1): Fight::drop_dry_infernos takes it back out, its hit, hit class and
//   shot_by entry with it, before anything reads the frame. With no shield the frame's drain comes off as taken.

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
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <iterator>
#include <string_view>
#include <utility>

using namespace d2d::game;
namespace rules = d2d::rules;

// Hits 31 and 55 against the real Fight (FUN_005abd70, FUN_005acb60); see the header.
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

    // Hit 31: a revived Vampire (a pet) at 40 of 100 life takes 30, then is capped at its max; a dead one takes the life too and stays dead.
    {
        auto& pet = hero.pets.emplace_back();
        pet.monster.id = 90001;
        pet.monster.stats.hit_points = 100;
        pet.monster.hit_points = 40;
        fight.leech_shooter(90001, 30 * 256);
        assert(hero.pets.back().monster.hit_points == 70);
        fight.leech_shooter(90001, 500 * 256);
        assert(hero.pets.back().monster.hit_points == 100);
        // A corpse (DD) and a dying one (DT): stat 6 goes up (FUN_005abd70 has no mode test); neither is alive again.
        for (const std::string_view dead_mode : { "DD", "DT" }) {
            auto& monster = hero.pets.back().monster;
            monster.hit_points = 0;
            monster.life_frac = 0;
            monster.mode = dead_mode;
            fight.leech_shooter(90001, 30 * 256);
            assert(monster.hit_points == 30 && !monster.alive() && !monster.targetable() && monster.usable_corpse() == (dead_mode == "DD"));
        }
        // A wild one, found by its id in the monsters (FUN_00552f60's walk): the same.
        auto& wild = fight.monsters.emplace_back();
        wild.id = 90002;
        wild.stats.hit_points = 100;
        wild.hit_points = 0;
        wild.mode = "DD";
        fight.leech_shooter(90002, 30 * 256);
        assert(fight.monsters.back().hit_points == 30 && !fight.monsters.back().alive());
        fight.monsters.pop_back();
        // One gone from the world is not found.
        hero.pets.back().monster.gone = true;
        hero.pets.back().monster.hit_points = 5;
        fight.leech_shooter(90001, 30 * 256);
        assert(hero.pets.back().monster.hit_points == 5);
        hero.pets.pop_back();
    }

    // Hit 55: one frame's physical blows of `points` each on the player, the Infernos' sHitPar1 on them (0: a plain blow),
    // the drain the flight took by the frame's running mana; the life lost and the mana left, in 256ths.
    constexpr std::int64_t kLife = std::int64_t{ 2000 } << 8;   // enough that no blow kills
    // Each blow's striker is 500 + its place, with a hit class of 10 + its place and a shot_by entry, as the flight leaves them.
    struct Frame { std::int64_t lost = 0, mana = 0; std::size_t records = 0; int hits = 0, damage = 0, hit_class = 0, striker = -1; std::size_t shot_by = 0;
                   std::size_t flames = 0; };
    GameData::MissileInfo flame_row;
    flame_row.hit_func = 55;
    auto run = [&](std::int64_t mana, bool shield, std::initializer_list<std::pair<int, int>> blows) {
        fight.missiles.clear();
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
            const int place = int(foe.blows.size());
            foe.take(rules::monster_blow(foe.fighter, 1, rules::Motion::running, attacker, false, rng, false, true, true), 500 + place);
            foe.struck_by(10 + place);
            foe.shot_by.push_back(500 + place);
            if (pct == 0) continue;
            foe.blows.back().inferno_pct = pct;
            foe.blows.back().inferno_born = std::uint32_t(1000 + place);
            auto& flame = fight.missiles.emplace_back();                 // its missile, by owner and birth
            flame.info = &flame_row; flame.owner = 500 + place; flame.born = std::uint32_t(1000 + place);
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
        // As Fight::world: the dry Infernos out right after the missiles, before the hooks and hurt_side read the frame.
        fight.drop_dry_infernos(foe, kNow);
        Frame frame{ 0, 0, foe.blows.size(), foe.hits, foe.damage, foe.hit_class, foe.striker_id, foe.shot_by.size(), fight.missiles.size() };
        assert(hero.character.stats.values[d2d::d2s::kMana] == mana && !fight.dry_absorb);   // the dry absorb put the mana back
        assert(std::ssize(hero.self_states) == (shield ? 1 : 0));
        fight.hurt_side(side, kNow);
        frame.lost = kLife - hero.character.stats.values[d2d::d2s::kLife];
        frame.mana = hero.character.stats.values[d2d::d2s::kMana];
        return frame;
    };
    // One Inferno of 50 % on 100 mana, then a shielded 200: the same as that blow on 50 mana with no drain.
    {
        const auto drained = run(100 << 8, true, { { 200, 50 } });
        const auto plain = run(50 << 8, true, { { 200, 0 } });
        assert(drained.lost == plain.lost && drained.mana == plain.mana);
        assert(drained.mana == 0 && drained.lost == (200 - 50) << 8);
        assert(drained.records == 1 && drained.hits == 1);
    }
    // Two in one frame: 100 -> 50 by the first drain, its 50 charged -> 0; the second finds none: it makes no record,
    // so its hit, damage, hit class, striker and shot_by entry are gone before anything reads them.
    {
        const auto frame = run(100 << 8, true, { { 50, 50 }, { 50, 50 } });
        assert(frame.lost == 0 && frame.mana == 0);
        assert(frame.records == 1 && frame.hits == 1 && frame.damage == 50);
        assert(frame.hit_class == 10 && frame.striker == 500 && frame.shot_by == 1);
        assert(frame.flames == 1);                         // the dry one ends there (FUN_005adf10 0x5ae193: returns 2)
    }
    // Two in one frame, the second finding some: 100 -> 50, 30 charged -> 20; 20 -> 10, 10 of its 30 charged, 20 through.
    {
        const auto frame = run(100 << 8, true, { { 30, 50 }, { 30, 50 } });
        assert(frame.lost == 20 << 8 && frame.mana == 0);
        assert(frame.records == 2 && frame.hits == 2 && frame.hit_class == 11 && frame.flames == 2);
    }
    // No shield: the drains as the flight took them (50, then 25), the blows whole.
    {
        const auto frame = run(100 << 8, false, { { 30, 50 }, { 30, 50 } });
        assert(frame.lost == 60 << 8 && frame.mana == 25 << 8 && frame.records == 2);
    }
    std::puts("OK: hit 31 heals a revived shooter; hit 55's drains come off record by record before Energy Shield, a dry one makes no record (FUN_005abd70, FUN_005acb60)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_inferno_leech_fight: %s\n", error.what());
    return 1;
}
