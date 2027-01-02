// SPDX-License-Identifier: GPL-3.0-or-later
#include "session/touch_pixels.hpp"

#include <colour_text.hpp>
#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {
std::array<std::uint8_t, 256> before_ramp{};
std::uint64_t ramps = 0;                                     // read so far
}  // namespace

bool read_ramp() {
    std::array<std::uint8_t, 256> inverse{};
    int from = 0, seen = 0;
    for (auto& level_before : inverse) {
        const auto shown = [](int level) { const auto grey = std::uint8_t(level); return int(d2d::palette::Palette::ramp({ grey, grey, grey, 0xFF }).g); };
        while (from < 255 && shown(from) < seen) ++from;
        level_before = std::uint8_t(from);
        ++seen;
    }
    const bool changed = std::exchange(before_ramp, inverse) != inverse;
    if (changed) ++ramps;
    return changed;
}

d2d::palette::Rgba unramped(d2d::palette::Rgba colour) { return { before_ramp[colour.r], before_ramp[colour.g], before_ramp[colour.b], colour.a }; }

std::uint64_t ramp_number() { return ramps; }

int ink_drop(const d2d::font::Font& font) {
    const auto* capital = font.find('H');
    if (!capital || capital->frame >= font.sheet().total_frames()) return 0;
    const auto& frame = font.sheet().frame(0, capital->frame);
    int top = -1, bottom = -1;
    for (std::size_t at = 0; at < frame.pixels.size(); ++at) {
        if (frame.pixels[at] == 0) continue;
        bottom = int(at / frame.width);
        if (top < 0) top = bottom;
    }
    return top < 0 ? 0 : int(std::lround(float(top + bottom + 1 - font.line_height()) * .5f));
}

d2d::dc6::Frame letters_of(const d2d::font::Font& font, std::string_view text) {
    d2d::dc6::Frame out;
    d2d::tbl::for_each_drawn_unit(text, [&](char16_t unit) {
        if (const auto* glyph = font.find(unit)) {
            out.width += glyph->width;
            out.height = std::max(out.height, font.sheet().frame(0, glyph->frame).height);
        }
    });
    out.pixels.resize(std::size_t(out.width) * out.height);
    std::uint32_t left = 0;
    d2d::tbl::for_each_drawn_unit(text, [&](char16_t unit) {
        const auto* glyph = font.find(unit);
        if (!glyph) return;
        const auto& letter = font.sheet().frame(0, glyph->frame);
        for (std::uint32_t row = 0; row < letter.height; ++row)
            for (std::uint32_t column = 0; column < letter.width && left + column < out.width; ++column)
                if (const auto pixel = letter.pixels[std::size_t(row) * letter.width + column]; pixel != 0) out.pixels[std::size_t(row) * out.width + left + column] = pixel;
        left += glyph->width;
    });
    return out;
}

d2d::dc6::Frame minus_of(const d2d::dc6::Frame& plus, const d2d::palette::Palette& palette) {
    // Measured on the game's, 32 x 32: the cross with its shadow is x 8 to 25, y 7 to 26. Art of another size goes by its share.
    const int wide = int(plus.width), high = int(plus.height);
    const auto share = [](int amount, int whole) { return std::abs(whole - 32) <= 3 ? amount : amount * whole / 32; };
    const int left = share(8, wide), right = share(25, wide), top = share(7, high), foot = share(26, high);
    const int bar_left = share(10, wide), bar_right = share(24, wide), bar_top = share(15, high), bar_foot = share(17, high);
    auto out = plus;
    if (left < 3 || right + 1 >= wide || foot >= high) return out;
    const auto place = [&](int x, int y) { return std::size_t(y * wide + x); };
    const auto light = [&](std::uint8_t index) { const auto colour = palette.entries()[index]; return 3 * int(colour.r) + 6 * int(colour.g) + int(colour.b); };
    const auto darker = [&](std::uint8_t one, std::uint8_t other) { return light(one) < light(other); };
    constexpr int kBeside = 3;                               // so many columns at its left; the pressed one's cross ends in them
    const int tip_top = share(12, high), tip_foot = share(21, high), clear = tip_top - share(8, high);
    if (clear <= 0) return out;
    out.picture = {};                                        // another picture now: the GPU keeps them by their number
    for (int y = tip_top; y <= tip_foot; ++y)                // there, what's above: the button's edge goes on down it
        for (int x = left - kBeside; x < left; ++x) out.pixels[place(x, y)] = plus.pixels[place(x, tip_top - 1 - (y - tip_top) % clear)];
    for (int y = top; y <= foot; ++y) {                      // what's beside the cross, from one side into the other
        const auto one = palette.entries()[out.pixels[place(left - 2, y)]], two = palette.entries()[out.pixels[place(left - 1, y)]], other = palette.entries()[plus.pixels[place(right + 1, y)]];
        for (int x = left; x <= right; ++x) {
            const auto mix = [&](int from, int also, int end) { return (from + also) / 2 + (end - (from + also) / 2) * (x - left + 1) / (right - left + 2); };
            out.pixels[place(x, y)] = palette.nearest(mix(one.r, two.r, other.r), mix(one.g, two.g, other.g), mix(one.b, two.b, other.b));
        }
    }
    std::vector<std::uint8_t> bar, cross;
    for (int y = bar_top; y <= bar_foot; ++y)
        for (int x = bar_left; x <= bar_right; ++x) bar.push_back(plus.pixels[place(x, y)]);
    for (int y = top; y <= foot; ++y)
        for (int x = left; x <= right; ++x) cross.push_back(plus.pixels[place(x, y)]);
    std::ranges::nth_element(bar, bar.begin() + std::ptrdiff_t(bar.size() / 2), darker);
    const auto usual = bar[bar.size() / 2], shadow = *std::ranges::min_element(cross, darker);
    for (int y = bar_top; y <= bar_foot + 1; ++y)
        for (int x = bar_left - 1; x <= bar_right; ++x) {
            const auto own = plus.pixels[place(x, y)];
            out.pixels[place(x, y)] = x < bar_left || y > bar_foot ? shadow : std::abs(light(own) - light(usual)) * 10 <= light(usual) ? own : usual;
        }
    return out;
}

d2d::dc6::Frame pressed_minus(const d2d::dc6::Frame& plus, const d2d::dc6::Frame& pressed, const d2d::palette::Palette& palette) {
    const auto rest = minus_of(plus, palette);
    const int wide = int(plus.width), high = int(plus.height);
    constexpr int kFurthest = 3, kLeast = 25;                // so large, that far off its middle is still on the picture
    if (pressed.width != plus.width || pressed.height != plus.height || wide < kLeast || high < kLeast) return minus_of(pressed, palette);
    auto out = pressed;
    out.picture = {};
    const auto place = [&](int x, int y) { return std::size_t(y * wide + x); };
    const auto light = [&](std::uint8_t index) { const auto colour = palette.entries()[index]; return 3 * int(colour.r) + 6 * int(colour.g) + int(colour.b); };
    // The plus's own middle, without the button's edge.
    const int left = wide * 5 / 32, right = wide * 28 / 32, top = high * 4 / 32, foot = high * 28 / 32;
    long long before = 0, after = 0;
    for (int y = top; y <= foot; ++y)
        for (int x = left; x <= right; ++x) { before += light(plus.pixels[place(x, y)]); after += light(pressed.pixels[place(x, y)]); }
    if (before <= 0) return out;
    const int share = std::clamp(int(after * 100 / before), 50, 88);   // of its light; never so near all of it that a press isn't seen
    int across = 0, down = 0;
    long long least = -1;
    for (int step_y = -kFurthest; step_y <= kFurthest; ++step_y)
        for (int step_x = -kFurthest; step_x <= kFurthest; ++step_x) {
            long long apart = 0;
            for (int y = top; y <= foot; ++y)
                for (int x = left; x <= right; ++x)
                    apart += std::abs(light(pressed.pixels[place(x, y)]) * before / 100 - light(plus.pixels[place(x - step_x, y - step_y)]) * after / 100);
            if (least >= 0 && apart >= least) continue;
            least = apart;
            across = step_x;
            down = step_y;
        }
    for (int y = top; y <= foot; ++y)
        for (int x = left; x <= right; ++x) {
            const auto colour = palette.entries()[rest.pixels[place(x - across, y - down)]];
            out.pixels[place(x, y)] = palette.nearest(int(colour.r) * share / 100, int(colour.g) * share / 100, int(colour.b) * share / 100);
        }
    return out;
}

}  // namespace d2d::client
