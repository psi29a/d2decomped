// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for panels/help.hpp.
#include "panels/help.hpp"

#include "common.hpp"
#include "input/keyconfig.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace d2d::client {

namespace {

// The close button (FUN_00494e40), bottom 0x38; hit FUN_00494f30: a 0x21 square from (x, 0x18).
constexpr int kCloseBottom = 0x38;
[[nodiscard]] int close_x() { return large_screen() ? 0x2ad : 0x20d; }   // 0x496720

// The layouts below are tools/emu/help_layout.py's run of game.exe's draws at each resolution.
// A white bullet's bottom-left and its line's top and bottom (FUN_00494a00 at 800x600, FUN_00494680 at
// 640x480: the line is two pixels, x + 3 and x + 4, in palette colour 0xff).
struct Pointer { int x, bottom, line_top, line_bottom; };
constexpr std::array<Pointer, 11> kPointers = { {
    { 0x37, 0x217, 0x1e6, 0x214 }, { 0x82, 0x234, 0x1bd, 0x231 }, { 0xd9, 0x23f, 0x177, 0x23c }, { 0x104, 0x249, 0x20e, 0x246 },
    { 0x136, 0x249, 0x1e6, 0x246 }, { 0x16d, 0x235, 0x20d, 0x232 }, { 0x1bd, 0x21c, 0x1c3, 0x219 }, { 0x212, 0x239, 0x20d, 0x236 },
    { 0x23c, 0x23f, 0x177, 0x23c }, { 0x29e, 0x234, 0x1bd, 0x231 }, { 0x2e4, 0x217, 0x1e6, 0x214 },
} };
constexpr std::array<Pointer, 9> kSmallPointers = { {
    { 51, 414, 365, 411 }, { 127, 444, 325, 441 }, { 178, 464, 405, 461 }, { 227, 464, 365, 461 }, { 284, 445, 405, 442 },
    { 350, 415, 325, 411 }, { 445, 450, 405, 446 }, { 503, 445, 325, 441 }, { 582, 415, 365, 411 },
} };

// FUN_00495410's labels at 800x600, FUN_00495dc0's at 640x480: string, x (the
// centre, or the left edge), baseline; `key`: the function whose first key
// fills its %s (-1: none). The title and Close come first (centred, the
// title font).
struct Label { std::uint16_t id; int x, baseline; bool centred; int key; };
constexpr std::array<Label, 28> kLabels = { {
    { 0x1067, 117, 78, false, keys::kRun }, { 0x1068, 117, 98, false, keys::kShowItems }, { 0x1069, 117, 118, false, keys::kStandStill },
    { 0x106a, 117, 138, false, keys::kAutomap }, { 0x106b, 117, 158, false, -1 }, { 0x106c, 117, 178, false, -1 },
    { 0x106d, 117, 198, false, -1 }, { 0x106e, 117, 218, false, keys::kHelp },
    { 0x106f, 59, 481, true, -1 }, { 0x1070, 134, 410, true, -1 }, { 0x1071, 134, 425, true, -1 }, { 0x1072, 134, 440, true, -1 },
    { 0xf92, 222, 375, true, -1 }, { 0x1074, 264, 506, true, -1 }, { 0x1075, 264, 521, true, -1 }, { 0x1076, 314, 481, true, -1 },
    { 0x1077, 369, 505, true, -1 }, { 0x1078, 369, 520, true, -1 }, { 0x1079, 449, 401, true, -1 }, { 0x107a, 449, 416, true, -1 },
    { 0x107b, 449, 431, true, -1 }, { 0x107c, 449, 446, true, -1 }, { 0x107d, 534, 520, true, -1 }, { 0xf93, 572, 375, true, -1 },
    { 0x1073, 674, 410, true, -1 }, { 0x1071, 674, 425, true, -1 }, { 0x1072, 674, 440, true, -1 }, { 0x107e, 744, 481, true, -1 },
} };
constexpr std::array<Label, 26> kSmallLabels = { {
    { 0x1067, 117, 78, false, keys::kRun }, { 0x1068, 117, 98, false, keys::kShowItems }, { 0x1069, 117, 118, false, keys::kStandStill },
    { 0x106a, 117, 138, false, keys::kAutomap }, { 0x106b, 117, 158, false, -1 }, { 0x106c, 117, 178, false, -1 },
    { 0x106d, 117, 198, false, -1 }, { 0x106e, 117, 218, false, keys::kHelp },
    { 0x106f, 55, 360, true, -1 }, { 0x1070, 131, 290, true, -1 }, { 0x1071, 131, 305, true, -1 }, { 0x1072, 131, 320, true, -1 },
    { 0x1074, 182, 385, true, -1 }, { 0x1075, 182, 400, true, -1 }, { 0x1076, 231, 360, true, -1 }, { 0x1077, 288, 385, true, -1 },
    { 0x1078, 288, 400, true, -1 }, { 0x1079, 354, 275, true, -1 }, { 0x107a, 354, 290, true, -1 }, { 0x107b, 354, 305, true, -1 },
    { 0x107c, 354, 320, true, -1 }, { 0x107d, 449, 400, true, -1 }, { 0x1073, 507, 290, true, -1 }, { 0x1071, 507, 305, true, -1 },
    { 0x1072, 507, 320, true, -1 }, { 0x107e, 586, 360, true, -1 },
} };
// The border's pieces by their bottom-left: 800helpborder's seven (FUN_004944f0), helpborder's eight (FUN_004943b0).
constexpr std::array<std::array<int, 2>, 7> kBorder = { { { 0, 0x100 }, { 0, 0x200 }, { 0x42, 0x14 }, { 0x142, 0x14 },
                                                          { 0x217, 0x100 }, { 0x30c, 0x100 }, { 0x30c, 0x200 } } };
constexpr std::array<std::array<int, 2>, 8> kSmallBorder = { { { 0, 256 }, { 256, 256 }, { 0, 432 }, { 256, 432 },
                                                               { 320, 256 }, { 576, 256 }, { 320, 432 }, { 576, 432 } } };

}  // namespace

bool HelpScreen::input(const Mouse& mouse) {
    const bool over = mouse.x >= close_x() && mouse.x <= close_x() + 0x20 && mouse.y >= 0x18 && mouse.y <= 0x18 + 0x20;
    if (mouse.press_this_frame && over) close_down = true;
    if (mouse.release_this_frame) {
        const bool closes = close_down && over;
        close_down = false;
        if (closes) { open = false; return true; }
    }
    return false;
}

void HelpScreen::draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const keys::Table& table) const {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    // FUN_00494eb0: the screen above the control panel half dark.
    for (int y = 0; y < ui_height() - 0x31; ++y)
        for (int x = 0; x < ui_width(); ++x)
            for (int channel = 0; channel < 3; ++channel) {
                auto& value = framebuffer[(std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4 + std::size_t(channel)];
                value = std::uint8_t(value / 2);
            }
    const auto cel = [&](const d2d::dc6::Sprite& sprite, int frame, int left, int bottom) {   // FUN_004f6480, draw mode 5
        if (frame < 0 || std::uint32_t(frame) >= sprite.frames_per_direction()) return;
        const auto& image = sprite.frame(0, std::uint32_t(frame));
        blit_sprite(framebuffer, image, pal, left, bottom - int(image.height));
    };
    const bool large = large_screen();
    const std::span<const std::array<int, 2>> border = large ? std::span<const std::array<int, 2>>(kBorder) : kSmallBorder;
    for (std::size_t piece = 0; piece < border.size(); ++piece)
        cel(large ? scene.help_border : scene.help_border_small, int(piece), border[piece][0], border[piece][1]);
    cel(scene.store_buttons, close_down ? 11 : 10, close_x(), kCloseBottom);            // FUN_00494e40: buysellbtn
    for (int line = 0; line < 8; ++line) cel(scene.help_yellow_bullet, 0, 0x68, 0x49 + 0x14 * line);   // FUN_00494620
    const auto white = pal[0xff];
    for (const auto& pointer : large ? std::span<const Pointer>(kPointers) : kSmallPointers) {
        cel(scene.help_white_bullet, 0, pointer.x, pointer.bottom);
        for (int y = pointer.line_top; y <= pointer.line_bottom && y < ui_height(); ++y)
            for (const int x : { pointer.x + 3, pointer.x + 4 }) {
                auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4];
                pixel[0] = white.r; pixel[1] = white.g; pixel[2] = white.b;
            }
    }
    // FUN_00495410: the title and Close in the font then current (unverified:
    // taken as Font16), the rest in FontFormal12 (5), white.
    const auto& title_font = scene.font;
    const auto& text_font = scene.font_formal12.line_height() > 0 ? scene.font_formal12 : scene.font;
    const auto put = [&](const d2d::font::Font& font, const std::string& words, int x, int baseline, bool centred) {
        font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, centred ? x - font.measure(words) / 2 : x, glyph_top(font, baseline), words);
    };
    put(title_font, string_id(scene, 0x1066), large ? 0x17c : 0x131, 0x11, true);
    put(title_font, string_id(scene, 0x1030), large ? 701 : 0x21d, 0x49, true);
    for (const auto& label : large ? std::span<const Label>(kLabels) : kSmallLabels) {
        std::string words = string_id(scene, label.id);
        if (label.key >= 0)
            if (const auto marker = words.find("%s"); marker != std::string::npos) {
                const auto key = keys::key_of(table, label.key, 1);
                const auto name = keys::name_id(key);
                words.replace(marker, 2, name ? string_id(scene, name) : std::string(1, char(key & 0xff)));
            }
        put(text_font, words, label.x, label.baseline, label.centred);
    }
}

}  // namespace d2d::client
