// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The blood round a struck monster against game.exe's FUN_004af890 (blood_trail_cases.inc: tools/emu/blood_trail.py --inc).

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monster_shows.hpp>
#include <rules.hpp>

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

int main() try {
    struct Drop { int x, y, id; };
    struct Case {
        int mode, bleed;
        std::array<std::uint32_t, 2> seed;
        int count, flag, extra, moves, facing, walls;
        std::vector<Drop> drops;
        std::array<std::uint32_t, 2> after;
    };
    const std::vector<Case> cases{
#include "../blood_trail_cases.inc"
    };
    static constexpr std::array<int, 8> kRoundX{ 0, -1, -2, -1, 0, 1, 2, 1 }, kRoundY{ 2, 1, 0, -1, -2, -1, 0, 1 };
    GameData game_data;
    for (int id = 18; const char* name : { "blood1", "blood2", "bigblood1", "bigblood2" }) {
        auto& row = game_data.missiles[name];
        row.id = id++; row.range = 128; row.vel = 3;
    }
    constexpr int kAt = 100;
    int differ = 0, dropped = 0;
    for (const auto& given : cases) {
        Level level;
        level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
        level.walk.assign(200 * 200, 0);
        for (std::size_t slot = 0; slot < 8; ++slot)
            if (given.walls >> slot & 1) level.walk[std::size_t(kAt + kRoundY[slot]) * 200 + std::size_t(kAt + kRoundX[slot])] = 1;
        d2d::rules::Rng seed;
        seed.low = given.seed[0]; seed.high = given.seed[1];
        std::vector<d2d::game::Missile> laid;
        const float centre = (float(kAt) + 0.5f) / 5;
        blood_trail({ game_data, level, laid, 1000 }, { centre, centre, given.facing, given.bleed, given.mode == 3, given.extra, given.moves != 0 }, given.count, given.flag != 0, seed);
        bool same = laid.size() == given.drops.size() && seed.low == given.after[0] && seed.high == given.after[1];
        for (std::size_t index = 0; same && index < laid.size(); ++index) {
            const auto& made = laid[index];
            const auto& wanted = given.drops[index];
            same = int(std::floor(made.x * 5)) - kAt == wanted.x && int(std::floor(made.y * 5)) - kAt == wanted.y && made.info->id == wanted.id && made.visual_only;
        }
        dropped += int(given.drops.size());
        if (same) continue;
        ++differ;
        std::printf("mode %d bleed %d count %d facing %d walls %#x: %zu drops, %zu wanted\n", given.mode, given.bleed, given.count, given.facing, unsigned(given.walls), laid.size(), given.drops.size());
    }
    std::printf("%zu cases, %d drops, %d differ\n", cases.size(), dropped, differ);
    return differ == 0 && dropped > 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_blood_trail: %s\n", error.what());
    return 1;
}
