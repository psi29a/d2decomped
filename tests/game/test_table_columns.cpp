// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Every column d2d reads by name is in 1.14d's tables (modding 1.2): a name
// a table doesn't have reads as blank, so a misspelt one loads a plausible
// 0 for every row. Loads every table and Act 1 with the 1.14d patch and
// asserts txt::ColumnAudit noted none, and that its function ids are ones
// game.exe runs. Needs the game data.
#include <gamedata.hpp>
#include <gamedata_load.hpp>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>

namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) {
        std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)");
        return 77;
    }
    const auto data = d2d::game::load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) {
        std::puts("FAIL: load_game_data failed");
        return 1;
    }
    if (!data->patched) {
        std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)");
        return 77;
    }
    for (const auto& miss : data->missed_columns) std::printf("missed: %s %s\n", miss.file.c_str(), miss.column.c_str());
    if (!data->missed_columns.empty()) {
        std::printf("FAIL: %zu columns read that 1.14d's tables don't have\n", data->missed_columns.size());
        return 1;
    }
    // Its function ids are ones game.exe runs, but Skills row 285's cltstfunc 82, which runs nothing (bugs.md 138),
    // and Missiles row 568's pclthitfunc and psrvhitfunc: "*16" and "*12" in the .txt, 64952 and 64948 in the .bin
    // game.exe reads (table-loaders.md "Where a .bin differs").
    for (const auto& problem : data->function_id_problems)
        std::printf("function id: %s row %zu %s %d\n", problem.file.c_str(), problem.row, problem.column.c_str(), problem.id);
    const auto known = [&](std::string_view column, int id) {
        return std::ranges::any_of(data->function_id_problems, [&](const auto& problem) { return problem.column == column && problem.id == id; });
    };
    if (data->function_id_problems.size() != 3 || !known("cltstfunc", 82) || !known("pCltHitFunc", 64952) || !known("pSrvHitFunc", 64948)) {
        std::puts("FAIL: 1.14d's function ids aren't the three known past a bound");
        return 1;
    }
    std::puts("table columns: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_table_columns: %s\n", error.what());
    return 1;
}
