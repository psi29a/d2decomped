// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A kick's own damage (Skills.txt Kick: FUN_00647bc0 / FUN_00647d00), against the rows tools/emu/kick_base.py inc
// prints from game.exe; and ApplyMastery (FUN_0064aba0): the owner's mastery on a missile row's own element (Meteor's
// burning ground). Made-up skill and missile rows (test_data.hpp).

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {
struct KickCase {
    int unit_type, strength, dexterity, level, min, max;
};
constexpr KickCase kCases[] = {
#include "../kick_base_cases.inc"
};
}  // namespace

int main() try {
    d2d::rules::SkillTables tables;
    d2d::rules::Skill kick;
    kick.id = 1; kick.kick = true; kick.mindam = 90; kick.maxdam = 95;       // MinDam and MaxDam aren't read
    for (const auto& row : kCases) {
        d2d::rules::CalcEnv env;
        env.stat = [&](int stat) { return stat == d2d::d2s::kStr ? row.strength : stat == d2d::d2s::kDex ? row.dexterity : 0; };
        env.monster_level = row.unit_type == 0 ? 0 : row.level;
        const int low = d2d::rules::skill_phys(tables, kick, env, 5, false), high = d2d::rules::skill_phys(tables, kick, env, 5, true);
        assert(low == row.min && high == row.max);
    }
    std::puts("OK: a kick's base by strength and dexterity, a monster's by level");

    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    GameData::MissileInfo fire;
    fire.etype = 0; fire.emin = 10; fire.emax = 20; fire.hitshift = 8;
    d2d::rules::CalcEnv owner;
    owner.stat = [](int stat) { return stat == d2d::d2s::kPassiveFireMastery ? 50 : 0; };
    const auto plain = world.fight.row_damage(fire, 1, owner, 0);
    fire.apply_mastery = true;
    const auto mastered = world.fight.row_damage(fire, 1, owner, 0), monsters = world.fight.row_damage(fire, 1, {}, 0);
    assert(plain.elo == 10 << 8 && plain.ehi == 20 << 8);
    assert(mastered.elo == 15 << 8 && mastered.ehi == 30 << 8 && monsters.elo == plain.elo);
    std::puts("OK: a row with ApplyMastery takes its owner's");

    // The rest of a kick's blow (FUN_00535d10, tools/emu/kick_lists.py): the wielded weapon's fire for an Assassin and a
    // Barbarian, with one weapon or two; none for a Paladin. The kick itself is the bare one's.
    auto& hero = *world.actor;
    hero.pf_kick.kick_lo = 3; hero.pf_kick.ar_base = 70;
    hero.player_combat.kick_lo = 90; hero.player_combat.elem[0] = { 50, 50 };
    hero.hand_combat[0].elem[0] = { 60, 60 }; hero.hand_combat[1].elem[0] = { 80, 80 };
    const auto fire_of = [&](int cls, bool two_hands) {
        hero.character.character_class = cls;
        hero.two_hands = two_hands;
        const auto fighter = world.fight.kick_fighter();
        assert(fighter.kick_lo == 3 && fighter.ar_base == 70);
        return fighter.elem[0].first;
    };
    assert(fire_of(d2d::d2s::kAssassin, false) == 50 && fire_of(d2d::d2s::kAssassin, true) == 60 && fire_of(d2d::d2s::kBarbarian, false) == 50);
    assert(fire_of(d2d::d2s::kPaladin, false) == 0);
    std::puts("OK: a dual class kicks with its wielded weapon's elements");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_kick_base: %s\n", error.what());
    return 1;
}
