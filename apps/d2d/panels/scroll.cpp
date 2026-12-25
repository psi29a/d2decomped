// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for panels/scroll.hpp.
#include "panels/scroll.hpp"

#include "common.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <dc6.hpp>
#include <palette.hpp>
#include <stone_scroll.hpp>

#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::client {

namespace {


}  // namespace

bool ScrollPanel::input(const Mouse& mouse) {
    if (!open || !mouse.press_this_frame || mouse.y >= ui_height() - 0x30 || mouse.x >= ui_width() / 2) return false;
    open = false;
    return true;
}

bool ScrollPanel::draw(const Canvas& framebuffer, const Scene& scene, std::uint32_t now_ms) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    // FUN_004f6480 by the frame's bottom-left, moved by its offsets (scroin's
    // top pieces sit 115 up, scroin3's glows left of their spot); draw modes
    // 0 / 1 / 2 a quarter, half, three quarters seen, 3 added, 5 whole
    // (deviations.md 1: the blends in RGB).
    const auto cel = [&](const d2d::dc6::Sprite& sprite, int frame, int left, int bottom, int mode) {
        if (frame < 0 || std::uint32_t(frame) >= sprite.frames_per_direction()) return;
        const auto& image = sprite.frame(0, std::uint32_t(frame));
        const Share share = mode == 3 ? Share{} : mode < 3 ? Share{ std::uint8_t(3 - mode), std::uint8_t(mode + 1), 4 } : kOver;
        framebuffer.picture(image, pal, left + image.offset_x, bottom + image.offset_y - int(image.height), share);
    };
    // FUN_0049fa10: black under it (FUN_004f6300 mode 5), scroin's four
    // pieces, buysellbtn's close button (frame 10).
    framebuffer.box(panel_dx(), ui_height() - panel_dy() - 0xe0, ui_width() / 2, ui_height() - 0x30, {});
    for (int piece = 0; piece < 4; ++piece)
        cel(scene.scroll, piece, panel_dx() + (piece & 1) * 0x100, ui_height() - panel_dy() - (piece < 2 ? 0x6d : 0x31), 5);
    cel(scene.store_buttons, 10, panel_dx() + 0x115, ui_height() - panel_dy() - 0x3d, 5);
    if (!deciphered || !order) return false;
    clock.draw(now_ms);
    bool sound = false;
    for (std::size_t place = 0; place < order->size(); ++place) {
        const auto symbol = d2d::rules::stone_symbol(*order, place, clock.steps);
        if (!symbol) continue;
        sound = sound || symbol->sound;
        cel(scene.scroll_symbols, symbol->place, panel_dx() + symbol->x, symbol->bottom + panel_dy(), symbol->mode);
        cel(scene.scroll_glow, symbol->glow_frame, panel_dx() + symbol->glow_x, symbol->glow_bottom + panel_dy(), 3);
    }
    return sound;
}

}  // namespace d2d::client
