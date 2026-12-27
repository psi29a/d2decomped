// SPDX-License-Identifier: GPL-3.0-or-later
// A leap in a joined game: the host sends only its start, and each client flies the leaper itself.
#pragma once

#include <motion.hpp>
#include <sequences.hpp>

#include <cstdint>
#include <span>
#include <utility>

namespace d2d::client {

// Where a leaper is, in cells: its arc while it's in the air (no frames: it isn't) and its sequence's row.
struct LeapPose {
    float x = 0, y = 0;
    d2d::rules::Toss jump;
    int jump_step = 0;
    int row = 0;
    bool over = false;               // the sequence has run out
};

class HostLeap {
public:
    // From `began`, a row each `row_ms`, taking off at `takeoff` and landing at `landing` or when it gets there, whichever
    // is later. `velocity`: its class's or MonStats' Run.
    HostLeap(std::pair<float, float> from, std::pair<float, float> goal, int takeoff, int landing, int rows, std::uint32_t row_ms, int velocity, std::uint32_t began);
    [[nodiscard]] LeapPose at(std::uint32_t now_ms) const;

private:
    std::pair<float, float> from_, to_;
    d2d::rules::Toss toss_;
    int landing_ = 0, rows_ = 0;
    std::uint32_t row_ms_ = 40, began_ = 0, takes_off_ = 0, lands_ = 0;
    float length_ = 0, pace_ = 0;    // cells, and cells a frame
};

// The rows of a sequence's first two event-1 frames, -1 for one it lacks.
[[nodiscard]] std::pair<int, int> leap_rows(std::span<const d2d::rules::SeqFrame> rows);

}  // namespace d2d::client
