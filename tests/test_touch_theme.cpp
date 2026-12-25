// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game palette font dc6
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/theme.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
#include "common.hpp"
#include "input/touch/theme.hpp"
#include "render/canvas.hpp"

#include <array>
#include <palette.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <utility>
#include <vector>

int main() try {
    using namespace d2d::client::touch;
    assert(!points_available(0) && !points_available(-1) && points_available(1));
    assert((stamina_colour(100, 100, false) == std::array<int, 3>{ 244, 192, 76 }));
    assert((stamina_colour(24, 100, false) == std::array<int, 3>{ 255, 0, 0 }));
    assert((stamina_colour(0, 0, false) == std::array<int, 3>{ 255, 0, 0 }));
    assert((stamina_colour(100, 100, true) == std::array<int, 3>{ 0, 0, 255 }));
    using Colour = d2d::palette::Rgba;
    const std::array<Colour, 4> palette{{ { 255, 0, 0, 0 }, { 100, 90, 80, 255 },
                                         { 170, 20, 10, 255 }, { 220, 120, 100, 255 } }};
    const std::array<std::uint8_t, 4> indices{ 0, 1, 2, 3 };
    const auto red = notification_colour(std::span<const std::uint8_t>(indices), std::span<const Colour>(palette));
    assert((red == std::array<int, 3>{ 170, 20, 10 }));
    assert((notification_colour(std::span<const std::uint8_t>{}, std::span<const Colour>(palette)) == std::array<int, 3>{}));
    constexpr int width = 32, height = 32;
    const auto same = [](d2d::palette::Rgba one, d2d::palette::Rgba other) { return one == other; };
    d2d::client::Sketch face(0, 0, width, height);
    draw_button_face(face, 4, 4, 24, 24);
    assert(face.at(4, 4).a == 0);                          // corners remain untouched
    assert(face.at(16, 16).a == 0xFF && face.at(16, 16).r < 50);   // a dark face
    assert(face.at(16, 6).r > face.at(16, 16).r);          // bronze bevel
    auto notified = face;
    tint_notification_face(notified, 4, 4, 24, 24, red);
    assert(notified.at(16, 16).r > notified.at(16, 16).g);
    assert(notified.at(16, 6).r > notified.at(16, 16).r);
    assert(same(notified.at(4, 4), face.at(4, 4)));

    // The artwork inside the bevel darkens, more when disabled; the rim is preserved.
    d2d::client::Sketch mark(0, 0, width, height);
    mark_button_art(mark, 4, 4, 24, 24);
    const auto shaded = [&](ButtonState state) {
        std::vector<std::uint8_t> frame(std::size_t(d2d::client::kScreenWidth) * d2d::client::kScreenHeight * 4, 200);
        d2d::client::Canvas(frame).stamp(mark.stamp(), button_art_share(state));
        return [frame = std::move(frame)](int x, int y) { return int(frame[(std::size_t(y) * d2d::client::kScreenWidth + std::size_t(x)) * 4]); };
    };
    const auto pressed = shaded(ButtonState::Pressed), disabled = shaded(ButtonState::Disabled), plain = shaded(ButtonState::Normal);
    assert(plain(16, 16) == 200 && pressed(16, 16) == 200 * 190 / 255 && disabled(16, 16) == 200 * 110 / 255);
    assert(pressed(16, 6) == 200 && pressed(4, 4) == 200);

    d2d::client::Sketch clipped(0, 0, width, height);      // partly off the sketch
    draw_button_face(clipped, -12, -12, 24, 24);
    assert(clipped.at(0, 0).a == 0xFF && clipped.at(31, 31).a == 0);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
