// SPDX-License-Identifier: GPL-3.0-or-later
#include "text_units.hpp"

#include <cstddef>
#include <string>
#include <string_view>

namespace d2d::tbl {

std::u16string text_units(std::string_view text) {
    std::u16string units;
    units.reserve(text.size());
    for_each_unit(text, [&](char16_t unit) { units.push_back(unit); });
    return units;
}

void append_unit(std::string& text, char16_t unit) {
    if (unit < 0x80) {
        text.push_back(char(unit));
    } else if (unit < 0x800) {
        text.push_back(char(0xc0 | unit >> 6));
        text.push_back(char(0x80 | (unit & 0x3f)));
    } else {
        text.push_back(char(0xe0 | unit >> 12));
        text.push_back(char(0x80 | (unit >> 6 & 0x3f)));
        text.push_back(char(0x80 | (unit & 0x3f)));
    }
}

std::string units_text(std::u16string_view units) {   // 0x5263e0
    std::string text;
    text.reserve(units.size());
    for (const char16_t unit : units) append_unit(text, unit);
    return text;
}

void pop_unit(std::string& text) {
    std::size_t last = 0;
    for (std::size_t offset = 0; offset < text.size(); offset += unit_at(text, offset).length) last = offset;
    text.resize(last);
}

}  // namespace d2d::tbl
