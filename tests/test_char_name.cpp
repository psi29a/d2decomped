// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// The create screen's name input callback against game.exe (char_name_cases.inc, tools/emu/char_name.py):
// FUN_00430590 on names of 0..15 letters with no mark, one or two, and every printable letter typed;
// d2s::character_name_allows agrees on each.
#include <character_name.hpp>

#include <cstdio>
#include <exception>
#include <string_view>

namespace {

struct NameCase { std::string_view name; char letter; int allowed; };

constexpr NameCase kCases[] = {
#include "char_name_cases.inc"
};

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& [name, letter, allowed] : kCases) {
        if (d2d::d2s::character_name_allows(name, letter) != (allowed != 0)) {
            std::fprintf(stderr, "\"%.*s\" + '%c': d2d %d, game.exe %d\n", int(name.size()), name.data(), letter, int(!allowed), allowed);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d typed letters as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_char_name: %s\n", error.what());
    return 1;
}
