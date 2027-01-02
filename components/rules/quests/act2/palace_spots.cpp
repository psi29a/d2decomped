// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of palace_spots.hpp's functions; their notes are in the header.
#include "palace_spots.hpp"

#include <quest.hpp>

namespace d2d::rules {

PalaceSpots palace_spots(const QuestBits& game_bits, bool tombs_open, int tombs_state) {
    const bool tombs_early = tombs_open && tombs_state < 2;
    PalaceSpots spots;
    spots.outside = !quest::bit(game_bits, 8, 13) && !quest::bit(game_bits, 12, 13) && tombs_early;
    spots.guard = !quest::bit(game_bits, 14, 13);
    spots.palace = !(!quest::bit(game_bits, 8, 13) && !quest::bit(game_bits, 9, 13) && tombs_early);
    spots.palace_west = tombs_early;
    return spots;
}

}  // namespace d2d::rules
