// SPDX-License-Identifier: GPL-3.0-or-later
// The touch interface's filled signs, after the controller's icons: those are cut from small art and turn ragged this large.
#pragma once

#include <cstdint>
#include <vector>

namespace d2d::client::touch {

enum class Sign : std::uint8_t { Speech, Tag, Party, Mercenary, Layout, Help, Exit, Chest, Door, Shrine, Waypoint, Potion, Coins, Sword, Skills, Person, Options, Map, Quest, None, Back, Swap, Add, Count };

struct SignPoint { float x = 0.f, y = 0.f; };
struct SignStroke { SignPoint from, to; float wide = .05f; };
/** In [0, 1] of the button: closed outlines, one inside another a hole, strokes laid over them, and what stands behind, a gap round what's before it. */
struct SignShape {
    std::vector<std::vector<SignPoint>> outlines;
    std::vector<SignStroke> strokes;
    std::vector<SignShape> behind;
};
[[nodiscard]] SignShape sign_shape(Sign sign);
[[nodiscard]] bool in_sign(const SignShape& shape, float x, float y);

}  // namespace d2d::client::touch
