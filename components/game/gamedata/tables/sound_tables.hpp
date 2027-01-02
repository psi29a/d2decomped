// SPDX-License-Identifier: GPL-3.0-or-later
// Sounds.txt and MonSounds.txt.
#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

namespace d2d::game {

struct SoundTables {
    // Sounds.txt by Index: file (under data\global\sfx or, for speech,
    // data\local\sfx) and volume 0..255.
    struct Sound { std::string file; int volume = 255; bool loop = false, music = false; int fade_in = 0, fade_out = 0;
                   int group = 0;                      // Group Size: variants at the following indices
                   std::array<int, 3> block{ -1, -1, -1 };      // a song's Block 1..3: cue points, in sample frames
                   int falloff = 0;                     // Falloff (record +0x47): its near / far range (audio.hpp)
                   bool tracking = false;               // Tracking: follows its unit, its volume and pan redone each tick
                   // How it starts against the playing ones (sound.md "Starting a sound"): Defer Inst /
                   // Stop Inst (record +0x41 / +0x42), Compound (+0x45, ticks, < 0 any), Solo (+0x52),
                   // Priority (+0x4e); group_base (+0x60) the first row of its group, itself when none.
                   bool defer = false, stop_inst = false, solo = false;
                   int compound = 0, priority = 0, group_base = 0;
                   bool stereo = false; };             // Stereo (+0x50): one of the 4 stereo slots (kind 1), never a 3D one
    std::unordered_map<std::string, int> sound_index;   // Sounds.txt Sound -> Index
    mutable std::unordered_map<int, std::uint32_t> sound_lengths;
    // MonSounds.txt by Id (MonStats MonSound): per attack mode (A1, A2) the
    // attack and weapon sounds, their delays in ticks and the attack sound's
    // chance; the get-hit and death sounds and delays.
    struct MonSound {
        std::array<int, 2> attack{}, weapon{}, att_del{}, wea_del{}, att_prb{ 100, 100 };
        int hit = 0, death = 0, hit_del = 0, death_del = 0;
        // Skill1..4 (+0x44..: on S1..S4, FUN_004cb890), Neutral and NeuTime (+0x68 / +0x6c, ticks:
        // FUN_004cb460), Init (+0x70: as it first shows, FUN_004cc380), Footstep, FootstepLayer and
        // FsCnt / FsOff / FsPrb (+0x54..+0x64: FUN_004caf60).
        std::array<int, 4> skill{};
        int neutral = 0, neutral_time = 0, init = 0, taunt = 0, flee = 0;
        int footstep = 0, footstep_layer = 0, fs_count = 0, fs_offset = 0, fs_chance = 100;
    };
    std::unordered_map<std::string, MonSound> mon_sounds;
    std::vector<Sound> sounds;
};

}  // namespace d2d::game
