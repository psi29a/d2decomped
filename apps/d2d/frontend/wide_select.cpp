// SPDX-License-Identifier: GPL-3.0-or-later
#include "frontend/wide_select.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>

namespace d2d::client {
namespace {

struct Part { int x, y, width, height; };

/** `at` along a side of `size`, which every second time runs back, so no join shows. */
int mirrored(int pixel, int size) { const int turn = pixel % (2 * size); return turn < size ? turn : 2 * size - 1 - turn; }

void copy(const Picture& from, int from_x, int from_y, Picture& onto, int x, int y) {
    if (x < 0 || y < 0 || x >= onto.width || y >= onto.height) return;
    std::ranges::copy(from.at(from_x, from_y), onto.at(x, y).begin());
}

/** `part` of `from` over `room`, repeated where that's larger; `meeting`, from every side to the middle, so that it joins what's round it. */
void repeat(const Picture& from, const Part& part, Picture& onto, const Part& room, bool meeting = false) {
    const auto along = [meeting](int pixel, int size, int whole) { return meeting && pixel * 2 >= whole ? size - 1 - mirrored(whole - 1 - pixel, size) : mirrored(pixel, size); };
    for (int y = 0; y < room.height; ++y)
        for (int x = 0; x < room.width; ++x) copy(from, part.x + along(x, part.width, room.width), part.y + along(y, part.height, room.height), onto, room.x + x, room.y + y);
}

/** `part` of `from` at (x, y) of it, between its pixels. */
std::array<float, 4> between(const Picture& from, const Part& part, float x, float y) {
    const float along = std::clamp(x - .5f, 0.f, float(part.width - 1)), down = std::clamp(y - .5f, 0.f, float(part.height - 1));
    const int left = int(along), top = int(down), right = std::min(left + 1, part.width - 1), foot = std::min(top + 1, part.height - 1);
    const float part_x = along - float(left), part_y = down - float(top);
    std::array<float, 4> out{};
    for (std::size_t channel = 0; channel < 4; ++channel) {
        const auto one = [&](int column, int row) { return float(from.at(part.x + column, part.y + row)[channel]); };
        out[channel] = (one(left, top) * (1.f - part_x) + one(right, top) * part_x) * (1.f - part_y) + (one(left, foot) * (1.f - part_x) + one(right, foot) * part_x) * part_y;
    }
    return out;
}

/** `part` over `room`, enlarged by `across` and `down` from `skipped` rows on. */
void enlarge(const Picture& from, const Part& part, Picture& onto, const Part& room, float across, float down, float skipped = 0.f) {
    for (int y = 0; y < room.height; ++y)
        for (int x = 0; x < room.width; ++x) {
            const auto shown = between(from, part, (float(x) + .5f) / across, (float(y) + .5f + skipped) / down);
            if (room.x + x < 0 || room.x + x >= onto.width || room.y + y >= onto.height) continue;
            std::ranges::transform(shown, onto.at(room.x + x, room.y + y).begin(), [](float value) { return std::uint8_t(std::lround(value)); });
        }
}

/** 0 to 1 over `soft` pixels, without a corner at either end. */
float eased(float from, float soft) { const float part = std::clamp(from / soft, 0.f, 1.f); return part * part * (3.f - 2.f * part); }

void blend(const std::array<float, 4>& colour, float part, std::span<std::uint8_t, 4> pixel) {
    for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t(std::lround(float(pixel[channel]) * (1.f - part) + colour[channel] * part));
}

/** The button's plain stone over and over in soft patches, turned differently, so that neither a seam nor a pattern shows. */
Picture stone_field(const Picture& art, int width, int height) {
    constexpr Part kPlain{ 28, 12, 112, 36 };
    constexpr int kAcross = 50, kDown = 14;
    std::array<float, 4> mean{};
    for (int y = 0; y < kPlain.height; ++y)
        for (int x = 0; x < kPlain.width; ++x)
            for (std::size_t channel = 0; channel < 4; ++channel) mean[channel] += float(art.at(kPlain.x + x, kPlain.y + y)[channel]) / float(kPlain.width * kPlain.height);
    Picture out(width, height);
    for (int y = 0; y < height; ++y) for (int x = 0; x < width; ++x) { blend(mean, 1.f, out.at(x, y)); out.at(x, y)[3] = 0xFF; }
    std::uint32_t chance = std::uint32_t(width * 31 + height);
    const auto any = [&](int most) { chance = chance * 1664525U + 1013904223U; return int((chance >> 16) % std::uint32_t(most)); };
    for (int top = -16; top < height; top += kDown)
        for (int left = -40; left < width; left += kAcross) {
            const int from_x = left + any(25) - 12, from_y = top + any(9) - 4, turn = any(4);
            for (int y = std::max(0, -from_y); y < std::min(kPlain.height, height - from_y); ++y)
                for (int x = std::max(0, -from_x); x < std::min(kPlain.width, width - from_x); ++x) {
                    const float seen = eased(float(std::min(x, kPlain.width - 1 - x)), 18.f) * eased(float(std::min(y, kPlain.height - 1 - y)), 14.f);
                    const auto colour = art.at(kPlain.x + ((turn & 1) != 0 ? kPlain.width - 1 - x : x), kPlain.y + ((turn & 2) != 0 ? kPlain.height - 1 - y : y));
                    blend({ float(colour[0]), float(colour[1]), float(colour[2]), 255.f }, seen, out.at(from_x + x, from_y + y));
                }
        }
    return out;
}

}  // namespace

Picture resized(const Picture& art, int width, int height, int corner, bool filled) {
    Picture out(width, height);
    const int across = art.width - 2 * corner, down = art.height - 2 * corner;
    for (int row = 0; row < 3; ++row)
        for (int column = 0; column < 3; ++column) {
            if (row == 1 && column == 1 && !filled) continue;
            const auto side = [corner](int which, int size, int middle) { return which == 0 ? std::array{ 0, corner } : which == 1 ? std::array{ corner, middle } : std::array{ size - corner, corner }; };
            const auto from_x = side(column, art.width, across), from_y = side(row, art.height, down);
            const auto at_x = side(column, width, width - 2 * corner), at_y = side(row, height, height - 2 * corner);
            repeat(art, { from_x[0], from_y[0], from_x[1], from_y[1] }, out, { at_x[0], at_y[0], at_x[1], at_y[1] }, true);
        }
    return out;
}

Picture wide_button(const Picture& art, int width, int height) {
    constexpr int kCorner = 26, kInX = 24, kInY = 13;
    constexpr float kRound = 9.f, kSoft = 7.f;
    auto out = resized(art, width, height, kCorner, true);
    const auto stone = stone_field(art, width - 2 * kInX, height - 2 * kInY);
    const float half_x = float(stone.width) * .5f, half_y = float(stone.height) * .5f;
    for (int y = 0; y < stone.height; ++y)
        for (int x = 0; x < stone.width; ++x) {              // its rounded edge runs into the button's own
            const float off_x = std::abs(float(x) + .5f - half_x) - (half_x - 2.f - kRound), off_y = std::abs(float(y) + .5f - half_y) - (half_y - 2.f - kRound);
            const float inside = kRound - std::hypot(std::max(off_x, 0.f), std::max(off_y, 0.f)) - std::min(std::max(off_x, off_y), 0.f);
            const auto colour = stone.at(x, y);
            blend({ float(colour[0]), float(colour[1]), float(colour[2]), 255.f }, eased(inside, kSoft), out.at(kInX + x, kInY + y));
        }
    return out;
}

Picture wide_select(const Picture& old, int width, int left, int right) {
    constexpr int kHigh = 600, kGround = 470, kInside = 86, kFoot = 458;   // the old window is (34, 12) to (601, 468)
    constexpr int kOldLeft = 34, kOldRight = 601, kHouse = 800 - kOldRight, kGroove = 20, kEnd = 70, kTop = 12;
    Picture out(width, kHigh);
    const int wide = right - left, room = wide - kGroove, high = kFoot - kInside;
    repeat(old, { 430, kGround, 370, kHigh - kGround }, out, { 0, kGround, width, kHigh - kGround });
    for (int x = 0; x < left; ++x)
        for (int y = 0; y < kHigh; ++y) copy(old, kOldLeft - 1 - mirrored(left - 1 - x, kOldLeft), y, out, x, y);
    const float house = std::max(1.f, float(width - right) / float(kHouse));
    enlarge(old, { kOldRight, 0, kHouse, kHigh }, out, { right, 0, width - right, kHigh }, house, house, float(kHigh) * (house - 1.f) * .42f);

    constexpr Part kView{ 40, kInside, 540, 370 };
    const float larger = std::max(float(room) / float(kView.width), float(high) / float(kView.height));
    enlarge(old, kView, out, { left + 4, kInside, room, high }, larger, larger, (float(kView.height) * larger - float(high)) * .35f);

    repeat(old, { kOldLeft, 0, kOldRight - kOldLeft, kTop }, out, { left, 0, wide, kTop });
    constexpr Part kHeading{ 106, 18, 423, 49 };
    repeat(old, { 104, kTop, 426, kInside - kTop }, out, { left + kEnd, kTop, wide - 2 * kEnd, kInside - kTop });
    enlarge(old, kHeading, out, { left + kEnd, kHeading.y, wide - 2 * kEnd, kHeading.height }, float(wide - 2 * kEnd) / float(kHeading.width), 1.f);
    repeat(old, { kOldLeft, kTop, kEnd, kInside - kTop }, out, { left, kTop, kEnd, kInside - kTop });
    repeat(old, { kOldRight - kEnd, kTop, kEnd, kInside - kTop }, out, { right - kEnd, kTop, kEnd, kInside - kTop });
    repeat(old, { kOldRight - kGroove, kInside, kGroove, 364 }, out, { right - kGroove, kInside, kGroove, high });
    repeat(old, { kOldLeft, 90, 4, 350 }, out, { left, kInside, 4, high });
    repeat(old, { 40, 456, 160, 12 }, out, { left, kFoot, wide, 12 });
    return out;
}

}  // namespace d2d::client
