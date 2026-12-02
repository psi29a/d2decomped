// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The character-creation screen's classes (rules::kClassAnims, rules::class_anim_frame): each state's entry
// in the class records at 0x708a00 (tools/emu/class_anims.py prints them from game.exe), and FUN_005005b0's
// frame: delay x 40 ms, the steps held on their last frame, the loops over all frames but the last; and
// FUN_00500480's step (rules::class_anim_step): idle and hovered follow the mouse, a step ends at frames - 2.
#include <class_anim.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::rules::class_anim_frame;
    using d2d::rules::kClassAnims;
    // The Sorceress (4): her fw / nu3 / bw overlays additive; the Barbarian (0) and the Paladin (2): their fw opaque.
    assert(kClassAnims[4][2].overlay == R"(sorceress\sofws)" && kClassAnims[4][2].overlay_mode == 3);
    assert(kClassAnims[1][3].overlay == R"(necromancer\nenu3s)" && kClassAnims[1][3].overlay_mode == 3);
    assert(kClassAnims[0][2].overlay == R"(barbarian\bafws)" && kClassAnims[0][2].overlay_mode == 5);
    assert(kClassAnims[2][2].overlay == R"(paladin\pafws)" && kClassAnims[3][2].overlay.empty());
    // The Amazon's idle: 3 x 40 = 120 ms a frame, over frames 0..frames - 2.
    assert(class_anim_frame(d2d::rules::kClassIdle, 119, 10, kClassAnims[3][0].delay) == 0);
    assert(class_anim_frame(d2d::rules::kClassIdle, 120, 10, kClassAnims[3][0].delay) == 1);
    assert(class_anim_frame(d2d::rules::kClassIdle, 9 * 120, 10, 3) == 0);
    // The forward step: 40 ms a frame, held on its last.
    assert(class_anim_frame(d2d::rules::kClassForward, 80, 10, 1) == 2);
    assert(class_anim_frame(d2d::rules::kClassForward, 4000, 10, 1) == 9);
    assert(class_anim_frame(d2d::rules::kClassSelected, 4000, 1, 2) == 0);
    using d2d::rules::class_anim_step;
    // Hover moves idle to nu2 and back, keeping the loop's time; the steps end once frames - 2 has shown.
    const auto hovered = class_anim_step(d2d::rules::kClassIdle, 3, 10, true);
    assert(hovered.state == d2d::rules::kClassHovered && !hovered.restart);
    assert(class_anim_step(d2d::rules::kClassHovered, 3, 10, false).state == d2d::rules::kClassIdle);
    assert(class_anim_step(d2d::rules::kClassForward, 7, 10, false).state == d2d::rules::kClassForward);
    const auto selected = class_anim_step(d2d::rules::kClassForward, 8, 10, false);
    assert(selected.state == d2d::rules::kClassSelected && selected.restart);
    const auto back = class_anim_step(d2d::rules::kClassBack, 8, 10, false);
    assert(back.state == d2d::rules::kClassHovered && back.restart);
    assert(class_anim_step(d2d::rules::kClassSelected, 9, 10, true).state == d2d::rules::kClassSelected);
    std::printf("test_class_anim: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_class_anim: %s\n", error.what());
    return 1;
}
