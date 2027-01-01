// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 5's evil urns (OperateFn 68, FUN_00586520) operated in a World: shut when
// their round drops nothing, else a champion or a unique's pack rises in their
// room (FUN_005a43e0). Needs the data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_builder.hpp>  // IWYU pragma: keep (GameData::builder's type)
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <uniques.hpp>
#include <world.hpp>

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
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto* caves = data->level(d2d::rules::level_ids::kCrystallinePassage);
    if (!caves || !data->builder) { std::printf("SKIP: levels not built\n"); return D2D_TEST_SKIPPED; }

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

    const std::uint32_t start = 1000 * kTickMs;
    const auto& ground = world.loot.ground;
    populate_level(*data, world.fight.spawning, *caves);
    auto& cave = const_cast<Level&>(*caves);                                   // GameData owns its levels mutable
    const auto room = level_room(cave, 0);
    assert(room);
    auto urn_seed = d2d::rules::Rng(99);
    add_object(*data, data->builder->objects, data->builder->obj_row, cave, 466, (room->x + room->width / 2) * 5, (room->y + room->height / 2) * 5, urn_seed);
    const int urn_index = int(cave.npcs.size()) - 1;
    auto& urn = cave.npcs[std::size_t(urn_index)];
    assert(urn.operate_fn == d2d::rules::operate_fn::kEvilUrn && urn.parm[7] == 255 && World::operable(urn.operate_fn));
    urn.trap = 0;
    bool champion = false, unique = false;
    for (std::uint32_t seed = 1; seed < 400 && !(champion && unique); ++seed) {
        world.level = &cave;
        world.npc_states = npc_start(cave);
        world.actor->player.x = urn.x + 0.2f;
        world.actor->player.y = urn.y;
        world.operated.clear();
        world.loot.ground.clear();
        world.fight.mon_level = &cave;
        world.fight.monsters.clear();
        world.fight.spawning.game = d2d::rules::Rng{ seed };
        urn.seed = d2d::rules::Rng{ seed };
        world.operate(urn_index, start);
        const auto& monsters = world.fight.monsters;
        if (ground.empty()) { assert(!world.operated.contains({ &cave, urn_index }) && monsters.empty()); continue; }
        assert(world.operated.contains({ &cave, urn_index }));
        if (monsters.empty()) continue;                                        // no spot: its 20 tries failed
        assert(room_of(cave, monsters[0].unit.x, monsters[0].unit.y) == room_of(cave, urn.x, urn.y));
        if (monsters[0].boss == d2d::rules::Boss::champion) { assert(monsters.size() == 1); champion = true; continue; }
        assert(monsters[0].boss == d2d::rules::Boss::unique && monsters.size() <= 7);
        for (std::size_t index = 1; index < monsters.size(); ++index) assert(monsters[index].boss == d2d::rules::Boss::minion && monsters[index].leader == 0);
        unique |= monsters.size() > 1;
    }
    assert(champion && unique);
    std::printf("OK: an evil urn raises a champion or a unique's pack\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_evil_urn: %s\n", error.what());
    return 1;
}
