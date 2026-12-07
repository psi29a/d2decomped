// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A think's "gone" (FUN_005ddfc0(game, unit, 0, 0, 0)) is mode 0, DT, with no
// killer: an InvisoSpawner (FUN_005e0160) with none left to make, the player
// within its aip2, dies where it stands. It stays in the game in DT, not
// vanished, and gives no experience, no drop and no quest death. Needs the
// game data; SKIPs without it.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, 2, "Gravedigger", false, true, rng);
    character.name = "Gravedigger";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    auto& fight = world->fight;
    fight.monsters.clear();
    auto* actor = world->actor;
    auto& spawner = fight.monsters.emplace_back();
    spawner.type = data.monsters.row("invisospawner");
    spawner.id = 901;
    spawner.stats.hit_points = spawner.hit_points = 1000;
    spawner.stats.exp = 1000;
    spawner.mode = "NU";
    spawner.aware = true;
    spawner.unit.x = actor->player.x + 0.6f;                 // 3 subtiles off: within its aip2 (5)
    spawner.unit.y = actor->player.y;
    spawner.ai_state = 1;                                    // its timer set: the count (state2) is not refilled
    spawner.ai_state2 = 0;                                   // none left
    const auto exp = actor->character.stats.values[d2d::d2s::kExp];
    const auto ground = fight.loot.ground.size();
    std::uint32_t now = 200000;
    for (int frame = 0; frame < 200 && spawner.alive(); ++frame, now += 40) {
        world->tick({}, now, now - 40);
        assert(fight.kills.empty());
    }
    std::printf("mode %.*s, life %d, gone %d\n", int(spawner.mode.size()), spawner.mode.data(), int(spawner.hit_points), int(spawner.gone));
    assert(!spawner.alive() && spawner.mode == "DT" && !spawner.gone);
    assert(actor->character.stats.values[d2d::d2s::kExp] == exp);
    assert(fight.loot.ground.size() == ground);
    std::puts("OK: an InvisoSpawner with none left dies in DT, no credit");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
