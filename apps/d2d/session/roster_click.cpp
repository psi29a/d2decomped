// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for session/roster_click.hpp.
#include "session/roster_click.hpp"

#include "panels/party.hpp"

#include <party_hover.hpp>
#include <player_relations.hpp>

#include <cstdint>

namespace d2d::client {

// FUN_00479da0, FUN_00479de0, FUN_00479e20, FUN_00479fe0: no record, no click. Hostile turned on toward someone in our own
// party (0x47a042..0x47a05b, record +0x22) also runs FUN_00479f60, which takes our record out of it. That function sends
// nothing: the 0x5e 9 is LEAVE's own (FUN_00479fc0), and here the host does the leaving (FUN_005a5e50).
RosterClick roster_box_click(PartyRoster& roster, std::uint32_t own_id, std::uint32_t player, int flag) {
    auto* record = roster.find(player);
    if (!record) return {};
    const auto box = rules::party_box_click(flag, record->flags, record->level);
    if (box.type == 0) return {};
    record->flags ^= flag;                                                        // FUN_00479d30
    const auto* own = roster.find(own_id);
    const bool shared = record->party != 0xffff && own && own->party == record->party;
    return { box, flag == int(rules::kRelationHostile) && box.enable && shared };
}

}  // namespace d2d::client
