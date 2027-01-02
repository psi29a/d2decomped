// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: font
// test-sources: apps/d2d/session/touch_pixels.cpp
// test-includes: apps/d2d
// The pictures the touch pages make of the game's own: no row of a letter is lost, and the plus's cross leaves only a bar. No game files.
#include "session/touch_pixels.hpp"

#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <vector>

namespace {

constexpr int kWide = 5, kHigh = 16, kInkTop = 5, kLine = 10;   // as the game's small font: letters low in a picture higher than the line

d2d::dc6::Sprite sheet() {
    std::vector<std::byte> bytes(28 + 32);
    const auto put = [&](std::size_t pixel, std::uint32_t value) { for (std::size_t byte = 0; byte < 4; ++byte) bytes[pixel + byte] = std::byte((value >> (8 * byte)) & 255); };
    put(0, 6); put(16, 1); put(20, 1); put(24, 28);
    put(32, kWide); put(36, kHigh);
    for (int row = kHigh - 1; row >= 0; --row) {               // from the foot up; each row its own colour
        if (row >= kInkTop) {
            bytes.push_back(std::byte{ kWide });
            bytes.insert(bytes.end(), kWide, std::byte(row));
        }
        bytes.push_back(std::byte{ 0x80 });
    }
    put(56, std::uint32_t(bytes.size() - 60));
    return d2d::dc6::Sprite(bytes);
}

d2d::font::Font small_font() {
    std::vector<std::byte> bytes;
    for (const int value : { int('W'), int('o'), int('o'), int('!'), 1, 0, 0, 0, 0, 0, 0, 0 }) bytes.push_back(std::byte(value));
    for (int code = 0; code < 128; ++code) {
        std::array<std::byte, 14> record{};
        record[0] = std::byte(code);
        record[3] = std::byte{ kWide };
        record[4] = std::byte{ kLine };
        bytes.insert(bytes.end(), record.begin(), record.end());
    }
    return { bytes, sheet() };
}

void letters() {
    const auto font = small_font();
    assert(font.line_height() == kLine);
    const auto line = d2d::client::letters_of(font, "Hi H");
    assert(line.width == 4 * kWide && line.height == kHigh);
    for (std::uint32_t row = 0; row < line.height; ++row)
        for (std::uint32_t column = 0; column < line.width; ++column)
            assert(line.pixels[std::size_t(row) * line.width + column] == (int(row) < kInkTop ? 0 : row));
    // Drawn that much higher, the ink's middle is the line's.
    assert(std::abs(kInkTop + kHigh - 2 * d2d::client::ink_drop(font) - kLine) <= 1);
    assert(d2d::client::letters_of(font, "").width == 0);
}

void minus() {
    constexpr int kSide = 32;
    constexpr std::uint8_t kShade = 1, kSign = 2, kGround = 10;    // the ground is 10 to 41, by row: a little lighter further down
    std::array<d2d::palette::Rgba, 256> colours{};
    colours[kShade] = { 20, 0, 0, 255 };
    colours[kSign] = { 230, 220, 170, 255 };
    for (std::size_t row = 0; row < kSide; ++row) colours[kGround + row] = { std::uint8_t(120 + 2 * row), 10, 10, 255 };
    const d2d::palette::Palette palette(colours);
    d2d::dc6::Frame plus;
    plus.width = plus.height = kSide;
    plus.pixels.resize(std::size_t(kSide * kSide));
    const auto pixel_at = [](int x, int y) { return std::size_t(y * kSide + x); };
    for (int y = 0; y < kSide; ++y) for (int x = 0; x < kSide; ++x) plus.pixels[pixel_at(x, y)] = std::uint8_t(kGround + y);
    const auto cross = [&](int left, int down, std::uint8_t colour) {
        for (int along = -7; along <= 7; ++along) for (int across = -1; across <= 1; ++across) {
            plus.pixels[pixel_at(17 + along + left, 16 + across + down)] = colour;
            plus.pixels[pixel_at(17 + across + left, 16 + along + down)] = colour;
        }
    };
    cross(-1, 1, kShade);
    cross(0, 0, kSign);
    plus.pixels[pixel_at(7, 20)] = kShade;                           // a last bit of shadow beside it goes too
    plus.pixels[pixel_at(6, 20)] = kSign;                            // and, pressed, a tip of the cross
    const auto made = d2d::client::minus_of(plus, palette);
    for (int y = 0; y < kSide; ++y)
        for (int x = 0; x < kSide; ++x) {
            const bool bar = x >= 10 && x <= 24 && y >= 15 && y <= 17, shade = !bar && x >= 9 && x <= 24 && y >= 15 && y <= 18;
            if (!bar && !shade && y >= 12 && y <= 21 && x >= 5 && x < 26) { assert(made.pixels[pixel_at(x, y)] >= kGround); continue; }   // lent from higher up
            assert(made.pixels[pixel_at(x, y)] == (bar ? kSign : shade ? kShade : kGround + y));
        }
    // Pressed, the plus is darker and one lower: so is the minus, inside the edge that's the plus's own.
    constexpr std::uint8_t kDeep = 60;                         // what's 60 further on in the palette is the same at 70%
    auto darker = colours;
    for (std::size_t index = 1; index < kDeep; ++index) {
        const auto shade = [&](std::uint8_t value) { return std::uint8_t(value * 7 / 10); };
        darker[index + kDeep] = { shade(colours[index].r), shade(colours[index].g), shade(colours[index].b), 255 };
    }
    const d2d::palette::Palette both(darker);
    auto pressed = plus;
    for (int y = 0; y < kSide; ++y) for (int x = 0; x < kSide; ++x) pressed.pixels[pixel_at(x, y)] = std::uint8_t(plus.pixels[pixel_at(x, y == 0 ? 0 : y - 1)] + kDeep);
    const auto rest = d2d::client::minus_of(plus, both), sunk = d2d::client::pressed_minus(plus, pressed, both);
    const auto light = [&](const d2d::dc6::Frame& frame, int x, int y) { return int(both.entries()[frame.pixels[pixel_at(x, y)]].r); };
    for (int x = 11; x <= 23; ++x) {
        assert(light(rest, x, 15) > 200 && light(sunk, x, 15) < 150);                                    // the bar's first row has moved down
        assert(light(sunk, x, 18) > 140 && light(sunk, x, 18) < 180);                                    // to here, darker
    }
    for (int y = 6; y <= 11; ++y) assert(light(sunk, 17, y) < light(rest, 17, y));                       // no part of the cross's upright
    // Each is a picture of its own to the GPU.
    assert(made.picture.number != plus.picture.number && rest.picture.number != plus.picture.number && sunk.picture.number != pressed.picture.number);
    assert(sunk.pixels[pixel_at(1, 1)] == pressed.pixels[pixel_at(1, 1)] && sunk.pixels[pixel_at(30, 30)] == pressed.pixels[pixel_at(30, 30)]);
}

// Of any size: nothing is read from outside it.
void sizes() {
    std::array<d2d::palette::Rgba, 256> colours{};
    for (std::size_t index = 0; index < colours.size(); ++index) colours[index] = { std::uint8_t(index), 10, 10, 255 };
    const d2d::palette::Palette palette(colours);
    for (const std::uint32_t wide : { 1U, 20U, 24U, 25U, 32U, 40U })
        for (std::uint32_t high = 1; high <= 40; ++high) {
            d2d::dc6::Frame plus;
            plus.width = wide;
            plus.height = high;
            for (std::uint32_t at = 0; at < wide * high; ++at) plus.pixels.push_back(std::uint8_t(100 + at % 50));
            const auto made = d2d::client::minus_of(plus, palette), sunk = d2d::client::pressed_minus(plus, plus, palette);
            assert(made.pixels.size() == plus.pixels.size() && sunk.pixels.size() == plus.pixels.size());
        }
}

}  // namespace

int main() try {
    letters();
    minus();
    sizes();
    std::printf("test_touch_pixels: passed\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_pixels: %s\n", error.what());
    return 1;
}
