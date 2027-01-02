// SPDX-License-Identifier: GPL-3.0-or-later
// What a finger's tap on the world means: the unit nearest it on the screen, within a fingertip.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>

namespace d2d::client::touch {

/** How far from a unit's drawn body a tap still means it, in logical pixels: half a fingertip on a phone. */
inline constexpr float kTapReach = 38.f;
/** A foe wins over a thing this much nearer the tap: a fight is where a miss costs most. */
inline constexpr float kFoeLead = 12.f;
/** Another player is meant only by a tap on them: a question goes out to somebody. */
inline constexpr float kPlayerReach = 20.f;

/** A unit on the screen: where it stands and how far up its body goes. */
struct TapSpot {
    float x = 0, y = 0, height = 0;
    bool foe = false, player = false;
};

/** How far a tap is from a unit's body, the line up from its feet. */
[[nodiscard]] inline float tap_distance(const TapSpot& spot, float x, float y) {
    return std::hypot(x - spot.x, y - std::clamp(y, spot.y - spot.height, spot.y));
}

/** The spot a tap means, or -1 for the ground. The first of two as near stays. */
[[nodiscard]] inline int pick_tap(std::span<const TapSpot> spots, float x, float y, float reach = kTapReach) {
    int best = -1;
    float nearest = 0;
    for (std::size_t index = 0; index < spots.size(); ++index) {
        const float apart = tap_distance(spots[index], x, y);
        if (apart > (spots[index].player ? std::min(reach, kPlayerReach) : reach)) continue;
        const float weighed = apart - (spots[index].foe ? kFoeLead : 0.f);
        // Anything else within reach comes before a player.
        if (best >= 0 && (spots[index].player != spots[std::size_t(best)].player ? spots[index].player : weighed >= nearest)) continue;
        best = int(index);
        nearest = weighed;
    }
    return best;
}

enum class TapMeans : std::uint8_t { None, Walk, Use, Attack };

/** The mark a tap leaves on the screen, so it is seen to have landed. */
struct TapMark {
    static constexpr std::uint32_t kShownMs = 350;
    TapMeans means = TapMeans::None;
    float x = 0, y = 0;
    std::uint32_t started = 0;

    /** 0 as it lands to 1 as it goes; below 0 with nothing to show. */
    [[nodiscard]] float phase(std::uint32_t now) const {
        const std::uint32_t elapsed = now - started;
        return means == TapMeans::None || elapsed >= kShownMs ? -1.f : float(elapsed) / float(kShownMs);
    }
};

} // namespace d2d::client::touch
