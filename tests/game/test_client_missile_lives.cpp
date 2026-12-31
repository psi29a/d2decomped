// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Client missile do 60, 27 and 51 (Hurricane's debris, Mephisto's fire wall makers, the recycler delays) frame by frame,
// as game.exe runs their whole lives (tools/emu/client_missile_lives.py):
//   test_client_missile_lives          the recorded cases (client_missile_lives_cases.inc)
//   test_client_missile_lives CASES    d2d's lines for its case file

#include "../case_input.hpp"

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <format>
#include <fstream>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kAt = 200;                                 // the start's subtile, each way
constexpr std::uint32_t kMade = 4000;

struct Case {
    int what = 0, off_x = 0, off_y = 0, way_x = 0, way_y = 0, velocity = 0, frames = 1;
    std::array<int, 4> params{};
    std::uint32_t low = 0, high = 0;
};

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }

std::string life(const Level& level, const Case& given) {
    GameData::MissileInfo first, second, row;
    first.id = 2; first.range = 100;
    second.id = 3; second.range = 100;
    row.id = 1; row.clt_do = given.what; row.range = given.frames;
    row.max_vel = 255;
    row.clt_params = { given.params[0], given.params[1], given.params[2], given.params[3], 0 };
    row.clt_sub_info = &first; row.clt_sub2_info = &second;
    Missile made;
    made.info = &row;
    made.x = made.y = centre(kAt);
    made.born = kMade; made.dies = kMade + std::uint32_t(given.frames) * 40;
    made.visual_only = true; made.level = 1;
    made.client_seed.low = given.low; made.client_seed.high = given.high;
    made.client_seeded = true;
    if (given.what != 51) {
        const bool round = given.what == 60;
        const int to_x = round ? given.off_y : given.way_x, to_y = round ? -given.off_x : given.way_y;
        const float length = std::hypot(float(to_x), float(to_y)), speed = missile_speed(given.velocity);
        made.velocity_x = float(to_x) / length * speed; made.velocity_y = float(to_y) / length * speed;
        made.aim_at = std::pair{ centre(kAt + to_x), centre(kAt + to_y) };
        made.way_x = given.way_x; made.way_y = given.way_y;
        made.target_x = centre(kAt - given.off_x); made.target_y = centre(kAt - given.off_y);
    }
    std::vector<Missile> missiles;
    missiles.push_back(std::move(made));
    d2d::rules::Rng rng{ 7 };
    std::array<Foe, 1> nobody{};
    std::string line;
    for (int run = 1; run <= given.frames; ++run) {
        const std::uint32_t now = kMade + std::uint32_t(run) * 40;
        missiles_update(level, missiles, std::span<Foe>(nobody.data(), 0), rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                        [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
        if (run > 1) line += " | ";
        const auto spot = [](float cells) { return int(std::floor(cells * 5)) - kAt; };
        for (const auto& laid : missiles)
            if (laid.info != &row && laid.born == now) line += std::format("{}@{},{} ", laid.info->id, spot(laid.x), spot(laid.y));
        const auto flies = std::ranges::find(missiles, &row, &Missile::info);
        assert((flies == missiles.end()) == (run == given.frames));
        if (flies == missiles.end()) line += "end";
        else if (!flies->launched) line += "0,0";
        else line += std::format("{},{}", std::int32_t(flies->flight.x) - (kAt << 16) - 0x8000, std::int32_t(flies->flight.y) - (kAt << 16) - 0x8000);
    }
    return line;
}

std::uint32_t fnv(std::string_view text) {
    std::uint32_t value = 0x811C9DC5;
    for (const char byte : text) value = (value ^ std::uint8_t(byte)) * 0x01000193;
    return value;
}

}  // namespace

int main(int argc, char** argv) try {
    Level open;
    open.ds1 = d2d::ds1::Map(80, 80, 1, 1);
    open.walk.assign(400 * 400, 0);
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error("no case file");
        for (Case given; d2d::test::read_case(input, given.what, given.off_x, given.off_y, given.way_x, given.way_y, given.velocity, given.frames, given.params[0], given.params[1],
                                              given.params[2], given.params[3], given.low, given.high);) {
            if (given.frames < 1 || given.frames > 200 || given.params[2] < 0 || given.params[2] > 100) throw std::invalid_argument("a case out of range");
            std::puts(life(open, given).c_str());
        }
        return 0;
    }
    struct Row { int what, off_x, off_y, way_x, way_y, velocity, frames, first, second, third, fourth; std::uint32_t low, high, line; };
    static constexpr Row kRows[] = {
#include "../client_missile_lives_cases.inc"
    };
    int cases = 0;
    for (const auto& row : kRows) {
        const auto line = life(open, { row.what, row.off_x, row.off_y, row.way_x, row.way_y, row.velocity, row.frames, { row.first, row.second, row.third, row.fourth }, row.low, row.high });
        if (fnv(line) != row.line) {
            std::fprintf(stderr, "case %d, do %d: %s\n", cases, row.what, line.c_str());
            return 1;
        }
        ++cases;
    }
    std::printf("OK: %d lives as game.exe's\n", cases);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_client_missile_lives: %s\n", error.what());
    return 1;
}
