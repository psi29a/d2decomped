// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A think's in melee is FUN_005dd7f0's FUN_00622c40(monster, target, 0): within MeleeRng + 1 (FUN_00641530) and
// no wall of mask 0x804 on the line to the target (FUN_00622aa0 -> FUN_00622920). A Zombie (it swings at every
// think with its foe in melee), its MeleeRng 3, at the farthest subtile still in reach swings with the line
// clear, and with a mask 0x800 wall across it doesn't. Needs the game data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    const int width = int(open.ds1.width()) * 5;
    const int zombie = data.monsters.row("zombie1");
    if (zombie < 0) throw std::invalid_argument("no MonStats row zombie1");
    // MeleeRng 3 (zombie1's own is 0, its reach inside the two sizes, where FUN_00622920 sees without a line).
    auto& type_info = const_cast<d2d::rules::MonType&>(data.monsters.types[std::size_t(zombie)]);
    type_info.melee_rng = 3;
    // The farthest x offset still within MeleeRng + 1 of a player-sized foe (size 2), past where the sizes alone see.
    int reach = 0;
    for (int offset = 1; offset < 20; ++offset)
        if (d2d::rules::unit_distance(offset, 0, type_info.size, 2) <= type_info.melee_rng + 1) reach = offset;
    std::printf("zombie1: size %d, MeleeRng %d, reach %d subtiles\n", type_info.size, type_info.melee_rng, reach);
    if (reach < std::min(type_info.size, 2) + 2) throw std::runtime_error("zombie1's reach is within its size: no line to test");
    // A spot in a room, its row clear of the walls the copy kept none of.
    const int zombie_x = 40 * 5, zombie_y = 40 * 5;
    if (room_of(open, (float(zombie_x) + 0.5f) / 5, (float(zombie_y) + 0.5f) / 5) < 0) throw std::runtime_error("no room at the spot");
    const auto swings = [&](bool wall) {
        std::ranges::fill(open.walk, std::uint16_t(0));
        if (wall)
            for (int row = -3; row <= 3; ++row) open.walk[std::size_t(zombie_y + row) * std::size_t(width) + std::size_t(zombie_x + reach / 2)] = 0x800;
        d2d::rules::Rng spawn_rng{ 7 };
        Monster monster = make_monster(data, zombie, (float(zombie_x) + 0.5f) / 5, (float(zombie_y) + 0.5f) / 5, spawn_rng, 0);
        monster.aware = true;
        monster.first_sight = true;
        monster.stats.hit_points = monster.hit_points = 100000;
        std::array<Foe, 1> foes{};
        foes[0].x = (float(zombie_x + reach) + 0.5f) / 5;
        foes[0].y = monster.unit.y;
        std::vector<Monster> pack;
        std::vector<Missile> shots;
        const Crowd crowd;
        d2d::rules::Rng think_rng{ 11 };
        for (int tick = 1; tick <= 200; ++tick) {
            const std::uint32_t now = 100000 + std::uint32_t(tick) * 40;
            foes[0].alive = true;
            const std::string_view before = monster.mode;
            monster_update(data, open, monster, foes, think_rng, now, 0.04f, crowd, shots, pack);
            if (monster.mode != before && (monster.mode == "A1" || monster.mode == "A2")) return true;
            monster.unit.x = (float(zombie_x) + 0.5f) / 5;           // held where it is: only its think's pick counts
            monster.unit.walking = false;
            monster.unit.path.clear();
        }
        return false;
    };
    assert(swings(false));
    assert(!swings(true));
    std::puts("OK: a think's in melee asks for a clear line (FUN_00622c40 -> FUN_00622aa0, mask 0x804)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_think_melee_line: %s\n", error.what());
    return 1;
}
