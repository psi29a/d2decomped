// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: font palette dc6 game picture
// test-includes: apps/d2d
// test-sources: apps/d2d/input/pad_glyph.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
// The pad's button icons and the prompts carrying them: d2d's own, game.exe has no pad.
#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

int main() try {
    using namespace d2d::client::pad;
    constexpr int kWidth = 64, kHeight = 48;
    d2d::client::g_fb_height = kHeight;
    // Every button on every pad has a face, inside its box, and draws.
    for (const Family family : { Family::Xbox, Family::PlayStation, Family::Nintendo, Family::Deck })
        for (int index = 0; index < int(Button::Count); ++index) {
            const auto button = Button(index);
            const auto shape = button_shape(family, button);
            assert(!shape.text.empty() || !shape.lines.empty());
            for (const auto& line : shape.lines)
                for (const float edge : { line.from_x, line.from_y, line.to_x, line.to_y }) assert(edge >= 0.f && edge <= 1.f);
            for (const int size : { 14, 16, 22 }) {
                std::vector<std::uint8_t> pixels(std::size_t(kWidth * kHeight * 4), 90);
                for (std::size_t alpha = 3; alpha < pixels.size(); alpha += 4) pixels[alpha] = 0xFF;
                draw_button(pixels, { .family = family, .size = size }, button, 8, 8);
                const auto drawn = std::ranges::count_if(pixels, [](std::uint8_t value) { return value != 90 && value != 0xFF; });
                assert(drawn > size * size / 2);
                for (int channel = 3; channel < int(pixels.size()); channel += 4) assert(pixels[std::size_t(channel)] == 0xFF);   // a framebuffer stays opaque
            }
        }
    // Two buttons of one pad don't look alike.
    for (const Family family : { Family::Xbox, Family::PlayStation, Family::Nintendo, Family::Deck }) {
        std::vector<std::vector<std::uint8_t>> faces;
        for (int index = 0; index < int(Button::Count); ++index) {
            const auto shape = button_shape(family, Button(index));
            if (!shape.text.empty()) continue;   // letters need a font, and labels differ
            auto& pixels = faces.emplace_back(std::size_t(kWidth * kHeight * 4));
            draw_button(pixels, { .family = family }, Button(index), 8, 8);
        }
        for (std::size_t first = 0; first < faces.size(); ++first)
            for (std::size_t second = first + 1; second < faces.size(); ++second) assert(faces[first] != faces[second]);
    }
    // A prompt follows a remap, and reads as text.
    Bindings bindings;
    const std::string use = glyph(bindings, Action::Interact) + " Use";
    assert(plain(Family::Xbox, use) == "RS Use" && plain(Family::PlayStation, use) == "R3 Use");
    bindings[Action::Interact] = { Bindings::kNone, Button::South };
    assert(plain(Family::PlayStation, glyph(bindings, Action::Interact)) == "Cross");
    bindings[Action::Interact] = { Bindings::kNone, Bindings::kNone };
    assert(glyph(bindings, Action::Interact) == "-");
    assert(plain(Family::Xbox, hold_glyph(Button::South) + " Equip") == "Hold A Equip");
    assert(plain(Family::Xbox, "no icon \x01") == "no icon \x01");   // a stray mark is text
    // Its width is its icons'; off the edge it stops at the edge.
    const PromptLook look{ .size = 16 };
    assert(measure_prompt(look, glyph(Button::DpadUp) + glyph(Button::DpadDown)) == 2 * button_width(look, Button::DpadUp));
    assert(measure_prompt(look, hold_glyph(Button::South)) > measure_prompt(look, glyph(Button::South)));
    std::vector<std::uint8_t> pixels(std::size_t(kWidth * kHeight * 4), 90);
    const int end = draw_prompt(pixels, look, kWidth - 6, kHeight - 6, glyph(Button::DpadUp));
    assert(end == kWidth - 6 + button_width(look, Button::DpadUp));
    // A hold's ring fills.
    std::vector<std::uint8_t> none = pixels, some = pixels, all = std::move(pixels);
    draw_prompt(none, look, 8, 8, hold_glyph(Button::South), { Button::East, 1.f });
    draw_prompt(some, look, 8, 8, hold_glyph(Button::South), { Button::South, .3f });
    draw_prompt(all, look, 8, 8, hold_glyph(Button::South), { Button::South, 1.f });
    assert(none != some && some != all);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pad_glyph: %s\n", error.what());
    return 1;
}
