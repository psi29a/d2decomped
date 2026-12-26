// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6 dcc cof
// test-sources: apps/d2d/common.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp apps/d2d/render/object_frames.cpp apps/d2d/render/perspective.cpp apps/d2d/render/tile_blit.cpp apps/d2d/render/hit_flash.cpp apps/d2d/render/item_glow.cpp apps/d2d/render/world_view.cpp apps/d2d/scene/render.cpp
// test-includes: apps/d2d
// The 3D drivers' floors and shadows, on synthetic tiles: only the first group's floors of a FloorFilter level are smoothed
// (FUN_004de730, FUN_004de410), and Blended Shadows off keeps nothing of the ground (FUN_0050cd40).
#include "common.hpp"
#include "render/canvas.hpp"
#include "render/tile_blit.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"

#include <ds1.hpp>
#include <dt1.hpp>
#include <gamedata.hpp>
#include <palette.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <set>
#include <stdexcept>
#include <vector>

namespace {
void check(bool right, const char* what) { if (!right) throw std::runtime_error(what); }
}  // namespace

int main() try {
    using namespace d2d::client;
    d2d::palette::Palette::set_ramp(100, 100);
    Scene scene;
    std::array<d2d::palette::Rgba, 256> colours{};
    colours[1] = { 40, 40, 40, 255 };
    colours[2] = { 200, 200, 200, 255 };
    colours[3] = { 0, 0, 80, 255 };
    std::array<d2d::palette::Palette, 32> palettes;
    palettes.fill(d2d::palette::Palette(colours));
    scene.act_pal = palettes[31];

    d2d::dt1::Tile floor, shadow;
    for (auto* tile : { &floor, &shadow }) { tile->width = 160; tile->height = 80; }
    floor.pixels.resize(std::size_t(160 * 80));
    for (std::size_t at = 0; at < floor.pixels.size(); ++at) floor.pixels[at] = at % 2 ? 1 : 2;   // stripes a pixel wide
    shadow.pixels.assign(std::size_t(160 * 80), 3);
    d2d::game::Level level;
    level.ds1 = d2d::ds1::Map(1, 1, 0, 0);

    Lighting lighting;
    lighting.pal = &palettes;
    lighting.grid.reset(0, 0, 255);
    const auto shown = [&] {
        std::vector<std::uint8_t> frame(std::size_t(kScreenWidth) * kScreenHeight * 4);
        render_world(frame, scene, level, 0, 0, 0, {}, -1, -1, nullptr, &lighting);
        std::set<std::array<int, 3>> found;
        for (std::size_t pixel = 0; pixel < frame.size(); pixel += 4)
            if (frame[pixel + 3]) found.insert({ frame[pixel], frame[pixel + 1], frame[pixel + 2] });
        return found;
    };
    const std::set<std::array<int, 3>> striped{ { 40, 40, 40 }, { 200, 200, 200 } };
    const auto smooth_with = [&](bool toggled, bool filtered, std::uint8_t group) {
        g_smooth_floors = toggled;
        level.floor_filter = filtered;
        level.picks = { { { .layer = 1, .orient = 0, .tile = &floor, .group = group } } };
        const auto found = shown();
        check(!found.empty(), "the floor is drawn");
        return found.contains({ 120, 120, 120 });
    };
    check(smooth_with(true, true, 1), "the first group's floor is smooth");
    check(!smooth_with(true, true, 2), "the second's isn't");
    check(!smooth_with(true, false, 1), "nor a level's without FloorFilter");
    check(!smooth_with(false, true, 1) && shown() == striped, "nor any with the toggle off");

    level.picks = { { { .layer = 1, .orient = 0, .tile = &floor, .group = 2 }, { .layer = 2, .orient = 13, .tile = &shadow } } };
    g_smooth_floors = true;
    check(shown() == std::set<std::array<int, 3>>{ { 9, 9, 70 }, { 49, 49, 109 } }, "three quarters of the shadow, a quarter of the floor");
    g_blended_shadows = false;
    check(shown() == std::set<std::array<int, 3>>{ { 0, 0, 80 } }, "Blended Shadows off: the shadow alone");
    g_smooth_floors = false;
    check(!shown().contains({ 0, 0, 80 }), "the software look doesn't read it");
    std::puts("test_floor_look: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_floor_look: %s\n", error.what());
    return 1;
}
