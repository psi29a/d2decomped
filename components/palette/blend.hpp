// SPDX-License-Identifier: GPL-3.0-or-later
// A screen blend through the installed PL2 tables. game.exe's renderer draws a
// blended pixel as T[screen * 256 + sprite] (FUN_00608110; FUN_004fb1e0 installs
// the act palette's tables, pl2.md): a palette entry. d2d's screen is RGB, so
// the Blender finds each colour's index back: an entry of the palette exactly
// (the lowest index of that colour; a table row depends only on the colour), any
// other the nearest (FUN_00605210, Palette::nearest), cached. With none
// installed, the RGB formulas the tables were built from (palette.hpp).
#pragma once

#include "palette.hpp"

#include <picture.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <unordered_map>
#include <vector>

namespace d2d::palette {

class Blender {
public:
    // The frame holds the palette's own colours (the display ramp goes on as it's shown), so an act
    // palette colour finds its index exactly; two entries of one colour have the same rows (the tables
    // go by colour), so the lower stands for both.
    explicit Blender(const Pl2& pl2) : pl2_(&pl2), base_(pl2.base_palette()) {
        for (int index = 255; index >= 0; --index) indices_[key(base_.entries()[std::size_t(index)])] = std::uint8_t(index);
    }
    // `screen` under `sprite` as the table has it.
    [[nodiscard]] Rgba mix(Blend mode, Rgba screen, Rgba sprite) {
        auto colour = base_.entries()[pl2_->blend(mode, index_of(screen), index_of(sprite))];
        colour.a = 0xFF;
        return colour;
    }
    [[nodiscard]] const Pl2& tables() const noexcept { return *pl2_; }
    [[nodiscard]] std::uint64_t number() const noexcept { return number_.number; }
    // The palette its results are from.
    [[nodiscard]] const Palette& palette() const noexcept { return base_; }
    // A frame has few colours, and a full-screen blend (the warp fade) asks for each many times.
    [[nodiscard]] std::uint8_t index_of(Rgba colour) {
        const std::uint32_t colour_key = key(colour);
        auto& recent = recent_[(colour_key ^ colour_key >> 11) % recent_.size()];
        if (recent.key == colour_key) return recent.index;
        const auto [found, made] = indices_.try_emplace(colour_key, std::uint8_t(0));
        if (made) found->second = base_.nearest(colour.r, colour.g, colour.b);
        recent = { colour_key, found->second };
        return found->second;
    }

    // One of its own for each of `count` threads: a lookup writes the cache, so two can't share one.
    [[nodiscard]] const std::vector<std::unique_ptr<Blender>>& per_thread(std::size_t count) {
        while (per_thread_.size() < count) per_thread_.push_back(std::make_unique<Blender>(*pl2_));
        return per_thread_;
    }

private:
    static std::uint32_t key(Rgba colour) { return std::uint32_t(colour.r) << 16 | std::uint32_t(colour.g) << 8 | colour.b; }
    struct Recent { std::uint32_t key = 0xffffffffU; std::uint8_t index = 0; };   // no colour has that key
    const Pl2* pl2_;
    Palette base_;
    std::unordered_map<std::uint32_t, std::uint8_t> indices_;
    std::array<Recent, 4096> recent_{};
    std::vector<std::unique_ptr<Blender>> per_thread_;
    picture::Id number_;
};

// The blender in use (the act palette's), null for none.
inline Blender*& installed_blender() noexcept {
    static Blender* blender = nullptr;
    return blender;
}

// `screen` under `sprite` in `mode`: through `blender`'s tables, in RGB for null.
inline Rgba blend(Blender* blender, Blend mode, Rgba screen, Rgba sprite) {
    if (blender) return blender->mix(mode, screen, sprite);
    switch (mode) {
        case Blend::kAlpha75: return alpha_blend(screen, sprite, kAlphaThreeQuarters);
        case Blend::kAlpha50: return alpha_blend(screen, sprite, kAlphaHalf);
        case Blend::kAlpha25: return alpha_blend(screen, sprite, kAlphaQuarter);
        case Blend::kAdditive: return additive_blend(screen, sprite);
        case Blend::kMultiply: return multiply_blend(screen, sprite);
        case Blend::kMaxComponent: return max_component_blend(screen, sprite, max_component_weight(sprite));
    }
    return sprite;
}
inline Rgba blend(Blend mode, Rgba screen, Rgba sprite) { return blend(installed_blender(), mode, screen, sprite); }

}  // namespace d2d::palette
