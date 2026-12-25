// SPDX-License-Identifier: GPL-3.0-or-later
// When a pad shakes and how hard (pad_rumble): a hit taken, life running low, a unique dropping. d2d's own.
#pragma once

#include "input/gamepad_map.hpp"

#include <algorithm>
#include <cstdint>
#include <span>
#include <unordered_set>

namespace d2d::client::pad {

struct Shake { float strength = 0; std::uint32_t length_ms = 180; };

// Config::rumble: 0 off, 1 standard, 2 light, 3 strong.
[[nodiscard]] constexpr float rumble_scale(int setting) { return setting == 1 ? .7f : setting == 2 ? .4f : setting == 3 ? 1.f : 0.f; }

struct Rumbler {
    HitShake hit;
    bool low = false;                              // life was low and hasn't come back up
    std::unordered_set<int> known;                 // the uniques already seen, on the ground or carried

    // The strongest thing that happened since the last step. `dropped` and `carried`: the unique items' ids.
    [[nodiscard]] Shake step(int life, int max_life, std::span<const int> dropped, std::span<const int> carried) {
        Shake out{ hit.step(life, max_life), 180 };
        if (max_life <= 0) known.clear();              // out of the game: the next one's ids start again
        for (const int id : carried) known.insert(id);
        for (const int id : dropped)
            if (known.insert(id).second && out.strength < .6f) out = { .6f, 400 };
        if (max_life <= 0 || life * 10 >= max_life * 4) low = false;
        else if (life > 0 && life * 10 < max_life * 3 && !low) {
            low = true;
            out = { 1.f, 500 };
        }
        return out;
    }
};

}  // namespace d2d::client::pad
