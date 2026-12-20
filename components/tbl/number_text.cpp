// SPDX-License-Identifier: GPL-3.0-or-later
#include "number_text.hpp"

#include <cstddef>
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
std::string format_int_commas(int value, int capacity) {
    std::string text;
    long long magnitude = value;
    if (value < 0) {
        text.push_back('-');
        --capacity;
        magnitude = value == std::numeric_limits<int>::min() ? magnitude : -magnitude;
    }
    const std::string digits = std::to_string(magnitude);
    const auto count = static_cast<int>(digits.size());
    if (count + (count - 1) / 3 >= capacity - 1) return text + "*";
    for (int index = 0; index < count; ++index) {
        if (index > 0 && (count - index) % 3 == 0) text.push_back(',');
        text.push_back(digits[static_cast<std::size_t>(index)]);
    }
    return text;
}

}  // namespace d2d::tbl
