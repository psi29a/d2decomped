// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/theme.hpp"

#include "render/canvas.hpp"
#include "render/draw_list.hpp"

#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <numbers>
#include <optional>

namespace d2d::client::touch {
std::array<int, 3> stamina_colour(std::int64_t current, std::int64_t maximum, bool blue) {
    const bool boosted = maximum + 5 < current || blue;
    if (boosted) maximum = current;
    const auto filled = maximum < 1 ? 0 : current * 102 / maximum;
    if (maximum < 1 || filled < 25) return { 255, 0, 0 };
    return boosted ? std::array<int, 3>{ 0, 0, 255 } : std::array<int, 3>{ 244, 192, 76 };
}

void draw_button_face(Sketch& face,
                             float x, float y, float box_width, float box_height,
                             ButtonState state) {
    const float radius = std::min(box_width, box_height) * .5f;
    if (radius <= 1.f) return;
    const float centre_x = x + box_width * .5f, centre_y = y + box_height * .5f;
    const float outer = radius * radius, outer_rim = (radius - 1.f) * (radius - 1.f);
    const float inner = std::max(0.f, radius - 4.f) * std::max(0.f, radius - 4.f);
    for (int py = int(centre_y - radius); py < int(centre_y + radius + 1); ++py)
        for (int px = int(centre_x - radius); px < int(centre_x + radius + 1); ++px) {
            const float dx = float(px) + .5f - centre_x, dy = float(py) + .5f - centre_y;
            const float dist = dx * dx + dy * dy;
            if (dist > outer) continue;
            int red, green, blue;
            if (dist > outer_rim) { red = 28; green = 22; blue = 17; }
            else if (dist > inner) {
                const int light = dy < -dx * .35f ? 24 : -8;
                const int shine = state == ButtonState::Active || state == ButtonState::Pressed ? 24 : 0;
                red = 105 + light + shine; green = 77 + light + shine; blue = 45 + light / 2 + shine / 2;
            } else {
                const unsigned noise = (unsigned(px) * 37u + unsigned(py) * 71u + unsigned(px * py) * 3u) & 7u;
                const int shade = int(noise) + (dy < 0 ? 3 : 0);
                red = 27 + shade; green = 23 + shade; blue = 20 + shade;
                if (state == ButtonState::Pressed) { red += 12; green += 8; blue += 3; }
                if (state == ButtonState::Disabled) { red -= 8; green -= 7; blue -= 6; }
            }
            face.dot(px, py, { std::uint8_t(red), std::uint8_t(green), std::uint8_t(blue), 0xFF });
        }
}

float edge_width(float diameter) { return diameter >= 100.f ? 9.f : std::clamp(std::round(diameter * .1f), 4.f, 7.f); }

namespace {
constexpr int kFine = 4;                                     // each pixel worked out as 4 x 4, and averaged: no stairs

using Shade = std::array<float, 3>;
Shade times(const Shade& colour, float factor) { return { colour[0] * factor, colour[1] * factor, colour[2] * factor }; }

/** What's `reach` or less from (0, 0), in `part`'s colour at each fine place: none where it has none. */
template <class Part>
void draw_fine(Sketch& sketch, float inner, float reach, Part part) {
    const int end = int(std::ceil(reach));
    for (int row = -end; row < end; ++row)
        for (int column = -end; column < end; ++column) {
            const float away = std::hypot(float(column) + .5f, float(row) + .5f);
            if (away > reach + 1.f || away < inner - 1.f) continue;
            Shade sum{};
            int seen = 0;
            for (int fine = 0; fine < kFine * kFine; ++fine) {
                const float x = float(column) + (float(fine % kFine) + .5f) / float(kFine), y = float(row) + (float(fine / kFine) + .5f) / float(kFine);
                const std::optional<Shade> colour = part(x, y, std::hypot(x, y));
                if (!colour) continue;
                ++seen;
                for (std::size_t channel = 0; channel < sum.size(); ++channel) sum[channel] += std::clamp((*colour)[channel], 0.f, 255.f);
            }
            if (seen == 0) continue;
            const auto mean = [&](std::size_t channel) { return std::uint8_t(int(sum[channel] / float(seen)) / 3 * 3); };   // in threes: fewer colours to a stamp
            sketch.cover(column, row, { mean(0), mean(1), mean(2), 0xFF }, float(seen) / float(kFine * kFine));
        }
}

/** How much of a round with soft edges, `radius` wide, is seen `away` from its middle. */
float soft_part(float away, float radius, float soft) { return std::clamp(.5f - (away - radius) / (2.4f * soft), 0.f, 1.f); }

}  // namespace

void draw_stone_rim(Sketch& sketch, float radius, float wide, bool lip, EdgeState state, const Grain& grain) {
    constexpr float kStonePart = .66f, kPi = 3.1415927f;
    const float light = state == EdgeState::Off ? .55f : 1.f;
    const Shade pressed{ 1.75f, 1.5f, 1.05f };
    draw_fine(sketch, radius - wide, radius, [&](float x, float y, float away) -> std::optional<Shade> {
        const float across = (radius - away) / wide, lit = (-x - y) / (away * 1.414f + 1e-6f);   // from the outside in; 1 at the upper left
        if (across < 0.f || across > 1.f) return std::nullopt;
        Shade colour{};
        if (!lip || across < kStonePart) {                   // a rounded kerb
            const float along = lip ? across / kStonePart : across;
            colour = times({ 116.f, 111.f, 103.f }, .6f + .34f * lit * std::cos(along * kPi) + .16f * std::sin(along * kPi) + .5f * grain(int(std::floor(x + radius)), int(std::floor(y + radius))));
            if (along < .15f) colour = times(colour, .45f);
            else if (!lip && along > .84f) colour = times(colour, .28f);
        } else {                                             // sunk bronze: lit at the lower right
            const float along = (across - kStonePart) / (1.f - kStonePart);
            colour = times({ 156.f, 118.f, 64.f }, .62f - .3f * lit);
            if (along > .72f) colour = times(colour, .35f);
        }
        if (state == EdgeState::Pressed) for (std::size_t channel = 0; channel < colour.size(); ++channel) colour[channel] *= pressed[channel];
        return times(colour, light);
    });
}

void draw_button_glow(Sketch& sketch, float radius, const std::array<int, 3>& glow) {
    const int end = int(std::ceil(radius)) + kGlowOut;
    for (int row = -end; row < end; ++row)
        for (int column = -end; column < end; ++column) {
            const float away = std::hypot(float(column) + .5f, float(row) + .5f);
            constexpr float kLevels = 20.f;
            const float part = .85f * soft_part(away, radius + 7.5f, 5.f) * (1.f - soft_part(away, radius - 1.f, 1.f));
            sketch.cover(column, row, { std::uint8_t(glow[0]), std::uint8_t(glow[1]), std::uint8_t(glow[2]), 0xFF }, std::round(part * kLevels) / kLevels);
        }
}

void draw_button_ground(Sketch& sketch, float radius, float wide, const std::array<int, 3>* glow) {
    const int end = int(std::ceil(radius)) + kGlowOut;
    for (int row = -end; row < end; ++row)
        for (int column = -end; column < end; ++column) {
            const float x = float(column) + .5f, y = float(row) + .5f, away = std::hypot(x, y);
            constexpr float kLevels = 20.f;                  // few strengths: fewer colours to a stamp
            const auto lay = [&](const std::array<int, 3>& colour, float part) {
                sketch.cover(column, row, { std::uint8_t(colour[0]), std::uint8_t(colour[1]), std::uint8_t(colour[2]), 0xFF }, std::round(part * kLevels) / kLevels);
            };
            lay({ 0, 0, 0 }, .47f * soft_part(std::hypot(x, y - 2.f), radius + 2.f, 3.f));
            if (glow) lay(*glow, .85f * soft_part(away, radius + 7.5f, 5.f));
            if (away < radius - wide + 1.f) sketch.dot(column, row, { 12, 10, 9, 0xFF });
        }
}

void draw_stamina_ring(Sketch& sketch, float radius, float share, const std::array<int, 3>& colour, bool lit) {
    constexpr float kTop = -90.f, kSweep = 125.f, kLeast = .1f;   // open at the foot; what's left shrinks to the top
    const float wide = radius * 11.f / 92.f, half = share <= 0.f ? 0.f : share >= 1.f ? kSweep : kSweep * (kLeast + (1.f - kLeast) * share);
    const Shade full{ float(colour[0]), float(colour[1]), float(colour[2]) };
    const auto turned = [](float x, float y) {               // degrees from the top, either way
        const float angle = std::atan2(y, x) * 57.29578f;
        return std::abs((angle > 90.f ? angle - 360.f : angle) - kTop);
    };
    if (lit) {
        const int end = int(std::ceil(radius)) + kGlowOut;
        for (int row = -end; row < end; ++row)
            for (int column = -end; column < end; ++column) {
                const float x = float(column) + .5f, y = float(row) + .5f, away = std::hypot(x, y), off = std::abs(away - radius + wide * .5f) - wide * .5f;
                if (off > 10.f || turned(x, y) > kSweep) continue;
                sketch.cover(column, row, { std::uint8_t(colour[0]), std::uint8_t(colour[1]), std::uint8_t(colour[2]), 0xFF }, std::round(.5f * soft_part(off, 0.f, 4.f) * 20.f) / 20.f);
            }
    }
    draw_fine(sketch, radius - wide, radius, [&](float x, float y, float away) -> std::optional<Shade> {
        const float across = (radius - away) / wide, turn = turned(x, y);
        if (across < 0.f || across > 1.f || turn > kSweep + 1.2f) return std::nullopt;
        if (across < .16f || across > .84f || turn > kSweep) return Shade{ 30.f, 20.f, 10.f };
        if (turn > half) return Shade{ 34.f, 28.f, 22.f };
        return times(full, 1.18f - 1.125f * std::abs(across - .38f));
    });
}

void draw_gauge_ring(Sketch& sketch, float inner, float outer, float share) {
    draw_fine(sketch, inner, outer, [&](float x, float y, float away) -> std::optional<Shade> {
        if (away < inner || away > outer) return std::nullopt;
        if (away > outer - 1.2f || away < inner + 1.2f) return Shade{ 20.f, 15.f, 10.f };
        const float turn = std::atan2(x, -y) / (2.f * std::numbers::pi_v<float>);   // from the top, the way a clock goes
        return (turn < 0.f ? turn + 1.f : turn) < share ? Shade{ 214.f, 204.f, 174.f } : Shade{ 52.f, 44.f, 36.f };
    });
}

void tint_notification_face(Sketch& face,
                                   float x, float y, float box_width, float box_height,
                                   const std::array<int, 3>& colour) {
    if (colour == std::array<int, 3>{}) return;
    const float radius = std::min(box_width, box_height) * .5f;
    const float centre_x = x + box_width * .5f, centre_y = y + box_height * .5f;
    for (int py = int(centre_y - radius); py < int(centre_y + radius + 1); ++py)
        for (int px = int(centre_x - radius); px < int(centre_x + radius + 1); ++px) {
            const float dx = float(px) + .5f - centre_x, dy = float(py) + .5f - centre_y;
            if (dx * dx + dy * dy > radius * radius) continue;
            const auto stone = face.at(px, py);
            const int shade = std::max({ int(stone.r), int(stone.g), int(stone.b) });
            const auto part = [&](std::size_t channel) { return std::uint8_t(colour[channel] * shade / 255); };
            face.dot(px, py, { part(0), part(1), part(2), 0xFF });
        }
}

void mark_button_art(Sketch& mark, float x, float y, float box_width, float box_height) {
    const float radius = std::min(box_width, box_height) * .5f - 4.f;
    if (radius <= 0.f) return;
    const float centre_x = x + box_width * .5f, centre_y = y + box_height * .5f;
    for (int py = int(centre_y - radius); py < int(centre_y + radius + 1); ++py)
        for (int px = int(centre_x - radius); px < int(centre_x + radius + 1); ++px) {
            const float dx = float(px) + .5f - centre_x, dy = float(py) + .5f - centre_y;
            if (dx * dx + dy * dy <= radius * radius) mark.dot(px, py, {});
        }
}

Share button_art_share(ButtonState state) {
    return { std::uint8_t(state == ButtonState::Disabled ? 110 : state == ButtonState::Pressed ? 190 : 255), 0, 255 };
}
} // namespace d2d::client::touch
