// SPDX-License-Identifier: GPL-3.0-or-later
// The other players as candidates of a click's Skills.txt SearchEnemyNear pick
// (FUN_00467490, ClientSession::near_pick), apart from the session so a test can run them.
#pragma once

#include "unit_filing.hpp"

#include <search_enemy.hpp>
#include <search_walk.hpp>

#include <cstdint>
#include <span>
#include <vector>

namespace d2d::game {
struct Level;
struct UnitState;
struct View;
}

namespace d2d::client {

// Appends each of `view.others` to `units` (type 0; dead when a ghost or dead on the
// host; hit when hostile or named in `allied_players`) and its room entry to
// `listed`, in view order: its place in the client's room list from `filing`
// (none: the World's UnitState::room_stamp).
void add_near_players(const d2d::game::View& view, const d2d::game::Level* level,
                      std::vector<d2d::rules::NearUnit>& units, std::vector<d2d::rules::RoomUnit>& listed,
                      std::span<const std::uint32_t> allied_players = {}, const UnitFiling* filing = nullptr);

// FUN_00464f70's TargetAlly pass for a player, after FUN_00465c60's hostile gate.
[[nodiscard]] constexpr bool near_player_hit(bool hostile, bool allied) { return hostile || allied; }


// FUN_00465c60 with a pet target (a monster on the client's owner list, FUN_00479150:
// a merc or a summon). In town only the player's own, and only while a hand skill has
// TargetPet (its FUN_00464ec0 call); elsewhere the owner stands in for the pet: the
// player's own no (the same owner), another player's by the hostile flag toward that
// player (FUN_004dc440(8)).
[[nodiscard]] constexpr bool pet_interact(bool town, bool own, bool owner_hostile, bool target_pet) {
    return town ? own && target_pet : !own && owner_hostile;
}

// FUN_00466870's interact test of a pet: pet_interact, else FUN_00464ec0 (a TargetPet
// hand, the pet ours) or FUN_00464f70 (a TargetAlly hand, its owner in our party:
// FUN_0047a520, which for our own pet asks whether we're in one).
[[nodiscard]] constexpr bool pet_hit(bool town, bool own, bool owner_hostile, bool target_pet, bool target_ally, bool owner_in_party) {
    return pet_interact(town, own, owner_hostile, target_pet) || (target_pet && own) || (target_ally && owner_in_party);
}

// A pet as both searches take it: the View's merc and summons (ours), and the party's.
// alive: neither in DT nor DD; owner: its player's id.
struct NearPet {
    const d2d::game::UnitState* unit = nullptr;
    int id = -1, type = -1;
    std::uint32_t owner = 0;
    bool own = false, alive = true;
};
[[nodiscard]] std::vector<NearPet> near_pets(const d2d::game::View& view);

// FUN_004dc440(local, other, 8): our hostile flag toward player `id` (View::OtherPlayer
// hostile); a player not in the View, false.
[[nodiscard]] bool player_hostile(const d2d::game::View& view, std::uint32_t id);

}  // namespace d2d::client
