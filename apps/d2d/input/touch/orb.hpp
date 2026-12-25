// SPDX-License-Identifier: GPL-3.0-or-later
// Small nearest-neighbour compositor for the native indexed HP / MP globes.
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

namespace d2d::client::touch {

struct OrbFrame {
    std::span<const std::uint8_t> pixels;
    int width = 0;
    int height = 0;
};

// A globe's two pictures, diameter x diameter palette indices each, 0 see-through.
struct OrbLayers {
    std::vector<std::uint8_t> preview;                // drawn first, a quarter seen
    std::vector<std::uint8_t> whole;                  // the liquid under the glass
};

// A native globe scaled to `diameter`. Row counts are in source-frame pixels, by the native HUD's
// rules (globe_preview_rows and the living-life minimum).
inline OrbLayers indexed_orb(int diameter, OrbFrame fill, int fill_rows, OrbFrame preview, int preview_rows, OrbFrame glass) {
    const auto usable = [](const OrbFrame& frame) {
        return frame.width > 0 && frame.height > 0 && frame.pixels.size() >= std::size_t(frame.width) * std::size_t(frame.height);
    };
    if (diameter <= 0 || !usable(fill) || !usable(glass)) return {};
    fill_rows = std::clamp(fill_rows, 0, fill.height);
    preview_rows = std::clamp(preview_rows, fill_rows, fill.height);
    const auto size = std::size_t(diameter) * std::size_t(diameter);
    OrbLayers out{ std::vector<std::uint8_t>(usable(preview) && preview_rows > fill_rows ? size : 0), std::vector<std::uint8_t>(size) };
    for (int y = 0; y < diameter; ++y)
        for (int x = 0; x < diameter; ++x) {
            const auto index_in = [&](const OrbFrame& frame) {
                return frame.pixels[std::size_t(y * frame.height / diameter) * std::size_t(frame.width) + std::size_t(x * frame.width / diameter)];
            };
            const auto place = std::size_t(y) * std::size_t(diameter) + std::size_t(x);
            const int fill_y = y * fill.height / diameter;   // the source's final rows are the bottom of the liquid
            if (fill_y >= fill.height - fill_rows) out.whole[place] = index_in(fill);
            else if (!out.preview.empty() && fill_y >= fill.height - preview_rows) out.preview[place] = index_in(preview);
            if (const auto index = index_in(glass)) out.whole[place] = index;
        }
    return out;
}

} // namespace d2d::client::touch
