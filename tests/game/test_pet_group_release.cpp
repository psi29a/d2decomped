// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Differential check of Fight::summon_one's PetType group release and cap
// trimming against frozen Game.exe 1.14d FUN_00575d90 / FUN_00575720 oracle
// cases (tools/emu/pet_group_release.py --inc). Runs without MPQs.

#include <ai/units.hpp>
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
#include <unordered_map>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Step {
    int row;
    int max_pets;
};

struct ExpectedPet {
    int row;
    int birth_step;
};

struct OracleCase {
    const char* name;
    std::vector<int> groups;
    std::vector<Step> steps;
    std::vector<ExpectedPet> expected;
};

auto row_name(int row) -> std::string {
    return row == 0 ? std::string("none") : "row_" + std::to_string(row);
}

auto run_case(const OracleCase& test_case) -> void {
    d2d::test::TestData fixture;
    auto& summon_mon = fixture.monster(0, "summon_mon");
    for (auto& per_diff : summon_mon.diff) { per_diff.min_hp = 50; per_diff.max_hp = 50; }
    summon_mon.no_ratio = true;
    for (int level = 0; level <= 10; ++level) fixture.mon_level(level, 100, 1, 1, 1);

    auto& data = fixture.data;
    data.mon_equip_first.assign(1, -1);
    data.pet_types.clear();
    std::vector<int> skill_ids;
    for (std::size_t idx = 0; idx < test_case.groups.size(); ++idx) {
        GameData::PetType pet_type;
        pet_type.type = row_name(int(idx));
        pet_type.group = test_case.groups[idx];
        data.pet_types.push_back(std::move(pet_type));

        auto& skill = fixture.skill(int(idx) + 1, "summon_" + std::to_string(idx));
        skill.srvdofunc = d2d::rules::ServerDoFunction::kDruidSummon;
        skill.summon = "summon_mon";
        skill.pettype = row_name(int(idx));
        skill_ids.push_back(skill.id);
    }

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

    std::unordered_map<int, int> id_to_step;
    std::unordered_map<int, int> id_to_row;
    int untracked_count = 0;

    for (std::size_t step_idx = 0; step_idx < test_case.steps.size(); ++step_idx) {
        const auto& step = test_case.steps[step_idx];
        const auto* base_skill = data.skills.get(skill_ids[std::size_t(step.row)]);
        assert(base_skill != nullptr);
        auto skill = *base_skill;
        skill.petmax.code = { { d2d::rules::Calc::Const, step.max_pets } };
        const int pet_id = fight.summon_one(skill, 0, 1, fight.calc_env(), 12, 12, 1000);
        assert(pet_id >= 0);
        id_to_step[pet_id] = int(step_idx) + 1;
        id_to_row[pet_id] = step.row;
        if (step.row == 0) ++untracked_count;
    }

    // Compare tracked pets (row > 0) in creation order against Game.exe's PetType lists,
    // and confirm untracked row-0 ("none") pets were neither capped nor group-released.
    std::vector<ExpectedPet> actual;
    int actual_untracked = 0;
    for (const auto& pet : hero.pets) {
        if (pet.monster.mode == "DT") { assert(pet.unlisted && !pet.monster.alive()); continue; }   // released: off its list and dead
        const int row = id_to_row.at(pet.monster.id);
        if (row == 0) {
            ++actual_untracked;
            continue;
        }
        actual.push_back({ row, id_to_step.at(pet.monster.id) });
    }
    assert(actual_untracked == untracked_count);
    if (actual.size() != test_case.expected.size()) {
        std::fprintf(stderr, "FAIL %s: expected %zu tracked pets, got %zu\n",
                     test_case.name, test_case.expected.size(), actual.size());
        assert(actual.size() == test_case.expected.size());
    }
    for (std::size_t idx = 0; idx < actual.size(); ++idx) {
        if (actual[idx].row != test_case.expected[idx].row
            || actual[idx].birth_step != test_case.expected[idx].birth_step) {
            std::fprintf(stderr, "FAIL %s[%zu]: expected {row=%d, step=%d}, got {row=%d, step=%d}\n",
                         test_case.name, idx,
                         test_case.expected[idx].row, test_case.expected[idx].birth_step,
                         actual[idx].row, actual[idx].birth_step);
            assert(false);
        }
    }
}

auto check_unlisted_reanimate_preserved() -> void {
    d2d::test::TestData fixture;
    auto& summon_mon = fixture.monster(0, "summon_mon");
    for (auto& per_diff : summon_mon.diff) { per_diff.min_hp = 50; per_diff.max_hp = 50; }
    summon_mon.no_ratio = true;
    for (int level = 0; level <= 10; ++level) fixture.mon_level(level, 100, 1, 1, 1);

    auto& data = fixture.data;
    data.mon_equip_first.assign(1, -1);
    data.pet_types = {
        { .type = "none", .group = 0 },
        { .type = "spiritwolf", .group = 1 },
        { .type = "grizzly", .group = 1 },
    };
    fixture.skill(1, "Summon Spirit Wolf");
    fixture.skill(2, "Summon Grizzly");
    auto& wolf_skill = data.skills.rows[1];
    wolf_skill.srvdofunc = d2d::rules::ServerDoFunction::kDruidSummon;
    wolf_skill.summon = "summon_mon";
    wolf_skill.pettype = "spiritwolf";
    wolf_skill.petmax.code = { { d2d::rules::Calc::Const, 2 } };

    auto& bear_skill = data.skills.rows[2];
    bear_skill.srvdofunc = d2d::rules::ServerDoFunction::kDruidSummon;
    bear_skill.summon = "summon_mon";
    bear_skill.pettype = "grizzly";
    bear_skill.petmax.code = { { d2d::rules::Calc::Const, 1 } };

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

    // An unlisted reanimate pet must never be evicted by group release or same-type cap.
    Fight::Pet reanimated;
    reanimated.monster.id = 777;
    reanimated.skill = wolf_skill.id;
    reanimated.unlisted = true;
    hero.pets.push_back(std::move(reanimated));

    const int wolf_one = fight.summon_one(wolf_skill, 0, 1, fight.calc_env(), 12, 12, 1000);
    const int wolf_two = fight.summon_one(wolf_skill, 0, 1, fight.calc_env(), 12, 12, 1000);
    assert(wolf_one >= 0 && wolf_two >= 0 && hero.pets.size() == 3);
    assert(hero.pets[0].monster.id == 777 && hero.pets[1].monster.id == wolf_one && hero.pets[2].monster.id == wolf_two);

    // Exceeding wolf cap (2) must evict the oldest listed wolf, leaving unlisted pet 777 intact.
    const int wolf_three = fight.summon_one(wolf_skill, 0, 1, fight.calc_env(), 12, 12, 1000);
    const auto bury = [&] { return std::erase_if(hero.pets, [](const Fight::Pet& pet) { return pet.monster.mode == "DT"; }); };
    const auto capped = bury();
    assert(wolf_three >= 0 && capped == 1 && hero.pets.size() == 3);
    assert(hero.pets[0].monster.id == 777 && hero.pets[0].unlisted);
    assert(hero.pets[1].monster.id == wolf_two && hero.pets[2].monster.id == wolf_three);

    // Group release (grizzly, group 1) must evict both listed wolves while preserving unlisted pet 777.
    const int bear_id = fight.summon_one(bear_skill, 0, 1, fight.calc_env(), 12, 12, 1000);
    const auto released = bury();
    assert(bear_id >= 0 && released == 2 && hero.pets.size() == 2);
    assert(hero.pets[0].monster.id == 777 && hero.pets[0].unlisted);
    assert(hero.pets[1].monster.id == bear_id);
}

}  // namespace

int main() try {
    const std::vector<OracleCase> cases = {
#include "../pet_group_release_cases.inc"
    };
    for (const auto& test_case : cases) run_case(test_case);
    check_unlisted_reanimate_preserved();
    std::printf("OK: %zu frozen Game.exe FUN_00575d90/FUN_00575720 cases + unlisted pet guard\n", cases.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
