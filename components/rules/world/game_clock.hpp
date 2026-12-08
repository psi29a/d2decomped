// SPDX-License-Identifier: GPL-3.0-or-later
// The session's game clock: wall time less the time game.exe runs no frames for, so the World's clock
// (moved only by its ticks) never counts time it didn't run (determinism.md "The one game-visible clock").
#pragma once

#include <algorithm>
#include <cstdint>

namespace d2d::rules {

struct GameClock {
    static constexpr std::uint32_t kTickMs = 40;
    static constexpr std::uint32_t kStallMs = 1000;
    static constexpr std::uint32_t kTicksAFrame = 5;        // the most the session runs in one frame
    std::uint32_t game_ms = 0, wall_ms = 0;

    // game.exe's game time is its frame count (FUN_0052d870, game +0xa8). Paused (a local game under the
    // game menu, FUN_0044efa0: its server frame, FUN_0052fc20, doesn't run), nothing passes; a stall past
    // a second passes one tick's worth (the server loop catches up one frame at most); otherwise no more
    // than the session's five ticks a frame, so the World is never left behind and the clock never steps
    // back over a time this frame already stamped.
    constexpr std::uint32_t advance(std::uint32_t wall, bool paused) noexcept {
        const std::uint32_t passed = wall_ms != 0 ? wall - wall_ms : 0;
        if (game_ms == 0) game_ms = wall;
        wall_ms = wall;
        if (!paused) game_ms += passed > kStallMs ? kTickMs : std::min(passed, kTicksAFrame * kTickMs);
        return game_ms;
    }
};

}  // namespace d2d::rules
