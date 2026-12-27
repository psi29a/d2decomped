// SPDX-License-Identifier: GPL-3.0-or-later
// The mouse on an NPC's menu: a line runs on the button's release (docs/research/re/npc-menu.md
// "The dialog's handlers"). Oracle: tools/emu/npc_menu_click.py.
#pragma once

#include <cstdint>

namespace d2d::client {

enum class MenuEvent { kMove, kPress, kRelease };

// The menu's lit line (+0x44, -1 none), a press held in it (+0x10), the line this event runs, -1 none, and
// whether it plays cursor_pass: onto a line that wasn't lit (FUN_004b7200).
struct MenuStep { int lit = -1; bool pressed = false; int run = -1; bool sounds = false; };

// For so long after it opens a menu's clicks and moves do nothing (its tick + 0x50).
inline constexpr std::uint32_t kMenuDeafMs = 80;

// One event with `line` under the mouse (-1 none) on a menu open for `open_ms`: the move FUN_004b7270,
// the press FUN_004b73e0, the release FUN_004b72e0, which runs the line it is let go on, not the one pressed.
[[nodiscard]] constexpr MenuStep menu_step(int lit, bool pressed, MenuEvent event, int line, std::uint32_t open_ms) {
    if (open_ms < kMenuDeafMs) return { lit, pressed, -1 };
    if (event != MenuEvent::kRelease) return { line, pressed || event == MenuEvent::kPress, -1, line >= 0 && line != lit };
    const bool runs = pressed && line >= 0 && line == lit;
    return { lit, runs, runs ? line : -1 };                       // a line's callback answers 1: the press stays
}

}  // namespace d2d::client
