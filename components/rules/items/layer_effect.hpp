// SPDX-License-Identifier: GPL-3.0-or-later
// Which of a unit's layers draw see-through (FUN_004db360).
// docs/research/re/gfx.md "See-through layers"; checked by
// tools/emu/layer_effect.py.
#pragma once

namespace d2d::rules {

// A layer's draw effect as a COF's (0..6), or one of these.
inline constexpr int kNoEffect = -1;     // none of its own: the next in line's, at last the COF's
inline constexpr int kCofEffect = -2;    // the COF's, whatever the layer's item asks

// A whole unit's effect from stat 181 (fade); `ethereal`: it carries an ethereal item.
[[nodiscard]] int fade_effect(bool player, int fade, bool ethereal);
// A player's right hand (5), left hand (6) or shield (7) holding an ethereal item.
[[nodiscard]] int ethereal_effect(int layer);
// The unit's effect over the layer's; kNoEffect: the COF's.
[[nodiscard]] int layer_effect(int unit, int layer);

// The light a composite's layers draw at, one layer at a time (FUN_00470ec0). `see_through`: the layer has an effect
// (FUN_004db360) or a transparent COF record. Returns the layer's light and keeps it for the layers after it.
class CursorLight {
public:
    constexpr CursorLight(int light, bool hovered) : light_(light), hovered_(hovered) {}
    [[nodiscard]] int layer(bool see_through);

private:
    int light_;
    bool hovered_;
};

}  // namespace d2d::rules
