// SPDX-License-Identifier: GPL-3.0-or-later
#include "label.hpp"

#include "text_units.hpp"

#include <cstddef>
#include <string>
#include <string_view>

namespace d2d::tbl {

// The byte table at 0x527644 sends ids 0..12 to seven orders, any other to the last. The sets the name's end or start is
// looked up in are lower case ("s", "sz", "aeiou": FUN_005271a0, FUN_00527090), so BESS gives BESS's. Two names that
// don't fit 0x200 units leave `thing` alone. tools/emu/label_compose.py.
auto owner_label(std::string_view owner, std::string_view thing, int language) -> std::string {
    const std::string who{ owner };
    std::string what{ thing };
    if (text_units(owner).size() + text_units(thing).size() + 5 > 0x200) return what;
    const auto ends_in = [&](std::string_view set) { return !owner.empty() && set.contains(owner.back()); };
    const auto starts_in = [&](std::string_view set) { return !owner.empty() && set.contains(owner.front()); };
    switch (language) {
    case 0: case 12: return who + (ends_in("s") ? "' " : "'s ") + what;
    case 1: return what + " de " + who;
    case 2: return who + (ends_in("sz") ? "' " : "s ") + what;
    case 3: return what + (starts_in("aeiou") ? " d'" : " de ") + who;
    case 5: return what + " di " + who;
    case 10: return what + "(" + who + ") ";
    default: return "(" + who + ") " + what;
    }
}

// FUN_005262a0 counts UTF-8's characters, a byte that starts none passed over (FUN_00526200).
auto name_font(std::string_view name) -> NameFont {
    std::size_t characters = 0;
    for (std::size_t offset = 0; offset < name.size();) {
        const auto [unit, length] = unit_at(name, offset);
        if (length > 1 || unit < 0x80) ++characters;
        offset += length;
    }
    return characters + 1 <= 0xb ? NameFont::font16 : characters + 1 < 0xe ? NameFont::font8 : NameFont::font6;
}

}  // namespace d2d::tbl
