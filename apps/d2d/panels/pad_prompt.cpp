// SPDX-License-Identifier: GPL-3.0-or-later
#include "panels/pad_prompt.hpp"

#include "common.hpp"
#include "input/pad_glyph.hpp"
#include "screen.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

int prompt_height() { return g_pad_prompts.size > 0 ? 22 : 16; }

pad::PromptLook prompt_look(const Scene& scene, const std::array<std::uint8_t, 3>& tint) {
    const bool large = g_pad_prompts.size > 0 || scene.font_small.line_height() <= 0;
    return { large ? &scene.font : &scene.font_small, scene.act_pal.entries().empty() ? &scene.pal : &scene.act_pal,
             g_pad_prompts.family, prompt_height(), tint, g_pad_prompts.twice };
}

int prompt_width(const Scene& scene, std::string_view prompt) { return pad::measure_prompt(prompt_look(scene), prompt); }

int draw_prompt(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int left, int top, std::string_view prompt,
                const std::array<std::uint8_t, 3>& tint, const pad::HoldRing& ring) {
    return pad::draw_prompt({ framebuffer, fb_width(framebuffer), ui_height() }, prompt_look(scene, tint), left, top, prompt, ring);
}

void draw_prompt_plate(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int centre, int top, std::string_view prompt,
                       const std::array<std::uint8_t, 3>& tint, const pad::HoldRing& ring) {
    if (prompt.empty()) return;
    const int width = prompt_width(scene, prompt);
    const int left = std::max(8, std::min(centre - width / 2, fb_width(framebuffer) - width - 8));
    darken_box(framebuffer, left - 8, top - 3, width + 16, prompt_height() + 6);
    draw_prompt(framebuffer, scene, left, top, prompt, tint, ring);
}

void draw_prompt_bar(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int bottom, std::span<const std::string> prompts, const pad::HoldRing& ring) {
    static constexpr int kGap = 16;
    const int most = fb_width(framebuffer) - 32;
    std::vector<std::vector<const std::string*>> rows(1);
    std::vector<int> widths(1, 0);
    for (const auto& prompt : prompts) {
        const int width = prompt_width(scene, prompt);
        if (!rows.back().empty() && widths.back() + kGap + width > most) {
            rows.emplace_back();
            widths.push_back(0);
        }
        widths.back() += (rows.back().empty() ? 0 : kGap) + width;
        rows.back().push_back(&prompt);
    }
    if (rows.front().empty()) return;
    const int pitch = prompt_height() + 4;
    int top = bottom - pitch * int(rows.size());
    for (std::size_t row = 0; row < rows.size(); ++row, top += pitch) {
        int left = (fb_width(framebuffer) - widths[row]) / 2;
        darken_box(framebuffer, left - 8, top - 2, widths[row] + 16, pitch);
        for (const auto* prompt : rows[row]) left = draw_prompt(framebuffer, scene, left, top, *prompt, kPromptGold, ring) + kGap;
    }
}

void draw_frame(std::vector<std::uint8_t>& framebuffer, int left, int top, int width, int height, const std::array<std::uint8_t, 3>& tint) {
    const int row_width = fb_width(framebuffer);
    for (int y = std::max(top - 1, 0); y < std::min(top + height + 1, ui_height()); ++y)
        for (int x = std::max(left - 1, 0); x < std::min(left + width + 1, row_width); ++x) {
            const int depth = std::min({ x - left, left + width - 1 - x, y - top, top + height - 1 - y });
            if (depth > 2) continue;
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4];
            const bool bright = depth == 0 || depth == 1;
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = bright ? tint[channel] : std::uint8_t(0);
        }
}

void darken_box(std::vector<std::uint8_t>& framebuffer, int left, int top, int width, int height, int kept) {
    const int row_width = fb_width(framebuffer);
    for (int y = std::max(top, 0); y < std::min(top + height, ui_height()); ++y)
        for (int x = std::max(left, 0); x < std::min(left + width, row_width); ++x) {
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4];
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t(int(pixel[channel]) * kept / 4);
        }
}

}  // namespace d2d::client
