// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A quest monster dies in the tick its player leaves the level by a portal: the kill's hooks read the level it died on, as
// game.exe's run at the death (Duriel's FUN_0059d050 -> FUN_0059cfb0 takes the players in the Lair).

#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0xb97a530c);
    assert(data);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Leaver", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Leaver";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    World world(&*data, -1, -1);
    d2d::rules::quest::set(character.header.quests[0], 14, 2);
    world.enter(character);
    world.tombs.lair_open = true;
    const Level* lair = data->level(d2d::rules::SevenTombsQuest::kLair);
    assert(lair);
    world.arrive(lair, 22, 41, "the Lair");
    std::uint32_t time = kTickMs;
    world.open_portal(time);
    const auto way_out = std::ranges::find(world.portal, lair, &World::Portal::level);
    assert(way_out != world.portal.end());
    time += 5000;
    world.actor->player.x = way_out->x;
    world.actor->player.y = way_out->y;
    world.actor->player.walking = false;
    world.actor->take_portal = int(way_out - world.portal.begin());
    world.fight.kills.push_back({ .type = d2d::rules::SevenTombsQuest::kDuriel, .x = way_out->x, .y = way_out->y, .level = lair->id, .killer = world.actor->id });
    world.tick({}, time, time - kTickMs);
    if (world.level == lair) { std::puts("the portal wasn't taken"); return 1; }
    if (!d2d::rules::quest::bit(world.quests(), d2d::rules::SevenTombsQuest::kQuest, 5)) { std::puts("Duriel's kill was lost"); return 1; }
    std::puts("OK: a kill counts in the tick its player leaves the level");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
