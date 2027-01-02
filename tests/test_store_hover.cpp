// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game
// test-sources: apps/d2d/common.cpp apps/d2d/items/items.cpp apps/d2d/panels/panels.cpp apps/d2d/panels/store.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
// test-includes: apps/d2d
// A stock item's hover text kept for the frame's late draw (KeptHover): over the item as FUN_0048dd90 has it, its
// bottom on the item's top (0x721e40), or under it (0x721e48) with no room above; and whether it would lie over a
// menu's box. Made-up item and no font: the places alone.
#include "common.hpp"
#include "input/pad_glyph.hpp"
#include "items/items.hpp"
#include "panels/pad_prompt.hpp"
#include "panels/panels.hpp"
#include "panels/store.hpp"
#include "render/canvas.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <d2s_items.hpp>
#include <dc6.hpp>
#include <vendor.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <vector>

// What the other panels of panels.cpp call, in files that need the window and the sound: no picture, and none drawn here.
namespace d2d::client {
const d2d::dc6::Sprite* Scene::item_sprite(const d2d::d2s::Item& /*item*/) const { return nullptr; }
int fitting_size(const Scene& /*scene*/, std::string_view /*text*/, int /*width*/, int /*height*/) { return 0; }
int prompt_height(int /*size*/) { return 0; }
int prompt_width(const Scene& /*scene*/, std::string_view /*text*/, int /*size*/) { return 0; }
int draw_prompt(const Canvas& /*framebuffer*/, const Scene& /*scene*/, int /*x*/, int /*y*/, std::string_view /*text*/,
                const std::array<std::uint8_t, 3>& /*color*/, const pad::HoldRing& /*ring*/, int /*size*/) { return 0; }
void draw_quest_replay(const Canvas& /*framebuffer*/, const Scene& /*scene*/, const Speech& /*speech*/, std::uint32_t /*now_ms*/) {}
}   // namespace d2d::client

using namespace d2d::client;

// Where the kept text goes for an item in the grid's row `row`, and what it covers.
int main() try {
    Scene scene;
    scene.rules.item_info["big"].width = scene.rules.item_info["big"].height = 2;
    scene.rules.item_base["big"];
    std::vector<std::uint8_t> pixels(std::size_t(kScreenWidth) * kScreenHeight * 4);
    for (const int row : { 0, 5 }) {
        d2d::rules::Store store;
        store.npc = 1;
        auto& item = store.tabs[0].emplace_back();
        item.code = "big";
        item.row = row;
        const auto box = grid_rect(scene, store_grid(), item);
        KeptHover kept;
        draw_store(pixels, scene, store, box[0] + 1, box[1] + 1, nullptr, nullptr, panel_dx(), &kept);
        assert(!kept.lines.empty());
        assert(kept.bottom == box[1] && kept.top == box[1] + box[3]);
        const auto text = hover_text_box(scene, kept.lines, kept.left, kept.right, kept.top, kept.bottom);
        assert(text[3] <= box[1] + 2);
        // A menu's box over the item covers the text only where the two meet, wherever the pointer is.
        assert(kept_hover_covers(scene, kept, { text[0] - 20, text[1] - 20, text[0] + 1, text[1] + 1 }));
        assert(!kept_hover_covers(scene, kept, { text[0] - 20, text[1] - 20, text[0], text[3] }));
        assert(!kept_hover_covers(scene, kept, { text[0], text[3], text[2], text[3] + 20 }));
    }
    assert(!kept_hover_covers(scene, {}, { 0, 0, kScreenWidth, kScreenHeight }));
    std::puts("OK: a stock item's hover text");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_store_hover: %s\n", error.what());
    return 1;
}
