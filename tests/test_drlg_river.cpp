// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: drlg mpq ds1
// drlg::river_rows against game.exe's FUN_006663c0 on act 1's river, town
// and Tristram presets (tests/drlg_river_cases.inc, tools/emu/drlg_river.py).
#include <ds1.hpp>
#include <mpq.hpp>
#include <units.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <vector>

namespace {

struct Made { int type, id, mode, x, y; };
struct RiverCase { int def; const char* file; int x, y; std::vector<Made> units; };

#include "drlg_river_cases.inc"

}  // namespace

int main() try {
    namespace fs = std::filesystem;
    {   // No river cell in the first row: nothing; Def 27 takes its column anyway.
        const d2d::ds1::Map empty;
        assert(d2d::drlg::river_rows(26, empty, 0, 0, 8, 8).empty());
        assert(d2d::drlg::river_preset(27) && d2d::drlg::river_preset(300) && !d2d::drlg::river_preset(29) && !d2d::drlg::river_preset(2));
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!fs::exists(data_dir / "d2data.mpq") || !fs::exists(data_dir / "d2exp.mpq") || !patch || !fs::exists(patch)) {
        std::printf("SKIP: the river presets need d2data.mpq, d2exp.mpq and the 1.14d patch (D2_MPQ_DIR, D2_PATCH_INSTALLER)\n");
        return D2D_TEST_SKIPPED;
    }
    d2d::mpq::Stack mpqs;
    mpqs.push_installer(patch);
    mpqs.push(data_dir / "d2exp.mpq");               // the expansion's Tristram (Tri_Town4.ds1) is its own
    mpqs.push(data_dir / "d2data.mpq");
    int wrong = 0;
    std::size_t units = 0;
    for (const auto& river : kRiverCases) {
        std::string name = std::string("data\\global\\tiles\\") + river.file;
        for (auto& character : name) if (character == '/') character = '\\';
        const d2d::ds1::Map map(mpqs.read(name));
        const auto made = d2d::drlg::river_rows(river.def, map, river.x, river.y, map.width() - 1, map.height() - 1);
        units += made.size();
        bool same = made.size() == river.units.size();
        for (std::size_t index = 0; same && index < made.size(); ++index) {
            const auto& want = river.units[index];
            const auto& unit = made[index];
            same = unit.type == want.type && unit.id == want.id && unit.mode == want.mode && unit.x == want.x && unit.y == want.y && unit.flags == 1;
        }
        if (!same) {
            std::printf("%s (Def %d): %zu units, game.exe %zu\n", river.file, river.def, made.size(), river.units.size());
            ++wrong;
        }
    }
    std::printf("%zu presets, %zu units, %d differ\n", std::size(kRiverCases), units, wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
