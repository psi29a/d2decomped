// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The experience table's lookups against game.exe on made-up tables (exp_table_tables.inc, exp_table_cases.inc,
// tools/emu/exp_table.py): a level's threshold (FUN_00611800, exp_of_level) and the level an experience makes
// (FUN_00611860, level_of_exp), every class's column the same as 1.14d's.
#include <combat.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <vector>

namespace {

struct ExpTable { int max_level; std::string_view thresholds; };
struct ExpCase { int table, kind, cls; std::uint32_t argument, answer; };

constexpr ExpTable kTables[] = {
#include "exp_table_tables.inc"
};
constexpr ExpCase kCases[] = {
#include "exp_table_cases.inc"
};

std::vector<std::int64_t> exp_next_of(std::string_view hex) {
    std::vector<std::int64_t> out;
    for (std::size_t at = 0; at + 8 <= hex.size(); at += 8) {
        std::uint32_t value = 0;
        for (std::size_t digit = at; digit < at + 8; ++digit) value = value * 16 + std::uint32_t(hex[digit] <= '9' ? hex[digit] - '0' : hex[digit] - 'a' + 10);
        out.push_back(std::int64_t(value));
    }
    return out;
}

}  // namespace

int main() try {
    std::vector<std::vector<std::int64_t>> tables;
    for (const auto& table : kTables) tables.push_back(exp_next_of(table.thresholds));
    int checked = 0;
    for (const auto& row : kCases) {
        const auto& exp_next = tables[std::size_t(row.table)];
        const std::uint32_t answer = row.kind == 0 ? std::uint32_t(d2d::rules::exp_of_level(exp_next, int(row.argument)))
                                                   : std::uint32_t(d2d::rules::level_of_exp(exp_next, kTables[row.table].max_level, row.argument));
        if (answer != row.answer) {
            std::fprintf(stderr, "table %d kind %d class %d (%u): d2d %u, game.exe %u\n", row.table, row.kind, row.cls, row.argument, answer, row.answer);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d experience lookups as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_exp_table: %s\n", error.what());
    return 1;
}
