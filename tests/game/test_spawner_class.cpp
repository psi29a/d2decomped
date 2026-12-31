// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// In play: an evil hut's first think with a target picks its class from the level's region on its unit seed
// (FUN_005e6020 from FUN_005e61b0), once. Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

namespace filesystem = std::filesystem;
using namespace d2d::game;

// An evil hut's class after its first think with a target.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const filesystem::path data_dir = mpq_dir ? filesystem::path(mpq_dir) : filesystem::path(home ? home : "") / "Workspace/private/diablo2";
    if (!filesystem::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? filesystem::path(patch) : filesystem::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    constexpr int kFrigidHighlands = 111;
    Level open = *data->level(kFrigidHighlands);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    fight.monsters.clear();

    const int row = data->monsters.row("evilhut");
    d2d::rules::Rng seeds{ 3 };
    auto hut = make_monster(*data, row, world.actor->player.x + 6, world.actor->player.y, seeds, 0, true);
    hut.fx_mode = hut.mode;
    fight.add_monster(std::move(hut));
    assert(fight.monsters.size() == 1 && fight.monsters[0].ai_state3 == 0);
    const auto& spawning = fight.spawning;
    assert(std::size_t(open.id) < spawning.regions.size());
    auto region = spawning.regions[std::size_t(open.id)];
    assert(region.spawns > 0);
    auto expected_seed = fight.monsters[0].seed;
    const int expected = d2d::rules::spawner_class(data->monsters, region, expected_seed);

    for (int frame = 0; frame < 100 && fight.monsters[0].ai_state3 == 0; ++frame) {
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
    }
    assert(fight.monsters[0].ai_state3 == expected + 2);                 // picked on the hut's own seed
    std::puts("OK: a generic spawner's class");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_spawner_class: %s\n", error.what());
    return 1;
}
