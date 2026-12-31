// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): whether a player is busy (FUN_00535060) and the
// movie flag that makes them so. docs/research/re/town-npcs.md "A busy player".
#include "world.hpp"

#include <level.hpp>
#include <quests_act5.hpp>

#include <algorithm>
#include <utility>

namespace d2d::game {

// FUN_00535060 (unit): 0 for a unit that isn't a player; 1 when the interaction
// flag (+0x6c, FUN_00554100) is set or the hand holds an item (FUN_0063c1e0);
// else the player data's +0x4c, the movie flag. d2d keeps the interactions it
// has: the player a talker of an NPC of their level (FUN_00572c10 sets it,
// FUN_00572f20 resets it), the stash (FUN_00564cd0 sets it), the waypoint's
// panel (FUN_00584e30; FUN_00584f60 / FUN_0054c5d0 reset it at C->S 0x49),
// the Cube (FUN_005bf0c0; FUN_00566ae0 resets it) and a trade with a player,
// from the request on (FUN_00566e60). ponytail: the other objects' panels
// (FUN_00582610, the orifice's FUN_0059dc70): not kept.
auto World::player_busy(const Player& player) const -> bool {
    if (player.held.has_value() || player.storage_open || player.waypoint_open || player.cube_open || player.trade.on() || player.cutscene) return true;
    const Level* const here_level = level_of(player);
    // Listed as a talker of an NPC of its level (FUN_00572dc0 / FUN_00572de0).
    return std::ranges::any_of(npc_talkers, [&](const auto& entry) { return entry.first.first == here_level->id && entry.second.has(player.id); });
}

// FUN_005467e0 (Warriv's {2}, Meshif's {3}) and FUN_00546ac0 (the hellgate's {4}):
// when the player data's +0x4c isn't 1 yet it is set to 1 and S->C 0x61 follows,
// to that player's client alone; when it is, neither.
// ponytail: a LAN joiner (own_screen) gets no movie: d2d's view carries none, so
// none plays and the flag stays off.
auto World::start_movie(int index) -> void {
    if (actor->cutscene || actor->own_screen) return;
    actor->cutscene = true;
    actor->movie = index;
}

// d2d's: local co-op's players share the screen, so the same cinematic pending
// for two plays once. The last portal's ending (FUN_0058e740, {7}) stays its
// taker's own: it takes them out of the game.
auto World::take_movie() -> std::pair<int, int> {
    constexpr int kEnding = d2d::rules::EveQuest::kEndMovie;
    const Player* taker = nullptr;
    for (const auto& player : players)
        if (player->movie >= 0 && !player->own_screen && (!taker || (player->movie == kEnding && taker->movie != kEnding))) taker = player.get();
    if (!taker) return { -1, -1 };
    const std::pair taken{ taker->movie, taker->id };
    for (auto& player : players)
        if (player.get() == taker || (player->movie == taken.first && taken.first != kEnding)) player->movie = -1;
    return taken;
}

}  // namespace d2d::game
