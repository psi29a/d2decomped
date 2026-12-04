// SPDX-License-Identifier: GPL-3.0-or-later
// How loud, and where, a world sound plays for the listener: game.exe's
// 2D mix (FUN_004dfc20 with FUN_00516830; docs/research/re/unit-sounds.md
// "Distance"). Checked against game.exe in tools/emu/sound_falloff.py.
#pragma once

#include <algorithm>
#include <cmath>

namespace d2d::rules {

// Sounds.txt Falloff 0..4: full volume within `near_px`, silent (stopped)
// past `far_px` (FUN_004825b0, FUN_00482610), in client pixels.
struct Falloff { float near_px, far_px; };
constexpr Falloff falloff_range(int falloff) {
    switch (falloff) {
    case 2: return { 200.f, 1000.f };
    case 3: return { 400.f, 1500.f };
    case 4: return { 2000.f, 2000.f };
    case 0: return { 60.f, 400.f };
    default: return { 60.f, 700.f };
    }
}

struct SoundMix {
    bool audible = false;   // within far_px: game.exe stops it past that
    int volume = 0;         // 0..255, the amplitude (FUN_005165f0: 20 log10(v / 255) dB)
    int pan = 128;          // 0 left .. 128 middle .. 255 right
};

// The sound `screen_x`, `screen_y2` / 2 client pixels from the listener,
// at Sounds.txt `volume` (0..255). `positional`: a 3D slot's (the sound
// mixer 1 or 2, sound.md "3D sound"): FUN_004dfc20 skips FUN_00516830's
// distance level and FUN_00515890's pan (both only for a slot of kind 0) and
// hands the position to DirectSound3D instead: the near / far fade only, pan 128.
SoundMix sound_mix_pixels(int volume, int falloff, float screen_x, float screen_y2, bool positional = false);

// The Positional Bias step (FUN_004dfc20, 0x4dfd39..0x4dfe06), with a 3D mixer
// on: `bias` 0..100 ("Positional Bias", FUN_00514d20, 50 a new install's) is
// step = (2 bias - 100) / 3; above 0 every slot goes down by (255 - step x 255 / 50) / 255,
// below 0 only a 3D slot (kind & 2: a row that isn't Stereo) by (step x 255 / 50 + 255) / 255,
// each truncated in C's integer way.
constexpr int bias_scaled(int volume, int bias, bool slot_3d) {
    if (bias == 50) return volume;
    const int step = (bias * 2 - 100) / 3;
    if (step > 0) volume = (255 - step * 255 / 50) * volume / 255;
    if (slot_3d && step < 0) volume = (step * 255 / 50 + 255) * volume / 255;
    return volume;
}
static_assert(bias_scaled(200, 50, true) == 200 && bias_scaled(200, 100, false) == 68          // step 33: 87 / 255
              && bias_scaled(200, 0, false) == 200 && bias_scaled(200, 0, true) == 68              // step -33: 87 / 255
              && bias_scaled(200, 51, true) == 200 && bias_scaled(200, 52, true) == 196);          // 51: step 0; 52: step 1, 250 / 255

// The two speakers' amplitudes, 0..1: DirectSound's volume (`FUN_005157b0`)
// times its pan (`FUN_00515890`): past the middle the far speaker goes down
// to (255 - pan) / 127, or pan / 127 to the left, by 2000 log10 hundredths
// of a dB (`FUN_005165f0`); the near one stays whole.
struct Speakers { float left, right; };
constexpr Speakers speakers(const SoundMix& mix) {
    const float volume = float(mix.volume) / 255.f;
    const float left = mix.pan > 128 ? float(255 - mix.pan) / 127.f : 1.f;
    const float right = mix.pan < 128 ? float(mix.pan) / 127.f : 1.f;
    return { volume * left, volume * right };
}
static_assert(speakers({ true, 255, 128 }).left == 1.f && speakers({ true, 255, 128 }).right == 1.f);
static_assert(speakers({ true, 255, 255 }).left == 0.f && speakers({ true, 255, 0 }).right == 0.f);

// The same `dx`, `dy` cells away (d2d's cells: 5 subtiles, a subtile 32 x 16
// client pixels).
struct ScreenOffset { float x, y2; };
constexpr ScreenOffset screen_offset(float dx, float dy) { return { (dx - dy) * 80.f, (dx + dy) * 80.f }; }
SoundMix sound_mix(int volume, int falloff, float dx, float dy);

}  // namespace d2d::rules
