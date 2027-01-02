// SPDX-License-Identifier: GPL-3.0-or-later
// render_ingame: world + every in-game panel composed per frame.
#pragma once

#include "common.hpp"
#include "panels/panels.hpp"
#include "render/tile_blit.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"
#include "ui.hpp"

#include <d2s_items.hpp>
#include <overlays.hpp>
#include <palette.hpp>
#include <weather.hpp>

#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

// The rain over the world (FUN_00473910 → FUN_00473470): each drop a line
// along the wind, cut where it lands, a landed one a dot; the day's drops
// half see-through. Nothing over the bottom panel (47 pixels).
void draw_rain(const Canvas& framebuffer, const d2d::rules::Rain& rain, const d2d::palette::Palette& pal, int panel_side);
// The fade from black after a warp (rules::WarpFade): `alpha` its byte this frame, 0 nothing; the half
// a side panel leaves as draw_rain's.
void draw_warp_fade(const Canvas& framebuffer, int alpha, const d2d::palette::Palette& pal, int panel_side);

// A one-shot overlay on a level object (FUN_00470390 kind 2: the orifice's
// light_jet, 0x46b100): its Level::npcs index, Overlay.txt row, start.
struct ObjectFlash { int npc = -1; int row = -1; std::uint32_t start = 0; };

void render_ingame(const Canvas& framebuffer,
                   const Scene& scene,
                   const Level& level,
                   int class_idx,
                   const Scene::Appearance& gfx,
                   std::string_view name,
                   bool hardcore,
                   float cam_x,
                   float cam_y,
                   int player_mode,
                   int player_dir,
                   std::uint32_t elapsed_ms,
                   int mouse_x = -1, int mouse_y = -1,
                   std::span<const UnitState> npcs = {},
                   const std::vector<d2d::d2s::Item>* inventory = nullptr,
                   const d2d::d2s::Stats* char_stats = nullptr,
                   const d2d::d2s::Stats* hud_stats = nullptr,
                   const PanelStats* panel = nullptr,
                   std::uint32_t player_mode_ms = 0,
                   const std::vector<d2d::d2s::Item>* belt = nullptr,
                   int* hovered_npc = nullptr,
                   const std::vector<d2d::d2s::Item>* stash = nullptr, bool stash_expansion = true,
                   bool belt_popup = false, int cube_open = 0,   // the Cube: 0 shut, 1 open, 2 Transmute held
                   const NpcMenuState* npc_menu = nullptr, const Speech* speech = nullptr,
                   const Automap* automap = nullptr, const Store* store = nullptr,
                   int stat_pressed = -1,
                   const Npc* merc = nullptr, const UnitState* merc_state = nullptr,
                   const std::string* merc_label = nullptr,
                   std::span<const Unit> extra_units = {}, float player_rate = 1.f,
                   const Lighting* light = nullptr, d2d::rules::Rain* rain = nullptr, bool player_visible = true,
                   const Unit* player_look = nullptr,     // its states' colour shift and overlays
                   bool show_items = false,
                   const Hud& hud = {},             // the HUD's poison tint, run button
                   const Canvas* wide = nullptr,    // widescreen: the world draws here, its centre 800 wide copied to framebuffer
                   std::pair<float, float> player_offset = {},   // the player off the camera's point, cells (local co-op's camera)
                   bool player_spirit = false,                   // the player a ghost (local co-op's dead): pale, see-through
                   std::span<const d2d::rules::OverlayClock> alert_clocks = {},
                   std::span<const ObjectFlash> object_flashes = {},
                   std::string_view weapon_class = {},            // the player's unit's (rules::draw_weapon_class), its composite's
                   std::span<const std::uint32_t> npc_ids = {},   // a joined game's: the host's unit id by Level::npcs index, 0 none
                   std::span<const std::string> object_names = {},   // by Level::npcs index, "" its own
                   std::span<const int> unclickable = {});   // Level::npcs indices the cursor passes over (a quest's S->C 0x5d)

}  // namespace d2d::client
