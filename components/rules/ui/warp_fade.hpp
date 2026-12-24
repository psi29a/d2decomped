// SPDX-License-Identifier: GPL-3.0-or-later
// The fade from black after a warp in the act already loaded (screen_fade_draw FUN_004dc000, started by
// hold_500ms FUN_004dbfe0 from the client's hard teleport FUN_004654c0). docs/research/re/loading-screen.md
// "The warp fade (same act)".
#pragma once

#include <array>
#include <cstdint>

namespace d2d::rules {

// Whether S->C 0x15 starts the fade: the client's own player with a room already (a move inside the
// loaded act), its current skill not one with Skills.txt warp (Teleport, Dragon Flight), the packet's
// flag byte (+0xa) set.
[[nodiscard]] constexpr bool warp_fade_starts(bool own_player, bool had_room, bool warp_skill, int flag) {
    return own_player && had_room && !warp_skill && flag != 0;
}

// The fade's clock (DAT_007c89cc, game.exe's deadline now + 500; 0 is off). d2d keeps the start and
// counts the time since it, so a start in the 500 ms before the 32-bit clock wraps still fades.
struct WarpFade {
    static constexpr std::uint32_t kLength = 500;
    std::uint32_t started = 0;
    bool active = false;
    constexpr void start(std::uint32_t now_ms) {
        started = now_ms;
        active = true;
    }
    // The alpha byte drawn at `now_ms`, (left x 255) / 500; past the end the clock goes off and nothing
    // is drawn (0).
    [[nodiscard]] constexpr int alpha(std::uint32_t now_ms) {
        if (!active) return 0;
        const std::uint32_t elapsed = now_ms - started;
        if (elapsed > kLength) {
            active = false;
            return 0;
        }
        return int((kLength - elapsed) * 0xff / kLength);
    }
};

// The draw mode the software renderer gives an alpha byte (DirectDraw slot +0xbc, FUN_005128b0): 0xc0
// and up solid (5), 0x80 mode 2, 0x40 mode 1, any other above 0 mode 0; -1 for 0, nothing drawn.
// 0x4f6340: the rectangle drawn at that alpha.
[[nodiscard]] constexpr int warp_fade_mode(int alpha) {
    return alpha >= 0xc0 ? 5 : alpha >= 0x80 ? 2 : alpha >= 0x40 ? 1 : alpha > 0 ? 0 : -1;
}

// The pixels it covers, {left, top, right, bottom} with right and bottom past the last: the world
// above the bottom 0x2f rows, the half a side panel leaves (`view_state` FUN_0045ae90: 1 right open,
// 2 left). The renderer clamps the far edges to the screen less one (FUN_00512710), so the last
// column is never covered.
[[nodiscard]] constexpr std::array<int, 4> warp_fade_box(int width, int height, int view_state) {
    const int left = view_state == 2 ? width / 2 : 0;
    const int right = view_state == 1 ? width - width / 2 : width;
    const int clamp_x = width - 1, clamp_y = height - 1;
    return { left, 0, right < clamp_x ? right : clamp_x, height - 0x2f < clamp_y ? height - 0x2f : clamp_y };
}

}  // namespace d2d::rules
