// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A caged prisoner's think (Wussie, MonAI 131) through monster_update against
// game.exe's own FUN_005ee3c0 (tools/emu/wussie_think.py --dump): the walk or
// wander at its cage's portal, going through, the cry, the door, the list and
// the seed. Needs the MPQs (D2_MPQ_DIR, the 1.14d ones with
// D2_PATCH_INSTALLER) for its MonStats row; skips without.

#include <ai.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

// Each dumped think through monster_update; skips without the MPQs.
int main() try {
    static constexpr std::string_view kCases =
#include "wussie_think_cases.inc"
        ;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's MonStats: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    Level here;
    here.id = d2d::rules::level_ids::kArreatPlateau;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(80 * 80, 0);
    const Crowd crowd;
    std::vector<Missile> shots;
    std::array<Foe, 1> player{};
    player[0].x = 8.1f; player[0].y = 8.5f;
    d2d::rules::Rng rng(7);
    d2d::rules::Rng spawn{ 0x5eed };
    const auto made = make_monster(*data, d2d::rules::RescueQuest::kPrisoner, 8.1f, 8.1f, spawn, 0);   // its subtile (40, 40)

    std::istringstream lines{ std::string(kCases) };
    int checked = 0;
    for (std::string line; std::getline(lines, line);) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int portal = 0, left = 0, off_x = 0, off_y = 0, by = 0, broken = 0, listed = 0;
        std::uint32_t low = 0, high = 0, after_low = 0, after_high = 0;
        int kind = 0, count = 0, spot_y = 0, opened = 0, joins = 0, cried = 0, helps = 0;
        fields >> portal >> left >> off_x >> off_y >> by >> broken >> listed >> low >> high >> kind >> count >> spot_y >> opened >> joins >> cried >> helps >> after_low >> after_high;
        assert(fields);
        std::vector<Monster> pack{ made };
        auto& prisoner = pack[0];
        prisoner.aware = true;
        prisoner.listed = listed != 0;
        prisoner.seed.low = low; prisoner.seed.high = high;
        prisoner.wussie = { .portal = portal != 0, .cage_left = left != 0, .player = by != 0, .door_broken = broken != 0,
                            .portal_x = 40 + off_x, .portal_y = 40 + off_y };
        constexpr std::uint32_t kNow = 40000;
        monster_update(*data, here, prisoner, player, rng, kNow, 0.04f, crowd, shots, pack);
        const auto goal = [&](float coord) { return int(std::floor(coord * 5)); };
        switch (kind) {
        case 0:   // walk at the portal
            assert(prisoner.mode == "WL" && goal(prisoner.unit.goal_x) == 40 + off_x && goal(prisoner.unit.goal_y) == 40 + off_y);
            break;
        case 1:   // wander: (count, spot_y) off it
            assert(prisoner.mode == "WL" && goal(prisoner.unit.goal_x) == 40 + count && goal(prisoner.unit.goal_y) == 40 + spot_y);
            break;
        case 2:
            assert(prisoner.mode == "NU" && prisoner.next_act == kNow + std::uint32_t(count) * 40);
            break;
        default:
            assert(prisoner.gone && prisoner.wussie.left);
            break;
        }
        assert(prisoner.gone == (kind == 3));
        assert(prisoner.wussie.open_portal == (opened != 0));
        assert(prisoner.listed == (listed != 0 || joins != 0));
        assert(prisoner.wussie.cried == (cried != 0) && prisoner.help_sound == (helps != 0));
        assert(prisoner.seed.low == after_low && prisoner.seed.high == after_high);
        ++checked;
    }
    assert(checked > 200);
    std::printf("ok: %d thinks\n", checked);
    return EXIT_SUCCESS;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_wussie_think: %s\n", error.what());
    return EXIT_FAILURE;
}
