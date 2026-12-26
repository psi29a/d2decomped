// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-sources: tests/runner/driver.cpp tests/runner/setup.cpp tests/runner/world_session.cpp
// test-includes: tests/runner
// The headless runner's setup operations and its seal (needs the game data, skips without): each of the eight operations
// has a case that reads the state back, a bad value is an error that names the operation, and a setup call after the
// first tick is refused, counted, and changes nothing.
#include <character.hpp>
#include <d2s_items.hpp>
#include <install.hpp>
#include <level.hpp>
#include <scenario.hpp>
#include <world_session.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <stdexcept>

namespace fs = std::filesystem;
using namespace d2d::runner;
namespace game = d2d::game;

namespace {

int failures = 0;
void check(bool passed, const char* what) {
    if (!passed) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}

template <class Error, class F> bool throws(F&& call) {
    try { call(); } catch (const Error&) { return true; }
    return false;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const SessionConfig config{ data_dir, patch ? fs::path(patch) : fs::path{} };

    Scenario scenario;
    scenario.seed = 4660;
    WorldSession session(scenario, config);
    auto& world = session.world();
    check(!session.sealed() && session.tick() == 0, "a new session is open at tick 0");
    check(world.level && world.level->id == 2, "the hero starts on level 2 (Blood Moor)");

    session.apply_setup(setup::RngSeed{ 4242 });
    check(world.rng.low == 4242, "rng_seed: the World's rng low word is the seed");

    const std::size_t monsters = world.fight.monsters.size();
    session.apply_setup(setup::Spawn{ "zombie1", 3 });
    check(world.fight.monsters.size() == monsters + 3, "spawn: three more monsters");
    int zombie_row = -1;
    for (std::size_t i = 0; i < session.data().monsters.types.size(); ++i)
        if (session.data().monsters.types[i].id == "zombie1") zombie_row = int(i);
    check(zombie_row >= 0, "MonStats has a zombie1 row");
    check(std::count_if(world.fight.monsters.end() - 3, world.fight.monsters.end(), [&](const auto& monster) { return monster.type == zombie_row; }) == 3, "spawn: the three new ones are zombie1 (the MonStats row)");

    const std::size_t ground = world.loot.ground.size();
    session.apply_setup(setup::Give{ "hax", 4, false });
    check(world.loot.ground.size() == ground + 1 && world.loot.ground.back().item.code == "hax" && !world.loot.ground.back().item.identified, "give: a hand axe, unidentified, on the ground");
    check(world.loot.ground.back().item.quality == 4, "give: the asked quality (4)");
    session.apply_setup(setup::Give{ "hax", 4, true });
    check(world.loot.ground.back().item.identified, "give: identified true applies to a quality that is unidentified by default");

    session.apply_setup(setup::SetStat{ 14, 777 });
    check(world.lead().character.stats.get(d2d::d2s::kGold) == 777, "set_stat: the purse");
    const auto panel_before = world.lead().character.panel;
    session.apply_setup(setup::SetLevel{ 9 });
    check(world.lead().character.stats.get(d2d::d2s::kLevel) == 9, "set_level: the level stat");
    check(world.lead().character.stats.get(d2d::d2s::kExp) == session.data().exp_next[8], "set_level: the experience is the threshold of level 9 (Experience.txt)");
    {   // derived stats refreshed: the panel is the one panel_stats gives for the new level, and it moved
        const auto& hero = world.lead().character;
        const auto fresh = game::panel_stats(session.data(), hero.header, hero.items, hero.stats);
        check(hero.panel.next == fresh.next && hero.panel.next != panel_before.next, "set_level: the panel was refreshed (next-level threshold follows the level)");
    }
    session.apply_setup(setup::SetLevel{ 1 });
    check(world.lead().character.stats.get(d2d::d2s::kExp) == 0, "set_level 1: no experience");
    const auto skill_points_before = world.lead().character.stats.get(d2d::d2s::kSkillPts);
    session.apply_setup(setup::SetPoints{ 11, -1 });
    check(world.lead().character.stats.get(d2d::d2s::kSkillPts) == skill_points_before, "set_points: -1 leaves the skill points as they were");
    check(world.lead().character.stats.get(d2d::d2s::kStatPts) == 11, "set_points: stat points");
    session.apply_setup(setup::SetPoints{ -1, 7 });
    check(world.lead().character.stats.get(d2d::d2s::kStatPts) == 11 && world.lead().character.stats.get(d2d::d2s::kSkillPts) == 7, "set_points: -1 leaves a value as it is");
    session.apply_setup(setup::Quest{ 1, 0x0004 });
    check(world.den.state == 2, "quest 1 with the given bit: the Den quest's live state is 'given' (the debug verb's join)");
    session.apply_setup(setup::Quest{ 1, 0x0001 });
    check(world.quests()[2] == 1 && world.quests()[3] == 0, "quest: the word of quest 1");
    session.apply_setup(setup::Quest{ 1, 0x0101 });
    check(world.quests()[2] == 1 && world.quests()[3] == 1, "quest: both bytes of the 16-bit word (0x0101)");
    session.apply_setup(setup::Goto{ 3 });
    check(world.level && world.level->id == 3, "goto: arrived on level 3");
    session.apply_setup(setup::Goto{ 2, 40, 30 });
    check(world.level && world.level->id == 2 && std::abs(world.lead().player.x - 40.5f) <= 3.f && std::abs(world.lead().player.y - 30.5f) <= 3.f, "goto with a cell: arrived at or next to (40, 30), not the middle");
    session.apply_setup(setup::Goto{ 3 });
    check(world.level && world.level->id == 3, "goto: back on level 3");

    // Bad values are errors that name the operation, not silent.
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Goto{ 1000 }); }), "an unknown level is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Spawn{ "no_such_monster", 1 }); }), "an unknown monster is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Give{ "zzzz", 2, true }); }), "an unknown item code is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::SetStat{ 99, 1 }); }), "an unknown stat is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Quest{ 999, 1 }); }), "an unknown quest word is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Spawn{ "zombie1", 0 }); }), "a spawn count of 0 is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Spawn{ "99999999999999999999", 1 }); }), "a monster row that overflows is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Give{ "hax", 0, true }); }), "item quality 0 is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Give{ "hax", 9, true }); }), "item quality 9 is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::SetLevel{ 0 }); }), "level 0 is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::SetLevel{ 100000 }); }), "a level past the experience table is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Goto{ 2, 40, -1 }); }), "goto with x but no y is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Goto{ 2, -1, 30 }); }), "goto with y but no x is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Goto{ 2, 100000, 30 }); }), "a goto cell past the map's width is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Goto{ 2, 40, 100000 }); }), "a goto cell past the map's height is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::SetPoints{ -2, 1 }); }), "set_points: -2 is refused (only -1 means unchanged)");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::SetPoints{ 1, -5 }); }), "set_points: -5 is refused");
    check(throws<ScenarioError>([&] { session.apply_setup(setup::Quest{ 1, 0x10000 }); }), "quest flags that do not fit 16 bits are refused");
    check(session.refused_setups() == 0, "a bad value is not a seal refusal");

    // The seal: the first tick closes setup, for every operation, also when that first tick throws.
    {
        WorldSession failing(scenario, config);
        failing.world().turn_done = [] { throw std::runtime_error("turn_done"); };
        check(throws<std::runtime_error>([&] { failing.step({}); }), "a first step whose turn_done throws propagates");
        check(failing.sealed() && throws<SealedError>([&] { failing.apply_setup(setup::RngSeed{ 1 }); }), "a first step that threw still seals the session");
    }
    session.step({});
    check(session.sealed() && session.tick() == 1, "the first tick seals the session");
    const SetupOp all[] = { setup::RngSeed{ 1 }, setup::Goto{ 2 }, setup::Spawn{ "zombie1", 1 }, setup::Give{ "hax" }, setup::SetLevel{ 3 },
                            setup::SetStat{ 14, 1 }, setup::SetPoints{ 1, 1 }, setup::Quest{ 1, 1 } };
    const auto before = session.state_hash();
    const std::uint32_t rng_before = world.rng.low;
    int refused = 0;
    for (const auto& operation : all) refused += throws<SealedError>([&] { session.apply_setup(operation); });
    check(refused == 8 && session.refused_setups() == 8, "all eight operations are refused after the first tick and counted");
    const auto after = session.state_hash();
    check(after.fnv == before.fnv && world.rng.low == rng_before, "the refused calls changed nothing (state hash and rng unchanged)");
    check(after.sections.size() == before.sections.size() && std::equal(after.sections.begin(), after.sections.end(), before.sections.begin(), [](const auto& left, const auto& right) { return left.fnv == right.fnv; }), "the refused calls changed no hash section");

    // The scenario's own values: a bad start level or difficulty is an error that names it; difficulty 2 is the active one.
    {
        Scenario bad_level; bad_level.seed = 4660; bad_level.start_level = 99999;
        check(throws<ScenarioError>([&] { WorldSession made(bad_level, config); }), "an unknown start level is refused");
        Scenario bad_difficulty; bad_difficulty.seed = 4660; bad_difficulty.difficulty = 3;
        check(throws<ScenarioError>([&] { WorldSession made(bad_difficulty, config); }), "difficulty 3 is refused");
        Scenario classic; classic.seed = 4660; classic.expansion = false;
        WorldSession classic_session(classic, config);
        check(!classic_session.world().lead().character.expansion && !classic_session.world().lead().character.header.expansion(), "a classic scenario: the character and its header agree");
        Scenario hell; hell.seed = 4660; hell.difficulty = 2;
        WorldSession made(hell, config);
        check(made.world().lead().character.header.active_difficulty() == 2, "difficulty 2: the hero's active difficulty is Hell");
    }

    if (failures) return 1;
    std::printf("runner setup operations and seal: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_runner_setup: %s\n", error.what());
    return 1;
}
