// SPDX-License-Identifier: GPL-3.0-or-later
#include "render/item_glow.hpp"

#include "items/loot_rank.hpp"
#include "render/draw_list.hpp"

#include <item_text.hpp>
#include <light_colour.hpp>
#include <palette.hpp>
#include <picture.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <climits>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <numbers>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

namespace {

// A picture of brightness alone, 0..255: the palette gives it its colour.
struct Shape {
    int width, height;
    std::vector<std::uint8_t> pixels;
    d2d::picture::Id picture;
};

template <class Brightness> Shape shape_of(int width, int height, Brightness&& brightness) {
    Shape shape{ width, height, std::vector<std::uint8_t>(std::size_t(width) * std::size_t(height)), {} };
    for (int row = 0; row < height; ++row)
        for (int column = 0; column < width; ++column)
            shape.pixels[std::size_t(row) * std::size_t(width) + std::size_t(column)] =
                std::uint8_t(255 * std::clamp(brightness((float(column) + .5f) / float(width), (float(row) + .5f) / float(height)), 0.f, 1.f));
    return shape;
}

const Shape& pool() {                                    // flat on the ground: twice as wide as tall
    static const Shape shape = shape_of(144, 72, [](float across, float down) {
        const float inward = std::max(0.f, 1 - std::hypot(across * 2 - 1, down * 2 - 1));
        return .6f * inward * inward + .6f * std::pow(inward, 5.f);
    });
    return shape;
}

const Shape& column() {                                  // a thin bright core in a softer sheath, gone at the top
    static const Shape shape = shape_of(30, kBeamHeight, [](float across, float down) {
        const float inward = 1 - std::abs(across * 2 - 1), foot = std::min(1.f, (1 - down) * 30);
        return down * foot * (.4f * inward * inward + .6f * std::pow(inward, 6.f));
    });
    return shape;
}

// Comes up in 0.4 s, then breathes every 2.4 s, in steps: a palette each.
int level_at(int strength, std::uint32_t since_ms) {
    constexpr int kStep = 8;
    constexpr std::uint32_t kRise = 400, kBreath = 2400;
    const float risen = std::min(1.f, float(since_ms) / float(kRise));
    const float breath = .85f + .15f * std::cos(float(since_ms % kBreath) * 2 * std::numbers::pi_v<float> / float(kBreath));
    return int(float(strength) * risen * breath) / kStep * kStep;
}

// Added to what's under it.
void list_light(DrawList& list, const Shape& shape, d2d::rules::LightColour colour, int level, int left, int top, int bottom) {
    if (level <= 0) return;
    std::array<d2d::palette::Rgba, 256> colours{};
    const auto share = [&](std::uint8_t channel, std::size_t index) { return std::uint8_t(int(channel) * int(index) * level / (255 * 255)); };
    for (std::size_t index = 0; index < colours.size(); ++index) colours[index] = { share(colour.red, index), share(colour.green, index), share(colour.blue, index), 0xFF };
    list.draws.push_back({ .pixels = shape.pixels.data(), .picture = shape.picture.number, .width = shape.width, .height = shape.height, .left = left, .top = top, .bottom = bottom,
                           .palettes = &list.palettes.emplace_back(colours), .mix = Mix::share, .share = { .keep = 1, .colour = 1, .parts = 1 } });
}

}  // namespace

std::optional<ItemGlow> item_glow(const d2d::rules::Tables& tables, std::string_view code, const std::array<std::uint8_t, 3>& rgb) {
    if (!g_item_glow) return std::nullopt;
    constexpr int kHighRune = 55;                        // Misc.txt level: Vex and up
    // The labels' colours, but as light: a unique's own is a dull tan.
    constexpr d2d::rules::LightColour kBlue{ 80, 110, 255 }, kGreen{ 40, 255, 50 }, kYellow{ 255, 225, 60 }, kGold{ 255, 150, 40 }, kOrange{ 255, 120, 20 }, kRed{ 255, 50, 40 };
    const auto best = [](d2d::rules::LightColour colour) { return ItemGlow{ colour, 230, 11, 120, true }; };
    const auto good = [](d2d::rules::LightColour colour) { return ItemGlow{ colour, 150, 9, 80, false }; };
    const auto row = tables.item_base.find(std::string(code));
    if (const auto look = tables.item_info.find(std::string(code)); look != tables.item_info.end() && look->second.type == "rune")
        return row != tables.item_base.end() && row->second.level >= kHighRune ? best(kOrange) : good(kOrange);
    // A quest item from an easier difficulty.
    if (rgb == d2d::game::text_rgb(d2d::game::kTextRed) && row != tables.item_base.end() && row->second.quest != 0) return best(kRed);
    switch (shown_quality(rgb)) {
        case 7: return best(kGold);
        case 5: return best(kGreen);
        case 6: return good(kYellow);
        case 8: return good(kOrange);
        case 4: return ItemGlow{ kBlue, 90, 6, 45, false };
        default: return std::nullopt;
    }
}

void list_glow(DrawList& list, const ItemGlow& glow, int ground_x, int ground_y, std::uint32_t since_ms) {
    const auto& shape = pool();
    list_light(list, shape, glow.colour, level_at(glow.strength, since_ms), ground_x - shape.width / 2, ground_y - shape.height / 2, INT_MAX);
}

void list_beam(DrawList& list, const ItemGlow& glow, int ground_x, int ground_y, int bottom, std::uint32_t since_ms) {
    if (!glow.beam) return;
    const auto& shape = column();
    list_light(list, shape, glow.colour, level_at(255, since_ms), ground_x - shape.width / 2, ground_y - shape.height, bottom);
}

}  // namespace d2d::client
