// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A melee mercenary's run at its foe ends when it is in reach by the attack think's own tests: FUN_005e5050 runs
// it at the foe (FUN_005ded00) while merc_gap is over 2 or FUN_00622c40 says it isn't in melee. A foe 5 x 3
// subtiles off is within 1.1 cells and not in melee: the run must go on until the mercenary swings (issue #1424,
// it stood there, setting off and stopping each frame). The REAL Fight::world and World::spawn_merc on the Blood
// Moor with its collision cleared. Needs the game data; SKIPs without it.
#include <ai.hpp>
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
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <tuple>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

// A foe near in cells but out of melee (FUN_00622c40): the mercenary runs on and swings (FUN_005e5050).
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kNecromancer, "Hirer", false, true, rng);
    character.name = "Hirer";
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
    auto* actor = world->actor;
    const auto hireling = std::ranges::find(data.mercs, "act2hire", [](const auto& row) { return row.second.npc.id; });
    assert(hireling != data.mercs.end());
    actor->character.header.merc_type = std::uint16_t(hireling->first);
    actor->character.header.merc_seed = 7;
    actor->character.header.merc_dead = false;
    world->spawn_merc();
    assert(actor->merc);
    // The centre of a subtile `across`, `down` off the player's.
    const auto spot = [&](int across, int down) {
        return std::pair{ (float(actor->player.x.subtile() + across) + 0.5f) / 5, (float(actor->player.y.subtile() + down) + 0.5f) / 5 };
    };
    std::tie(actor->merc->unit.x, actor->merc->unit.y) = spot(8, 0);
    const auto [foe_x, foe_y] = spot(3, -3);                  // 5 x 3 subtiles from the mercenary
    Monster hostile = make_monster(data, data.monsters.row("fallen1"), foe_x, foe_y, rng, 0);
    hostile.frozen_until = ~0u;
    hostile.hit_points = 1000000;
    world->fight.add_monster(std::move(hostile));
    const Crowd crowd;
    bool swung = false;
    for (std::uint32_t now = 1000 * kTickMs; now < 1200 * kTickMs && !swung; now += kTickMs) {
        world->fight.world(true, now, 0.04f, crowd);
        swung = actor->merc->mode != "NU" && actor->merc->mode != "WL" && actor->merc->mode != "RN";
    }
    if (!swung) {
        std::printf("FAIL: the mercenary never swung; mode %s, %.2f x %.2f cells from its foe\n", std::string(actor->merc->mode).c_str(),
                    double(float(actor->merc->unit.x) - foe_x), double(float(actor->merc->unit.y) - foe_y));
        return 1;
    }
    std::puts("OK: a mercenary runs at its foe until it is in melee (FUN_005e5050, FUN_00622c40)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_chase_reach: %s\n", error.what());
    return 1;
}
