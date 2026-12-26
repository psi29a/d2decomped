// SPDX-License-Identifier: GPL-3.0-or-later
// A light's colour, as the Glide and Direct3D drivers show it (docs/research/re/lighting.md "Colour").
#pragma once

#include <cstdint>

namespace d2d::rules {

struct LightColour {
    std::uint8_t red = 255, green = 255, blue = 255;
    constexpr bool operator==(const LightColour&) const = default;
};

// The drivers' vertex colour for a light (FUN_0050dc30, FUN_006b9780; their table is a x b / 255).
constexpr LightColour lit_colour(int intensity, LightColour colour) {
    return { std::uint8_t(intensity * colour.red / 255), std::uint8_t(intensity * colour.green / 255), std::uint8_t(intensity * colour.blue / 255) };
}

}  // namespace d2d::rules
