// SPDX-License-Identifier: GPL-3.0-or-later
// Where the stick's walk is sent, so the hero goes the thumb's own way. docs/design/controller-touch.md "The pages".
#pragma once

#include <missiles.hpp>
#include <monsters.hpp>

#include <cmath>
#include <cstdint>
#include <numbers>
#include <optional>
#include <utility>
#include <vector>

namespace d2d::client::touch {

/**
 * From (x, y), in cells, along the direction (way_x, way_y) of length 1. A walk ends on the middle of a subtile, so of those
 * ahead it's the one nearest the line. Under 18 subtiles off, where the game looks for a way round what stands there
 * (rules::player_path); past that the hero stops at it or slides along.
 */
[[nodiscard]] inline std::pair<float, float> walk_goal(float x, float y, float way_x, float way_y) {
    constexpr float kSubtiles = 5.f, kNearest = 14.f, kFurthest = 17.25f, kStep = .25f;
    std::pair<float, float> best{ x, y };
    float least = std::numbers::pi_v<float>;
    for (float away = kNearest; away <= kFurthest; away += kStep) {
        const float to_x = (std::floor(x * kSubtiles + way_x * away) + .5f) / kSubtiles, to_y = (std::floor(y * kSubtiles + way_y * away) + .5f) / kSubtiles;
        const float across = (to_x - x) * way_y - (to_y - y) * way_x, along = (to_x - x) * way_x + (to_y - y) * way_y;
        const float off = std::abs(std::atan2(across, along));
        if (off < least - 1e-4f) { least = off; best = { to_x, to_y }; }
    }
    return best;
}

/** The thumb's way and the hero's step when they last went on (a step of 0 is none yet), and where they last turned back. */
struct LastWalk {
    float way_x = 0.f, way_y = 0.f, step_x = 0.f, step_y = 0.f;
    std::optional<std::pair<float, float>> turned = {};
};

/**
 * walk_goal from (raw_x, raw_y), in 16.16 subtiles, where the hero can't always go: `blocked` tells a subtile the hero can't stand on.
 * Each goal is walked ahead by the game's own rules first. Where the plain one would stop the hero, turn them back or catch
 * on a corner, it's the nearest way to the thumb's that goes on, so a slanted push slides along a wall, and only a straight one stops.
 * None where the hero stands: a walk to the middle of their own subtile could be a step back, and the slide would start again from there.
 * With `last`, a hero whose thumb hasn't turned doesn't turn back either: of two ways round as good, they keep to the one they took.
 */
template <class Blocked>
[[nodiscard]] std::optional<std::pair<float, float>> walk_goal(std::uint32_t raw_x, std::uint32_t raw_y, float way_x, float way_y, LastWalk& last, Blocked&& blocked) {
    using Spot = std::pair<int, int>;
    constexpr float kSubtiles = 5.f, kFine = 65536.f, kGains = .5f, kGainsFar = 4.f, kCloser = .1f, kTurn = std::numbers::pi_v<float> / 36.f, kSameWay = .966f;   // 15 degrees
    constexpr int kAhead = 12, kFarAhead = 40, kTurns = 15, kVelocity = 2304;    // ticks; 5 degrees each; a run's
    const int here_x = int(raw_x >> 16), here_y = int(raw_y >> 16);
    const float x = float(raw_x) / kFine, y = float(raw_y) / kFine;
    const auto middle = [](const Spot& spot) { return std::pair{ (float(spot.first) + .5f) / kSubtiles, (float(spot.second) + .5f) / kSubtiles }; };
    if (last.way_x * way_x + last.way_y * way_y < kSameWay) last = {};
    const bool may_turn = !last.turned || (x - last.turned->first) * way_x + (y - last.turned->second) * way_y >= kGainsFar;
    const auto goes_on = [&](Spot end, bool search, bool far_off = false) {
        std::vector<Spot> path;
        if (auto line = end; rules::straight_line(here_x, here_y, line, blocked)) path = { end };
        else if (search && (!blocked(end.first, end.second) || rules::end_walk_back(here_x, here_y, end.first, end.second, true, blocked)))
            path = rules::player_path(here_x, here_y, end.first, end.second, 0, false, blocked);
        if (path.empty()) return false;
        auto at_x = raw_x, at_y = raw_y;
        std::size_t point = 0;
        bool hit = false;
        float step_x = 0.f, step_y = 0.f;
        for (int tick = 0; tick < (far_off ? kFarAhead : kAhead) && rules::walk_frame(at_x, at_y, path, point, kVelocity, blocked, &hit); ++tick)
            if (tick == 0) { step_x = float(std::int32_t(at_x - raw_x)); step_y = float(std::int32_t(at_y - raw_y)); }
        const bool back = step_x * last.step_x + step_y * last.step_y < 0.f;
        if (back && !(far_off && may_turn)) return false;
        const bool goes = !hit && (float(std::int32_t(at_x - raw_x)) * way_x + float(std::int32_t(at_y - raw_y)) * way_y) / kFine >= (far_off ? kGainsFar : kGains);
        if (goes) last = { way_x, way_y, step_x, step_y, back ? std::optional{ std::pair{ x, y } } : last.turned };
        return goes;
    };
    const auto plain = walk_goal(x / kSubtiles, y / kSubtiles, way_x, way_y);
    Spot end{ int(std::floor(plain.first * kSubtiles)), int(std::floor(plain.second * kSubtiles)) };
    if (goes_on(end, true)) return plain;
    for (const float away : { 5.f, 3.f })
        for (int turns = 1; turns <= kTurns; ++turns)
            for (const float side : { 1.f, -1.f }) {
                const float turn = side * float(turns) * kTurn, along = std::cos(turn), across = std::sin(turn);
                const Spot beside{ int(std::floor(x + (way_x * along - way_y * across) * away)), int(std::floor(y + (way_x * across + way_y * along) * away)) };
                if (goes_on(beside, false)) return middle(beside);
            }
    if (goes_on(end, true, true)) return plain;                  // further round; turning back for it once, then only from further on
    rules::straight_line(here_x, here_y, end, blocked);          // up to what's in the way
    if (end == Spot{ here_x, here_y }) return std::nullopt;
    const auto furthest = middle(end);
    const float off_x = furthest.first * kSubtiles - x, off_y = furthest.second * kSubtiles - y;
    if (off_x * way_x + off_y * way_y < kCloser || off_x * last.step_x + off_y * last.step_y < 0.f) return std::nullopt;
    return furthest;
}

}  // namespace d2d::client::touch
