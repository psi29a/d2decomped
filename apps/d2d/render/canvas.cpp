// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/canvas.hpp.
#include "render/canvas.hpp"

#include "common.hpp"
#include "render/draw_list.hpp"

#include <dc6.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <optional>
#include <span>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

Draw draw_of(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top) {
    return { .pixels = frame.pixels.data(), .picture = frame.picture.number, .width = int(frame.width), .height = int(frame.height), .left = left, .top = top, .palettes = &pal };
}

Draw box_of(int left, int top, int right, int bottom, d2d::palette::Rgba colour) {
    return { .width = right - left, .height = bottom - top, .left = left, .top = top, .colour = colour };
}

Draw with(Draw draw, Share share) {
    draw.mix = share == kOver ? Mix::opaque : Mix::share;
    draw.share = share;
    return draw;
}

Draw with(Draw draw, d2d::palette::Blend table) {
    draw.mix = Mix::table;
    draw.blend = table;
    return draw;
}

}  // namespace

Sketch::Sketch(int left, int top, int width, int height)
    : left_(left), top_(top), width_(std::max(width, 0)), height_(std::max(height, 0)), dots_(std::size_t(width_) * std::size_t(height_)) {}

std::optional<std::size_t> Sketch::place(int x, int y) const {
    if (x < left_ || y < top_ || x >= left_ + width_ || y >= top_ + height_) return std::nullopt;
    return std::size_t(y - top_) * std::size_t(width_) + std::size_t(x - left_);
}

void Sketch::dot(int x, int y, d2d::palette::Rgba colour) {
    if (const auto index = place(x, y)) dots_[*index] = { colour.r, colour.g, colour.b, 0xFF };
}

void Sketch::add(int x, int y, d2d::palette::Rgba light) {
    const auto index = place(x, y);
    if (!index) return;
    auto& dot = dots_[*index];
    const auto sum = [](int one, int other) { return std::uint8_t(std::min(one + other, 0xFF)); };
    dot = { sum(dot.r, light.r), sum(dot.g, light.g), sum(dot.b, light.b), 0xFF };
}

void Sketch::cover(int x, int y, d2d::palette::Rgba colour, float part) {
    const auto index = place(x, y);
    if (!index || part <= 0.f) return;
    auto& dot = dots_[*index];
    const float over = std::min(part, 1.f), under = float(dot.a) / 255.f * (1.f - over), whole = over + under;
    const auto mix = [&](std::uint8_t above, std::uint8_t below) { return std::uint8_t(std::lround((float(above) * over + float(below) * under) / whole)); };
    dot = { mix(colour.r, dot.r), mix(colour.g, dot.g), mix(colour.b, dot.b), std::uint8_t(std::lround(whole * 255.f)) };
}

d2d::palette::Rgba Sketch::at(int x, int y) const {
    const auto index = place(x, y);
    return index ? dots_[*index] : d2d::palette::Rgba{};
}

Stamp Sketch::stamp() const {
    constexpr std::size_t kColours = 255;                    // index 0 is see-through
    Stamp out{ .left = left_, .top = top_, .width = width_, .layers = {} };
    std::unordered_map<std::uint32_t, std::size_t> numbers;
    std::vector<std::array<d2d::palette::Rgba, 256>> colours;
    for (std::size_t at = 0; at < dots_.size(); ++at) {
        const auto dot = dots_[at];
        if (dot.a == 0) continue;
        const auto [found, made] = numbers.try_emplace(std::bit_cast<std::uint32_t>(dot), numbers.size());
        const auto layer = found->second / kColours, index = found->second % kColours + 1;
        if (layer == colours.size()) {
            colours.emplace_back();
            out.layers.emplace_back().pixels.resize(dots_.size());
        }
        if (made) colours[layer][index] = dot;
        out.layers[layer].pixels[at] = std::uint8_t(index);
    }
    for (std::size_t layer = 0; layer < colours.size(); ++layer) out.layers[layer].colours = d2d::palette::Palette(colours[layer]);
    return out;
}

std::uint64_t fingerprint(std::span<const std::uint8_t> bytes, std::uint64_t seed) {
    std::uint64_t mark = seed ^ bytes.size();
    for (std::size_t from = 0; from < bytes.size(); from += 8) {
        std::uint64_t word = 0;
        std::memcpy(&word, bytes.data() + from, std::min<std::size_t>(8, bytes.size() - from));
        mark = (mark ^ word) * 0x9e3779b97f4a7c15U;
        mark ^= mark >> 32;
    }
    return mark;
}

std::uint64_t fingerprint(const d2d::palette::Palette& pal) {
    const auto entries = pal.entries();
    return fingerprint({ reinterpret_cast<const std::uint8_t*>(entries.data()), entries.size_bytes() });   // NOLINT(cppcoreguidelines-pro-type-reinterpret-cast): their bytes
}

void Pen::dot(int x, int y) {
    const bool drawn = left_ < right_;
    if (drawn && x >= left_ && x < right_ && y >= top_ && y < bottom_) return;
    if (drawn && right_ - left_ == 1 && x == left_ && (y == bottom_ || y == top_ - 1)) {
        (y == bottom_ ? bottom_ : top_) += y == bottom_ ? 1 : -1;
        return;
    }
    if (drawn && bottom_ - top_ == 1 && y == top_ && (x == right_ || x == left_ - 1)) {
        (x == right_ ? right_ : left_) += x == right_ ? 1 : -1;
        return;
    }
    lift();
    left_ = x; top_ = y; right_ = x + 1; bottom_ = y + 1;
}

void Pen::lift() {
    if (left_ < right_) canvas_->box(left_, top_, right_, bottom_, colour_);
    left_ = right_ = 0;
}

Canvas::Canvas(std::vector<std::uint8_t>& framebuffer) : Canvas(&framebuffer, nullptr, 0, fb_width(framebuffer), fb_width(framebuffer)) {}
Canvas::Canvas(DrawList& list, int width) : Canvas(nullptr, &list, 0, width, width) {}

Canvas Canvas::part(int left, int width) const { return { framebuffer_, list_, left_ + left, left_ + left + width, screen_width_ }; }

std::vector<std::uint8_t> Canvas::painted() const {
    if (framebuffer_) return *framebuffer_;
    std::vector<std::uint8_t> frame(std::size_t(screen_width_) * std::size_t(fb_height()) * 4);
    Canvas(frame).clear();
    paint(frame, *list_);
    return frame;
}

void Canvas::add(Draw draw) const {
    draw.left += left_;
    draw.clip_left = std::max(draw.clip_left, 0) + left_;
    draw.clip_right = std::min(draw.clip_right, right_ - left_) + left_;
    const int top = std::max(draw.top, draw.clip_top), bottom = std::min({ draw.top + draw.height, draw.bottom, fb_height() });
    if (draw.left >= draw.clip_right || draw.left + draw.width <= draw.clip_left || top >= bottom || bottom <= 0) return;
    if (framebuffer_) { paint(*framebuffer_, draw); return; }
    if (draw.palettes) draw.palettes = &list_->keep(*draw.palettes);
    list_->draws.push_back(draw);
}

void Canvas::picture(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top, Share share) const { add(with(draw_of(frame, pal, left, top), share)); }
void Canvas::picture(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top, d2d::palette::Blend table) const { add(with(draw_of(frame, pal, left, top), table)); }

void Canvas::rows_of_picture(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top, Rows rows, Share share) const {
    auto draw = with(draw_of(frame, pal, left, top), share);
    draw.clip_top = std::max(top + rows.begin, 0);
    draw.bottom = top + std::min(rows.end, int(frame.height));
    add(draw);
}

void Canvas::box(int left, int top, int right, int bottom, d2d::palette::Rgba colour, Share share) const { add(with(box_of(left, top, right, bottom, colour), share)); }
void Canvas::box(int left, int top, int right, int bottom, d2d::palette::Rgba colour, d2d::palette::Blend table) const { add(with(box_of(left, top, right, bottom, colour), table)); }

void Canvas::outline(int left, int top, int right, int bottom, d2d::palette::Rgba colour, int thick) const {
    if (right - left <= 2 * thick || bottom - top <= 2 * thick) { box(left, top, right, bottom, colour); return; }
    box(left, top, right, top + thick, colour);
    box(left, bottom - thick, right, bottom, colour);
    box(left, top + thick, left + thick, bottom - thick, colour);
    box(right - thick, top + thick, right, bottom - thick, colour);
}

void Canvas::darken(int left, int top, int right, int bottom, int keep, int parts) const {
    box(left, top, right, bottom, {}, Share{ std::uint8_t(keep), 0, std::uint8_t(parts) });
}

void Canvas::stamp(const Stamp& stamp, Share share) const {
    for (const auto& layer : stamp.layers)
        add(with({ .pixels = layer.pixels.data(), .picture = layer.picture.number, .width = stamp.width, .height = int(layer.pixels.size() / std::size_t(stamp.width)),
                   .left = stamp.left, .top = stamp.top, .palettes = &layer.colours }, share));
}

void Canvas::stamp(const std::shared_ptr<const Stamp>& stamp, int across, int down, Share share) const {
    if (!framebuffer_) list_->held.push_back(stamp);
    for (const auto& layer : stamp->layers)
        add(with({ .pixels = layer.pixels.data(), .picture = layer.picture.number, .width = stamp->width, .height = int(layer.pixels.size() / std::size_t(stamp->width)),
                   .left = stamp->left + across, .top = stamp->top + down, .palettes = &layer.colours }, share));
}

void Canvas::stamp(Stamp&& stamp, Share share) const {
    for (auto& layer : stamp.layers) loose(std::move(layer.pixels), layer.colours, stamp.width, stamp.left, stamp.top, share);
}

void Canvas::loose(std::vector<std::uint8_t> pixels, const d2d::palette::Palette& pal, int width, int left, int top, Share share) const {
    if (width <= 0 || pixels.empty()) return;
    const auto& kept = framebuffer_ ? pixels : list_->loose.emplace_back(std::move(pixels));
    add(with({ .pixels = kept.data(), .width = width, .height = int(kept.size() / std::size_t(width)), .left = left, .top = top, .palettes = &pal }, share));
}

void Canvas::glyph(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top, d2d::palette::Rgba tint, Rows clip, bool multiply) const {
    const bool plain = tint.r == 0xFF && tint.g == 0xFF && tint.b == 0xFF;
    static DrawList last;                            // for its tinted palettes alone: a text has many glyphs of one
    if (!plain && framebuffer_ && last.palettes.size() > 64) last.clear();
    auto draw = draw_of(frame, plain ? pal : (framebuffer_ ? last : *list_).tinted(pal, tint), left, top);
    draw.clip_top = std::max(clip.begin, 0);
    draw.bottom = clip.end;
    add(multiply ? with(draw, d2d::palette::Blend::kMultiply) : draw);
}

}  // namespace d2d::client
