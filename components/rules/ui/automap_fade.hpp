// SPDX-License-Identifier: GPL-3.0-or-later
// The Fade Automap option (0 none, 1 centre, 2 everything, 3 auto) as
// game.exe holds it: the value the map draws with (0x7a51a8), the one last
// chosen since the start (0x7a51ac) and the saved one (registry
// AutoMapFade). Checked against game.exe in tools/emu/automap_fade.py.
#pragma once

namespace d2d::rules {

struct AutomapFade {
    int drawn = -1, chosen = 0, saved = 0;   // drawn -1: not loaded yet

    // One frame: `option` the value the menu or the hotkey holds (the saved
    // one at first), `mini` the small map, `cels` the map drawing. Returns the
    // value to draw with and to show in the menu.
    constexpr int frame(int option, bool mini, bool cels) {
        // The mini map takes no centre fade: nothing when one was chosen, else everything.
        const auto mini_value = [&] { return chosen != 0 ? 0 : 2; };
        if (drawn < 0) {                        // FUN_0045a4c0: the saved value, 0x7a51ac untouched
            drawn = saved = option;
        } else if (option != drawn) {           // FUN_004576f0: a choice, saved
            drawn = chosen = saved = mini && option == 1 ? mini_value() : option;
        }
        if (cels && mini && drawn == 1) drawn = mini_value();   // FUN_004576c0: not saved, and it stays
        return drawn;
    }

    // One hotkey press (0x468a70): FUN_004576c0's mini map value, then the next
    // one as a choice (FUN_004576f0). Each press of a frame in its own turn.
    constexpr int press(int option, bool mini) { return frame((frame(option, mini, true) + 1) % 4, mini, false); }
};

}  // namespace d2d::rules
