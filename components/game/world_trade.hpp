// SPDX-License-Identifier: GPL-3.0-or-later
// A trade between two players of the World: what each of them keeps while it
// lasts. The rules and the addresses are in world/player_trade.cpp.
#pragma once

#include <d2s_items.hpp>

#include <cstdint>
#include <optional>
#include <vector>

namespace d2d::game {

// One player's half of a trade (World::Player::trade). The items they offer
// stay in their list, on the trade page (item_panel::kTrade).
struct PlayerTrade {
    enum class State : std::uint8_t { none, asking, asked, open, accepted };
    // The items and hand skills as they were when the window opened: what a
    // trade that isn't completed gives back, and what a save meanwhile holds.
    struct Backup {
        std::vector<d2d::d2s::Item> items;
        std::optional<d2d::d2s::Item> held;
        std::uint32_t weapon_set = 0, left_skill = 0, right_skill = 0, left_swap = 0, right_swap = 0;
    };
    State state = State::none;
    int with = -1;                               // the other player's id
    int gold = 0;                                // the gold offered: still in the purse
    std::uint32_t revision = 0;                  // counts the changes to either offer: the same number on both sides
    std::optional<std::uint32_t> locked_until;   // no accept before then: an item was taken out of an offer
    std::optional<Backup> backup;                // while the window is open
    int walk = -1;                               // the player being walked up to, to ask them
    std::optional<std::uint32_t> ended_at;       // when the last trade ended
    std::optional<std::uint32_t> notice_at;      // when the last "busy" line went out
    // Asked, asking or trading: the player's interaction.
    [[nodiscard]] bool on() const { return state != State::none; }
    // The window is open.
    [[nodiscard]] bool open() const { return state >= State::open; }
};

}  // namespace d2d::game
