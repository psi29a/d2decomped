// SPDX-License-Identifier: GPL-3.0-or-later
// How long and how fast: animations by COF, overlays by Overlay.txt row.
#pragma once

#include <light_colour.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <map>
#include <string>
#include <unordered_map>
#include <vector>

namespace d2d::game {

struct AnimationTables {
    // A mode's timing, all the World needs of an animation: its COF name
    // ("AITW1HS"), animdata.d2's rate (256 = a frame per tick), frames per
    // direction and event frame (the hit), the COF's own rate and frames
    // for modes animdata lacks (game.exe's default record instead:
    // deviations.md approximation 19), and its directions (0: no such mode).
    struct AnimTiming {
        std::string   name;
        std::uint32_t speed = 0, frames = 0;
        int           action = -1;
        std::uint32_t cof_speed = 0, cof_frames = 0, directions = 0;
        // One frame's length: 25 ticks/s, speed/256 frames a tick.
        [[nodiscard]] std::uint32_t ms_per_frame() const;
        [[nodiscard]] std::uint32_t length_ms() const;
        // When the attack lands: its event frame, else halfway.
        [[nodiscard]] std::uint32_t action_ms() const;
    };
    // An NPC's / monster's mode, a character's mode in its gear: read from
    // the COF alone (load.hpp), kept.
    mutable std::map<std::string, AnimTiming> npc_timings;
    mutable std::map<std::array<std::uint8_t, 19>, AnimTiming> composite_timings;
    // data\global\animdata.d2 by COF name: the game's rate source (COFs of
    // walk/run modes store 0), frames per direction and the event frame.
    struct AnimInfo { std::uint32_t speed = 0, frames = 0; int action = -1; };
    std::unordered_map<std::string, AnimInfo> anim_data;
    // Overlay.txt (FUN_00470390; record 0x84): the DCC in
    // data\global\overlays, its frames, drawn before the unit (PreDraw), the
    // offset, the height by the unit's class (Height1..4; class -1: +75),
    // AnimRate (x 16 / 256 frames a tick), its draw mode (Trans, as a COF
    // layer's draw effect), its light (InitRadius / Radius, RGB).
    struct OverlayInfo {
        std::string file;
        int frames = 1, x = 0, y = 0, rate = 16, trans = 3, radius = 0, init_radius = 0;
        bool predraw = false;
        d2d::rules::LightColour light_colour;
        std::array<int, 4> height{};
        [[nodiscard]] int dy(int cls) const { return y + (cls >= 0 && cls < 4 ? height[std::size_t(cls)] : 75); }
    };
    std::unordered_map<std::string, OverlayInfo> overlays;
    std::vector<const OverlayInfo*> overlay_rows;      // by Overlay.txt row (the id a one-shot overlay names); null: no file
    std::vector<std::array<int, 3>> overlay_timing;    // by Overlay.txt row, "null" files too: Frames, AnimRate, 1ofN (+0x4c)
};

}  // namespace d2d::game
