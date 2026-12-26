// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/draw_list.hpp: the CPU renderer.
#include "render/draw_list.hpp"

#include "common.hpp"

#include <blend.hpp>
#include <light_colour.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <climits>
#include <cmath>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <functional>
#include <mutex>
#include <optional>
#include <span>
#include <thread>
#include <vector>

namespace d2d::client {

namespace {

// The level, 0..31, a floor's light has at its cel's (x, y).
std::size_t floor_level(const FloorLight& light, int x, int y) {
    const int offset_x = x - kIsoW / 2, offset_y = y - light.y_shift;   // from the diamond's top: block (0, 0) at x 64, y 0
    // The subtile under the pixel (its diamond's block), then where in
    // the block's rectangle it lies. Tall floors' and roofs' pixels past
    // the 5 x 5 take the nearest block. floor((x / 16 + y / 8) / 2) is
    // (x + 2y) >> 5 exactly; a ramp's floor(step / 32) is step >> 5.
    const int block_x = std::clamp((offset_x + 2 * offset_y) >> 5, 0, 4);
    const int block_y = std::clamp((2 * offset_y - offset_x) >> 5, 0, 4);
    const auto& block = light.blocks[std::size_t(block_y * 5 + block_x)];
    if (block.flat) return std::size_t(block.level);
    const int along = std::clamp(offset_x - ((block_x - block_y) * 16 - 16), 0, 31), row_in = std::clamp(offset_y - (block_x + block_y) * 8, 0, 15);
    const int left = (block.v0 * 16 + (block.v3 - block.v0) * row_in) >> 7, right = (block.v1 * 16 + (block.v2 - block.v1) * row_in) >> 7;
    return std::size_t(std::clamp(left + (((right - left) * along) >> 5), 0, 31));   // 0x4f7cc0
}

// A block (FUN_004f8120): flat at the left light's level when its two
// lights differ by under 10 (FUN_004f8050: map[src], FUN_004f6f60, at the view's edge FUN_004f7580), else
// the ramp between their levels (its columns FUN_004f71a0, at the view's edge FUN_004f7850).
std::size_t wall_level(const WallLight& light, int x) {
    const int column = std::min(x / 32, 4), along = x - column * 32;
    const int left = light.lights[std::size_t(column)], right = light.lights[std::size_t(column) + 1];
    return std::size_t(std::abs(right - left) < 10 ? left >> 3 : (left >> 3) + ((((right >> 3) - (left >> 3)) * along) >> 5));
}

using d2d::palette::Rgba;
using d2d::rules::LightColour;

// Each pixel of a smooth draw: Direct3D samples it at the corner it shares with the pixels up and left of it, not at its
// middle, as the floor's points aren't moved half a pixel (FUN_006b9170, FUN_006b8f10). A see-through one counts as itself.
Rgba smoothed(const Draw& draw, const d2d::palette::Palette& palette, int x, int y, std::uint8_t index, int within_x = 8, int within_y = 8) {
    const auto* here = draw.pixels + std::size_t(y) * std::size_t(draw.width) + std::size_t(x);
    const auto or_itself = [index](bool inside, const std::uint8_t* pixel) { return inside && *pixel ? *pixel : index; };
    const std::array indices{ or_itself(x > 0 && y > 0, here - (x > 0 && y > 0 ? draw.width + 1 : 0)), or_itself(y > 0, here - (y > 0 ? draw.width : 0)),
                              or_itself(x > 0, here - (x > 0 ? 1 : 0)), index };
    const std::array weights{ (16 - within_x) * (16 - within_y), within_x * (16 - within_y), (16 - within_x) * within_y, within_x * within_y };
    std::uint32_t pair = 0, middle = 0;                      // two channels at a time: a sum is under 1 << 16
    for (std::size_t corner = 0; corner < indices.size(); ++corner) {
        const auto colour = std::bit_cast<std::uint32_t>(palette.entries()[indices[corner]]);
        pair += (colour & 0xFF00FFU) * std::uint32_t(weights[corner]);
        middle += (colour >> 8 & 0xFFU) * std::uint32_t(weights[corner]);
    }
    return std::bit_cast<Rgba>((pair >> 8 & 0xFF00FFU) | (middle & 0xFF00U) | std::bit_cast<std::uint32_t>(Rgba{ 0, 0, 0, 0xFF }));
}

LightColour along_line(LightColour from, LightColour onto, int step) {   // of 32
    const auto channel = [&](int first, int last) { return std::uint8_t(first + ((last - first) * step >> 5)); };
    return { channel(from.red, onto.red), channel(from.green, onto.green), channel(from.blue, onto.blue) };
}

LightColour wall_tint(const Tint& tint, int x) {
    const int column = std::min(x / 32, 4);
    return along_line(tint.corners[std::size_t(column)], tint.corners[std::size_t(column) + 1], x - column * 32);
}

// Each block is two triangles, split between its left and its right corner on the screen (the strips at 0x880a68).
LightColour floor_tint(const Tint& tint, int x, int y) {
    const int offset_x = x - kIsoW / 2, offset_y = y - tint.y_shift;
    const int across = std::clamp(offset_x + 2 * offset_y, 0, 159), down = std::clamp(2 * offset_y - offset_x, 0, 159);
    const auto* corner = &tint.corners[std::size_t((down >> 5) * 6 + (across >> 5))];
    const int in_x = across & 31, in_y = down & 31;
    const bool first = in_x + in_y <= 32;
    const auto base = first ? corner[0] : corner[7], beside_x = first ? corner[1] : corner[6], beside_y = first ? corner[6] : corner[1];
    const int step_x = first ? in_x : 32 - in_x, step_y = first ? in_y : 32 - in_y;
    const auto channel = [&](int start, int end_x, int end_y) { return std::uint8_t(start + (((end_x - start) * step_x + (end_y - start) * step_y) >> 5)); };
    return { channel(base.red, beside_x.red, beside_y.red), channel(base.green, beside_x.green, beside_y.green), channel(base.blue, beside_x.blue, beside_y.blue) };
}

Rgba times(Rgba colour, LightColour light) {
    return { std::uint8_t(colour.r * light.red / 255), std::uint8_t(colour.g * light.green / 255), std::uint8_t(colour.b * light.blue / 255), colour.a };
}

LightColour tint_at(const Tint& tint, int x, int y) {
    return tint.over == Tint::Over::flat ? tint.corners[0] : tint.over == Tint::Over::floor ? floor_tint(tint, x, y) : wall_tint(tint, x);
}

struct Clip { int x_begin, x_end, y_begin, y_end; };

Clip clip_of(const Draw& draw, int screen_w, Rows rows) {
    return { std::max(0, std::max(draw.clip_left, 0) - draw.left), std::min(draw.width, std::min(draw.clip_right, screen_w) - draw.left),
             std::max(0, std::max({ rows.begin, draw.clip_top, 0 }) - draw.top), std::min(draw.height, std::min({ fb_height(), draw.bottom, rows.end }) - draw.top) };
}

void put(std::uint8_t* pixel, Rgba colour) {                 // one 32-bit store
    constexpr auto kSolid = std::bit_cast<std::uint32_t>(Rgba{ 0, 0, 0, 0xFF });
    const std::uint32_t whole = std::bit_cast<std::uint32_t>(colour) | kSolid;
    std::memcpy(pixel, &whole, 4);
}

Rgba under(const std::uint8_t* pixel) { return { pixel[0], pixel[1], pixel[2], 0xFF }; }

Rgba shared(Share share, Rgba screen, Rgba colour) {
    const auto channel = [&](int below, int over) {
        switch (share.how) {
            case Share::How::times: return std::uint8_t(std::min(below * over / share.parts, 0xFF));
            case Share::How::cover: return std::uint8_t((below * (0xFF - colour.a) + over * colour.a + 0x7F) / 0xFF);
            case Share::How::lighter: return std::uint8_t(std::max(below, over));
            case Share::How::sum: break;
        }
        return std::uint8_t(std::min((below * share.keep + over * share.colour) / share.parts, 0xFF));
    };
    return { channel(screen.r, colour.r), channel(screen.g, colour.g), channel(screen.b, colour.b), 0xFF };
}

// Each of the draw's pixels inside the clip, index 0 left out: visit(framebuffer pixel, x, y, index).
template <class Visit>
void each_pixel(std::vector<std::uint8_t>& framebuffer, const Draw& draw, const Clip& clip, Visit visit) {
    if (clip.x_begin >= clip.x_end) return;
    const auto screen_w = std::size_t(fb_width(framebuffer));
    for (int y = clip.y_begin; y < clip.y_end; ++y) {
        const auto* row = draw.pixels + std::size_t(y) * std::size_t(draw.width);
        auto* line = framebuffer.data() + std::size_t(draw.top + y) * screen_w * 4;
        for (int x = clip.x_begin; x < clip.x_end; ++x)
            if (const std::uint8_t index = row[x]) visit(line + std::size_t(draw.left + x) * 4, x, y, index);
    }
}

// Opaque through one palette (most draws).
void paint_flat(std::vector<std::uint8_t>& framebuffer, const Draw& draw, const Clip& clip) {   // 0x4f69b0, 0x4f8810
    const auto* colours = draw.palettes->entries().data();
    each_pixel(framebuffer, draw, clip, [colours](std::uint8_t* pixel, int, int, std::uint8_t index) { put(pixel, colours[index]); });
}

template <class ColourAt>
void paint_mixed(std::vector<std::uint8_t>& framebuffer, const Draw& draw, const Clip& clip, d2d::palette::Blender* blender, ColourAt colour_at) {   // 0x4f7ea0
    switch (draw.mix) {
        case Mix::opaque:
            each_pixel(framebuffer, draw, clip, [&](std::uint8_t* pixel, int x, int y, std::uint8_t index) { put(pixel, colour_at(x, y, index)); });
            break;
        case Mix::table:
            each_pixel(framebuffer, draw, clip, [&](std::uint8_t* pixel, int x, int y, std::uint8_t index) {
                put(pixel, d2d::palette::blend(blender, draw.blend, under(pixel), colour_at(x, y, index)));
            });
            break;
        case Mix::hole:
            each_pixel(framebuffer, draw, clip, [&](std::uint8_t* pixel, int x, int y, std::uint8_t index) {
                const auto colour = colour_at(x, y, index);
                const int alpha = draw.hole->alpha(draw.left + x, draw.top + y, draw.alpha);
                put(pixel, alpha >= 0xFF ? colour : d2d::palette::alpha_blend(under(pixel), colour, alpha));
            });
            break;
        case Mix::share:
            each_pixel(framebuffer, draw, clip, [&](std::uint8_t* pixel, int x, int y, std::uint8_t index) { put(pixel, shared(draw.share, under(pixel), colour_at(x, y, index))); });
            break;
    }
}

// The divisions a box needs, once a value instead of once a pixel.
void paint_box(std::vector<std::uint8_t>& framebuffer, const Draw& draw, const Clip& clip, d2d::palette::Blender* blender) {
    if (clip.x_begin >= clip.x_end || clip.y_begin >= clip.y_end) return;
    std::array<std::array<std::uint8_t, 3>, 256> after{};
    if (draw.mix == Mix::share)
        for (std::size_t value = 0; value < 256; ++value) {
            const auto level = std::uint8_t(value);
            const auto out = shared(draw.share, { level, level, level, 0xFF }, draw.colour);
            after[value] = { out.r, out.g, out.b };
        }
    std::array<Rgba, 256> blended{};                         // by the index of the colour under it
    const bool by_index = draw.mix == Mix::table && blender;
    if (by_index) {
        const auto over = blender->index_of(draw.colour);
        for (std::size_t index = 0; index < blended.size(); ++index)
            blended[index] = blender->palette().entries()[blender->tables().blend(draw.blend, std::uint8_t(index), over)];
    }
    const auto screen_w = std::size_t(fb_width(framebuffer));
    const auto whole = std::bit_cast<std::uint32_t>(Rgba{ draw.colour.r, draw.colour.g, draw.colour.b, 0xFF });
    for (int y = clip.y_begin; y < clip.y_end; ++y) {
        auto* pixel = framebuffer.data() + (std::size_t(draw.top + y) * screen_w + std::size_t(draw.left + clip.x_begin)) * 4;
        for (int x = clip.x_begin; x < clip.x_end; ++x, pixel += 4) {
            if (draw.mix == Mix::opaque) std::memcpy(pixel, &whole, 4);
            else if (by_index) put(pixel, blended[blender->index_of(under(pixel))]);
            else if (draw.mix == Mix::table) put(pixel, d2d::palette::blend(blender, draw.blend, under(pixel), draw.colour));
            else for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = after[pixel[channel]][channel];
        }
    }
}

void paint_slanted(std::vector<std::uint8_t>& framebuffer, const Draw& draw, Rows rows, d2d::palette::Blender* blender) {
    const int screen_w = fb_width(framebuffer);
    const auto colour = (*draw.palettes)[0];
    for (int up = 0; up < draw.height; up += 2) {
        const int pixel_y = draw.top - up / 2;
        if (pixel_y < std::max(rows.begin, 0) || pixel_y >= std::min({ fb_height(), draw.bottom, rows.end })) continue;
        const auto* row = draw.pixels + std::size_t(draw.height - 1 - up) * std::size_t(draw.width);
        for (int x = 0; x < draw.width; ++x) {
            const int pixel_x = draw.left + x - up / 2;
            if (row[x] == 0 || pixel_x < 0 || pixel_x >= screen_w) continue;
            auto* pixel = framebuffer.data() + (std::size_t(pixel_y) * std::size_t(screen_w) + std::size_t(pixel_x)) * 4;
            put(pixel, draw.mix == Mix::opaque ? colour : draw.mix == Mix::share ? shared(draw.share, under(pixel), colour) : d2d::palette::blend(blender, draw.blend, under(pixel), colour));
        }
    }
}

void paint_tinted(std::vector<std::uint8_t>& framebuffer, const Draw& draw, const Clip& clip, d2d::palette::Blender* blender) {
    const auto& palette = *draw.palettes;
    const auto& tint = *draw.tint;
    switch (tint.over) {
        case Tint::Over::flat: {
            const auto [red, green, blue] = tint.corners[0];
            const auto lit = scaled(palette, { red, green, blue, 0xFF });
            paint_mixed(framebuffer, draw, clip, blender, [&](int, int, std::uint8_t index) { return lit[index]; });
            break;
        }
        case Tint::Over::floor: paint_mixed(framebuffer, draw, clip, blender, [&](int x, int y, std::uint8_t index) { return times(palette[index], floor_tint(tint, x, y)); }); break;
        case Tint::Over::wall: paint_mixed(framebuffer, draw, clip, blender, [&](int x, int, std::uint8_t index) { return times(palette[index], wall_tint(tint, x)); }); break;
    }
}

void paint_smooth(std::vector<std::uint8_t>& framebuffer, const Draw& draw, const Clip& clip) {
    if (draw.tint)
        paint_mixed(framebuffer, draw, clip, nullptr, [&](int x, int y, std::uint8_t index) { return times(smoothed(draw, *draw.palettes, x, y, index), tint_at(*draw.tint, x, y)); });
    else if (draw.floor_light)
        paint_mixed(framebuffer, draw, clip, nullptr, [&](int x, int y, std::uint8_t index) { return smoothed(draw, draw.palettes[floor_level(*draw.floor_light, x, y)], x, y, index); });
    else
        paint_mixed(framebuffer, draw, clip, nullptr, [&](int x, int y, std::uint8_t index) { return smoothed(draw, *draw.palettes, x, y, index); });
}

std::array<float, 2> through(const std::array<float, 9>& matrix, float x, float y) {
    const float over = matrix[6] * x + matrix[7] * y + matrix[8];
    return { (matrix[0] * x + matrix[1] * y + matrix[2]) / over, (matrix[3] * x + matrix[4] * y + matrix[5]) / over };
}

// The GPU's way, a pixel at a time: what its picture is checked against, and a frame the GPU failed to paint. Nothing
// plays by this.
void paint_warped(std::vector<std::uint8_t>& framebuffer, const Draw& draw, Rows rows, d2d::palette::Blender* blender) {
    const int screen_w = fb_width(framebuffer);
    const auto box = box_of(draw);
    const auto lit_as = [&](int x, int y, std::uint8_t index, const Warp::Spot& spot) {
        if (draw.slanted) return (*draw.palettes)[0];
        const auto level = draw.floor_light ? floor_level(*draw.floor_light, x, y) : draw.wall_light ? wall_level(*draw.wall_light, x) : std::size_t(0);
        const auto& palette = draw.palettes[level];
        const auto colour = draw.smooth && draw.mix == Mix::opaque ? smoothed(draw, palette, x, y, index, spot.within_x, spot.within_y) : palette[index];
        return draw.tint ? times(colour, tint_at(*draw.tint, x, y)) : colour;
    };
    for (int pixel_y = std::max({ box.top, rows.begin, 0 }); pixel_y < std::min({ box.bottom, rows.end, fb_height() }); ++pixel_y)
        for (int pixel_x = std::max(box.left, 0); pixel_x < std::min(box.right, screen_w); ++pixel_x) {
            const auto spot = draw.warp->spot_at(pixel_x, pixel_y);
            if (!spot || spot->y >= draw.bottom) continue;
            int cel_x = spot->x - draw.left, cel_y = spot->y - draw.top;
            if (draw.slanted) {
                const int upward = -cel_y;
                if (upward < 0) continue;
                cel_x += upward;
                cel_y = draw.height - 1 - upward * 2;
            }
            if (cel_x < 0 || cel_y < 0 || cel_x >= draw.width || cel_y >= draw.height) continue;
            const auto index = draw.pixels[std::size_t(cel_y) * std::size_t(draw.width) + std::size_t(cel_x)];
            if (index == 0) continue;
            auto* pixel = framebuffer.data() + (std::size_t(pixel_y) * std::size_t(screen_w) + std::size_t(pixel_x)) * 4;
            const auto colour = lit_as(cel_x, cel_y, index, *spot);
            switch (draw.mix) {
                case Mix::opaque: put(pixel, colour); break;
                case Mix::table: put(pixel, d2d::palette::blend(blender, draw.blend, under(pixel), colour)); break;
                case Mix::share: put(pixel, shared(draw.share, under(pixel), colour)); break;
                case Mix::hole: {
                    const int alpha = draw.hole->alpha(pixel_x, pixel_y, draw.alpha);
                    put(pixel, alpha >= 0xFF ? colour : d2d::palette::alpha_blend(under(pixel), colour, alpha));
                    break;
                }
            }
        }
}

void paint_through(std::vector<std::uint8_t>& framebuffer, const Draw& draw, Rows rows, d2d::palette::Blender* blender) {
    if (draw.warp && draw.pixels) { paint_warped(framebuffer, draw, rows, blender); return; }
    if (draw.slanted) { paint_slanted(framebuffer, draw, rows, blender); return; }
    const auto clip = clip_of(draw, fb_width(framebuffer), rows);
    if (!draw.pixels) { paint_box(framebuffer, draw, clip, blender); return; }
    const auto* palettes = draw.palettes;
    if (draw.smooth && draw.mix == Mix::opaque) paint_smooth(framebuffer, draw, clip);
    else if (draw.tint) paint_tinted(framebuffer, draw, clip, blender);
    else if (draw.floor_light)
        paint_mixed(framebuffer, draw, clip, blender, [&, &light = *draw.floor_light](int x, int y, std::uint8_t index) { return palettes[floor_level(light, x, y)][index]; });
    else if (draw.wall_light)
        paint_mixed(framebuffer, draw, clip, blender, [&, &light = *draw.wall_light](int x, int, std::uint8_t index) { return palettes[wall_level(light, x)][index]; });
    else if (draw.mix == Mix::opaque) paint_flat(framebuffer, draw, clip);
    else paint_mixed(framebuffer, draw, clip, blender, [&](int, int, std::uint8_t index) { return (*palettes)[index]; });
}

}  // namespace

d2d::palette::Palette scaled(const d2d::palette::Palette& pal, d2d::palette::Rgba tint) {
    std::array<Rgba, 256> colours{};
    for (std::size_t index = 0; index < colours.size(); ++index) {
        const auto colour = pal[std::uint8_t(index)];
        colours[index] = { std::uint8_t(int(colour.r) * tint.r / 255), std::uint8_t(int(colour.g) * tint.g / 255), std::uint8_t(int(colour.b) * tint.b / 255), colour.a };
    }
    return d2d::palette::Palette(colours);
}

const d2d::palette::Palette& DrawList::keep(const d2d::palette::Palette& pal) {
    auto& copy = kept_[&pal];
    if (!copy || std::memcmp(copy->entries().data(), pal.entries().data(), pal.entries().size_bytes()) != 0) {   // another palette may since stand where this one did
        copy = &palettes.emplace_back(pal);
        kept_.emplace(copy, copy);
    }
    return *kept_[&pal];
}

const d2d::palette::Palette& DrawList::tinted(const d2d::palette::Palette& pal, d2d::palette::Rgba tint) {
    const auto* base = &keep(pal);
    const auto found = std::ranges::find_if(tinted_, [&](const Tinted& each) { return each.base == base && each.tint == tint; });
    if (found != tinted_.end()) return *found->made;
    const auto* made = &palettes.emplace_back(scaled(*base, tint));
    kept_.emplace(made, made);
    tinted_.push_back({ base, tint, made });
    return *made;
}

// FUN_0050abf0 (Glide) and Direct3D's: what each draw mode sets the card to. Mode 6 sets no constant, so it blends by
// the last draw's: half here.
void blend_in_rgb(DrawList& list, std::size_t first) {
    using d2d::palette::Blend;
    const auto constant = [](int alpha) { return Share{ std::uint8_t(255 - alpha), std::uint8_t(alpha), 255 }; };
    for (auto& draw : std::span(list.draws).subspan(first)) {
        if (draw.mix != Mix::table) continue;
        draw.mix = Mix::share;
        switch (draw.blend) {
            case Blend::kAdditive: draw.share = { 1, 1, 1 }; break;
            case Blend::kMultiply: draw.share = { .parts = 255, .how = Share::How::times }; break;
            case Blend::kAlpha25: draw.share = constant(0x40); break;
            case Blend::kAlpha75: draw.share = constant(0xc0); break;
            case Blend::kAlpha50: case Blend::kMaxComponent: draw.share = constant(0x80); break;
        }
    }
}

void DrawList::clear() {
    draws.clear();
    palettes.clear();
    floor_lights.clear();
    wall_lights.clear();
    tints.clear();
    warps.clear();
    holes.clear();
    loose.clear();
    held.clear();
    leaning = nullptr;
    kept_.clear();
    tinted_.clear();
}

Box box_of(const Draw& draw) {
    const int slant = draw.slanted ? (draw.height - 1) / 2 : 0;
    const Box flat{ draw.left - slant, draw.slanted ? draw.top - slant : draw.top, draw.left + draw.width, draw.slanted ? draw.top + 1 : draw.top + draw.height };
    if (!draw.warp) return flat;
    Box out{ INT_MAX, INT_MAX, INT_MIN, INT_MIN };
    for (const auto& plane : std::span(draw.warp->planes).first(std::size_t(draw.warp->count)))
        for (const int flat_x : { std::max(flat.left, plane.left), std::min(flat.right, plane.right) })
            for (const int flat_y : { flat.top, flat.bottom }) {
                const auto [pixel_x, pixel_y] = through(plane.from_flat, float(flat_x), float(flat_y));
                out = { std::min(out.left, int(std::floor(pixel_x)) - 1), std::min(out.top, int(std::floor(pixel_y)) - 1),
                        std::max(out.right, int(std::ceil(pixel_x)) + 1), std::max(out.bottom, int(std::ceil(pixel_y)) + 1) };
            }
    return out;
}

Rows rows_of(const Draw& draw) {
    if (!draw.warp && !draw.slanted) return { draw.top, draw.top + draw.height };
    const auto box = box_of(draw);
    return { box.top, box.bottom };
}

std::optional<std::array<int, 2>> Warp::flat_at(int pixel_x, int pixel_y) const {
    const auto spot = spot_at(pixel_x, pixel_y);
    return spot ? std::optional(std::array{ spot->x, spot->y }) : std::nullopt;
}

std::optional<Warp::Spot> Warp::spot_at(int pixel_x, int pixel_y) const {
    for (const auto& plane : std::span(planes).first(std::size_t(count))) {
        const auto [flat_x, flat_y] = through(plane.to_flat, float(pixel_x) + .5f, float(pixel_y) + .5f);
        const float whole_x = std::floor(flat_x), whole_y = std::floor(flat_y);
        if (int(whole_x) >= plane.left && int(whole_x) < plane.right) return Spot{ int(whole_x), int(whole_y), int((flat_x - whole_x) * 16), int((flat_y - whole_y) * 16) };
    }
    return std::nullopt;
}

int Hole::alpha_at(int distance_sq) const {
    const float fraction = std::clamp((std::sqrt(float(distance_sq)) - float(radius) / 2) / (float(radius) / 2), 0.f, 1.f);
    return 0x40 + int(float(0xff - 0x40) * fraction);
}

int Hole::alpha(int pixel_x, int pixel_y, int base_alpha) const {
    int out = base_alpha;
    for (const auto& [centre_x, centre_y] : centres) {
        const int dx = pixel_x - centre_x, dy = pixel_y - centre_y, distance_sq = dx * dx + dy * dy;
        if (distance_sq >= radius * radius) continue;
        out = std::min(out, alpha_at(distance_sq));
    }
    return out;
}

bool reaches_screen(const Draw& draw, int screen_w) {
    if (draw.warp) {
        const auto box = box_of(draw);
        return box.right > 0 && box.left < screen_w && box.bottom > 0 && box.top < fb_height();
    }
    const auto clip = clip_of(draw, screen_w, {});
    if (clip.x_begin >= clip.x_end) return false;
    for (int y = clip.y_begin; y < clip.y_end; ++y) {
        const auto* row = draw.pixels + std::size_t(y) * std::size_t(draw.width);
        if (std::any_of(row + clip.x_begin, row + clip.x_end, [](std::uint8_t index) { return index != 0; })) return true;
    }
    return false;
}

void paint(std::vector<std::uint8_t>& framebuffer, const Draw& draw, Rows rows) { paint_through(framebuffer, draw, rows, d2d::palette::installed_blender()); }

// A band draws the list in its order, clipped to its rows, so the picture is the same.
void paint(std::vector<std::uint8_t>& framebuffer, const DrawList& list) {
    static const int most_bands = std::clamp(int(std::thread::hardware_concurrency()), 1, 4);
    constexpr std::size_t kWorthThreads = 32;
    const int bands = list.draws.size() < kWorthThreads ? 1 : most_bands;
    auto* const installed = d2d::palette::installed_blender();
    const auto* blenders = installed ? &installed->per_thread(std::size_t(bands)) : nullptr;
    draw_in_bands(bands, [&](int band, Rows rows) {
        auto* const blender = blenders ? (*blenders)[std::size_t(band)].get() : nullptr;
        for (const auto& draw : list.draws) {
            const auto [first, last] = rows_of(draw);
            if (first < rows.end && last > rows.begin) paint_through(framebuffer, draw, rows, blender);
        }
    });
}

void draw_in_bands(int bands, const std::function<void(int band, Rows)>& draw) {
    const int band_height = (fb_height() + bands - 1) / bands;
    const std::function<void(int)> band = [&](int index) { draw(index, { index * band_height, (index + 1) * band_height }); };
    if (bands <= 1) { band(0); return; }
    // Made on the first call and never destroyed: at exit a static pool's
    // destructor would run while its workers still wait on it, and hang.
    struct Pool {
        std::mutex mutex;
        std::condition_variable wake, done;
        const std::function<void(int)>* job = nullptr;
        int jobs = 0;          // this round's bands, the caller's (0) included
        int pending = 0;       // the workers' bands not drawn yet
        std::uint64_t round = 0;
        int workers = 0;
    };
    static Pool& pool = *new Pool;
    std::unique_lock lock(pool.mutex);
    for (; pool.workers < bands - 1; ++pool.workers)
        std::thread([index = pool.workers + 1] {
            std::uint64_t seen = 0;
            std::unique_lock worker_lock(pool.mutex);
            for (;;) {
                pool.wake.wait(worker_lock, [&] { return pool.round != seen; });
                seen = pool.round;
                if (index >= pool.jobs) continue;
                const auto* work = pool.job;
                worker_lock.unlock();
                (*work)(index);
                worker_lock.lock();
                if (--pool.pending == 0) pool.done.notify_one();
            }
        }).detach();
    pool.job = &band;
    pool.jobs = bands;
    pool.pending = bands - 1;
    ++pool.round;
    lock.unlock();
    pool.wake.notify_all();
    band(0);
    lock.lock();
    pool.done.wait(lock, [&] { return pool.pending == 0; });
    pool.job = nullptr;
}

}  // namespace d2d::client
