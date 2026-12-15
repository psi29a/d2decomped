// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: components/game/gamedata
// The install's language (FUN_00525150, FUN_00525260, FUN_00502c60,
// FUN_0042fd10); tools/emu/language.py checks game.exe's side.
#include <language.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <optional>
#include <string_view>

using namespace d2d::game;

int main() try {
    // FUN_00525150: no file is 0; 14 or more is 0.
    assert(language_id(std::nullopt) == 0);
    for (int byte = 0; byte < 256; ++byte)
        assert(language_id(std::byte(byte)) == (byte < 14 ? byte : 0));

    // FUN_00525260 mode 0, table 0x7303dc; 13 has no row (game.exe faults).
    constexpr std::string_view kCodes[13] = { "ENG", "ESP", "DEU", "FRA", "POR", "ITA", "JPN",
                                              "KOR", "SIN", "CHI", "POL", "RUS", "ENG" };
    for (int id = 0; id < 13; ++id) assert(language_code(id) == kCodes[id]);
    assert(language_code(13) == "ENG");

    // FUN_00502c60's font folder, and FontInGameChat from KOR for 12.
    constexpr std::string_view kFonts[14] = { "Latin", "Latin", "Latin", "Latin", "Latin", "Latin", "JPN",
                                              "KOR", "CHI", "CHI", "LATIN2", "CYR", "LATIN", "Latin" };
    for (int id = 0; id < 14; ++id) {
        assert(language_font_folder(id) == kFonts[id]);
        assert(language_chat_font_folder(id) == (id == 12 ? "KOR" : kFonts[id]));
    }
    assert(language_font_map_folder(6) == "JPN");
    assert(language_font_map_folder(7) == "KOR");
    assert(language_font_map_folder(9) == "LATIN");
    assert(language_font_map_folder(10) == "LATIN2");
    assert(language_font_map_folder(11) == "CYR");

    // The glyph finder: LAB_00501650's index for 0..5 and 12 (but 12's FontInGameChat), FUN_00501690's
    // search for the rest (FUN_00502c60, d2d_set_font).
    for (int id = 0; id < 14; ++id) {
        assert(language_glyph_search(id, false) == (id >= 6 && id != 12));
        assert(language_glyph_search(id, true) == (id >= 6));
    }

    // FUN_00502c60's font numbers (DAT_0072e000 / 0072e004 / 0072e008).
    for (int id = 0; id < 6; ++id) {
        const auto scales = language_font_scales(id);
        assert(scales.pitch == 16 && scales.line == 16 && scales.lift == 3);
    }
    constexpr int kScales[8][3] = { { 14, 15, 5 }, { 16, 17, 5 }, { 14, 14, 2 }, { 14, 14, 2 },
                                    { 13, 13, 3 }, { 16, 17, 3 }, { 16, 17, 3 }, { 16, 17, 3 } };
    for (int id = 6; id < 14; ++id) {
        const auto scales = language_font_scales(id);
        const auto& want = kScales[id - 6];
        assert(scales.pitch == want[0] && scales.line == want[1] && scales.lift == want[2]);
    }

    // Ids 6..9 set some text a pixel higher (FUN_004eda20, FUN_004e9870).
    for (int id = 0; id < 14; ++id) assert(language_raises_text(id) == (id >= 6 && id <= 9));

    // FUN_0042fd10's second folder.
    assert(language_fallback_code(0) == "CHI");
    for (int id = 1; id < 14; ++id) assert(language_fallback_code(id) == "ENG");
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
