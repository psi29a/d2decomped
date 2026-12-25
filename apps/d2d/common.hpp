// SPDX-License-Identifier: GPL-3.0-or-later
// Shared includes, screen/iso constants, blit helpers.
#pragma once

#include <font.hpp>

#include "game_api.hpp"

#include <dc6.hpp>
#include <palette.hpp>

#include <array>
#include <cmath>
#include <csignal>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

// Set to 1 by d2d_sigint_handler on SIGINT/SIGTERM; polled each frame.
// Declared at global scope because std::signal handlers must have C
// linkage. Defined further below.
extern volatile std::sig_atomic_t g_sigint_quit;

namespace d2d::client {

// D2 LoD 800×600 mode dimensions — matches TitleScreen.DC6, which ships
// pre-sliced into a 4×3 grid of sub-frames adding up to exactly 800×600
// (columns 256/256/256/32, rows 256/256/88).
constexpr std::uint32_t kScreenWidth = 800;
constexpr std::uint32_t kScreenHeight = 600;
// game.exe's text y (FUN_00502320) is the bottom of the font's glyph cell
// (font6's cells are 11 tall, the baseline on row 8); Font::draw takes the
// top. The char panel's rule (draw_char_panel), for every panel's text.
[[nodiscard]] inline int glyph_top(const d2d::font::Font& font, int bottom) {
    return bottom - (font.sheet().frames_per_direction() > 0 ? int(font.sheet().frame(0, 0).height) : font.line_height()) + 1;
}

// The frame being drawn: kScreenHeight tall on the menus, the in-game screen's height
// (screen.hpp) in the game. A widescreen view is wider than the screen, so a frame's stride
// is read from its size.
inline int g_fb_height = int(kScreenHeight);
[[nodiscard]] inline int fb_height() { return g_fb_height; }
[[nodiscard]] inline auto fb_width(const std::vector<std::uint8_t>& framebuffer) -> int {
    return int(framebuffer.size() / 4 / std::size_t(fb_height()));
}

// The widest widescreen view (ultra-wide), in logical pixels.
constexpr int kMaxViewWidth = 1400;

// The in-game view's logical width: kScreenWidth, or wider in widescreen
// (see main.cpp's resize handling). Read by the world's light grid and rain.
inline int g_view_width = int(kScreenWidth);

// What the last render_world drew, as game.exe's tile flag 0x20000 (its
// tile draws, FUN_004de410 / FUN_005130a0). The automap reveals only
// those, and only for the level they were drawn in (automap.md
// "Revealing").
// A tile drawn: its cell in render_world's level grid and where it came
// from, the Level::Pick or DS1 layer cell (nullptr: all of the cell's).
struct DrawnCell { int x, y; const void* source; };
// The warp record lit now (the cursor's warp, FUN_00466de0 -> FUN_0061ac50): its level, room and LvlWarp id.
struct WarpGlow { const Level* level = nullptr; int room = -1, id = -1; };
// The warp under the cursor this frame (ClientSession::warp_under_cursor): its Level::warps index (-1 none), its
// text (empty: too far to name), and the spot FUN_00502280 keeps it at (the 800-wide view's pixels: the box's
// middle, its bottom). The draw sets `shown` when no unit took the cursor: the cursor has the warp.
// A subtile's screen point less the view's centre (FUN_00643260: 16 / 8 pixels a subtile, its corner): what the
// cursor's pick measures from the player's (FUN_004673c0, squared pixels).
inline std::array<int, 2> subtile_screen(int sub_x, int sub_y, float view_x, float view_y) {
    const float dx = float(sub_x) / 5 - view_x, dy = float(sub_y) / 5 - view_y;
    return { int(std::lround((dx - dy) * (kIsoW / 2))), int(std::lround((dx + dy) * (kIsoH / 2))) };
}
// The cursor's warp: its LvlWarp index, name and label spot and its tile unit's subtile, for the pick against a drawn unit (rules::warp_takes_cursor); `kept`: it had the cursor last frame.
struct WarpLabel {
    int warp = -1; std::string text; int x = 0, y = 0; bool shown = false, kept = false;
    std::array<int, 2> sub{};
};
// The cursor's unit as the next frame finds it again: a monster (npc -10 - i), ground item (-1000 - i) or other
// player (-4000 - i) by its unit id, as that npc number is its place in this frame's list; the rest by npc number.
inline constexpr int kOwnPetNpc = -5000, kPartyPetNpc = -6000;   // View::pets, View::party_pets
struct CursorPick {
    int band = 0;
    std::uint32_t id = 0;
    bool operator==(const CursorPick&) const = default;
};
inline CursorPick cursor_pick(int npc, std::uint32_t id) {
    if (npc <= -10 && npc > -1000) return { -10, id };
    if (npc <= -1000 && npc > -2000) return { -1000, id };
    if (npc <= -4000 && npc > kOwnPetNpc) return { -4000, id };
    if (npc <= kOwnPetNpc) return { kOwnPetNpc, id };
    return { npc, 0 };
}
struct Drawn {
    const Level* level = nullptr;
    int panel_side = 0;                         // Automap::panel_side: a wall draws only in the other half (FUN_005130a0)
    std::vector<DrawnCell> cells;
    WarpGlow warp_glow;                         // set by the session before the frame's draw
    std::optional<CursorPick> cursor;           // the unit the cursor had last frame (none: nothing, or the warp)
    std::vector<CursorPick> pad_marks;          // a pad's: the foe its skill hits, what Interact takes. Set before the frame's draw
    std::optional<CursorPick> pad_lock;         // the foe the pad is locked on to: a gold line, and a mark over it
    float name_scale = 1.f;                     // the ground items' names, as many times game.exe's size
    bool names_some = false;                    // Show Items names only the ground items in named_items, not all of them
    std::vector<std::uint32_t> named_items;
};
inline Drawn g_drawn;

// Dev overlay toggled by devctl `debug collision`: blocked subtiles in red.
inline bool g_debug_collision = false;

// Palette-lookup blit: index 0 is transparent (skip), all other indices map
// through the supplied palette to real RGBA. Signed dest so negative offsets
// clip cleanly (logo frames have ox down to -180).
// `shade` scales the colour, 256 = as is (skill tree: greyed-out icons).
// `base` coloured `rgb`: each entry's brightness times the colour (a co-op
// player's cursor).
[[nodiscard]] d2d::palette::Palette tinted(const d2d::palette::Palette& base, std::uint8_t red, std::uint8_t green, std::uint8_t blue);

void blit_sprite(std::vector<std::uint8_t>& framebuffer,
                 const d2d::dc6::Frame& frame,
                 const d2d::palette::Palette& pal,
                 int dst_x, int dst_y, int shade = 256);

// Blit a frame at anchor+(frame.offset_x, frame.offset_y - height + 1):
// the cel's last row is anchor y + offset_y, as game.exe's FUN_006014c0
// (SRC/CelCmp.cpp) places every DC6 and DCC cel (docs/research/re/cels.md,
// tests/test_cel_anchor.cpp).
void blit_at_anchor(std::vector<std::uint8_t>& framebuffer,
                    const d2d::dc6::Frame& frame,
                    const d2d::palette::Palette& pal,
                    int anchor_x, int anchor_y);

// The same, half over what's there (draw mode 1: the PL2 50 % table).
void blit_half_at_anchor(std::vector<std::uint8_t>& framebuffer,
                         const d2d::dc6::Frame& frame,
                         const d2d::palette::Palette& pal,
                         int anchor_x, int anchor_y);

// Additive blit — D2's fire assets are drawn with TRANS_ADDITIVE. When a
// PL2 is available we resolve through Blizzard's authored
// MaxComponentBlend[fg][bg] table, which returns the palette index
// Blizzard picked for that combination (palette-preserving, exact match
// against the original renderer). Falls back to plain RGB-clamp additive
// when the caller has only a plain Palette — used by the credits path
// which doesn't need PL2 fidelity.
//
// Reading back the framebuffer to a palette index would require an RGB->
// index reverse lookup we don't have; instead the PL2 path samples the
// UNMODIFIED-so-far fg color for the src and treats the current fb pixel
// as bg by finding its closest palette index. To keep it fast and avoid a
// KD-tree, we short-circuit the common case: when bg is black (index 0,
// i.e. the fb has not been written since the last clear), additive(fg, 0)
// == fg — so we just plot pal[fg]. Otherwise fall back to RGB-clamp add.
// The fire is drawn early in the frame over the char-create bg (which is
// dark/near-black in the campfire pit), so this covers > 95% of pixels.
void blit_additive(std::vector<std::uint8_t>& framebuffer,
                   const d2d::dc6::Frame& frame,
                   const d2d::palette::Palette& pal,
                   const d2d::palette::Pl2* pl2,
                   int anchor_x, int anchor_y);

void paint_test_pattern(std::vector<std::uint8_t>& framebuffer);

// A DC6 background is often stored as a grid of sub-frames arranged
// left-to-right, top-to-bottom (D2 splits large images because DC6 frames
// each cap at 256×256 in practice). This lays them out side by side.
void blit_dc6_grid(std::vector<std::uint8_t>& framebuffer,
                   const d2d::dc6::Sprite& spr,
                   const d2d::palette::Palette& pal,
                   int origin_x, int origin_y,
                   int tiles_across);

// D2's base game/anim tick is 25 Hz — every animation rate in AnimData.d2
// is `25 * animRate / 256`. The frontend menu runs at that base rate;
// tying our advance to wall-clock ms keeps playback correct regardless of
// how fast we happen to be rendering (60 Hz, 120 Hz, headless, whatever).
constexpr std::uint32_t kBaseFrameMs = 40;   // 1000 / 25

}  // namespace d2d::client
