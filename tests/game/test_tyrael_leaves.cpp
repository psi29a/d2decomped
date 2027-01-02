// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Tyrael leaving Duriel's Lair (FUN_005e73a0 -> FUN_0059c750): every player
// (FUN_005537d0) whose Seven Tombs bit 13 is set gets unit event 0x36, the
// class's act2_complete_tombs (LAB_0059c710: FUN_0065c310(quest 14, bit 13)
// then FUN_00553380(player, 0x36)); one without it hears nothing. His think
// (World::tyrael_frame, each frame of the Lair's turn) waits while a player is
// within 12 subtiles of him. He goes in mode 0 (FUN_005ddfc0): DT, then DD.
// A game joined done (data +0x3d, LAB_0059d4f0 at 0x59d5a4) has him still
// there, and he goes at his first think, however near a player stands
// (FUN_0059df50 returns before the sweep); the load has cleared bit 13.

#include <ai.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <cues.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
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
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    using Tombs = d2d::rules::SevenTombsQuest;
    const auto* lair = data->level(Tombs::kLair);
    const auto voice = data->sound_index.find("sorceress_act2_complete_tombs");
    if (!lair || voice == data->sound_index.end()) { std::printf("SKIP: no Duriel's Lair or Sorceress voice\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    World world(&*data, -1, -1);
    world.enter(character);
    populate_level(*data, world.fight.spawning, *lair);         // its rooms up: Tyrael made (as test_game's Tristram)
    const auto tyrael = std::ranges::find(lair->npcs, Tombs::kTyrael, &Npc::hc_idx);
    if (tyrael == lair->npcs.end()) { std::printf("SKIP: no Tyrael in the Lair once populated\n"); return D2D_TEST_SKIPPED; }
    assert(tyrael->size_x == 2);                                    // MonStats2 row 251 SizeX: his size in FUN_006416d0
    world.level = lair;
    world.npc_states = npc_start(*lair);
    world.actor->player.x = tyrael->x + 4;                          // 20 subtiles off: out of his 12
    world.actor->player.y = tyrael->y;
    const auto leaves = [&]() {
        world.tombs.tyrael_portal = true;
        world.tombs.tyrael_gone = false;
        world.npc_states[std::size_t(tyrael - lair->npcs.begin())].mode = {};
        world.cues.due.clear();
        world.tyrael_frame();
        assert(world.tombs.tyrael_gone);
        return std::ranges::count(world.cues.due, voice->second, &Cues::Cue::sound);
    };
    assert(leaves() == 0);                                          // not a taker: nothing
    d2d::rules::quest::set(world.quests(), Tombs::kQuest, 13);
    assert(leaves() == 1);
    std::printf("OK: Tyrael's leaving speaks to the players with bit 13 only\n");
    // FUN_005ddfc0(0, 0, 0): he dies where he stands, DT, and lies in DD at its end, for good.
    {
        auto& state = world.npc_states[std::size_t(tyrael - lair->npcs.begin())];
        assert(state.mode == "DT" && !state.hidden);
        const std::uint32_t ends = state.wait_until;
        assert(ends > state.mode_ms);
        npc_patrol(*data, *lair, world.npc_states, {}, ends - 40, 0.04f);
        assert(state.mode == "DT");
        npc_patrol(*data, *lair, world.npc_states, {}, ends, 0.04f);
        assert(state.mode == "DD");
        npc_patrol(*data, *lair, world.npc_states, {}, ends + 100000, 0.04f);
        assert(state.mode == "DD");
    }
    std::printf("OK: he dies in DT and lies in DD\n");
    world.tombs.tyrael_gone = false;
    world.actor->player.x = tyrael->x + 2;                          // 10 subtiles: in his 12, he stays
    world.tyrael_frame();
    assert(!world.tombs.tyrael_gone);
    std::printf("OK: a player within 12 keeps him\n");
    // Split levels: a player ticked in an earlier turn who came to the Lair since (World::elsewhere) keeps him too.
    world.actor->player.x = tyrael->x + 4;
    World::Player arrived;
    arrived.on_level = lair;
    arrived.player.x = tyrael->x + 1;
    arrived.player.y = tyrael->y;
    world.split_levels = true;
    world.elsewhere.push_back(&arrived);
    world.tombs.tyrael_gone = false;
    world.tyrael_frame();
    assert(!world.tombs.tyrael_gone);
    world.elsewhere.clear();
    world.split_levels = false;
    std::printf("OK: a player arrived from another turn keeps him\n");
    // A game joined with the quest done: still there, gone at his first think beside a player, unheard.
    d2d::rules::quest::set(character.header.quests[0], Tombs::kQuest, 0);
    d2d::rules::quest::set(character.header.quests[0], Tombs::kQuest, 13);   // the load drops it (FUN_0065c4d0)
    World done(&*data, -1, -1);
    done.enter(character);
    assert(!done.tombs.open && done.tombs.tyrael_done && !done.tombs.tyrael_gone);
    populate_level(*data, done.fight.spawning, *lair);
    done.level = lair;
    done.npc_states = npc_start(*lair);
    const auto slot = std::size_t(tyrael - lair->npcs.begin());
    assert(!done.npc_states[slot].hidden && done.npc_states[slot].mode != "DT");
    done.actor->player.x = tyrael->x + 1;
    done.actor->player.y = tyrael->y;
    done.actor->talking[0] = int(slot);                                 // in a talk (FUN_00572dc0): he waits
    done.tyrael_frame();
    assert(!done.tombs.tyrael_gone);
    done.actor->talking[0] = -1;
    done.cues.due.clear();
    done.tyrael_frame();
    assert(done.tombs.tyrael_gone && done.npc_states[slot].mode == "DT");
    assert(std::ranges::count(done.cues.due, voice->second, &Cues::Cue::sound) == 0);
    std::printf("OK: a game joined done has him go at his first think, unheard\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
