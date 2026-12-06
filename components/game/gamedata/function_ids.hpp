// SPDX-License-Identifier: GPL-3.0-or-later
// The function ids a table names that game.exe wouldn't run as named
// (modding 1.2, docs/research/re/function-ids.md).
#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::game {

struct FunctionIdProblem {
    enum class Effect : std::uint8_t {
        runs_nothing,        // at or past its dispatcher's bound: the call is skipped
        halts_client,        // Objects ClientFn 19 or more: the client stops
        reads_past_table,    // no bound and past the table: game.exe calls whatever follows it
        calls_address_zero,  // an empty slot its dispatcher calls without testing
        too_large,           // more than an int holds: `id` is INT_MAX
    };
    std::string file, column, row_name;
    std::size_t row = 0;     // the record, as game.exe counts them (Expansion rows dropped)
    int id = 0;
    Effect effect = Effect::runs_nothing;
};

[[nodiscard]] std::string_view describe(FunctionIdProblem::Effect effect);

// read_table("Skills.txt"): the table's bytes, or nullopt when there's none.
using ReadTable = std::function<std::optional<std::vector<std::byte>>(std::string_view file)>;
[[nodiscard]] std::vector<FunctionIdProblem> check_function_ids(const ReadTable& read_table);

}  // namespace d2d::game
