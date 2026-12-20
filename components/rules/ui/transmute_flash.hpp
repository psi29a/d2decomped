// SPDX-License-Identifier: GPL-3.0-or-later
// The Cube's Transmute flash: ui\menu\horadric over the screen's centre when the Horadric Staff or
// Khalim's Will lands in the Cube (FUN_0048a540, drawn by FUN_0048edf0). docs/research/re/menu.md
// "The Transmute flash".
#pragma once

#include <cstdint>
#include <string_view>

namespace d2d::rules {

// The codes FUN_004c2970 starts it for (item data +0x80): the staff and Khalim's Will.
[[nodiscard]] constexpr bool transmute_flash_item(std::string_view code) { return code == "hst" || code == "qf2"; }

struct TransmuteFlash {
    static constexpr std::uint32_t kStepMs = 0x47;
    static constexpr int kFrames = 0x1e, kLastHeldFrame = 0xd;
    bool running = false;                       // 0x7bcc10
    int frame = 0;                              // 0x7bcc14
    std::uint32_t stepped_ms = 0;               // 0x7bcc18
    constexpr void start(std::uint32_t now_ms) {
        running = true;
        frame = 0;
        stepped_ms = now_ms;
    }
    constexpr void stop() { *this = {}; }
    // The Cube's grid tint waits while a frame up to 0xd shows (0x48f39d reads it before the step).
    [[nodiscard]] constexpr bool holds_tint() const { return running && frame <= kLastHeldFrame; }
    // The frame the Cube's draw shows at `now_ms`, one step at most a draw once 71 ms have passed;
    // -1 when off, or when the step reaches the 30th and it stops.
    [[nodiscard]] constexpr int frame_at(std::uint32_t now_ms) {
        if (!running) return -1;
        if (now_ms - stepped_ms < kStepMs) return frame;
        ++frame;
        stepped_ms = now_ms;
        if (frame < kFrames) return frame;
        stop();
        return -1;
    }
};

}  // namespace d2d::rules
