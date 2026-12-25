// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game palette font dc6 picture
// test-sources: apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
// test-includes: apps/d2d
// A canvas over a framebuffer and one over a draw list give the same picture, whatever is drawn;
// boxes, shares and a part's edges come out as asked; a list keeps the palettes it was given.
#include "common.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"

#include <dc6.hpp>
#include <palette.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <random>
#include <utility>
#include <vector>

using namespace d2d::client;
using d2d::palette::Palette;
using d2d::palette::Rgba;

namespace {

using Frame = std::vector<std::uint8_t>;

Frame grey_frame() {
    Frame frame(std::size_t(kScreenWidth) * kScreenHeight * 4, 100);
    for (std::size_t alpha = 3; alpha < frame.size(); alpha += 4) frame[alpha] = 0xFF;
    return frame;
}

Rgba pixel_at(const Frame& frame, int x, int y) {
    const auto* pixel = frame.data() + (std::size_t(y) * kScreenWidth + std::size_t(x)) * 4;
    return { pixel[0], pixel[1], pixel[2], pixel[3] };
}

struct Random {
    std::mt19937 engine{ 0x2d2d };
    int below(int bound) { return int(engine() % unsigned(bound)); }
    std::uint8_t byte() { return std::uint8_t(below(256)); }
    Rgba colour() { return { byte(), byte(), byte(), 0xFF }; }
};

Palette random_palette(Random& random) {
    std::array<Rgba, 256> colours{};
    for (auto& colour : colours) colour = random.colour();
    return Palette(colours);
}

// Everything a canvas draws, off every edge too. The palettes don't outlive it.
void draw_all(const Canvas& canvas, const d2d::dc6::Frame& cel, Random random) {
    canvas.clear();
    for (int count = 0; count < 400; ++count) {
        const auto pal = random_palette(random);
        const int x = random.below(1000) - 100, y = random.below(800) - 100;
        const Share share{ std::uint8_t(random.below(4)), std::uint8_t(random.below(4)), std::uint8_t(1 + random.below(4)), Share::How(random.below(4)) };
        const auto table = d2d::palette::Blend(random.below(6));
        switch (random.below(12)) {
            case 0: canvas.picture(cel, pal, x, y); break;
            case 1: canvas.picture(cel, pal, x, y, share); break;
            case 2: canvas.picture(cel, pal, x, y, table); break;
            case 3: canvas.rows_of_picture(cel, pal, x, y, { random.below(20), 20 + random.below(30) }, share); break;
            case 4: canvas.box(x, y, x + random.below(200), y + random.below(200), random.colour(), share); break;
            case 5: canvas.box(x, y, x + random.below(200), y + random.below(200), random.colour(), table); break;
            case 6: canvas.outline(x, y, x + random.below(50), y + random.below(50), random.colour(), 1 + random.below(4)); break;
            case 7: canvas.darken(x, y, x + random.below(200), y + random.below(200), 1 + random.below(3), 4); break;
            case 8: canvas.glyph(cel, pal, x, y, random.colour(), { y - 5 + random.below(20), y + random.below(60) }, random.below(4) == 0); break;
            case 9: {
                std::vector<std::uint8_t> pixels(30 * 20);
                for (auto& index : pixels) index = std::uint8_t(random.below(3));
                canvas.loose(std::move(pixels), pal, 30, x, y, share);
                break;
            }
            case 10: {
                Sketch sketch(x, y, 40, 30);
                for (int dot = 0; dot < 900; ++dot) sketch.add(x - 2 + random.below(44), y - 2 + random.below(34), random.colour());
                for (int dot = 0; dot < 300; ++dot) sketch.cover(x + random.below(40), y + random.below(30), random.colour(), float(random.below(100)) / 80.f);
                canvas.stamp(sketch.stamp(), share);
                canvas.stamp(std::make_shared<const Stamp>(sketch.stamp()), 7, -9, kCover);
                break;
            }
            default: {
                Pen pen(canvas, random.colour());
                for (int at_x = x, at_y = y, step = 0; step < 60; ++step) {
                    pen.dot(at_x, at_y);
                    (random.below(4) ? at_x : at_y) += random.below(2) * 2 - 1;
                }
            }
        }
    }
}

}  // namespace

int main() try {
    Random random;
    d2d::dc6::Frame cel{};
    cel.width = 50; cel.height = 40;
    cel.pixels.resize(std::size_t(cel.width) * cel.height);
    for (auto& index : cel.pixels) index = random.below(4) ? random.byte() : std::uint8_t(0);

    for (const auto& [left, width] : { std::pair{ 0, int(kScreenWidth) }, std::pair{ 133, 500 } }) {
        auto painted = grey_frame();
        draw_all(Canvas(painted).part(left, width), cel, random);
        DrawList list;
        const Canvas listed(list, int(kScreenWidth));
        listed.box(0, 0, int(kScreenWidth), int(kScreenHeight), { 100, 100, 100, 0xFF });
        draw_all(listed.part(left, width), cel, random);
        assert(!list.draws.empty() && listed.painted() == painted);
        if (left > 0) assert((pixel_at(painted, left - 1, 300) == Rgba{ 100, 100, 100, 0xFF } && pixel_at(painted, left + width, 300) == Rgba{ 100, 100, 100, 0xFF }));
    }

    auto frame = grey_frame();
    const Canvas canvas(frame);
    canvas.box(10, 10, 20, 20, { 200, 0, 50, 0xFF }, kHalf);
    canvas.darken(20, 10, 30, 20, 1, 4);
    canvas.box(30, 10, 40, 20, { 200, 10, 0, 0xFF }, Share{});
    canvas.outline(50, 10, 60, 20, { 1, 2, 3, 0xFF });
    assert((pixel_at(frame, 10, 10) == Rgba{ 150, 50, 75, 0xFF } && pixel_at(frame, 9, 10).r == 100));
    assert((pixel_at(frame, 29, 19) == Rgba{ 25, 25, 25, 0xFF }));
    assert((pixel_at(frame, 39, 19) == Rgba{ 0xFF, 110, 100, 0xFF } && pixel_at(frame, 40, 19).r == 100));
    assert(pixel_at(frame, 50, 15).b == 3 && pixel_at(frame, 59, 19).b == 3 && pixel_at(frame, 55, 15).b == 100);

    canvas.box(60, 10, 70, 20, { 6, 4, 0xFF, 0xFF }, Share{ .parts = 4, .how = Share::How::times });
    canvas.box(70, 10, 80, 20, { 90, 100, 110, 0xFF }, kLighter);
    assert((pixel_at(frame, 60, 10) == Rgba{ 150, 100, 0xFF, 0xFF } && pixel_at(frame, 79, 19) == Rgba{ 100, 100, 110, 0xFF }));
    Sketch half(80, 10, 3, 1);
    half.cover(80, 10, { 200, 0, 100, 0xFF }, .5f);
    half.cover(81, 10, { 200, 0, 100, 0xFF }, 1.f);
    half.cover(81, 10, { 100, 200, 100, 0xFF }, .5f);
    canvas.stamp(half.stamp(), kCover);
    assert((pixel_at(frame, 80, 10) == Rgba{ 150, 50, 100, 0xFF } && pixel_at(frame, 81, 10) == Rgba{ 150, 100, 100, 0xFF } && pixel_at(frame, 82, 10).r == 100));

    // A book makes each stamp once.
    StampBook book(2);
    int made = 0;
    const auto kept = [&](std::uint64_t key) { return book.of({ key }, [&] { ++made; return half.stamp(); }); };
    const auto first = kept(1), again = kept(1), second = kept(2);
    assert(first == again && second != first && made == 2);
    static_cast<void>(kept(3));                              // no room: the book starts over
    const auto anew = kept(1);
    assert(made == 4 && anew != first && first->layers.size() == 1);

    // More colours than a palette holds: the stamp has them all.
    Sketch sketch(0, 100, 40, 40);
    for (int at = 0; at < 1600; ++at) sketch.dot(at % 40, 100 + at / 40, { std::uint8_t(at % 256), std::uint8_t(at / 256), 7, 0xFF });
    const auto stamp = sketch.stamp();
    assert(stamp.layers.size() == 7);
    canvas.stamp(stamp);
    for (int at = 0; at < 1600; ++at) assert((pixel_at(frame, at % 40, 100 + at / 40) == sketch.at(at % 40, 100 + at / 40)));
    std::puts("OK: a canvas paints as its list does");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_canvas: %s\n", error.what());
    return 1;
}
