// SPDX-License-Identifier: GPL-3.0-or-later
#include "panels/keyboard_view.hpp"

#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"
#include "input/pad_keyboard.hpp"
#include "panels/pad_prompt.hpp"
#include "scene.hpp"

#include <font.hpp>
#include <palette.hpp>
#include <text_units.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

namespace {

using Colour = std::array<std::uint8_t, 3>;
constexpr Colour kBoard{ 14, 11, 8 }, kKey{ 44, 36, 26 }, kActionKey{ 30, 25, 19 }, kEdge{ 96, 80, 50 }, kDim{ 92, 82, 64 }, kPicked{ 150, 100, 22 },
    kActive{ 92, 68, 28 }, kInk{ 236, 222, 190 }, kWhite{ 255, 255, 255 };   // the fonts' letters are edged black: light ink alone reads

// A box `kept` / 8 of what's under it and the rest `colour`.
void fill(std::vector<std::uint8_t>& framebuffer, int left, int top, int width, int height, const Colour& colour, int kept = 0) {
    const int row_width = fb_width(framebuffer);
    for (int y = std::max(top, 0); y < std::min(top + height, fb_height()); ++y)
        for (int x = std::max(left, 0); x < std::min(left + width, row_width); ++x) {
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4];
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t((int(pixel[channel]) * kept + int(colour[channel]) * (8 - kept)) / 8);
        }
}

// In the screen's own palette and height: outside the game prompt_look's are the last game's.
pad::PromptLook look_for(const Scene& scene, const d2d::palette::Palette& pal, const Colour& tint, int size = -1) {
    auto look = prompt_look(scene, tint, size);
    look.pal = &pal;
    return look;
}

pad::Canvas canvas_of(std::vector<std::uint8_t>& framebuffer) { return { framebuffer, fb_width(framebuffer), fb_height() }; }

// The button that does a key's work wherever the highlight is, or none.
pad::Button shortcut(const pad::BoardKey& key, const pad::Keyboard& keyboard) {
    using pad::Button;
    const bool sticks = keyboard.sticks();
    switch (key.kind) {
        case pad::KeyKind::Backspace: return Button::West;
        case pad::KeyKind::Space: return Button::North;
        case pad::KeyKind::Enter: return sticks ? Button::Start : Button::RightTrigger;
        case pad::KeyKind::Shift: return sticks ? Button::LeftShoulder : Button::LeftTrigger;
        case pad::KeyKind::Caps: return Button::LeftStick;
        case pad::KeyKind::Hide: return keyboard.cancel();
        case pad::KeyKind::Letter: case pad::KeyKind::Arrow: break;
    }
    return Button::Count;
}

std::string_view word(pad::KeyKind kind) {
    switch (kind) {
        case pad::KeyKind::Backspace: return "Delete";
        case pad::KeyKind::Space: return "Space";
        case pad::KeyKind::Enter: return "Enter";
        case pad::KeyKind::Shift: return "Shift";
        case pad::KeyKind::Caps: return "Caps";
        case pad::KeyKind::Hide: return "Close";
        case pad::KeyKind::Letter: case pad::KeyKind::Arrow: break;
    }
    return {};
}

void draw_arrow(std::vector<std::uint8_t>& framebuffer, int centre_x, int centre_y, pad::Key arrow, const Colour& colour) {
    static constexpr int kHalf = 5;
    for (int along = 0; along <= kHalf; ++along) {       // from the point to the foot
        const int across = along, offset = along - kHalf / 2;
        if (arrow == pad::Key::Up || arrow == pad::Key::Down)
            fill(framebuffer, centre_x - across, centre_y + (arrow == pad::Key::Up ? offset : -offset), across * 2 + 1, 1, colour);
        else fill(framebuffer, centre_x + (arrow == pad::Key::Left ? offset : -offset), centre_y - across, 1, across * 2 + 1, colour);
    }
}

// A stick's dot: a clear bead with a light rim, so the letter under it still reads.
void draw_dot(std::vector<std::uint8_t>& framebuffer, int centre_x, int centre_y, int radius) {
    for (int down = -radius; down <= radius; ++down)
        for (int across = -radius; across <= radius; ++across) {
            const float away = std::hypot(float(across), float(down));
            if (away > float(radius) + 0.3f) continue;
            const bool dark = away > float(radius) - 0.7f, rim = !dark && away > float(radius) - 2.7f;
            fill(framebuffer, centre_x + across, centre_y + down, 1, 1, dark ? Colour{ 0, 0, 0 } : kWhite, rim ? 0 : dark ? 2 : 5);
        }
}

}  // namespace

void draw_keyboard(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::palette::Palette& pal, const pad::Keyboard& keyboard, std::string_view text) {
    const auto canvas = canvas_of(framebuffer);
    const int unit = std::min(canvas.width, 800) * 6 / 100, key_height = canvas.height * 6 / 100;
    const int board_width = int(pad::kBoardWidth * float(unit)), left = (canvas.width - board_width) / 2;
    const int strip = key_height + 2, height = strip + pad::kBoardRows * key_height + 8, top = canvas.height - height - 4;
    fill(framebuffer, left - 8, top - 2, board_width + 16, height + 4, kEdge);
    fill(framebuffer, left - 7, top - 1, board_width + 14, height + 2, kBoard);

    // What's typed, its end when it's long, and how the keys are picked.
    const auto& big = scene.font_formal12.line_height() > 0 ? scene.font_formal12 : scene.font;
    const auto look = look_for(scene, pal, kPromptGold, std::min(g_pad_prompts.size, 1));
    const int strip_middle = top + strip / 2;
    const std::string how = keyboard.sticks()
        ? pad::tilt_glyph(pad::Button::LeftStick) + " " + pad::glyph(pad::Button::LeftTrigger) + "   " + pad::tilt_glyph(pad::Button::RightStick) + " " + pad::glyph(pad::Button::RightTrigger)
        : pad::glyph(keyboard.confirm()) + " Type   " + pad::tilt_glyph(pad::Button::LeftStick) + " " + pad::tilt_glyph(pad::Button::RightStick) + " Both sticks";
    const int how_left = left + board_width - pad::measure_prompt(look, how);
    pad::draw_prompt(canvas, look, how_left, strip_middle - look.size / 2, how);
    const auto write = [&](const d2d::font::Font& font, int x, int middle, std::string_view words, const Colour& colour) {
        const int lift = &font == &scene.font_formal12 ? 8 : 0;    // PromptLook::lift
        font.draw_tinted(framebuffer, std::uint32_t(canvas.width), std::uint32_t(canvas.height), pal, x, middle - font.line_height() / 2 - lift, words, colour[0], colour[1], colour[2]);
    };
    std::string shown(text);
    const int room = how_left - left - 24;
    while (!shown.empty() && big.measure(shown) > room) shown.erase(0, d2d::tbl::unit_at(shown, 0).length);
    fill(framebuffer, left, top + 3, how_left - left - 12, strip - 6, { 0, 0, 0 });
    write(big, left + 6, strip_middle, shown + "_", kWhite);

    for (const auto& key : pad::board_keys()) {
        const int index = int(&key - pad::board_keys().data());
        const int x = left + int(std::lround(key.left * float(unit))), right = left + int(std::lround((key.left + key.width) * float(unit)));
        const int y = top + strip + 4 + key.row * key_height, width = right - x;
        const bool letter = key.kind == pad::KeyKind::Letter, picked = keyboard.highlighted(index), usable = keyboard.usable(key);
        const bool active = (key.kind == pad::KeyKind::Shift && keyboard.shift()) || (key.kind == pad::KeyKind::Caps && keyboard.caps());
        fill(framebuffer, x + 1, y + 1, width - 2, key_height - 2, picked ? kPromptFrame : kEdge);
        const int edge = picked ? 3 : 2;
        fill(framebuffer, x + edge, y + edge, width - 2 * edge, key_height - 2 * edge, picked ? kPicked : active ? kActive : letter ? kKey : kActionKey);
        const Colour ink = !usable ? kDim : picked ? kWhite : kInk;
        const int middle = y + key_height / 2;
        if (letter) {
            const std::string one(1, keyboard.letter(key));
            write(big, x + (width - big.measure(one) + 1) / 2, middle, one, ink);
            continue;
        }
        if (key.kind == pad::KeyKind::Arrow) { draw_arrow(framebuffer, x + width / 2, middle, key.arrow, ink); continue; }
        // The other keys: the button that does the same, and the word if there's room.
        const auto button = shortcut(key, keyboard);
        auto small = look_for(scene, pal, ink, 0);
        const int icon = pad::button_width(small, button), words = small.font->measure(word(key.kind));
        const bool both = icon + 5 + words <= width - 8;
        const int start = x + (width - icon - (both ? 5 + words : 0)) / 2;
        pad::draw_button(canvas, small, button, start, middle - small.size / 2);
        if (both) write(*small.font, start + icon + 5, middle, word(key.kind), ink);
    }
    if (keyboard.sticks())
        for (int side = 0; side < 2; ++side) {
            const auto& dot = keyboard.dot(side);
            draw_dot(framebuffer, left + int(std::lround(dot.x * float(unit))), top + strip + 4 + int(std::lround(dot.y * float(key_height))), key_height / 4);
        }
}

void draw_keyboard_hint(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::palette::Palette& pal, int left, int top) {
    const auto look = look_for(scene, pal, kPromptGold);
    const std::string prompt = pad::glyph(pad::Button::North) + " Type";
    fill(framebuffer, left - 6, top - 3, pad::measure_prompt(look, prompt) + 12, look.size + 6, { 0, 0, 0 }, 2);
    pad::draw_prompt(canvas_of(framebuffer), look, left, top, prompt);
}

}  // namespace d2d::client
