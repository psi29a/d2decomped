// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <optional>
#include <string_view>

namespace d2d::game {

// The install's language id (FUN_00525150): data\local\use's first byte,
// 0 when there's no file or the byte is 14 or more.
inline constexpr int language_id(std::optional<std::byte> first) {
    if (!first) return 0;
    const int id = int(*first);
    return id < 14 ? id : 0;
}

// The folder code of data\local\LNG\, UI\, video\ (FUN_00525260 mode 0,
// table 0x7303dc). Id 13 has no row: game.exe faults (bugs.md 141); ENG here.
inline constexpr std::string_view language_code(int id) {
    constexpr std::array<std::string_view, 13> kCodes{
        "ENG", "ESP", "DEU", "FRA", "POR", "ITA", "JPN", "KOR", "SIN", "CHI", "POL", "RUS", "ENG" };
    return id >= 0 && id < int(kCodes.size()) ? kCodes[std::size_t(id)] : kCodes[0];
}

// The folder of data\local\FONT\ (FUN_00502c60's DAT_00841d8c).
inline constexpr std::string_view language_font_folder(int id) {
    switch (id) {
    case 6: return "JPN";
    case 7: return "KOR";
    case 8:
    case 9: return "CHI";
    case 10: return "LATIN2";
    case 11: return "CYR";
    case 12: return "LATIN";
    default: return "Latin";
    }
}

// FontInGameChat's folder: id 12 takes it from KOR (FUN_00502c60 sets
// DAT_00841ec6; FUN_005013a0 then names DAT_006dc9d8, "KOR\\").
inline constexpr std::string_view language_chat_font_folder(int id) {
    return id == 12 ? "KOR" : language_font_folder(id);
}

// FUN_005259c0 picks the KAMAP folder independently of the glyph font.
inline constexpr std::string_view language_font_map_folder(int id) {
    switch (id) {
    case 6: return "JPN";
    case 7: return "KOR";
    case 10: return "LATIN2";
    case 11: return "CYR";
    default: return "LATIN";
    }
}

// Whether a font finds its glyphs by FUN_00501690's binary search (true)
// or LAB_00501650's index (false): FUN_00502c60 gives ids 0..5 and 12 the
// index, the rest the search; with id 12 (DAT_00841ec6) d2d_set_font
// (FUN_00502ef0) gives font 0xd, FontInGameChat (from KOR), the search.
inline constexpr bool language_glyph_search(int id, bool chat_font) {
    if (id == 12) return chat_font;
    return id >= 6;
}

// FUN_00502c60's three font numbers, in tenths of a font's height (.tbl
// byte 10): a line break's drop in FUN_00501a80 (DAT_0072e000), a line of
// FUN_005019c0's text height (DAT_0072e004), the hover box's baseline
// over its bottom in FUN_00503000 (DAT_0072e008).
struct LanguageFontScales {
    int pitch{};
    int line{};
    int lift{};
};

inline constexpr LanguageFontScales language_font_scales(int id) {
    if (id < 6) return { 16, 16, 3 };
    switch (id) {
    case 6: return { 14, 15, 5 };
    case 7: return { 16, 17, 5 };
    case 8:
    case 9: return { 14, 14, 2 };
    case 10: return { 13, 13, 3 };
    default: return { 16, 17, 3 };
    }
}

// Ids 6..9 (JPN, KOR, SIN, CHI), which some screens set a pixel higher:
// the char panel's skill names (FUN_004eda20 on records 0 and 6, 0x72d844 /
// 0x72d88c) and FUN_004e9870's first of two values (y-7, else y-6).
inline constexpr bool language_raises_text(int id) {
    return id >= 6 && id <= 9;
}

// Where FUN_0042fd10 looks when the language's own folder lacks a file.
inline constexpr std::string_view language_fallback_code(int id) {
    return id == 0 ? "CHI" : "ENG";
}

}  // namespace d2d::game
