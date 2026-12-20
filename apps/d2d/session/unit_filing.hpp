// SPDX-License-Identifier: GPL-3.0-or-later
// The order the client's room lists hold the players and monsters in: each unit at its room's
// head as it came, or as the client last moved it into the room.
#pragma once

#include <cstdint>
#include <map>
#include <span>
#include <utility>
#include <vector>

namespace d2d::client {

// A unit arrives at its room's head (d2d_unit_link_in): one made while its room is in play
// alone, as the server made it; a room coming into play (FUN_00537b50 -> FUN_0053a8e0) sends its
// units from the server room's head, newest first, so the client lists those oldest first. Each
// frame FUN_00465aa0's sync (FUN_00465070, a single-player client) gives every player, then
// every monster, the server's path (its flag 0x20 too: FUN_00648770 -> FUN_00648750); one whose subtile left its room goes to the new room's head
// (FUN_00650c20 -> FUN_0064fb90 -> FUN_0064fad0) in the tables' walk: bucket id & 0x7f from 0
// up, each chain highest id first (FUN_00463c90, FUN_00463a50). `stamps`: the head is the highest.
struct UnitFiling {
    // type: 0 a player, 1 a monster (a pet too); server_stamp: its place in the server's room list (UnitState::room_stamp).
    struct Unit { int type = 1; std::uint32_t id = 0; int room = -1; std::uint32_t server_stamp = 0; };
    struct Filed { int room = -1; std::uint32_t stamp = 0; };
    std::map<std::pair<int, std::uint32_t>, Filed> filed;
    std::uint32_t next = 1;
    std::vector<int> rooms;                       // the rooms in play as last seen

    // `units`: every player and monster the View has; `in_play`: the near list of the player's room now.
    // A level change: clear() first.
    void step(std::span<const Unit> units, std::span<const int> in_play);
    void clear() { filed.clear(); rooms.clear(); }
    // Its stamp, 0 when it isn't filed.
    [[nodiscard]] std::uint32_t of(int type, std::uint32_t id) const;
};

}  // namespace d2d::client
