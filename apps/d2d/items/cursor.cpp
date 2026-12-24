// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for items/cursor.hpp: the item in hand and panel clicks.
#include "items/cursor.hpp"

#include "common.hpp"
#include "items/ctrl_click.hpp"
#include "panels/panels.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include <d2s_items.hpp>
#include <held_cell.hpp>
#include <item_gen.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

// A grid's own pixels: its bottom row is in (row `rows`, which no item fits), and the stash's left column isn't (FUN_00483ab0,
// FUN_00483b40, FUN_00483bf0).
bool on_grid(const Scene::InvLayout& layout, int panel, int mouse_x, int mouse_y) {
    const int left = layout.grid_x + (panel == d2d::d2s::item_panel::kStash ? 1 : 0);
    return mouse_x >= left && mouse_x < layout.grid_x + layout.cols * layout.box_w && mouse_y >= layout.grid_y && mouse_y <= layout.grid_y + layout.rows * layout.box_h;
}

}  // namespace

std::pair<int, int> held_grid_cell(const Scene& scene, const Scene::InvLayout& layout, const d2d::d2s::Item& held, int mouse_x, int mouse_y) {
    const auto [width, height] = d2d::rules::item_size(scene.rules, held.code);
    int art_w = 28 * width, art_h = 28 * height;
    if (const auto* sprite = scene.item_sprite(held); sprite && sprite->frames_per_direction() > 0) {
        art_w = int(sprite->frame(0, 0).width);
        art_h = int(sprite->frame(0, 0).height);
    }
    return { d2d::rules::held_cell(mouse_x - layout.grid_x, layout.box_w, width, layout.cols, art_w),
             d2d::rules::held_cell(mouse_y - layout.grid_y, layout.box_h, height, layout.rows, art_h) };
}

HeldMark held_mark(const Scene& scene, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Item& held, const OpenPanels& open,
                   const Scene::InvLayout& inventory, const d2d::rules::Wearer& wearer, int required_level, int mouse_x, int mouse_y, std::pair<int, int>& cell) {
    namespace panels = d2d::d2s::item_panel;
    const auto& tables = scene.rules;
    HeldMark mark;
    const auto& belt = scene.layouts().belts[std::size_t(belt_index(scene, items))];
    for (int box = 0; box < belt.boxes && box < int(belt.box.size()) && (box < 4 || open.belt_popup); ++box) {
        const auto& edges = belt.box[std::size_t(box)];
        if (edges[1] <= edges[0] || mouse_x < edges[0] || mouse_x > edges[1] || mouse_y < edges[2] || mouse_y > edges[3]) continue;
        const bool empty = std::ranges::none_of(items, [&](const auto& item) { return item.location == d2d::d2s::item_location::kBelt && item.column == box; });
        return { d2d::rules::held_place_on_belt(tables, held, empty), HeldMark::kBelt, { edges[0], edges[2], 0x1d, 0x1d } };
    }
    if (mouse_y >= ui_height() - 0x27) return mark;
    const auto over_grid = [&](const Scene::InvLayout& layout, int panel) {
        if (!on_grid(layout, panel, mouse_x, mouse_y)) return false;
        const auto [width, height] = d2d::rules::item_size(tables, held.code);
        const auto spot = held_grid_cell(scene, layout, held, mouse_x, mouse_y);
        if ((width == 1 || spot.first + width <= layout.cols) && (height == 1 || spot.second + height <= layout.rows)) cell = spot;
        const auto place = d2d::rules::held_place_on_grid(tables, items, held, panel, layout.cols, layout.rows, cell.first, cell.second);
        mark = { place.kind, panel, { layout.grid_x + place.column * layout.box_w, layout.grid_y + place.row * layout.box_h, place.width * layout.box_w, place.height * layout.box_h } };
        return true;
    };
    if (open.inv && over_grid(inventory, panels::kInventory)) return mark;
    if (open.cube && over_grid(scene.layouts().cube_layout, panels::kCube)) return mark;
    if (!open.cube && open.stash && over_grid(scene.layouts().stash_layout[open.expansion ? 1 : 0], panels::kStash)) return mark;
    if (!open.inv) return mark;
    for (int slot = d2d::d2s::body_location::kFirst; slot <= d2d::d2s::body_location::kLast; ++slot) {
        const auto& rect = inventory.slots[std::size_t(slot)];
        if (rect[2] <= 0 || mouse_x < rect[0] || mouse_x > rect[0] + rect[2] || mouse_y < rect[1] || mouse_y > rect[1] + rect[3]) continue;
        cell = { -1, -1 };
        const auto worn = std::ranges::find_if(items, [&](const auto& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot; });
        return { d2d::rules::held_place_on_body(tables, held, worn == items.end() ? nullptr : &*worn, slot, wearer, required_level), panels::kInventory, rect };
    }
    return mark;
}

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
        if (!on_grid(*layout, panel, mouse_x, mouse_y)) continue;
        if (held) {
            const auto [col, row] = held_grid_cell(scene, *layout, *held, mouse_x, mouse_y);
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
            if (rect[2] <= 0 || !inside(rect[0], rect[1], rect[2] + 1, rect[3] + 1)) continue;    // FUN_004873a0: both ends in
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
