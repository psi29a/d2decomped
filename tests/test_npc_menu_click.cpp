// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game
// test-includes: apps/d2d
// The mouse on an NPC's menu: d2d's NpcMenuState::mouse_event and takes_press after each move,
// press and release, against game.exe's FUN_004b7270, FUN_004b73e0 and FUN_004b72e0
// (tools/emu/npc_menu_click.py: npc_menu_click_cases.inc).
#include "panels/npc_menu_mouse.hpp"
#include "ui.hpp"

#include <cstdio>
#include <exception>
#include <string>

namespace {
// lit .. shut: the box after the event.
struct Case { int menu, lines, choosable, event, x, y, tick, lit, sound, run, shut; };
constexpr Case kCases[] = {
#include "npc_menu_click_cases.inc"
};

// The oracle's box: 160 wide at (200, 150), its lines 15 tall.
d2d::client::NpcMenuState box_of(const Case& entry) {
    d2d::client::NpcMenuState menu;
    menu.npc = 0;
    menu.x = 200;
    menu.y = 150;
    menu.box_width = 160;
    menu.box_height = 15 * entry.lines + 6;
    for (int index = 0; index < entry.lines; ++index)
        menu.lines.push_back({ std::to_string(index), 15, 0, 0, (entry.choosable >> index & 1) == 0 });
    menu.select_first();
    menu.opened_ms = 1000;
    return menu;
}
}  // namespace

int main() try {
    using d2d::client::MenuEvent;
    int failed = 0, opened = -1;
    d2d::client::NpcMenuState menu;
    for (const auto& entry : kCases) {
        if (entry.menu != opened) menu = box_of(entry);
        opened = entry.menu;
        const auto event = entry.event == 0 ? MenuEvent::kMove : entry.event == 1 ? MenuEvent::kPress : MenuEvent::kRelease;
        const auto step = menu.mouse_event(event, entry.x, entry.y, 0, 1000U + unsigned(entry.tick));
        const bool shut = event == MenuEvent::kPress && menu.pressed && !menu.takes_press(entry.x, entry.y);
        if (menu.selected == entry.lit && step.run == entry.run && step.sounds == (entry.sound != 0) && shut == (entry.shut != 0)) continue;
        ++failed;
        std::fprintf(stderr, "menu %d, event %d at (%d, %d), %d ms: d2d lit %d run %d sound %d shut %d, game.exe %d %d %d %d\n", entry.menu, entry.event,
                     entry.x, entry.y, entry.tick, menu.selected, step.run, int(step.sounds), int(shut), entry.lit, entry.run, entry.sound, entry.shut);
    }
    if (failed) return 1;
    std::printf("ok: %zu events\n", sizeof(kCases) / sizeof(kCases[0]));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_npc_menu_click: %s\n", error.what());
    return 1;
}
