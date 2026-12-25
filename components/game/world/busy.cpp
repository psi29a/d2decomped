// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): whether a player is busy (FUN_00535060) and the
// movie flag that makes them so. docs/research/re/town-npcs.md "A busy player".
#include "world.hpp"

#include <level.hpp>

#include <algorithm>

namespace d2d::game {

// FUN_00535060 (unit): 0 for a unit that isn't a player; 1 when the interaction
// flag (+0x6c, FUN_00554100) is set or the hand holds an item (FUN_0063c1e0);
// else the player data's +0x4c, the movie flag. d2d keeps the interactions it
// has: the player a talker of an NPC of their level (FUN_00572c10 sets it,
// FUN_00572f20 resets it) and the stash (FUN_00564cd0 sets it, the close
// buttons reset it). ponytail: a trade, the waypoint's and the other objects'
// panels, the Cube: not kept.
auto World::player_busy(const Player& player) const -> bool {
    if (player.held.has_value() || player.storage_open || player.cutscene) return true;
    const Level* const here_level = level_of(player);
    // Listed as a talker of an NPC of its level (FUN_00572dc0 / FUN_00572de0).
    return std::ranges::any_of(npc_talkers, [&](const auto& entry) { return entry.first.first == here_level->id && entry.second.has(player.id); });
}

// FUN_005467e0 (Warriv's {2}, Meshif's {3}) and FUN_00546ac0 (the hellgate's {4}):
// when the player data's +0x4c isn't 1 yet it is set to 1 and S->C 0x61 follows;
// when it is, neither. d2d's World keeps one movie (`movie`, taken by the screen), so a
// start while one is still pending is refused whole (no flag for this player): it can't
// overwrite the pending index and lose that cinematic. ponytail: the refused player's
// own movie isn't queued (the original sends each player theirs).
auto World::start_movie(int index) -> void {
    if (actor->cutscene || movie >= 0) return;
    actor->cutscene = true;
    movie = index;
}

}  // namespace d2d::game
