// SPDX-License-Identifier: GPL-3.0-or-later
// The credits (FUN_00431050): what goes in their three boxes, and how those scroll (tools/emu/credits_boxes.py).
#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

struct CreditsRow { std::u16string text; int colour = 4; };        // 1 a heading, 4 any other
inline constexpr int kCreditsLeft = 0, kCreditsRight = 1, kCreditsCentre = 2;
using CreditsColumns = std::array<std::vector<CreditsRow>, 3>;

// Records 0x2f, 0x30 and 0x31: 250 wide, 610 high, their bottoms at 615, four pixels between rows.
inline constexpr int kCreditsWidth = 250, kCreditsHeight = 610, kCreditsBottom = 615, kCreditsSpace = 4;

[[nodiscard]] CreditsColumns credits_columns(std::u16string_view text, const std::function<int(std::u16string_view)>& measure, int font_height);

// The row at the top of each box after so long, and how far it has gone up: two pixels a 40 ms draw, a row done once it's past
// its pitch (FUN_004fbf30). They start with row 20 there, and never end by themselves (bugs.md 169).
struct CreditsScroll { int top = 20, up = 0; };
constexpr CreditsScroll credits_scroll(std::uint32_t elapsed_ms, int pitch) {
    const int draws = int(elapsed_ms / 40), draws_a_row = pitch / 2 + 1;
    return { 20 + draws / draws_a_row, draws % draws_a_row * 2 };
}

}  // namespace d2d::client
