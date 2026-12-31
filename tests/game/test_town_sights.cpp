// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A town's state functions (FUN_004c72f0 tests no town): Shiver Armor's sparkles are thrown in the camp, fly and end, and
// Sanctuary's gleams, whose own function returns there (FUN_004c97c0), aren't made. Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

// A hundred frames in the camp with Shiver Armor and Sanctuary on (FUN_004e3eb0, FUN_004c97c0).
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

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
    std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    auto& fight = world.fight;
    assert(d2d::rules::level_ids::is_town(world.level->id));

    auto& hero = *fight.actor;
    hero.self_states.push_back({ data->skills.by_name.at("Shiver Armor"), 1, now + 1000 * kTickMs, 0 });
    hero.aura = data->skills.by_name.at("Sanctuary");
    const auto* sparkle = &data->missiles.at("sparkle");
    int most = 0, born = 0;
    for (int frame = 0; frame < 100; ++frame) {
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
        int flying = 0;
        for (const auto& missile : fight.missiles) {
            assert(missile.info != &data->missiles.at("sanctuarybolt"));
            if (missile.info == sparkle) { ++flying; born += missile.born == now; }
        }
        most = std::max(most, flying);
        assert(fight.pending.empty());
    }
    // One in ten frames (cltcalc1), each for its row's 30 frames.
    assert(born >= 9 && most >= 2 && most <= 4);
    hero.self_states.clear();
    for (int frame = 0; frame < 40; ++frame) { now += kTickMs; world.tick({}, now, now - kTickMs); }
    for (const auto& missile : fight.missiles) assert(missile.info != sparkle);
    std::printf("test_town_sights: %d sparkles, %d at once\n", born, most);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_town_sights: %s\n", error.what());
    return 1;
}
