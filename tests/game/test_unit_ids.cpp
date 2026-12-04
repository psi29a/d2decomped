// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The game's unit ids (FUN_00552ee0: a counter a type, game +0x90 + type x 4, each from 1). The camp's
// rooms populate as they come up (FUN_005559a0: a room's preset objects, then its monsters, the NPCs):
// each object takes the next object id (+0x98) as it's made, each NPC the next monster id (+0x94),
// the counter Fight's monsters and pets go on with. The overhead walk (overhead.hpp) orders by them.

#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <set>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, 1, "Counter", false, true, rng);
    Character character;
    character.character_class = 1;
    character.name = "Counter";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    world.tick({}, 40, 0);

    const auto& town = data->town;
    const auto& rooms_up = world.fight.spawning.levels.at(&town).rooms_up;
    std::set<std::uint32_t> objects, npcs;
    std::uint32_t most_npc = 0;
    int numbered = 0, waiting = 0;
    for (const auto& npc : town.npcs) {
        const bool room_up = npc.room >= 0 && std::size_t(npc.room) < rooms_up.size() && rooms_up[std::size_t(npc.room)];
        if (!room_up || npc.quest) continue;
        assert(npc.unit_id != 0);                                    // made as its room populated
        const bool fresh = (npc.root == "objects" ? objects : npcs).insert(npc.unit_id).second;
        assert(fresh);                                               // one id a unit, within its type
        if (npc.root != "objects") most_npc = std::max(most_npc, npc.unit_id);
        ++numbered;
    }
    for (const auto& npc : town.npcs)
        if (npc.room >= 0 && std::size_t(npc.room) < rooms_up.size() && !rooms_up[std::size_t(npc.room)] && !npc.quest) {
            assert(npc.unit_id == 0);                                // not made till its room comes up
            ++waiting;
        }
    assert(!objects.empty() && !npcs.empty());
    assert(*objects.begin() == 1 && *objects.rbegin() == objects.size());   // 1 up, none skipped
    assert(*npcs.begin() == 1 && *npcs.rbegin() == npcs.size());
    assert(std::uint32_t(world.fight.spawning.next_monster_id) > most_npc);   // Fight's monsters go on from there
    // Within a camp room the objects come first in the DS1's order reversed (FUN_005559a0): a later
    // object of one room has a lower id.
    for (std::size_t first = 0; first < town.npcs.size(); ++first)
        for (std::size_t second = first + 1; second < town.npcs.size(); ++second) {
            const auto& one = town.npcs[first];
            const auto& other = town.npcs[second];
            if (one.room == other.room && one.root == other.root && one.unit_id != 0 && other.unit_id != 0 && !one.quest && !other.quest
                && one.room >= 0) {
                const bool reversed = one.unit_id > other.unit_id;
                assert(reversed);
            }
        }
    // A second game numbers its units again: none keeps the last game's id (Fight's counter starts at 1 again).
    world.new_game();
    for (const auto& npc : town.npcs) assert(npc.unit_id == 0);
    world.tick({}, 40, 0);
    std::set<std::uint32_t> again;
    for (const auto& npc : town.npcs)
        if (npc.unit_id != 0 && npc.root != "objects") {
            const bool fresh = again.insert(npc.unit_id).second;
            assert(fresh);
        }
    assert(!again.empty() && *again.begin() == 1);
    std::printf("OK: %d camp units numbered (%zu objects, %zu NPCs), %d waiting for their rooms\n", numbered, objects.size(), npcs.size(), waiting);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_unit_ids: %s\n", error.what());
    return 1;
}
