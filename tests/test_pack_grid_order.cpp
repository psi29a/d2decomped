// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The order of the items in the pack, which the gem shrine picks its gem from
// (FUN_00582c40 walks FUN_0063cd80): a placement appends (FUN_0063afd0 ->
// FUN_0063af70), a lifted item leaves. rules::put_in_grid against game.exe's
// answers (tools/emu/pack_grid_order.py). Needs no game data.
#include <d2s_items.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

// d2d's order for a case line `seq items n item:cell...` (cell -1: lifted), as `seq item...`.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, count = 0, ops = 0;
    if (!(fields >> seq >> count >> ops) || count < 0 || count > 32 || ops < 0 || ops > 64)
        throw std::invalid_argument("a malformed case line: " + line);
    d2d::rules::Tables tables;                                    // no rows: every item is 1x1
    std::vector<d2d::d2s::Item> items;
    for (int op = 0; op < ops; ++op) {
        int number = 0, cell = 0;
        char colon = 0;
        if (!(fields >> number >> colon >> cell) || number < 0 || number >= count || cell < -1 || cell >= 40)
            throw std::invalid_argument("a malformed case line: " + line);
        std::optional<d2d::d2s::Item> held;
        if (const auto found = std::ranges::find(items, number, &d2d::d2s::Item::id); found != items.end()) {
            held = std::move(*found);
            items.erase(found);
        }
        if (cell < 0) continue;
        if (!held) held.emplace().id = number;
        const bool put = d2d::rules::put_in_grid(tables, items, held, d2d::d2s::item_panel::kInventory, 10, 4, cell % 10, cell / 10);
        if (!put || held) throw std::logic_error("refused: " + line);
    }
    std::string order = std::to_string(seq);
    for (const auto& item : items) order += ' ' + std::to_string(item.id);
    return order;
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "pack_grid_order_cases.inc"
};

}  // namespace

// game.exe's frozen walk orders.
int main() try {
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "pack order: game.exe '%s', d2d '%s'\n", oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: the pack's item order (FUN_0063cd80)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pack_grid_order: %s\n", error.what());
    return 1;
}
