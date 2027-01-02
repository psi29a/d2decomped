// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "input/loot_radial.hpp"
#include "input/touch/loot_wheel.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>
#include <string>
#include <vector>

namespace d2d::client {

struct LootChoice { int id = -1; std::string name; std::array<std::uint8_t, 3> rgb{}; };

struct LootChooser {
    bool open = false, touch = false;
    bool may_walk = false;                 // the left stick has been let go since it opened: a push walks off
    int asked = -1;                        // the item being fetched, till `asked_until`
    std::uint32_t asked_until = 0;
    float asked_away = 0;                  // the nearest the hero has come to it, in tiles
    std::vector<LootChoice> choices;
    loot_radial::Model radial{ std::span<const int>{} };
    touch::LootWheel wheel;                // a thumb's

    // Preserve controller dismissal until routing consumes the closing frame.
    bool controller_closed = false;
    void clear();
    [[nodiscard]] bool take_controller_close();
    void start(std::vector<LootChoice> items, bool use_touch);
    // The places of those `here` refuses go empty; closes on the last.
    void keep(const std::function<bool(int)>& here);
};

} // namespace d2d::client
