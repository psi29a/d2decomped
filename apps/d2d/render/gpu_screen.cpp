// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/gpu_screen.hpp.
#include "render/gpu_screen.hpp"

#include "render/draw_list.hpp"
#include "render/gpu_renderer.hpp"

#include <blend.hpp>
#include <log.hpp>

#include <SDL3/SDL.h>

#include <algorithm>
#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

// By SDL's driver names, the likeliest first.
constexpr std::string_view kDrivers[] = { "metal", "vulkan", "direct3d12" };

#if SDL_VERSION_ATLEAST(3, 4, 0)
SDL_GPUDevice* hardware_device(const std::string& driver) {
    const SDL_PropertiesID wanted = SDL_CreateProperties();
    SDL_SetStringProperty(wanted, SDL_PROP_GPU_DEVICE_CREATE_NAME_STRING, driver.c_str());
    SDL_SetBooleanProperty(wanted, SDL_PROP_GPU_DEVICE_CREATE_DEBUGMODE_BOOLEAN, false);
    SDL_SetBooleanProperty(wanted, SDL_PROP_GPU_DEVICE_CREATE_SHADERS_SPIRV_BOOLEAN, true);
    SDL_SetBooleanProperty(wanted, SDL_PROP_GPU_DEVICE_CREATE_SHADERS_DXIL_BOOLEAN, true);
    SDL_SetBooleanProperty(wanted, SDL_PROP_GPU_DEVICE_CREATE_SHADERS_MSL_BOOLEAN, true);
    // A driver that runs shaders on the CPU would lose to our own painting.
    SDL_SetBooleanProperty(wanted, SDL_PROP_GPU_DEVICE_CREATE_VULKAN_REQUIRE_HARDWARE_ACCELERATION_BOOLEAN, true);
    SDL_GPUDevice* device = SDL_CreateGPUDeviceWithProperties(wanted);
    SDL_DestroyProperties(wanted);
    return device;
}
#endif

}  // namespace

bool renderer_named(std::string_view name) { return name == kSoftware || std::ranges::contains(kDrivers, name); }

std::vector<std::string> usable_renderers() {
    std::vector<std::string> usable{ std::string(kSoftware) };
#if SDL_VERSION_ATLEAST(3, 4, 0)
    if (!SDL_InitSubSystem(SDL_INIT_VIDEO)) return usable;       // Vulkan's found through it
    for (const auto driver : kDrivers)
        if (SDL_GPUDevice* device = hardware_device(std::string(driver))) {
            usable.emplace_back(driver);
            SDL_DestroyGPUDevice(device);
        }
    SDL_QuitSubSystem(SDL_INIT_VIDEO);
#endif
    return usable;
}

struct GpuScreen::Parts {
    SDL_GPUDevice* device = nullptr;
    SDL_Renderer* renderer = nullptr;
    std::unique_ptr<GpuRenderer> painter;
    SDL_Texture* shown = nullptr;                    // `picture` as SDL's renderer sees it
    SDL_GPUTexture* picture = nullptr;
    int width = 0, height = 0;

    Parts() = default;
    Parts(const Parts&) = delete;
    Parts& operator=(const Parts&) = delete;
    ~Parts() {
        SDL_WaitForGPUIdle(device);
        if (shown) SDL_DestroyTexture(shown);
        painter.reset();
        if (renderer) SDL_DestroyRenderer(renderer);
        SDL_DestroyGPUDevice(device);
    }
};

GpuScreen::GpuScreen(std::unique_ptr<Parts> parts) : parts_(std::move(parts)) {}
GpuScreen::~GpuScreen() = default;

std::unique_ptr<GpuScreen> GpuScreen::open(SDL_Window* window, const std::string& driver) {
#if SDL_VERSION_ATLEAST(3, 4, 0)
    SDL_GPUDevice* device = hardware_device(driver);
    if (!device) { d2d::log::warn("renderer {}: {}", driver, SDL_GetError()); return nullptr; }
    auto parts = std::make_unique<Parts>();
    parts->device = device;
    parts->painter = GpuRenderer::create(device);    // it logs why not
    if (!parts->painter) return nullptr;
    parts->renderer = SDL_CreateGPURenderer(device, window);
    if (!parts->renderer) { d2d::log::warn("renderer {}: {}", driver, SDL_GetError()); return nullptr; }
    return std::unique_ptr<GpuScreen>(new GpuScreen(std::move(parts)));
#else
    static_cast<void>(window);
    d2d::log::warn("renderer {}: this d2d was built with an SDL older than 3.4", driver);
    return nullptr;
#endif
}

SDL_Renderer* GpuScreen::renderer() const { return parts_->renderer; }

SDL_Texture* GpuScreen::paint(const DrawList& list, int width, int height, d2d::palette::Blender& blender, SDL_ScaleMode scaling) {
#if SDL_VERSION_ATLEAST(3, 4, 0)
    auto& parts = *parts_;
    // Submitted before SDL's own commands, so painted before they show it.
    SDL_GPUCommandBuffer* commands = SDL_AcquireGPUCommandBuffer(parts.device);
    if (!commands) { d2d::log::error("renderer: {}", SDL_GetError()); return nullptr; }
    SDL_GPUTexture* picture = parts.painter->paint(commands, list, width, height, blender);
    const bool submitted = SDL_SubmitGPUCommandBuffer(commands);
    if (!picture || !submitted) return nullptr;
    if (!parts.shown || picture != parts.picture || width != parts.width || height != parts.height) {
        if (parts.shown) SDL_DestroyTexture(parts.shown);
        const SDL_PropertiesID wanted = SDL_CreateProperties();
        SDL_SetPointerProperty(wanted, SDL_PROP_TEXTURE_CREATE_GPU_TEXTURE_POINTER, picture);
        SDL_SetNumberProperty(wanted, SDL_PROP_TEXTURE_CREATE_FORMAT_NUMBER, SDL_PIXELFORMAT_RGBA32);
        SDL_SetNumberProperty(wanted, SDL_PROP_TEXTURE_CREATE_ACCESS_NUMBER, SDL_TEXTUREACCESS_STATIC);
        SDL_SetNumberProperty(wanted, SDL_PROP_TEXTURE_CREATE_WIDTH_NUMBER, width);
        SDL_SetNumberProperty(wanted, SDL_PROP_TEXTURE_CREATE_HEIGHT_NUMBER, height);
        parts.shown = SDL_CreateTextureWithProperties(parts.renderer, wanted);
        SDL_DestroyProperties(wanted);
        if (!parts.shown) { d2d::log::error("renderer: {}", SDL_GetError()); return nullptr; }
        SDL_SetTextureBlendMode(parts.shown, SDL_BLENDMODE_NONE);
        parts.picture = picture;
        parts.width = width;
        parts.height = height;
    }
    SDL_SetTextureScaleMode(parts.shown, scaling);   // each frame: D2D Options' Scaling changes it with the picture kept
    return parts.shown;
#else
    static_cast<void>(list); static_cast<void>(width); static_cast<void>(height); static_cast<void>(blender); static_cast<void>(scaling);
    return nullptr;
#endif
}

std::vector<std::uint8_t> GpuScreen::read_back() { return parts_->painter->read_back(); }
void GpuScreen::ask_copy() { parts_->painter->ask_copy(); }
std::optional<FrameCopy> GpuScreen::asked_copy() { return parts_->painter->asked_copy(); }

}  // namespace d2d::client
