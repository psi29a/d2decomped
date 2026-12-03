// SPDX-License-Identifier: GPL-3.0-or-later
// game.exe's text rules (Src/D2WinFont.cpp): colour codes, line breaks,
// widths. d2d's text is UTF-8 of game.exe's 16-bit units (text_units.hpp).
#pragma once

#include <text_units.hpp>

#include <cstddef>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::tbl {

// The text colours a code can give: 0..12 are the PL2's text colours
// (0 no colour table at all), below 0 the renderer's earlier tables.
inline constexpr int kLowestColour = -47;   // unit 1 (the lowest after a "\xffc")
inline constexpr int kHighestColour = 12;

// "\xffc" and the unit '0' + `colour`: switches the colour of what follows.
std::string colour_code(int colour);

// One line's pieces in their colours, in order.
struct ColourRun {
    std::string_view text;
    int colour = 0;
};

// `text` as FUN_00501a80 draws it, starting in `colour`: a unit 0xff
// followed by 'c' is a code, the unit after it minus '0' the new colour
// (a signed compare at 0x501b40: 13 and up is 0, below 0 stays); with no
// unit after the 'c' the colour is 0 and the walk ends. Any other 0xff is a
// glyph. A line feed starts the next line; the colour carries on. Lines in
// the string's order (game.exe draws each one above the last). A run can be
// empty: each line's last run has the colour it ends in.
std::vector<std::vector<ColourRun>> colour_lines(std::string_view text, int colour);

// The colour `text` ends in, starting in `colour`.
int end_colour(std::string_view text, int colour);

// `text` without its colour codes, as it reads.
std::string plain_text(std::string_view text);

// A line's width as FUN_00501910 measures it (FUN_00501840 the widest of
// several): the glyphs' advances, `glyph_width(unit)`. A unit 0xff takes
// itself and the next two, and adds no width unless the next one is 'm'
// or 'M' (FUN_00526610 against 0x8426dc, "m", set at 0x502eb7, through the
// upper-case table 0x730578), which adds an 'm'. Up to the first line feed.
template <class GlyphWidth>
int line_width(std::string_view text, GlyphWidth&& glyph_width) {
    const std::u16string units = text_units(text);
    int width = 0;
    for (std::size_t index = 0; index < units.size(); ++index) {
        const char16_t unit = units[index];
        if (unit == u'\n') break;
        if (unit == 0xff) {
            const char16_t next = index + 1 < units.size() ? units[index + 1] : u'\0';
            if (next == u'm' || next == u'M') width += glyph_width(u'm');
            index += 2;
            continue;
        }
        width += glyph_width(unit);
    }
    return width;
}

// The widest line's width (FUN_00501840: line_width's rule for each line).
template <class GlyphWidth>
int text_width(std::string_view text, GlyphWidth&& glyph_width) {
    int widest = 0;
    for (std::size_t start = 0;;) {
        const std::size_t end = text.find('\n', start);
        const int width = line_width(text.substr(start, end == std::string_view::npos ? std::string_view::npos : end - start), glyph_width);
        if (width > widest) widest = width;
        if (end == std::string_view::npos) return widest;
        start = end + 1;
    }
}

// Calls `visit(unit)` for each unit FUN_00501a80 draws as a glyph: all
// but the colour codes (colour_lines' rule).
template <class Visit>
void for_each_drawn_unit(std::string_view text, Visit&& visit) {
    for (const auto& line : colour_lines(text, 0)) {
        for (const auto& run : line) for_each_unit(run.text, visit);
    }
}

}  // namespace d2d::tbl
