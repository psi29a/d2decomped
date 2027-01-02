// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Baal's Vile Effigy (vile_effigy) against game.exe's own FUN_005fc860
// (tools/emu/vile_effigy.py --dump): the spot by two draws of his seed about
// the unit he's at, the seed after, a third of his max life and life, no
// regen, no experience or drop. Needs the MPQs (D2_MPQ_DIR, the 1.14d ones
// with D2_PATCH_INSTALLER) for the clone's MonStats row; skips without.

#include <ai.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <sstream>
#include <string>
#include <string_view>

namespace fs = std::filesystem;
using namespace d2d::game;

// Each dumped effigy through vile_effigy; skips without the MPQs.
int main() try {
    static constexpr std::string_view kCases =
#include "vile_effigy_cases.inc"
        ;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto baal_row = data->monsters.by_id.find("baalcrab");
    assert(baal_row != data->monsters.by_id.end());
    d2d::rules::Rng made_with{ 5 };
    const Level here{};
    auto baal = make_monster(*data, int(baal_row->second), 10.f, 10.f, made_with, 0);

    std::istringstream lines{ std::string(kCases) };
    int checked = 0;
    for (std::string line; std::getline(lines, line);) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        std::uint32_t low = 0, high = 0, after_low = 0, after_high = 0;
        int target = 0, self_x = 0, self_y = 0, foe_x = 0, foe_y = 0, max_life = 0, life = 0, x = 0, y = 0, clone_max = 0, clone_life = 0;
        fields >> low >> high >> target >> self_x >> self_y >> foe_x >> foe_y >> max_life >> life >> x >> y >> after_low >> after_high >> clone_max >> clone_life;
        assert(fields);
        baal.seed.low = low; baal.seed.high = high;
        baal.stats.hit_points = max_life; baal.hit_points = life;
        // The caller's pick of the unit he's at (ai.cpp): his target, else himself.
        const auto clone = vile_effigy(*data, here, baal, target ? foe_x : self_x, target ? foe_y : self_y, made_with, 1);
        assert(clone);
        assert(int(std::floor(clone->unit.x * 5)) == x && int(std::floor(clone->unit.y * 5)) == y);
        assert(baal.seed.low == after_low && baal.seed.high == after_high);
        assert(clone->stats.hit_points == std::max(clone_max, 1) && clone->hit_points == std::max(clone_life, 1));
        assert(clone->stats.regen == 0 && clone->no_exp && clone->no_drop);
        // Where the spot is taken there's none (FUN_005b2f20 at radius -1), his two draws spent all the same.
        baal.seed.low = low; baal.seed.high = high;
        int asked_x = 0, asked_y = 0;
        const auto refused = vile_effigy(*data, here, baal, target ? foe_x : self_x, target ? foe_y : self_y, made_with, 1, nullptr, [&](int, int at_x, int at_y) { asked_x = at_x; asked_y = at_y; return false; });
        assert(!refused && asked_x == x && asked_y == y && baal.seed.low == after_low && baal.seed.high == after_high);
        ++checked;
    }
    assert(checked > 100);
    std::printf("ok: %d effigies\n", checked);
    return EXIT_SUCCESS;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_vile_effigy: %s\n", error.what());
    return EXIT_FAILURE;
}
