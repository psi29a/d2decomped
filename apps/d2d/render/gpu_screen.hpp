// SPDX-License-Identifier: GPL-3.0-or-later
// A window whose in-game frames the GPU paints and shows, never copied back (docs/design/rendering.md).
#pragma once

#include "render/draw_list.hpp"
#include "render/gpu_renderer.hpp"

#include <blend.hpp>

#include <SDL3/SDL_gpu.h>
#include <SDL3/SDL_render.h>

#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

inline constexpr std::string_view kSoftware = "software";
// d2d.cfg's `renderer` and --renderer: kSoftware, or one of SDL's GPU drivers this build has shaders for.
[[nodiscard]] bool renderer_named(std::string_view name);
// Those whose device can be made here on graphics hardware, kSoftware first.
[[nodiscard]] std::vector<std::string> usable_renderers();

class GpuScreen {
public:
    // Null when `driver` can't be used here (the reason is logged): the window is still free for another renderer.
    [[nodiscard]] static std::unique_ptr<GpuScreen> open(SDL_Window* window, const std::string& driver);
    GpuScreen(const GpuScreen&) = delete;
    GpuScreen& operator=(const GpuScreen&) = delete;
    ~GpuScreen();

    // SDL's, on the same device: the letterbox, the menus and presenting.
    [[nodiscard]] SDL_Renderer* renderer() const;
    // Paints `list`, through the display ramp, as a texture for renderer(), good until the next call; null when it can't (logged).
    [[nodiscard]] SDL_Texture* paint(const DrawList& list, int width, int height, d2d::palette::Blender& blender, SDL_ScaleMode scaling);
    // The last frame painted, RGBA as shown. This waits for the GPU.
    [[nodiscard]] std::vector<std::uint8_t> read_back();
    // The same without waiting: ask, and it's here some frames on.
    void ask_copy();
    [[nodiscard]] std::optional<FrameCopy> asked_copy();

private:
    struct Parts;
    explicit GpuScreen(std::unique_ptr<Parts> parts);
    std::unique_ptr<Parts> parts_;
};

}  // namespace d2d::client
