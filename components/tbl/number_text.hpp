// SPDX-License-Identifier: GPL-3.0-or-later
// game.exe's number formatters (StrTable.cpp): digits grouped by commas.
#pragma once

#include <cstdint>
#include <string>

namespace d2d::tbl {

// A signed value with a comma after each group of three digits; "*" (after
// the sign) when the text and its terminator don't fit in `capacity` units.
std::string format_int_commas(int value, int capacity = 0x80);

// The same for an unsigned value: "*" when it doesn't fit.
std::string format_uint_commas(std::uint32_t value, int capacity = 0x80);

}  // namespace d2d::tbl
