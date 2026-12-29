// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dt1 palette font dc6 dcc cof game
// test-sources: apps/d2d/panels/automap.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp apps/d2d/common.cpp
// test-includes: apps/d2d
// Where draw_automap puts the unit marks and names, against game.exe's FUN_0045a860 / FUN_0045a7f0 /
// FUN_0045a760: the 13-point shape's place, colour and order, each name's letters, place and colour, on the full map. The fixture holds only what the two agree on (the kinds d2d has, your own
// unit last); mark pixels and letters off the screen
// aren't compared; elsewhere they differ
// (docs/research/re/automap-verified.md).
// Which players are marked and named is rules::automap_player_mark, run here; how session/view.cpp calls it, and
// which other units get a mark and their colours, are not. game.exe's lines are
// rasterised as d2d's, so the line algorithm (FUN_004f6380) isn't compared. Needs no game data.
#include "panels/automap.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include "case_input.hpp"

#include <automap_marks.hpp>
#include <dc6.hpp>
#include <font.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <iterator>
#include <map>
#include <memory>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::client;

namespace {

// The oracle's stand-in palette indices 10..18 as FUN_0045a620's colours.
constexpr int kFirstColour = 10;
constexpr std::array<std::array<std::uint8_t, 3>, 9> kColours{ { { 0, 0, 0xff }, { 0xff, 0, 0 }, { 0xff, 0, 0xff }, { 0, 0xff, 0 },
    { 0x44, 0x70, 0x74 }, { 0x48, 0xa0, 0x34 }, { 0xf4, 0xf4, 0xf4 }, { 0x80, 0x80, 0x80 }, { 0xf4, 0xf4, 0 } } };

using Pixels = std::map<std::pair<int, int>, int>;   // (x, y) -> colour index, the last mark's on top
struct Letter { char code = 0; int left = 0, top = 0; std::array<int, 3> rgb{}; bool operator==(const Letter&) const = default; };
struct Picture { Pixels pixels; std::vector<Letter> letters; bool operator==(const Picture&) const = default; };

// FUN_0045a760's text colours, as FUN_0045a860 passes them: 1 red, 2 green, 4 gold.
constexpr std::array<std::array<int, 3>, 5> kTextColours{ { { 255, 255, 255 }, { 255, 77, 77 }, { 0, 255, 0 }, { 105, 105, 255 }, { 199, 179, 119 } } };

// A DC6 of `frames` blank cels, `width` x `height`.
d2d::dc6::Sprite blank_frames(std::uint32_t frames, std::uint32_t width, std::uint32_t height) {
    std::vector<std::uint32_t> words{ 6, 1, 0, 0xEEEEEEEE, 1, frames };
    constexpr std::uint32_t kFrameWords = 9;                    // a frame's header and the terminator, rounded up
    for (std::uint32_t at = 0; at < frames; ++at) words.push_back((6 + frames + at * kFrameWords) * 4);
    for (std::uint32_t at = 0; at < frames; ++at) words.insert(words.end(), { 0, width, height, 0, 0, 0, 0, 0, 0xEEEEEEEE });
    return d2d::dc6::Sprite(std::as_bytes(std::span(words)));
}

// A font of 256 blank glyphs, 8 wide and 10 high, glyph `code` its own frame.
d2d::font::Font stand_in_font() {
    std::vector<std::byte> metrics(12 + 256 * 14);
    constexpr std::string_view kMagic = "Woo!\x01";
    for (std::size_t at = 0; at < kMagic.size(); ++at) metrics[at] = std::byte(kMagic[at]);
    metrics[9] = std::byte{ 1 };                        // 256 records
    for (std::size_t code = 0; code < 256; ++code) {
        const auto record = 12 + code * 14;
        metrics[record] = std::byte(code);
        metrics[record + 3] = std::byte{ 8 };
        metrics[record + 4] = std::byte{ 10 };
        metrics[record + 8] = std::byte(code);
    }
    return { metrics, blank_frames(256, 8, 10) };
}

// A palette holding the nine colours (and white at 1, which a name's tint shows through), one blank MaxiMap cel
// so the map draws, and the names' font.
void load(Scene& scene) {
    std::array<std::byte, 768> bytes{};             // BGR triples
    for (std::size_t at = 0; at < kColours.size(); ++at)
        for (std::size_t channel = 0; channel < 3; ++channel)
            bytes[(kFirstColour + at) * 3 + channel] = std::byte{ kColours[at][2 - channel] };
    bytes[3] = bytes[4] = bytes[5] = std::byte{ 0xff };
    scene.pal = d2d::palette::Palette(bytes);
    scene.act_pal = scene.pal;
    const std::array<std::uint32_t, 16> words{ 6, 1, 0, 0xEEEEEEEE, 1, 1, 28, 0, 16, 32, 0, 0, 0, 0, 0, 0xEEEEEEEE };
    scene.automap_cels = d2d::dc6::Sprite(std::as_bytes(std::span(words)));
    scene.automap_cels_small = d2d::dc6::Sprite(std::as_bytes(std::span(words)));
    scene.font_tiny = stand_in_font();
}

// A case line's player kind (tools/emu/automap_marks.py), who it is and whether it's dead.
struct PlayerKind { std::string_view name; d2d::rules::AutomapPlayer who; bool dead; };
constexpr PlayerKind kPlayers[]{ { "self", d2d::rules::AutomapPlayer::self, false },
    { "selfdying", d2d::rules::AutomapPlayer::self, true }, { "mate", d2d::rules::AutomapPlayer::mate, false },
    { "stranger", d2d::rules::AutomapPlayer::stranger, false }, { "deadstranger", d2d::rules::AutomapPlayer::stranger, true },
    { "corpse", d2d::rules::AutomapPlayer::corpse, true } };

// The mark colour a case line's kind of unit has in game.exe (FUN_00459bc0); d2d's session picks its own.
int colour_of(std::string_view kind) {
    constexpr std::pair<std::string_view, int> kKinds[]{ { "mate", 13 }, { "stranger", 11 }, { "deadstranger", 11 },
                                                          { "corpse", 12 }, { "npc", 16 }, { "pet", 14 }, { "portal", 18 } };
    for (const auto& [name, colour] : kKinds)
        if (kind == name) return colour;
    return -1;
}

// d2d's mark pixels and names for a case line.
Picture drawn(const Scene& scene, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, width = 0, height = 0, mini = 0, side = 0, left = 0, portraits = 0, party = 0, names = 0, client_x = 0, client_y = 0;
    std::string units;
    if (!(fields >> seq) || !d2d::test::read_in(fields, width, 640, 800) || !d2d::test::read_in(fields, height, 480, 600)
        || !d2d::test::read_in(fields, mini, 0, 1) || !(fields >> side >> left >> portraits >> party >> names >> client_x >> client_y >> units))
        throw std::invalid_argument("a malformed case line: " + line);
    g_ui_screen = { width, height, width == 800 };
    Automap automap;
    automap.open = true;
    automap.mini = mini;
    automap.panel_side = side;
    automap.left = left != 0;
    automap.portraits = portraits != 0;
    const auto cell_x = [](int x, int y) { return float(y) / 80 + float(x) / 160; };
    const auto cell_y = [](int x, int y) { return float(y) / 80 - float(x) / 160; };
    std::istringstream list(units);
    for (std::string unit; std::getline(list, unit, ';');) {
        const auto colon = unit.find(':');
        int x = 0, y = 0;
        if (colon == std::string::npos || std::sscanf(unit.c_str() + colon + 1, "%d,%d", &x, &y) != 2)
            throw std::invalid_argument("a malformed unit: " + line);
        const auto kind = std::string_view(unit).substr(0, colon);
        const auto* player = std::ranges::find(kPlayers, kind, &PlayerKind::name);
        const auto shows = player == std::end(kPlayers) ? d2d::rules::AutomapPlayerMark{ true, 0 }
                                                        : d2d::rules::automap_player_mark(player->who, player->dead, party != 0, names != 0);
        if (player != std::end(kPlayers) && player->who == d2d::rules::AutomapPlayer::self) {
            automap.self_shown = shows.shown;                    // draw_automap adds your own
            continue;
        }
        if (!shows.shown) continue;
        const int colour = colour_of(kind);
        if (colour < 0) throw std::invalid_argument("an unknown unit: " + line);
        const auto& rgb = kColours[std::size_t(colour - kFirstColour)];
        // The names game.exe's hooks give: "Ann" a player's, "Akara" an NPC's.
        Automap::Mark mark{ cell_x(x, y), cell_y(x, y), { rgb[0], rgb[1], rgb[2] }, {}, {} };
        const int text_colour = kind == "npc" && names != 0 ? 4 : shows.name_colour;
        if (text_colour != 0) {
            const auto& text = kTextColours[std::size_t(text_colour)];
            mark.name = kind == "npc" ? "Akara" : "Ann";
            mark.name_rgb = { std::uint8_t(text[0]), std::uint8_t(text[1]), std::uint8_t(text[2]) };
        }
        automap.marks.push_back(std::move(mark));
    }
    DrawList draws;
    draw_automap(Canvas(draws, width), scene, automap, cell_x(client_x, client_y), cell_y(client_x, client_y));
    Picture out;
    for (const auto& draw : draws.draws) {
        if (draw.pixels) {
            for (std::uint32_t code = 0; code < 256; ++code)
                if (draw.pixels == scene.font_tiny.sheet().frame(0, code).pixels.data()) {
                    const auto tinted = (*draw.palettes)[1];
                    out.letters.push_back({ char(code), draw.left, draw.top, { tinted.r, tinted.g, tinted.b } });
                }
            continue;
        }
        int colour = 0;
        for (std::size_t at = 0; at < kColours.size(); ++at)
            if (draw.colour.r == kColours[at][0] && draw.colour.g == kColours[at][1] && draw.colour.b == kColours[at][2])
                colour = kFirstColour + int(at);
        for (int y = draw.top; y < draw.top + draw.height; ++y)
            for (int x = draw.left; x < draw.left + draw.width; ++x) out.pixels[{ x, y }] = colour;
    }
    return out;
}

// game.exe's answer: its marks (`m:colour,x,y`) as pixels, the 0x6d6638 shape doubled, and its names
// (`n:text,colour,x,y`: the left and the baseline) as letters.
Picture expected(const std::string& answer) {
    Picture out;
    std::istringstream fields(answer);
    for (std::string field; fields >> field;) {
        if (field.starts_with("n:")) {
            const auto comma = field.find(',');
            int text_colour = 0, left = 0, baseline = 0;
            if (comma == std::string::npos || std::sscanf(field.c_str() + comma + 1, "%d,%d,%d", &text_colour, &left, &baseline) != 3
                || text_colour < 0 || text_colour >= int(kTextColours.size()))
                throw std::invalid_argument("a malformed name: " + answer);
            for (std::size_t at = 2; at < comma; ++at)
                out.letters.push_back({ field[at], left + int(at - 2) * 8, baseline - 9, kTextColours[std::size_t(text_colour)] });
            continue;
        }
        int colour = 0, mark_x = 0, mark_y = 0;
        if (std::sscanf(field.c_str(), "m:%d,%d,%d", &colour, &mark_x, &mark_y) != 3) continue;
        for (int i = 0; i + 1 < 13; ++i) {
            int x = mark_x + kMark[i][0] * 2, y = mark_y + kMark[i][1] * 2;
            const int end_x = mark_x + kMark[i + 1][0] * 2, end_y = mark_y + kMark[i + 1][1] * 2;
            const int dx = std::abs(end_x - x), dy = -std::abs(end_y - y), step_x = x < end_x ? 1 : -1, step_y = y < end_y ? 1 : -1;
            for (int err = dx + dy;;) {
                out.pixels[{ x, y }] = colour;
                if (x == end_x && y == end_y) break;
                const int twice = 2 * err;
                if (twice >= dy) { err += dy; x += step_x; }
                if (twice <= dx) { err += dx; y += step_y; }
            }
        }
    }
    return out;
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "automap_marks_cases.inc"
};

}  // namespace

// The pixels on the case's screen (the case line's W and H): a mark at the box's edge pokes past it.
Picture on_screen(Picture picture, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, width = 0, height = 0;
    if (!(fields >> seq >> width >> height)) throw std::invalid_argument("a malformed case line: " + line);
    std::erase_if(picture.pixels, [&](const auto& pixel) {
        const auto [column, row] = pixel.first;
        return column < 0 || column >= width || row < 0 || row >= height;
    });
    std::erase_if(picture.letters, [&](const Letter& letter) {   // a glyph is 8 x 10
        return letter.left <= -8 || letter.left >= width || letter.top <= -10 || letter.top >= height;
    });
    return picture;
}

// game.exe's frozen marks and names.
int main() try {
    const auto scene = std::make_unique<Scene>();
    load(*scene);
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (on_screen(drawn(*scene, oracle_case.line), oracle_case.line) != on_screen(expected(oracle_case.expect), oracle_case.line) && ++wrong <= 5)
            std::fprintf(stderr, "automap marks: '%s': game.exe '%s'\n", oracle_case.line, oracle_case.expect);
    assert(wrong == 0);
    std::puts("OK: the automap's marks and names (FUN_0045a860, FUN_0045a7f0, FUN_0045a760)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_automap_marks: %s\n", error.what());
    return 1;
}
