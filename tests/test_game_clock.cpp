// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The session's game clock (rules::GameClock): wall time less what game.exe runs no frames for. A
// local game under the game menu stands still (FUN_0044efa0), a stall past a second counts one tick
// (FUN_0052fc20 catches up one frame at most), and a frame moves it five ticks at most, so the World's
// clock, moved only by its ticks, stays within a tick of it and it never steps back. Runs without
// game files.
#include <game_clock.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::rules::GameClock;
    static_assert([] {
        GameClock clock;
        if (clock.advance(5000, false) != 5000) return false;     // starts on the wall
        if (clock.advance(5016, false) != 5016) return false;
        if (clock.advance(9016, true) != 5016) return false;      // four seconds under the menu: none of it
        if (clock.advance(9032, false) != 5032) return false;     // and on from there
        if (clock.advance(19032, false) != 5072) return false;    // a ten-second stall: one tick
        return clock.advance(19332, false) == 5272;               // a 300 ms frame: five ticks' worth
    }());
    // A world driven by it ticks once per 40 ms of clock, never for the paused or stalled wall time.
    GameClock clock;
    std::uint32_t world_ms = 0, ticks = 0;
    for (std::uint32_t wall = 1000; wall <= 61000; wall += 16) {
        const bool paused = wall >= 20000 && wall < 30000;
        const std::uint32_t now = clock.advance(wall == 45000 ? wall + 20000 : wall, paused);
        if (world_ms == 0) world_ms = now;
        for (int step = 0; now - world_ms >= GameClock::kTickMs && step < 5; ++step) { world_ms += GameClock::kTickMs; ++ticks; }
        assert(clock.game_ms - world_ms < GameClock::kTickMs);
        if (wall == 45000) break;
    }
    std::printf("ticks: %u\n", ticks);
    // 44,000 ms of wall less the 10,000 paused and the stalled frame's 16 + 20,000, plus its one tick.
    assert(ticks == (44000 - 10000 - 16 + 40) / 40);
    // Frames of 250..400 ms (a loaded machine): five ticks a frame, the clock never steps back, so a time
    // stamped in one frame (a speech's start) is never ahead of the next frame's clock.
    GameClock slow;
    std::uint32_t slow_world = 0, last = 0;
    for (std::uint32_t frame = 0, wall = 1000; frame < 200; ++frame, wall += 250 + frame % 4 * 50) {
        const std::uint32_t now = slow.advance(wall, false);
        assert(now >= last);
        last = now;
        if (slow_world == 0) slow_world = now;
        for (int step = 0; now - slow_world >= GameClock::kTickMs && step < 5; ++step) slow_world += GameClock::kTickMs;
        assert(now - slow_world < GameClock::kTickMs);
    }
    std::puts("OK: the game clock leaves out the menu and a stall");
    // A LAN joiner's host clock: a shard born in the host's tick at 1040 (View::clock_ms is that tick's
    // time), heard at 5000, is age 0 here; the next View, heard 10 ms late, keeps the same offset, so the
    // shard's birth (its age, its fire's seed key) doesn't move; a jump past kResyncMs takes the new offset.
    d2d::rules::HostClock host;
    const std::uint32_t shard_born = 1040;
    assert(shard_born + host.follow(1040, 5000) == 5000);
    assert(shard_born + host.follow(1080, 5050) == 5000);
    assert(shard_born + host.follow(1120, 5070) == 5000);
    assert(shard_born + host.follow(1160, 6000) == 5880);
    // A View that comes early: a missile born in its tick maps into our future; it starts now, age 0.
    d2d::rules::HostClock early;
    static_cast<void>(early.follow(1040, 5000));
    assert(early.follow(1080, 5030) == 3960 && early.born(1080, 1080, 5030) == 5030 && early.born(1040, 1080, 5030) == 5000);
    assert(early.born(1280, 1080, 5030) == 5240);   // a piece the host shows in 200 ms waits here too
    d2d::rules::HostClock behind;
    assert(behind.follow(0xfffffff0u, 16) == 32);   // the host's clock wrapped: still the same offset
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_game_clock: %s\n", error.what());
    return 1;
}
