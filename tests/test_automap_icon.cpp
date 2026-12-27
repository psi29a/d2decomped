// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dt1 palette font dc6 dcc cof game
// test-sources: apps/d2d/panels/panels.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp apps/d2d/common.cpp apps/d2d/items/items.cpp apps/d2d/scene.cpp apps/d2d/panels/pad_prompt.cpp apps/d2d/input/pad_glyph.cpp apps/d2d/load.cpp apps/d2d/ui.cpp apps/d2d/scene/render.cpp
// test-includes: apps/d2d
// The cell automap_icons adds for an object, against game.exe's FUN_00457e80 (tools/emu/automap_icon.py): the
// unit's client px over 10, toward zero, plus (1, -3). One object in one room with the player on it; which objects
// get an icon (FUN_00458dc0) isn't compared. Needs no game data.
#include "panels/gamemenu.hpp"
#include "panels/panels.hpp"

#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>

#include "case_input.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

std::vector<std::string_view> d2d::client::game_menu_images() { return {}; }   // load.cpp's: the loader is not run

using namespace d2d::client;

namespace {

// d2d's cell for a case line `seq cel px py`.
std::string answer(const d2d::game::GameData& data, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, cel = 0, pixel_x = 0, pixel_y = 0;
    if (!(fields >> seq) || !d2d::test::read_in(fields, cel, 1, 1499) || !d2d::test::read_in(fields, pixel_x, -60000, 60000)
        || !d2d::test::read_in(fields, pixel_y, -60000, 60000))
        throw std::invalid_argument("a malformed case line: " + line);
    const float x = float(pixel_y) / 80 + float(pixel_x) / 160, y = float(pixel_y) / 80 - float(pixel_x) / 160;
    d2d::game::Level level;
    level.id = 1;
    auto& room = level.rooms.emplace_back();
    room.x = -2000;
    room.y = -2000;
    room.width = 4000;
    room.height = 4000;
    auto& object = level.npcs.emplace_back();
    object.root = "objects";
    object.automap = cel;
    object.x = x;
    object.y = y;
    Automap automap;
    automap_icons(data, level, automap, x, y, {});
    assert(automap.cells.size() == 1 && automap.cells[0].list == 2);
    const auto& cell = automap.cells[0];
    return std::to_string(seq) + ' ' + std::to_string(cell.cel) + ',' + std::to_string(cell.x) + ',' + std::to_string(cell.y);
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "automap_icon_cases.inc"
};

}  // namespace

// game.exe's frozen cells.
int main() try {
    const d2d::test::TestData test;
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(test.data, oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "automap icon: '%s': game.exe '%s', d2d '%s'\n", oracle_case.line, oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: the automap's unit icons (FUN_00457e80)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_automap_icon: %s\n", error.what());
    return 1;
}
