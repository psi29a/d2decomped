// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>

namespace d2d::rules {

// Whether a press or a typed character cuts an NPC's speech (FUN_004a1770, FUN_004a17d0): not in the box's first tenth of a
// second, nor a press on the one who talks.
[[nodiscard]] constexpr bool speech_skips(std::uint32_t since_ms, bool pressed_on_talker) { return since_ms >= 100 && !pressed_on_talker; }

// Which keys do: those that type a character (FUN_004a1870, WM_CHAR; `keycode` SDL's, the character itself), but for the one
// in the Automap's second slot, 0xffff none.
[[nodiscard]] constexpr bool speech_skip_key(std::uint32_t keycode, std::uint16_t automap_key) {
    constexpr std::uint32_t kNotTyped = 0x40000000, kDelete = 0x7f, kMostBound = 0xdf;
    return keycode != 0 && keycode < kNotTyped && keycode != kDelete && (automap_key > kMostBound || keycode != automap_key);
}

// The Sound page's NPCSpeech row (FUN_0047cef0): 0 AudioOnly, 1 TextOnly, 2 AudioText.
struct SpeechOption { bool voice = true, text = true; };
[[nodiscard]] constexpr SpeechOption speech_option(int row) { return { row != 1, row != 0 }; }

}  // namespace d2d::rules
