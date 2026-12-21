// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: tbl
// FUN_00527790, FUN_00527d50 and FUN_00526320. Stock cases in unicode_kamap.py.
#include <font_map.hpp>
#include <tbl.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <span>

int main() try {
    using d2d::tbl::FontMap;
    constexpr unsigned char map_bytes[] = {
        'K', 'A', 'M', 'A', 'P', '\n', 'T', 0x1a, 0, 0, 0, 0,
        1, 0, 1, 0x30, 0x39, 0x41, 0, 0x41, 0, 0, 0,
    };
    const auto bytes = std::as_bytes(std::span(map_bytes));
    for (std::size_t length = 0; length < bytes.size(); ++length)
        assert(!FontMap::read(bytes.first(length)));
    const auto parsed = FontMap::read(bytes);
    assert(parsed);
    assert(parsed->count(std::as_bytes(std::span("1234", 4))) == 4);
    assert(parsed->count(std::as_bytes(std::span("ABCD", 4))) == 2);
    assert(parsed->count(std::as_bytes(std::span("A", 1))) == 1);

    // One TBL node, ID 0 (an id within the header's count), key "k", value "ABCD".
    constexpr unsigned char table_bytes[] = {
        0, 0, 1, 0, 1, 0, 0, 0, 1, 40, 0, 0, 0, 0, 0, 0, 0, 47, 0, 0, 0,
        0, 0,
        1, 0, 0, 0, 0, 0, 0, 40, 0, 0, 0, 42, 0, 0, 0, 5, 0,
        'k', 0, 'A', 'B', 'C', 'D', 0,
    };
    const auto table = std::as_bytes(std::span(table_bytes));
    assert(d2d::tbl::Table(table).get("k") == u"ABCD");
    const d2d::tbl::Table localized(table, &*parsed);
    assert(localized.get("k") == u"AB");
    assert(localized.get(0) == u"AB");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
