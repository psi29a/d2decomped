// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Do 119 (FUN_005c7390) summons for any skill whose pettype (Skills +0xbe)
// is a PetType row, not only the stock spiritwolf / fenris / grizzly /
// totem: Fight::summon_skill and summon_one on a row the table adds. A
// pettype the table lacks (or none) summons nothing. Runs without MPQs.

#include <cues.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

int main() try {
    d2d::test::TestData fixture;
    auto& summon_mon = fixture.monster(0, "summon_mon");
    for (auto& per_diff : summon_mon.diff) { per_diff.min_hp = 50; per_diff.max_hp = 50; }
    summon_mon.no_ratio = true;
    for (int level = 0; level <= 10; ++level) fixture.mon_level(level, 100, 1, 1, 1);
    auto& data = fixture.data;
    data.mon_equip_first.assign(1, -1);
    data.pet_types = { { .type = "none" }, { .type = "spiritwolf", .group = 1 }, { .type = "addedpet", .group = 1 } };

    const auto druid_summon = [&](int id, const std::string& pettype) {
        fixture.skill(id, "summon_" + std::to_string(id));
        auto& skill = data.skills.rows[std::size_t(id)];
        skill.srvdofunc = d2d::rules::ServerDoFunction::kDruidSummon;
        skill.summon = "summon_mon";
        skill.pettype = pettype;
        skill.petmax.code = { { d2d::rules::Calc::Const, 1 } };
    };
    druid_summon(1, "spiritwolf");
    druid_summon(2, "addedpet");
    druid_summon(3, "nosuchpet");
    druid_summon(4, "");
    const auto& stock = data.skills.rows[1];
    const auto& added = data.skills.rows[2];
    const auto& unlisted = data.skills.rows[3];
    const auto& none = data.skills.rows[4];

    Level arena;
    arena.id = 2;
    arena.ds1 = d2d::ds1::Map(30, 30, 0, 1);
    arena.walk.resize(150 * 150);
    const Level* level = &arena;
    d2d::rules::Rng random{ 7 };
    Cues cues;
    cues.game_data = &data;
    Loot loot{ &data, level, random, cues };
    Fight fight{ &data, level, random, loot, cues };
    Fight::Hero hero;
    fight.act_as(hero);
    hero.character.stats.values[d2d::d2s::kLevel] = 20;
    hero.player.x = hero.player.y = 10;

    assert(fight.summon_skill(stock));
    assert(fight.summon_skill(added));      // a PetType row past the stock four
    assert(!fight.summon_skill(unlisted));  // no such row: FUN_005c7390 returns 0
    assert(!fight.summon_skill(none));

    // The added row's pet is made and capped by its own PetType row (petmax 1).
    const int first = fight.summon_one(added, 0, 1, fight.calc_env(), 12, 12, 1000);
    const int second = fight.summon_one(added, 0, 1, fight.calc_env(), 12, 12, 1000);
    assert(first >= 0 && second >= 0 && hero.pets.size() == 2 && hero.pets.back().monster.id == second);
    assert(hero.pets.front().monster.mode == "DT" && hero.pets.front().unlisted && !hero.pets.back().unlisted);   // off its list and dead (FUN_00574850)
    std::printf("OK: do 119 summons for any PetType row\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
