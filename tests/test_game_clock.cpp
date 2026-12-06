// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The session's game clock (apps/d2d/session/game_clock.hpp): a local game's
// stands still under the game menu (FUN_0044efa0) and catches up one tick
// after a stall (FUN_0052fc20), so its World sees only time game.exe runs
// frames for. It does not run ClientSession.
#include "session/game_clock.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using d2d::client::GameClock;
using Keeper = GameClock::Keeper;

namespace {

constexpr std::uint32_t kTick = 40;

GameClock started_at(std::uint32_t wall_ms) {
    GameClock clock;
    clock.advance(wall_ms, wall_ms, Keeper::LocalWorld, false, 0, kTick);
    return clock;
}

}  // namespace

int main() try {
    {   // It starts at the wall's time and follows it.
        auto clock = started_at(5000);
        assert(clock.now_ms == 5000);
        clock.advance(5016, 5000, Keeper::LocalWorld, false, 4960, kTick);
        assert(clock.now_ms == 5016);
    }
    {   // Under the game menu a local game's stands still; it goes on from there.
        auto clock = started_at(5000);
        for (std::uint32_t wall = 5016; wall <= 15000; wall += 16) clock.advance(wall, wall - 16, Keeper::LocalWorld, true, 4960, kTick);
        assert(clock.now_ms == 5000);
        clock.advance(15016, 15000, Keeper::LocalWorld, false, 4960, kTick);
        assert(clock.now_ms == 5016);
    }
    {   // A hosted game's and a joined one's go on under it.
        auto hosted = started_at(5000);
        hosted.advance(5016, 5000, Keeper::HostedWorld, true, 4960, kTick);
        assert(hosted.now_ms == 5016);
        auto joined = started_at(5000);
        joined.advance(5016, 5000, Keeper::Host, true, 4960, kTick);
        assert(joined.now_ms == 5016);
    }
    {   // A stall over a second: a World's catches up one tick; a joined game's keeps the wall's.
        auto clock = started_at(5000);
        clock.advance(15000, 5000, Keeper::LocalWorld, false, 4960, kTick);
        assert(clock.now_ms == 5040);
        auto joined = started_at(5000);
        joined.advance(15000, 5000, Keeper::Host, false, 4960, kTick);
        assert(joined.now_ms == 15000);
    }
    {   // Never more than six ticks past the World's last: walk() runs five a frame.
        auto clock = started_at(5000);
        clock.advance(5900, 5000, Keeper::LocalWorld, false, 4960, kTick);
        assert(clock.now_ms == 4960 + 6 * kTick - 1);
        auto none_yet = started_at(5000);
        none_yet.advance(5900, 5000, Keeper::LocalWorld, false, 0, kTick);
        assert(none_yet.now_ms == 5900);
    }
    std::puts("game clock: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_game_clock: %s\n", error.what());
    return 1;
}
