// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Where a catapult's spotter calls its strike (FUN_005ee040 -> FUN_0064e7e0): the point it rolls by its target,
// moved to the nearest spot free of walls; none when neither its room nor its near list holds the point. The cases
// and their answers are game.exe's (tools/emu/catapult_strike.py --out). Made-up monster rows: no game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

struct Case { int x, y, target_x, target_y, spread; std::uint32_t low, high; const char* walls; int skill, at_x, at_y; };
constexpr Case kCases[] = {
#include "../catapult_strike_cases.inc"
};

constexpr int kSpotter = 516, kSide = 200, kFrame = 1000;      // the side: 5 rooms of 40 subtiles

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kFrigidHighlands;
    level.ds1 = d2d::ds1::Map(kSide / 5, kSide / 5, 1, 1);
    for (int room = 0; room < 25; ++room) level.rooms.push_back({ .x = room / 5 * 8, .y = room % 5 * 8, .width = 8, .height = 8 });
    return level;
}

void put_walls(Level& level, const char* walls) {
    level.walk.assign(std::size_t(kSide * kSide), 0);
    std::istringstream text(walls);
    for (std::string wall; std::getline(text, wall, ',');) {
        std::istringstream numbers(wall);
        int left = 0, top = 0, width = 0, height = 0, bits = 0;
        numbers >> left >> top >> width >> height >> bits;
        assert(numbers && left >= 0 && top >= 0 && width > 0 && height > 0 && left + width <= kSide && top + height <= kSide);
        for (int y = top; y < top + height; ++y)
            for (int x = left; x < left + width; ++x) level.walk[std::size_t(y * kSide + x)] |= std::uint16_t(bits);
    }
}

}  // namespace

int main() try {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_npc.resize(std::size_t(kSpotter + 1));
    auto& type = fixture.monster(kSpotter, "catapultspotter1");
    type.ai_name = "CatapultSpotter";
    type.diff[0].aidist = 200;
    data.mon_npc[std::size_t(kSpotter)].shape = UnitShape::monster(1, false, false, false);
    fixture.mon_level(1, 100, 10, 10, 10);
    Level level = make_level();
    const Crowd crowd;
    int differ = 0, strikes = 0;
    for (const auto& row : kCases) {
        put_walls(level, row.walls);
        type.diff[0].aip = { 100, 10, 0, row.spread, 3, 0, 0, 0 };
        d2d::rules::Rng rng{ 7 };
        std::vector<Monster> pack;
        auto& spotter = pack.emplace_back(make_monster(data, kSpotter, centre(row.x), centre(row.y), rng, 0));
        spotter.id = 1;
        spotter.aware = spotter.first_sight = true;
        spotter.ai_state3 = 1;
        spotter.seed.low = row.low; spotter.seed.high = row.high;
        std::array<Foe, 1> foes{};
        foes[0].id = 99; foes[0].x = centre(row.target_x); foes[0].y = centre(row.target_y);
        foes[0].size = 2; foes[0].alive = true; foes[0].threat = 14;
        std::vector<Missile> missiles;
        monster_update(data, level, spotter, foes, rng, kFrame * 40, 0.04f, crowd, missiles, pack);
        const bool strike = spotter.mode == "A1";
        const int skill = strike ? spotter.skill : 0, at_x = strike ? spotter.skill_x : 0, at_y = strike ? spotter.skill_y : 0;
        const bool same = skill == row.skill && at_x == row.at_x && at_y == row.at_y && spotter.ai_state3 == (row.skill ? kFrame : 1)
                       && (row.skill || spotter.next_act == std::uint32_t(kFrame + 15) * 40);
        if (!same && differ++ < 8)
            std::fprintf(stderr, "case %td: game.exe %d at %d %d, d2d %d at %d %d (%s, state3 %d)\n", &row - kCases, row.skill, row.at_x, row.at_y, skill, at_x, at_y, std::string(spotter.mode).c_str(), spotter.ai_state3);
        strikes += row.skill != 0;
    }
    std::printf("test_catapult_strike: %zu cases, %d strikes, %d differ\n", std::size(kCases), strikes, differ);
    assert(differ == 0 && strikes > 0);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_catapult_strike: %s\n", error.what());
    return 1;
}
