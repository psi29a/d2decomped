// SPDX-License-Identifier: GPL-3.0-or-later
// Ctrl+M on the menus (FUN_004fa160): the menu music off or on, kept for the next run.
#pragma once

#include <cstdint>

namespace d2d::client {

inline constexpr std::uint64_t kMenuMusicFadeMs = 200;

struct MusicKey {
    bool taken = false;      // Ctrl was down and there is sound
    bool music_on = true;    // the setting after it
    bool fade = false;       // the playing song goes over kMenuMusicFadeMs
    bool restart = false;    // the playlist begins again at its first track
    constexpr bool operator==(const MusicKey&) const = default;
};

// M pressed with the music `setting`; `playing`: a song is.
constexpr MusicKey music_key(bool ctrl, bool sound, bool setting, bool playing) {
    if (!ctrl || !sound) return { .music_on = setting };
    return { .taken = true, .music_on = !setting, .fade = setting && playing, .restart = !setting };
}

}  // namespace d2d::client
