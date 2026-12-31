// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Vendor prices against game.exe's FUN_0062efb0 (tools/emu/price_oracle.py
// emit): sockets, charges, staff mods, and npc.txt mults over costs past 32
// bits. Needs the MPQs (D2_MPQ_DIR; the 1.14d ones with D2_PATCH_INSTALLER).

#include "price_wrap_cases.inc"

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_price.hpp>
#include <price_case.hpp>

#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>

namespace fs = std::filesystem;
using namespace d2d::game;

// Replays the cases against d2d; skips without the 1.14d MPQs.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    int failures = 0;
    for (const auto& expected : kPriceCases) {
        const auto [id, npc, item, header, parsed] = d2d::test::price_case(expected.line);
        const int buy = parsed ? d2d::rules::item_price(data->rules, item, npc, false, header) : 0;
        const int sell = parsed ? d2d::rules::item_price(data->rules, item, npc, true, header) : 0;
        const int repair = parsed ? d2d::rules::repair_cost(data->rules, item, npc, header) : 0;
        if (parsed && buy == expected.buy && sell == expected.sell && repair == expected.repair) continue;
        if (++failures <= 30)
            std::printf("differs: %s: buy %d sell %d repair %d (game.exe %d %d %d)\n", expected.line, buy, sell, repair,
                        expected.buy, expected.sell, expected.repair);
    }
    std::printf("%zu cases, %d differences\n", std::size(kPriceCases), failures);
    return failures == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("error: %s\n", error.what());
    return 1;
}
