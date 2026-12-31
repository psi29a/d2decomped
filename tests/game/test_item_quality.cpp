// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// rules::roll_quality against game.exe's FUN_00558640 (tools/emu/item_quality.py
// --emit): the quality and the dropper's seed after. Needs the MPQs
// (D2_MPQ_DIR; the 1.14d ones with D2_PATCH_INSTALLER).

#include <cstdint>   // NOLINT(misc-include-cleaner): the cases' own type

#include "item_quality_cases.inc"

#include <drops.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>

#include <array>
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
    for (const auto& expected : kQualityCases) {
        d2d::rules::Rng rng{ expected.seed };
        const std::array<int, 4> mod{ expected.mod[0], expected.mod[1], expected.mod[2], expected.mod[3] };
        const int quality = d2d::rules::roll_quality(data->rules, expected.code, expected.ilvl, mod, rng, expected.magic_find);
        if (quality == expected.quality && rng.low == expected.low && rng.high == expected.high) continue;
        if (++failures <= 30)
            std::printf("differs: %s ilvl %d mf %d seed %u: quality %d (game.exe %d), seed %u,%u (%u,%u)\n", expected.code,
                        expected.ilvl, expected.magic_find, expected.seed, quality, expected.quality, rng.low, rng.high, expected.low, expected.high);
    }
    std::printf("%zu cases, %d differences\n", std::size(kQualityCases), failures);
    return failures == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("error: %s\n", error.what());
    return 1;
}
