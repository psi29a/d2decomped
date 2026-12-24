// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// What OK on the creation screen comes to, in FUN_004369f0's order.
#include <frontend/create_rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::client::create_answer;
    using d2d::client::CreateAnswer;
    assert(create_answer(4999, true, true) == CreateAnswer::disk_full && create_answer(5000, true, true) == CreateAnswer::name_taken);
    assert(create_answer(5000, false, true) == CreateAnswer::warn_hardcore && create_answer(5000, false, false) == CreateAnswer::made);
    assert(create_answer(std::uint64_t{ 4 } << 32, false, false) == CreateAnswer::made);       // game.exe's 32 bits read none free
    std::puts("test_create_answer: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_create_answer: %s\n", error.what());
    return 1;
}
