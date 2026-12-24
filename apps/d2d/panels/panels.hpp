// SPDX-License-Identifier: GPL-3.0-or-later
// In-game panels: inventory, character, HUD, stash/cube, belt, automap, waypoints.
#pragma once

#include "common.hpp"
#include "input/touch/quest_notice.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include <ai/units.hpp>
#include <ammo_alert.hpp>
#include <automap_cells.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <dc6.hpp>
#include <durability_alert.hpp>
#include <item_text.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <use_marks.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <set>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::client {

// An item's hover text kept for the frame's late draw, over every panel
// (FUN_00502280's one buffer: the last kept wins). No lines: none kept.
struct KeptHover { std::vector<TextLine> lines; int left = 0, right = 0, top = 0, bottom = 0; };
void draw_kept_hover(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const KeptHover& kept);

// The inventory panel (inventory.txt "<Class>2" layout, invchar6.dc6):
// grid items (panel 1) centred in their w x h cell block, equipped items
// centred in their body slot's box. Palette: the act's, like the world.
// The item under (mx, my) gets its hover text.
// Items draw through their inventory colormap (Scene::item_pal).
// Weapon switch set II (expansion, FUN_0048edf0 / FUN_004845a0): the tab
// art (invchar6Tab.dc6) frame 0 over the left hand's box, 1 over the
// right's, each 5 left and its bottom 4 below the box's (0x722100..0x72210c);
// the two hands' items 4 right, 4 up.
// (the Cube: draw_storage)
void draw_inventory(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const Scene::InvLayout& layout,
                    const std::vector<d2d::d2s::Item>& items, int mouse_x = -1, int mouse_y = -1, const d2d::rules::Wearer* wearer = nullptr,
                    const std::function<std::string(const d2d::d2s::Item&)>* price = nullptr, bool weapon_set_two = false,
                    const d2d::d2s::Header* header = nullptr,    // the player's quest words (tint_cells)
                    bool player_state_36 = false,                // the player in state 0x36 (View::uninterruptable): every grid item red
                    KeptHover* tip = nullptr,                    // set: the hover text goes here (draw_kept_hover); null: drawn at once
                    const std::vector<d2d::rules::UseMark>* use_marks = nullptr,    // items with the client's use mark: red (use_marks.hpp)
                    bool repairing = false,                      // a store's repair button on: an empty hand's box picks its two-hander (arm_box_item)
                    bool storage_open = false);                  // the stash or the Cube is up too (HoverPlace)

// The grid's items sit on a colour (FUN_00483ff0 -> FUN_004839d0): each cell
// filled at 25 % over what's there (draw mode 0). Red (kind 0) when the wearer
// can't use it (FUN_0062eaf0), item flag 0x4 (FUN_006280a0 at 0x48424f),
// FUN_004c2240 (0x48425a, the item in ECX: FUN_00625760(item, 2), a child stat
// list flagged 2, or the client player in state 0x36), or flags 0x100 / 0x4000
// (FUN_0062a4e0). Dull red (kind 4) when flag 0x10 is clear. Blue (kind 2)
// otherwise, and red again for an identified quest consumable its quest holds
// back (FUN_00483f80). Green (kind 1) when this is the grid item under the
// cursor (0x7bcbf4 with 0x7bcbe4 set). FUN_00483960's colours are the nearest
// palette entry of (0x80, 0, 0), (0, 0x80, 0), (0, 0, 0x80), (0x80, 0x40, 0x40);
// the first, third and fourth are act 1's 0x08 / 0xea / 0x4d, and green is
// that lookup on the palette in use. Its red for cursor mode 8 with
// Items.txt Transmogrify clear (0x48417a) never runs: mode 8 is only
// FUN_00468040 with EDX set, and both its calls clear EDX (stubs.md).
// The flag-2 child list is FUN_004c21f0's: a click that picks an item up or
// moves it puts one (state 0x36's, expiry 0xc) on that item until the client's
// stat-list sweep drops it (char-panel.md "Grid colours"). A cursor-held item is
// never in the walk (FUN_0063e020 == 1 is the grid node), and the caller passes
// no mouse while one is held. The right-click use's list (FUN_00487740) is the
// session's use_marks, which draw_inventory passes as stat_list_flag_2; the
// other callers of FUN_004c21f0 aren't read (char-panel.md "Grid colours").
inline void tint_box(std::vector<std::uint8_t>& framebuffer, const std::array<int, 4>& rect, const std::array<int, 3>& tint) {
    const int screen_w = fb_width(framebuffer);
    for (int y_pos = std::max(rect[1], 0); y_pos < std::min(rect[1] + rect[3], ui_height()); ++y_pos)
        for (int x_pos = std::max(rect[0], 0); x_pos < std::min(rect[0] + rect[2], screen_w); ++x_pos) {
            auto* pixel = &framebuffer[(std::size_t(y_pos) * std::size_t(screen_w) + std::size_t(x_pos)) * 4];
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t((tint[channel] + 3 * pixel[channel]) / 4);
        }
}

inline void tint_cells(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Item& item, const d2d::rules::Wearer& wearer,
                       const std::array<int, 4>& rect, const d2d::d2s::Header* header = nullptr, bool under_cursor = false,
                       bool stat_list_flag_2 = false, bool player_state_36 = false) {
    const auto green_of = [&]() -> std::array<int, 3> {
        const auto& loaded = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
        const auto colour = loaded[loaded.nearest(0, 0x80, 0)];
        if (colour.r != 0 || colour.g != 0 || colour.b != 0) return { int(colour.r), int(colour.g), int(colour.b) };
        return { 0, 0x80, 0 };   // FUN_00483960's green, before the nearest-palette lookup
    };
    const bool usable = d2d::rules::meets_requirements(scene.rules, item, wearer, d2d::game::required_level(scene, item, wearer.cls)) && !(item.flags & 0x4100u);
    const bool held_back = item.identified && header && d2d::game::quest_item_held_back(item.code, *header);
    const bool blocked = !usable || (item.flags & 0x4u) != 0 || stat_list_flag_2 || player_state_36 || held_back;
    int kind = 2;
    if (under_cursor) kind = 1;
    else if (blocked) kind = 0;
    else if (!item.identified) kind = 4;
    std::array<int, 3> tint = { 144, 0, 0 };   // act 1's 0x08
    if (kind == 1) tint = green_of();
    else if (kind == 2) tint = { 24, 0, 104 };   // act 1's 0xea
    else if (kind == 4) tint = { 140, 64, 64 };   // act 1's 0x4d
    tint_box(framebuffer, rect, tint);
}

// What lights under the item in hand (rules::HeldPlace's kinds; -1 nothing), drawn over the items of the panel it's on.
struct HeldMark {
    static constexpr int kBelt = -1;
    int kind = -1, panel = 0;                                 // an item_panel (the body with the inventory), or kBelt
    std::array<int, 4> rect{};                                // left, top, width, height
};
void draw_held_mark(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const HeldMark& mark, int panel);

// Character panel (left of the inventory: the left panels' spot is
// (panel_dx(), panel_dy()), screen.hpp). Art: invchar6.dc6 frames 0..3. Label and value boxes are
// game.exe's own tables — labels {x0, y, x1, string id} at 0x724818
// (18-byte records), values {x0, y, x1, stat id} at 0x724928 — in panel
// coordinates; text is centred in [x0, x1].
struct PanelText { int left, y, right, id; };
constexpr PanelText kCharLabels[] = {
    {  11,  44,  52, 0xfd9 }, {  65,  44, 180, 0xfda }, { 193,  44, 308, 0xfdb },
    {  10,  97,  73, 0xfdc }, {  10, 160,  73, 0xfde }, { 174, 207, 268, 0xfe0 },
    {  10, 245,  73, 0xfe2 }, { 174, 245, 228, 0xfe3 }, { 174, 269, 228, 0xfe4 },
    {  10, 307,  73, 0xfe5 }, { 174, 307, 228, 0xfe6 }, { 190, 346, 268, 0xfe7 },
    { 190, 370, 268, 0xfe8 }, { 190, 395, 268, 0xfe9 }, { 190, 419, 268, 0xfea },
};
constexpr PanelText kCharValues[] = {
    {  13,  59,  53, 12 }, {  67,  59, 180, 13 }, { 195,  59, 308, 30 },
    {  77,  99, 112,  0 }, {  77, 161, 112,  2 }, { 273, 209, 307, 31 },
    {  77, 247, 112,  3 }, { 232, 246, 267, 11 }, { 273, 246, 308, 10 },
    { 232, 270, 267,  7 }, { 273, 270, 308,  6 }, {  77, 308, 112,  1 },
    { 232, 308, 267,  9 }, { 273, 308, 308,  8 }, { 273, 348, 307, 39 },
    { 273, 372, 307, 43 }, { 273, 396, 307, 41 }, { 273, 420, 307, 45 },
};
// The left / right skill's attack blocks (FUN_004ed570): {x0, y, x1} at
// 0x72d840, 6 per block: name, "Damage", its value, the attack rating
// label, unused, its value. id is unused.
constexpr PanelText kAttackBlock[] = {
    { 162,  93, 258, 0 }, { 162, 101, 258, 0 }, { 263,  98, 307, 0 }, { 162, 160, 270, 0 }, { 162, 163, 270, 0 }, { 270, 160, 310, 0 },
    { 162, 117, 258, 0 }, { 162, 125, 258, 0 }, { 263, 122, 307, 0 }, { 162, 184, 270, 0 }, { 162, 187, 270, 0 }, { 270, 184, 310, 0 },
};

// Stat point buttons, from game.exe's table at 0x724a48 (14-byte records
// {u32 x, u32 y, u32 pressed, u16 stat}): the button's bottom-left in panel
// coordinates, and the stat a click spends on. Hit box x in (x, x+40),
// y in (y-22, y) (FUN_004a7720 / FUN_004a78c0).
struct StatButton { int x, y, stat; };
constexpr StatButton kStatButtons[4] = { { 117, 105, 0 }, { 117, 167, 2 }, { 117, 253, 3 }, { 117, 315, 1 } };

// The button's art on the screen, its socket's edge with it (draw_char_panel): left, top, width, height.
[[nodiscard]] inline std::array<int, 4> stat_button_box(const StatButton& button) { return { panel_dx() + button.x + 5, panel_dy() + button.y - 29, 35, 35 }; }
// The boxes on the character panel whose hover tells a chance to hit (draw_char_tooltips), from the panel's corner: both
// attack ratings and defense.
inline constexpr std::array<std::array<int, 4>, 3> kRatingRows{ { { 160, 144, 153, 21 }, { 160, 168, 153, 21 }, { 160, 192, 153, 21 } } };

// The stat button under (mx, my) (screen), or -1.
int stat_button_at(int mouse_x, int mouse_y);

void draw_char_panel(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Stats& stats,
                     const PanelStats& panel,
                     std::string_view name, int class_idx, int pressed_button = -1);

// The bottom HUD, as game.exe's 800x600 path draws it (FUN_004983d0 for
// the bar, FUN_00496f80 / FUN_00497110 for the globes). All cels are
// bottom-anchored on the screen's bottom edge:
//   bar: frame 0 (life housing) at x 0, frames 1..4 at 400-235, -107,
//   +21, +149, frame 5 (mana housing) at 800-117; the 48px gaps are the
//   skill buttons.
//   globes: fill = cur * 80 / max rows of hlthmana frame 0 (life; 2 when
//   poisoned) / 1 (mana), bottom at H-13, x 29 / W-111; then the glass
//   (overlap frame 0 at x 28, bottom H-5; frame 1 at W-110, bottom H-9).
//   life: at least 2 rows while alive; hlthmana frame 2 poisoned (state 2).
//   With a healthpot / manapot (state 100 / 0x6a) on, first a preview up
//   to its stat 0x4a / 0x1a x 80 / 100 rows (at most 80) in frame 0 / 1,
//   draw mode 0, over the rows the fill leaves.
//   exp bar (FUN_00498ea0): (exp - prev) * 119 / (next - prev) px, two
//   lines at H-38 / H-37 from W/2-144 in palette index 255; none at the
//   max level.
//   run button (FUN_00497480): runbutton frame 0 walk / 2 run (+1 held
//   under the cursor), x W/2-145, bottom H-10.
//   stamina bar (FUN_004975b0): cur * 102 / max px by 18 at (W/2-127,
//   H-27), draw mode 2; gold (FUN_004fb180(f4, c0, 4c)), red under 25 px,
//   blue over max.
//   hover (FUN_00502280, centred, bottom): "Stamina: %d / %d" at W/2-76,
//   H-52; "Experience: %u / %u" at W/2-146, H-51; "Run" at W/2-145,
//   H-23 (FUN_00497300), then 0x1052 " (%s)" with the key's name for
//   each bound key of Toggle Run (0x23), slot 1's then slot 0's (0x49735d,
//   0x4973b6): `run_keys`. FUN_00502280 only keeps the text: the frame's
//   FUN_00503000 draws it after the mini-panel (FUN_00456ee0), so with
//   `hovers` set they go there to be drawn as late. Globes (FUN_00498120):
//   "Life: %d / %d" / "Mana: %d / %d" plain, centred on 65 / W-80,
//   bottom H-95, drawn on the spot, under the cursor or with its "Show
//   HP / MP Text" on (rules::globe_clicked).
// The maxima include what's worn (Fight::item_max).
// The shown life / mana / stamina glide (FUN_00496dd0: rules::glide) on
// the client's frame (`frame`, 25 a second).
// The skill buttons' icons aren't this draw's: SkillBar (skills/bar.hpp)
// draws them, as FUN_004a9870 (skills.md "Skill HUD").
struct HudHover { int centre = 0, bottom = 0; TextLine line; };   // a bar's hover text, centred on `centre`
struct GlobeText { int centre = 0; std::string text; };            // a globe's "Life: / Mana:" line, centred on `centre`
struct Hud { bool poisoned = false, running = false, run_down = false, weapon_set_two = false, hidden = false, left_open = false, right_open = false, stamina_blue = false, stamina_shrine = false;
             std::array<std::string, 4> belt_keys{};     // the keys bound to Use Belt 1..4, by name (draw_belt)   // weapon_set_two: the inventory shows switch set II; hidden: local co-op's (the portraits instead); left / right_open: a panel on that side (the 800 border frame); stamina_blue / stamina_shrine: the View's
             const d2d::d2s::Header* header = nullptr;    // the player's: its quest words (the grid's tint, tint_cells)
             std::uint32_t frame = 0;                     // the client's frame (the shown values' glide)
             bool pad_bar = false;                       // the pad is playing: the mini-panel strip stays hidden until the mouse or keyboard returns
             std::vector<HudHover>* hovers = nullptr;    // set: the bars' hover texts go here, for the frame's late draw (draw_hud_hovers); null: drawn at once
             int life_preview = 0, mana_preview = 0;     // View::life_preview / mana_preview: the potions' preview fill
             bool life_text = false, mana_text = false;  // "Show HP Text" / "Show MP Text" (0x7befdc / 0x7befe0): the globe's text without the cursor on it
             int holy_shield = 0;                        // effective Holy Shield level while state 0x65 is on, else 0 (FUN_00485be0)
             std::array<std::string, 2> run_keys{};      // Toggle Run's keys by name, slot 1 then slot 0; empty: unbound (FUN_00497300)
             bool touch_inv_anchor = false, touch_store_right = false, touch_compact = false;     // touch: classic panel X (flags stay off)
             bool uninterruptable = false;               // View::uninterruptable: the player in state 0x36 (the grid's tint)
             bool pad_tips = false;                      // a pad is playing: the shop's hover text goes to item_tip too
             KeptHover* item_tip = nullptr;              // set: the inventory's and storage's item hover text goes here, for the frame's late draw
             int tohit_class = 0x13, behit_class = 0x13;   // the char panel's hover monsters (0x711f90 / 0x711f94, FUN_00466de0)
             const std::vector<d2d::rules::DurabilityIcon>* durability_icons = nullptr;    // this frame's durability alerts (draw_durability_icons)
             const std::vector<d2d::rules::AmmoIcon>* ammo_icons = nullptr;                // and its ammunition alerts (draw_ammo_icons)
             const std::vector<d2d::rules::UseMark>* use_marks = nullptr;                  // the items just asked to be used (the grid's tint)
             int warp_fade = 0;                                                            // the warp fade's alpha byte (rules::WarpFade), 0 none
             WarpLabel* warp_label = nullptr;                                              // the cursor's warp, its name drawn when no unit took the cursor
             const std::function<void()>* under_control_panel = nullptr;                   // panels drawn just before the HUD, which goes over them (the skill tree)
             std::vector<GlobeText>* globe_texts = nullptr;                                // set: the globes' texts go here, drawn after the level buttons (draw_globe_texts); null: at once
             bool gold_box = false;                                                        // the gold box is up: no item under the cursor in the grids (no tip, no green)
             int transmute_flash_frame = -1;                                               // rules::TransmuteFlash::frame_at this draw, -1 none
             bool transmute_flash_held = false;                                            // rules::TransmuteFlash::holds_tint: the Cube's grid untinted
             HeldMark held_mark{}; };
// The Help button (FUN_00495180) and its caption over it (FUN_00495030, the level buttons' font).
void draw_help_button(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::string& caption, bool down);
void draw_hud_hovers(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<HudHover>& hovers);
// The globes' texts, plain in Font16 with their bottom H-95 (FUN_00498120).
void draw_globe_texts(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<GlobeText>& texts);
// The worn items' durability alerts (rules::durability_icons), each a
// PANEL\DuroIcon frame by its bottom-left.
void draw_durability_icons(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::rules::DurabilityIcon>& icons);
// The hands' ammunition alerts (rules::ammo_icons), PANEL\Invwarn frames the same way.
void draw_ammo_icons(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::rules::AmmoIcon>& icons);
// The char panel's hover percentages under the mouse (FUN_004a7ae0: the chance to hit by attack line;
// FUN_004a7180: to block and to be hit, on the defence), against the client's hover monsters (Hud).
void draw_char_tooltips(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Stats& stats,
                        const PanelStats& panel, const Hud& hud, int mouse_x, int mouse_y);
void draw_hud(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Stats& stats,
              const Hud& hud = {}, int mouse_x = -1, int mouse_y = -1);
// The run button's hit box (FUN_00497440): x W/2-145..W/2-128 by
// H-28..H-8. A press plays Sounds.txt 4 (FUN_004b9a00); the release over
// it toggles run (FUN_004996a0 → FUN_0044be80).
inline bool over_run_button(int mouse_x, int mouse_y) { return mouse_x >= ui_width() / 2 - 0x91 && mouse_x <= ui_width() / 2 - 0x80 && mouse_y >= ui_height() - 0x1c && mouse_y <= ui_height() - 8; }

// The red New Stats / New Skills buttons over the HUD while stat 4 / 5
// are unspent (UI 6 / 7, set each frame by FUN_004a64c0; drawn by
// FUN_004a6b30 / FUN_004a6e60). x is the socket's left, -1 hidden:
// stats at 40 (W/2+40 with a left panel open), skills at W-73 (W/2-73
// with a right one); both hidden with both sides open or a store, stats
// with the character panel, skills with the tree. levelsocket frame 0
// bottom at H-105, level frame 0 (1 held and under the cursor) at x+3,
// bottom H-109; the label (3986 / 3987) centred on the socket, bottom
// H-142.
// At 800x600 they are two sockets of the control panel's, there for good (FUN_004a6a70, FUN_004a6da0): `on_panel`, lit and
// taking a press only while there are points (UI 6 and 7 register the clicks, 0x4557f1, 0x45581b).
struct LevelButtons {
    int stats_x = -1, skills_x = -1;
    bool stats_down = false, skills_down = false;
    bool on_panel = false, stats_lit = true, skills_lit = true;
};
LevelButtons level_buttons(const d2d::d2s::Stats& stats, bool left_open, bool right_open, bool char_open, bool tree_open, bool store_open, bool panel_shown);
// The hit boxes (FUN_004a6580 / FUN_004a6630), both edges excluded:
// x+1..x+33 by H-138..H-103 (stats), x+1..x+32 by H-137..H-103 (skills). On the panel (FUN_004a65e0, FUN_004a6690) x+1..x+33 by H-41..H-9.
inline bool over_panel_button(int x, int mouse_x, int mouse_y) { return mouse_x > x && mouse_x < x + 0x22 && mouse_y > ui_height() - 0x2a && mouse_y < ui_height() - 8; }
inline bool over_stats_button(int x, int mouse_x, int mouse_y) { return x >= 0 && mouse_x > x && mouse_x < x + 0x22 && mouse_y > ui_height() - 0x8b && mouse_y < ui_height() - 0x66; }
inline bool over_skills_button(int x, int mouse_x, int mouse_y) { return x >= 0 && mouse_x > x && mouse_x < x + 0x21 && mouse_y > ui_height() - 0x8a && mouse_y < ui_height() - 0x66; }
inline bool over_stats_button(const LevelButtons& buttons, int mouse_x, int mouse_y) { return buttons.on_panel ? over_panel_button(buttons.stats_x, mouse_x, mouse_y) : over_stats_button(buttons.stats_x, mouse_x, mouse_y); }
inline bool over_skills_button(const LevelButtons& buttons, int mouse_x, int mouse_y) { return buttons.on_panel ? over_panel_button(buttons.skills_x, mouse_x, mouse_y) : over_skills_button(buttons.skills_x, mouse_x, mouse_y); }
void draw_level_buttons(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const LevelButtons& buttons, int mouse_x, int mouse_y);

// The stash panel: art frames 0..3 as 2x2 at the left-panel spot, items
// (location 0, panel 5) in the inventory.txt bank grid.
// The classic game's (FUN_0044dcc0 0) is inventory.txt record 8 + 0x10 at
// 800x600 ("Bank Page2"), the expansion's record 0xc + 0x10 ("Big Bank
// Page2"): FUN_004835b0 loads both through FUN_0065c1f0 (record + 0x10 x the
// resolution), and the grid tint (FUN_00483ff0) and the click test
// (FUN_004912a0) take one by that flag. Its art: stash_art_spot; its close button and gold:
// storage_close.hpp.
// Rect {x, y, w, h} of a stored item in a grid layout.
std::array<int, 4> grid_rect(const Scene& scene, const Scene::InvLayout& layout, const d2d::d2s::Item& item);

// A left-side storage panel: the stash (panel 5) or the cube (panel 4).
// The Cube's also has its Transmute button (FUN_0048edf0, state 0xe).
// With `grid` and a wearer, each item's cells are tinted as the inventory's
// (tint_cells: grid's header, uninterruptable and use_marks); null, none.
void draw_storage(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::d2s::Item>& items,
                  const d2d::dc6::Sprite& art, const Scene::InvLayout& layout, int panel,
                  int mouse_x, int mouse_y, const d2d::rules::Wearer* wearer, bool transmute_down = false,
                  KeptHover* tip = nullptr, const d2d::game::HoverPlace& place = {},    // as draw_inventory's
                  const Hud* grid = nullptr);
// Over the Cube's Transmute button (FUN_0048a000)?
bool transmute_at(const Scene& scene, int mouse_x, int mouse_y);
[[nodiscard]] std::array<int, 4> transmute_box(const Scene& scene);   // left, top, width, height

// A trade with another player (a joined game; NetGame::Trade's state):
// 1 / 2 a box (waiting on them / their request, accept or decline);
// 3.. the window in the left-panel spot, PANEL\trade, their offer in
// "Trade Page 1-2" (items' panel 100), ours in "Trade Page 2-2" (101),
// Accept Trade and Cancel where game.exe has them (FUN_004b8730's boxes,
// tooltips 0x1023 / 0x1022), their accept beside their grid.
// Gold: a click on our bar opens the gold box (store.hpp GoldBox, mode 2).
enum class TradeClick { kNone, kAccept, kDecline, kOurGrid, kGold };
void draw_trade(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int state, const std::string& with, const std::string& our_name,
                const std::vector<d2d::d2s::Item>& theirs, const std::vector<d2d::d2s::Item>& ours, std::uint32_t their_gold,
                std::uint32_t our_gold, const std::string* typing, int mouse_x, int mouse_y, const d2d::rules::Wearer* wearer,
                int difficulty = 0);   // the game's: a quest item from an easier one is red
TradeClick trade_click(const Scene& scene, int state, int mouse_x, int mouse_y);
// What trade_click takes, as {x0, y0, x1, y1} boxes: the buttons, the gold
// box and each cell of our offer's grid (a pad's hops).
std::vector<std::array<int, 4>> trade_boxes(const Scene& scene, int state);

// The belt: items in location 2 keep their slot (0..15, 4 per row) in the
// column field and sit centred in the belt's belts.txt boxes. Row 1 is the
// HUD strip; with the popup open (0x499136) each further row gets a
// ctrlpnl_popbelt frame 0, bottom-anchored at x W/2+21, bottom H-41-32i,
// and its items. Hovering an item shows its hover text. Over a first-row
// useable item (Items +0x11d, FUN_00628c20) the key bound to that slot's
// Use Belt (0x722404; keys::label_key) in font 1, gold (4), cut to
// 28 px, at its box's left + 2, baseline bottom - 2 (FUN_00499040).
void draw_belt(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::d2s::Item>& items,
               int mouse_x, int mouse_y, const d2d::rules::Wearer* wearer, bool popup, const std::array<std::string, 4>& keys = {}, bool pad_bar = false,
               const std::function<std::string(const d2d::d2s::Item&)>* price = nullptr);   // price: a store's sell value, on top of the hover

// The automap (UI\automap.cpp). Each revealed tile adds one cell
// (FUN_00457cf0): its cel from AutoMap.txt (FUN_0061fff0) at the tile's
// world pixel position ((x - y) * 80, (x + y) * 40) / 10, lower walls
// (orientation > 15) 24 further down. Drawn (FUN_00459700/FUN_00459440)
// at cell - scroll, scroll = player's world pixels / 10 - screen / 2 +
// (40, 15), with DC6's bottom-left anchoring.
// What comes in, when, and its cel: automap_reveal.hpp.
// The towns of acts 2, 4 and 5 add their miniature (list 3, in the
// layer's cel_file; automap_town).
// One automap per Levels.txt Layer: the town and the act 1 wilderness
// share layer 0, so the map shows them together; cells sit in act
// coordinates.
// A cell goes in its list's tree (FUN_00457b00; rules/automap_cells.hpp)
// unless the one it meets at its (x, y) has its cel group (0x711258 ->
// 0x7a3150), or it has none.
// Saved next to the character (d2s_automap.hpp): load_automap reads the
// layer's cells in, save_automap appends the ones added since.
struct Automap {
    struct Cell { int cel, x, y; int list = 0; bool saved = false; };   // list: 0 floors, 1 walls, 2 units, 3 miniatures
    std::vector<Cell> cells;
    std::array<d2d::rules::AutomapTree, 4> trees;                  // each list's cell tree (FUN_00457b00), which admits a cell
    int cel_file = 0;                                              // list 3's: 0 none, 1..3 a town's miniature (layer +4)
    bool open = false;
    bool add(const Cell& cell);
    // The options (Options -> Automap and the key config's functions;
    // automap.md "Options"): size 0 full / 1 mini (0x7a5150, div 10 / 20),
    // fade 0 no / 1 centre / 2 everything / 3 auto (0x7a51a8), party
    // marks and names (0x7113e4 / 0x7113e8), the mini map on the left
    // ("AutoMap Left", 0x7a51e0).
    int mini = 0, fade = 0;
    bool center = true, party = true, names = true, left = false;
    // Set each frame by the game: the side a panel is open on (0x7a5210:
    // 1 right, 2 left, 0 none or both), in town, portraits shown, the
    // units' marks (FUN_00459bc0's colour as (R, G, B), a name over it in
    // name_rgb) and the top right's lines (FUN_0045ad60). `covered`: both
    // sides or a store / stash / cube (0x7a5210 3), when it isn't drawn.
    int panel_side = 0;
    bool in_town = false, portraits = false, covered = false;
    struct Mark { float x = 0, y = 0; std::array<int, 3> rgb{}; std::string name; std::array<std::uint8_t, 3> name_rgb{}; };
    std::vector<Mark> marks;
    std::vector<std::string> lines;
};

// Interchangeable cels (0x711258, cel then group): rules/automap_cells.hpp.
inline constexpr const auto& kCelGroups = d2d::rules::kAutomapCelGroups;
// The player mark's outline (0x6d6638), half-scale steps.
inline constexpr int kMark[13][2] = { {0,-1},{2,-2},{4,-1},{2,0},{4,1},{2,2},{0,1},{-2,2},{-4,1},{-2,0},{-4,-1},{-2,-2},{0,-1} };

// FUN_0061fff0: the first AutoMap.txt record of the level's type and the
// tile's orientation whose main index (0xff any) and sub range (0xff any)
// take it, and one of its cels (up to the first -1) by `seed`; -1 none
// (the seed not stepped).
int automap_cel(const Scene& scene, const Level& level, int orientation, int main, int sub, d2d::rules::Rng& seed);

// The objects the view draws with an Objects.txt AutoMap cel, and the
// level's monsters with a MonStats2 automapCel, into list 2 (FUN_00458dc0
// -> FUN_00457e80), the player at (player_x, player_y) cells.
void automap_icons(const GameData& game_data, const Level& level, Automap& automap, float player_x, float player_y,
                   const std::vector<UnitState>& states, std::span<const d2d::game::Monster> monsters = {}, const d2d::game::Spawning* spawning = nullptr);

void draw_automap(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const Automap& automap, float player_x, float player_y);

// The layer's saved cells into `automap` (FUN_00458750), and its new ones
// out (FUN_004584c0); `dir` "" saves nothing.
// `cel_counts`: MaxiMap's, then the miniatures' (read_automap's cut); -1 unchecked.
void load_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, std::uint32_t map_seed, int layer,
                  const std::array<int, 4>& cel_counts);
// The cel counts load_automap checks, from the scene's cel files.
std::array<int, 4> automap_cel_counts(const Scene& scene);
// The town on `layer`, once built (game.exe: as its level comes up), adds
// its miniature: rules::automap_miniature's cells in list 3, and the
// layer's cel file (FUN_004591a0).
void automap_town(Automap& automap, const GameData& game_data, int layer);
void save_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, std::uint32_t map_seed, int layer);

// The waypoint panel (FUN_0049c9c0; hit tests FUN_0049c490/0049c510),
// in the left-panel spot at 800x600 (+80, +60 on game.exe's numbers):
// - waygatebackground 2x2; act tabs at bottom 94, x 80 + {3, 67, 129,
//   191, 253} (expansion, 64 wide hits) or {3, 81, 159, 237} (80 wide),
//   frame 2i active / 2i+1 other, drawn only once the act is open
//   (quest 7, 15, 23, 26 done: the previous act's end);
// - up to 9 rows (0x7224e8, 6 ints each): icon at x 97, bottom 149 +
//   ~36i (frame 0 the level you're in, 3/4 activated / hovered, none
//   when not activated), name (Levels.txt LevelName) in font16 at x 160,
//   baseline 144 + 35i: grey not activated, blue hovered or current;
//   hover rows are activated ones, x 97..377, 30 tall from 120 + ~36i;
// - title centred at 240, baseline 108: "Choose your destination"
//   (0xf96) or "No Other Waypoints Activated" (0xf97);
// - cancel: buysellbtn frame 10/11 at 353, bottom 477 (hit 353..389,
//   447..481), "Cancel" (0x1022) on hover.
struct WaypointUI {
    bool open = false;
    int tab = 0, hover = -1, npc = -1;                // npc: the waypoint object touched
    bool cancel_down = false;
};
constexpr int kWpIconBottom[9] = { 89, 125, 161, 197, 234, 270, 306, 342, 378 };
constexpr int kWpTextBase[9]   = { 84, 119, 154, 189, 224, 259, 294, 329, 364 };
constexpr int kWpHitTop[9]     = { 60, 96, 132, 168, 205, 241, 277, 313, 349 };

bool waypoint_act_open(const d2d::d2s::Header& header, int act);

// Row under the cursor (activated waypoints only), or -1.
int waypoint_row_at(const Scene& scene, const WaypointUI& waypoints, const d2d::d2s::Header& header, int mouse_x, int mouse_y);

// Tab under the cursor (open acts only), or -1.
int waypoint_tab_at(const d2d::d2s::Header& header, bool expansion, int mouse_x, int mouse_y);

void draw_waypoints(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const WaypointUI& waypoints,
                    const d2d::d2s::Header& header, bool expansion, int current_level, int mouse_x, int mouse_y);

// The quest log (QuestLog.cpp: FUN_004a34f0 draws it), a left-hand panel
// where the character panel goes. Its table at 0x723f30 (16 bytes a quest:
// shown, icon, slot, act, name record, quest number): act, slot 0..5,
// icon (0x6da2c8's a1q1 ..), the quest's flags number, its name string.
struct QuestEntry { int act, slot, icon, quest, name; };
inline constexpr std::array<QuestEntry, 27> kQuestLog = { {
    { 0, 0, 0, 1, 3714 }, { 0, 1, 1, 2, 3715 }, { 0, 4, 2, 3, 3716 }, { 0, 2, 3, 4, 3717 }, { 0, 3, 4, 5, 3718 }, { 0, 5, 5, 6, 3719 },
    { 1, 0, 6, 9, 923 }, { 1, 1, 7, 10, 924 }, { 1, 2, 8, 11, 925 }, { 1, 3, 9, 12, 926 }, { 1, 4, 10, 13, 927 }, { 1, 5, 11, 14, 928 },
    { 2, 3, 12, 17, 930 }, { 2, 2, 13, 18, 931 }, { 2, 1, 14, 19, 932 }, { 2, 0, 15, 20, 933 }, { 2, 4, 16, 21, 934 }, { 2, 5, 17, 22, 935 },
    { 3, 0, 18, 25, 937 }, { 3, 2, 20, 26, 938 }, { 3, 1, 19, 27, 939 },
    { 4, 0, 21, 35, 22618 }, { 4, 1, 22, 36, 22622 }, { 4, 2, 23, 37, 22627 }, { 4, 3, 24, 38, 22633 }, { 4, 4, 25, 39, 22637 }, { 4, 5, 26, 40, 22641 },
} };
// The slots (0x723ea8, 16 bytes each): the icon's bottom-left, then its
// hit box's top-left (0x38 x 0x34, FUN_004a2630). The act tabs' x: the
// expansion's five (0x40 apart to click), the classic game's four (0x50);
// their bottoms at 33 / 32. The name's baseline and the description's
// first, 20 apart, 270 wide, from x 16 (0x724210..0x724218), in
// FontFormal11 (font 8).
struct QuestSlot { int x, y, hit_x, hit_y; };
inline constexpr std::array<QuestSlot, 6> kQuestSlot = { { { 26, 121, 32, 65 }, { 123, 121, 128, 65 }, { 220, 121, 224, 65 },
                                                            { 26, 218, 32, 163 }, { 123, 218, 128, 163 }, { 220, 218, 224, 163 } } };
inline constexpr std::array<int, 5> kQuestTabX = { 5, 0x43, 0x81, 0xbf, 0xfd };
inline constexpr std::array<int, 4> kQuestTabXClassic = { 5, 0x52, 0x9f, 0xec };
// The log's client state (QuestLog.cpp's globals).
// 0x4a3000, 0x4a3020, 0x4a3050, 0x4a3410: emptied as a game starts.
struct QuestLog {
    touch::QuestNotice touch_notice;
    bool open = false;                       // UI 0xf
    int act = 0, slot = -1;                  // the tab (0x7c0255) and the quest picked (0x7bf2b9)
    int pressed = -1;                        // the icon held down (0x7bf2b5)
    std::array<int, 5> remembered{ -1, -1, -1, -1, -1 };   // the last picked, by tab (0x7bf2bd)
    std::array<int, 5> pending{ -1, -1, -1, -1, -1 };      // the Quest Log button's quest, by tab (0x7bf280)
    std::array<int, 41> last_state{};        // each quest's state last read (0x7bf380): a change is news
    // Each finished quest's done animation (frames 1..24, 100 ms each,
    // cursor_questdone at the first), once a character: its end, or the log
    // shutting on it, sets the quest's bit 12 in the client's copy (0x4a3943,
    // FUN_004a2760) and tells the server (C->S 0x58), which saves it.
    std::array<int, 41> frame{};
    std::array<std::uint32_t, 41> frame_ms{};
    std::array<bool, 41> seen{};
    std::vector<int> watched;                // seen since they were last sent (cmd::QuestWatched)
    void watch(int quest) { seen[std::size_t(quest)] = true; watched.push_back(quest); }
    bool close_down = false, last_down = false;   // 0x7bf2b2, 0x7bf2b4
    // 0x7bf2b3: questlast replayed the picked quest's message (FUN_004a27d0);
    // till the log shuts (FUN_00455ae0 case 0xf) its presses do nothing and
    // the description isn't drawn.
    bool replayed = false;
    // The Quest Log button (UI 0x11) that a quest's news brings up while the
    // log is shut (FUN_004a2cb0): on, held (0x7bf2b0), and its quest waiting
    // for the log to open (0x7bf298 1).
    bool button = false, button_down = false, notified = false;
    d2d::rules::QuestLogStates sent{};       // the log states last told, to spot a new one (S->C 0x5d)
    bool sent_known = false;
    // The client's log state by quest as its 0x5d's set it (FUN_004a2cb0): an event's state byte (ev::QuestNews), a
    // View change for the quests not sent by event, the first View all of them. The log draws these.
    d2d::rules::QuestLogStates shown{};
};

// What the log says about a quest (d2d::rules::quest_text, FUN_004a1950).
using d2d::rules::QuestState;
using d2d::rules::QuestText;
using d2d::rules::quest_text;
// FUN_004a1950 as the log runs it: the text, and the quest's state kept
// (0x7bf380); `fresh` (+0x263) when that state is new.
QuestText quest_log_read(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, int quest, const QuestState& quest_state, bool& fresh);
// Opening (FUN_004a3fe0: FUN_004a2300, then FUN_004a3220(act, 0)): the tab
// of the player's act, as far as it's open; the animations start over.
void quest_log_open(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state, int player_act);
// Shutting (FUN_004a28d0 → FUN_004a2760): the tab's done animations count
// as seen.
void quest_log_close(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state);
// A tab clicked (FUN_004a3e40): another act, falling back to an open one.
void quest_log_tab(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state, int act, bool expansion);
// A quest's log state was sent (S->C 0x5d with no flags, FUN_004a2cb0): the
// log shut brings up the Quest Log button for it, the log open picks it if
// it's in the tab.
void quest_log_notify(QuestLog& quest_log, int quest);
// Its buttons on the bottom line (FUN_004a34f0): close (the store buttons'
// frames 10 / 11) at x 0x116 and questlast (replay the quest's message) at
// 0xe2, their bottoms 58 above the panel's; hit 0x116..0x139 by
// 0x188..0x1a9 (FUN_004a2690) and 0xe6..0x103 by 0x187..0x1a7
// (FUN_004a2610). 0: none, 1 close, 2 questlast. Hover texts "Close"
// (4144) centred at 0x128 and "Speech" (3720) at 0xf1, bottom 0x5f above
// the panel's.
inline int quest_button_at(int mouse_x, int mouse_y) {
    const int panel_x = mouse_x - panel_dx(), panel_y = mouse_y - panel_dy();
    if (panel_x >= 0x116 && panel_x < 0x116 + 0x24 && panel_y >= 0x188 && panel_y < 0x188 + 0x22) return 1;
    if (panel_x >= 0xe6 && panel_x < 0xe6 + 0x1e && panel_y >= 0x187 && panel_y < 0x187 + 0x21) return 2;
    return 0;
}
// The tab under a point in the panel (FUN_004a26f0): the top 0x1c rows, 0x40 a tab (0x50 in the classic game),
// each tab both edges in, so a shared edge is the left tab's.
constexpr int quest_tab_of(int panel_x, int panel_y, bool expansion) {
    if (panel_y < 0 || panel_y >= 0x1c || panel_x < 0 || panel_x >= 0x140) return -1;
    return panel_x == 0 ? 0 : (panel_x - 1) / (expansion ? 0x40 : 0x50);
}
inline int quest_tab_at(int mouse_x, int mouse_y, bool expansion) { return quest_tab_of(mouse_x - panel_dx(), mouse_y - panel_dy(), expansion); }
inline int quest_slot_at(int mouse_x, int mouse_y) {
    const int panel_x = mouse_x - panel_dx(), panel_y = mouse_y - panel_dy();
    for (int slot = 0; slot < 6; ++slot) {
        const auto& box = kQuestSlot[std::size_t(slot)];
        if (panel_x >= box.hit_x && panel_x < box.hit_x + 0x38 && panel_y >= box.hit_y && panel_y < box.hit_y + 0x34) return slot;
    }
    return -1;
}
// Returns true when a done animation starts (the caller plays
// cursor_questdone, Sounds.txt 14).
bool draw_quest_log(std::vector<std::uint8_t>& framebuffer, const Scene& scene, QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits,
                    const QuestState& quest_state, std::uint32_t now_ms, bool expansion, int mouse_x, int mouse_y);
// The Quest Log button (UI 0x11, FUN_004a2a80): levelsocket and the level
// button as New Stats', its label "Quest Log" (3928) centred over it. Its
// rows (0x7241c0, 20 bytes: x0, x1, y0, y1, the label's bottom; FUN_004a2900
// picks): x 40, or W/2+40 with only the left panel open; y H-195..H-160
// (label H-198), lower at H-140..H-105 (label H-143) with the character
// panel open. Not drawn with both panels open or the log up. Hit strictly
// inside (FUN_004a2970); pressed (cursor_button_click) and let go over it
// (FUN_004a4110) it goes and the log opens on its quest.
struct QuestLogButton { int x0 = -1, x1 = 0, y0 = 0, y1 = 0, label = 0; };
QuestLogButton quest_log_button(const QuestLog& quest_log, bool left_open, bool right_open, bool char_open);
inline bool over_quest_log_button(const QuestLogButton& button, int mouse_x, int mouse_y) {
    return button.x0 >= 0 && mouse_x > button.x0 && mouse_x < button.x1 && mouse_y > button.y0 && mouse_y < button.y1;
}
void draw_quest_log_button(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const QuestLogButton& button, bool held, int mouse_x, int mouse_y);

}  // namespace d2d::client
