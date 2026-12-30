// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/gpu_renderer.hpp: what shaders/world.comp reads, made from a DrawList.
#include "render/gpu_renderer.hpp"

#include "render/draw_list.hpp"
#include "render/shaders/world_shader.hpp"

#include <blend.hpp>
#include <log.hpp>
#include <palette.hpp>

#include <SDL3/SDL_error.h>
#include <SDL3/SDL_gpu.h>

#include <algorithm>
#include <array>
#include <bit>
#include <climits>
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

using d2d::palette::Blender;
using d2d::palette::Palette;

constexpr int kTile = 32;                                     // world.comp's
constexpr std::uint32_t kLitLevels = 32, kPaletteRows = 4096, kPaletteBytes = 256 * 4;
constexpr std::uint32_t kFirstCels = 32U << 20, kMostCels = 128U << 20;   // Vulkan promises a buffer 128 MB
constexpr std::uint32_t kTableBytes = 6 * 65536;
constexpr std::uint32_t kSolid = 12, kSlanted = 16, kSmooth = 256, kTinted = 7U << 5, kLoose = 1U << 31;

// world.comp's Draw.
struct GpuDraw {
    std::int32_t left, top, width;
    std::uint32_t rows;                                       // the height, the picture's own width << 16
    std::uint32_t cel, palette, light, flags;
    [[nodiscard]] int height() const { return int(rows & 0xFFFF); }
};

struct Uniforms {
    std::int32_t width, height, tiles_across, hole;
    std::uint32_t palette, black, ramp = 0, warps = 0;
};

enum Input : std::uint8_t { kCels, kTables, kPalettes, kDraws, kTiles, kLights, kInputs };

// A run of bytes in this frame's upload and where in `input` it goes.
struct Upload {
    Input input;
    std::uint32_t from, to, size;
};

std::uint64_t hash_of(std::span<const d2d::palette::Rgba> colours) {
    std::uint64_t hash = 0xcbf29ce484222325U;
    for (std::size_t at = 0; at + 1 < colours.size(); at += 2) {
        std::uint64_t pair = 0;
        std::memcpy(&pair, &colours[at], sizeof pair);
        hash = (hash ^ pair) * 0x9e3779b97f4a7c15U;
        hash ^= hash >> 32;
    }
    return hash;
}

std::uint32_t colour_word(d2d::palette::Rgba colour, std::uint8_t alpha) {
    return std::uint32_t(colour.r) | std::uint32_t(colour.g) << 8 | std::uint32_t(colour.b) << 16 | std::uint32_t(alpha) << 24;
}

// Entry n: grey n through the display ramp.
Palette ramp_palette() {
    std::array<d2d::palette::Rgba, 256> greys{};
    for (std::size_t level = 0; level < greys.size(); ++level) {
        const auto grey = std::uint8_t(level);
        greys[level] = Palette::ramp({ grey, grey, grey, 0xFF });
    }
    return Palette(greys);
}

}  // namespace

struct GpuRenderer::Parts {
    SDL_GPUDevice* device = nullptr;
    SDL_GPUComputePipeline* pipeline = nullptr;
    std::array<SDL_GPUBuffer*, kInputs> buffers{};
    std::array<std::uint32_t, kInputs> sizes{};
    SDL_GPUTransferBuffer* staging = nullptr;
    std::uint32_t staging_size = 0;
    SDL_GPUTexture* picture = nullptr;
    int width = 0, height = 0;
    SDL_GPUTransferBuffer* copy = nullptr;                     // the picture on its way back
    SDL_GPUFence* copied = nullptr;
    std::uint32_t copy_size = 0;
    int copy_width = 0, copy_height = 0;

    std::unordered_map<std::uint64_t, std::uint32_t> cels;     // a picture's number: its first byte
    std::uint32_t cels_used = 0;
    std::unordered_map<std::uint64_t, std::uint32_t> palettes; // a palette's (or 32's) colours, hashed: its row
    std::uint32_t rows_used = 0;
    std::uint64_t tables = 0;                                  // the Blender's number, 0 for none

    // This frame's, kept for their memory.
    std::vector<std::uint8_t> bytes;
    std::vector<Upload> uploads;
    std::vector<GpuDraw> draws;
    std::vector<Box> boxes;                                    // each draw's, on the screen
    std::unordered_map<const Warp*, std::uint32_t> warps_now;  // its number, from 1
    std::vector<std::uint32_t> tiles, lights;
    Palette ramp;
    std::array<std::unordered_map<const Palette*, std::uint32_t>, 3> rows_now;   // by Row

    Parts() = default;
    Parts(const Parts&) = delete;
    Parts& operator=(const Parts&) = delete;
    ~Parts() {
        SDL_ReleaseGPUFence(device, copied);
        SDL_ReleaseGPUTransferBuffer(device, copy);
        for (auto* buffer : buffers) SDL_ReleaseGPUBuffer(device, buffer);
        SDL_ReleaseGPUTransferBuffer(device, staging);
        SDL_ReleaseGPUTexture(device, picture);
        SDL_ReleaseGPUComputePipeline(device, pipeline);
    }

    bool fit(Input input, std::uint32_t size) {
        if (sizes[input] >= size) return true;
        SDL_ReleaseGPUBuffer(device, buffers[input]);
        const SDL_GPUBufferCreateInfo info{ .usage = SDL_GPU_BUFFERUSAGE_COMPUTE_STORAGE_READ, .size = size, .props = 0 };
        buffers[input] = SDL_CreateGPUBuffer(device, &info);
        sizes[input] = buffers[input] ? size : 0;
        return buffers[input] != nullptr;
    }

    bool fit_picture(int wanted_width, int wanted_height) {
        if (picture && width == wanted_width && height == wanted_height) return true;
        SDL_ReleaseGPUTexture(device, picture);
        SDL_GPUTextureCreateInfo info{};
        info.type = SDL_GPU_TEXTURETYPE_2D;
        info.format = SDL_GPU_TEXTUREFORMAT_R8G8B8A8_UNORM;
        info.usage = SDL_GPU_TEXTUREUSAGE_COMPUTE_STORAGE_WRITE | SDL_GPU_TEXTUREUSAGE_SAMPLER;
        info.width = std::uint32_t(wanted_width);
        info.height = std::uint32_t(wanted_height);
        info.layer_count_or_depth = info.num_levels = 1;
        picture = SDL_CreateGPUTexture(device, &info);
        width = wanted_width;
        height = wanted_height;
        return picture != nullptr;
    }

    // Room in this frame's upload for `size` bytes bound for `input` at `to`.
    std::uint8_t* send(Input input, std::uint32_t destination, std::uint32_t size) {
        const auto from = std::uint32_t(bytes.size());
        bytes.resize(bytes.size() + (size + 3U) / 4U * 4U);
        uploads.push_back({ input, from, destination, (size + 3U) / 4U * 4U });
        return bytes.data() + from;
    }

    std::optional<std::uint32_t> cel_of(const Draw& draw) {
        const auto [found, made] = cels.try_emplace(draw.picture, cels_used);
        if (!made) return found->second;
        const auto size = std::uint32_t(draw.width) * std::uint32_t(draw.height);
        if (cels_used + size + 3U > sizes[kCels]) return std::nullopt;
        std::memcpy(send(kCels, cels_used, size), draw.pixels, size);
        cels_used += (size + 3U) / 4U * 4U;
        return found->second;
    }

    // One palette with the index a blend finds each colour by; the 32 of a light; one with its own alphas.
    enum class Row : std::uint8_t { plain, lit, alpha };
    std::optional<std::uint32_t> row_of(std::span<const Palette> asked_for, Row kind, Blender& blender) {
        const auto [now, asked] = rows_now[std::size_t(kind)].try_emplace(asked_for.data(), 0U);
        if (!asked) return now->second;
        const auto count = std::uint32_t(asked_for.size());
        auto key = std::uint64_t(kind);
        for (const auto& palette : asked_for) key = (key ^ hash_of(palette.entries())) * 0x9e3779b97f4a7c15U;
        const auto [found, made] = palettes.try_emplace(key, rows_used);
        if (made) {
            if (rows_used + count > kPaletteRows) return std::nullopt;
            auto* out = send(kPalettes, rows_used * kPaletteBytes, count * kPaletteBytes);
            for (const auto& palette : asked_for)
                for (const auto& colour : palette.entries()) {
                    const std::array<std::uint8_t, 4> entry{ colour.r, colour.g, colour.b, kind == Row::alpha ? colour.a : blender.index_of(colour) };
                    std::memcpy(out, entry.data(), entry.size());
                    out += entry.size();
                }
            rows_used += count;
        }
        return now->second = found->second;
    }

    // This frame's own picture, its first byte in the lights.
    std::uint32_t loose_cel(const Draw& draw) {
        const auto word = lights.size(), size = std::size_t(draw.width) * std::size_t(draw.height);
        lights.resize(word + (size + 3) / 4);
        std::memcpy(lights.data() + word, draw.pixels, size);
        return std::uint32_t(word * 4);
    }

    // The draw's share, then how the colours lie and those there are.
    std::uint32_t tint_words(const Tint& tint, std::uint32_t share) {
        const auto word = std::uint32_t(lights.size());
        lights.insert(lights.end(), { share, std::uint32_t(tint.over), std::uint32_t(tint.y_shift) });
        const std::size_t count = tint.over == Tint::Over::flat ? 1 : tint.over == Tint::Over::wall ? 6 : tint.corners.size();
        for (const auto& [red, green, blue] : std::span(tint.corners).first(count)) lights.push_back(colour_word({ red, green, blue, 0xFF }, 0));
        return word;
    }

    std::uint32_t floor_light(const FloorLight& light) {
        const auto word = std::uint32_t(lights.size());
        lights.push_back(std::uint32_t(light.y_shift));
        for (const auto& block : light.blocks) {
            lights.push_back(std::uint32_t(block.v0) | std::uint32_t(block.v1) << 8 | std::uint32_t(block.v2) << 16 | std::uint32_t(block.v3) << 24);
            lights.push_back(block.flat ? std::uint32_t(block.level) + 1U : 0U);
        }
        return word;
    }

    // Each warp in turn: its planes' first and last columns, and the way back to the flat picture.
    void warp_words(const DrawList& list, Uniforms& frame) {
        frame.warps = std::uint32_t(lights.size());
        for (const auto& warp : list.warps) {
            warps_now.emplace(&warp, std::uint32_t(warps_now.size() + 1));
            for (std::size_t index = 0; index < warp.planes.size(); ++index) {
                const auto& plane = warp.planes[index];
                const bool real = int(index) < warp.count;
                lights.push_back(std::uint32_t(real ? plane.left : 1));
                lights.push_back(std::uint32_t(real ? plane.right : 0));
                for (const float term : plane.to_flat) lights.push_back(std::bit_cast<std::uint32_t>(term));
            }
        }
    }

    // The centres, then the alpha at each squared distance, so the GPU's square root needn't match ours.
    std::uint32_t hole_words(const Hole& hole) {
        const auto word = std::uint32_t(lights.size());
        lights.push_back(std::uint32_t(hole.centres.size()));
        lights.push_back(std::uint32_t(hole.radius));
        for (const auto& [centre_x, centre_y] : hole.centres) { lights.push_back(std::uint32_t(centre_x)); lights.push_back(std::uint32_t(centre_y)); }
        const auto count = std::size_t(hole.radius) * std::size_t(hole.radius);
        std::vector<std::uint8_t> falloff(count);
        for (std::size_t distance_sq = 0; distance_sq < count; ++distance_sq) falloff[distance_sq] = std::uint8_t(hole.alpha_at(int(distance_sq)));
        const auto first = lights.size();
        lights.resize(first + (count + 3) / 4);
        std::memcpy(lights.data() + first, falloff.data(), count);
        return word;
    }

    // False when a picture or palette found no room.
    bool gather(const DrawList& list, Uniforms& frame, Blender& blender) {
        bytes.clear(); uploads.clear(); draws.clear(); boxes.clear(); warps_now.clear(); lights.clear(); for (auto& rows : rows_now) rows.clear();
        const Hole* hole = nullptr;
        warp_words(list, frame);
        for (const auto& draw : list.draws) {
            const bool lit = draw.floor_light || draw.wall_light;
            const auto box = box_of(draw);
            if (box.top >= std::min(frame.height, draw.warp ? INT_MAX : draw.bottom) || box.bottom <= 0 || box.left >= frame.width || box.right <= 0) continue;
            const bool whole = draw.warp || lit || draw.slanted || draw.smooth || (draw.tint && draw.tint->over != Tint::Over::flat);
            const int skip_x = whole ? 0 : std::max(0, draw.clip_left - draw.left), skip_y = whole ? 0 : std::max(0, draw.clip_top - draw.top);
            const int end_x = whole ? draw.width : std::min(draw.width, std::min(draw.clip_right, frame.width) - draw.left), end_y = whole ? draw.height : std::min(draw.height, std::min(draw.bottom, frame.height) - draw.top);
            if (skip_x >= end_x || skip_y >= end_y) continue;
            const bool solid = !draw.pixels, loose = draw.pixels && draw.picture == 0;
            const bool cover = draw.mix == Mix::share && draw.share.how == Share::How::cover;
            const auto cel = solid ? std::optional(colour_word(draw.colour, cover ? draw.colour.a : blender.index_of(draw.colour))) : loose ? std::optional(loose_cel(draw)) : cel_of(draw);
            const auto row = solid ? std::optional(0U) : row_of({ draw.palettes, lit ? kLitLevels : 1U }, lit ? Row::lit : cover ? Row::alpha : Row::plain, blender);
            if (!cel || !row) return false;
            if (draw.mix == Mix::hole && draw.hole != hole) {
                if (hole) return false;                        // two different holes: none of ours has them
                hole = draw.hole;
                frame.hole = std::int32_t(hole_words(*hole));
            }
            std::uint32_t light = 0;
            if (draw.floor_light) light = floor_light(*draw.floor_light);
            else if (draw.wall_light) {
                light = std::uint32_t(lights.size());
                for (const int level : draw.wall_light->lights) lights.push_back(std::uint32_t(level));
            } else if (draw.mix == Mix::share) light = std::uint32_t(draw.share.keep) | std::uint32_t(draw.share.colour) << 8 | std::uint32_t(draw.share.parts) << 16 | std::uint32_t(draw.share.how) << 24;
            if (draw.tint) light = tint_words(*draw.tint, light);
            const std::uint32_t flags = std::uint32_t(draw.mix) | (draw.floor_light ? 4U : draw.wall_light ? 8U : solid ? kSolid : 0U) | (draw.slanted ? kSlanted : 0U)
                                      | (draw.tint ? kTinted : std::uint32_t(draw.blend) << 5) | (draw.mix != Mix::opaque ? std::uint32_t(draw.alpha) << 8 : draw.smooth && !solid ? kSmooth : 0U) | std::uint32_t(std::clamp(draw.bottom, 0, 0x7FFF)) << 16 | (loose ? kLoose : 0U);
            const auto first = solid ? 0U : std::uint32_t(skip_y) * std::uint32_t(draw.width) + std::uint32_t(skip_x);
            const auto warp = draw.warp ? warps_now.at(draw.warp) << 16 : 0U;
            boxes.push_back(whole ? box : Box{ draw.left + skip_x, draw.top + skip_y, draw.left + end_x, draw.top + end_y });
            draws.push_back({ draw.left + skip_x, draw.top + skip_y, std::int32_t(std::uint32_t(end_x - skip_x) | warp), std::uint32_t(end_y - skip_y) | std::uint32_t(draw.width) << 16, *cel + first, *row, light, flags });
        }
        return true;
    }

    // Each tile's draws, in order.
    void sort_into_tiles(const Uniforms& frame) {
        const int across = frame.tiles_across, down = (frame.height + kTile - 1) / kTile;
        const auto count = std::size_t(across) * std::size_t(down);
        const auto each_tile = [&](const Box& box, auto visit) {
            const int first_x = std::max(0, box.left / kTile), last_x = std::min(across - 1, (box.right - 1) / kTile);
            const int first_y = std::max(0, box.top / kTile), last_y = std::min(down - 1, (box.bottom - 1) / kTile);
            for (int tile_y = first_y; tile_y <= last_y; ++tile_y)
                for (int tile_x = first_x; tile_x <= last_x; ++tile_x) visit(std::size_t(tile_y) * std::size_t(across) + std::size_t(tile_x));
        };
        tiles.assign(count * 2, 0);
        for (const auto& box : boxes) each_tile(box, [&](std::size_t tile) { ++tiles[tile * 2 + 1]; });
        auto next = std::uint32_t(count * 2);
        for (std::size_t tile = 0; tile < count; ++tile) {
            tiles[tile * 2] = next;
            next += std::exchange(tiles[tile * 2 + 1], next);
        }
        tiles.resize(next);
        for (std::uint32_t index = 0; index < boxes.size(); ++index) each_tile(boxes[index], [&](std::size_t tile) { tiles[tiles[tile * 2 + 1]++] = index; });
    }

    bool upload(SDL_GPUCommandBuffer* commands) {
        if (staging_size < bytes.size()) {
            SDL_ReleaseGPUTransferBuffer(device, staging);
            staging_size = std::uint32_t(bytes.size()) * 2;
            const SDL_GPUTransferBufferCreateInfo info{ .usage = SDL_GPU_TRANSFERBUFFERUSAGE_UPLOAD, .size = staging_size, .props = 0 };
            staging = SDL_CreateGPUTransferBuffer(device, &info);
            if (!staging) { staging_size = 0; return false; }
        }
        void* mapped = SDL_MapGPUTransferBuffer(device, staging, true);
        if (!mapped) return false;
        std::memcpy(mapped, bytes.data(), bytes.size());
        SDL_UnmapGPUTransferBuffer(device, staging);
        auto* pass = SDL_BeginGPUCopyPass(commands);
        for (const auto& run : uploads) {
            const SDL_GPUTransferBufferLocation from{ .transfer_buffer = staging, .offset = run.from };
            const SDL_GPUBufferRegion into{ .buffer = buffers[run.input], .offset = run.to, .size = run.size };
            SDL_UploadToGPUBuffer(pass, &from, &into, run.input >= kDraws);   // these are new each frame: no wait for the last frame's
        }
        SDL_EndGPUCopyPass(pass);
        return true;
    }

    // A frame's whole array, for the start of `input`.
    template <class Item>
    bool send_all(Input input, const std::vector<Item>& items) {
        const auto size = std::uint32_t(std::max<std::size_t>(items.size() * sizeof(Item), 16));
        if (size > sizes[input] && !fit(input, size * 2)) return false;
        if (!items.empty()) std::memcpy(send(input, 0, size), items.data(), items.size() * sizeof(Item));
        return true;
    }

    void forget_pictures() {
        cels.clear(); palettes.clear();
        cels_used = rows_used = 0;
        tables = 0;
    }
};

GpuRenderer::GpuRenderer(std::unique_ptr<Parts> parts) : parts_(std::move(parts)) {}
GpuRenderer::~GpuRenderer() = default;

std::unique_ptr<GpuRenderer> GpuRenderer::create(SDL_GPUDevice* device) {
    struct Code { SDL_GPUShaderFormat format; std::span<const std::uint8_t> bytes; const char* entry; };
    const std::array codes{ Code{ SDL_GPU_SHADERFORMAT_SPIRV, world_shader::kSpirv, "main" }, Code{ SDL_GPU_SHADERFORMAT_DXIL, world_shader::kDxil, "main" },
                            Code{ SDL_GPU_SHADERFORMAT_MSL, world_shader::kMsl, "main0" } };   // main is taken in Metal: the converter's name
    const auto formats = SDL_GetGPUShaderFormats(device);
    const auto code = std::ranges::find_if(codes, [&](const Code& each) { return (formats & each.format) != 0; });
    if (code == codes.end()) { d2d::log::error("GPU renderer: the device takes none of our shader formats"); return nullptr; }

    SDL_GPUComputePipelineCreateInfo info{};
    info.code = code->bytes.data();
    info.code_size = code->bytes.size();
    info.entrypoint = code->entry;
    info.format = code->format;
    info.num_readonly_storage_buffers = kInputs;
    info.num_readwrite_storage_textures = info.num_uniform_buffers = 1;
    info.threadcount_x = info.threadcount_y = 8;
    info.threadcount_z = 1;
    auto parts = std::make_unique<Parts>();
    parts->device = device;
    parts->pipeline = SDL_CreateGPUComputePipeline(device, &info);
    if (!parts->pipeline || !parts->fit(kCels, kFirstCels) || !parts->fit(kTables, kTableBytes) || !parts->fit(kPalettes, kPaletteRows * kPaletteBytes)) {
        d2d::log::error("GPU renderer: {}", SDL_GetError());
        return nullptr;
    }
    return std::unique_ptr<GpuRenderer>(new GpuRenderer(std::move(parts)));
}

SDL_GPUTexture* GpuRenderer::paint(SDL_GPUCommandBuffer* commands, const DrawList& list, int width, int height, Blender& blender) {
    auto& parts = *parts_;
    Uniforms frame{ .width = width, .height = height, .tiles_across = (width + kTile - 1) / kTile, .hole = 0, .palette = 0, .black = blender.index_of({ 0, 0, 0, 0xFF }) };
    if (parts.tables != blender.number()) parts.forget_pictures();   // a palette's row holds the old tables' indices
    if (parts.rows_used > kPaletteRows / 2) { parts.palettes.clear(); parts.rows_used = 0; }   // some are a frame's alone
    parts.ramp = ramp_palette();
    for (;;) {
        const bool nothing_kept = parts.cels.empty();
        if (parts.gather(list, frame, blender))
            if (const auto row = parts.row_of({ &blender.palette(), 1 }, Parts::Row::plain, blender), ramp = parts.row_of({ &parts.ramp, 1 }, Parts::Row::plain, blender); row && ramp) {
                frame.palette = *row;
                frame.ramp = *ramp;
                break;
            }
        // Full: start over with what this frame draws, in more room if that alone doesn't fit.
        parts.forget_pictures();
        const auto size = parts.sizes[kCels];
        if (nothing_kept && (size >= kMostCels || !parts.fit(kCels, size * 2))) { d2d::log::error("GPU renderer: a frame's pictures don't fit"); return nullptr; }
    }
    if (parts.tables == 0) {
        auto* out = parts.send(kTables, 0, kTableBytes);
        for (int mode = 0; mode < 6; ++mode)
            for (int under = 0; under < 256; ++under)
                for (int over = 0; over < 256; ++over) *out++ = blender.tables().blend(d2d::palette::Blend(mode), std::uint8_t(under), std::uint8_t(over));
        parts.tables = blender.number();
    }
    parts.sort_into_tiles(frame);
    if (!parts.fit_picture(width, height) || !parts.send_all(kDraws, parts.draws) || !parts.send_all(kTiles, parts.tiles) || !parts.send_all(kLights, parts.lights)
        || !parts.upload(commands)) {
        d2d::log::error("GPU renderer: {}", SDL_GetError());
        return nullptr;
    }
    const SDL_GPUStorageTextureReadWriteBinding out{ .texture = parts.picture, .mip_level = 0, .layer = 0, .cycle = true, .padding1 = 0, .padding2 = 0, .padding3 = 0 };
    auto* pass = SDL_BeginGPUComputePass(commands, &out, 1, nullptr, 0);
    SDL_BindGPUComputePipeline(pass, parts.pipeline);
    SDL_BindGPUComputeStorageBuffers(pass, 0, parts.buffers.data(), kInputs);
    SDL_PushGPUComputeUniformData(commands, 0, &frame, sizeof frame);
    SDL_DispatchGPUCompute(pass, std::uint32_t(width + 7) / 8, std::uint32_t(height + 7) / 8, 1);
    SDL_EndGPUComputePass(pass);
    return parts.picture;
}

void GpuRenderer::ask_copy() {
    auto& parts = *parts_;
    if (parts.copied || !parts.picture) return;
    const auto size = std::uint32_t(parts.width) * std::uint32_t(parts.height) * 4;
    if (parts.copy_size != size) {
        SDL_ReleaseGPUTransferBuffer(parts.device, parts.copy);
        const SDL_GPUTransferBufferCreateInfo info{ .usage = SDL_GPU_TRANSFERBUFFERUSAGE_DOWNLOAD, .size = size, .props = 0 };
        parts.copy = SDL_CreateGPUTransferBuffer(parts.device, &info);
        parts.copy_size = parts.copy ? size : 0;
    }
    auto* commands = parts.copy ? SDL_AcquireGPUCommandBuffer(parts.device) : nullptr;
    if (!commands) return;
    auto* pass = SDL_BeginGPUCopyPass(commands);
    SDL_GPUTextureRegion from{};
    from.texture = parts.picture;
    from.w = std::uint32_t(parts.width);
    from.h = std::uint32_t(parts.height);
    from.d = 1;
    const SDL_GPUTextureTransferInfo into{ .transfer_buffer = parts.copy, .offset = 0, .pixels_per_row = 0, .rows_per_layer = 0 };
    SDL_DownloadFromGPUTexture(pass, &from, &into);
    SDL_EndGPUCopyPass(pass);
    parts.copied = SDL_SubmitGPUCommandBufferAndAcquireFence(commands);
    parts.copy_width = parts.width;
    parts.copy_height = parts.height;
}

std::optional<FrameCopy> GpuRenderer::asked_copy() {
    auto& parts = *parts_;
    if (!parts.copied || !SDL_QueryGPUFence(parts.device, parts.copied)) return std::nullopt;
    SDL_ReleaseGPUFence(parts.device, std::exchange(parts.copied, nullptr));
    const auto* mapped = static_cast<const std::uint8_t*>(SDL_MapGPUTransferBuffer(parts.device, parts.copy, false));
    if (!mapped) return std::nullopt;
    std::optional<FrameCopy> copy(FrameCopy{ .pixels = { mapped, mapped + parts.copy_size }, .width = parts.copy_width, .height = parts.copy_height });
    SDL_UnmapGPUTransferBuffer(parts.device, parts.copy);
    return copy;
}

std::vector<std::uint8_t> GpuRenderer::read_back() {
    auto& parts = *parts_;
    const auto wait = [&] { if (parts.copied) SDL_WaitForGPUFences(parts.device, true, &parts.copied, 1); };
    wait();
    static_cast<void>(asked_copy());                           // an earlier frame's
    ask_copy();
    wait();
    auto copy = asked_copy();
    return copy ? std::move(copy->pixels) : std::vector<std::uint8_t>{};
}

}  // namespace d2d::client
