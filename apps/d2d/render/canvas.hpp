// SPDX-License-Identifier: GPL-3.0-or-later
// What the panels, texts and effects draw on: a frame's draw list, or a framebuffer painted at once.
#pragma once

#include "common.hpp"
#include "render/draw_list.hpp"

#include <dc6.hpp>
#include <palette.hpp>
#include <picture.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <span>
#include <vector>

namespace d2d::client {

// A small picture drawn dot by dot in any colours, placed on the screen.
struct Stamp {
    struct Layer {                                   // at most 255 colours
        std::vector<std::uint8_t> pixels;
        d2d::palette::Palette colours;
        d2d::picture::Id picture;
    };
    int left = 0, top = 0, width = 0;
    std::vector<Layer> layers;                       // no pixel is in two
};

// The dots of a stamp in the making, by the screen's coordinates; those outside the rectangle are dropped.
class Sketch {
public:
    Sketch(int left, int top, int width, int height);
    void dot(int x, int y, d2d::palette::Rgba colour);
    void add(int x, int y, d2d::palette::Rgba light);        // each channel's sum, at most 255
    void cover(int x, int y, d2d::palette::Rgba colour, float part);   // over `part` (0..1) of the pixel: for Share::How::cover
    [[nodiscard]] d2d::palette::Rgba at(int x, int y) const;  // alpha 0 where nothing was drawn
    [[nodiscard]] Stamp stamp() const;

private:
    [[nodiscard]] std::optional<std::size_t> place(int x, int y) const;

    int left_, top_, width_, height_;
    std::vector<d2d::palette::Rgba> dots_;
};

// Stamps made once and kept, by what they show; all go when there are `most`.
class StampBook {
public:
    using Key = std::array<std::uint64_t, 6>;
    explicit StampBook(std::size_t most) : most_(most) {}
    template <class Make>
    [[nodiscard]] std::shared_ptr<const Stamp> of(const Key& key, Make make) {
        if (const auto found = stamps_.find(key); found != stamps_.end()) return found->second;
        if (stamps_.size() >= most_) stamps_.clear();
        return stamps_.emplace(key, std::make_shared<const Stamp>(make())).first->second;
    }

private:
    std::map<Key, std::shared_ptr<const Stamp>> stamps_;
    std::size_t most_;
};
// A number for the bytes, for a StampBook's key; `seed` goes on from another's.
[[nodiscard]] std::uint64_t fingerprint(std::span<const std::uint8_t> bytes, std::uint64_t seed = 0);
[[nodiscard]] std::uint64_t fingerprint(const d2d::palette::Palette& pal);

class Canvas {
public:
    // Paints each draw as it comes.
    Canvas(std::vector<std::uint8_t>& framebuffer);   // NOLINT(google-explicit-constructor): a framebuffer is a canvas
    // Adds each to `list`, for a screen `width` wide; what a draw points to must live until the list is painted
    // or be the list's own (keep, loose).
    Canvas(DrawList& list, int width);
    // The columns [left, left + width) as a canvas of their own.
    [[nodiscard]] Canvas part(int left, int width) const;

    [[nodiscard]] int width() const { return right_ - left_; }

    // A list to add a whole view to, painted here when `fill` returns.
    template <class Fill>
    void view(Fill fill) const {
        if (list_) { fill(*list_); return; }
        DrawList list;
        fill(list);
        paint(*framebuffer_, list);
    }

    // The whole screen as it stands, RGBA.
    [[nodiscard]] std::vector<std::uint8_t> painted() const;

    void add(Draw draw) const;
    void clear() const { box(0, 0, width(), fb_height(), {}); }
    // A cel's frame with its first pixel at (left, top).
    void picture(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top, Share share = kOver) const;
    void picture(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top, d2d::palette::Blend table) const;
    // The rows [begin, end) of a frame, where they'd be with the whole of it at (left, top).
    void rows_of_picture(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top, Rows rows, Share share = kOver) const;
    // The rectangle [left, right) x [top, bottom) in one colour.
    void box(int left, int top, int right, int bottom, d2d::palette::Rgba colour, Share share = kOver) const;
    void box(int left, int top, int right, int bottom, d2d::palette::Rgba colour, d2d::palette::Blend table) const;
    // The rectangle's outline, `thick` wide, inside it.
    void outline(int left, int top, int right, int bottom, d2d::palette::Rgba colour, int thick = 1) const;
    // Each channel there down to keep / parts.
    void darken(int left, int top, int right, int bottom, int keep, int parts) const;
    void dot(int x, int y, d2d::palette::Rgba colour) const { box(x, y, x + 1, y + 1, colour); }
    // `stamp` must outlive the list's painting.
    void stamp(const Stamp& stamp, Share share = kOver) const;
    void stamp(Stamp&& stamp, Share share = kOver) const;
    // Moved by (across, down).
    void stamp(const std::shared_ptr<const Stamp>& stamp, int across, int down, Share share = kOver) const;
    // A picture made for this frame alone: `width` indices a row into `pal`, 0 see-through.
    void loose(std::vector<std::uint8_t> pixels, const d2d::palette::Palette& pal, int width, int left, int top, Share share = kOver) const;

    // A font's glyph (Font::draw), its colours times the tint / 255, no row outside [clip_top, clip_bottom);
    // `multiply`: through the PL2's multiply table.
    void glyph(const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int left, int top,
               d2d::palette::Rgba tint, Rows clip, bool multiply) const;

private:
    Canvas(std::vector<std::uint8_t>* framebuffer, DrawList* list, int left, int right, int screen_width)
        : framebuffer_(framebuffer), list_(list), left_(left), right_(right), screen_width_(screen_width) {}

    std::vector<std::uint8_t>* framebuffer_ = nullptr;
    DrawList* list_ = nullptr;
    int left_ = 0, right_ = 0;                       // its columns of the screen
    int screen_width_ = 0;
};

[[nodiscard]] inline int fb_width(const Canvas& canvas) { return canvas.width(); }

// Dots of one colour in the order a line passes them: a straight run is one box.
class Pen {
public:
    Pen(const Canvas& canvas, d2d::palette::Rgba colour) : canvas_(&canvas), colour_(colour) {}
    Pen(const Pen&) = delete;
    Pen& operator=(const Pen&) = delete;
    ~Pen() { lift(); }
    void dot(int x, int y);
    void lift();

private:
    const Canvas* canvas_;
    d2d::palette::Rgba colour_;
    int left_ = 0, top_ = 0, right_ = 0, bottom_ = 0;   // the run so far, right and bottom past its end
};

}  // namespace d2d::client
