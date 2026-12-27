// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// FUN_0062e9e0: game.exe's ItemTypes always-magic answer drives d2d's
// made_quality branch (the frozen cases come from tools/emu/itemtype_always_magic.py).
#include <drops.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

namespace {

struct Case {
    int kind, type, count, table, row_byte, answer;
};

constexpr Case kCases[] = {
#include "itemtype_always_magic_cases.inc"
};

}  // namespace

int main() try {
    using namespace d2d::rules;
    for (const auto& test : kCases) {
        const bool has_type_row = test.kind == 4 && test.type >= 0
            && test.type < test.count && test.table == 1;
        if (!has_type_row) {
            assert(test.answer == 0);
        } else {
            assert(test.answer == test.row_byte);
        }
        Tables tables;
        tables.item_info["x"].type = "t";
        tables.item_base["x"].level = 1;
        if (!has_type_row) {
            // No ItemTypes row reachable: d2d falls back to quality 2.
            const int got = made_quality(tables, "x", 1);
            assert(got == 2);
            continue;
        }
        tables.types["t"].always_magic = test.row_byte != 0;
        const int got = made_quality(tables, "x", 1);
        assert(got == (test.answer != 0 ? 4 : 1));
    }
    std::puts("itemtype always magic: frozen game.exe cases ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_itemtype_always_magic: %s\n", error.what());
    return 1;
}
