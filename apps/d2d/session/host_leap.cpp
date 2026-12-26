// SPDX-License-Identifier: GPL-3.0-or-later
#include "session/host_leap.hpp"

#include <ai.hpp>
#include <monsters.hpp>
#include <motion.hpp>
#include <sequences.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>
#include <utility>

namespace d2d::client {

// FUN_004c8c60 / FUN_004c8ed0: the first event takes off (FUN_004c85b0: a path to the landing at the Run velocity, FUN_004c8670:
// the arc), the second lands (FUN_004c8970), held a row back until the unit stands there.
HostLeap::HostLeap(std::pair<float, float> from, std::pair<float, float> goal, int takeoff, int landing, int rows, std::uint32_t row_ms, int velocity, std::uint32_t began)
    : from_(from), to_(goal), landing_(landing), rows_(rows), row_ms_(std::max<std::uint32_t>(row_ms, 1)), began_(began),
      takes_off_(began + std::uint32_t(takeoff) * row_ms_), length_(std::hypot(goal.first - from.first, goal.second - from.second)),
      pace_(d2d::game::leap_cells_per_frame(std::max(velocity, 1))) {
    const auto apart = [](float there, float here) { return int(std::floor(there * 5)) - int(std::floor(here * 5)); };
    toss_ = d2d::rules::leap_toss(d2d::rules::ai_distance(apart(goal.first, from.first), apart(goal.second, from.second)), std::max(velocity, 1));
    const auto flight = std::uint32_t(std::ceil(length_ / pace_ - 1e-3f)) * 40;
    lands_ = began + std::max(std::uint32_t(landing) * row_ms_, std::uint32_t(takeoff) * row_ms_ + flight);
}

LeapPose HostLeap::at(std::uint32_t now_ms) const {
    LeapPose pose{ .x = from_.first, .y = from_.second };
    const auto since = [now_ms](std::uint32_t then) { return std::int32_t(now_ms - then); };
    if (since(lands_) >= 0) {
        pose.x = to_.first; pose.y = to_.second;
        pose.row = landing_ + int(std::uint32_t(since(lands_)) / row_ms_);
        pose.over = pose.row >= rows_;
        pose.row = std::min(pose.row, rows_ - 1);
        return pose;
    }
    pose.row = std::min(int(std::uint32_t(std::max(since(began_), 0)) / row_ms_), landing_ - 1);
    if (since(takes_off_) < 0) return pose;
    const auto flown = std::uint32_t(since(takes_off_));
    const float done = length_ > 0 ? d2d::game::leap_moved(pace_, flown, length_) / length_ : 1.f;
    pose.x += (to_.first - from_.first) * done;
    pose.y += (to_.second - from_.second) * done;
    pose.jump = toss_;
    pose.jump_step = int(flown / 40);
    return pose;
}

std::pair<int, int> leap_rows(std::span<const d2d::rules::SeqFrame> rows) {
    std::pair found{ -1, -1 };
    for (int row = 0; row < int(rows.size()); ++row) {
        if (rows[std::size_t(row)].event != 1) continue;
        if (found.first < 0) found.first = row;
        else { found.second = row; break; }
    }
    return found;
}

}  // namespace d2d::client
