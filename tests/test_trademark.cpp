// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The trademark screen's ten seconds and its year.
#include <frontend/title_rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::client::trademark_done;
    using d2d::client::trademark_years;
    assert(!trademark_done(0, 9'999) && trademark_done(0, 10'000));
    assert(!trademark_done(999, 9'999) && trademark_done(999, 10'000) && !trademark_done(1'000, 10'999));
    assert(trademark_years("(c) 2001 Made Up, 2001", "2001") == "(c) 2000 - 2016 Made Up, 2001");
    assert(trademark_years("(c) Made Up", "2001") == "(c) Made Up");
    std::puts("test_trademark: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_trademark: %s\n", error.what());
    return 1;
}
