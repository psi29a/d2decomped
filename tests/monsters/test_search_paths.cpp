// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The search pather (FUN_0067b850, path type 1), a player's path (FUN_00679ed0, type 7) and the wall pather
// (FUN_0067c2d0, type 0xf; `nearby` is its steps) against game.exe's own runs on random walls
// (search_paths_cases.inc, tools/emu/search_paths.py): monsters.hpp search_path / player_path / wall_path give the
// same points. A wall game.exe didn't ask about is open here, as it was there.
#include <monsters.hpp>

#include <cstdio>
#include <exception>
#include <set>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

struct PathCase { int kind, to_x, to_y, nearby, to_unit; std::string_view points, walls; };

constexpr PathCase kCases[] = {
#include "search_paths_cases.inc"
};

std::vector<std::pair<int, int>> spots(std::string_view text) {
    std::vector<std::pair<int, int>> out;
    std::istringstream stream{ std::string(text) };
    int x = 0, y = 0;
    char comma = 0;
    while (stream >> x >> comma >> y) out.emplace_back(x, y);
    return out;
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& route : kCases) {
        const auto wall_list = spots(route.walls);
        const std::set<std::pair<int, int>> walls(wall_list.begin(), wall_list.end());
        const auto blocked = [&](int x, int y) { return walls.contains({ x, y }); };
        const auto want = spots(route.points);
        const auto got = route.kind == 0 ? d2d::rules::search_path(0, 0, route.to_x, route.to_y, route.to_unit != 0, blocked)
                         : route.kind == 1 ? d2d::rules::player_path(0, 0, route.to_x, route.to_y, route.nearby, route.to_unit != 0, blocked)
                                           : d2d::rules::wall_path(0, 0, route.to_x, route.to_y, route.nearby, route.to_unit != 0, blocked);
        if (got != want) {
            std::fprintf(stderr, "case %d (kind %d, to %d,%d near %d unit %d): d2d %zu points, game.exe %zu\n", checked, route.kind, route.to_x,
                         route.to_y, route.nearby, route.to_unit, got.size(), want.size());
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d search, player and wall paths as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_search_paths: %s\n", error.what());
    return 1;
}
