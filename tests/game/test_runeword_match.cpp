// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// rules::runeword_row against game.exe's FUN_0062bed0 (tools/emu/runeword_match.py
// --emit): which row each base and fillers spell. Needs the MPQs (D2_MPQ_DIR;
// the 1.14d ones with D2_PATCH_INSTALLER).

#include "runeword_match_cases.inc"

#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <rules.hpp>

#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <sstream>
#include <string>
#include <utility>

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
    for (const auto& expected : kRunewordCases) {
        d2d::d2s::Item item{ .code = expected.code };
        item.quality = expected.quality;
        item.identified = true;
        item.socketed = true;
        item.sockets = expected.sockets;
        std::istringstream runes(expected.runes);
        for (std::string rune; runes >> rune;) item.socketed_items.push_back(d2d::d2s::Item{ .code = std::move(rune) });
        const auto* row = d2d::rules::runeword_row(data->rules, item, true);   // FUN_0062bed0 asks no ladder
        const std::string name = row ? row->name : "";
        if (name == expected.row) continue;
        if (++failures <= 30)
            std::printf("differs: %s [%s] sockets %d quality %d: '%s' (game.exe '%s')\n", expected.code, expected.runes,
                        expected.sockets, expected.quality, name.c_str(), expected.row);
    }
    std::printf("%zu cases, %d differences\n", std::size(kRunewordCases), failures);
    return failures == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("error: %s\n", error.what());
    return 1;
}
