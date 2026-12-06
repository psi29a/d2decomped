// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// check_function_ids (components/game/gamedata/function_ids.hpp) on made-up
// tables: an id past a bound runs nothing, ClientFn 19 halts the client,
// OperateFn and ItemEffect past their tables call what follows, an untested
// empty slot calls address 0, an id past an int is too large; ids game.exe
// runs, 0 and a missing table give nothing. The bounds are game.exe's
// (function-ids.md).
#include <function_ids.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <limits>
#include <optional>
#include <string_view>
#include <vector>

using d2d::game::FunctionIdProblem;
using Effect = FunctionIdProblem::Effect;

namespace {

std::vector<std::byte> bytes(std::string_view text) {
    const auto* first = reinterpret_cast<const std::byte*>(text.data());
    return { first, first + text.size() };
}

bool has(const std::vector<FunctionIdProblem>& problems, std::string_view column, int id, Effect effect) {
    for (const auto& problem : problems)
        if (problem.column == column && problem.id == id && problem.effect == effect) return true;
    return false;
}

}  // namespace

int main() try {
    const auto problems = d2d::game::check_function_ids([](std::string_view file) -> std::optional<std::vector<std::byte>> {
        if (file == "Objects.txt") return bytes("Name\tClientFn\tOperateFn\tInitFn\r\nchest\t18\t73\t79\r\nbad\t19\t101\t80\r\n");
        if (file == "Skills.txt") return bytes("skill\tcltstfunc\tItemEffect\tsrvdofunc\r\nAttack\t69\t191\t190\r\nOdd\t82\t192\t0\r\nHuge\t69\t191\t99999999999999999999\r\nSigned\t+ 82\t++192\t +191\r\n");
        if (file == "Missiles.txt") return bytes("Missile\tpSrvDoFunc\tpSrvHitFunc\tpSrvDmgFunc\tpCltDoFunc\r\narrow\t4\t29\t15\t68\r\nbolt\t3\t30\t14\t69\r\n");
        return std::nullopt;
    });
    for (const auto& problem : problems) std::printf("  %s %s %d\n", problem.file.c_str(), problem.column.c_str(), problem.id);
    assert(has(problems, "ClientFn", 19, Effect::halts_client));
    assert(has(problems, "OperateFn", 101, Effect::reads_past_table));
    assert(has(problems, "InitFn", 80, Effect::runs_nothing));
    assert(has(problems, "cltstfunc", 82, Effect::runs_nothing));
    assert(has(problems, "ItemEffect", 192, Effect::reads_past_table));
    assert(has(problems, "pSrvDoFunc", 4, Effect::calls_address_zero));
    assert(has(problems, "pSrvHitFunc", 30, Effect::calls_address_zero));
    assert(has(problems, "pSrvDmgFunc", 15, Effect::calls_address_zero));
    assert(has(problems, "pCltDoFunc", 69, Effect::calls_address_zero));
    assert(has(problems, "srvdofunc", std::numeric_limits<int>::max(), Effect::too_large));
    assert(has(problems, "srvdofunc", 191, Effect::runs_nothing));   // " +191" reads as atoi's
    const auto in_column = [&](std::string_view column) { return std::ranges::count(problems, column, &FunctionIdProblem::column); };
    assert(in_column("cltstfunc") == 1 && in_column("ItemEffect") == 1);                          // "+ 82" and "++192" read 0, as atoi's
    assert(problems.size() == 11);
    const auto& halt = problems[0];
    assert(halt.file == "Objects.txt" && halt.row == 1 && halt.row_name == "bad");
    std::puts("function id checks: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_function_id_checks: %s\n", error.what());
    return 1;
}
