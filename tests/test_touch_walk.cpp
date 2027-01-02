// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// test-includes: apps/d2d
// A thumb's walk over the game's own paths and steps: on its line in the open, and never stuck at what can be walked round.
#include "input/touch/walk_goal.hpp"

#include <missiles.hpp>
#include <monsters.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <numbers>
#include <utility>
#include <vector>

namespace {

constexpr int kFrom = 1000, kVelocity = 2304, kFrames = 100;  // a run's step, 4 s of it
struct Walked { int stops = 0, turns_back = 0; float worst = 0.f, along = 0.f; };

/** The stick held at `angle` in the world; each frame sends the walk anew, as the session does. */
template <class Solid>
Walked walk(float angle, Solid solid, float start_x = .5f, float start_y = .5f) {
    const auto blocked = [&](int x, int y) { return solid(x - kFrom, y - kFrom); };
    auto at_x = std::uint32_t((float(kFrom) + start_x) * 65536.f), at_y = std::uint32_t((float(kFrom) + start_y) * 65536.f);
    d2d::client::touch::LastWalk last;
    std::vector<std::pair<int, int>> path;
    std::size_t point = 0;
    std::pair<int, int> goal{};
    const auto cells = [](std::uint32_t fine) { return float(fine) / 65536.f / 5.f; };
    const float way_x = std::cos(angle), way_y = std::sin(angle), from_x = cells(at_x), from_y = cells(at_y);
    Walked out;
    float last_x = 0.f, last_y = 0.f;
    for (int frame = 0; frame < kFrames; ++frame) {
        const float x = cells(at_x), y = cells(at_y);
        const auto sent = d2d::client::touch::walk_goal(at_x, at_y, way_x, way_y, last, blocked);
        if (!sent) { ++out.stops; path.clear(); continue; }
        const std::pair<int, int> next{ int(std::floor(sent->first * 5.f)), int(std::floor(sent->second * 5.f)) };
        if (path.empty() || next != goal) {
            goal = next;
            auto [end_x, end_y] = next;
            path.clear();
            point = 0;
            const int here_x = int(at_x >> 16), here_y = int(at_y >> 16);
            if (!blocked(end_x, end_y) || d2d::rules::end_walk_back(here_x, here_y, end_x, end_y, true, blocked)) path = d2d::rules::player_path(here_x, here_y, end_x, end_y, 0, false, blocked);
        }
        if (path.empty() || !d2d::rules::walk_frame(at_x, at_y, path, point, kVelocity, blocked)) path.clear();
        const float step_x = cells(at_x) - x, step_y = cells(at_y) - y;
        if (std::hypot(step_x, step_y) < .03f) { ++out.stops; continue; }
        if (step_x * last_x + step_y * last_y < 0.f) ++out.turns_back;
        last_x = step_x; last_y = step_y;
        out.worst = std::max(out.worst, std::abs(std::atan2(step_x * way_y - step_y * way_x, step_x * way_x + step_y * way_y)) * 180.f / std::numbers::pi_v<float>);
    }
    out.along = (cells(at_x) - from_x) * way_x + (cells(at_y) - from_y) * way_y;
    return out;
}

}  // namespace

int main() try {
    for (int degrees = 0; degrees < 360; degrees += 7) {
        const auto open = walk(float(degrees) * std::numbers::pi_v<float> / 180.f, [](int, int) { return false; });
        assert(open.stops == 0 && open.worst < 2.5f);
    }
    int stops = 0;
    for (int degrees = -60; degrees <= 60; degrees += 7) {
        const float angle = float(degrees) * std::numbers::pi_v<float> / 180.f;
        const auto rock = walk(angle, [](int x, int y) { return x >= 19 && x < 24 && std::abs(y) <= 2; });
        const auto trees = walk(angle, [](int x, int y) { return std::abs(x) + std::abs(y) > 6 && (x % 17 + 17) % 17 < 3 && ((y + 5 * (x / 17)) % 13 + 13) % 13 < 3; });
        stops += rock.stops + trees.stops;
        assert(rock.along > 10.f && trees.along > 10.f);      // of 11.25
    }
    // Indoors, with solid rock past the walls: a slanted push goes along them, and straight into one the hero stands.
    for (int degrees = 0; degrees <= 180; degrees += 10) {
        const auto hall = walk(float(degrees) * std::numbers::pi_v<float> / 180.f, [](int, int y) { return std::abs(y) >= 7; });
        assert(degrees == 90 ? hall.stops > 60 : hall.stops == 0);
        const auto doors = walk(float(degrees) * std::numbers::pi_v<float> / 180.f, [](int x, int y) { return std::abs(y) >= 7 && std::abs(y) < 9 && (x % 30 + 30) % 30 >= 7; });
        assert(doors.stops <= 1);                            // a doorway 7 wide in every 30
    }
    // Rooms with a door in each wall: whatever the push, the hero doesn't shake back and forth between two ways round.
    int back = 0;
    for (int degrees = 5; degrees < 360; degrees += 15)
        back += walk(float(degrees) * std::numbers::pi_v<float> / 180.f, [](int x, int y) {
            const int across = ((x + 21) % 34 + 34) % 34, down = ((y + 63) % 34 + 34) % 34;
            return (across < 2 && (down < 9 || down >= 15)) || (down < 2 && (across < 17 || across >= 23));
        }).turns_back;
    std::printf("turned back: %d\n", back);
    assert(back <= 10);                                      // 24 without `blocked`
    // Spots where the hero swapped between two places in the real game: a cave's corner, a short wall, a post, a block's corner.
    // The hero is a plus of five subtiles, as the game has it.
    struct Corner { float x, y, way_x, way_y; bool (*wall)(int, int); };
    constexpr std::array kCorners{
        Corner{ 18.5f, 17.6f, .84f, .54f, [](int x, int y) { return x >= 20 || y >= 20; } },
        Corner{ 49.3f, 23.5f, -.06f, 1.f, [](int x, int y) { return y >= 25 && x >= 47 && x <= 52; } },
        Corner{ 38.1f, 75.f, .06f, -1.f, [](int x, int y) { return x >= 35 && x <= 37 && y == 73; } },
        Corner{ 38.8f, 98.2f, .67f, .75f, [](int x, int y) { return (x >= 39 && y >= 100) || (x >= 40 && y >= 99); } },
    };
    for (const auto& corner : kCorners)
        for (float off_x = -.4f; off_x < .5f; off_x += .2f)
            for (float off_y = -.4f; off_y < .5f; off_y += .2f) {
                const auto pushed = walk(std::atan2(corner.way_y, corner.way_x), [&](int x, int y) {
                    return corner.wall(x, y) || corner.wall(x + 1, y) || corner.wall(x - 1, y) || corner.wall(x, y + 1) || corner.wall(x, y - 1);
                }, corner.x + off_x, corner.y + off_y);
                assert(pushed.turns_back <= 1);              // up to 90 before the hero could stand
            }
    // Walled in, off the middle of their own subtile: no step to it.
    for (const float off : { .125f, .5f, .875f })
        for (const float way : { 1.f, -1.f }) {
            d2d::client::touch::LastWalk last;
            const auto sent = d2d::client::touch::walk_goal(std::uint32_t((kFrom + off) * 65536.f), std::uint32_t((kFrom + .5f) * 65536.f), way, 0.f, last, [](int x, int y) { return x != kFrom || y != kFrom; });
            assert(!sent);
        }
    std::printf("stops: %d\n", stops);
    assert(stops <= 12);                                     // 69 with a goal 30 subtiles off
    std::puts("OK: a thumb's walk keeps its line and goes round what stands in it");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_walk: %s\n", error.what());
    return 1;
}
