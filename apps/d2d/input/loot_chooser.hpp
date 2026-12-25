// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "input/loot_radial.hpp"
#include "input/touch/input.hpp"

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
    std::size_t scroll = 0;
    std::int64_t finger = -1;
    float start_x = 0, start_y = 0;
    int row = -1;
    bool moved = false;

    // Preserve controller dismissal until routing consumes the closing frame.
    bool controller_closed = false;
    void clear();
    [[nodiscard]] bool take_controller_close();
    void start(std::vector<LootChoice> items, bool use_touch);
    // The pad's: the places of those `here` refuses go empty; closes on the last.
    void keep(const std::function<bool(int)>& here);
    [[nodiscard]] static int list_rows();   // as many 48-pixel rows as fit, six at most
    [[nodiscard]] static touch::Box list_box();
    [[nodiscard]] int touch_event(std::int64_t id, touch::Phase phase, float x, float y);
};

} // namespace d2d::client
