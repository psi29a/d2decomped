// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: tbl
// game.exe's comma formatters (FUN_00525fb0, format-int-commas.md, with the
// cases tools/emu/format_int_commas.py runs against stock; FUN_00525350).
#include <number_text.hpp>

#include <cassert>
#include <climits>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::tbl::format_int_commas;
    assert(format_int_commas(0) == "0");
    assert(format_int_commas(-7) == "-7");
    assert(format_int_commas(123) == "123");
    assert(format_int_commas(1234) == "1,234");
    assert(format_int_commas(-123456) == "-123,456");
    assert(format_int_commas(1234567) == "1,234,567");
    assert(format_int_commas(INT_MAX) == "2,147,483,647");
    assert(format_int_commas(INT_MIN) == "--2,147,483,648");   // the converter's own '-' grouped as a digit
    assert(format_int_commas(5, 3) == "5");
    assert(format_int_commas(-5, 3) == "-*");                  // the sign's unit leaves no room
    assert(format_int_commas(12345, 7) == "*");                // six units and the terminator need 8
    assert(format_int_commas(12345, 8) == "12,345");

    // FUN_00525350, unsigned (tbl-strings.md): 0xffffffff is 4,294,967,295.
    using d2d::tbl::format_uint_commas;
    assert(format_uint_commas(0) == "0");
    assert(format_uint_commas(999) == "999");
    assert(format_uint_commas(3520485254U) == "3,520,485,254");
    assert(format_uint_commas(0xffffffffU) == "4,294,967,295");
    assert(format_uint_commas(12345, 7) == "*");
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_number_text: %s\n", error.what());
    return 1;
}
