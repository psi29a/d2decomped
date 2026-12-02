// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>
#include <string_view>

namespace d2d::rules {

// A class on the character-creation screen: a kind-2 animation control with five states, its record's entries
// in this order (nu1, nu2, fw, nu3, bw).
enum ClassAnimState : std::uint8_t { kClassIdle, kClassHovered, kClassForward, kClassSelected, kClassBack };
inline constexpr int kClassAnimStates = 5;

// One state's entry (the class records at 0x708a00, 0x50 apart, 0x10 a state): its frame delay in 25ths of a
// second (+0xc), its overlay's draw mode (+8: 3 additive, 5 opaque) and the overlay's DC6 under
// data\global\ui\FrontEnd ("" none, +4).
struct ClassAnimEntry {
    int delay = 1;
    int overlay_mode = 5;
    std::string_view overlay;
};

// By the screen's class order (BA, NE, PA, AM, SO, DZ, AS).
inline constexpr ClassAnimEntry kClassAnims[7][kClassAnimStates] = {
    { { 2, 5, "" }, { 2, 5, "" }, { 1, 5, R"(barbarian\bafws)" }, { 1, 5, "" }, { 1, 5, "" } },
    { { 3, 5, "" }, { 3, 5, "" }, { 1, 3, R"(necromancer\nefws)" }, { 2, 3, R"(necromancer\nenu3s)" }, { 1, 3, R"(necromancer\nebws)" } },
    { { 2, 5, "" }, { 2, 5, "" }, { 1, 5, R"(paladin\pafws)" }, { 2, 5, "" }, { 1, 5, "" } },
    { { 3, 5, "" }, { 3, 5, "" }, { 1, 5, "" }, { 2, 5, "" }, { 1, 5, "" } },
    { { 2, 5, "" }, { 2, 5, "" }, { 1, 3, R"(sorceress\sofws)" }, { 1, 3, R"(sorceress\sonu3s)" }, { 1, 3, R"(sorceress\sobws)" } },
    { { 2, 5, "" }, { 2, 5, "" }, { 1, 5, "" }, { 2, 5, "" }, { 1, 5, "" } },
    { { 3, 5, "" }, { 3, 5, "" }, { 1, 5, "" }, { 2, 5, "" }, { 1, 5, "" } },
};

// The frame a state shows `elapsed_ms` after it began, its DC6 `frames` long.
[[nodiscard]] int class_anim_frame(ClassAnimState state, std::uint32_t elapsed_ms, int frames, int delay);

// A class's state after the frame's step, with `frame` the one it showed: `restart` when its time and frame
// start over.
struct ClassAnimStep {
    ClassAnimState state = kClassIdle;
    bool restart = false;
};
[[nodiscard]] ClassAnimStep class_anim_step(ClassAnimState state, int frame, int frames, bool hovered);

}  // namespace d2d::rules
