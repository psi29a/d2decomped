// SPDX-License-Identifier: GPL-3.0-or-later
#include "session/touch_paint.hpp"
#include "session/touch_pixels.hpp"

#include "input/touch/layout.hpp"
#include "input/touch/orb.hpp"
#include "input/touch/sign.hpp"
#include "input/touch/theme.hpp"
#include "panels/pad_prompt.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"

#include <d2s_items.hpp>
#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>
#include <skills.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <ranges>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

// The touch controls' drawn art, by what it is, where, and in what colour: made once.
enum class ArtKind { disc, inner_disc, ring, marks, square_marks, sign = 60, pointer = 100 };   // sign + its Sign; pointer + where it points, of kWays
constexpr int kWays = 72;
using ArtKey = std::tuple<ArtKind, float, float, float, float, TouchColour, bool>;
std::map<ArtKey, Stamp> kept_art;
constexpr std::size_t kMostArt = 512;

d2d::palette::Rgba rgba(const TouchColour& colour) { return { std::uint8_t(colour[0]), std::uint8_t(colour[1]), std::uint8_t(colour[2]), 0xFF }; }

/** Which of the kWays an angle is. */
int way_of(float angle) { return (int(std::lround(angle / 6.2831853f * float(kWays))) + 2 * kWays) % kWays; }

struct Point { float x = 0.f, y = 0.f; };
/** Every pixel within half of `thick` of the line. */
void brush(Sketch& sketch, Point from, Point end, float thick, d2d::palette::Rgba colour) {
    const float reach = thick * .5f, across = end.x - from.x, down = end.y - from.y, length = std::max(across * across + down * down, .001f);
    for (int row = int(std::floor(std::min(from.y, end.y) - reach)); row <= int(std::ceil(std::max(from.y, end.y) + reach)); ++row)
        for (int column = int(std::floor(std::min(from.x, end.x) - reach)); column <= int(std::ceil(std::max(from.x, end.x) + reach)); ++column) {
            const float share = std::clamp(((float(column) - from.x) * across + (float(row) - from.y) * down) / length, 0.f, 1.f);
            if (std::hypot(float(column) - from.x - across * share, float(row) - from.y - down * share) <= reach) sketch.dot(column, row, colour);
        }
}

template <class DrawArt>
const Stamp& kept(ArtKind kind, const touch::Box& box, const TouchColour& colour, bool flag, DrawArt draw) {
    const ArtKey key{ kind, box.x, box.y, box.width, box.height, colour, flag };
    if (const auto found = kept_art.find(key); found != kept_art.end()) return found->second;
    Sketch sketch(int(std::floor(box.x)) - 3, int(std::floor(box.y)) - 3, int(std::ceil(box.width)) + 7, int(std::ceil(box.height)) + 7);
    draw(sketch);
    for (int row = int(std::floor(box.y)) - 3; row < int(std::floor(box.y)) + int(std::ceil(box.height)) + 4; ++row)
        for (int column = int(std::floor(box.x)) - 3; column < int(std::floor(box.x)) + int(std::ceil(box.width)) + 4; ++column)
            if (const auto drawn = sketch.at(column, row); drawn.a != 0) sketch.dot(column, row, unramped(drawn));
    return kept_art.emplace(key, sketch.stamp()).first->second;
}

// `share` as if only `seen` of 250 of it were laid on.
Share faded(Share share, float seen) {
    if (seen >= 1.f) return share;
    const float part = std::max(seen, 0.f), parts = float(share.parts);
    return { std::uint8_t(std::lround(((1.f - part) + part * float(share.keep) / parts) * 250.f)), std::uint8_t(std::lround(part * float(share.colour) / parts * 250.f)), 250 };
}

// The life globe's red as a rejuvenation potion's purple.
d2d::palette::Palette purple_of(const d2d::palette::Palette& base) {
    std::array<d2d::palette::Rgba, 256> colours{};
    std::ranges::copy_n(base.entries().begin(), std::ptrdiff_t(std::min(colours.size(), base.entries().size())), colours.begin());
    for (auto& colour : colours) {
        const int grey = std::min({ int(colour.r), int(colour.g), int(colour.b) }), red = int(colour.r) - grey;
        colour.r = std::uint8_t(grey + red * 9 / 10);
        colour.b = std::uint8_t(std::min(255, int(colour.b) + red * 13 / 20));
    }
    return d2d::palette::Palette(colours);
}

// The large letters are the menus' brown ones, too dark to take a colour: the same shades from the menus' palette, as grey up to white.
const d2d::palette::Palette& large_ink(const Scene& scene, const d2d::font::Font& font) {
    static std::map<const d2d::font::Font*, d2d::palette::Palette> inks;
    auto [ink, fresh] = inks.try_emplace(&font);
    if (!fresh) return ink->second;
    std::array<int, 256> seen{};
    int drawn = 0;
    for (const auto& frame : font.sheet().frames())
        for (const auto pixel : frame.pixels) if (pixel != 0) { ++seen[pixel]; ++drawn; }
    std::array<int, 256> light{};
    std::array<std::size_t, 256> darker{};
    for (std::size_t at = 0; at < light.size(); ++at) {
        const auto colour = scene.pal[std::uint8_t(at)];
        light[at] = std::max({ int(colour.r), int(colour.g), int(colour.b) });
        darker[at] = at;
    }
    std::ranges::stable_sort(darker, {}, [&](std::size_t pixel) { return light[pixel]; });
    int white = 1, below = 0;
    for (const std::size_t pixel : darker) {                    // the lightest tenth of a letter is white
        if (below * 10 >= drawn * 9) break;
        below += seen[pixel];
        white = std::max(light[pixel], 1);
    }
    std::array<d2d::palette::Rgba, 256> greys{};
    for (std::size_t at = 1; at < greys.size(); ++at) {
        const auto grey = std::uint8_t(std::min(255, light[at] * 255 / white));
        greys[at] = { grey, grey, grey, 0xFF };
    }
    ink->second = d2d::palette::Palette(greys);
    return ink->second;
}

constexpr int kGlobeRim = 3;                                 // of the art's 80: the panel's corners round the globe
touch::OrbFrame orb_frame(const d2d::dc6::Frame& frame) { return { frame.pixels, int(frame.width), int(frame.height) }; }

}  // namespace

std::string with_commas(std::int64_t number) {
    auto text = std::to_string(number);
    for (int at = int(text.size()) - 3; at > 0; at -= 3) text.insert(std::size_t(at), ",");
    return text;
}

TouchPainter::TouchPainter(const Canvas& canvas, const Scene& scene, const d2d::palette::Palette* palette)
    : canvas_(&canvas), scene_(&scene), palette_(palette ? palette : scene.act_pal.entries().empty() ? &scene.pal : &scene.act_pal) {
    const bool ramped = read_ramp();
    if (ramped || kept_art.size() > kMostArt) kept_art.clear();             // the last frame's list is painted by now
    begin_art(ramped);
}

Share TouchPainter::seen_at(float seen) const { return faded(kOver, seen * level * dim); }

void TouchPainter::disc(float centre_x, float centre_y, float radius, const TouchColour& colour, float seen) const {
    canvas_->stamp(kept(ArtKind::disc, touch::round_box(centre_x, centre_y, radius), colour, false, [&](Sketch& sketch) {
        for (int row = int(centre_y - radius); row <= int(centre_y + radius); ++row)
            for (int column = int(centre_x - radius); column <= int(centre_x + radius); ++column)
                if (std::hypot(float(column) - centre_x, float(row) - centre_y) <= radius) sketch.dot(column, row, rgba(colour));
    }), seen_at(seen));
}

void TouchPainter::ring(float centre_x, float centre_y, float radius, const TouchColour& colour, float seen) const {
    canvas_->stamp(kept(ArtKind::ring, touch::round_box(centre_x, centre_y, radius), colour, false, [&](Sketch& sketch) {
        for (int row = int(centre_y - radius - 1); row <= int(centre_y + radius + 1); ++row)
            for (int column = int(centre_x - radius - 1); column <= int(centre_x + radius + 1); ++column)
                if (std::abs(std::hypot(float(column) - centre_x, float(row) - centre_y) - radius) < 1.5f) sketch.dot(column, row, rgba(colour));
    }), seen_at(seen));
}

void TouchPainter::press(const touch::Box& box) const {
    canvas_->stamp(kept(ArtKind::inner_disc, box, {}, false, [&](Sketch& sketch) { touch::mark_button_art(sketch, box.x, box.y, box.width, box.height); }),
                   faded(touch::button_art_share(touch::ButtonState::Pressed), level * dim));
}

namespace {
constexpr float kMarksOut = 8.f, kMarkHalf = 2.4f, kDarkHalf = 4.f;   // the hold's marks: how far out, and how wide they and their dark ground are
/** One pixel of them, `place` marks on from the top and `aside` off their middle line. */
void hold_mark(Sketch& sketch, int column, int row, float place, float aside, int filled) {
    const float part = place - std::floor(place);
    if (aside > kDarkHalf || part < .1f || part > .9f) return;
    const bool dark = aside > kMarkHalf || part < .2f || part > .8f;
    sketch.dot(column, row, dark ? d2d::palette::Rgba{ 14, 10, 6, 0xFF } : int(place) < filled ? d2d::palette::Rgba{ 255, 215, 122, 0xFF } : d2d::palette::Rgba{ 140, 122, 82, 0xFF });
}
}  // namespace

void TouchPainter::hold_ring(const touch::Box& box, float share) const {
    constexpr int kMarks = 24;
    const int filled = int(std::lround(share * float(kMarks)));
    const float centre_x = box.centre_x(), centre_y = box.centre_y(), middle = box.width * .5f + kMarksOut, reach = middle + kDarkHalf;
    canvas_->stamp(kept(ArtKind::marks, touch::round_box(centre_x, centre_y, reach), { filled, 0, 0 }, false, [&](Sketch& sketch) {
        for (int row = int(centre_y - reach); row <= int(centre_y + reach); ++row)
            for (int column = int(centre_x - reach); column <= int(centre_x + reach); ++column) {
                const float across = float(column) + .5f - centre_x, down = float(row) + .5f - centre_y;
                const float turn = std::atan2(across, -down) / 6.2831853f;
                hold_mark(sketch, column, row, (turn < 0.f ? turn + 1.f : turn) * float(kMarks), std::abs(std::hypot(across, down) - middle), filled);
            }
    }), seen_at(1.f));
}

void TouchPainter::hold_frame(const touch::Box& box, float share) const {
    const float around = 2.f * (box.width + box.height);
    const int marks = std::clamp(int(std::lround(around / 28.f)) * 2, 12, 24), filled = int(std::lround(share * float(marks)));
    const touch::Box whole{ box.x - kDarkHalf, box.y - kDarkHalf, box.width + 2.f * kDarkHalf, box.height + 2.f * kDarkHalf };
    canvas_->stamp(kept(ArtKind::square_marks, whole, { filled, 0, 0 }, false, [&](Sketch& sketch) {
        for (int row = int(whole.y); row < int(whole.y + whole.height); ++row)
            for (int column = int(whole.x); column < int(whole.x + whole.width); ++column) {
                const float x = float(column) + .5f - box.x, y = float(row) + .5f - box.y;
                const std::array<float, 4> off{ std::abs(y), std::abs(x - box.width), std::abs(y - box.height), std::abs(x) };   // top, right, foot, left
                const auto side = std::ranges::min_element(off) - off.begin();
                const float along = side == 0 ? x - box.width * .5f : side == 1 ? box.width * .5f + y : side == 2 ? box.width * 1.5f + box.height - x : box.width * 1.5f + 2.f * box.height - y;
                hold_mark(sketch, column, row, std::fmod(along + around, around) / around * float(marks), off[std::size_t(side)], filled);
            }
    }), seen_at(1.f));
}

void TouchPainter::ground_disc(const touch::Box& box) const {
    const float x = std::round(box.centre_x()), y = std::round(box.centre_y());
    for (int step = 0; step < 4; ++step) disc(x, y, std::floor(box.width * (.5f - .1f * float(step))), { 46 + 14 * step, 42 + 14 * step, 38 + 13 * step });
}

void TouchPainter::pointer(float centre_x, float centre_y, float radius, float toward_x, float toward_y, const TouchColour& colour) const {
    const int way = way_of(std::atan2(toward_y, toward_x));
    canvas_->stamp(kept(ArtKind(int(ArtKind::pointer) + way), touch::round_box(centre_x, centre_y, radius * 1.7f), colour, false, [&](Sketch& sketch) {
        const float turn = float(way) * 6.2831853f / float(kWays), along_x = std::cos(turn), along_y = std::sin(turn);
        const auto fill_tip = [&](float base, float half, float tip, const TouchColour& with) {
            for (float along = base; along <= tip; along += .5f) {
                const float aside = half * (tip - along) / (tip - base);
                const float x = centre_x + along_x * along, y = centre_y + along_y * along;
                brush(sketch, { x - along_y * aside, y + along_x * aside }, { x + along_y * aside, y - along_x * aside }, 1.5f, rgba(with));
            }
        };
        const float unit = radius / 16.f;
        fill_tip(radius, 8.f * unit, radius + 9.f * unit, { 22, 15, 8 });
        fill_tip(radius + 1.5f * unit, 5.f * unit, radius + 7.f * unit, colour);
    }), seen_at(1.f));
}

namespace {
const d2d::dc6::Frame* skill_frame(const Scene& scene, int skill_id) {
    const auto* info = scene.skills.get(skill_id);
    if (!info || info->icon < 0) return nullptr;
    const auto column = std::ranges::find(d2d::rules::kClassCode, info->cls) - std::ranges::begin(d2d::rules::kClassCode);
    const auto& art = column < std::ranges::ssize(d2d::rules::kClassCode) ? scene.skill_icons[std::size_t(column)] : scene.generic_skill_icons;
    return std::uint32_t(info->icon) < art.frames_per_direction() ? &art.frame(0, std::uint32_t(info->icon)) : nullptr;
}
}  // namespace

bool TouchPainter::has_skill_icon(int skill_id) const { return skill_frame(*scene_, skill_id) != nullptr; }

void TouchPainter::skill(const touch::Box& box, int skill_id, Finish finish) const {
    const auto* frame = skill_frame(*scene_, skill_id);
    if (frame && box.width > 2.f) art(box, *frame, { .round = true, .finish = finish });
}

void TouchPainter::skill_square(const touch::Box& box, int skill_id) const {
    if (const auto* frame = skill_frame(*scene_, skill_id)) art(box, *frame, { .finish = Finish::Silver });
}

void TouchPainter::action(const touch::Box& box, int action, int lit) const {
    static_cast<void>(draw_action_icon(*canvas_, *scene_, action, int(std::lround(box.x)), int(std::lround(box.y)), int(std::lround(box.width)), lit, false, { .thumb = true, .round = true, .share = seen_at(1.f) }));   // without the art, the bare ring
}
void TouchPainter::action(const touch::Box& box, touch::Sign sign, int lit) const {
    action(box, skillpad::kBare, lit);
    figure(box, sign, lit);
}
/** The sign as large as the round holds, a little up from the word at its foot. */
void TouchPainter::action_filled(const touch::Box& box, touch::Sign sign) const {
    const float side = std::round(box.width * 1.3f);
    action(box, skillpad::kBare);
    figure({ std::round(box.centre_x() - side * .5f), std::round(box.centre_y() - side * .54f), side, side }, sign, 4);
}
/** In worked silver as the game's skill pictures are: bands of light across it, its upper left edge lit, a black shadow under it. */
void TouchPainter::figure(const touch::Box& box, touch::Sign sign, int lit) const {
    canvas_->stamp(kept(ArtKind(int(ArtKind::sign) + int(sign)), box, { lit, 0, 0 }, false, [&](Sketch& sketch) {
        const auto shape = touch::sign_shape(sign);
        const int width = int(box.width), height = int(box.height), left = int(box.x), top = int(box.y);
        std::vector<bool> filled(std::size_t(width) * std::size_t(height));
        for (int row = 0; row < height; ++row)
            for (int column = 0; column < width; ++column) {
                int inside = 0;
                for (int part = 0; part < 9; ++part)
                    if (touch::in_sign(shape, (float(column) + (float(part % 3) + .5f) / 3.f) / box.width, (float(row) + (float(part / 3) + .5f) / 3.f) / box.height)) ++inside;
                filled[std::size_t(row * width + column)] = inside >= 5;
            }
        const auto is_filled = [&](int column, int row) { return column >= 0 && row >= 0 && column < width && row < height && filled[std::size_t(row * width + column)]; };
        for (int row = 0; row < height + 2; ++row)
            for (int column = 0; column < width + 2; ++column) {
                if (!is_filled(column, row)) {
                    if (is_filled(column - 1, row - 1) || is_filled(column - 2, row - 2)) sketch.dot(left + column, top + row, { 4, 3, 3, 0xFF });
                    continue;
                }
                const float across = float(column) / box.width, down = float(row) / box.height;
                float light = 186.f + 30.f * std::cos((across * .8f + down) * 9.4f) - 26.f * (down - .5f);
                if (!is_filled(column - 1, row) || !is_filled(column, row - 1)) light += 44.f;
                else if (!is_filled(column + 1, row) || !is_filled(column, row + 1)) light -= 78.f;
                const float shown = std::clamp(light, 40.f, 246.f) * float(lit) / 4.f;
                sketch.dot(left + column, top + row, { std::uint8_t(shown), std::uint8_t(shown * .985f), std::uint8_t(shown * .96f), 0xFF });
            }
    }), seen_at(1.f));
}
void TouchPainter::square_part(const touch::Box& box, int id, float left, float right) const {
    const float from = std::clamp(left - box.x, 0.f, box.width), until = std::clamp(right - box.x, 0.f, box.width);
    if (until - from < 1.f) return;
    if (const auto* frame = skill_frame(*scene_, id)) {
        const float wide = float(frame->width) / box.width;
        art({ box.x + from, box.y, until - from, box.height }, *frame, { .from = { from * wide, 0.f, (until - from) * wide, float(frame->height) }, .finish = Finish::Silver });
    } else static_cast<void>(draw_action_icon(*canvas_, *scene_, id, int(std::lround(box.x)), int(std::lround(box.y)), int(std::lround(box.width)), 4, false, { .thumb = true, .from = int(from), .to = int(std::lround(until)), .share = seen_at(1.f) }));
}
void TouchPainter::skill_at(int skill_id, int left, int top) const {
    if (const auto* frame = skill_frame(*scene_, skill_id)) canvas_->picture(*frame, *palette_, left, top, seen_at(1.f));
}

void TouchPainter::sprite(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, const touch::Box& box, float scale, bool bright) const {
    if (scale <= 0.f || frame.width == 0 || frame.height == 0) return;
    const float width = std::max(1.f, std::round(float(frame.width) * scale)), height = std::max(1.f, std::round(float(frame.height) * scale));
    art({ std::round(box.centre_x() - width * .5f), std::round(box.centre_y() - height * .5f), width, height }, frame, { .light = bright ? 1.7f : 1.f, .pal = &pal == palette_ ? nullptr : &pal });
}

void TouchPainter::item(const touch::Box& box, const d2d::d2s::Item& item, float margin, bool larger, bool bright) const {
    const auto* art = scene_->item_sprite(item);
    if (!art || art->frames_per_direction() == 0) return;
    const auto& frame = art->frame(0, 0);
    if (frame.width == 0 || frame.height == 0) return;
    const float fits = std::min(box.width * (1.f - 2.f * margin) / float(frame.width), box.height * (1.f - 2.f * margin) / float(frame.height));
    sprite(frame, scene_->item_pal(item, *palette_), box, larger ? fits : std::min(fits, 1.f), bright);
}

/** The largest of the game's letters that `text` has room for. */
const d2d::font::Font& TouchPainter::largest(std::string_view text, float width, float height) const {
    for (const auto* font : { &scene_->font30, &scene_->font24 })
        if (font->line_height() > 0 && float(font->line_height()) <= height && float(font->measure(text)) <= width) return *font;
    return scene_->font;
}

/** An item's picture as large as the round `box` holds it: a small one's empty rim is left out. */
void TouchPainter::item_in_round(const touch::Box& box, const d2d::d2s::Item& item, bool bright) const {
    const auto* art = scene_->item_sprite(item);
    if (!art || art->frames_per_direction() == 0) return;
    const auto& frame = art->frame(0, 0);
    if (frame.width == 0 || frame.pixels.size() < std::size_t(frame.width) * frame.height) return;
    int left = int(frame.width), right = -1, top = int(frame.height), foot = -1;
    for (int y = 0; y < int(frame.height); ++y)
        for (int x = 0; x < int(frame.width); ++x) {
            if (frame.pixels[std::size_t(y) * frame.width + std::size_t(x)] == 0) continue;
            left = std::min(left, x); right = std::max(right, x);
            top = std::min(top, y); foot = std::max(foot, y);
        }
    if (right < 0) return;
    const float scale = box.width * .82f / std::hypot(float(right - left + 1), float(foot - top + 1));
    const float across = (float(frame.width) - float(left + right + 1)) * .5f * scale, down = (float(frame.height) - float(top + foot + 1)) * .5f * scale;
    sprite(frame, scene_->item_pal(item, *palette_), { box.x + across, box.y + down, box.width, box.height }, scale, bright);
}

/** A name's colour on a dark plate: the game's dark blue and red go lighter there, the same hue. */
TouchColour TouchPainter::legible(const std::array<std::uint8_t, 3>& rgb) {
    const float seen = .3f * float(rgb[0]) + .59f * float(rgb[1]) + .11f * float(rgb[2]);
    constexpr float kLeast = 165.f;
    if (seen >= kLeast) return { rgb[0], rgb[1], rgb[2] };
    const float part = (kLeast - seen) / (255.f - seen);     // that much of the way to white
    const auto lighter = [&](std::uint8_t one) { return int(std::lround(float(one) + (255.f - float(one)) * part)); };
    return { lighter(rgb[0]), lighter(rgb[1]), lighter(rgb[2]) };
}

void TouchPainter::globe(const touch::Box& box, Globe kind, std::int64_t now, std::int64_t most, int preview_rows) const {
    const bool mana = kind == Globe::Mana;
    const std::uint32_t fill = mana ? 1 : kind == Globe::Poisoned ? 2 : 0, plain = mana ? 1 : 0;
    if (scene_->globes.frames_per_direction() <= fill || scene_->globe_glass.frames_per_direction() <= plain) return;
    int rows = most > 0 ? int(std::clamp<std::int64_t>(now * 80 / most, 0, 80)) : 0;
    if (!mana && rows == 1) rows = 2;
    const int size = int(box.width);
    auto layers = touch::indexed_orb(size, orb_frame(scene_->globes.frame(0, fill)), rows, orb_frame(scene_->globes.frame(0, plain)), preview_rows,
                                     orb_frame(scene_->globe_glass.frame(0, plain)), kGlobeRim);
    const d2d::palette::Palette colours = kind == Globe::Purple ? purple_of(*palette_) : *palette_;
    canvas_->loose(std::move(layers.preview), colours, size, int(box.x), int(box.y), faded(kQuarter, level));
    canvas_->loose(std::move(layers.whole), colours, size, int(box.x), int(box.y), seen_at(1.f));
}

void TouchPainter::fill(const touch::Box& box, const TouchColour& colour, float seen) const {
    canvas_->box(int(box.x), int(box.y), int(box.x + box.width), int(box.y + box.height), unramped(rgba(colour)), seen_at(seen));
}

void TouchPainter::plate(const touch::Box& box, const TouchColour& line, float seen) const {
    fill(box, touch_colours::kDark, seen);
    const float right = box.x + box.width, bottom = box.y + box.height;
    for (const auto& edge : { touch::Box{ box.x, box.y, box.width, 1 }, touch::Box{ box.x, bottom - 1, box.width, 1 }, touch::Box{ box.x, box.y, 1, box.height }, touch::Box{ right - 1, box.y, 1, box.height } })
        fill(edge, line);
}

void TouchPainter::outline(const touch::Box& box, const TouchColour& colour, int thick, float seen) const {
    const float left = std::floor(box.x), top = std::floor(box.y), right = std::floor(box.x + box.width), bottom = std::floor(box.y + box.height), wide = float(thick);
    fill({ left, top, right - left, wide }, colour, seen);
    fill({ left, bottom - wide, right - left, wide }, colour, seen);
    fill({ left, top + wide, wide, bottom - top - 2 * wide }, colour, seen);
    fill({ right - wide, top + wide, wide, bottom - top - 2 * wide }, colour, seen);
}

void TouchPainter::numeral(const touch::Box& box, bool two, const TouchColour& colour) const {
    const float high = std::round(box.height * .36f), thick = std::max(3.f, std::round(box.width * .07f)), serif = std::round(thick * .8f);
    const float apart = std::round(box.width * .1f), top = std::round(box.centre_y() - high * .5f);
    for (int stroke = 0; stroke < (two ? 2 : 1); ++stroke) {
        const float left = std::round(box.centre_x() + (two ? float(2 * stroke - 1) * apart : 0.f) - thick * .5f);
        fill({ left, top, thick, high }, colour);
        fill({ left - serif, top, thick + 2 * serif, 2.f }, colour);
        fill({ left - serif, top + high - 2.f, thick + 2 * serif, 2.f }, colour);
    }
}

const d2d::palette::Palette& TouchPainter::ink_of(const d2d::font::Font& font) const { return &font == &scene_->font24 || &font == &scene_->font30 || &font == &scene_->font42 ? large_ink(*scene_, font) : *palette_; }

TouchColour TouchPainter::tint_of(const TouchColour& colour) {
    if (colour == touch_colours::kLess) return colour;
    const auto tint = unramped(rgba(colour));
    return { tint.r, tint.g, tint.b };
}

int TouchPainter::words(const d2d::font::Font& font, float x, float y, std::string_view text, const TouchColour& colour) const {
    const auto channels = lifted ? colour : tint_of(colour);
    const auto& ink = lifted && &font == &scene_->font42 ? *palette_ : ink_of(font);   // the titles' letters are light as they are
    const auto tint = [&](std::size_t channel) { return std::uint8_t(float(channels[channel]) * std::clamp(level * dim, 0.f, 1.f)); };   // a glyph has no share: it darkens
    return font.draw_tinted(*canvas_, std::uint32_t(canvas_->width()), std::uint32_t(fb_height()), ink, int(x), int(y) - ink_drop(font), text, tint(0), tint(1), tint(2));
}

void TouchPainter::words_centred(const d2d::font::Font& font, float centre_x, float y, std::string_view text, const TouchColour& colour) const {
    static_cast<void>(words(font, centre_x - float(font.measure(text)) * .5f, y, text, colour));   // where it ended isn't needed
}

void TouchPainter::line(float from_x, float from_y, float to_x, float to_y, const TouchColour& colour, bool dashed, float seen) const {
    const float length = std::hypot(to_x - from_x, to_y - from_y);
    for (float along = 0; along < length; along += 2.f) {
        if (dashed && int(along) / 10 % 2 != 0) continue;
        const float x = from_x + (to_x - from_x) * along / length, y = from_y + (to_y - from_y) * along / length;
        fill({ std::floor(x), std::floor(y), 2, 2 }, colour, seen);
    }
}

}  // namespace d2d::client
