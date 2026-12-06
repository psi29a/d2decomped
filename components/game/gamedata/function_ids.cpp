// SPDX-License-Identifier: GPL-3.0-or-later
// The bounds and empty slots are game.exe's (function-ids.md "The tables",
// re-checked by `tools/emu/function_ids.py --inc`). What each effect does:
// function-ids.md "What a mod can break". ClientFn's halt is FUN_004bdee0's
// call to FUN_00408090; OperateFn (FUN_00584420) and ItemEffect
// (FUN_0056f7f0, 0x56f943) index their tables unbounded.
#include "function_ids.hpp"

#include <txt.hpp>

#include <algorithm>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>

namespace d2d::game {

namespace {

using PastBound = FunctionIdProblem::Effect;

struct FunctionIdColumn {
    std::string_view file, column;
    std::uint32_t table;
    int slots, bound;                 // bound 0: the dispatcher tests none
    PastBound past_bound;
    std::string_view untested_empty;  // "4 38-52": empty slots called without a test
};

constexpr FunctionIdColumn kColumns[] = {
#include "function_ids.inc"
};

bool listed(std::string_view slots, int id) {
    while (!slots.empty()) {
        const auto space = slots.find(' ');
        const auto token = slots.substr(0, space);
        slots = space == std::string_view::npos ? std::string_view{} : slots.substr(space + 1);
        const auto dash = token.find('-');
        const int first = std::atoi(std::string(token.substr(0, dash)).c_str());
        const int last = dash == std::string_view::npos ? first : std::atoi(std::string(token.substr(dash + 1)).c_str());
        if (id >= first && id <= last) return true;
    }
    return false;
}

std::optional<PastBound> effect_of(const FunctionIdColumn& column, int id) {
    if (column.bound != 0 && id >= column.bound) return column.past_bound;
    if (column.bound == 0 && id >= column.slots) return PastBound::reads_past_table;
    if (listed(column.untested_empty, id)) return PastBound::calls_address_zero;
    return std::nullopt;
}

}  // namespace

std::string_view describe(FunctionIdProblem::Effect effect) {
    switch (effect) {
    case PastBound::runs_nothing: return "past its dispatcher's bound: game.exe runs nothing";
    case PastBound::halts_client: return "game.exe's client halts on it";
    case PastBound::reads_past_table: return "past its table, which game.exe doesn't bound: it calls what follows";
    case PastBound::calls_address_zero: return "an empty slot game.exe calls without a test: address 0";
    case PastBound::too_large: return "too large for a function id";
    }
    return {};
}

std::vector<FunctionIdProblem> check_function_ids(const ReadTable& read_table) {
    std::vector<FunctionIdProblem> problems;
    std::map<std::string_view, std::optional<d2d::txt::Table>> tables;
    for (const auto& column : kColumns) {
        auto [found, made] = tables.try_emplace(column.file);
        if (made)
            if (auto bytes = read_table(column.file)) found->second.emplace(*bytes, false, std::string(column.file));
        if (!found->second) continue;
        const auto& table = *found->second;
        const auto id_column = table.col(column.column);
        for (std::size_t row = 0; row < table.size(); ++row) {
            auto cell = table.get(row, id_column);
            cell.remove_prefix(std::min(cell.find_first_not_of(" \t\n\v\f\r"), cell.size()));   // as atoi: spaces, then one '+'
            if (cell.starts_with('+')) cell.remove_prefix(1);
            int id = 0;
            const auto [end, error] = std::from_chars(cell.data(), cell.data() + cell.size(), id);
            static_cast<void>(end);   // the leading digits are the id, as a txt cell's number reads
            std::optional<PastBound> effect;
            if (error == std::errc::result_out_of_range && !cell.starts_with('-')) {
                id = std::numeric_limits<int>::max();
                effect = PastBound::too_large;
            } else if (error == std::errc{} && id > 0) {
                effect = effect_of(column, id);
            }
            if (effect)
                problems.push_back({ std::string(column.file), std::string(column.column), std::string(table.get(row, std::optional<std::size_t>{ 0 })),
                                     row, id, *effect });
        }
    }
    return problems;
}

}  // namespace d2d::game
