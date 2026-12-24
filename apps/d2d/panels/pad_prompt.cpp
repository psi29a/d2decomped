// SPDX-License-Identifier: GPL-3.0-or-later
#include "panels/pad_prompt.hpp"

#include "common.hpp"
#include "input/pad_glyph.hpp"
#include "input/pad_text.hpp"
#include "screen.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {
int chosen(int size) { return std::clamp(size < 0 ? g_pad_prompts.size : size, 0, pad::kTextSizes - 1); }
}  // namespace

int prompt_height(int size) { return std::array{ 16, 22, 28 }[std::size_t(chosen(size))]; }

pad::PromptLook prompt_look(const Scene& scene, const std::array<std::uint8_t, 3>& tint, int size) {
    const int level = chosen(size);
    // The small font's own style, larger: Font16 and Font24 are capitals, thin on a button.
    const auto* wanted = level == 2 ? &scene.font_formal12 : level == 1 ? &scene.font_formal11 : &scene.font_small;
    const auto* font = wanted->line_height() > 0 ? wanted : &scene.font;
    return { font, scene.act_pal.entries().empty() ? &scene.pal : &scene.act_pal, g_pad_prompts.family, prompt_height(level), tint, font == &scene.font_formal12 ? 8 : 0, g_pad_prompts.twice };
}

int prompt_width(const Scene& scene, std::string_view prompt, int size) { return pad::measure_prompt(prompt_look(scene, kPromptGold, size), prompt); }

int fitting_size(const Scene& scene, std::string_view prompt, int width, int height) {
    return pad::size_that_fits(g_pad_prompts.size, width, height, [&](int size) { return std::pair{ prompt_width(scene, prompt, size), prompt_height(size) }; });
}

int draw_prompt(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int left, int top, std::string_view prompt,
                const std::array<std::uint8_t, 3>& tint, const pad::HoldRing& ring, int size) {
    return pad::draw_prompt({ framebuffer, fb_width(framebuffer), fb_height() }, prompt_look(scene, tint, size), left, top, prompt, ring);
}

void draw_prompt_within(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::array<int, 4>& box, std::string_view prompt,
                        const std::array<std::uint8_t, 3>& tint) {
    const int size = fitting_size(scene, prompt, box[2], box[3]);
    draw_prompt(framebuffer, scene, box[0] + (box[2] - prompt_width(scene, prompt, size)) / 2, box[1] + (box[3] - prompt_height(size)) / 2, prompt, tint, {}, size);
}

void draw_enlarged(std::vector<std::uint8_t>& framebuffer, const std::array<int, 4>& from, int left, int top, float scale,
                   const std::function<void(std::vector<std::uint8_t>&)>& paint) {
    static std::vector<std::uint8_t> buffer;                  // kept from draw to draw; only the box is cleared
    buffer.resize(framebuffer.size());
    const int row_width = fb_width(framebuffer);
    const auto offset = [&](int x, int y) { return (std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4; };
    const int from_left = std::clamp(from[0], 0, row_width), from_top = std::clamp(from[1], 0, fb_height());
    const int width = std::min(from[2], row_width - from_left), height = std::min(from[3], fb_height() - from_top);
    if (width <= 0 || height <= 0) return;
    for (int y = from_top; y < from_top + height; ++y) std::fill_n(buffer.begin() + std::ptrdiff_t(offset(from_left, y)), std::size_t(width) * 4, std::uint8_t(0));
    paint(buffer);
    // Each pixel between the four it falls among.
    for (int y = std::max(top, 0); y < std::min(top + int(float(height) * scale), fb_height()); ++y) {
        const float down = std::clamp((float(y - top) + .5f) / scale - .5f, 0.f, float(height - 1));
        const int upper = int(down), lower = std::min(upper + 1, height - 1);
        for (int x = std::max(left, 0); x < std::min(left + int(float(width) * scale), row_width); ++x) {
            const float across = std::clamp((float(x - left) + .5f) / scale - .5f, 0.f, float(width - 1));
            const int nearer = int(across), further = std::min(nearer + 1, width - 1);
            const float part_x = across - float(nearer), part_y = down - float(upper);
            auto* pixel = &framebuffer[offset(x, y)];
            for (std::size_t channel = 0; channel < 3; ++channel) {
                const auto at = [&](int column, int row) { return float(buffer[offset(from_left + column, from_top + row) + channel]); };
                const float light = (at(nearer, upper) * (1 - part_x) + at(further, upper) * part_x) * (1 - part_y)
                                  + (at(nearer, lower) * (1 - part_x) + at(further, lower) * part_x) * part_y;
                pixel[channel] = std::max(pixel[channel], std::uint8_t(light));
            }
        }
    }
}

void draw_prompt_plate(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int centre, int top, std::string_view prompt,
                       const std::array<std::uint8_t, 3>& tint, const pad::HoldRing& ring) {
    if (prompt.empty()) return;
    const int size = fitting_size(scene, prompt, fb_width(framebuffer) - 16, fb_height());
    const int width = prompt_width(scene, prompt, size);
    const int left = std::max(8, std::min(centre - width / 2, fb_width(framebuffer) - width - 8));
    darken_box(framebuffer, left - 8, top - 3, width + 16, prompt_height(size) + 6);
    draw_prompt(framebuffer, scene, left, top, prompt, tint, ring, size);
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
    for (int y = std::max(top - 1, 0); y < std::min(top + height + 1, fb_height()); ++y)
        for (int x = std::max(left - 1, 0); x < std::min(left + width + 1, row_width); ++x) {
            const int depth = std::min({ x - left, left + width - 1 - x, y - top, top + height - 1 - y });
            if (depth > 2) continue;
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4];
            const bool bright = depth == 0 || depth == 1;
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = bright ? tint[channel] : std::uint8_t(0);
        }
}

void draw_menu_light(std::vector<std::uint8_t>& framebuffer, const std::array<int, 4>& box) {
    const auto [left, top, width, height] = box;
    const int row_width = fb_width(framebuffer);
    for (int y = std::max(top, 0); y < std::min(top + height, fb_height()); ++y)
        for (int x = std::max(left, 0); x < std::min(left + width, row_width); ++x) {
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4];
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t(std::min(255, int(pixel[channel]) * (channel == 2 ? 5 : 6) / 4));
        }
    draw_frame(framebuffer, left - 2, top - 2, width + 4, height + 4, kPromptFrame);
}

void darken_box(std::vector<std::uint8_t>& framebuffer, int left, int top, int width, int height, int kept) {
    const int row_width = fb_width(framebuffer);
    for (int y = std::max(top, 0); y < std::min(top + height, fb_height()); ++y)
        for (int x = std::max(left, 0); x < std::min(left + width, row_width); ++x) {
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4];
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t(int(pixel[channel]) * kept / 4);
        }
}

}  // namespace d2d::client
