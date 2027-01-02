// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The path type a think gives its next move (FUN_005de190's EDX, mode ctx
// +0x18; FUN_005a63f0 takes it as the move starts):
// - a circle (FUN_005df7d0, a Skeleton archer's think_circle(3)): one seed
//   step, type 6 (its low byte 0x80 or more) or 5, the count as its steps,
//   a walk at the target on the side walk (rules::side_path, offset 2 / -2);
// - Blood Raven's walk home at pace 100: a player's path (type 7, 0x5e644a);
// - a back-off (FUN_005defe0 / FUN_005df140; Terror's first think: 30 off,
//   FUN_005e8140) sets off when its walk finds a path, its steps 30 (over 5),
//   with a wall on its end spot as with none;
// - a town NPC's linger walk (FUN_005e6ae0): the side walk when the count
//   of linger walks (0x88cadc) is a multiple of 4 (0x5e6b42), else type 7.
// The monsters' part needs the data: without it that part SKIPs and the linger check still passes.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <town_npcs.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

int type_of(const GameData& data, std::string_view ai_name) {
    for (std::size_t row = 0; row < data.monsters.types.size(); ++row)
        if (data.monsters.types[row].ai_name == ai_name) return int(row);
    return -1;
}

int sub(float cells) { return int(std::floor(cells * 5)); }

}  // namespace

int main() try {
    // The linger walk's type by the count, from 0: 5, 7, 7, 7, 5 (rules, no data).
    {
        d2d::rules::NpcBrain brain;
        brain.homed = true;
        brain.home_x = 10; brain.home_y = 10;
        std::uint32_t walks = 0;
        d2d::rules::Rng seed{ 3 };
        std::vector<int> types;
        for (int walk = 0; walk < 5; ++walk) {
            brain.linger_x = 30; brain.linger_y = 30; brain.linger_count = 2;
            const auto act = d2d::rules::npc_think(brain, seed, {}, 10, 10, 0x9a, 0, 1, {}, false, &walks);
            assert(act.kind == d2d::rules::NpcAct::Kind::walk && act.x == 30 && act.y == 30);
            types.push_back(act.path);
        }
        assert((types == std::vector<int>{ 5, 7, 7, 7, 5 }) && walks == 5);
    }

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: the monsters' path types: no d2data.mpq in %s\n", data_dir.string().c_str()); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: the monsters' path types: 1.14d's MonStats: set D2_PATCH_INSTALLER\n"); return 0; }
    Level here;
    here.id = d2d::rules::level_ids::kBloodMoor;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);                       // 80 x 80 subtiles, open
    here.walk.assign(80 * 80, 0);
    const Crowd crowd;
    std::vector<Missile> shots;
    std::array<Foe, 1> player{};
    player[0].x = 8.1f; player[0].y = 9.1f;                       // subtile (40, 45): 5 north of (40, 50)
    player[0].id = -2;                                            // a player's Foe::id
    d2d::rules::Rng rng(7);

    // A Skeleton archer's circle, by its seed: each type, 3 steps, the side walk at the target.
    {
        const int archer = type_of(*data, "SkeletonBow");
        assert(archer >= 0);
        std::array<int, 2> circled{};
        for (std::uint32_t round = 0; round < 400 && (circled[0] == 0 || circled[1] == 0); ++round) {
            d2d::rules::Rng spawn{ 0x5eed + round };
            std::vector<Monster> pack{ make_monster(*data, archer, 8.1f, 10.1f, spawn, 0) };   // subtile (40, 50)
            auto& bow = pack[0];
            bow.aware = true;
            monster_update(*data, here, bow, player, rng, 40000, 0.04f, crowd, shots, pack);
            if (bow.path_type != 5 && bow.path_type != 6) continue;
            ++circled[std::size_t(bow.path_type - 5)];
            assert(bow.path_steps == 3 && bow.chase == -2);
            auto want = d2d::rules::side_path(40, 50, 40, 45, 3, bow.path_type == 5 ? 2 : -2, [](int, int) { return false; });
            want.erase(want.begin());                             // its own subtile (FUN_0064fe40)
            assert(bow.steps == want);
        }
        assert(circled[0] > 0 && circled[1] > 0);
    }

    // Blood Raven 60 from home: she heads back on a player's path, at pace 100.
    {
        player[0].x = 8.1f; player[0].y = 3.1f;                   // (40, 15): 5 south of her
        const int raven_type = type_of(*data, "BloodRaven");
        assert(raven_type >= 0);
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(*data, raven_type, 8.1f, 2.1f, spawn, 0) };   // (40, 10)
        auto& raven = pack[0];
        raven.aware = true;
        raven.home_x = 8.1f; raven.home_y = 14.1f;                // (40, 70): 60 subtiles south
        for (std::uint32_t now = 40000; now < 44000 && raven.steps.empty(); now += 40)   // her first think stands
            monster_update(*data, here, raven, player, rng, now, 0.04f, crowd, shots, pack);
        assert(raven.path_type == 7 && raven.move_pct == 100 && raven.next_path_type == 0);
        assert(!raven.steps.empty() && raven.steps.back() == std::pair(40, 70));
    }

    // Terror's first think backs off 30 from the target: a wall on that spot still lets it go (its path
    // stops short), at 30 steps.
    {
        player[0].x = 8.1f; player[0].y = 9.1f;                   // (40, 45): 5 south of it
        const auto zombie = data->monsters.by_id.find("zombie1");
        assert(zombie != data->monsters.by_id.end());
        for (const bool walled : { false, true }) {
            if (walled) here.walk[10 * 80 + 40] = 0x0001;          // its end, (40, 10): 30 north of (40, 40)
            d2d::rules::Rng spawn{ 0x5eed };
            std::vector<Monster> pack{ make_monster(*data, int(zombie->second), 8.1f, 8.1f, spawn, 0) };   // (40, 40)
            auto& afraid = pack[0];
            afraid.aware = true;
            afraid.special = 11; afraid.afraid = true;
            monster_update(*data, here, afraid, player, rng, 40000, 0.04f, crowd, shots, pack);
            assert(afraid.wandering && (afraid.mode == "WL" || afraid.mode == "RN") && afraid.path_steps == 30);
            assert(sub(afraid.unit.goal_x) == 40 && sub(afraid.unit.goal_y) == 10);
            assert(!afraid.steps.empty() && afraid.steps.back() == std::pair(40, walled ? 12 : 10));   // short of the wall, its size's
        }
    }
    std::puts("OK: a circle's side walk, Blood Raven's player path, a back-off's steps, a linger walk's type by its count");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_think_path_types: %s\n", error.what());
    return 1;
}
