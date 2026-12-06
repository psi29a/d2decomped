// SPDX-License-Identifier: GPL-3.0-or-later
// The clock the session plays a game by: wall time, less what game.exe
// would have run no frames for.
#pragma once

#include <cstdint>

namespace d2d::client {

struct GameClock {
    std::uint32_t now_ms = 0;
    bool started = false;

    // Who keeps the game's time: a local or hosted World (which pauses), or a joined game's host.
    enum class Keeper : std::uint8_t { LocalWorld, HostedWorld, Host };

    // world_ms: the World's last tick, 0 before its first. A frame never
    // takes the clock more than six ticks past it: walk() runs five.
    // game.exe's game time is its frame count (FUN_0052d870, game +0xa8):
    // the server loop (FUN_0052fc20) runs a frame once 40 ms have passed and
    // catches up at most one, and a local game runs none under the game
    // menu (FUN_0044efa0: game mode 0 / 1, UI 9 or 0xb up, the player in a
    // room). A hosted game goes on under the menu: its joiners are playing.
    constexpr void advance(std::uint32_t wall_ms, std::uint32_t wall_last_ms, Keeper keeper, bool menu_open, std::uint32_t world_ms,
                           std::uint32_t tick_ms) {
        if (!started) {
            now_ms = wall_last_ms;
            started = true;
        }
        constexpr std::uint32_t kStallMs = 1000;
        constexpr std::uint32_t kTicksAhead = 6;
        const bool own_world = keeper != Keeper::Host;
        std::uint32_t passed = wall_ms - wall_last_ms;
        if (keeper == Keeper::LocalWorld && menu_open) passed = 0;
        else if (own_world && passed > kStallMs) passed = tick_ms;
        now_ms += passed;
        if (own_world && world_ms != 0 && now_ms - world_ms >= kTicksAhead * tick_ms) now_ms = world_ms + kTicksAhead * tick_ms - 1;
    }
};

}  // namespace d2d::client
