// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <text_units.hpp>

#include <algorithm>
#include <cstddef>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::font {

struct TextBoxRow {
    std::string text;
    int x{};
    int baseline{};
};

// Latin kind-4 text boxes: FUN_004fc9b0 / FUN_004fcda0 add and wrap
// rows; FUN_004fbf30 places them. Baselines use the original bottom anchor.
// `texts`: one FUN_004fc9b0 each, in order. `flags` is the record's +0x2c
// (control +0x5c): 2 centres a row, else it starts at x + margin_x;
// 0x20 skips wrapping.
inline constexpr int kTextBoxCentre = 2, kTextBoxNoWrap = 0x20;

// The space under a row (FUN_004fb5a0, tools/emu/textbox_row_spacing.py) by the language and the font's own height; the
// character list's (its rows made under FUN_004fb590's flag) has its own, and takes -7 for Korean and -2 for the
// languages 6, 9 and 10 besides (FUN_004380f0 -> FUN_004fb740).
constexpr int text_row_space(int language, int font_height, bool character_list = false) {
    constexpr int kKorean = 7, kChinese = 9;
    if (character_list && language == kChinese) return 3 - 2;
    if (character_list && (language == 6 || language == 10)) return -2;
    const int space = language != kKorean && language != kChinese ? 4 : font_height > 13 ? 8 : font_height > 7 ? 7 : 6;
    return character_list && language == kKorean ? space - 7 : space;
}

template<class Measure>
auto text_box_rows(const std::vector<std::string_view>& texts, int x, int bottom, int width, int height,
                   int font_height, Measure measure, int margin_x = 0, int margin_y = 0,
                   int spacing = 4, int flags = kTextBoxCentre) -> std::vector<TextBoxRow> {
    std::vector<std::string_view> pending(texts.rbegin(), texts.rend());
    std::vector<std::string_view> lines;
    std::vector<TextBoxRow> rows;
    const int available_width = width - 2 * margin_x;
    const int pitch = font_height + spacing;
    int remaining_height = height - 2 * margin_y;
    int baseline = bottom - height + margin_y + font_height;
    while (!pending.empty()) {
        auto line = pending.back();
        pending.pop_back();
        const auto first = line.find_first_not_of(" \t\n\r\v\f");
        line = first == std::string_view::npos ? std::string_view{} : line.substr(first);
        // FUN_004fbee0: a row that isn't wrapped keeps the units whose width is under the box's whole width.
        if ((flags & kTextBoxNoWrap) != 0) {
            std::size_t kept = 0;
            for (std::size_t index = 0; index < line.size(); kept = index) {
                index += d2d::tbl::unit_at(line, index).length;
                if (measure(line.substr(0, index)) >= width) break;
            }
            line = line.substr(0, kept);
        }
        if ((flags & kTextBoxNoWrap) == 0 && measure(line) >= available_width && !line.empty()) {
            std::size_t last_space = std::string_view::npos;
            std::size_t cut = line.size();
            // Unit by unit (tbl text_units.hpp): a cut never splits one.
            for (std::size_t index = 0; index < line.size();) {
                const std::size_t next = index + d2d::tbl::unit_at(line, index).length;
                if (line[index] == ' ') last_space = index;
                if (measure(line.substr(0, next)) >= available_width) {
                    cut = last_space == std::string_view::npos ? index : last_space;
                    break;
                }
                index = next;
            }
            // The original recurses without progress if even the first glyph
            // cannot fit. Keep one glyph in that case instead of hanging.
            if (cut == 0) cut = d2d::tbl::unit_at(line, 0).length;
            if (cut < line.size()) {
                pending.push_back(line.substr(cut));
                pending.push_back(line.substr(0, cut));
                continue;
            }
        }
        lines.push_back(line);
    }
    // FUN_004fbab0 / FUN_004fc9b0 keep the newest rows visible when
    // appending overflows a static box with no scrollbar.
    const int capacity = pitch > 0 ? std::max(1, (remaining_height - pitch) / pitch + 1) : 1;
    const auto first_row = lines.size() > std::size_t(capacity) ? lines.size() - std::size_t(capacity) : 0;
    for (auto index = first_row; index < lines.size(); ++index) {
        const auto line = lines[index];
        const int row_x = (flags & kTextBoxCentre) != 0 ? x + std::max(0, (width - measure(line)) / 2) : x + margin_x;
        rows.push_back({ std::string(line), row_x, baseline });
        remaining_height -= pitch;
        if (pitch <= 0 || pitch > remaining_height) break;
        baseline += pitch;
    }
    return rows;
}
template<class Measure>
auto text_box_rows(std::string_view text, int x, int bottom, int width, int height,
                   int font_height, Measure measure, int margin_x = 0, int margin_y = 0,
                   int spacing = 4, int flags = kTextBoxCentre) -> std::vector<TextBoxRow> {
    return text_box_rows(std::vector<std::string_view>{ text }, x, bottom, width, height, font_height, measure, margin_x, margin_y, spacing, flags);
}

} // namespace d2d::font
