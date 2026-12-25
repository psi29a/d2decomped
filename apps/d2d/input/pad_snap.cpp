// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for input/pad_snap.hpp.
#include "input/pad_snap.hpp"

#include <algorithm>
#include <cstdlib>
#include <span>

namespace d2d::client::pad {

// The smallest box there; of two as small (a held item's places overlap) the one whose centre is nearer.
int box_at(std::span<const SnapBox> boxes, int at_x, int at_y) {
    int best = -1, best_area = 0, best_off = 0;
    for (int index = 0; index < int(boxes.size()); ++index) {
        const auto& box = boxes[std::size_t(index)];
        if (!box.contains(at_x, at_y)) continue;
        const int area = box.width * box.height, off = std::abs(box.centre_x() - at_x) + std::abs(box.centre_y() - at_y);
        if (best < 0 || area < best_area || (area == best_area && off < best_off)) { best = index; best_area = area; best_off = off; }
    }
    return best;
}

// Distances are between edges, not centres: a big item's centre is far from
// the small one beside it, and centres alone would step over the small one.
// A box in line with the point wins over one that isn't.
int box_step(std::span<const SnapBox> boxes, int from_x, int from_y, int dir_x, int dir_y) {
    const int here = box_at(boxes, from_x, from_y);
    const SnapBox start = here >= 0 ? boxes[std::size_t(here)] : SnapBox{ .x = from_x, .y = from_y, .width = 1, .height = 1 };
    const bool sideways = dir_x != 0;
    const int sign = sideways ? dir_x : dir_y;
    if (sign == 0) return -1;
    int best = -1, best_score = 0;
    for (int index = 0; index < int(boxes.size()); ++index) {
        if (index == here) continue;
        const auto& box = boxes[std::size_t(index)];
        const int along = ((sideways ? box.centre_x() : box.centre_y()) - (sideways ? from_x : from_y)) * sign;
        if (along < 4) continue;                       // behind, or beside
        const int near_edge = sideways ? (sign > 0 ? box.x : -(box.x + box.width)) : (sign > 0 ? box.y : -(box.y + box.height));
        const int far_edge = sideways ? (sign > 0 ? start.x + start.width : -start.x) : (sign > 0 ? start.y + start.height : -start.y);
        const int gap = std::max(near_edge - far_edge, 0);
        const int cross_from = sideways ? from_y : from_x;
        const int cross_low = sideways ? box.y : box.x, cross_size = sideways ? box.height : box.width;
        const int off = std::max({ cross_low - cross_from, cross_from - (cross_low + cross_size - 1), 0 });
        const int centre_off = std::abs(cross_low + cross_size / 2 - cross_from);
        const int score = gap * 8 + off * 20 + along + centre_off;
        if (best < 0 || score < best_score) { best = index; best_score = score; }
    }
    return best;
}

int box_near(std::span<const SnapBox> boxes, int at_x, int at_y, SnapSide side, bool items_only) {
    int best = -1, best_distance = 0;
    for (int index = 0; index < int(boxes.size()); ++index) {
        const auto& box = boxes[std::size_t(index)];
        if (box.side != side || (items_only && box.item < 0)) continue;
        const int across = box.centre_x() - at_x, down = box.centre_y() - at_y;
        if (const int distance = across * across + down * down; best < 0 || distance < best_distance) { best = index; best_distance = distance; }
    }
    return best;
}

int box_nearest(std::span<const SnapBox> boxes, int at_x, int at_y) {
    int best = -1, best_distance = 0;
    for (int index = 0; index < int(boxes.size()); ++index) {
        const auto& box = boxes[std::size_t(index)];
        const int across = box.centre_x() - at_x, down = box.centre_y() - at_y;
        if (const int distance = across * across + down * down; best < 0 || distance < best_distance) { best = index; best_distance = distance; }
    }
    return best;
}

SnapSide side_jump(std::span<const SnapBox> boxes, SnapSide from) {
    if (from != SnapSide::Bag) return SnapSide::Bag;
    return std::ranges::any_of(boxes, [](const SnapBox& box) { return box.side == SnapSide::Left; }) ? SnapSide::Left : SnapSide::Body;
}

}  // namespace d2d::client::pad
