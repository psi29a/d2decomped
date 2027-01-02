// SPDX-License-Identifier: GPL-3.0-or-later
// The item cursor: a left click on an open panel's grid, a body slot or a
// belt box picks up the item there, or puts the held one down.
#pragma once

#include "panels/panels.hpp"
#include "scene.hpp"

#include "render/canvas.hpp"
#include <d2s_items.hpp>
#include <protocol.hpp>
#include <wear.hpp>

#include <optional>
#include <utility>
#include <vector>

namespace d2d::client {

// Which panels are open, for hit-testing.
// shift: held for the click (a Beltable inventory item goes to the belt).
// ctrl: held for the click (with `store` open, a grid item is sold: ctrl_click.hpp).
struct OpenPanels { bool inv = false, stash = false, cube = false, belt_popup = false, expansion = true, shift = false, ctrl = false, store = false; };

// A left click at (mx, my) with the panels in `open`: picks up or puts
// down. Returns whether the click landed on an item spot (so it doesn't
// also walk or toggle the belt).
// A click's item action (the client's side): the command for the World
// (protocol.hpp), and whether the click was the cursor's at all.
// refused: a Ctrl sale of an item no vendor buys, or an item onto a full
// Horadric Cube (the hero's "impossible").
struct CursorClick { bool consumed = false; std::optional<Command> cmd; bool refused = false; };
CursorClick item_cursor_command(const Scene& scene, const std::vector<d2d::d2s::Item>& items, const std::optional<d2d::d2s::Item>& held,
                                int save_cls, const OpenPanels& open, int mouse_x, int mouse_y);

// The grid cell `held`'s top-left goes to with the mouse there (rules::held_cell).
[[nodiscard]] std::pair<int, int> held_grid_cell(const Scene& scene, const Scene::InvLayout& layout, const d2d::d2s::Item& held, int mouse_x, int mouse_y);

// What lights under `held` (FUN_00483c50 the grids, FUN_004844a0 the body, FUN_00497920 the belt). `inventory` is where the
// inventory is drawn. `cell`: the grid cell kept from the last frame, as game.exe's hover keeps it (0x721e4c / 0x721e50): an
// item that would hang over the grid's far edge leaves it, a body slot clears it.
[[nodiscard]] HeldMark held_mark(const Scene& scene, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Item& held, const OpenPanels& open,
                                 const Scene::InvLayout& inventory, const d2d::rules::Wearer& wearer, int required_level, int mouse_x, int mouse_y,
                                 std::pair<int, int>& cell);

// The held item, centred on the cursor (D2 hides the hand while holding).
void draw_held(const Canvas& framebuffer, const Scene& scene, const d2d::d2s::Item& item, int mouse_x, int mouse_y);

}  // namespace d2d::client
