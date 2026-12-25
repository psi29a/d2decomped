// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game
// test-sources: apps/d2d/common.cpp apps/d2d/items/items.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp apps/d2d/skills/tree.cpp
// test-includes: apps/d2d
// The HUD's hit boxes and the skill tree's icon spots against game.exe at 800x600 (ui_hit_boxes_cases.inc,
// tools/emu/ui_hit_boxes.py): the run button (FUN_00497440), the New Stats / New Skills buttons (FUN_004a6580,
// FUN_004a6630: game.exe's mode is the side open, d2d's the socket's x level_buttons gives; FUN_004a65e0,
// FUN_004a6690 the control panel's), and an icon's
// left by column (FUN_004aaa50) and bottom by row (FUN_004aa9c0); the quest log's tab under a point (FUN_004a26f0,
// quest_tab_of) and whether a move inside a list's box asks for its row (FUN_004beb70, rules::list_contains).
#include "common.hpp"
#include "panels/panels.hpp"
#include "skills/tree.hpp"

#include <hire_list.hpp>
#include <rules.hpp>

#include <cstdio>
#include <exception>

namespace {

struct HitCase { int function, first, second, third, answer; };

constexpr HitCase kCases[] = {
#include "ui_hit_boxes_cases.inc"
};

int d2d_answer(const HitCase& hit) {
    constexpr int kWidth = int(d2d::client::kScreenWidth);
    switch (hit.function) {
    case 0: return d2d::client::over_run_button(hit.first, hit.second) ? 1 : 0;
    case 1: return d2d::client::over_stats_button(hit.first == 2 ? kWidth / 2 + 0x28 : 0x28, hit.second, hit.third) ? 1 : 0;
    case 2: return d2d::client::over_skills_button((hit.first == 1 ? kWidth - kWidth / 2 : kWidth) - 0x49, hit.second, hit.third) ? 1 : 0;
    case 7: return d2d::client::over_panel_button(kWidth / 2 - 0xc2, hit.first, hit.second) ? 1 : 0;
    case 8: return d2d::client::over_panel_button(kWidth / 2 + 0xa3, hit.first, hit.second) ? 1 : 0;
    case 5: return d2d::client::quest_tab_of(hit.first, hit.second, hit.third != 0);
    case 6: {
        const auto packed = unsigned(hit.answer);
        const d2d::rules::ListBox box{ .x = hit.third & 0xffff, .y = hit.third >> 16, .width = int(packed & 0xffff), .height = int(packed >> 16 & 0x7fff) };
        return int((packed & 0x7fffffffu) | (d2d::rules::list_contains(box, hit.first, hit.second) ? 0x80000000u : 0u));
    }
    case 3: {
        d2d::rules::ClassSkill icon;
        icon.col = hit.first;
        icon.row = 1;
        return d2d::client::skill_icon_at(icon).first;
    }
    default: {
        d2d::rules::ClassSkill icon;
        icon.col = 1;
        icon.row = hit.first;
        return d2d::client::skill_icon_at(icon).second;
    }
    }
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& hit : kCases) {
        const int answer = d2d_answer(hit);
        if (answer != hit.answer) {
            std::fprintf(stderr, "function %d (%d, %d, %d): d2d %d, game.exe %d\n", hit.function, hit.first, hit.second, hit.third, answer, hit.answer);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d hit-box and icon cases as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ui_hit_boxes: %s\n", error.what());
    return 1;
}
