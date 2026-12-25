// SPDX-License-Identifier: GPL-3.0-or-later
// The GPU renderer: a DrawList painted by one compute pass, the same pixels as draw_list.hpp's paint put
// through the display ramp (docs/design/rendering.md). Pictures, palettes and blend tables stay on the GPU;
// a frame sends its draws.
#pragma once

#include "render/draw_list.hpp"

#include <blend.hpp>

#include <SDL3/SDL_gpu.h>

#include <cstdint>
#include <memory>
#include <optional>
#include <vector>

namespace d2d::client {

// A frame as it was when its copy was asked for.
struct FrameCopy {
    std::vector<std::uint8_t> pixels;                // RGBA
    int width = 0, height = 0;
};

class GpuRenderer {
public:
    // Null when the device takes none of our shader formats or can't make what this needs (logged).
    [[nodiscard]] static std::unique_ptr<GpuRenderer> create(SDL_GPUDevice* device);
    GpuRenderer(const GpuRenderer&) = delete;
    GpuRenderer& operator=(const GpuRenderer&) = delete;
    ~GpuRenderer();

    // Adds painting `list` over black, through `blender`'s tables, to `commands`. The picture, width x height
    // RGBA, is this class's until the next paint; null when it can't be done (logged).
    [[nodiscard]] SDL_GPUTexture* paint(SDL_GPUCommandBuffer* commands, const DrawList& list, int width, int height, d2d::palette::Blender& blender);
    // The last picture, copied back (slow: the GPU has to finish first).
    [[nodiscard]] std::vector<std::uint8_t> read_back();
    // The same without waiting: ask_copy, then asked_copy has it once the GPU is through (one at a time).
    void ask_copy();
    [[nodiscard]] std::optional<FrameCopy> asked_copy();

private:
    struct Parts;
    explicit GpuRenderer(std::unique_ptr<Parts> parts);
    std::unique_ptr<Parts> parts_;
};

}  // namespace d2d::client
