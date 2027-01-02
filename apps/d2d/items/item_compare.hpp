// SPDX-License-Identifier: GPL-3.0-or-later
// What wearing one item in place of another changes, from the two hover texts. d2d's own.
#pragma once

#include <item_text.hpp>

#include <span>
#include <string>
#include <vector>

namespace d2d::client {

struct ItemDifference {
    std::string text;
    bool better = false;
    std::string worn, change;                                // the same in two columns: the worn one's line, and what changes in it
};

/**
 * `labels` are the lines with a value of their own (defense, damage, the chance to block), compared by their middle;
 * the properties in blue are compared where they differ in one number, else given as gained or lost.
 * `less_is_better` are the words of those that help the lower they are, as Requirements.
 */
[[nodiscard]] std::vector<ItemDifference> item_differences(std::span<const d2d::game::TextLine> now, std::span<const d2d::game::TextLine> worn, std::span<const std::string> labels,
                                                            std::span<const std::string> less_is_better);

}  // namespace d2d::client
