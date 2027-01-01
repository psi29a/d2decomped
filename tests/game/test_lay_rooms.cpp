// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// relevel lays a level's rooms as game.exe brings them up (FUN_0061b730): a
// room coming up is laid onto the rooms up already, one at a time, and a
// room not up keeps the level's first lay. Rooms brought up one relevel at
// a time come out as all of them brought up at once in the same order;
// every cell of a room not up holds the first lay's picks and walk; and
// rooms going down (an order that isn't the last one's start) lay the rest
// again from scratch. The shuffled order must change some up room's
// picks, or relevel laid nothing. River of Flame (presets) and the Blood Moor (plain
// rooms). Needs the game data; SKIPs without it.

#include <dt1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

void check(bool holds, const std::string& what) {
    if (!holds) throw std::runtime_error(what);
}

// A pick as two copies of a level can compare it: its tile as (DT1, index), not a pointer.
using PickKey = std::tuple<int, int, int, int, int, int, int, int, int>;

std::map<const d2d::dt1::Tile*, std::pair<int, int>> tile_ids(const Level& level) {
    std::map<const d2d::dt1::Tile*, std::pair<int, int>> ids;
    for (std::size_t file = 0; file < level.dt1s.size(); ++file)
        for (std::size_t index = 0; index < level.dt1s[file]->tiles().size(); ++index)
            ids[&level.dt1s[file]->tiles()[index]] = { int(file), int(index) };
    return ids;
}

std::vector<PickKey> cell_keys(const Level& level, const std::map<const d2d::dt1::Tile*, std::pair<int, int>>& ids, std::size_t cell) {
    const auto id_of = [&](const d2d::dt1::Tile* tile) {
        const auto found = tile ? ids.find(tile) : ids.end();
        return found == ids.end() ? std::pair{ -1, -1 } : found->second;
    };
    std::vector<PickKey> keys;
    for (const auto& pick : level.picks[cell]) {
        const auto [file, index] = id_of(pick.tile);
        const auto [stamp_file, stamp_index] = id_of(pick.stamp);
        keys.emplace_back(pick.layer, pick.orient, file, index, stamp_file, stamp_index, pick.cell, pick.hidden ? 1 : 0, pick.group);
    }
    return keys;
}

// Each Level::rooms index in a shuffled order (the drlg-dump walk_order LCG).
std::vector<std::size_t> shuffled(std::size_t count, std::uint32_t seed) {
    std::vector<std::size_t> order(count);
    for (std::size_t index = 0; index < count; ++index) order[index] = index;
    for (std::size_t index = count; index-- > 1;) {
        seed = (seed * 1103515245u + 12345u) & 0x7fffffffu;
        std::swap(order[index], order[seed % (index + 1)]);
    }
    return order;
}

// The room whose rect holds cell (x, y), -1 none.
int room_holding(const Level& level, int x, int y) {
    for (std::size_t room = 0; room < level.rooms.size(); ++room)
        if (const auto& rect = level.rooms[room]; x >= rect.x && y >= rect.y && x < rect.x + rect.width && y < rect.y + rect.height) return int(room);
    return -1;
}

// Two copies laid the same: every cell's picks and walk, each room's seed, areas and tile lists, the units.
void same_lay(const Level& left, const Level& right, const std::string& what) {
    const auto left_ids = tile_ids(left), right_ids = tile_ids(right);
    check(left.picks.size() == right.picks.size(), what + ": picks size");
    for (std::size_t cell = 0; cell < left.picks.size(); ++cell)
        check(cell_keys(left, left_ids, cell) == cell_keys(right, right_ids, cell), what + ": picks differ at cell " + std::to_string(cell));
    check(left.walk == right.walk, what + ": walk");
    check(left.tile_walk == right.tile_walk, what + ": tile walk");
    check(left.room1_seeds == right.room1_seeds, what + ": room1 seeds");
    for (std::size_t room = 0; room < left.rooms.size(); ++room) {
        check(left.room_areas[room].size() == right.room_areas[room].size(), what + ": areas of room " + std::to_string(room));
        for (std::size_t area = 0; area < left.room_areas[room].size(); ++area) {
            const auto& one = left.room_areas[room][area];
            const auto& other = right.room_areas[room][area];
            check(std::tie(one.left, one.top, one.right, one.bottom, one.id, one.skip) == std::tie(other.left, other.top, other.right, other.bottom, other.id, other.skip),
                  what + ": area of room " + std::to_string(room));
        }
        for (std::size_t list = 0; list < 2; ++list) {
            const auto& one = left.room_tiles[room][list];
            const auto& other = right.room_tiles[room][list];
            check(one.size() == other.size(), what + ": tile list of room " + std::to_string(room));
            for (std::size_t entry = 0; entry < one.size(); ++entry)
                check(one[entry].cell == other[entry].cell && one[entry].pick == other[entry].pick, what + ": tile list entry of room " + std::to_string(room));
        }
    }
    check(left.units.size() == right.units.size() && left.unit_rooms == right.unit_rooms, what + ": units");
    for (std::size_t unit = 0; unit < left.units.size(); ++unit)
        check(std::tie(left.units[unit].type, left.units[unit].id, left.units[unit].x, left.units[unit].y) ==
                  std::tie(right.units[unit].type, right.units[unit].id, right.units[unit].x, right.units[unit].y),
              what + ": unit " + std::to_string(unit));
}

// Every cell of a room not in `came_up` as the first lay (`first`, never laid again) has it.
void first_lay_kept(const Level& laid, const Level& first, const std::vector<std::size_t>& came_up, const std::string& what) {
    const auto laid_ids = tile_ids(laid), first_ids = tile_ids(first);
    const int width = laid.ds1.width(), walk_width = width * 5;
    std::size_t cells = 0;
    for (int y = 0; y < laid.ds1.height(); ++y)
        for (int x = 0; x < width; ++x) {
            const int room = room_holding(laid, x, y);
            if (room < 0 || std::ranges::contains(came_up, std::size_t(room))) continue;
            const auto cell = std::size_t(y) * std::size_t(width) + std::size_t(x);
            check(cell_keys(laid, laid_ids, cell) == cell_keys(first, first_ids, cell), what + ": a room not up lost its first lay's picks at cell " + std::to_string(cell));
            for (int row = 0; row < 5; ++row)
                for (int column = 0; column < 5; ++column) {
                    const auto subtile = std::size_t(y * 5 + row) * std::size_t(walk_width) + std::size_t(x * 5 + column);
                    check(laid.tile_walk[subtile] == first.tile_walk[subtile], what + ": a room not up lost its first lay's walk at cell " + std::to_string(cell));
                }
            ++cells;
        }
    check(cells > 0, what + ": no cell of a room not up looked at");
}

// Some cell of a room in `came_up` laid other than the first lay: relevel did lay it again.
bool relaid(const Level& laid, const Level& first, const std::vector<std::size_t>& came_up) {
    const auto laid_ids = tile_ids(laid), first_ids = tile_ids(first);
    const int width = laid.ds1.width();
    for (int y = 0; y < laid.ds1.height(); ++y)
        for (int x = 0; x < width; ++x) {
            const int room = room_holding(laid, x, y);
            if (room < 0 || !std::ranges::contains(came_up, std::size_t(room))) continue;
            const auto cell = std::size_t(y) * std::size_t(width) + std::size_t(x);
            if (cell_keys(laid, laid_ids, cell) != cell_keys(first, first_ids, cell)) return true;
        }
    return false;
}

void check_level(GameData& data, int id) {
    const auto build = [&] { return build_level(data, *data.builder, id); };
    const auto by_rooms = build(), at_once = build(), first = build(), down_fresh = build();
    check(by_rooms && at_once && first && down_fresh && !by_rooms->rooms.empty(), "level " + std::to_string(id) + " didn't build");
    const std::string name = by_rooms->name;
    const auto order = shuffled(by_rooms->rooms.size(), 0x1234u + std::uint32_t(id));
    const std::size_t up_count = std::min<std::size_t>(order.size() / 2, 40);

    // One room at a time, as the player walks in, against all of them at once.
    std::vector<std::size_t> came_up;
    for (std::size_t step = 0; step < up_count; ++step) {
        came_up.push_back(order[step]);
        relevel(*by_rooms, came_up);
    }
    relevel(*at_once, came_up);
    check(relaid(*by_rooms, *first, came_up), name + ": no room up laid other than the first lay");
    same_lay(*by_rooms, *at_once, name + ", a room at a time");
    first_lay_kept(*by_rooms, *first, came_up, name + ", rooms up");

    // Rooms going down: the first five leave, the rest laid again from scratch; those five get their first lay back.
    const std::vector<std::size_t> later(came_up.begin() + 5, came_up.end());
    relevel(*by_rooms, later);
    relevel(*down_fresh, later);
    same_lay(*by_rooms, *down_fresh, name + ", rooms gone down");
    first_lay_kept(*by_rooms, *first, later, name + ", rooms gone down");
    std::printf("%s: %zu rooms up one at a time, then %zu: ok\n", name.c_str(), came_up.size(), later.size());
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->builder) { std::printf("SKIP: the game data didn't load\n"); return D2D_TEST_SKIPPED; }
    check_level(*data, d2d::rules::level_ids::kRiverOfFlame);
    check_level(*data, d2d::rules::level_ids::kBloodMoor);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_lay_rooms: %s\n", error.what());
    return 1;
}
