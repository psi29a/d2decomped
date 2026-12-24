// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: tbl
// A player's name on their things in each language's order (FUN_005272b0, tools/emu/label_compose.py), and the font a
// name takes by its length (0x49a5b3).

#include <label.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>

int main() try {
    using d2d::tbl::NameFont;
    using d2d::tbl::owner_label;
    assert(owner_label("Bob", "Sword", 0) == "Bob's Sword" && owner_label("Bess", "Sword", 0) == "Bess' Sword");
    assert(owner_label("BESS", "Sword", 12) == "BESS's Sword");                       // the set is lower case
    assert(owner_label("Bob", "Espada", 1) == "Espada de Bob");
    assert(owner_label("Bob", "Schwert", 2) == "Bobs Schwert" && owner_label("Moritz", "Schwert", 2) == "Moritz' Schwert");
    assert(owner_label("Max", "Schwert", 2) == "Maxs Schwert");
    assert(owner_label("Bob", "Epee", 3) == "Epee de Bob" && owner_label("anna", "Epee", 3) == "Epee d'anna" && owner_label("Anna", "Epee", 3) == "Epee de Anna");
    assert(owner_label("Bob", "Spada", 5) == "Spada di Bob" && owner_label("Bob", "Miecz", 10) == "Miecz(Bob) ");
    for (const int other : { 4, 6, 11, 13, -1 }) assert(owner_label("Bob", "Sword", other) == "(Bob) Sword");
    assert(owner_label("", "Sword", 0) == "'s Sword");
    assert(owner_label(std::string(500, 'a'), std::string(7, 'b'), 1).size() == 511);   // 500 + 7 + 5 = 0x200 fits
    assert(owner_label(std::string(500, 'a'), std::string(8, 'b'), 1) == std::string(8, 'b'));
    const auto font = d2d::tbl::name_font;
    assert(font("Abcdefghij") == NameFont::font16 && font("Abcdefghijk") == NameFont::font8 && font("Abcdefghijkl") == NameFont::font8
           && font("Abcdefghijklm") == NameFont::font6);
    assert(font("\xc3\x84" "bcdefgh\xc3\xb6j") == NameFont::font16);                    // ten letters, twelve bytes
    std::puts("OK: owner labels and name fonts");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_owner_label: %s\n", error.what());
    return 1;
}
