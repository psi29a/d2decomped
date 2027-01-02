// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's text is UTF-8 of game.exe's 16-bit units (its strings are wchar:
// the tables decode to them, FUN_00526100, and the fonts look glyphs up by
// them, FUN_00501690). Each unit is one to three bytes. Reading is
// lenient: a byte that doesn't start a whole sequence is its own unit
// (Latin-1), so a save's or a mod's raw byte still shows.
#pragma once

#include <cstddef>
#include <string>
#include <string_view>

namespace d2d::tbl {

// The unit at byte `offset` and how many bytes it takes (at least 1).
struct TextUnit {
    char16_t unit{};
    std::size_t length{ 1 };
};

constexpr TextUnit unit_at(std::string_view text, std::size_t offset) {
    const auto byte = [&](std::size_t index) { return static_cast<unsigned char>(text[index]); };
    const auto follows = [&](std::size_t index) { return index < text.size() && (byte(index) & 0xc0) == 0x80; };
    const unsigned first = byte(offset);
    if (first >= 0xc2 && first <= 0xdf && follows(offset + 1))
        return { char16_t((first & 0x1f) << 6 | (byte(offset + 1) & 0x3f)), 2 };
    if (first >= 0xe0 && first <= 0xef && follows(offset + 1) && follows(offset + 2)) {
        const unsigned code = (first & 0x0f) << 12 | (byte(offset + 1) & 0x3f) << 6 | (byte(offset + 2) & 0x3f);
        if (code >= 0x800) return { char16_t(code), 3 };
    }
    return { char16_t(first), 1 };
}

// Calls `visit(unit)` for each unit of `text`, in order.
template <class Visit>
constexpr void for_each_unit(std::string_view text, Visit&& visit) {
    for (std::size_t offset = 0; offset < text.size();) {
        const auto [unit, length] = unit_at(text, offset);
        visit(unit);
        offset += length;
    }
}

std::u16string text_units(std::string_view text);

// One unit as game.exe writes it (FUN_00526190, its table at 0x7309b8): one
// byte under 0x80, two under 0x800, else three (tools/emu/utf8_encode.py).
void append_unit(std::string& text, char16_t unit);

std::string units_text(std::u16string_view units);

// The bytes of `text`'s first `count` units (all of it when it has fewer).
constexpr std::string_view first_units(std::string_view text, std::size_t count) {
    std::size_t offset = 0;
    for (; count > 0 && offset < text.size(); --count) offset += unit_at(text, offset).length;
    return text.substr(0, offset);
}

// The bytes of `text`'s first whole units that fit in `bytes`: a cut to a
// byte budget (a packet's field) that never splits a unit.
constexpr std::string_view units_within(std::string_view text, std::size_t bytes) {
    std::size_t offset = 0;
    while (offset < text.size()) {
        const std::size_t next = offset + unit_at(text, offset).length;
        if (next > bytes) break;
        offset = next;
    }
    return text.substr(0, offset);
}

constexpr std::size_t unit_count(std::string_view text) {
    std::size_t count = 0;
    for_each_unit(text, [&](char16_t) { ++count; });
    return count;
}

// Drops `text`'s last unit (a backspace in an edit box).
void pop_unit(std::string& text);

// The colour code's lead unit (0xff, then 'c' and a digit), in d2d's text.
inline constexpr std::string_view kColourLead = "\xc3\xbf";

}  // namespace d2d::tbl
