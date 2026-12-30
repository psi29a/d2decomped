// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game log palette font dc6 picture SDL3::SDL3
// test-sources: apps/d2d/render/draw_list.cpp apps/d2d/render/gpu_renderer.cpp
// test-includes: apps/d2d
// The GPU renderer against the CPU one: the same bytes for lists of every kind of draw, on three
// screen widths, over frames that keep some pictures and change others, and past the room the
// pictures start with. Draws leaned back (a Warp) may differ where a pixel falls on two of the
// flat picture's. Skipped where SDL finds no GPU.
#include "common.hpp"
#include "render/draw_list.hpp"
#include "render/gpu_renderer.hpp"

#include <blend.hpp>
#include <palette.hpp>
#include <picture.hpp>

#include <SDL3/SDL_error.h>
#include <SDL3/SDL_gpu.h>
#include <SDL3/SDL_hints.h>
#include <SDL3/SDL_init.h>

#include <algorithm>
#include <array>
#include <cassert>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <random>
#include <vector>

using namespace d2d::client;
using d2d::palette::Palette;
using d2d::palette::Rgba;

namespace {

constexpr int kSkipped = 77;

struct Random {
    std::mt19937 engine{ 0x2d2d };
    int below(int bound) { return int(engine() % unsigned(bound)); }
};

struct Cel {
    int width = 0, height = 0;
    std::vector<std::uint8_t> pixels;
    d2d::picture::Id picture;
};

Palette random_palette(Random& random) {
    std::array<Rgba, 256> colours{};
    for (auto& colour : colours) colour = { std::uint8_t(random.below(256)), std::uint8_t(random.below(256)), std::uint8_t(random.below(256)), std::uint8_t(random.below(256)) };
    colours[200] = colours[7];                                    // one colour twice: a blend finds the lower
    return Palette(colours);
}

Cel random_cel(Random& random, int width, int height) {
    Cel cel{ .width = width, .height = height, .pixels = std::vector<std::uint8_t>(std::size_t(width) * std::size_t(height)), .picture = {} };
    for (auto& index : cel.pixels) index = random.below(4) ? std::uint8_t(random.below(256)) : std::uint8_t(0);
    return cel;
}

DrawList random_list(Random& random, const std::vector<Cel>& cels, const std::array<Palette, 32>& levels, int width) {
    DrawList list;
    list.holes.push_back({ { { width / 3, 200 }, { width / 2, 400 } }, 70 });
    for (int count = 0; count < 900; ++count) {
        const auto& cel = cels[std::size_t(random.below(int(cels.size())))];
        Draw draw{ .pixels = cel.pixels.data(), .picture = cel.picture.number, .width = cel.width, .height = cel.height,
                   .left = random.below(width + 200) - 100, .top = random.below(800) - 100, .palettes = levels.data() };
        if (random.below(4) == 0) draw.bottom = random.below(700) - 50;
        if (const int light = cel.width <= 160 ? random.below(3) : 0; light == 1) {   // a tile is 160 wide
            auto& floor = list.floor_lights.emplace_back();
            for (auto& block : floor.blocks) block = { random.below(2) == 0, random.below(32), random.below(256), random.below(256), random.below(256), random.below(256) };
            floor.y_shift = random.below(64);
            draw.floor_light = &floor;
        } else if (light == 2) {
            auto& wall = list.wall_lights.emplace_back();
            for (auto& at_edge : wall.lights) at_edge = random.below(256);
            draw.wall_light = &wall;
        }
        if (random.below(3) == 0) {
            draw.mix = std::array{ Mix::table, Mix::hole, Mix::share }[std::size_t(random.below(3))];
            draw.blend = d2d::palette::Blend(random.below(6));
            draw.hole = &list.holes.front();
            if (draw.mix == Mix::hole) draw.alpha = 0x80 + random.below(0x80);
            draw.slanted = draw.mix == Mix::table && random.below(2) == 0;
            if (draw.slanted && random.below(3) == 0) draw.mix = Mix::opaque;   // Blended Shadows off
            draw.share = { std::uint8_t(random.below(5)), std::uint8_t(random.below(5)), std::uint8_t(1 + random.below(5)), Share::How(random.below(4)) };
        }
        if (draw.mix == Mix::share) { draw.floor_light = nullptr; draw.wall_light = nullptr; }
        if (!draw.floor_light && !draw.wall_light && !draw.slanted) {
            if (random.below(3) == 0) { draw.clip_left = random.below(width); draw.clip_right = draw.clip_left + random.below(300); draw.clip_top = random.below(500); }
            if (draw.mix != Mix::hole && random.below(3) == 0) {
                draw.pixels = nullptr;                             // a box
                draw.colour = { std::uint8_t(random.below(256)), std::uint8_t(random.below(256)), std::uint8_t(random.below(256)), std::uint8_t(random.below(256)) };
            } else if (cel.pixels.size() < 0x8000 && random.below(8) == 0) draw.picture = 0;   // sent with the frame
        }
        if (draw.pixels && draw.mix != Mix::table && !draw.slanted && random.below(3) == 0) {   // coloured light in place of the other
            draw.floor_light = nullptr;
            draw.wall_light = nullptr;
            auto& tint = list.tints.emplace_back(Tint{ .over = cel.width <= 160 && draw.clip_right == INT_MAX ? Tint::Over(random.below(3)) : Tint::Over::flat, .y_shift = random.below(64) });
            for (auto& corner : tint.corners) corner = { std::uint8_t(random.below(256)), std::uint8_t(random.below(256)), std::uint8_t(random.below(256)) };
            draw.tint = &tint;
        }
        draw.smooth = draw.pixels && draw.mix == Mix::opaque && !draw.slanted && !draw.wall_light && draw.clip_right == INT_MAX && random.below(3) == 0;
        list.draws.push_back(draw);
    }
    if (random.below(2) == 0) {
        for (auto& draw : list.draws)
            if (draw.mix == Mix::table) { draw.floor_light = nullptr; draw.wall_light = nullptr; }   // coloured light has neither
        blend_in_rgb(list, list.draws.size() / 2);
    }
    return list;
}

// Every draw leaned back, some across two planes that meet on a column.
void lean(Random& random, DrawList& list, int width) {
    for (auto& draw : list.draws) {
        if (!draw.pixels || random.below(5) == 0) continue;
        auto& warp = list.warps.emplace_back();
        warp.count = 1 + random.below(3);
        const float size = .8f + float(random.below(40)) / 100, tilt = float(random.below(60)) / 100000;
        for (int index = 0; index < warp.count; ++index) {
            auto& plane = warp.planes[std::size_t(index)];
            if (index > 0) plane.left = warp.planes[std::size_t(index - 1)].right = draw.left + 20 * index;
            // x = size (flat x - middle) / over + middle, y = size flat y / over; over = 1 - tilt flat y.
            const float middle = float(width) / 2;
            plane.from_flat = { size, -tilt * middle, middle * (1 - size), 0, size, 0, 0, -tilt, 1 };
            plane.to_flat = { 1 / size, tilt * middle / size, -middle * (1 - size) / size, 0, 1 / size, 0, 0, tilt / size, 1 };
        }
        draw.warp = &warp;
    }
}

std::vector<std::uint8_t> on_gpu(SDL_GPUDevice* device, GpuRenderer& renderer, const DrawList& list, int width, d2d::palette::Blender& blender) {
    auto* commands = SDL_AcquireGPUCommandBuffer(device);
    const auto* picture = renderer.paint(commands, list, width, int(kScreenHeight), blender);
    const bool submitted = SDL_SubmitGPUCommandBuffer(commands);
    assert(picture && submitted);
    return renderer.read_back();
}

std::vector<std::uint8_t> on_cpu(const DrawList& list, int width) {
    std::vector<std::uint8_t> frame(std::size_t(width) * kScreenHeight * 4);
    for (std::size_t alpha = 3; alpha < frame.size(); alpha += 4) frame[alpha] = 0xFF;
    paint(frame, list);
    Palette::ramp_rgba(frame);
    return frame;
}

}  // namespace

int main() try {
    // No monitor on the desktop: the test opens no window, so SDL's offscreen driver does, on the same GPU.
    const bool video = SDL_Init(SDL_INIT_VIDEO) || (SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "offscreen") && SDL_Init(SDL_INIT_VIDEO));
    SDL_GPUDevice* device = video ? SDL_CreateGPUDevice(SDL_GPU_SHADERFORMAT_SPIRV | SDL_GPU_SHADERFORMAT_DXIL | SDL_GPU_SHADERFORMAT_MSL, true, nullptr) : nullptr;
    if (!device) { std::printf("SKIP: no GPU device (%s)\n", SDL_GetError()); return kSkipped; }
    Palette::set_ramp(135, 80);
    {
        Random random;
        std::array<Palette, 32> levels;
        for (auto& level : levels) level = random_palette(random);
        std::vector<Cel> cels;
        for (int count = 0; count < 40; ++count) cels.push_back(random_cel(random, 1 + random.below(160), 1 + random.below(128)));

        const auto renderer = GpuRenderer::create(device);
        assert(renderer);
        for (int act = 0; act < 2; ++act) {                       // another act: other tables, so other indices
            std::vector<std::byte> bytes(d2d::palette::Pl2::kFileSize);
            for (auto& byte : bytes) byte = std::byte(random.below(256));
            const d2d::palette::Pl2 tables(bytes);
            d2d::palette::Blender blender(tables);
            d2d::palette::installed_blender() = &blender;
            for (const int width : { 800, 1067, 1400, 1400, 800 }) {
                const auto list = random_list(random, cels, levels, width);
                const auto shown = on_gpu(device, *renderer, list, width, blender), wanted = on_cpu(list, width);
                std::size_t wrong = 0;
                for (std::size_t at = 0; at < wanted.size(); at += 4) wrong += !std::equal(&wanted[at], &wanted[at] + 4, &shown[at]);
                if (wrong) std::fprintf(stderr, "act %d, %d wide: %zu pixels differ\n", act, width, wrong);
                assert(wrong == 0);
                cels[std::size_t(random.below(40))] = random_cel(random, 90, 60);
                levels[std::size_t(random.below(32))] = random_palette(random);
            }
            {
                auto list = random_list(random, cels, levels, 800);
                lean(random, list, 800);
                const auto shown = on_gpu(device, *renderer, list, 800, blender), wanted = on_cpu(list, 800);
                std::size_t wrong = 0;
                for (std::size_t at = 0; at < wanted.size(); at += 4) wrong += !std::equal(&wanted[at], &wanted[at] + 4, &shown[at]);
                std::printf("leaned back: %zu of %zu pixels differ\n", wrong, wanted.size() / 4);
                assert(wrong < wanted.size() / 4 / 200);
            }
            // A copy asked for keeps its own frame's size, whatever is painted before it's taken.
            {
                const auto small = random_list(random, cels, levels, 800), wide = random_list(random, cels, levels, 1200);
                const auto shown = on_gpu(device, *renderer, small, 800, blender);
                renderer->ask_copy();
                auto* commands = SDL_AcquireGPUCommandBuffer(device);
                const auto* picture = renderer->paint(commands, wide, 1200, int(kScreenHeight), blender);
                const bool submitted = SDL_SubmitGPUCommandBuffer(commands) && SDL_WaitForGPUIdle(device);
                const auto copy = renderer->asked_copy();
                assert(picture && submitted && copy && copy->width == 800 && copy->height == int(kScreenHeight) && copy->pixels == shown);
            }
            // Pictures by the megabyte: more than it starts with, then all of them dropped for others.
            for (int round = 0; round < 3; ++round) {
                std::vector<Cel> large;
                for (int count = 0; count < 22; ++count) large.push_back(random_cel(random, 2048, 1024));
                const auto list = random_list(random, large, levels, 800);
                const auto shown = on_gpu(device, *renderer, list, 800, blender), wanted = on_cpu(list, 800);
                assert(shown == wanted);
            }
            d2d::palette::installed_blender() = nullptr;
        }
    }
    SDL_DestroyGPUDevice(device);
    SDL_Quit();
    std::puts("OK: the GPU paints what the CPU does");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gpu_renderer: %s\n", error.what());
    return 1;
}
