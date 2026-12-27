// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dt1 palette font dc6 dcc cof game
// test-sources: apps/d2d/panels/panels.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp apps/d2d/common.cpp apps/d2d/items/items.cpp apps/d2d/scene.cpp apps/d2d/panels/pad_prompt.cpp apps/d2d/input/pad_glyph.cpp apps/d2d/load.cpp apps/d2d/ui.cpp apps/d2d/scene/render.cpp
// test-includes: apps/d2d
// The automap's cel draws (draw_automap) against game.exe's FUN_00459700 / FUN_00459440: each cel's file, place,
// draw mode, clip box and order. The fixture holds only what the two agree on: every fade. Elsewhere they differ (docs/research/re/automap-verified.md),
// which --cases shows on the case lines of tools/emu/automap_draw.py. Cels are blank stand-ins of the files' sizes.
// Needs no game data.
#include "panels/gamemenu.hpp"
#include "panels/panels.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include "case_input.hpp"

#include <automap_fade.hpp>
#include <dc6.hpp>
#include <palette.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <map>
#include <memory>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

std::vector<std::string_view> d2d::client::game_menu_images() { return {}; }   // load.cpp's: the loader is not run

using namespace d2d::client;

namespace {

// A DC6 of `frames` blank cels, `width` x `height`.
d2d::dc6::Sprite blank_cels(std::uint32_t frames, std::uint32_t width, std::uint32_t height) {
    std::vector<std::uint32_t> words{ 6, 1, 0, 0xEEEEEEEE, 1, frames };
    constexpr std::uint32_t kFrameWords = 9;                    // a frame's header and the terminator, rounded up
    for (std::uint32_t at = 0; at < frames; ++at) words.push_back((6 + frames + at * kFrameWords) * 4);
    for (std::uint32_t at = 0; at < frames; ++at) words.insert(words.end(), { 0, width, height, 0, 0, 0, 0, 0, 0xEEEEEEEE });
    return d2d::dc6::Sprite(std::as_bytes(std::span(words)));
}

// The cel files as the screen holds them: MaxiMap, Act2Map, Act4Map, ExTnMap, full size and half.
void load_cels(Scene& scene) {
    scene.automap_cels = blank_cels(64, 16, 32);
    scene.automap_cels_small = blank_cels(64, 8, 16);
    constexpr std::pair<std::uint32_t, std::uint32_t> kSizes[]{ { 160, 100 }, { 136, 90 }, { 180, 170 } };
    for (std::size_t file = 1; file < 4; ++file) {
        const auto [width, height] = kSizes[file - 1];
        scene.automap_miniatures[file] = blank_cels(4, width, height);
        scene.automap_miniatures_small[file] = blank_cels(4, width / 2, height / 2);
    }
}

// d2d's draws for a case line of tools/emu/automap_draw.py, written as its answers are.
std::string answer(const Scene& scene, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, width = 0, height = 0, mini = 0, fade = 0, chosen = 0, act = 0, town = 0, side = 0, left = 0, portraits = 0;
    int client_x = 0, client_y = 0, file = 0;
    std::string cells;
    if (!(fields >> seq) || !d2d::test::read_in(fields, width, 640, 800) || !d2d::test::read_in(fields, height, 480, 600)
        || !d2d::test::read_in(fields, mini, 0, 1) || !d2d::test::read_in(fields, fade, 0, 3)
        || !(fields >> chosen >> act >> town >> side >> left >> portraits >> client_x >> client_y)
        || !d2d::test::read_in(fields, file, 0, 3) || !(fields >> cells))
        throw std::invalid_argument("a malformed case line: " + line);
    g_ui_screen = { width, height, width == 800 };
    Automap automap;
    automap.open = true;
    automap.mini = mini;
    // The session's value: the oracle's fade is what 0x7a51a8 holds, chosen 0x7a51ac.
    d2d::rules::AutomapFade held{ .drawn = fade, .chosen = chosen, .saved = fade };
    automap.fade = held.frame(fade, mini != 0, true);
    automap.panel_side = side;
    automap.left = left != 0;
    automap.portraits = portraits != 0;
    automap.act = act;
    automap.cel_file = file;
    std::istringstream list(cells);
    for (std::string cell; std::getline(list, cell, ';');) {
        int which = 0, cel = 0, x = 0, y = 0;
        if (std::sscanf(cell.c_str(), "%d:%d,%d,%d", &which, &cel, &x, &y) != 4) throw std::invalid_argument("a malformed cell: " + line);
        automap.add({ cel, x, y, which });
    }
    std::map<const std::uint8_t*, std::pair<int, std::uint32_t>> cels;   // a draw's pixels -> (file, cel)
    const auto note = [&](int which, const d2d::dc6::Sprite& sprite) {
        for (std::uint32_t at = 0; at < sprite.frames_per_direction(); ++at)
            cels.emplace(sprite.frame(0, at).pixels.data(), std::pair{ which, at });
    };
    note(0, scene.automap_cels);
    note(0, scene.automap_cels_small);
    for (int which = 1; which < 4; ++which) {
        note(which, scene.automap_miniatures[std::size_t(which)]);
        note(which, scene.automap_miniatures_small[std::size_t(which)]);
    }
    DrawList draws;
    draw_automap(Canvas(draws, width), scene, automap, float(client_y) / 80 + float(client_x) / 160,
                 float(client_y) / 80 - float(client_x) / 160);
    std::string out = std::to_string(seq);
    for (const auto& draw : draws.draws) {
        const auto found = cels.find(draw.pixels);
        if (found == cels.end()) continue;                      // the marks' boxes
        // As the oracle: only the draws that write a pixel (inside the clip box and the screen).
        if (draw.left > std::min(draw.clip_right, width) - 1 || draw.left + draw.width <= std::max(draw.clip_left, 0)
            || draw.top + draw.height <= std::max(draw.clip_top, 0) || draw.top > std::min(draw.bottom, height) - 1) continue;
        const int mode = draw.mix == Mix::table ? (draw.blend == d2d::palette::Blend::kAlpha25 ? 0 : draw.blend == d2d::palette::Blend::kAlpha50 ? 1 : 2) : 5;
        out += ' ' + std::to_string(found->second.first) + ':' + std::to_string(found->second.second);
        for (const int value : { draw.left, draw.top + draw.height - 1, mode, draw.clip_left, draw.clip_top, draw.clip_right - 1, draw.bottom - 1 })
            out += ',' + std::to_string(value);
    }
    return out;
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "automap_draw_cases.inc"
};

}  // namespace

// game.exe's frozen draws; with --cases FILE, d2d's for the oracle's case lines.
int main(int argc, char** argv) try {
    const auto scene = std::make_unique<Scene>();
    load_cels(*scene);
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (!line.empty()) std::printf("%s\n", answer(*scene, line).c_str());
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(*scene, oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "automap draw: '%s':\n game.exe '%s'\n d2d      '%s'\n", oracle_case.line, oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: the automap's cel draws (FUN_00459700, FUN_00459440)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_automap_draw: %s\n", error.what());
    return 1;
}
