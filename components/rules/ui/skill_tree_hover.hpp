// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>
#include <optional>

namespace d2d::rules {

// The skill tree's tab strip under the mouse (FUN_004ab310): the tab's name, "Skill Tab 1" from the top down, and its band's
// top above the panel's foot. `open_tab` counts from the bottom (1..3) and its own band says nothing; a row two bands share is
// the first one's asked. `from_right` and `from_foot`: the mouse less the panel's right edge and its foot.
struct SkillTabHover { int string = 0, band_top = 0; };
[[nodiscard]] constexpr std::optional<SkillTabHover> skill_tab_hover(int open_tab, int from_right, int from_foot) {
    if (from_right < -0x59 || from_right > 1) return std::nullopt;
    constexpr SkillTabHover kTop{ 0x1080, -0x174 }, kMiddle{ 0x1081, -0x108 }, kBottom{ 0x1082, -0x9c };
    const auto pick = [&](SkillTabHover first, SkillTabHover second) -> std::optional<SkillTabHover> {
        for (const auto& band : std::array{ first, second })
            if (from_foot >= band.band_top && from_foot <= band.band_top + 0x6c) return band;
        return std::nullopt;
    };
    switch (open_tab) {
        case 1: return pick(kMiddle, kTop);
        case 2: return pick(kTop, kBottom);
        case 3: return pick(kMiddle, kBottom);
        default: return std::nullopt;
    }
}

}  // namespace d2d::rules
