// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A catapult's spotter in the game's own Bloody Foothills (FUN_005ee040): it calls strikes while its catapult
// stands, and dies once that's destroyed (FUN_005edf70). Needs the 1.14d game data.
#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    assert(data->mon_bin.size() > 519);

    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kAmazon, "Spots", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kAmazon;
    character.name = "Spots";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);
    auto& fight = world->fight;
    std::uint32_t now = 1000 * kTickMs;
    const int first_spotter = int(data->mon_bin[516]);
    // Only the spotters act, and what they call down is taken away before it lands.
    const auto run = [&](int frames) {
        for (int frame = 0; frame < frames; ++frame) {
            now += kTickMs;
            for (auto& monster : fight.monsters)
                if (monster.type < first_spotter || monster.type > first_spotter + 3) monster.next_act = 0xffffffffu;
            fight.missiles.clear();
            world->tick({}, now, now - kTickMs);
        }
    };
    const Level* level = data->level(d2d::rules::level_ids::kBloodyFoothills);
    assert(level);
    world->level = level;
    fight.enter(level);
    const auto stand_at = [&](float x, float y) { world->actor->player.x = x; world->actor->player.y = y; world->actor->player.walking = false; };
    // The catapults come up as a player goes by, then the first spotter.
    const auto units = level->units;
    for (const auto& unit : units)
        if (unit.type == d2d::rules::unit_type::kMonster && unit.id >= 497 && unit.id <= 500) {
            stand_at((float(unit.x) + 0.5f) / 5, (float(unit.y) + 0.5f) / 5);
            run(2);
        }
    const auto preset = std::ranges::find_if(units, [](const auto& unit) { return unit.type == d2d::rules::unit_type::kMonster && unit.id >= 516 && unit.id <= 519; });
    assert(preset != units.end());
    stand_at((float(preset->x) + 0.5f) / 5, (float(preset->y) + 0.5f) / 5);
    run(2);
    const auto spotter = std::size_t(std::ranges::find_if(fight.monsters, [&](const Monster& monster) { return monster.type >= first_spotter && monster.type <= first_spotter + 3; }) - fight.monsters.begin());
    assert(spotter < fight.monsters.size());
    const int catapult_type = fight.monsters[spotter].type - 19;
    stand_at(fight.monsters[spotter].unit.x, fight.monsters[spotter].unit.y);
    run(500);
    std::printf("the catapult up: the spotter is in mode %s, its last strike at frame %d\n", std::string(fight.monsters[spotter].mode).c_str(), fight.monsters[spotter].ai_state3);
    assert(fight.monsters[spotter].alive() && fight.monsters[spotter].ai_state3 > 1);
    // Every catapult is destroyed. The spotter asks at 3 % of its thinks.
    // The player goes up to each: one in a freed room is put away, and can't be hit.
    for (std::size_t index = 0; index < fight.monsters.size(); ++index) {
        if (fight.monsters[index].type != catapult_type) continue;
        stand_at(fight.monsters[index].unit.x, fight.monsters[index].unit.y);
        run(2);
        auto& catapult = fight.monsters[index];
        assert(!catapult.away);
        if (hurt(*data, catapult, catapult.hit_points, now)) fight.killed(index, now);
    }
    stand_at(fight.monsters[spotter].unit.x, fight.monsters[spotter].unit.y);
    int frames = 0;
    for (; frames < 6000 && fight.monsters[spotter].mode != "DD"; ++frames) run(1);
    std::printf("the catapult destroyed: the spotter is in mode %s after %d frames\n", std::string(fight.monsters[spotter].mode).c_str(), frames);
    assert(fight.monsters[spotter].mode == "DD");
    const int last_strike = fight.monsters[spotter].ai_state3;
    run(200);
    assert(fight.monsters[spotter].mode == "DD" && fight.monsters[spotter].ai_state3 == last_strike);
    std::printf("test_catapult_spotter: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_catapult_spotter: %s\n", error.what());
    return 1;
}
