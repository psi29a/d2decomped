// SPDX-License-Identifier: GPL-3.0-or-later
// The boxes a pad's d-pad steps between on an item screen: cells, items,
// body slots and buttons, each on one side of the screen.
#pragma once

#include <span>
#include <string>

namespace d2d::client::pad {

// Where a box is: the left panel (stash, Cube, shop, mercenary, character), the bag, or the body slots.
enum class SnapSide { Left, Bag, Body };

struct SnapBox {
    int x = 0, y = 0, width = 0, height = 0;
    SnapSide side = SnapSide::Left;
    int item = -1;                                // the item on it, by id
    std::string name{};                           // a button's, for its prompt
    bool button = false;                          // the box is a button's own edges: it lights, where a cell or an item has a frame
    [[nodiscard]] int centre_x() const { return x + width / 2; }
    [[nodiscard]] int centre_y() const { return y + height / 2; }
    [[nodiscard]] bool contains(int at_x, int at_y) const { return at_x >= x && at_x < x + width && at_y >= y && at_y < y + height; }
};

// The smallest box under a point, or -1.
[[nodiscard]] int box_at(std::span<const SnapBox> boxes, int at_x, int at_y);
// The next box one step (dir_x, dir_y: -1, 0 or 1) from a point, or -1.
[[nodiscard]] int box_step(std::span<const SnapBox> boxes, int from_x, int from_y, int dir_x, int dir_y);
// The box nearest a point on `side`, or -1. `items_only` passes over boxes with no item.
[[nodiscard]] int box_near(std::span<const SnapBox> boxes, int at_x, int at_y, SnapSide side, bool items_only = false);
// The box nearest a point, on either side; -1 with none.
[[nodiscard]] int box_nearest(std::span<const SnapBox> boxes, int at_x, int at_y);
// The side LT jumps to: between the bag and the left panel, or the bag and the body with no left panel.
[[nodiscard]] SnapSide side_jump(std::span<const SnapBox> boxes, SnapSide from);

}  // namespace d2d::client::pad
