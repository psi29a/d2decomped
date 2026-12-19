// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A merc's Pierce missile (FUN_0059f940, an owner of type 1): charges from
// its gear's skill_pierce + item_pierce, seeded by its stat 0x148. A hit
// spends one while the merc still has either stat (FUN_005adf10,
// FUN_005ada80), and the player's stats do not stand in for the merc's.
// Its freeze, the same: the striker's cold pierce (missile_pierce) takes
// the place of the player's. A merc that joins holds no boss's Conviction list.
// No game data: the row, the skill and the gear are typed in.

#include <ai/units.hpp>
#include <combat.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <loot.hpp>
#include <missiles.hpp>
#include <rules.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    GameData game_data;
    game_data.skills.rows.resize(2);
    game_data.skills.rows[1].id = 1;
    auto& row = game_data.missiles["pierce"];
    row.pierce = true;
    row.collide_kill = true;
    game_data.monsters.types.resize(1);

    const Level* level = nullptr;
    d2d::rules::Rng rng{ 1 };
    Cues cues;
    Loot loot{ &game_data, level, rng, cues };
    Fight fight{ &game_data, level, rng, loot, cues };
    Fight::Hero hero;
    fight.act_as(hero);
    d2d::d2s::Item belt;
    belt.location = d2d::d2s::item_location::kEquipped;
    belt.slot = d2d::d2s::body_location::kBelt;
    belt.props.push_back({ .stat = d2d::d2s::kItemPierce, .value = 20 });
    belt.props.push_back({ .stat = d2d::d2s::kSkillPierce, .value = 40 });
    hero.character.merc_items.push_back(std::move(belt));
    hero.merc_pierce_idx = 1;                                           // {1, 666} under 60: 3 draws land
    hero.pierce_idx = 1;
    hero.psum[d2d::d2s::kSkillPierce] = 40;
    hero.psum[d2d::d2s::kItemPierce] = 20;

    const auto& skill = game_data.skills.rows[1];
    fight.casting_merc = false;
    Missile players = fight.launch(row, skill, 1, 0, 0, 1.f, 0.f, row.range, 7000);
    fight.pending.pop_back();
    assert(players.pierce == 3 && !players.by_merc);                    // the player's own stats and stat 0x148

    hero.psum[d2d::d2s::kSkillPierce] = 0;
    hero.psum[d2d::d2s::kItemPierce] = 0;
    fight.casting_merc = true;
    Missile arrow = fight.launch(row, skill, 1, 0, 0, 1.f, 0.f, row.range, 7000);
    fight.pending.pop_back();
    fight.casting_merc = false;
    assert(arrow.by_merc && arrow.pierce == 3 && d2d::rules::pierce_charges(60, 1) == 3);

    Monster monster;
    monster.type = 0;
    monster.hit_points = 100;
    monster.stats.hit_points = 100;
    fight.monsters.push_back(std::move(monster));
    for (int left = 2; left >= 0; --left) assert(!fight.skill_missile_hits(arrow, 0, 7000) && arrow.pierce == left);
    assert(fight.skill_missile_hits(arrow, 0, 7000));

    // A freeze cut by the striker's cold pierce (FUN_0057be00 on the missile's owner): 100 frames on cold
    // resistance 50 is 50, / 2 a 25-frame freeze; the owner's 50 cold pierce takes the resistance to 0: 50 frames.
    {
        game_data.monsters.types[0].diff[0].cold_effect = -50;
        game_data.freeze_divisor[0] = 2;
        hero.psum[d2d::d2s::kPassiveColdPierce] = 0;
        d2d::rules::Target cold_resistant;
        cold_resistant.res[4] = 50;
        d2d::rules::Blow struck{ .hit = true };
        assert(fight.freeze_on(0, cold_resistant, struck, 100).freeze_ticks == 25);         // the player's: none
        assert(fight.freeze_on(0, cold_resistant, struck, 100, 50).freeze_ticks == 50);     // the merc's 50
    }

    // Its plain arrow (no skill): the same charges, spent a hit; the last flies no further.
    row.last_collide = true;
    Missile plain{ &row, 0, 0, 1, 0, 0, 7000, 8000, {} };
    plain.friendly = true; plain.by_merc = true;
    fight.seed_pierce(plain, true);
    assert(plain.pierce == 3);
    for (int left = 2; left >= 0; --left) assert(!fight.plain_missile_hits(plain, 0, 7000) && plain.pierce == left && plain.last_hit == 0);
    assert(std::ranges::contains(*plain.struck, 0));   // the tick passes it by from now on (A, B, A is not charged twice)
    assert(fight.plain_missile_hits(plain, 0, 7000));

    hero.character.merc_items.clear();
    hero.psum[d2d::d2s::kSkillPierce] = 40;
    hero.psum[d2d::d2s::kItemPierce] = 20;
    fight.casting_merc = true;
    Missile bare = fight.launch(row, skill, 1, 0, 0, 1.f, 0.f, row.range, 7000);
    fight.pending.pop_back();
    fight.casting_merc = false;
    assert(bare.pierce == 0);                                           // chance 0: FUN_0059f940 sets nothing
    bare.pierce = 2;
    assert(fight.skill_missile_hits(bare, 0, 7000) && bare.pierce == 2);   // the player's stats don't arm a merc's missile

    // Given to the client (FUN_00571f90): stat 0x148 starts over at its subtile x + y.
    hero.merc = Monster{};
    hero.merc->unit.x = 3.1f;
    hero.merc->unit.y = 4.5f;
    hero.merc_conviction = { .skill = 123, .level = 9, .monster_level = 40, .until = 999999 };   // the dead one's, a boss's list
    fight.merc_joins();
    assert(hero.merc_pierce_idx == 15 + 22 && hero.merc_given == std::vector<int>{ 0 });
    assert(hero.merc_conviction.skill < 0 && hero.merc_conviction.until == 0);                // a new unit holds none
    // Another player coming near is given it too: x + y again; one still near isn't given twice.
    Fight::Hero other;
    other.id = 2;
    other.player.x = 100.f; other.player.y = 100.f;
    fight.heroes = { &hero, &other };
    hero.merc_pierce_idx = 50;
    fight.merc_gives();
    assert(hero.merc_pierce_idx == 50);                                 // far off: not given
    hero.merc->unit.x = 90.5f; hero.merc->unit.y = 95.5f;              // now near the other, far from the owner
    fight.merc_gives();
    assert(hero.merc_pierce_idx == 452 + 477 && std::ranges::contains(hero.merc_given, 2) && !std::ranges::contains(hero.merc_given, 0));
    hero.merc_pierce_idx = 7;
    fight.merc_gives();
    assert(hero.merc_pierce_idx == 7);

    std::puts("OK: a merc's Pierce charges are its gear's and its stat 0x148");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_pierce: %s\n", error.what());
    return 1;
}
