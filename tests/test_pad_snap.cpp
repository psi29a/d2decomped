// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/pad_snap.cpp
// The d-pad's steps between an item screen's boxes: every box can be
// reached, a small item beside a big one is not stepped over, and LT's sides.
#include "input/pad_snap.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <random>
#include <utility>
#include <vector>

using namespace d2d::client::pad;

namespace {

constexpr int kCell = 29;

// A bag of `cols` x `rows` filled at random with items of real sizes, the rest free cells.
std::vector<SnapBox> random_bag(std::mt19937& random, int left, int top, int cols, int rows, SnapSide side) {
    std::vector<SnapBox> boxes;
    std::vector<bool> taken(std::size_t(cols * rows));
    static constexpr std::pair<int, int> kSizes[] = { { 1, 1 }, { 2, 1 }, { 1, 2 }, { 2, 2 }, { 1, 3 }, { 2, 3 }, { 1, 4 }, { 2, 4 } };
    for (int attempt = 0; attempt < 24; ++attempt) {
        const auto [width, height] = kSizes[random() % std::size(kSizes)];
        const int column = int(random() % unsigned(cols)), row = int(random() % unsigned(rows));
        if (column + width > cols || row + height > rows) continue;
        bool free = true;
        for (int y = row; y < row + height; ++y)
            for (int x = column; x < column + width; ++x) free = free && !taken[std::size_t(y * cols + x)];
        if (!free) continue;
        for (int y = row; y < row + height; ++y)
            for (int x = column; x < column + width; ++x) taken[std::size_t(y * cols + x)] = true;
        boxes.push_back({ .x = left + column * kCell, .y = top + row * kCell, .width = width * kCell, .height = height * kCell, .side = side, .item = attempt });
    }
    for (int row = 0; row < rows; ++row)
        for (int column = 0; column < cols; ++column)
            if (!taken[std::size_t(row * cols + column)])
                boxes.push_back({ .x = left + column * kCell, .y = top + row * kCell, .width = kCell, .height = kCell, .side = side });
    return boxes;
}

int reached(const std::vector<SnapBox>& boxes) {
    std::vector<bool> seen(boxes.size());
    std::vector<int> open{ 0 };
    seen[0] = true;
    int count = 1;
    while (!open.empty()) {
        const auto& box = boxes[std::size_t(open.back())];
        open.pop_back();
        for (const auto& [dir_x, dir_y] : { std::pair{ 1, 0 }, std::pair{ -1, 0 }, std::pair{ 0, 1 }, std::pair{ 0, -1 } })
            if (const int next = box_step(boxes, box.centre_x(), box.centre_y(), dir_x, dir_y); next >= 0 && !seen[std::size_t(next)]) {
                seen[std::size_t(next)] = true;
                ++count;
                open.push_back(next);
            }
    }
    return count;
}

}  // namespace

int main() try {
    std::mt19937 random(7);
    int missed = 0;
    for (int round = 0; round < 2000; ++round) {
        auto boxes = random_bag(random, 418, 315, 10, 4, SnapSide::Bag);
        for (const auto& box : random_bag(random, 96, 123, 10, 10, SnapSide::Left)) boxes.push_back(box);
        for (const int left : { 195, 248, 300, 352 }) boxes.push_back({ .x = left, .y = 444, .width = 32, .height = 32, .name = "button" });
        missed += int(boxes.size()) - reached(boxes);
    }
    std::printf("boxes missed: %d\n", missed);
    assert(missed == 0);

    // A 1x1 beside a 2x4: right from the big one lands on it, though its centre is far off the line.
    const std::vector<SnapBox> beside = { { .x = 0, .y = 0, .width = 58, .height = 116, .item = 1 }, { .x = 58, .y = 0, .width = 29, .height = 29, .item = 2 },
                                          { .x = 200, .y = 40, .width = 29, .height = 29, .item = 3 } };
    assert(box_step(beside, 29, 58, 1, 0) == 1);
    assert(box_step(beside, 29, 58, -1, 0) == -1);
    assert(box_at(beside, 70, 10) == 1 && box_at(beside, 150, 10) == -1);
    // A two-cell item's places overlap: the nearer centre's, whichever comes first.
    const std::vector<SnapBox> places{ { .x = 0, .y = 0, .width = 58, .height = 29 }, { .x = 29, .y = 0, .width = 58, .height = 29 } };
    assert(box_at(places, 32, 14) == 0 && box_at(places, 55, 14) == 1);

    // LT: bag to the left panel and back; with no left panel, bag to body and back.
    const std::vector<SnapBox> alone = { { .width = 1, .height = 1, .side = SnapSide::Bag }, { .width = 1, .height = 1, .side = SnapSide::Body } };
    assert(side_jump(beside, SnapSide::Bag) == SnapSide::Left && side_jump(beside, SnapSide::Left) == SnapSide::Bag);
    assert(side_jump(alone, SnapSide::Bag) == SnapSide::Body && side_jump(alone, SnapSide::Body) == SnapSide::Bag);
    assert(box_near(beside, 190, 50, SnapSide::Left, true) == 2 && box_near(beside, 0, 0, SnapSide::Bag) == -1);
    std::puts("ok: every box reached, small items not stepped over, LT's sides");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
