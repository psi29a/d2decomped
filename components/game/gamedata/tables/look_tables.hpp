// SPDX-License-Identifier: GPL-3.0-or-later
// What a unit in its gear is drawn from: component codes, item pieces, colours.
#pragma once

#include <compcode.hpp>

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

namespace d2d::game {

struct LookTables {
    using Appearance = d2d::compcode::Appearance;
    std::vector<d2d::compcode::Entry> comp;         // appearance byte -> component
    std::unordered_map<std::string, d2d::compcode::Piece> item_pieces;
    d2d::compcode::Colours item_colours;
    std::optional<d2d::compcode::Types> item_types;    // ItemTypes' hierarchy (a state's itemtype)
    std::vector<std::uint8_t> colour_shifts;           // ACT1 PL2 +0x53500: 111 x 256
    // Items\Palette\<transform>.dat by Transform 1..8: 21 colours x 256.
    std::array<std::vector<std::uint8_t>, 9> colormaps;   // item code -> its layer, graphic, armour tiers
    std::array<Appearance, 7>         starting_gear{};  // per d2s class, CharStats.txt
};

}  // namespace d2d::game
