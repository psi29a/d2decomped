// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player leaving drops out of the Den's participant list (its leave hook
// LAB_005901f0 -> FUN_00545240), so players leaving and rejoining under new
// unit ids never fill the 32-id list (FUN_00545200): the 40th killer still
// counts.

#include <act1/den.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1);

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Stayer", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Stayer";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    World world(&*data, -1, -1);
    world.enter(character);
    world.den.took_part(world.lead().id);
    constexpr int kVisits = 40;   // past the list's 32
    for (int visit = 0; visit < kVisits; ++visit) {
        auto visitor = character;
        visitor.name = "Visitor" + std::to_string(visit);
        const int id = world.join(visitor).id;
        world.den.took_part(id);
        assert(world.den.participants.has(id));
        assert(world.leave(id) == "no character store");
        assert(!world.den.participants.has(id));
    }
    assert(world.den.participants.count == 1 && world.den.participants.has(world.lead().id));
    std::printf("OK: %d players left the Den's list as they left the game\n", kVisits);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_den_leave: %s\n", error.what());
    return 1;
}
