// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The Party screen's cuts (apps/d2d/panels/party_cut.hpp) against stock 1.14d's
// FUN_0049a2c0 (a row's name) and FUN_0049a830 (a member's area), run by
// tools/emu/party_cut.py (party_cut_cases.inc) with its font: a letter c
// measures 5 + c % 9 px. Then FUN_0049c170's level digits and FUN_0049abd0's
// party-button tips, read from game.exe.
#include "panels/party_cut.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>

int main() try {
    const auto measure = [](const std::string& text) {
        int width = 0;
        for (const unsigned char letter : text) width += 5 + letter % 9;
        return width;
    };
    struct Case { int kind, in_party; const char* text; const char* drawn; };
    const Case cases[] = {
#include "party_cut_cases.inc"
    };
    for (const auto& row : cases) {
        const std::string cut = row.kind == 0 ? d2d::client::cut_party_name(row.text, row.in_party != 0, measure) : d2d::client::cut_party_area(row.text, measure);
        if (cut != row.drawn) std::fprintf(stderr, "FAIL: kind %d party %d \"%s\": d2d \"%s\", game.exe \"%s\"\n", row.kind, row.in_party, row.text, cut.c_str(), row.drawn);
        assert(cut == row.drawn);
    }
    std::printf("OK: %zu party cuts as game.exe's\n", sizeof(cases) / sizeof(cases[0]));

    // FUN_0049c170's wsprintfA("%2u") (0x49c20e): one space before 1..9.
    int failed = 0;
    struct Level { unsigned level; const char* drawn; };
    const Level levels[] = { { 1, " 1" }, { 9, " 9" }, { 10, "10" }, { 99, "99" } };
    for (const auto& row : levels) {
        const std::string digits = d2d::client::party_level_digits(row.level);
        if (digits == row.drawn) continue;
        std::fprintf(stderr, "FAIL: level %u: d2d \"%s\", game.exe \"%s\"\n", row.level, digits.c_str(), row.drawn);
        ++failed;
    }
    // FUN_0049abd0's party-button tips: states 0, 2, 4 (0x49ad01, 0x49adff,
    // 0x49ae99); 1 and 3 have none.
    struct Tip { int state; std::uint16_t first; };
    const Tip tips[] = { { 0, 0x1004 }, { 1, 0 }, { 2, 0x1006 }, { 3, 0 }, { 4, 0x1008 } };
    for (const auto& row : tips) {
        const std::uint16_t first = d2d::client::party_button_tip(row.state);
        if (first == row.first) continue;
        std::fprintf(stderr, "FAIL: button state %d: d2d tip 0x%x, game.exe 0x%x\n", row.state, unsigned(first), unsigned(row.first));
        ++failed;
    }
    if (failed != 0) return 1;
    std::printf("OK: the level's digits and the button tips as game.exe's\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_party_cut: %s\n", error.what());
    return 1;
}
