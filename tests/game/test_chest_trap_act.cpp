// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Chest traps by the level they're on: trap 8's undead family and its veto take
// the level's act (FUN_005474c0, FUN_00582250).

#include <character.hpp>
#include <character_store.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// Whether the cells around (x, y) are all open, so a monster has a spot there.
bool open_around(const Level& level, float x, float y) {
    for (float dy = -1.f; dy <= 1.f; dy += 0.2f)
        for (float dx = -1.f; dx <= 1.f; dx += 0.2f)
            if (level.blocked(x + dx, y + dy, 0x3f11)) return false;
    return true;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) {
        std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str());
        return D2D_TEST_SKIPPED;
    }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) {
        std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n");
        return D2D_TEST_SKIPPED;
    }
    Level& waste = const_cast<Level&>(*data->level(d2d::rules::level_ids::kRockyWaste));
    d2d::rules::Rng made_rng{ 7 };
    auto made_character = new_character(*data, 2, "Headless", false, true, made_rng);
    Character character;
    character.character_class = 2;
    character.name = "Headless";
    character.header = made_character.header;
    character.stats = made_character.stats;
    character.items = made_character.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    float inside_x = -1, inside_y = -1;
    for (float y = 4.1f; y < float(waste.ds1.height()) - 4.f && inside_x < 0; y += 1.f)
        for (float x = 4.1f; x < float(waste.ds1.width()) - 8.f && inside_x < 0; x += 1.f)
            if (room_of(waste, x, y) >= 0 && open_around(waste, x, y)) { inside_x = x; inside_y = y; }
    assert(inside_x > 0);
    world.level = &waste;
    world.fight.enter(&waste);
    world.actor->player.x = inside_x;
    world.actor->player.y = inside_y;
    const std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);

    // Act 2's family is the mummies (96..100): a region of them alone arms trap 8, and they rise.
    for (auto& region : waste.region) region = { 98 };
    world.arm_trap(8, inside_x, inside_y, 8, now);
    assert(world.traps.size() == 1);                      // the old port vetoed it, reading act 1's family
    const auto monsters_before = world.fight.monsters.size();
    world.spring_trap(8, inside_x, inside_y, 8, now);
    assert(world.fight.monsters.size() > monsters_before);
    std::puts("OK: trap 8 in act 2 raises that act's family");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_chest_trap_act: %s\n", error.what());
    return 1;
}
