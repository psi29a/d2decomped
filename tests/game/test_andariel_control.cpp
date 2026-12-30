// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Andariel's death control (andycontrol0, client do 29, FUN_004d5310) through the loaded rows and the ticks: its columns of
// fire are laid, and andycolumnfirebase's ProgSound is heard at its age 0x13b (FUN_004ce850). Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <cues.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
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
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

// The control run over its Range: flames each frame, the end's sound once (FUN_004d5310, FUN_004ce850).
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
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    world.level = &open;
    world.fight.enter(&open);
    std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    auto& fight = world.fight;
    fight.monsters.clear();
    fight.missiles.clear();

    const auto& control_row = data->missiles.at("andycontrol0");
    const auto& column = data->missiles.at("andycolumnfirebase");
    assert(column.prog_sound > 0);
    auto& control = fight.pending.emplace_back();
    control.info = &control_row;
    control.x = world.actor->player.x + 3;
    control.y = world.actor->player.y;
    control.born = now;
    control.dies = now + std::uint32_t(control_row.range) * kTickMs;
    int flames = 0, heard = 0, heard_at = 0;
    for (int frame = 1; frame <= control_row.range; ++frame) {
        now += kTickMs;
        world.cues.due.clear();
        world.tick({}, now, now - kTickMs);
        for (const auto& missile : fight.missiles) flames += missile.info == column.clt_sub_info;
        for (const auto& cue : world.cues.due)
            if (cue.sound == column.prog_sound) { ++heard; heard_at = frame; }
    }
    std::printf("test_andariel_control: %d flame frames, the end's sound %d times, at frame %d\n", flames, heard, heard_at);
    assert(flames > 0 && heard == 1 && heard_at >= 0x13b && heard_at <= 0x13b + 2);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_andariel_control: %s\n", error.what());
    return 1;
}
