// SPDX-License-Identifier: GPL-3.0-or-later
// A box click on the Party screen in a game game.exe hosts (NetGame::relation).
#pragma once

#include "panels/party.hpp"

#include <party_hover.hpp>

#include <cstdint>

namespace d2d::client {

// What the click asks for: C->S 0x5d's type and on (type 0: send nothing), and whether we're out of our party at once.
struct RosterClick { rules::PartyBoxClick sent; bool leaves_party = false; };

// Clicks `player`'s box for the relation `flag` (1 loot, 2 not heard, 4 squelched, 8 hostile), and flips the flag on its record.
[[nodiscard]] RosterClick roster_box_click(PartyRoster& roster, std::uint32_t own_id, std::uint32_t player, int flag);

}  // namespace d2d::client
