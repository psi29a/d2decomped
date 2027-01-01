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

// A LAN joiner's map from the host's World clock (View::clock_ms, the tick's time) onto its own frame clock.
// One offset, kept while the two run together: a View's arrival jitter doesn't move a missile's times (its
// age, its ground fire's seed key); a jump past kResyncMs (a stall, a new host) takes the new one.
struct HostClock {
    static constexpr std::int32_t kResyncMs = 200;
    std::uint32_t to_ours = 0;
    bool set = false;

    constexpr std::uint32_t follow(std::uint32_t host_ms, std::uint32_t our_ms) noexcept {
        const std::uint32_t seen = our_ms - host_ms;
        const auto drift = std::int32_t(seen - to_ours);
        if (!set || drift > kResyncMs || drift < -kResyncMs) { to_ours = seen; set = true; }
        return to_ours;
    }

    // A missile's birth on our clock, ahead of our frame only when it's ahead of the host's (`host_ms`) too, a trail's
    // piece still to come: a View that came early (less delay than the offset was taken at) carries a just-born missile
    // that would otherwise be "born" in our future.
    [[nodiscard]] constexpr std::uint32_t born(std::uint32_t host_born, std::uint32_t host_ms, std::uint32_t our_ms) const noexcept {
        const std::uint32_t mapped = host_born + to_ours;
        return std::int32_t(mapped - our_ms) > 0 && std::int32_t(host_born - host_ms) <= 0 ? our_ms : mapped;
    }

    // A unit's timestamp (a mode's start, a state's end) on our clock, as born(): 0 stays "none" and ~0 "held"
    // (a mode its sequence ends), and a time from before our clock began is long ago (1), not one wrapped round into the future.
    [[nodiscard]] constexpr std::uint32_t at(std::uint32_t host_at, std::uint32_t host_ms, std::uint32_t our_ms) const noexcept {
        if (host_at == 0 || host_at == ~0U) return host_at;
        const std::uint32_t mapped = born(host_at, host_ms, our_ms), age = our_ms - mapped;
        const bool before_ours = std::int32_t(age) >= 0 && age >= our_ms;   // older than our clock: by its age, as a time past 2^31 ms is a good one
        return before_ours || mapped == 0 ? 1 : mapped;
    }
};

}  // namespace d2d::rules
