// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game
// test-includes: apps/d2d
// The Controls panel list's layout against game.exe at 800 x 600 (controls_layout_cases.inc,
// tools/emu/controls_list.py): the last first row (FUN_004a44c0), the mouse over the rows (FUN_004a47f0), the
// row (FUN_004a4720) and the key column (FUN_004a4780) under it.
#include "panels/controls_layout.hpp"

#include <cstdio>
#include <exception>

namespace {

struct LayoutCase { int kind, first, second, third, answer; };

constexpr LayoutCase kCases[] = {
#include "controls_layout_cases.inc"
};

int d2d_answer(const LayoutCase& row) {
    namespace controls = d2d::client::controls;
    switch (row.kind) {
    case 0: return controls::last_first_row(row.first);
    case 1: return controls::in_list(row.first, row.second) ? 1 : 0;
    case 2: return controls::row_at(row.first, row.second, row.third);
    default: return controls::column_at(row.first);
    }
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        if (const int answer = d2d_answer(row); answer != row.answer) {
            std::fprintf(stderr, "kind %d (%d, %d, %d): d2d %d, game.exe %d\n", row.kind, row.first, row.second, row.third, answer, row.answer);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d Controls list cases as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_controls_layout: %s\n", error.what());
    return 1;
}
