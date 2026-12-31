// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// Ctrl+M on the menus against game.exe's FUN_004fa160 (tools/emu/menu_music_key.py into menu_music_cases.inc).
#include <frontend/menu_music.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

namespace {

struct Case { int ctrl, sound, setting, playing, taken, after, fade, restart; };
constexpr Case kGame[] = {
#include "menu_music_cases.inc"
};

}  // namespace

int main() try {
    using d2d::client::music_key;
    using d2d::client::MusicKey;
    static_assert(d2d::client::kMenuMusicFadeMs == 200);
    for (const auto& game : kGame)
        assert((music_key(game.ctrl != 0, game.sound != 0, game.setting != 0, game.playing != 0)
                == MusicKey{ game.taken != 0, game.after != 0, game.fade != 0, game.restart != 0 }));
    std::puts("test_menu_music: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_menu_music: %s\n", error.what());
    return 1;
}
