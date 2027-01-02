// SPDX-License-Identifier: GPL-3.0-or-later
// Configure Controls for thumbs: three tabs, then either what the touch controls lead to or five lines of the list, each
// with its two boxes. docs/design/controller-touch.md "Configure Controls".
#pragma once

#include "input/touch/layout.hpp"

#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::client::touch {

enum class ControlsTab : std::uint8_t { Touch, Pad, Keys };
/** What the Touch tab leads to. */
enum class ControlsLink : std::uint8_t { Layout, Skills, Help, Count };

enum class ControlsPart : std::uint8_t { None, Tab, Link, Line, Bar, Foot };
struct ControlsSpot {
    ControlsPart part = ControlsPart::None;
    int index = 0, column = 0;                               // a line's box: 0 the first, 1 the second, -1 beside them
    bool operator==(const ControlsSpot&) const = default;
};

struct ControlsPlaces {
    static constexpr int kLines = 5;
    Box title, list, bar;                                    // the lines and the gaps between them; how far down the list it is
    int tab_count = 0;
    std::array<Box, 3> tabs{}, foot{};
    std::array<Box, std::size_t(ControlsLink::Count)> links{};
    std::array<Box, kLines> lines{};
    float pitch = 0.f;                                       // from one line to the next

    /** A line's box, or with `both` the one over the two. */
    [[nodiscard]] Box key(int line, int column, bool both = false) const;
    /** The tab, then the links on the Touch tab, or the list and the buttons under it. */
    [[nodiscard]] ControlsSpot spot(float x, float y, bool list_up) const;
    /** The first line shown for a finger at `y` on the bar, of `rows`. */
    [[nodiscard]] int first_at(float y, int rows) const;
};
/** `tabs`: 2 where there's none for a controller. */
[[nodiscard]] ControlsPlaces controls_places(int tabs);

}  // namespace d2d::client::touch
