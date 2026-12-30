// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A teleport pad's landing (FUN_00581bf0, FUN_00581b50: FUN_0064e7b0, a 3 x 3,
// mask 0x1c09, from the other pad's subtile) on game.exe's blocked sets; with no
// free spot the player stays. The arrival is FUN_00554ea0's: a footstep, the
// spot the pets' search walks from, and the pets moved (FUN_005754b0).
// The cases run on a synthetic level with made-up rows (test_data.hpp), then,
// with the game data, between two of the Arcane Sanctuary's own pads.

#include <character.hpp>
#include <character_store.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// game.exe's cases: the blocked subtiles about the other pad ("dx,dy ...", or "square N") and the landing.
struct OracleCase { const char* blocked; bool moved; int x, y; };
constexpr OracleCase kOracleCases[] = {
#include "teleport_pad_cases.inc"
};

// The walk grid cleared, then `blocked` walled about subtile (x, y).
void wall(const Level& level, int x, int y, const char* blocked) {
    std::ranges::fill(level.walk, std::uint16_t{ 0 });
    const int width = level.ds1.width() * 5, height = level.ds1.height() * 5;
    const auto block = [&](int off_x, int off_y) {
        const int at_x = x + off_x, at_y = y + off_y;
        if (at_x >= 0 && at_y >= 0 && at_x < width && at_y < height) level.walk[std::size_t(at_y) * std::size_t(width) + std::size_t(at_x)] = 0x0001;
    };
    std::istringstream text(blocked);
    if (std::string word; std::string_view(blocked).starts_with("square ")) {
        int reach = 0;
        text >> word >> reach;
        for (int off_y = -reach; off_y <= reach; ++off_y)
            for (int off_x = -reach; off_x <= reach; ++off_x) block(off_x, off_y);
        return;
    }
    int off_x = 0, off_y = 0;
    for (char comma = 0; text >> off_x >> comma >> off_y;) block(off_x, off_y);
}

// Every case from pad `from` to pad `mate` of `level`, then one arrival's effects.
void check_pads(World& world, const Level& level, int from, int mate) {
    const auto& first = level.npcs[std::size_t(from)];
    const auto& second = level.npcs[std::size_t(mate)];
    world.fight.monsters.clear();                            // their stamps aren't in the case
    const int pad_x = int(std::floor(second.x * 5)), pad_y = int(std::floor(second.y * 5));
    const auto walk = level.walk;
    std::uint32_t now = 1000 * kTickMs;
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases) {
        wall(level, pad_x, pad_y, oracle_case.blocked);
        world.actor->player.x = first.x;
        world.actor->player.y = first.y;
        world.operate(from, now += kTickMs);
        const int off_x = int(std::floor(world.actor->player.x * 5)) - pad_x, off_y = int(std::floor(world.actor->player.y * 5)) - pad_y;
        const bool moved = float(world.actor->player.x) != first.x || float(world.actor->player.y) != first.y;
        if ((moved != oracle_case.moved || (moved && (off_x != oracle_case.x || off_y != oracle_case.y))) && ++wrong <= 5)
            std::fprintf(stderr, "pad '%.60s': game.exe %d (%d, %d), d2d %d (%d, %d)\n", oracle_case.blocked, int(oracle_case.moved), oracle_case.x,
                         oracle_case.y, int(moved), off_x, off_y);
    }
    assert(wrong == 0);
    wall(level, pad_x, pad_y, "");
    Fight::Hero::Pet pet;
    pet.monster.hit_points = pet.monster.stats.hit_points = 100;
    pet.where = &level;
    world.actor->pets.clear();
    world.actor->pets.push_back(std::move(pet));
    world.actor->player.x = first.x;
    world.actor->player.y = first.y;
    const int cursor = world.actor->footstep_cursor;
    world.operate(from, now += kTickMs);
    level.walk = walk;
    assert((world.actor->footsteps[std::size_t(cursor)] == std::pair{ pad_x, pad_y }));
    assert(world.actor->footstep_cursor == (cursor + 1) % 20);
    assert((world.actor->warp_spot == std::pair{ pad_x, pad_y }));
    const auto& moved = world.actor->pets.front().monster.unit;
    assert(float(moved.x) == float(world.actor->player.x) && float(moved.y) == float(world.actor->player.y));
}

// Two pads of one room in the middle of an open made-up level.
void check_made_up_level() {
    d2d::test::TestData fixture;
    Level open;
    open.id = d2d::rules::level_ids::kArcaneSanctuary;
    open.ds1 = d2d::ds1::Map(48, 48, 1, 1);
    open.walk.assign(240 * 240, 0);
    for (const float x : { 17.1f, 21.1f }) {
        auto& pad = open.npcs.emplace_back();
        pad.root = "objects";
        pad.operate_fn = d2d::rules::operate_fn::kTeleportPad;
        pad.object_id = 1;
        pad.x = x; pad.y = 20.1f;
        pad.room = room_of(open, pad.x, pad.y);
    }
    assert(open.npcs[0].room >= 0 && open.npcs[0].room == open.npcs[1].room);
    Character character;
    character.name = "Headless";
    World world(&fixture.data, -1, -1);
    world.enter(character);
    world.level = &open;
    world.fight.enter(&open);
    check_pads(world, open, 0, 1);
}

// Three pads of one row in one room: each goes to the newest of the others
// (FUN_00581bf0 takes the first on the room's unit list, +0x74, where a
// unit made later stands first), not the first in the level's list.
void check_newest_pad() {
    d2d::test::TestData fixture;
    Level open;
    open.id = d2d::rules::level_ids::kArcaneSanctuary;
    open.ds1 = d2d::ds1::Map(48, 48, 1, 1);
    open.walk.assign(240 * 240, 0);
    std::uint32_t made = 0;
    for (const float x : { 17.1f, 19.1f, 21.1f }) {
        auto& pad = open.npcs.emplace_back();
        pad.root = "objects";
        pad.operate_fn = d2d::rules::operate_fn::kTeleportPad;
        pad.object_id = 1;
        pad.unit_id = ++made;
        pad.x = x; pad.y = 20.1f;
        pad.room = room_of(open, pad.x, pad.y);
    }
    assert(open.npcs[0].room >= 0 && open.npcs[0].room == open.npcs[2].room);
    Character character;
    character.name = "Headless";
    World world(&fixture.data, -1, -1);
    world.enter(character);
    world.level = &open;
    world.fight.enter(&open);
    std::uint32_t now = 1000 * kTickMs;
    for (const auto& [from, target] : { std::pair{ 0, 2 }, std::pair{ 2, 1 }, std::pair{ 1, 2 } }) {
        world.actor->player.x = open.npcs[std::size_t(from)].x;
        world.actor->player.y = open.npcs[std::size_t(from)].y;
        world.operate(from, now += kTickMs);
        const int subtile = int(std::floor(world.actor->player.x * 5)), expected = int(std::floor(open.npcs[std::size_t(target)].x * 5));
        if (subtile != expected) std::fprintf(stderr, "pad %d: to subtile %d, not pad %d's %d\n", from, subtile, target, expected);
        assert(subtile == expected);
    }
}

}  // namespace

// The made-up level's two checks (FUN_00581bf0), then the real one's pads.
int main() try {
    check_made_up_level();
    check_newest_pad();
    std::puts("OK: a teleport pad lands and arrives as game.exe does (FUN_00581b50, FUN_00554ea0)");

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) {
        std::puts("skipped the real level: no game data");
        return 0;
    }
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) {
        std::puts("skipped the real level: no 1.14d tables");
        return 0;
    }

    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, 1, "Headless", false, true, rng);
    Character character;
    character.character_class = 1;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    World world(&*data, -1, -1);
    world.enter(character);
    const auto* sanctuary = data->level(d2d::rules::level_ids::kArcaneSanctuary);
    assert(sanctuary);
    populate_level(*data, world.fight.spawning, *sanctuary);
    // Two pads of a row in one room, well inside the level.
    int from = -1, mate = -1;
    for (std::size_t i = 0; i < sanctuary->npcs.size() && from < 0; ++i) {
        const auto& pad = sanctuary->npcs[i];
        if (pad.operate_fn != d2d::rules::operate_fn::kTeleportPad) continue;
        for (std::size_t j = i + 1; j < sanctuary->npcs.size(); ++j)
            if (const auto& other = sanctuary->npcs[j]; other.object_id == pad.object_id && other.room == pad.room) { from = int(i); mate = int(j); break; }
    }
    assert(from >= 0);
    world.arrive(sanctuary, sanctuary->npcs[std::size_t(from)].x, sanctuary->npcs[std::size_t(from)].y, "test");
    check_pads(world, *sanctuary, from, mate);
    std::puts("OK: and so between the Arcane Sanctuary's pads");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_teleport_pads: %s\n", error.what());
    return 1;
}
