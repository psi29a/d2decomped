// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A misc.txt pSpell 6 potion (FUN_005bef90): cstate1 / cstate2 end, then
// FUN_005beda0 puts `state` on for `len` frames with stat1..3 at calc1..3,
// each calc compiled as FUN_00631530 does (min, max, rand, stat; any other
// name 0) and run on the drinker (FUN_00627c20). A potion whose state is
// also its cstate starts over on a second drink. A cstate ends the state
// whichever of the drinker's lists holds it (a curse, the chill), and the
// merc drinks one the same way, its calcs on its own stats. Made-up rows
// (test_data.hpp); no game data.

#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    using namespace d2d::d2s;
    d2d::test::TestData test;
    for (const auto& name : { "poison", "regenpotion", "staminapot", "cold", "hexed" }) test.state(name);
    for (int row = 0; auto& [name, info] : test.data.states) info.row = row++;

    // The compiler's item names: maxhp (7), velocitypercent (67) and a stat no unit has.
    d2d::rules::CalcNames names;
    names.stats = { { "maxhp", kMaxLife }, { "velocitypercent", kVelocityPercent }, { "nightmare_no_regen", 400 } };
    names.items = true;
    const auto compile = [&](const char* text) { return d2d::rules::compile_calc(text, names); };
    // The unit's whole max life 1000, its own list's 600 (FUN_006253b0 reads +0x24), its attack rating 77 (FUN_00622560).
    d2d::rules::CalcEnv no_unit{ nullptr, nullptr, [](int id) { return id == kMaxLife ? 1000 << 8 : id == kToHit ? 5 : 0; }, 1, nullptr };
    no_unit.base_stat = [](int id) { return id == kMaxLife ? 600 << 8 : 0; };
    no_unit.attack_rating = [] { return 77; };
    names.stats.emplace("tohit", kToHit);
    const auto run = [&](const char* text) { return d2d::rules::eval_item_calc(test.data.skills, compile(text), no_unit); };
    assert(run("750") == 750);
    assert(run("min(3,4)+max(3,4)") == 7);
    assert(run("rand(5,5)") == 5);                                             // lo when hi isn't above it
    assert(run("ulvl*10") == 0);                                              // no operands: a name is 0
    assert(run("stat('maxhp'.accr)/250") == (600 << 8) / 250);               // .accr: the own list
    assert(run("stat('maxhp'.mod)") == 1000 << 8 && run("stat('maxhp'.other)") == 1000 << 8 && run("stat('maxhp'.base)") == 1000 << 8);
    assert(run("((stat('maxhp'.accr)/250)*(1-stat('nightmare_no_regen'.accr))") == (600 << 8) / 250);
    assert(run("stat('tohit'.accr)") == 77 && run("stat('tohit'.mod)") == 77);   // stat 0x13: the rating, whatever the suffix
    // A skill's calc spells it .base (FUN_00611760's names: base 1, mod 2): its .accr is the whole.
    d2d::rules::CalcNames skill_names;
    skill_names.stats = names.stats;
    const int probe = test.skill(91, "Probe").id;   // an id: a later row may move the rows
    const auto run_skill = [&](const char* text) { return d2d::rules::eval_calc(test.data.skills, d2d::rules::compile_calc(text, skill_names), no_unit, probe, 1); };
    assert(run_skill("stat('maxhp'.base)") == 600 << 8 && run_skill("stat('maxhp'.accr)") == 1000 << 8 && run_skill("stat('maxhp'.mod)") == 1000 << 8);
    assert(run_skill("stat('tohit'.base)") == 77);
    std::printf("OK: an item calc: min, max, rand, stat; any other name 0; stat's own list and the rating\n");

    // A healing potion as a state: poison and its own state end, then
    // hpregen (74) of max life / 250 a frame and -15 velocity for 250 frames.
    test.data.rules.potions.emplace("rvx", d2d::rules::Tables::Potion{ 0, 0, 250 });
    auto& spell = test.data.state_spells["rvx"];
    spell.ends = { "poison", "regenpotion" };
    spell.state = "regenpotion";
    spell.length = compile("250");
    spell.stats.emplace_back(kHitPointRegeneration, compile("((stat('maxhp'.accr)/250)*(1-stat('nightmare_no_regen'.accr))"));
    spell.stats.emplace_back(kVelocityPercent, compile("-15"));

    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    World world(&test.data, -1, -1);
    world.level = &open;
    world.fight.enter(&open);
    world.fight.skill_level = [](int) { return 1; };
    world.fight.skill_base = world.fight.skill_level;
    auto& hero = *world.actor;
    hero.character.stats.values[kMaxLife] = 500 << 8;
    hero.character.stats.values[kLife] = 100 << 8;
    hero.regen.push_back({ -1.0, 0, 100000, true });

    constexpr std::uint32_t kNow = 1000;
    world.fight.potion("rvx", kNow);
    assert(std::ranges::none_of(hero.regen, [](const Fight::Hero::Regen& regen) { return regen.poison; }));
    assert(hero.potion_states.size() == 1 && hero.potion_states[0].state == "regenpotion");
    assert(hero.potion_states[0].until == kNow + 250 * 40);
    const std::vector<std::pair<int, int>> want{ { kHitPointRegeneration, (500 << 8) / 250 }, { kVelocityPercent, -15 } };
    assert(hero.potion_states[0].stats == want);
    world.fight.update_fighters(kNow);
    assert(hero.player_combat.life_regen == (500 << 8) / 250);               // 2 life a frame: all of it in 250
    std::printf("OK: its state's hpregen heals max life over len\n");

    // A second drink 100 frames on: its own state ended first, so 250 from now, not 400.
    world.fight.potion("rvx", kNow + 100 * 40);
    assert(hero.potion_states.size() == 1 && hero.potion_states[0].until == kNow + 100 * 40 + 250 * 40);

    // A len under 1, or a state States.txt hasn't: the cstates end, nothing goes on.
    spell.length = compile("0");
    world.fight.potion("rvx", kNow + 200 * 40);
    assert(hero.potion_states.empty());
    spell.length = compile("250");
    spell.state = "nosuchstate";
    world.fight.potion("rvx", kNow + 300 * 40);
    assert(hero.potion_states.empty());
    std::printf("OK: a second drink starts over; no length or no state, nothing on\n");

    // A calc that reads the stat its own state sets: the ended state's share
    // is off (game.exe frees its list first), so a second drink gives 5, not 10.
    spell.state = "regenpotion";
    spell.stats = { { kVelocityPercent, compile("stat('velocitypercent'.mod)+5") } };
    const std::vector<std::pair<int, int>> five{ { kVelocityPercent, 5 } };
    world.fight.update_fighters(kNow + 399 * 40);                             // this frame's sums: no state on
    world.fight.potion("rvx", kNow + 400 * 40);
    assert(hero.potion_states.size() == 1 && hero.potion_states[0].stats == five);
    world.fight.update_fighters(kNow + 400 * 40);
    assert(hero.psum[kVelocityPercent] == 5);                                // the state's share, in this frame's sums
    world.fight.potion("rvx", kNow + 401 * 40);
    assert(hero.potion_states.size() == 1 && hero.potion_states[0].stats == five);
    std::printf("OK: the calcs read the drinker without the states it ends\n");

    // The own list's max life (.accr here, a skill's .base) is without the gear's share and Battle
    // Orders' (Fight::own_stat), the whole one with them.
    hero.potion_states.clear();
    hero.character.stats.values[kMaxLife] = 600 << 8;
    hero.item_max[0] = 100 << 8;
    assert(world.fight.calc_env().base_stat(kMaxLife) == 500 << 8);
    spell.ends = {};
    spell.stats = { { kHitPointRegeneration, compile("stat('maxhp'.accr)/250") }, { kVelocityPercent, compile("stat('maxhp'.mod)/256") } };
    world.fight.potion("rvx", kNow + 450 * 40);
    const std::vector<std::pair<int, int>> own_life{ { kHitPointRegeneration, (500 << 8) / 250 }, { kVelocityPercent, 600 } };
    assert(hero.potion_states.size() == 1 && hero.potion_states[0].stats == own_life);
    hero.potion_states.clear();
    hero.item_max[0] = 0;
    hero.character.stats.values[kMaxLife] = 500 << 8;
    std::printf("OK: .accr reads max life without the gear's share\n");

    // A pSpell 6 staminapot: the stamina bar blue while it lasts.
    test.data.rules.potions.emplace("svx", d2d::rules::Tables::Potion{ 0, 0, 100 });
    auto& stamina = test.data.state_spells["svx"];
    stamina.state = "staminapot";
    stamina.length = compile("100");
    world.fight.potion("svx", kNow + 500 * 40);
    world.now = kNow + 550 * 40;
    assert(world.view().stamina_blue);
    world.now = kNow + 700 * 40;
    assert(!world.view().stamina_blue);
    std::printf("OK: a pSpell 6 staminapot turns the stamina bar blue\n");

    // A cstate on any of the player's lists: a monster's curse (its skill's auratarget) and the chill
    // (state cold, FUN_0057af80) end; the state's stats see the curse gone.
    auto& hex = test.skill(90, "Hex");
    hex.auratarget = "hexed";
    hex.aurastat = { kVelocityPercent, -1, -1, -1, -1, -1 };
    hex.aura_calc[0] = compile("-30");
    auto& cure = test.data.state_spells["cvx"];
    test.data.rules.potions.emplace("cvx", d2d::rules::Tables::Potion{ 0, 0, 100 });
    cure.ends = { "hexed", "cold" };
    cure.state = "regenpotion";
    cure.length = compile("100");
    cure.stats = { { kVelocityPercent, compile("stat('velocitypercent'.mod)+5") } };
    hero.potion_states.clear();
    hero.curses[0] = { 90, 1, kNow + 1000 * 40 };
    hero.chilled = kNow + 1000 * 40;
    world.fight.potion("cvx", kNow + 800 * 40);
    assert(hero.curses[0].skill < 0 && hero.chilled == 0);
    assert(hero.potion_states.size() == 1 && hero.potion_states[0].stats == five);
    std::printf("OK: a cstate ends a curse and the chill, whichever list holds it\n");

    // The merc's: its curse ends, its poison stays (not a cstate), the state's calc reads its strength.
    auto& merc_cure = test.data.state_spells["mvx"];
    test.data.rules.potions.emplace("mvx", d2d::rules::Tables::Potion{ 0, 0, 100 });
    merc_cure.ends = { "hexed", "" };
    merc_cure.state = "regenpotion";
    merc_cure.length = compile("100");
    names.stats.emplace("strength", kStr);
    merc_cure.stats = { { kVelocityPercent, compile("stat('strength'.accr)") }, { kHitPointRegeneration, compile("stat('maxhp'.accr)/250") } };
    hero.merc.emplace();
    hero.merc->hit_points = 100;
    hero.merc_st.level = 10;
    hero.merc_st.str = 40;
    hero.merc_st.life = 400;
    hero.curses[1] = { 90, 1, kNow + 1000 * 40 };
    hero.merc_poison_until = kNow + 1000 * 40;
    world.fight.merc_drinks("mvx", kNow + 900 * 40);
    assert(hero.curses[1].skill < 0 && hero.merc_poison_until == kNow + 1000 * 40);
    const std::vector<std::pair<int, int>> strength{ { kVelocityPercent, 40 }, { kHitPointRegeneration, (400 << 8) / 250 } };
    assert(hero.merc_potion_states.size() == 1 && hero.merc_potion_states[0].state == "regenpotion" && hero.merc_potion_states[0].stats == strength);
    assert(hero.merc_potion_states[0].until == kNow + 1000 * 40);
    std::printf("OK: the merc's pSpell 6 drink: its curse ends, the calcs read its strength and life\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_state_potion: %s\n", error.what());
    return 1;
}
