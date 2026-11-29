// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// Checks case_input.hpp's bounded readers: a number in range comes back, the
// rest throw (argv) or read false (a case line).
#include <case_input.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>

namespace {

bool refused(const char* text, int low, int high) {
    try {
        static_cast<void>(d2d::test::arg_in(text, low, high));
    } catch (const std::invalid_argument&) {
        return true;
    }
    return false;
}

}  // namespace

int main() try {
    assert(d2d::test::arg_in("100000", 0, 100000) == 100000);
    assert(d2d::test::arg_in("-1", -1, 4) == -1);
    assert(d2d::test::arg_in<std::uint32_t>("0xdeadbeef") == 0xdeadbeefu);
    assert(d2d::test::arg_in<std::uint32_t>("3000000000") == 3000000000u);   // atoi's int would overflow
    assert(refused("100001", 0, 100000));
    assert(refused("-1", 0, 4));
    assert(refused("12abc", 0, 100));
    assert(refused("", 0, 100));
    assert(refused("0x", 0, 100));

    std::istringstream fields("7 999 x");
    int value = -1;
    assert(d2d::test::read_in(fields, value, 0, 10) && value == 7);
    assert(!d2d::test::read_in(fields, value, 0, 10) && value == 7);       // out of range: untouched
    assert(!d2d::test::read_in(fields, value, 0, 10) && value == 7);       // not a number
    std::puts("test_case_input: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_case_input: %s\n", error.what());
    return 1;
}
