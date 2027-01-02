// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for render/world_view.hpp: drawing the world: tiles, walls, units, lights.
#include "render/world_view.hpp"

#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "render/object_frames.hpp"
#include "render/outline.hpp"
#include "render/perspective.hpp"
#include "render/tile_blit.hpp"

#include "common.hpp"
#include "render/hit_flash.hpp"
#include "render/item_glow.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "watchdog.hpp"

#include <ai/units.hpp>
#include <cof.hpp>
#include <combat.hpp>
#include <dc6.hpp>
#include <dt1.hpp>
#include <layer_effect.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <light_colour.hpp>
#include <missiles.hpp>
#include <motion.hpp>
#include <overlays.hpp>
#include <palette.hpp>
#include <picture.hpp>
#include <roof_pops.hpp>
#include <room_tiles.hpp>
#include <rules.hpp>
#include <stars.hpp>
#include <unit_copies.hpp>
#include <weather.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <map>
#include <span>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

// Every palette index as a picture of one pixel (a star).
constexpr auto kEachIndex = [] {
    std::array<std::uint8_t, 256> each{};
    for (std::size_t index = 0; index < each.size(); ++index) each[index] = std::uint8_t(index);
    return each;
}();

// A get-hit's time into its mode, as the client steps its frame at the
// get-hit rate (rules::get_hit_frame: once through, then held; a tick 40 ms).
std::uint32_t get_hit_elapsed(const Unit& unit, std::uint32_t elapsed) {
    if (!unit.get_hit_rate || !unit.anim) return elapsed;
    const int frames = int(unit.anim->frames ? unit.anim->frames : unit.anim->cof_frames);
    const int frame = d2d::rules::get_hit_frame(frames, int(unit.get_hit_rate), int(elapsed / 40u));
    return std::uint32_t(frame) * std::max<std::uint32_t>(unit.anim->ms_per_frame(), 1);
}

// An object's FrameCnt past its COF's frames (the Act 3 magic shrine: 13 in a 1-frame COF):
// game.exe's frame runs on, its DCCs have no cell there (FUN_005feb80), nothing draws, its shadow neither.
// Blank outright: game.exe reads its priority bytes past the frame's row (FUN_004db110), but no layer has
// a cell there (each such object's DCCs end by the COF's last frame), so nothing draws either
// (cof-draw-order.md "A layer shorter than its COF").
d2d::rules::MotionDraw in_air(const Unit& unit, std::uint32_t elapsed_ms) {
    if (unit.missile) {
        auto drawn = d2d::rules::motion_draw(unit.missile_motion, int((elapsed_ms - unit.mode_ms) / 40u));
        drawn.z += unit.missile_z;
        return drawn;
    }
    if (unit.jump.frames == 0 && !unit.missile_motion.none()) return d2d::rules::motion_draw(unit.missile_motion, int((elapsed_ms - unit.motion_since) / 40u));
    if (unit.jump.frames == 0) return {};
    d2d::rules::MotionRecord leap;
    leap.toss = unit.jump;
    return d2d::rules::motion_draw(leap, unit.jump_step);
}

bool past_cof(const Unit& unit, std::uint32_t elapsed) {
    return unit.frames && elapsed / std::max<std::uint32_t>(unit.anim->ms_per_frame(), 1) >= std::uint32_t(unit.anim->cof.frames_per_direction());
}

}  // namespace

std::vector<d2d::rules::UnitCopy> rush_copies(const game::UnitState& unit) {
    switch (unit.rush.kind) {
        case game::Rush::charge: return d2d::rules::charge_copies(unit.rush.way_x, unit.rush.way_y, unit.rush.held);
        case game::Rush::whirl: return d2d::rules::whirl_copies(unit.rush.facing);
        case game::Rush::none: break;
    }
    return {};
}

const d2d::dc6::Frame* flippy_frame(const d2d::dc6::Sprite& sprite, std::uint32_t elapsed) {
    if (sprite.directions() == 0 || sprite.frames_per_direction() == 0) return nullptr;
    return &sprite.frame(0, std::min<std::uint32_t>(elapsed / 40, sprite.frames_per_direction() - 1));
}

std::array<int, 4> composite_bounds(const Scene::PlayerAnim& anim, int dir_want,
                                    std::uint32_t elapsed_ms, int anchor_x, int anchor_y) {
    std::array<int, 4> bounds{ INT32_MAX, INT32_MAX, INT32_MIN, INT32_MIN };
    const auto dirs = anim.cof.directions(), fpd = anim.cof.frames_per_direction();
    if (dirs == 0 || fpd == 0) return bounds;
    const auto dir = cof_direction(dir_want, dirs);
    // 25 ticks/s; each tick advances speed/256 frames.
    const auto ms_per_frame = anim.ms_per_frame();
    const auto frame = std::uint8_t((elapsed_ms / ms_per_frame) % fpd);
    for (std::size_t layer_index = 0; layer_index < anim.dcc.size(); ++layer_index) {
        const auto& spr = anim.layer(layer_index);
        const auto layer_dir = spr.directions() == dirs ? dir : cof_direction(dir_want, spr.directions());   // as composite_frames
        if (layer_dir >= spr.directions() || frame >= spr.frames_per_direction()) continue;
        const auto& frame_ref = spr.frame(layer_dir, frame);
        bounds = { std::min(bounds[0], anchor_x + frame_ref.box_left), std::min(bounds[1], anchor_y + frame_ref.box_top),
              std::max(bounds[2], anchor_x + frame_ref.box_right), std::max(bounds[3], anchor_y + frame_ref.box_bottom) };
    }
    return bounds;
}

// Where a loaded catapult's ball sits, off the unit's feet: its S7 layer's cel offset in the frame it shows, 10 down
// (FUN_004706e0, FUN_004da350); catapult4 has no such layer, and its ball stays at its feet.
static std::array<int, 2> ball_place(const Scene::PlayerAnim& anim, int dir_want, std::uint32_t elapsed_ms) {
    constexpr std::size_t kS7 = 14;
    constexpr int kDown = 10;
    const auto dirs = anim.cof.directions();
    const auto& spr = anim.layer(kS7);
    if (dirs == 0 || anim.cof.frames_per_direction() == 0 || spr.directions() == 0) return { 0, kDown };
    const auto frame = std::uint8_t((elapsed_ms / anim.ms_per_frame()) % anim.cof.frames_per_direction());
    const auto layer_dir = cof_direction(dir_want, spr.directions());
    if (layer_dir >= spr.directions() || frame >= spr.frames_per_direction()) return { 0, kDown };
    const auto& cel = spr.frame(layer_dir, frame);
    return { cel.x_offset, cel.y_offset + kDown };
}

// Lists the level's floors, walls, roofs and units, back to front
// (world_view.hpp); raised roofs at the environment's intensity.
void list_world(DrawList& list, int screen_w,
                  const Scene& scene,
                  const Level& level,
                  float cam_x, float cam_y,
                  std::uint32_t elapsed_ms ,
                  std::span<const Unit> units ,
                  int mouse_x , int mouse_y ,
                  std::vector<std::pair<const Unit*, std::array<int, 4>>>* hits ,
                  const Lighting* light , d2d::rules::Rain* rain ,
                  std::vector<std::pair<const Unit*, std::array<int, 2>>>* items) {   // each ground item drawn, where (its feet: FUN_00620650 / FUN_006206b0 less the view)
    const auto& map = level.ds1;
    if (map.width() == 0 || map.height() == 0) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int cx0 = screen_w / 2;
    const Perspective camera(screen_w);
    const Warp* const on_ground = camera.on() ? camera.ground(list) : nullptr;
    const auto lean = [&](std::size_t from, const Warp* warp) { for (auto& draw : std::span(list.draws).subspan(from)) draw.warp = warp; };
    g_drawn.level = &level;
    g_drawn.cells.clear();
    const int map_width  = map.width();
    const int base_x = int(std::floor(cam_x)), base_y = int(std::floor(cam_y));
    // Screen position of cell (gx, gy)'s tile point. A floor's 128-row
    // buffer is blitted 48 rows above it (blit_cell), so its diamond's top
    // lands on floor_camera_y() when the camera sits on the cell's corner.
    auto iso = [&](int cell_x, int cell_y) {
        const float dx = float(cell_x) - cam_x, dy = float(cell_y) - cam_y;
        return std::pair{ cx0 + int(std::lround((dx - dy) * (kIsoW / 2))),
                          floor_camera_y() + 48 + int(std::lround((dx + dy) * (kIsoH / 2))) };
    };
    // Screen position of a continuous world point (a unit's feet): the
    // camera point lands at (kW/2, camera_screen_y()).
    auto iso_point = [&](float x, float y) {
        const float dx = x - cam_x, dy = y - cam_y;
        return std::pair{ cx0 + int(std::lround((dx - dy) * (kIsoW / 2))),
                          camera_screen_y() + int(std::lround((dx + dy) * (kIsoH / 2))) };
    };

    // Iso footprint for the 800x600 window: each screen cell is 160x80.
    // A ±12 grid-cell window around the camera covers > 2× screen area,
    // leaving room for tall walls (up to 128+px) to reach in from cells
    // that are off-screen at their base.
    constexpr int kReach = 12;

    // Blit a single tile at cell (gx, gy)'s iso position, honouring the
    // 80-tall-diamond-at-bottom convention shared by floor/wall pixel
    // buffers.
    // Drawn, as game.exe sets tile flag 0x20000: a floor or roof whose
    // spot (its buffer's top left) is in the view's box {-0x50, -0x50,
    // W + 0x50, H - 0x2f} (FUN_00476000; tested in FUN_004de410 and
    // FUN_004dea70); a wall with a 32 px block whose top left is in
    // {-0x20, -0x20, W, H + 0x20}, a side panel taking its half
    // (FUN_005130a0, the driver's wall draw).
    auto floor_drawn = [&](int screen_x, int screen_y) {
        const int wider = camera.on() ? 0x30 : 0;         // FUN_004ddb70
        return screen_x >= -0x50 - wider && screen_x < screen_w + 0x50 + wider && screen_y >= -0x50 - wider && screen_y < ui_height() - 0x2f;
    };
    auto wall_drawn = [&](int screen_x, int screen_y, const d2d::dt1::Tile& tile) {
        const int left = g_drawn.panel_side == 2 ? screen_w / 2 - 0x20 : -0x20;
        const int right = g_drawn.panel_side == 1 ? screen_w - screen_w / 2 : screen_w;
        return std::ranges::any_of(tile.blocks, [&](const auto& block) {
            const int block_x = screen_x + block.first, block_y = screen_y + block.second;
            return block_x >= left && block_x < right && block_y > -0x21 && block_y < ui_height() + 0x20;
        });
    };
    // FUN_004de730: the first group's floors alone, where the player's level says so.
    const bool smooth_floors = g_smooth_floors && level.floor_filter;
    // The 3D drivers light a shadow tile at 4 of 255 (0x4df5ac) in the environment's colour (FUN_0050dbe0).
    const Tint* const shadow_tint = light && light->coloured()
        ? &list.tints.emplace_back(Tint{ .corners = { d2d::rules::lit_colour(4, light->environment_colour) } }) : nullptr;
    // `layer`: 0 wall, 1 floor, 2 shadow (the pass, not the DT1's own type field).
    // `source`: the Level::Pick or DS1 layer cell it's drawn for (g_drawn).
    // `in_front`: the wall's tile +0x24 bit 0 (wall_in_front).
    auto blit_cell = [&](int cell_x, int cell_y, const d2d::dt1::Tile& tile, int layer, const void* source, int alpha = 255, bool in_front = false, bool smooth = false) -> bool {
        const auto [iso_x, iso_y] = iso(cell_x, cell_y);
        const int tile_height = std::abs(tile.height);
        // 0x4f68e0: the renderer's slot of it.
        const int screen_x = iso_x - kIsoW / 2;         // block x counts from the cell's left corner, whatever the tile's width; 0x5132c0
        // Walls: one origin for upper and lower walls (16..19: the Arcane
        // Sanctuary's walkway sides, Act 5's cliffs), wall_screen_y. Every
        // upper wall of LvlTypes' DT1s (4,454) has y_shift = |height| - 32,
        // so they stay where they were measured.
        const int screen_y = layer == 0 ? wall_screen_y(iso_y, tile) : iso_y - (tile_height - kIsoH);
        const bool drawn = layer == 1 ? floor_drawn(screen_x, screen_y) : layer == 0 && wall_drawn(screen_x, screen_y, tile);
        if (drawn) g_drawn.cells.push_back({ cell_x, cell_y, source });
        const auto listed = list.draws.size();
        // 0x4f6980, 0x4f6950: the renderer's slots of a shadow and a wall.
        if (layer == 2) list_shadow(list, tile, pal, screen_x, screen_y, shadow_tint);   // 0x512f90
        else if (light && layer == 0) list_wall_lit(list, tile, *light, screen_x, screen_y, cell_x, cell_y, in_front, alpha);
        else if (light) list_tile_lit(list, tile, *light, screen_x, screen_y, cell_x, cell_y, alpha);
        else list_tile(list, tile, pal, screen_x, screen_y, alpha);
        if (smooth && list.draws.size() > listed) list.draws.back().smooth = true;
        if (camera.on() && list.draws.size() > listed) lean(listed, layer == 0 ? camera.wall(list, tile.direction, iso_x, iso_y - 48) : on_ground);
        return drawn;
    };
    // Walls in front of the player see-through (FUN_004dd060 /
    // FUN_004dd180, the room mode: DAT_0072a968 is 1 in 1.14d and nothing
    // writes it): a wall of a Logicals preset's area (FUN_0066d110) other
    // than the player's, the player's cell before the area's top-left in x
    // or y, fades to alpha 0x80 over 500 ms, and back to 0xff once it isn't.
    // Any other room is one area and its walls never fade (FUN_0066c9c0:
    // +0x10 stays 0), so no town's do. Roofs (15) and lower walls (16..19)
    // never fade.
    // A tile with flag 4 (Level::never_fades) never fades (FUN_004dd180).
    // The area is that of the room whose wall list holds the tile
    // (FUN_004dd180's room, Level::room_tiles: the first room listing a shared
    // edge tile), not the room the cell opens onto; a DS1-only wall, its cell's.
    // The fade's blend is the driver's (tile_blit.cpp: FUN_004f84f0's tables).
    struct Fade { int from = 255, target = 255; std::uint32_t changed_at = 0; };
    static std::unordered_map<std::uint64_t, Fade> fades;
    // The players (is_player_unit; the camera's point without one): walls
    // before them fade, roofs over them open. game.exe tests its own player's
    // cell (FUN_004ddb70: DAT_007c8a08 / DAT_007c8a10 from FUN_00463dd0's unit).
    // A monster with OverlayHeight 2 shares a player's overlay_class; taken
    // for a player, one past a room's top-left faded its back walls, which
    // the in-front light points (0x72abc8) then read off the dark side.
    std::vector<std::pair<float, float>> players;
    for (const auto& unit : units) if (is_player_unit(unit)) players.emplace_back(unit.x, unit.y);
    if (players.empty()) players.emplace_back(cam_x, cam_y);
    Hole hole{ {}, 70 };                                  // round each player's body
    for (const auto& [player_x, player_y] : players) {
        const auto [hole_x, hole_y] = iso_point(player_x, player_y);
        const auto body = camera.unit(hole_x, hole_y);
        hole.centres.emplace_back(body.x, body.y - 40);
    }
    // The area record at a cell (FUN_0066ce30's grid): null in a room
    // without Logicals (its one area has no rect).
    auto area_at = [](const Level& holder, int x, int y, int room = -1) -> const d2d::drlg::Area* {
        if (room < 0) room = d2d::game::room_of(holder, float(x) + 0.5f, float(y) + 0.5f);
        if (room < 0 || std::size_t(room) >= holder.room_areas.size()) return nullptr;
        for (const auto& area : holder.room_areas[std::size_t(room)])
            if (x >= area.full_left && y >= area.full_top && x < area.full_right && y < area.full_bottom) return &area;
        return nullptr;
    };
    struct Standing { int x, y; std::uint32_t id; };
    std::vector<Standing> standing;                       // each player's cell and area id (DAT_007c8a08 / 0c / 10)
    for (const auto& [player_x, player_y] : players) {
        const int pcx = int(std::floor(player_x)), pcy = int(std::floor(player_y));
        const auto* area = area_at(level, pcx, pcy);
        standing.push_back({ pcx, pcy, area ? area->id : 1u });
    }
    // The room whose wall list holds a pick (cell offset, its index in the cell), by level; rebuilt when the
    // lists change (a relevel).
    struct WallRooms { std::size_t count = 0; std::unordered_map<std::uint64_t, int> rooms; };
    static std::unordered_map<const Level*, WallRooms> wall_rooms;
    auto wall_room = [&](const Level& holder, std::size_t off, std::size_t pick) {
        std::size_t count = 0;
        for (const auto& lists : holder.room_tiles) count += lists[1].size();
        auto& known = wall_rooms[&holder];
        if (known.count != count || (count && known.rooms.empty())) {
            known.count = count;
            known.rooms.clear();
            for (std::size_t room = holder.room_tiles.size(); room-- > 0;)          // the first room listing it stands
                for (const auto& listed : holder.room_tiles[room][1]) known.rooms[std::uint64_t(listed.cell) << 16 | listed.pick] = int(room);
        }
        const auto found = known.rooms.find(std::uint64_t(off) << 16 | pick);
        return found == known.rooms.end() ? -1 : found->second;
    };
    // A wall's alpha now and the target it fades to (Fade::target).
    struct WallFade { int alpha = 255, target = 255; };
    auto wall_alpha = [&](const Level* wall_level, int off, int type, int wall_index, int cell_x, int cell_y, int room) -> WallFade {
        const void* level_key = wall_level;
        int shift_x = 0, shift_y = 0;                     // a neighbour level's cells from this one's
        for (const auto& neighbour : level.nearby)
            if (neighbour.level == wall_level) { shift_x = neighbour.dx; shift_y = neighbour.dy; }
        const auto* area = type < 16 ? area_at(*wall_level, cell_x - shift_x, cell_y - shift_y, room) : nullptr;
        const bool see = area && std::ranges::any_of(standing, [&](const Standing& player) {
            return area->id != player.id && (player.x < area->full_left + shift_x || player.y < area->full_top + shift_y);
        });
        const int want = see ? 0x80 : 0xff;
        const auto key = std::uint64_t(reinterpret_cast<std::uintptr_t>(level_key)) * 1000003u ^ (std::uint64_t(off) << 12 | std::uint64_t(type) << 6 | std::uint64_t(wall_index));
        auto found = fades.find(key);
        if (found == fades.end()) { if (!see) return {}; found = fades.emplace(key, Fade{ 255, 255, elapsed_ms }).first; }
        auto& fade = found->second;
        const auto now_a = [&] {                // 0x7f every 500 ms, from where it was
            const int step = int(std::min<std::uint32_t>(elapsed_ms - fade.changed_at, 1000)) * 0x7f / 500;
            return fade.target > fade.from ? std::min(fade.target, fade.from + step) : std::max(fade.target, fade.from - step);
        };
        if (fade.target != want) { fade.from = now_a(); fade.target = want; fade.changed_at = elapsed_ms; }
        const int fade_alpha = now_a();
        const int fade_target = fade.target;
        if (fade_alpha >= 255 && !see) fades.erase(found);
        return { fade_alpha, fade_target };
    };

    auto find_tile = [&](const Level& tile_level, int style, int seq, int type)
        -> const d2d::dt1::Tile* {
        const auto found = tile_level.tile_lookup.find(tile_key(style, seq, type));
        return found == tile_level.tile_lookup.end() ? nullptr : found->second;
    };
    // Cell (gx, gy) of this level or, past its edge, of the level next to
    // it in the act (Level::nearby): D2 draws the neighbour's rooms too.
    auto cell_at = [&](int cell_x, int cell_y) -> std::pair<const Level*, std::size_t> {
        auto inside = [](const Level& tile_level, int x, int y) {
            return x >= 0 && y >= 0 && x < tile_level.ds1.width() && y < tile_level.ds1.height();
        };
        if (inside(level, cell_x, cell_y)) return { &level, std::size_t(cell_y) * std::size_t(map_width) + std::size_t(cell_x) };
        for (const auto& neighbour : level.nearby)
            if (inside(*neighbour.level, cell_x - neighbour.dx, cell_y - neighbour.dy))
                return { neighbour.level, std::size_t(cell_y - neighbour.dy) * std::size_t(neighbour.level->ds1.width()) + std::size_t(cell_x - neighbour.dx) };
        return { nullptr, 0 };
    };

    const auto& upal_splash = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    // The Arcane Sanctuary's stars (FUN_00476290, from the world draw
    // FUN_00476bc0 in level 74, before the lower walls): each a point in its
    // palette index (the driver's line, FUN_004f6380, from (x, y) to itself),
    // then the drift. Made once a run, on the screen's size then.
    // A side panel doesn't move them (stars.md): the field is the screen's width by its height less 0x28.
    if (level.id == d2d::rules::level_ids::kArcaneSanctuary) {
        static d2d::rules::Stars stars;
        const int screen_h = d2d::rules::Stars::field_height(fb_height());   // 0x7a521c
        if (!stars.made)
            stars.make(std::uint32_t(std::uint64_t(std::time(nullptr)) & 0xffffffffu) + elapsed_ms, screen_w, screen_h,   // game.exe: time() and the clock mixed (FUN_00650de0)
                       [&](int red, int green, int blue) { return upal_splash.nearest(red, green, blue); });
        for (const auto& star : stars.stars) {
            if (star.x < 0 || star.y < 0 || star.x >= screen_w || star.y >= screen_h) continue;
            static const std::array<d2d::picture::Id, 256> each_index;
            if (star.colour) list.draws.push_back({ .pixels = &kEachIndex[star.colour], .picture = each_index[star.colour].number, .width = 1, .height = 1, .left = star.x, .top = star.y, .palettes = &upal_splash });
        }
        stars.step(elapsed_ms, screen_w, screen_h);
    }
    // Roof pops (game::RoofPops; walls.md "Roofs pop"): game.exe runs them as the controlled player moves
    // (FUN_004654c0 -> FUN_0061acd0), its room changed or not; here when its subtile or room changed since the
    // last frame. The player: the player-drawn unit with npc -1 (a missile has npc -1 too; a dead player isn't
    // drawn, and its pops stay as they were). Another level starts the state afresh (no pointer kept to one that
    // may be gone). Rooms laid again (Level::lays, relevel) come up with their tiles fresh, the player maybe
    // standing still: that runs it again as a new room, so the player's zone hides its roofs again.
    static d2d::game::RoofPops pops;
    struct PopsAt { const Level* level = nullptr; int room = -2, x = 0, y = 0; std::uint64_t lays = 0; };
    static PopsAt pops_at;
    if (const auto player = std::ranges::find_if(units, [](const Unit& unit) { return unit.npc == -1 && unit.overlay_class == 1; });
        player != units.end()) {
        const int sub_x = int(std::floor(player->x * 5)), sub_y = int(std::floor(player->y * 5));
        const int room = d2d::game::room_of(level, player->x, player->y);
        std::vector<std::pair<const Level*, int>> around;
        if (room >= 0) around = near_rooms(scene, level, player->x, player->y);
        std::uint64_t lays = level.lays;                 // grows when any of these levels lays its rooms again
        for (const auto& [near_level, near_room] : around)
            if (near_level && near_level != &level) lays += near_level->lays;
        if (pops_at.level != &level) pops = {};
        const bool new_room = pops_at.level != &level || pops_at.room != room || pops_at.lays != lays;
        if (new_room || pops_at.x != sub_x || pops_at.y != sub_y) {
            pops.moved(level, room, sub_x, sub_y, around, new_room, elapsed_ms);
            pops_at = { &level, room, sub_x, sub_y, lays };
        }
    }
    const auto popped = [&](const Level& tile_level, std::size_t off, std::size_t index, const Level::Pick& pick) {
        return pops.hidden(tile_level, std::uint32_t(off), index, pick, elapsed_ms);
    };
    // A tile's flag 8 now: the cursor's warp shows its record's lit tiles and hides the rest of it (FUN_0066ab90).
    const auto hidden = [](const Level& tile_level, const Level::Pick& pick) {
        const auto& glow = g_drawn.warp_glow;
        return Level::hidden_now(pick, glow.level == &tile_level && glow.room == pick.warp_room && glow.id == pick.warp_id);
    };
    // Lower walls (16..19: cliff faces hanging below their cell) go first,
    // under every floor (FUN_004df480 before the floors' FUN_004ded10).
    // 0x4dd350: a cell's, in layer order.
    for (int dy = -kReach; dy <= kReach; ++dy)
        for (int dx = -kReach; dx <= kReach; ++dx) {
            const int cell_x = base_x + dx, cell_y = base_y + dy;
            const auto [cell_level, off] = cell_at(cell_x, cell_y);
            if (!cell_level) continue;
            if (!cell_level->picks.empty()) {
                const auto& cell_picks = cell_level->shown()[off];
                for (std::size_t index = 0; index < cell_picks.size(); ++index) {
                    const auto& pick = cell_picks[index];
                    if (pick.layer == 0 && pick.orient >= 16 && !hidden(*cell_level, pick) && !popped(*cell_level, off, index, pick))
                        if (const auto* tile = game::animated_tile(cell_picks, index, elapsed_ms)) blit_cell(cell_x, cell_y, *tile, 0, &pick);
                }
                continue;
            }
            for (const auto& wall_layer : cell_level->ds1.walls()) {
                const auto& cell = wall_layer.cells[off];
                if (cell.hidden || cell.wall_type < 16) continue;
                if (auto* tile = find_tile(*cell_level, cell.style, cell.sequence, cell.wall_type)) blit_cell(cell_x, cell_y, *tile, 0, &cell);
            }
        }
    // Row-major sweep so back rows render first. dy increases downward
    // in screen space, so we iterate low→high dy for back-to-front.
    if (rain) {
        rain->centre = g_splash_centre;
        rain->floors(level.mud);                         // FUN_004de730: this pass's splash / bubble gates
        if (!level.rain) rain->splash_pass = false;      // outside a rain level the volume is 0 (FUN_00473f50 zeroes 0x7a89a0): no splash pass
    }
    // A floor drawn whose DT1 material flags have 2 may splash in the rain or bubble in the mud (FUN_004de410),
    // from the y the tile is drawn at (a 128-high water tile: 48 above its cell's).
    auto splash_at = [&](int cell_x, int cell_y, const d2d::dt1::Tile& tile, bool drawn) {
        if (rain && drawn && (tile.material_flags & 2)) {
            const auto [splash_x, splash_y] = iso(cell_x, cell_y);
            rain->floor(rain->rng, splash_x, splash_y - (std::abs(tile.height) - kIsoH));
        }
    };
    // game.exe's floor pass (FUN_004de730): the near list of the player's room (FUN_004646a0, d2d_act5_rooms_near)
    // room by room, each room's floor array (FUN_00619660) in index order, group (flags >> 14 & 7) 1 then 2, a tile
    // at a time (FUN_004de410, which skips flags & 0x408: hidden, an animated preset's hidden frame). So a tile over
    // its cell's edge draws in its room's order, not by cells. A cell its rooms drew is done; the cells past them
    // (d2d's view reaches further than a 640 or 800 screen) are drawn cell by cell below.
    std::vector<std::tuple<const Level*, std::uint32_t, std::uint16_t>> room_drawn;   // (level, cell, pick) a near room listed
    const auto hero = std::ranges::find_if(units, [](const Unit& unit) { return unit.npc == -1 && unit.overlay_class == 1; });   // the player, not a missile (npc -1 too)
    if (!level.room_tiles.empty() && hero != units.end())
        for (const auto& [room_level, room] : near_rooms(scene, level, hero->x, hero->y)) {
            if (room < 0 || std::size_t(room) >= room_level->room_tiles.size() || room_level->picks.empty()) continue;
            int off_x = 0, off_y = 0;                                    // its cells in this level's
            if (room_level != &level) {
                const auto beside = std::ranges::find(level.nearby, room_level, &Level::Near::level);
                if (beside == level.nearby.end()) continue;
                off_x = beside->dx; off_y = beside->dy;
            }
            const auto& room_floors = room_level->room_tiles[std::size_t(room)][0];
            const int room_width = room_level->ds1.width();
            const auto& shown = room_level->shown();
            for (const std::uint8_t group : { std::uint8_t(1), std::uint8_t(2) })
                for (const auto& listed : room_floors) {
                    const int cell_x = int(listed.cell % std::uint32_t(room_width)) + off_x, cell_y = int(listed.cell / std::uint32_t(room_width)) + off_y;
                    if (std::abs(cell_x - base_x) > kReach || std::abs(cell_y - base_y) > kReach || listed.cell >= shown.size()) continue;
                    const auto& cell_picks = shown[listed.cell];
                    if (listed.pick >= cell_picks.size()) continue;
                    const auto& pick = cell_picks[listed.pick];
                    if (pick.layer != 1 || pick.group != group || hidden(*room_level, pick)) continue;
                    if (const auto* tile = game::animated_tile(cell_picks, listed.pick, elapsed_ms))
                        splash_at(cell_x, cell_y, *tile, blit_cell(cell_x, cell_y, *tile, 1, &pick, 255, false, smooth_floors && group == 1));
                }
            for (const auto& listed : room_floors) room_drawn.emplace_back(room_level, listed.cell, listed.pick);
        }
    std::ranges::sort(room_drawn);
    for (int dy = -kReach; dy <= kReach; ++dy) {
        for (int dx = -kReach; dx <= kReach; ++dx) {
            const int cell_x = base_x + dx;
            const int cell_y = base_y + dy;
            const auto [cell_level, off] = cell_at(cell_x, cell_y);
            if (!cell_level) continue;
            const auto& cell_map = cell_level->ds1;
            auto splash = [&](const d2d::dt1::Tile& tile, bool drawn) { splash_at(cell_x, cell_y, tile, drawn); };
            if (!cell_level->picks.empty()) {                   // the floors game.exe picked
                const auto& cell_picks = cell_level->shown()[off];
                for (std::size_t index = 0; index < cell_picks.size(); ++index) {
                    const auto& pick = cell_picks[index];
                    // A pick a near room listed was drawn above; another room's on the same cell still draws here.
                    if (std::ranges::binary_search(room_drawn, std::tuple{ cell_level, std::uint32_t(off), std::uint16_t(index) })) continue;
                    if (pick.layer == 1 && !hidden(*cell_level, pick))
                        if (const auto* tile = game::animated_tile(cell_picks, index, elapsed_ms)) splash(*tile, blit_cell(cell_x, cell_y, *tile, 1, &pick, 255, false, smooth_floors && pick.group == 1));
                }
                continue;
            }

            // Floor (single layer typical). Type 0 in the floor stream
            // is the "no floor here" marker (dropped by the game); we
            // still need to look up type=0 for actual floors from DT1s.
            for (const auto& floor_layer : cell_map.floors()) {
                const auto& cell = floor_layer.cells[off];
                // A floor is there when prop1 bit 2 says so (FUN_0066e9b0);
                // (0, 0, 0) with it is the grass tile, without it nothing.
                if (cell.hidden || !(cell.prop1 & 2)) continue;
                if (auto* tile = find_tile(*cell_level, cell.style, cell.sequence, /*type=*/0)) {
                    splash(*tile, blit_cell(cell_x, cell_y, *tile, 1, &cell, 255, false, smooth_floors && &floor_layer == &cell_map.floors().front()));
                }
            }
        }
    }
    // The rain's splashes and the mud's bubbles on the floor (FUN_00473c00 →
    // FUN_00473a70: draw mode 3, additive), each moved by the side panel's
    // quarter (-W/4 right open, +W/4 left) and drawn when that spot lies in
    // the half the panel leaves, above the bottom 47 pixels. The world's
    // shifted the same way (ClientSession::draw_view), so they stay on their tiles
    // (bugs.md #38 is in doubt: menu.md "The view with panels open").
    if (rain) {
        const int shift = g_drawn.panel_side == 1 ? -(screen_w / 4) : g_drawn.panel_side == 2 ? screen_w / 4 : 0;
        const int left = g_drawn.panel_side == 2 ? screen_w / 4 * 2 : 0, right = g_drawn.panel_side == 1 ? screen_w - screen_w / 4 * 2 : screen_w;
        const auto overlay = [&](const std::array<d2d::dc6::Sprite, 4>& sprites, const d2d::rules::Rain::Splash& piece) {
            const auto [at_x, at_y, size] = camera.floor(piece.x + shift, piece.y);
            if (at_x < left || at_x >= right || at_y < 0 || at_y >= ui_height() - 0x2f) return;
            if (const auto frames = sprites[std::size_t(piece.kind)].frames(); piece.frame < int(frames.size()))
                list_sprite(list, frames[std::size_t(piece.frame)], upal_splash, at_x, at_y, Mix::share);
        };
        for (const auto& rain_splash : rain->splashes) overlay(scene.rain_splash, rain_splash);
        for (const auto& bubble : rain->bubbles) overlay(scene.mud_bubble, bubble);
    }
    const auto shadows_from = list.draws.size();
    // Tile shadows (orientation 13), once every floor is down: a shadow
    // reaches over the cells after its own (FUN_004df510 → driver +0xa4,
    // after the floors' FUN_004ded10 and the splashes).
    // 0x4dd550, 0x4dd6e0: a tile's shadow and a unit's.
    for (int dy = -kReach; dy <= kReach; ++dy)
        for (int dx = -kReach; dx <= kReach; ++dx) {
            const int cell_x = base_x + dx, cell_y = base_y + dy;
            const auto [cell_level, off] = cell_at(cell_x, cell_y);
            if (!cell_level) continue;
            if (!cell_level->picks.empty()) {
                const auto& cell_picks = cell_level->shown()[off];
                for (std::size_t index = 0; index < cell_picks.size(); ++index) {
                    const auto& pick = cell_picks[index];
                    if (pick.layer == 2 && !hidden(*cell_level, pick))
                        if (const auto* tile = game::animated_tile(cell_picks, index, elapsed_ms)) blit_cell(cell_x, cell_y, *tile, 2, &pick);
                }
                continue;
            }
            for (const auto& shadow_layer : cell_level->ds1.shadows()) {
                const auto& cell = shadow_layer.cells[off];
                if (cell.hidden) continue;
                if (cell.style == 0 && cell.sequence == 0 && cell.wall_type == 0) continue;
                if (auto* tile = find_tile(*cell_level, cell.style, cell.sequence, /*type=*/13))
                    blit_cell(cell_x, cell_y, *tile, 2, &cell);
            }
        }
    if (!g_blended_shadows && blends_as_3d(light))        // FUN_0050b690, FUN_0050cd40: blend state 1, nothing of the ground kept
        for (auto& draw : std::span(list.draws).subspan(shadows_from)) draw.mix = Mix::opaque;
    set_phase(MainPhase::IngameWalls);
    // Walls / trees / roofs — same row-major sweep, per-cell one-pass
    // draw. All non-floor orientation types share the same iso
    // positioning; the DT1 tile's own y_shift + per-block y encode the
    // vertical layout, so height-varying elements (columns, trees, roofs)
    // land correctly relative to the cell iso anchor without special
    // per-type math here. Roofs (type 15) get a small extra vertical
    // hoist from the DS1 orientation dword's upper 24 bits when
    // present — for MVP we use the DT1's per-tile roof_height instead.
    //
    // game.exe buckets walls and units by cell (FUN_004dd7c0): FUN_00643340 turns a world pixel into the cell under
    // it, (2y + x) / 0xa0 and (2y - x) / 0xa0. A wall's record sits at its cell's left corner and bottom (FUN_0066dde0
    // -> FUN_00643310 of (x, y + 1), y + 0x28), and the fill takes 1 off the row (0x4dd7f9), so a wall goes in its own
    // cell's slot; a unit goes in the slot of the cell it stands in (FUN_00620650 / FUN_006206b0). FUN_004df1c0 then
    // draws the slots in the grid's memory order, row by row (cell y, then x), each its walls (+0x14) and then its
    // units (+0x18): a tent north of the player stays behind them, one south of them covers them. Within a slot d2d
    // draws the units in screen-y order (game.exe: its chain's, the rooms' unit lists).
    std::vector<const Unit*> order;
    for (const auto& unit : units) if (unit.anim || unit.sprite || unit.missile) order.push_back(&unit);
    // 0x4dcfa0: a standing unit at the end of its cell's.
    auto slot_of = [&](const Unit* unit) {
        return std::pair{ int(std::floor(unit->y)) - base_y, int(std::floor(unit->x)) - base_x };
    };
    std::ranges::sort(order, [&](const Unit* left, const Unit* right) {
        const auto left_slot = slot_of(left), right_slot = slot_of(right);
        return left_slot != right_slot ? left_slot < right_slot : left->x + left->y < right->x + right->y;
    });
    const std::vector<const Unit*> on_floor = order;     // every unit by cell, for the floor pass
    std::erase_if(order, [](const Unit* unit) { return lies_flat(*unit); });
    std::size_t next_unit = 0;
    const auto& upal0 = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    // 0x4dc7b0: each of `batch` in turn.
    auto draw_units = [&](std::span<const Unit* const> batch) {
        for (const Unit* entry : batch) {
            const Unit& unit = *entry;
            // An object stands at game.exe's position, half a subtile before
            // its cell's (measured live: Lut Gholein's waypoint flames and braziers).
            const float back = unit.object ? 0.1f : 0.f;
            const auto [ground_x, ground_y] = iso_point(unit.x - back, unit.y - back);
            // Its motion record moves its draw (FUN_004da350's offsets, FUN_00471ec0): culled where it's drawn.
            const auto lifted = d2d::rules::motion_screen(in_air(unit, elapsed_ms));
            const int anchor_x = ground_x + lifted.x, anchor_y = ground_y + lifted.y;
            if (anchor_x < -200 || anchor_x > screen_w + 200 || anchor_y < -100) continue;
            const bool only_beam = anchor_y > ui_height() + 300;
            if (only_beam && (!unit.sprite || !unit.glow || !unit.glow->beam || anchor_y > ui_height() + kBeamHeight)) continue;
            if (!camera.reaches(ground_x, ground_y)) continue;
            // Under the camera our own player keeps its size (FUN_00470ec0 turns it off for them).
            const bool own = unit.npc == -1 && unit.overlay_class == 1;
            auto feet = camera.unit(ground_x, ground_y, unit.order == 2);
            if (own) feet.scale = 0x100;
            struct Leaning {                              // whatever this turn of the loop lists, however it ends
                DrawList& list;
                std::size_t from;
                const Warp* warp;
                Leaning(DrawList& into, const Warp* leaned) : list(into), from(into.draws.size()), warp(leaned) { list.leaning = leaned; }
                Leaning(const Leaning&) = delete;
                Leaning& operator=(const Leaning&) = delete;
                ~Leaning() {
                    list.leaning = nullptr;
                    if (warp) for (auto& draw : std::span(list.draws).subspan(from)) draw.warp = warp;
                }
            };
            const Leaning leaning{ list, !camera.on() ? nullptr : unit.order == 1 ? camera.lying(list) : Perspective::standing(list, ground_x, ground_y, feet) };
            const auto shown_x = [&](int x) { return feet.x + (x - ground_x) * feet.scale / 0x100; };
            const auto shown_y = [&](int y) { return feet.y + (y - ground_y) * feet.scale / 0x100; };
            // Bright-alpha (draw mode 7): the unit under the cursor
            // (FUN_00467a10 -> FUN_00471ec0) and a Ghostly champion
            // (umod 36, FUN_005a1080). Its light doubles, clamped
            // 0x40..0xff.
            // Objects too: the unit draw (FUN_004dc7b0) sends an object
            // (type 2, 0x4dc909) through the same FUN_00471ec0, whose
            // hover test (0x4720f6) and mode 7 don't look at the type.
            // A faded unit isn't brightened (0x471358 on: only with FUN_004db360's 0).
            // A composite asks a layer at a time (FUN_00470ec0): under the cursor, a see-through layer (an ethereal
            // weapon's) is not brightened; the light carries on from layer to layer (rules::CursorLight).
            const bool bright = (unit.highlight && unit.effect < 0) || unit.ghostly;
            const int base_light = !light ? 0xff : light->unit_at(unit.x, unit.y);
            // A state's colour shift wins over the unit's own colour
            // (a monster's palshift / RandTransforms, an item's colormap).
            const auto* umap = unit.shift ? unit.shift : unit.cmap;
            // The palette and tint at a light; 0x6072f0, 0x607480: the rows through both maps, whole and clipped.
            const auto look_at = [&](int shade) -> std::pair<const d2d::palette::Palette*, const Tint*> {
                const Tint* shade_tint = light && light->coloured() ? &list.tints.emplace_back(Tint{ .corners = { light->unit_colour(unit.x, unit.y, shade) } }) : nullptr;
                const auto& lpal = !light || shade_tint ? upal0 : (*light->pal)[std::size_t(shade >> 3)];
                return { umap ? &list.palettes.emplace_back(Scene::mapped(lpal, umap)) : &lpal, shade_tint };
            };
            const auto [unit_pal, tint] = look_at(bright ? d2d::rules::CursorLight{ base_light, true }.layer(false) : base_light);
            const auto& upal = *unit_pal;
            d2d::rules::CursorLight cursor{ base_light, true };
            LayerLook hovered;
            if (light && unit.highlight && !unit.ghostly) hovered = [&](bool see_through) { return look_at(cursor.layer(see_through)); };
            // Its overlays: PreDraw ones behind it, the rest in front
            // (FUN_00470390: AnimRate x 16 / 256 frames a tick).
            auto draw_overs = [&](bool pre) {   // 0x46e300
                for (const auto& overlay : unit.overs) {
                    if (overlay.overlay->predraw != pre) continue;
                    const auto* spr = scene.overlay_sprite(*overlay.overlay);
                    if (!spr || elapsed_ms < overlay.start) continue;
                    const auto frames = std::uint32_t(std::min(overlay.overlay->frames, int(spr->frames_per_direction())));
                    int frame_index = d2d::rules::overlay_frame(elapsed_ms - overlay.start, overlay.overlay->rate, int(frames), overlay.once);
                    if (frame_index < 0 && overlay.holds) frame_index = int(frames) - 1;
                    if (frame_index < 0 || !spr->directions()) continue;
                    if (list_frame(list, screen_w, spr->frame(std::uint8_t(std::uint32_t(unit.dir) % spr->directions()), std::int32_t(frame_index)), upal0,
                                       anchor_x + overlay.overlay->x, anchor_y + overlay.overlay->dy(unit.overlay_class), draw_mode(overlay.overlay->trans)))
                        Scene::note_drawn("overlays", overlay.overlay->file);
                }
            };
            draw_overs(true);
            std::array<int, 4> bounds{};
            if (unit.missile) {
                const auto cel = scene.missile_cels.find(unit.missile->cel_file);
                if (cel == scene.missile_cels.end()) continue;
                const auto& spr = cel->second;
                const std::uint32_t dirs = spr.directions(), fpd = std::uint32_t(spr.frames_per_direction());
                if (dirs == 0 || fpd == 0) continue;
                // AnimSpeed in 16ths of a frame a tick, or the unit's own rate (+0x4c) where one was set.
                const std::uint32_t per_256 = unit.missile_rate > 0 ? std::uint32_t(unit.missile_rate) : std::uint32_t(unit.missile->anim_speed) * 16u;
                const std::uint32_t frames = std::min<std::uint32_t>(std::uint32_t(unit.missile->anim_len), fpd);
                auto frame = (elapsed_ms - unit.mode_ms) * per_256 / (40u * 256u) % frames;
                // Client do 2 (blood) outlives its animation while its spot is on the screen: it plays once and stays.
                if (unit.missile->clt_do == 2 && unit.missile->loop_anim == 0)
                    frame = std::uint32_t(d2d::rules::held_frame(int((elapsed_ms - unit.mode_ms) / 40u), int(frames), int(per_256)));
                if (unit.missile->clt_do == 5 && unit.missile_dies > unit.mode_ms) {
                    // Client do 5 (FUN_004d3540 / FUN_004d30c0): rise once, burn in SubStart..SubStop, sink at the end.
                    // The jump's draw on the client unit's seed (+0x20: FUN_00465fd0, client_unit_seed at its spot's room),
                    // the one it took as it was made, after every client missile made before it in that room
                    // (missiles_update; View::Shot::client_seed); each frame draws from that one seed, not a fresh
                    // one off the room's stream. A shot with none (the client's own effects) takes one as it's first
                    // drawn and keeps it for its life (a ground fire stands: its row, birth and subtile name it).
                    using FireKey = std::tuple<const void*, std::uint32_t, int, int>;
                    static std::map<FireKey, std::pair<d2d::rules::Rng, std::uint32_t>> fire_seeds;   // the seed, and when it ends
                    std::erase_if(fire_seeds, [&](const auto& kept) { return kept.second.second < elapsed_ms; });
                    const auto own_seed = [&] {
                        const FireKey key{ unit.missile, unit.missile_born_key, int(std::floor(unit.x * 5)), int(std::floor(unit.y * 5)) };
                        auto kept = fire_seeds.find(key);
                        if (kept == fire_seeds.end())
                            kept = fire_seeds.emplace(key, std::pair{ d2d::game::client_unit_seed(level, d2d::game::room_of(level, unit.x, unit.y)), unit.missile_dies }).first;
                        return kept->second.first;
                    };
                    d2d::rules::Rng seed = unit.missile_seed ? *unit.missile_seed : own_seed();
                    const int ticks = int((elapsed_ms - unit.mode_ms) / 40u), life = int((unit.missile_dies - unit.mode_ms) / 40u);
                    frame = std::uint32_t(d2d::rules::ground_fire_frame(std::min(ticks, life), life, unit.missile->anim_len, unit.missile->sub_start,
                                                                        unit.missile->sub_stop, unit.missile->sub_loop != 0 && unit.missile->loop_anim != 0, int(per_256), seed)) % frames;
                }
                // Lit as any unit, Trans or not: FUN_004df510 hands FUN_004dc7b0 the unit's light (FUN_00475aa0), and the cel
                // draw (0x511fb0) takes its light table [light >> 3] under the draw mode's blend (FUN_00471ec0: Trans 1 / 2 ->
                // draw mode 3 / 4).
                // 0x512410.
                // 0x4f6450: the renderer's slot of it.
                if (list_frame(list, screen_w, spr.frame(d2d::game::missile_direction(unit.dir, int(dirs)), std::uint8_t(frame)), upal, anchor_x, anchor_y, unit.missile->trans, tint))
                    Scene::note_drawn("missiles", unit.missile->cel_file);
                continue;
            }
            if (unit.sprite) {
                const auto* flippy = flippy_frame(*unit.sprite, elapsed_ms - unit.mode_ms);
                if (!flippy) continue;
                if (unit.glow) list_beam(list, *unit.glow, anchor_x, anchor_y, ui_height(), elapsed_ms - unit.mode_ms);
                if (only_beam) continue;
                list_sprite(list, *flippy, upal, anchor_x, anchor_y, Mix::opaque, tint);
                bounds = { anchor_x + flippy->offset_x, anchor_y + flippy->offset_y - int(flippy->height) + 1,
                      anchor_x + flippy->offset_x + int(flippy->width), anchor_y + flippy->offset_y + 1 };
                if (bounds[2] > 0 && bounds[0] < screen_w && bounds[3] > 0 && bounds[1] < ui_height()) Scene::note_drawn("items", unit.sprite_file);   // on screen
                if (items) items->push_back({ &unit, { shown_x(anchor_x), shown_y(anchor_y) } });
            } else {
                auto elapsed = unit.composite_elapsed ? *unit.composite_elapsed : std::uint32_t(float(elapsed_ms - unit.mode_ms) * unit.rate);
                const auto last = std::uint32_t(std::max(int(unit.anim->cof.frames_per_direction()), 1) - 1) * unit.anim->ms_per_frame();
                if (unit.hold && !unit.frames) elapsed = std::min(elapsed, last);
                if (unit.reverse) elapsed = last - std::min(elapsed, last);
                elapsed = object_elapsed(unit, elapsed);
                elapsed = get_hit_elapsed(unit, elapsed);
                const bool blank = past_cof(unit, elapsed);
                const auto draw_copies = [&](bool before) {
                    const auto frame_ms = unit.anim->ms_per_frame();
                    for (const auto& copy : unit.copies) {
                        if (copy.before != before) continue;
                        const auto older = (elapsed + 8 * frame_ms - std::uint32_t(copy.frames_back) * frame_ms) % std::max(frame_ms * 8, 1u);
                        list_composite(list, screen_w, *unit.anim, upal, copy.facing >= 0 ? int(game::missile_direction(copy.facing, 16)) : unit.dir, copy.frames_back ? older : elapsed,
                                       anchor_x + copy.x, anchor_y + copy.y, -1, true, tint, unit.effect);
                    }
                };
                if (!blank && unit.hit_flash) {
                    const auto& flash = list.palettes.emplace_back(flash_palette(upal0, *unit.hit_flash));
                    composite_frames(*unit.anim, unit.dir, elapsed, [&](const d2d::dcc::Frame& frame, const d2d::cof::Layer*) {
                        list_hit_flash(list, frame, flash, anchor_x, anchor_y, ui_height());
                    });
                }
                if (!blank) draw_copies(true);
                if (!blank && unit.spirit) list_composite(list, screen_w, *unit.anim, list.palettes.emplace_back(tinted(upal, 205, 230, 255)), unit.dir, elapsed, anchor_x, anchor_y, 4, true, tint);   // half, pale
                else if (!blank) list_composite(list, screen_w, *unit.anim, upal, unit.dir, elapsed, anchor_x, anchor_y, -1, true, tint, unit.effect, hovered);
                if (!blank) draw_copies(false);
                if (const auto cel = unit.ball ? scene.missile_cels.find(unit.ball->cel_file) : scene.missile_cels.end(); unit.ball && cel != scene.missile_cels.end()) {
                    const auto& spr = cel->second;
                    if (const int frames = std::min(unit.ball->anim_len, int(spr.frames_per_direction())); spr.directions() && frames > 0) {
                        const auto [off_x, off_y] = ball_place(*unit.anim, unit.dir, elapsed);
                        const auto shown = (elapsed_ms - unit.ball_since) / 40u * std::uint32_t(unit.ball->anim_speed) / 16u % std::uint32_t(frames);
                        if (list_frame(list, screen_w, spr.frame(0, std::uint8_t(shown)), upal, anchor_x + off_x, anchor_y + off_y, unit.ball->trans, tint))
                            Scene::note_drawn("missiles", unit.ball->cel_file);
                    }
                }
                if (!blank && unit.outline != Unit::Outline::None) list_outline(list, *unit.anim, unit.dir, elapsed, anchor_x, anchor_y, unit.outline);
                if (!blank && hits && unit.name && !unit.name->empty()) bounds = composite_bounds(*unit.anim, unit.dir, elapsed, anchor_x, anchor_y);
            }
            draw_overs(false);
            // Its overlay (npcalert: Xoffset -5, Yoffset -7, the NPCs'
            // OverlayHeight row 0; Trans 3, draw mode 3 additive), 16
            // frames at AnimRate 9.
            // Kind 3: loops without LoopWaitTime (FUN_004b3380 / 00470c30).
            if (unit.overlay && unit.overlay->directions() && unit.overlay->frames_per_direction()) {
                const int frame = d2d::rules::overlay_frame(elapsed_ms - unit.overlay_start, 9, int(unit.overlay->frames_per_direction()));
                if (frame >= 0) list_frame(list, screen_w, unit.overlay->frame(0, std::uint8_t(frame)), upal0, anchor_x - 5, anchor_y - 7, 1);
            }
            if (hits && unit.name && !unit.name->empty() && mouse_x >= bounds[0] && mouse_x < bounds[2] && mouse_y >= bounds[1] && mouse_y < bounds[3]) {
                // An object's name doesn't follow its frames (a waypoint's
                // flames): FUN_00454f30 puts its box's bottom at the feet
                // + 8 + NameOffset (objects.txt +0x168, FUN_00622270) + 2; the label
                // draw takes 2 off box[1].
                const int label_y = unit.name_offset ? shown_y(anchor_y) + 8 + *unit.name_offset + 2 + 2 : shown_y(bounds[1]);
                hits->push_back({ &unit, { shown_x(bounds[0]), label_y, shown_x(bounds[2]), shown_y(bounds[3]) } });
            }
        }
    };
    auto draw_units_through = [&](std::pair<int, int> slot) {
        std::size_t end = next_unit;
        while (end < order.size() && slot_of(order[end]) <= slot) ++end;
        draw_units(std::span(order).subspan(next_unit, end - next_unit));
        next_unit = end;
    };
    // A unit's shadow, on the ground under the walls and units (the floor pass FUN_004df510 → FUN_004dc7b0).
    const auto cast_shadow = [&](const Unit& unit) {
        if (!unit.anim || !unit.shadow) return;
        const float back = unit.object ? 0.1f : 0.f;      // game.exe's position, as the unit's draw
        const auto [ground_x, ground_y] = iso_point(unit.x - back, unit.y - back);
        const auto cast = d2d::rules::motion_shadow(in_air(unit, elapsed_ms));
        const int anchor_x = ground_x + cast.x, anchor_y = ground_y + cast.y;
        if (anchor_x < -200 || anchor_x > screen_w + 200 || anchor_y < -100 || anchor_y > ui_height() + 300) return;
        auto elapsed = unit.composite_elapsed ? *unit.composite_elapsed : std::uint32_t(float(elapsed_ms - unit.mode_ms) * unit.rate);
        if (unit.hold && !unit.frames) elapsed = std::min(elapsed, std::uint32_t(std::max(int(unit.anim->cof.frames_per_direction()), 1) - 1) * unit.anim->ms_per_frame());
        elapsed = object_elapsed(unit, elapsed);
        elapsed = get_hit_elapsed(unit, elapsed);
        if (past_cof(unit, elapsed)) return;
        if (!camera.reaches(ground_x, ground_y)) return;
        const auto listed = list.draws.size();
        list_unit_shadow(list, *unit.anim, unit.dir, elapsed, pal, anchor_x, anchor_y);
        if (camera.on()) {                            // at its own size (FUN_00471620: slot +0x68 not asked)
            const auto feet = camera.unit(ground_x, ground_y);
            lean(listed, Perspective::standing(list, ground_x, ground_y, { feet.x, feet.y }));
        }
        if (!g_blended_shadows && blends_as_3d(light))    // as the tile shadows
            for (auto& draw : std::span(list.draws).subspan(listed)) draw.mix = Mix::opaque;
    };
    // FUN_004df510, a cell at a time: each unit's shadow, or a flat object itself (lies_flat), which has none.
    for (const Unit* unit : on_floor) {
        if (lies_flat(*unit)) draw_units(std::span(&unit, 1));
        else cast_shadow(*unit);
    }
    for (const auto& unit : units) {                      // on the floor: units, items and walls stand in it
        if (!unit.glow) continue;
        const auto [ground_x, ground_y] = iso_point(unit.x, unit.y);
        if (!camera.reaches(ground_x, ground_y)) continue;
        const auto listed = list.draws.size();
        list_glow(list, *unit.glow, ground_x, ground_y, elapsed_ms - unit.mode_ms);
        lean(listed, on_ground);
    }
    struct Roof { int cell_x, cell_y; const d2d::dt1::Tile* tile; const void* source; };
    std::vector<Roof> roofs;
    for (int dy = -kReach; dy <= kReach; ++dy) {
        for (int dx = -kReach; dx <= kReach; ++dx) {
            draw_units_through({ dy, dx - 1 });           // a unit of an earlier slot (or left of the reach) goes first
            const int cell_x = base_x + dx;
            const int cell_y = base_y + dy;
            const auto [cell_level, off] = cell_at(cell_x, cell_y);
            if (!cell_level) continue;
            const auto& cell_map = cell_level->ds1;
            auto draw_wall = [&](int type, const d2d::dt1::Tile& tile, int wall_index, const void* source, bool no_fade, int room = -1) {
                if (type != 15) {
                    const WallFade wall_fade = no_fade ? WallFade{} : wall_alpha(cell_level, int(off), type, wall_index, cell_x, cell_y, room);
                    blit_cell(cell_x, cell_y, tile, 0, source, wall_fade.alpha, wall_in_front(wall_fade.target));
                    return;
                }
                // 0x4dd460: a cell's roofs, in layer order.
                roofs.push_back({ cell_x, cell_y, &tile, source });   // roofs go last, over every wall and unit (FUN_004dea70 after FUN_004df1c0)
            };
            if (!cell_level->picks.empty()) {
                int wall_index = 0;
                const auto& cell_picks = cell_level->shown()[off];
                for (std::size_t index = 0; index < cell_picks.size(); ++index) {
                    const auto& pick = cell_picks[index];
                    if (pick.layer == 0 && pick.orient != 13 && pick.orient < 16 && !hidden(*cell_level, pick) && !popped(*cell_level, off, index, pick))
                        if (const auto* tile = game::animated_tile(cell_picks, index, elapsed_ms))
                            draw_wall(pick.orient, *tile, wall_index++, &pick, pick.no_fade, wall_room(*cell_level, std::size_t(off), index));
                }
                draw_units_through({ dy, dx });
                continue;
            }
            int wall_index = 0;
            for (const auto& wall_layer : cell_map.walls()) {
                const auto& cell = wall_layer.cells[off];
                ++wall_index;
                if (cell.hidden) continue;
                const int type = cell.wall_type;
                if (type == 0) continue;         // floor marker in wall stream
                if (type == 13 || type >= 16) continue;        // shadow, lower wall (drawn above)
                const auto word = d2d::ds1::Map::word(cell);
                if (auto* tile = find_tile(*cell_level, cell.style, cell.sequence, type)) draw_wall(type, *tile, wall_index, &cell, Level::never_fades(word, tile->material_flags));
                // A corner (3) is two tiles: the second picked with orientation 4 (FUN_0066e9b0).
                if (type == 3) if (auto* tile = find_tile(*cell_level, cell.style, cell.sequence, 4)) draw_wall(4, *tile, wall_index, &cell, Level::never_fades(word, tile->material_flags));
            }
            draw_units_through({ dy, dx });                // the slot's units after its walls
        }
    }
    draw_units_through({ 1 << 20, 0 });
    const Hole* cutout = g_roof_cutout ? &list.holes.emplace_back(std::move(hole)) : nullptr;
    for (const auto& roof : roofs) {
        const auto& tile = *roof.tile;
        // Roof — hoist by the DT1's own roof_height.
        auto [iso_x, iso_y] = iso(roof.cell_x, roof.cell_y);
        iso_y -= tile.roof_height;
        // A raised roof takes the environment's intensity alone
        // (FUN_004dea70 hands its roof_height to FUN_004ddef0, which then
        // fills the table from FUN_0061c0e0): no lamps, and not the level's
        // own light (FUN_00474550 isn't called). A flat one is lit as a floor.
        if (floor_drawn(iso_x - kIsoW / 2, iso_y - (std::abs(tile.height) - kIsoH))) g_drawn.cells.push_back({ roof.cell_x, roof.cell_y, roof.source });
        const auto listed = list.draws.size();
        const int sky = light ? std::clamp(light->environment, 0, 255) : 0;
        if (light && tile.roof_height && light->coloured())
            list_tile(list, tile, pal, iso_x - kIsoW / 2, iso_y - (std::abs(tile.height) - kIsoH), 255, cutout,
                      &list.tints.emplace_back(Tint{ .corners = { d2d::rules::lit_colour(sky, light->environment_colour) } }));
        else if (light && tile.roof_height) list_tile(list, tile, (*light->pal)[std::size_t(sky >> 3)], iso_x - kIsoW / 2, iso_y - (std::abs(tile.height) - kIsoH), 255, cutout);
        else if (light) list_tile_lit(list, tile, *light, iso_x - kIsoW / 2, iso_y - (std::abs(tile.height) - kIsoH), roof.cell_x, roof.cell_y, 255, cutout);
        else list_tile(list, tile, pal, iso_x - kIsoW / 2, iso_y - (std::abs(tile.height) - kIsoH), 255, cutout);
        if (camera.on() && list.draws.size() > listed) lean(listed, tile.roof_height ? camera.ground(list, tile.roof_height) : on_ground);
    }
}

void render_world(const Canvas& framebuffer, const Scene& scene, const Level& level, float cam_x, float cam_y, std::uint32_t elapsed_ms,
                  std::span<const Unit> units, int mouse_x, int mouse_y, std::vector<std::pair<const Unit*, std::array<int, 4>>>* hits,
                  const Lighting* light, d2d::rules::Rain* rain, std::vector<std::pair<const Unit*, std::array<int, 2>>>* items) {
    framebuffer.view([&](DrawList& list) {
        list_world(list, fb_width(framebuffer), scene, level, cam_x, cam_y, elapsed_ms, units, mouse_x, mouse_y, hits, light, rain, items);
        if (blends_as_3d(light)) blend_in_rgb(list, 0);
    });
}

bool list_frame(DrawList& list, int screen_w, const d2d::dcc::Frame& frame, const d2d::palette::Palette& pal, int anchor_x, int anchor_y, int trans, const Tint* tint) {   // 0x608540: picks the rows by map, blend and clip
    Draw draw{ .pixels = frame.pixels.data(), .picture = frame.picture.number, .width = frame.width, .height = frame.height, .left = anchor_x + frame.box_left, .top = anchor_y + frame.box_top,
               .bottom = ui_height(), .palettes = &pal, .tint = tint, .warp = list.leaning };
    if (trans >= 1 && trans <= 6) {                            // through the PL2's tables (blend.hpp)
        // 1 / 2 additive / multiply; 3..5 a quarter, half, three quarters of the layer (+0x23500 /
        // +0x13500 / +0x3500); 6 weighted by the colour's greatest channel (+0x5b500).
        using d2d::palette::Blend;
        constexpr Blend kModes[]{ Blend::kAdditive, Blend::kMultiply, Blend::kAlpha25, Blend::kAlpha50, Blend::kAlpha75, Blend::kMaxComponent };
        // 0x606e40, 0x607060, 0x607970, 0x607b90: the blending rows, whole and clipped.
        draw.mix = Mix::table;
        draw.blend = kModes[trans - 1];
    }
    if (!reaches_screen(draw, screen_w)) return false;
    list.draws.push_back(draw);
    return true;
}

void list_sprite(DrawList& list, const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, int anchor_x, int anchor_y, Mix mix, const Tint* tint) {
    list.draws.push_back({ .pixels = frame.pixels.data(), .picture = frame.picture.number, .width = int(frame.width), .height = int(frame.height), .left = anchor_x + frame.offset_x,
                           .top = anchor_y + frame.offset_y - int(frame.height) + 1, .palettes = &pal, .tint = tint, .mix = mix });
}

void list_unit_shadow(DrawList& list, const Scene::PlayerAnim& anim, int dir_want, std::uint32_t elapsed_ms, const d2d::palette::Palette& pal, int anchor_x, int anchor_y) {
    composite_frames(anim, dir_want, elapsed_ms, [&](const d2d::dcc::Frame& frame, const d2d::cof::Layer* layer) {
        if (layer && !layer->shadow) return;                               // the COF says this layer casts none
        const int last_row = frame.box_top + frame.height - 1;            // the frame's bottom row, from the anchor
        list.draws.push_back({ .pixels = frame.pixels.data(), .picture = frame.picture.number, .width = frame.width, .height = frame.height, .left = anchor_x + frame.box_left + last_row / 2,
                               .top = anchor_y + last_row / 2, .bottom = ui_height(), .palettes = &pal, .mix = Mix::table,
                               .blend = d2d::palette::Blend::kAlpha75, .slanted = true });   // T[ground][0]
    });
}

void list_outline(DrawList& list, const Scene::PlayerAnim& anim, int dir_want, std::uint32_t elapsed_ms, int anchor_x, int anchor_y, Unit::Outline kind) {
    const bool locked = kind == Unit::Outline::Locked, broad = kind == Unit::Outline::Thumb;
    const int room = broad ? 4 : 2;                                  // the line and its dark edge
    const auto box = composite_bounds(anim, dir_want, elapsed_ms, anchor_x, anchor_y);
    const int left = box[0] - room, top = box[1] - room, width = box[2] - box[0] + 2 * room, height = box[3] - box[1] + 2 * room;
    if (box[2] <= box[0] || box[3] <= box[1]) return;
    std::vector<std::uint8_t> mask(std::size_t(width) * std::size_t(height), 0);
    composite_frames(anim, dir_want, elapsed_ms, [&](const d2d::dcc::Frame& frame, const d2d::cof::Layer* /*layer*/) {
        const int from_x = anchor_x + frame.box_left - left, from_y = anchor_y + frame.box_top - top;
        for (std::int32_t y = 0; y < frame.height; ++y)
            for (std::int32_t x = 0; x < frame.width; ++x)
                if (const int at_x = from_x + x, at_y = from_y + y;
                    frame.pixels[std::size_t(y) * std::size_t(frame.width) + std::size_t(x)] != 0 && at_x >= 0 && at_y >= 0 && at_x < width && at_y < height)
                    mask[std::size_t(at_y) * std::size_t(width) + std::size_t(at_x)] = 1;
    });
    const d2d::palette::Rgba colour{ 255, std::uint8_t(locked ? 200 : broad ? 38 : 72), std::uint8_t(broad ? 30 : 48), 0xFF };
    auto whole = mask;
    for (int step = 0; broad && step < 2; ++step) {                  // two pixels out; the line outline_of draws is the third
        const auto before = whole;
        for (int y = 1; y + 1 < height; ++y)
            for (int x = 1; x + 1 < width; ++x) {
                const auto pixel = std::size_t(y) * std::size_t(width) + std::size_t(x);
                if (before[pixel - 1] || before[pixel + 1] || before[pixel - std::size_t(width)] || before[pixel + std::size_t(width)]) whole[pixel] = 1;
            }
    }
    auto line = outline_of(whole, width, height);
    if (broad)
        for (std::size_t at = 0; at < line.size(); ++at)
            if (whole[at] && !mask[at]) line[at] = kMarkLine;
    list_mark(list, std::move(line), width, left, top, colour, ui_height());
    if (!locked) return;
    constexpr int kArrow = 7, kAcross = 2 * kArrow + 3, kDown = kArrow + 2;   // a point down over its head, black round the edge
    std::vector<std::uint8_t> arrow(std::size_t(kAcross) * std::size_t(kDown), 0);
    for (int row = 0; row < kDown; ++row)
        for (int off = -row; off <= row; ++off)
            arrow[std::size_t(kDown - 1 - row) * std::size_t(kAcross) + std::size_t(kArrow + 1 + off)] = std::abs(off) == row || row == kArrow + 1 ? kMarkBlack : kMarkLine;
    const int foot = std::max(box[1] - 5, kArrow + 2);
    list_mark(list, std::move(arrow), kAcross, (box[0] + box[2]) / 2 - kArrow - 1, foot - kDown + 1, colour, ui_height());
}

void list_composite(DrawList& list, int screen_w, const Scene::PlayerAnim& anim, const d2d::palette::Palette& pal, int dir_want,
                    std::uint32_t elapsed_ms, int anchor_x, int anchor_y, int trans, bool last_shown, const Tint* tint, int unit_effect, const LayerLook& look) {
    bool listed = false;
    composite_frames(anim, dir_want, elapsed_ms, [&](const d2d::dcc::Frame& frame, const d2d::cof::Layer* layer) {
        const int effect = layer ? d2d::rules::layer_effect(unit_effect, anim.effect[layer->type]) : d2d::rules::kNoEffect;
        const int mode = trans >= 0 ? trans : layer_trans(layer, effect);
        if (!look) listed |= list_frame(list, screen_w, frame, pal, anchor_x, anchor_y, mode, tint);
        else {
            const auto [layer_pal, layer_tint] = look(effect >= 0 || (layer && layer->transparent));
            listed |= list_frame(list, screen_w, frame, *layer_pal, anchor_x, anchor_y, mode, layer_tint);
        }
    }, last_shown);
    // D2D_ANIM_LOG counts what reached the screen, not what loaded (the Tree of Inifuss loaded and drew nothing).
    if (listed && !anim.noted && !anim.kind.empty()) { anim.noted = true; Scene::note_drawn(anim.kind, anim.name); }
}

void draw_composite(const Canvas& framebuffer, const Scene::PlayerAnim& anim, const d2d::palette::Palette& pal, int dir_want,
                    std::uint32_t elapsed_ms, int anchor_x, int anchor_y, int trans, bool last_shown) {
    framebuffer.view([&](DrawList& list) { list_composite(list, fb_width(framebuffer), anim, pal, dir_want, elapsed_ms, anchor_x, anchor_y, trans, last_shown); });
}

}  // namespace d2d::client
