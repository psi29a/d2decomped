// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dt1 palette font dc6 dcc cof game
// test-sources: apps/d2d/panels/panels.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp apps/d2d/common.cpp apps/d2d/items/items.cpp apps/d2d/scene.cpp apps/d2d/panels/pad_prompt.cpp apps/d2d/input/pad_glyph.cpp apps/d2d/load.cpp apps/d2d/ui.cpp apps/d2d/scene/render.cpp
// test-includes: apps/d2d
// The bytes save_automap leaves in the .ma file after a run of saves, against game.exe's FUN_004584c0 /
// FUN_00458200 (tools/emu/automap_save.py): which saves write, the records' chain, and each list's cells in order.
// The record's object-seed word is d2d's own draw from the map seed: checked against object_seed here, then
// replaced by the case's. Needs no game data.
#include "panels/gamemenu.hpp"
#include "panels/panels.hpp"

#include <gamedata.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>

std::vector<std::string_view> d2d::client::game_menu_images() { return {}; }   // load.cpp's: the loader is not run

using namespace d2d::client;

namespace {

std::uint32_t word(const std::vector<unsigned char>& bytes, std::size_t spot) {
    assert(spot + 4 <= bytes.size());
    return std::uint32_t(bytes[spot]) | std::uint32_t(bytes[spot + 1]) << 8 | std::uint32_t(bytes[spot + 2]) << 16
         | std::uint32_t(bytes[spot + 3]) << 24;
}

// The file d2d's saves of a case line leave, in hex.
std::string answer(const std::filesystem::path& dir, const std::string& line) {
    constexpr std::uint32_t kMapSeed = 1234;
    std::istringstream fields(line);
    int seq = 0;
    std::uint32_t object = 0;
    if (!(fields >> seq >> object)) throw std::invalid_argument("a malformed case line: " + line);
    std::filesystem::remove_all(dir);
    std::filesystem::create_directories(dir);
    for (std::string save; std::getline(fields, save, '/');) {
        std::istringstream parts(save);
        int layer = 0;
        Automap automap;
        std::string cells;
        if (!(parts >> layer >> automap.cel_file >> cells)) throw std::invalid_argument("a malformed save: " + line);
        std::istringstream list(cells);
        for (std::string cell; cells != "-" && std::getline(list, cell, ';');) {
            int which = 0, cel = 0, x = 0, y = 0, saved = 0;
            if (std::sscanf(cell.c_str(), "%d:%d,%d,%d,%d", &which, &cel, &x, &y, &saved) != 5)
                throw std::invalid_argument("a malformed cell: " + line);
            automap.add({ cel, x, y, which, saved != 0 });
        }
        save_automap(automap, dir, "name", kMapSeed, layer);
    }
    std::ifstream input(dir / "name.ma0", std::ios::binary);
    if (!input) return std::to_string(seq) + " -";
    std::vector<unsigned char> bytes{ std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>() };
    const std::uint32_t own = d2d::game::object_seed(kMapSeed).low;
    for (std::size_t layer = 0; layer < 100; ++layer)
        for (std::uint32_t at = word(bytes, layer * 4); at != 0; at = word(bytes, at)) {
            assert(word(bytes, at + 12) == own);
            for (std::size_t byte = 0; byte < 4; ++byte) bytes[at + 12 + byte] = static_cast<unsigned char>(object >> (8 * byte));
        }
    std::string out = std::to_string(seq) + ' ';
    for (const unsigned char byte : bytes) {
        constexpr const char* kDigits = "0123456789abcdef";
        out += kDigits[byte >> 4];
        out += kDigits[byte & 15];
    }
    return out;
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "automap_save_cases.inc"
};

}  // namespace

// game.exe's frozen files.
int main() try {
    const auto dir = std::filesystem::temp_directory_path() / "d2d_test_automap_save";
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (answer(dir, oracle_case.line) != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "automap save: '%s'\n", oracle_case.line);
    std::error_code error;
    std::filesystem::remove_all(dir, error);
    assert(wrong == 0);
    std::puts("OK: the automap's saved records (FUN_004584c0, FUN_00458200)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_automap_save: %s\n", error.what());
    return 1;
}
