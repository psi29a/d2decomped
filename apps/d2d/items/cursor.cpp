// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for items/cursor.hpp: the item in hand and panel clicks.
#include "items/cursor.hpp"

#include "common.hpp"
#include "items/ctrl_click.hpp"
#include "panels/panels.hpp"
#include "scene.hpp"

#include <d2s_items.hpp>
#include <item_gen.hpp>
#include <wear.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <vector>

namespace d2d::client {

CursorClick item_cursor_command(const Scene& scene, const std::vector<d2d::d2s::Item>& items, const std::optional<d2d::d2s::Item>& held,
                                int save_cls, const OpenPanels& open, int mouse_x, int mouse_y) {
    const auto& tables = scene.rules;
    auto inside = [&](int x, int y, int width, int height) { return mouse_x >= x && mouse_x < x + width && mouse_y >= y && mouse_y < y + height; };
    // Grids: the inventory (panel 1), and the stash (5) or cube (4) on the left.
    struct Grid { const Scene::InvLayout* layout; int panel; };
    std::vector<Grid> grids;
    const auto& inv = scene.layouts().inv_layout[std::size_t(save_cls)];
    if (open.inv) grids.push_back({ &inv, d2d::d2s::item_panel::kInventory });
    if (open.cube) grids.push_back({ &scene.layouts().cube_layout, d2d::d2s::item_panel::kCube });
    else if (open.stash) grids.push_back({ &scene.layouts().stash_layout[open.expansion ? 1 : 0], d2d::d2s::item_panel::kStash });
    for (const auto& [layout, panel] : grids) {
        if (!inside(layout->grid_x, layout->grid_y, layout->cols * layout->box_w, layout->rows * layout->box_h)) continue;
        if (held) {
            // The held item is drawn centred on the cursor: its top-left
            // cell is the one under the cursor, shifted back half its size.
            const auto [width, height] = d2d::rules::item_size(tables, held->code);
            const int col = int(std::floor((float(mouse_x - layout->grid_x) - float((width - 1) * layout->box_w) / 2.f) / float(layout->box_w)));
            const int row = int(std::floor((float(mouse_y - layout->grid_y) - float((height - 1) * layout->box_h) / 2.f) / float(layout->box_h)));
            using Drop = d2d::rules::HeldDrop;
            const auto drop = d2d::rules::held_on_grid(tables, items, *held, panel, layout->cols, layout->rows, col, row, scene.layouts().cube_layout.cols, scene.layouts().cube_layout.rows);
            switch (drop.kind) {
                case Drop::kPlace: return { true, cmd::ToGrid{ panel, col, row } };
                case Drop::kStack: return { true, cmd::Stack{ drop.target } };
                case Drop::kSocket: return { true, cmd::Socket{ drop.target } };
                case Drop::kTome: return { true, cmd::ScrollToBook{ drop.target } };
                case Drop::kCube: return { true, cmd::ToCube{ drop.target } };
                case Drop::kCubeFull: return { .consumed = true, .refused = true };   // FUN_004cb9c0, 0x13: "impossible"
                case Drop::kNone: return { true, {} };
            }
            return { true, {} };
        }
        for (const auto& item : items) {
            if (item.location != d2d::d2s::item_location::kStored || item.panel != panel) continue;
            const auto rect = grid_rect(scene, *layout, item);
            if (!inside(rect[0], rect[1], rect[2], rect[3])) continue;
            // Ctrl, before Shift: sold with a store open, else nothing (ctrl_click.hpp).
            if (open.ctrl)
                switch (ctrl_click::outcome(open.store, d2d::rules::sellable(tables, item))) {
                    case ctrl_click::Outcome::sell: return { true, cmd::Sell{ item.id } };
                    case ctrl_click::Outcome::refused: return { .consumed = true, .refused = true };
                    case ctrl_click::Outcome::none: return { true, {} };
                }
            // Shift: a Beltable inventory item to the belt, the host picks
            // the box; nothing goes into the hand (FUN_0048ffe0, 0x49029d).
            if (open.shift && panel == d2d::d2s::item_panel::kInventory && d2d::rules::beltable(tables, item)) return { true, cmd::AutoBelt{ item.id } };
            return { true, cmd::ToCursor{ item.id } };
        }
        return { true, {} };
    }
    if (open.inv)
        for (int slot = d2d::d2s::body_location::kFirst; slot <= d2d::d2s::body_location::kLast; ++slot) {
            const auto& rect = inv.slots[std::size_t(slot)];
            if (rect[2] <= 0 || !inside(rect[0], rect[1], rect[2], rect[3])) continue;
            if (held)
                for (const auto& item : items)
                    if (item.location == d2d::d2s::item_location::kEquipped && item.slot == slot && d2d::rules::takes_socket(tables, *held, item)) return { true, cmd::Socket{ item.id } };
            if (held) return { true, cmd::ToBody{ slot } };
            for (const auto& item : items)
                if (item.location == d2d::d2s::item_location::kEquipped && item.slot == slot) return { true, cmd::ToCursor{ item.id } };
            if (const int two_hander = d2d::rules::two_hander_beside(tables, items, slot); two_hander >= 0) return { true, cmd::ToCursor{ two_hander } };
            return { true, {} };
        }
    // The I / II tabs: 0x18 px over either hand's box, the cursor empty, an
    // expansion game: the swap (FUN_00486860 -> FUN_0048a730, as W).
    if (open.inv && open.expansion && !held)
        for (const int slot : { d2d::d2s::body_location::kRightArm, d2d::d2s::body_location::kLeftArm }) {
            const auto& rect = inv.slots[std::size_t(slot)];
            if (rect[2] > 0 && mouse_x >= rect[0] && mouse_x <= rect[0] + rect[2] && mouse_y >= rect[1] - 0x18 && mouse_y < rect[1]) return { true, cmd::SwapWeapons{} };
        }
    // Belt boxes: row 1 on the HUD strip, the rest with the popup open.
    const auto& belt = scene.layouts().belts[std::size_t(belt_index(scene, items))];
    for (int box = 0; box < belt.boxes && box < int(belt.box.size()); ++box) {   // 0x4987e0
        if (box > 3 && !open.belt_popup) break;
        const auto& rect = belt.box[std::size_t(box)];
        if (rect[1] <= rect[0] || mouse_x < rect[0] || mouse_x > rect[1] || mouse_y < rect[2] || mouse_y > rect[3]) continue;
        if (held) return { true, cmd::ToBelt{ box } };   // 0x498870
        for (const auto& item : items)
            if (item.location == d2d::d2s::item_location::kBelt && item.column == box) return { true, cmd::ToCursor{ item.id } };
        return {};                                         // empty box: the strip toggles the popup
    }
    return {};
}

void draw_held(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Item& item, int mouse_x, int mouse_y) {
    const auto* spr = scene.item_sprite(item);
    if (!spr || spr->frames_per_direction() == 0) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const auto& frame = spr->frame(0, 0);
    blit_sprite(framebuffer, frame, scene.item_pal(item, pal), mouse_x - int(frame.width) / 2, mouse_y - int(frame.height) / 2);
}

}  // namespace d2d::client
