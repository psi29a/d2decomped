// SPDX-License-Identifier: GPL-3.0-or-later
// A d2d LAN game's ignore list on each screen, the host's and the joiners', as game.exe's TCP/IP client keeps one
// (party.md "The roster"). The host still drops by the squelch flag (World::hand_out_announced); the list is what
// keeps a squelched name silent after it leaves and joins again, its new record having no flags.
#pragma once

#include <ignore_list.hpp>
#include <party_hover.hpp>
#include <player_relations.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <string_view>

namespace d2d::client {

// A Party screen box click's part for the list (FUN_00479e20): the squelch box files the row's name, or drops it,
// by its new bit. False when the file couldn't be written.
[[nodiscard]] inline bool lan_squelch_click(d2d::rules::IgnoreList& list, const d2d::rules::PartyBoxClick& box, int flag, std::string_view name) {
    if (box.type == 0 || flag != int(d2d::rules::kRelationSquelched)) return true;
    return box.enable ? list.add(name) : list.remove(name);
}

// Whether a line is dropped: a listed speaker's chat (FUN_0049f490 tests S->C 0x26 alone, not the 0x5a notices).
[[nodiscard]] inline bool lan_line_ignored(const d2d::rules::IgnoreList& list, const d2d::game::ev::Message& message) {
    return message.kind == d2d::game::ev::Message::chat && list.ignores(message.name);
}

}  // namespace d2d::client
