// SPDX-License-Identifier: GPL-3.0-or-later
#include "number_text.hpp"

#include <cstddef>
#include <cstdint>
#include <limits>
#include <string>

namespace d2d::tbl {

// FUN_00525fb0 (format-int-commas.md; its one caller the Hireling screen,
// FUN_0048a990, with capacity 0x80). A negative value writes '-' and takes
// a unit off the capacity, then the signed converter (FUN_00687605) runs on
// the negated value: INT_MIN stays negative, so its text keeps a second
// '-', grouped as a digit ("--2,147,483,648"). The digits plus (n - 1) / 3
// commas must stay below the capacity less one (0x52604b), else the "*" at
// 0x6d5830 goes at the cursor. A capacity of 2 or less is fatal (0x4b9);
// every caller passes 0x80.
namespace {

// The digits with a comma after each group of three from the right, or "*"
// when they and the commas reach `capacity` less one.
std::string grouped(const std::string& digits, int capacity) {
    const auto count = static_cast<int>(digits.size());
    if (count + (count - 1) / 3 >= capacity - 1) return "*";
    std::string text;
    for (int index = 0; index < count; ++index) {
        if (index > 0 && (count - index) % 3 == 0) text.push_back(',');
        text.push_back(digits[static_cast<std::size_t>(index)]);
    }
    return text;
}

}  // namespace

std::string format_int_commas(int value, int capacity) {
    std::string text;
    long long magnitude = value;
    if (value < 0) {
        text.push_back('-');
        --capacity;
        magnitude = value == std::numeric_limits<int>::min() ? magnitude : -magnitude;
    }
    return text + grouped(std::to_string(magnitude), capacity);
}

// FUN_00525350 (tbl-strings.md "Number formatting"; its one caller the
// character panel, FUN_004a7d00, for experience and the next level's with
// capacity 0x80): the unsigned converter, then the same grouping and
// fallback. A capacity of 2 or less is fatal (0x4ed).
std::string format_uint_commas(std::uint32_t value, int capacity) { return grouped(std::to_string(value), capacity); }

}  // namespace d2d::tbl
