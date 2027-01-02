// SPDX-License-Identifier: GPL-3.0-or-later
// The touch controls' round buttons: their edge, what's under it, and the move stick. Worked out finer than the game's
// pixels, so that no edge is a staircase (input/touch/theme.cpp), and kept wherever they're laid.
#include "input/touch/layout.hpp"
#include "input/touch/sign.hpp"
#include "input/touch/theme.hpp"
#include "session/touch_paint.hpp"
#include "session/touch_pixels.hpp"

#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "scene.hpp"

#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

enum class RoundArt : std::uint64_t { ground, glow, rim, stone, stamina, runner, gauge };
constexpr int kSteps = 16;                                   // of how much a fading control is seen

float grey_of(const d2d::palette::Rgba& colour) { return .299f * float(colour.r) + .587f * float(colour.g) + .114f * float(colour.b); }

/** The button's plain stone, as shares of its mean. */
touch::Grain grain_of(const Scene& scene, const d2d::palette::Palette& palette) {
    constexpr int kLeft = 28, kTop = 12, kWide = 112, kHigh = 36;
    const auto& sprite = scene.tall_button;
    if (sprite.frames_per_direction() == 0 || int(sprite.frame(0, 0).width) < kLeft + kWide || int(sprite.frame(0, 0).height) < kTop + kHigh) return [](int, int) { return 0.f; };
    const auto& frame = sprite.frame(0, 0);
    std::vector<float> light;
    float mean = 0.f;
    for (int y = 0; y < kHigh; ++y)
        for (int x = 0; x < kWide; ++x) {
            light.push_back(grey_of(palette[frame.pixels[std::size_t(y + kTop) * frame.width + std::size_t(x + kLeft)]]));
            mean += light.back() / float(kWide * kHigh);
        }
    for (float& value : light) value = (value - mean) / std::max(mean, 1.f);
    return [grains = std::move(light)](int x, int y) { return grains[std::size_t(std::max(y, 0) % kHigh * kWide + std::max(x, 0) % kWide)]; };
}

touch::EdgeState state_of(const TouchColour& colour) {
    return colour == touch_colours::kEdgeGold ? touch::EdgeState::Plain : colour == touch_colours::kEdgeOff || colour == touch_colours::kGrey ? touch::EdgeState::Off : touch::EdgeState::Pressed;
}
TouchColour glow_of(const TouchColour& colour) {
    return colour == touch_colours::kFirst ? TouchColour{ 150, 215, 255 } : colour == touch_colours::kSecond ? TouchColour{ 255, 190, 80 } : colour;
}
std::uint64_t number_of(const TouchColour& colour) { return std::uint64_t(colour[0]) << 16 | std::uint64_t(colour[1]) << 8 | std::uint64_t(colour[2]); }
std::uint64_t number_of(float length) { return std::uint64_t(std::lround(length * 8.f)); }

/** `whole`, `step` of kSteps seen: a cover has its strength in its colours. */
Stamp thinner(const Stamp& whole, int step) {
    Stamp out{ .left = whole.left, .top = whole.top, .width = whole.width, .layers = {} };
    for (const auto& layer : whole.layers) {
        std::array<d2d::palette::Rgba, 256> colours{};
        std::ranges::copy_n(layer.colours.entries().begin(), std::ptrdiff_t(std::min(colours.size(), layer.colours.entries().size())), colours.begin());
        for (auto& colour : colours) colour.a = std::uint8_t(int(colour.a) * step / kSteps);
        auto& thin = out.layers.emplace_back();
        thin.pixels = layer.pixels;
        thin.colours = d2d::palette::Palette(colours);
    }
    return out;
}

}  // namespace

template <class DrawArt>
void TouchPainter::lay_round(const std::array<std::uint64_t, 4>& kind, float x, float y, float reach, DrawArt draw) const {
    static StampBook book(600);
    const int step = std::clamp(int(std::lround(level * dim * float(kSteps))), 0, kSteps);
    if (step == 0) return;
    StampBook::Key key{ kind[0], kind[1], kind[2], kind[3], std::uint64_t(kSteps), ramp_number() ^ palette_number_ };
    const auto whole = book.of(key, [&] {
        const int end = int(std::ceil(reach)) + 1;
        Sketch sketch(-end, -end, 2 * end, 2 * end), shown(-end, -end, 2 * end, 2 * end);
        draw(sketch);
        for (int row = -end; row < end; ++row)
            for (int column = -end; column < end; ++column)
                if (const auto drawn = sketch.at(column, row); drawn.a != 0) shown.cover(column, row, unramped(drawn), float(drawn.a) / 255.f);
        return shown.stamp();
    });
    key[4] = std::uint64_t(step);
    canvas_->stamp(step == kSteps ? whole : book.of(key, [&] { return thinner(*whole, step); }), int(std::lround(x)), int(std::lround(y)), kCover);
}

touch::Box TouchPainter::inside_edge(const touch::Box& box) {   // a pixel under the edge, whose inside is soft
    return touch::round_box(std::round(box.centre_x()), std::round(box.centre_y()), std::floor(box.width * .5f - touch::edge_width(box.width) + 1.f));
}

void TouchPainter::button_ground(const touch::Box& box, const TouchColour& state) const {
    const float radius = box.width * .5f, wide = touch::edge_width(box.width);
    const bool lit = state_of(state) == touch::EdgeState::Pressed;
    const auto glow = glow_of(state);
    lay_round({ std::uint64_t(RoundArt::ground), number_of(radius), lit ? number_of(glow) + 1 : 0, 0 }, box.centre_x(), box.centre_y(), radius + float(touch::kGlowOut),
              [&](Sketch& sketch) { touch::draw_button_ground(sketch, radius, wide, lit ? &glow : nullptr); });
}

void TouchPainter::button_glow(const touch::Box& box, const TouchColour& state, float seen) const {
    auto fading = *this;
    fading.level *= seen;
    const auto glow = glow_of(state);
    fading.lay_round({ std::uint64_t(RoundArt::glow), number_of(box.width * .5f), number_of(glow), 0 }, box.centre_x(), box.centre_y(), box.width * .5f + float(touch::kGlowOut),
                     [&](Sketch& sketch) { touch::draw_button_glow(sketch, box.width * .5f, glow); });
}

void TouchPainter::button_rim(const touch::Box& box, const TouchColour& state) const {
    const float radius = box.width * .5f;
    const auto how = state_of(state);
    lay_round({ std::uint64_t(RoundArt::rim), number_of(radius), std::uint64_t(how), 0 }, box.centre_x(), box.centre_y(), radius,
              [&](Sketch& sketch) { touch::draw_stone_rim(sketch, radius, touch::edge_width(box.width), true, how, grain_of(*scene_, *palette_)); });
}

void TouchPainter::stone_ring(float centre_x, float centre_y, float radius) const {
    constexpr float kWide = 3.f;
    lay_round({ std::uint64_t(RoundArt::stone), number_of(radius), 0, 0 }, centre_x, centre_y, radius,
              [&](Sketch& sketch) { touch::draw_stone_rim(sketch, radius, kWide, false, touch::EdgeState::Plain, grain_of(*scene_, *palette_)); });
}

void TouchPainter::badge(const touch::Box& globe, std::string_view text, const TouchColour& colour, bool above) const {
    const float reach = globe.width * .5f * .72f, x = std::round(globe.centre_x() + reach), y = std::round(globe.centre_y() + (above ? -reach : reach));
    disc(x, y, 11.f, { 12, 9, 7 });
    stone_ring(x, y, 13.f);
    const auto& font = scene_->font;
    words_centred(font, x + 1.f, y - float(font.line_height()) * .5f, text, colour);
}

void TouchPainter::points(float centre_x, float centre_y, float radius, std::int64_t count) const {
    // Not the small letters: their 6 is a 0 with a stroke through it.
    const auto& font = scene_->font;
    const std::string text = count > 99 ? "99" : count > 0 ? std::to_string(count) : "!";
    disc(centre_x, centre_y, std::max(radius, std::round(float(font.measure(text)) * .5f) + 3.f), { 160, 24, 18 });
    words_centred(font, centre_x + 1.f, centre_y - float(font.line_height()) * .5f, text, { 255, 240, 220 });
}

void TouchPainter::stamina_ring(float centre_x, float centre_y, float radius, float share, const TouchColour& colour, Sprint sprint) const {
    constexpr float kShares = 40.f;
    const bool lit = sprint == Sprint::Runs || sprint == Sprint::RunsLow;
    const float shown = share <= 0.f ? 0.f : std::clamp(std::ceil(share * kShares) / kShares, 0.f, 1.f);
    auto faint = *this;
    if (sprint == Sprint::Walks) faint.level *= .55f;
    faint.lay_round({ std::uint64_t(RoundArt::stamina), number_of(radius), number_of(shown * kShares), number_of(colour) * 2 + std::uint64_t(lit) }, centre_x, centre_y, radius + float(touch::kGlowOut),
                    [&](Sketch& sketch) { touch::draw_stamina_ring(sketch, radius, shown, colour, lit); });
}

void TouchPainter::gauge_ring(const touch::Box& box, float share) const {
    constexpr float kShares = 100.f;
    // On the button's own edge, and whole on the screen.
    const float inner = box.width * .5f - 4.f, outer = std::min({ inner + 8.f, touch::viewport_width - box.centre_x(), box.centre_y() });
    const float steps = std::floor(std::clamp(share, 0.f, 1.f) * kShares);
    lay_round({ std::uint64_t(RoundArt::gauge), number_of(inner), number_of(steps), number_of(outer) }, box.centre_x(), box.centre_y(), outer,
              [&](Sketch& sketch) { touch::draw_gauge_ring(sketch, inner, outer, steps / kShares); });
}

void TouchPainter::runner(float centre_x, float centre_y, float radius, Sprint sprint) const {
    const bool lit = sprint == Sprint::Runs || sprint == Sprint::RunsLow, low = sprint == Sprint::RunsLow;
    const auto box = touch::round_box(std::round(centre_x), std::round(centre_y), std::floor(radius));
    round_button(box, low ? TouchColour{ 214, 40, 26 } : lit ? touch_colours::kSecond : touch_colours::kEdgeGold, [&](const touch::Box& inside) {
        disc(inside.centre_x(), inside.centre_y(), std::floor(inside.width * .5f), low ? TouchColour{ 84, 20, 14 } : lit ? TouchColour{ 74, 50, 20 } : TouchColour{ 40, 30, 20 });
        const auto& sprite = scene_->run_button;
        constexpr std::uint32_t kRuns = 2;                   // the game's own button while it's on
        if (sprite.frames_per_direction() <= kRuns) return;
        const auto& frame = sprite.frame(0, kRuns);
        const float scale = radius * 2.f / 20.f, reach = float(std::max(frame.width, frame.height)) * scale * .5f;
        const TouchColour figure = low ? TouchColour{ 255, 170, 150 } : lit ? TouchColour{ 255, 226, 150 } : TouchColour{ 120, 110, 96 };
        lay_round({ std::uint64_t(RoundArt::runner), number_of(radius), number_of(figure), 0 }, centre_x, centre_y, reach, [&](Sketch& sketch) {
            const int end = int(std::ceil(reach));
            const auto light = [&](int x, int y) {           // the figure alone: the button's bright pixels, without its edge
                if (x < 1 || y < 1 || x >= int(frame.width) - 1 || y >= int(frame.height) - 1) return 0.f;
                return std::clamp((grey_of((*palette_)[frame.pixels[std::size_t(y) * frame.width + std::size_t(x)]]) - 95.f) * 2.2f / 255.f, 0.f, 1.f);
            };
            for (int row = -end; row < end; ++row)
                for (int column = -end; column < end; ++column) {
                    const float x = (float(column) + .5f) / scale + float(frame.width) * .5f - .5f, y = (float(row) + .5f) / scale + float(frame.height) * .5f - .5f;
                    const int left = int(std::floor(x)), top = int(std::floor(y));
                    const float part_x = x - float(left), part_y = y - float(top);
                    const float seen = (light(left, top) * (1.f - part_x) + light(left + 1, top) * part_x) * (1.f - part_y) + (light(left, top + 1) * (1.f - part_x) + light(left + 1, top + 1) * part_x) * part_y;
                    sketch.cover(column, row, { std::uint8_t(figure[0]), std::uint8_t(figure[1]), std::uint8_t(figure[2]), 0xFF }, seen);
                }
        });
    });
}

void TouchPainter::stick_knob(float centre_x, float centre_y, float radius) const {
    round_button(touch::round_box(centre_x, centre_y, radius), touch_colours::kEdgeGold, [&](const touch::Box& inside) {
        disc(inside.centre_x(), inside.centre_y(), std::floor(inside.width * .5f), { 44, 38, 32 });
        figure(touch::round_box(centre_x, centre_y, std::floor(radius * .68f)), touch::Sign::Layout, 4);
    });
}

}  // namespace d2d::client
