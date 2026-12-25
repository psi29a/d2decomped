// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for items/items.hpp: the hover text of items, game.exe's coloured text.
#include "items/items.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include <colour_text.hpp>
#include <font.hpp>
#include <language.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

int draw_colour_text(std::vector<std::uint8_t>& target, int target_width, const Scene& scene, int x, int y, std::string_view text, int colour,
                     bool baseline, const std::array<std::uint8_t, 3>* lead_tint, const d2d::font::Font* font) {
    const auto& glyphs = font ? *font : scene.font;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    bool lead = true;
    for (const auto& line : d2d::tbl::colour_lines(text, colour))
        for (const auto& run : line) {
            const bool tinted = lead && lead_tint;
            lead = false;
            if (run.text.empty()) continue;
            const std::size_t index = std::size_t(run.colour - d2d::tbl::kLowestColour);
            const bool shifted = !tinted && run.colour >= d2d::tbl::kLowestColour && run.colour <= d2d::tbl::kHighestColour
                              && !scene.act_colours[index].entries().empty();
            const auto& run_pal = shifted ? scene.act_colours[index] : pal;
            const auto tint = tinted ? *lead_tint : shifted ? std::array<std::uint8_t, 3>{ 255, 255, 255 } : d2d::game::text_rgb(run.colour);
            x = baseline ? glyphs.draw_tinted_baseline(target, std::uint32_t(target_width), std::uint32_t(ui_height()), run_pal, x, y, run.text, tint[0], tint[1], tint[2])
                         : glyphs.draw_tinted(target, std::uint32_t(target_width), std::uint32_t(ui_height()), run_pal, x, y, run.text, tint[0], tint[1], tint[2]);
        }
    return x;
}

namespace {

// A hover text laid out: its rows, their font and the size they take.
struct HoverLayout { std::vector<TextLine> lines; const d2d::font::Font* font = nullptr; int width = 0, height = 0; };

HoverLayout hover_layout(const Scene& scene, const std::vector<TextLine>& given) {
    // A line break in a given line is a row of its own: game.exe's text, each
    // line above the last (game::text_lines, FUN_00501a80).
    std::vector<TextLine> lines;
    for (const auto& line : given) {
        if (line.text.find('\n') == std::string::npos) { lines.push_back(line); continue; }
        for (auto& row : d2d::game::text_lines(line.text, line.colour)) lines.push_back(std::move(row));
    }
    if (lines.empty()) return {};
    // FUN_00503000: while the text is taller than the screen less 10
    // (FUN_005019c0: the font's byte 10 x DAT_0072e004 / 10 a line), Font16
    // gives way to Font8 (font 0), and that to Font6 (font 6).
    const auto line_height = [&](const d2d::font::Font& font) {
        return font.tbl_height() * d2d::game::language_font_scales(scene.language).line / 10;
    };
    const d2d::font::Font* font = &scene.font;
    for (const d2d::font::Font* smaller : { &scene.font_small, &scene.font_tiny })
        if (line_height(*font) * int(lines.size()) > ui_height() - 10 && smaller->tbl_height() > 0) font = smaller;
    int width = 0;
    for (const auto& line : lines) width = std::max(width, font->measure(line.text));
    const int height = line_height(*font) * int(lines.size());
    return { std::move(lines), font, width, height };
}

}  // namespace

std::pair<int, int> hover_text_size(const Scene& scene, const std::vector<TextLine>& lines) {
    const auto laid = hover_layout(scene, lines);
    return { laid.width + 4, laid.height + 4 };
}

void draw_hover_text(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<TextLine>& given,
                     int left, int right, int top, int bottom) {
    const auto laid = hover_layout(scene, given);
    const auto& [lines, font, width, height] = laid;
    if (lines.empty()) return;
    const auto scales = d2d::game::language_font_scales(scene.language);
    const int pitch = font->tbl_height() * scales.pitch / 10;
    const int lift = font->tbl_height() * scales.lift / 10;
    int box_x = std::clamp((left + right) / 2 - width / 2 - 2, 0, std::max(0, ui_width() - width - 4));
    int box_y = bottom - height - 2;
    if (box_y < 0) box_y = std::min(top, ui_height() - height - 4);
    for (int y = std::max(0, box_y); y < std::min(ui_height(), box_y + height + 4); ++y)
        for (int x = box_x; x < std::min(ui_width(), box_x + width + 4); ++x) {
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4];
            pixel[0] = std::uint8_t(pixel[0] / 4); pixel[1] = std::uint8_t(pixel[1] / 4); pixel[2] = std::uint8_t(pixel[2] / 4);
        }
    // FUN_00503000 lifts the last line from the box bottom. FUN_00501a80
    // lays the preceding lines above it at the language's line-break pitch.
    int y = glyph_top(*font, box_y + height + 2 - lift) - pitch * (int(lines.size()) - 1);
    for (const auto& line : lines) {
        const int line_width = font->measure(line.text);
        const int x = box_x + 2 + (width - line_width) / 2;
        draw_colour_text(framebuffer, ui_width(), scene, x, y, line.text, line.colour, false, nullptr, font);
        y += pitch;
    }
}

void draw_hover_lines(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<TextLine>& lines, const std::array<int, 4>& box) {
    const auto [left, top, right, bottom] = box;
    for (int y = std::max(0, top); y < std::min(ui_height(), bottom); ++y)
        for (int x = std::max(0, left); x < std::min(ui_width(), right); ++x) {
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4];
            pixel[0] = std::uint8_t(pixel[0] / 4); pixel[1] = std::uint8_t(pixel[1] / 4); pixel[2] = std::uint8_t(pixel[2] / 4);
        }
    // A line break drops the font's height x DAT_0072e000 / 10 (FUN_00501a80): 16 for Font16 in the Latin languages.
    const int pitch = scene.font.tbl_height() * d2d::game::language_font_scales(scene.language).pitch / 10;
    int y = top;
    for (const auto& line : lines) {
        const int x = left + (right - left - scene.font.measure(line.text)) / 2;
        draw_colour_text(framebuffer, ui_width(), scene, x, y, line.text, line.colour);
        y += pitch;
    }
}

}  // namespace d2d::client
