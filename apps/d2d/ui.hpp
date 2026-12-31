// SPDX-License-Identifier: GPL-3.0-or-later
// Frontend widgets: screen enum, buttons, mouse, NPC menus + speech, char-create state.
#pragma once

#include "common.hpp"
#include "frontend/create_rules.hpp"
#include "frontend/edit_input.hpp"
#include "panels/npc_menu_mouse.hpp"
#include "scene.hpp"

#include <class_anim.hpp>
#include <dc6.hpp>
#include <edit_box.hpp>
#include <hire_list.hpp>
#include <palette.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <shop_action.hpp>

#include <algorithm>
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <optional>
#include <span>
#include <string>
#include <vector>

namespace d2d::client {

// --- Screen state machine + mouse routing ---------------------------------

enum class Screen { Title, Credits, CharSelect, CharCreate, InGame, Video, Cinematics, OtherMultiplayer, TcpIp, Endgame, Trademark };

// A class on the char-create screen: game.exe's control state (rules::ClassAnimState: idle nu1, hovered nu2,
// forward fw, selected nu3, back bw), when it began, and the frame it shows (advance_char_states).
struct ClassUI {
    d2d::rules::ClassAnimState state = d2d::rules::kClassIdle;
    std::uint32_t state_start_ms = 0;
    int frame = 0;
};

// Class placement records: the kind-3 records game.exe builds the LoD
// classes from (FUN_00435580: FUN_0042f430(index), record 0x708d10 +
// index * 0x30). (x, y) is the sprite anchor; w x h isn't used (see
// render_charcreate). Order matches Scene::class_anims (BA, NE, PA, AM,
// SO, DZ, AS). Records:
//   AM 0x70b050  NE 0x70af00  AS 0x70b440  BA 0x70af30
//   PA 0x70b020  SO 0x70aff0  DZ 0x70b470
struct ClassPos { int x, y, width, height; };
constexpr ClassPos kClassPos[7] = {
    {400, 330, 88, 184},   // Barbarian
    {301, 333, 88, 184},   // Necromancer
    {521, 339, 88, 184},   // Paladin
    {100, 337, 88, 184},   // Amazon
    {626, 353, 88, 184},   // Sorceress
    {720, 370, 88, 184},   // Druid
    {232, 364, 88, 184},   // Assassin
};
// Fallbacks used when string.tbl can't resolve a class-name key. Order
// matches Scene::class_anims (BA, NE, PA, AM, SO, DZ, AS).
constexpr const char* kClassKey[7] = {
    "Barbarian", "Necromancer", "Paladin", "Amazon",
    "Sorceress", "Druid",       "Assassin",
};
// The screen's class order (kClassKey) <-> the .d2s class id (AM SO NE
// PA BA DZ AS: Character::character_class).
constexpr int kSaveClassToUi[7] = { 3, 4, 1, 2, 0, 5, 6 };
constexpr int kUiToSaveClass[7] = { d2d::d2s::kBarbarian, d2d::d2s::kNecromancer, d2d::d2s::kPaladin, d2d::d2s::kAmazon,
                                    d2d::d2s::kSorceress, d2d::d2s::kDruid, d2d::d2s::kAssassin };

// D2's frontend records store (x, y, w, h) with y = the BOTTOM row
// (bottom-left anchor, like its DC6 blits): the full-screen BG record is
// (0, 599, 800, 600). Our blits and hit tests are top-left, so convert.
constexpr int rec_top(int y_bottom, int height) { return y_bottom - height + 1; }

// Char-select slot grid, 2 columns x 4 rows — RE'd from the LoD
// char-select init FUN_0043ae30 / drawer FUN_004380f0: 8 visible slots
// (DAT_0070cc0c), column x alternates 0x25/0x135, row bottom y =
// 0xb2 + 0x5d*row — so tops at 86..365, filling the panel's 4x93 interior.
// Each 272x93 slot is a 200x92 text box (records 0x84..0x8b) + a 72x93
// portrait cell on its right (0x8c..0x93). See docs/research/re/char-select.md.
constexpr int kSlotW = 272, kSlotH = 93;
constexpr int kSlotX[2] = { 37, 309 };
constexpr int kSlotY[4] = { rec_top(178, kSlotH), rec_top(271, kSlotH),
                            rec_top(364, kSlotH), rec_top(457, kSlotH) };
constexpr int kSlots = 8;
// Scrollbar: record 0xa7 is a text box with flag 4 ("has scrollbar"),
// whose child scrollbar (kind 5, FUN_005084f0) takes its geometry from
// {585, 457, 363} at 0x708d00: x, bottom y, height. Art is
// joingamescrollbars.dc6 (f0/f2 up, f1/f3 down normal/pressed, f4 thumb,
// f5 track; 12x14 each). Shown only when saves > 8; one step = one row =
// 2 saves (callback 0x439df0). Draw math from FUN_00508370, bottom-left
// anchored like every D2 cel: down arrow at bottom y-1, track tiles every
// 10 px above it, up arrow at bottom (y-h)+9, thumb at bottom
// (h-30)*pos/max - h + 19 + y.
constexpr int kScrollX = 585, kScrollBottom = 457, kScrollH = 363, kScrollArrow = 14, kScrollWidth = 10;
constexpr int kScrollUpTop   = rec_top(kScrollBottom - kScrollH + 9, kScrollArrow);  // 90
constexpr int kScrollDownTop = rec_top(kScrollBottom - 1, kScrollArrow);             // 443

struct Button {
    int x{}, y{}, width{}, height{};
    const char*             label   = nullptr;
    const d2d::dc6::Sprite* chrome  = nullptr;
    // Action: set BOTH goto_screen (screen switch) OR quit (exit). Neither
    // means "no-op for now" — used for the Battle.net buttons.
    Screen                  goto_screen = Screen::Title;
    bool                    do_switch   = false;
    bool                    quit        = false;
    // Transient per-frame state, updated from mouse events.
    bool                    hovered = false;
    bool                    pressed = false;
    // Second label line (char-select's tall buttons: FUN_00500bf0 adds
    // one under the record's own label). Last so positional inits hold.
    const char*             label2  = nullptr;
    // This frame's click: a release over the button after a press on it
    // (update_button; D2Win's FUN_00501150 fires only a button its press armed).
    bool                    clicked = false;
};

struct Mouse {
    int  x = 0, y = 0;
    bool down = false;                 // current button state
    bool press_this_frame = false;     // rising edge
    bool release_this_frame = false;   // falling edge
    bool rpress_this_frame = false;    // right button, rising edge
    bool rrelease_this_frame = false;  // right button, falling edge
    bool rdown = false;                // right button (or a Right-hand Skill click key) held
    int  wheel = 0;                    // wheel notches this frame, +up
    int  wheel_up = 0, wheel_down = 0; // in a game, its steps this frame (rules::wheel_step)
    bool any_key = false;              // a key went down this frame, a held one's repeat not
};

// Composite the chrome for one button. D2's chrome DC6s come in two shapes
// (verified against the actual assets):
//   * 2 frames — single-piece, full width. f=0 normal, f=1 pressed.
//     (ShortButtonBlank 135×25, MediumButtonBlank 128×35.)
//   * 4 frames — two-piece: `wide + sliver`, drawn side-by-side. f=0 is
//     the 256×h left piece, f=1 is the 16×h right sliver. f=2 + f=3 are
//     the pressed variants of the same split.
//     (WideButtonBlank / WideButtonBlank02 / NarrowButtonBlank.)
// There is NO hover-only frame — D2 signals hover by brightening the LABEL
// instead. Callers pick the label tint separately.
void blit_button_chrome(const Canvas& framebuffer,
                        const d2d::palette::Palette& pal,
                        const d2d::dc6::Sprite& chrome,
                        int x, int y, bool pressed);

// Update hover/pressed state and, on a mouse-up over a hovered+pressed
// button, invoke the action. Returns true if any action was taken so the
// caller can early-out.

// (At namespace scope: nested, clang can't default-construct it in NpcMenuState's std::optional.)
// The hire window's list box (rules::ListBox, FUN_004bf8f0): each row's
// two lines and the offer it hires (-1 none: 0xd25, no offers), the row
// under the mouse (FUN_004bea50; the first add makes it 0) and the one
// pressed (FUN_004bf430: hired on a release over it, FUN_004bf530).
struct NpcMenuListRow { std::array<std::string, 2> lines; int arg = -1; };
// part: the scroll bar's part pressed (an arrow repeats while held there:
// held draws since the press, the last at held_ms, 40 ms apart).
struct NpcMenuList {
    d2d::rules::ListBox box;
    std::vector<NpcMenuListRow> rows;
    int hover = 0, pressed = -1;
    d2d::rules::ListPart part = d2d::rules::ListPart::kNone;
    int held = 0;
    std::uint32_t held_ms = 0;
    std::uint32_t draws = 0;                  // since it opened, up to 2 (+0x180772: Enter needs two, rules::list_enter)
    int mouse_x = -1, mouse_y = -1;           // where the mouse was: only a move selects (FUN_004beb70)
};

// An open NPC menu, as game.exe builds and lays it out (FUN_004b4830,
// FUN_004b85f0, FUN_004b8410; docs/research/re/npc-menu.md): a gold
// font16 header with the NPC's name (21 px line), the npc_menu.hpp
// entries and "cancel" (string 0x102e), 15 px lines, white. Box: widest
// line + 20 by the line heights + 15, placed at (cx - w/2, cy - h/3) where
// (cx, cy) is the NPC's feet on screen raised 150 px (FUN_004b1c80), then
// kept inside the screen.
struct NpcMenuState {
    int npc = -1;                            // Level::npcs index, -1 = closed
    // What choosing a line does.
    enum Action { kClose, kTalk, kIntro, kGossip, kTrade, kGamble, kHire, kIdentify, kQuest, kRespec, kRespecOk, kCaravan, kImbue, kResurrectMerc };
    struct Line { std::string text; int height = 15, width = 0, x = 0; bool header = false; Action action = kClose; int arg = -1; bool red = false; };
    std::vector<Line> lines;
    int x = 0, y = 0, box_width = 0, box_height = 0;
    int scroll = 0;                          // the hire list's first row shown (+0x180730)
    using ListRow = NpcMenuListRow;
    using List = NpcMenuList;
    std::optional<List> list;
    // The list's first row shown (`scroll`) and selected one (`hover`), as rules::ListScroll moves them.
    [[nodiscard]] d2d::rules::ListScroll list_scroll() const { return { scroll, list ? list->hover : 0 }; }
    void set_list_scroll(const d2d::rules::ListScroll& moved) {
        scroll = moved.first;
        if (list) list->hover = moved.selected;
    }
    // The selected line (+0x44; the one drawn lit, -1 none). A window starts at -1
    // (FUN_004b7eb0) and each line added selectable while it is -1 takes it
    // (FUN_004b85f0 -> FUN_004b82f0): so the first choosable line is lit as soon as
    // the menu opens (`select_first`); a mouse move then sets it to the line under
    // the mouse, or -1 off every line (FUN_004b7200: `track_mouse`). The hire
    // window ends by selecting -1 (FUN_004b82f0 at 0x4b6356).
    int selected = -1;
    int seen_x = std::numeric_limits<int>::min(), seen_y = std::numeric_limits<int>::min();   // the mouse as last seen: only a move selects
    // FUN_004b82f0: select line `index` (-1 none); false where game.exe halts (not a line, or a header).
    bool select_line(int index) {
        std::vector<bool> choosable;
        for (const auto& line : lines) choosable.push_back(!line.header);
        return d2d::rules::select_line(selected, choosable, index);
    }
    // FUN_004b85f0's rule once every line is in: the first choosable line is selected.
    void select_first() {
        for (std::size_t i = 0; i < lines.size(); ++i)
            if (!lines[i].header) { selected = int(i); return; }
        selected = -1;
    }
    // Has the mouse moved since it was last seen? The first sight of it only records where it is.
    bool mouse_moved(int mouse_x, int mouse_y) {
        const bool first = seen_x == std::numeric_limits<int>::min();
        const bool moved = mouse_x != seen_x || mouse_y != seen_y;
        seen_x = mouse_x; seen_y = mouse_y;
        return !first && moved;
    }
    // FUN_004b7200 on a move: the line under it (FUN_004b7180), -1 if none.
    void track_mouse(int mouse_x, int mouse_y, int pad_y = 0) {
        if (mouse_moved(mouse_x, mouse_y)) selected = line_at(mouse_x, mouse_y, pad_y);
    }
    // The mouse's (a finger's tap and a pad's A act on the press instead): when the menu was first seen
    // open, a press of it held in the box, and an event of it at (mouse_x, mouse_y): menu_step.
    std::optional<std::uint32_t> opened_ms;
    bool pressed = false;
    MenuStep mouse_event(MenuEvent event, int mouse_x, int mouse_y, int pad_y, std::uint32_t now_ms) {
        const auto step = menu_step(selected, pressed, event, line_at(mouse_x, mouse_y, pad_y), now_ms - opened_ms.value_or(now_ms));
        selected = step.lit;
        pressed = step.pressed;
        return step;
    }
    // Does a press there stay in the box? Within 4 px of it, edges in (FUN_004b73e0); one outside shuts the menu.
    [[nodiscard]] bool takes_press(int mouse_x, int mouse_y) const {
        return mouse_x >= x - 4 && mouse_x <= x + box_width + 4 && mouse_y >= y - 4 && mouse_y <= y + box_height + 4;
    }
    // Each list row's lines with text (FUN_004be340 / FUN_004bea50 count those).
    [[nodiscard]] std::vector<int> list_lines() const {
        std::vector<int> counts;
        if (list) for (const auto& row : list->rows) counts.push_back(int(!row.lines[0].empty()) + int(!row.lines[1].empty()));
        return counts;
    }
    // Index of the selectable line under (mx, my), or -1 (FUN_004b7180,
    // through FUN_004b7200 on a move): x + 0xf < mx < x + width - 0xf and
    // baseline - 0xb < my < baseline + 4, edges out, the first match. Only
    // that band counts, not the line's height: the hire window's "cancel"
    // (0x13b high) is taken at its baseline alone, below the list box.
    // pad_y widens each row to its own height for touch. Padding stays inside
    // the row so it does not take the next line. The list box wins first.
    [[nodiscard]] int line_at(int mouse_x, int mouse_y, int pad_y = 0) const {
        if (npc < 0) return -1;
        if (pad_y == 0) {
            if (mouse_x <= x + 0xf || mouse_x >= x + box_width - 0xf) return -1;
        } else if (mouse_x < x || mouse_x >= x + box_width) return -1;
        if (list && d2d::rules::list_contains(list->box, mouse_x, mouse_y)) return -1;
        int base = y;
        for (std::size_t i = 0; i < lines.size(); ++i) {
            base += lines[i].height;
            if (lines[i].header) continue;
            if (pad_y == 0) {
                if (mouse_y > base - 0xb && mouse_y < base + 4) return int(i);
            } else if (mouse_y > base - lines[i].height && mouse_y <= base) return int(i);
        }
        return -1;
    }
};

// FUN_00453ab0 supplies game.exe's selected-line marker sprite; d2d reads the typed scene sprite directly.
void layout_npc_menu(const Scene& scene, NpcMenuState& menu, int screen_x, int screen_y);
void layout_npc_menu_touch(const Scene& scene, NpcMenuState& menu);

// clvl and the unidentified item count adjust the table like game.exe:
// Kashya gains "hire" above level 7 (FUN_004b66b0 -> FUN_004b6410
// patches her record to talk, hire); "identify items" only shows when
// something needs it (FUN_004b4830). Akara's record is patched to talk,
// trade, "Reset Stat/Skill Points" (0x2ba0, 0x4b6da0), the last shown while
// `respec` (quest 41: not used, and open — or any time in Hell). A hire
// NPC (rules::kMercNpcs) gains `resurrect` (entry 0x1507, its text built
// by resurrect_line) while the merc is dead, ahead of "hire" or else last
// (FUN_004b6440).
NpcMenuState open_npc_menu(const Scene& scene, const Level& level, int npc, int screen_x, int screen_y, int clvl = 1, int unidentified = 0,
                           bool respec = false, bool east = false,   // east: Warriv's Go East (quest 6 done), Meshif's Sail East (quest 14), table 0x7253e0
                           bool service = false,                     // Charsi's Imbue (quest 3 bit 1, 0x4b3700), Larzuk's sockets (0x23, 0x4b3730), Anya's personalize (0x26, 0x4b3760)
                           const std::string& resurrect = {});

// The resurrect entry's text (FUN_004b4830): "Resurrect %s: %d" (0x58a8)
// with the merc's name and the cost.
std::string resurrect_line(const Scene& scene, int merc_type, int name_index, int cost);

// The reset's confirmation (0x4b5ad0): its name (gold), "ok" (0xd49),
// "cancel" (0xd48).
NpcMenuState open_respec_menu(const Scene& scene, int npc, int screen_x, int screen_y);
// A refused store buy's or sale's box (FUN_004b53f0): the result's text, red, over
// "Continue" (0xd4b), at the mouse.
// Under it the store's panel takes no clicks and its buttons are up
// (rules::Store::refused); Continue (LAB_004b4cf0) clicks (FUN_004b9a00(1)),
// closes the box and leaves the store open (0x7c0c6b = 3).
NpcMenuState open_trade_refused(const Scene& scene, int npc, d2d::rules::Trade result, int mouse_x, int mouse_y);

// The talk submenu (FUN_004b5890): header "talk" (gold), "introduction"
// unless the NPC's talk record says no_intro, "gossip", then "cancel"
// (0xd48). The NPC's quest topics (the server's kind-2 messages,
// FUN_0049f910) go after gossip, each under its quest's name (the table at
// 0x722678: message -> name, rules::quest_name).
NpcMenuState open_talk_menu(const Scene& scene, const Level& level, int npc, int screen_x, int screen_y,
                            const std::vector<d2d::rules::QuestMsg>& quest = {});

void layout_npc_menu(const Scene& scene, NpcMenuState& menu, int screen_x, int screen_y);

// An NPC's speech topic for the player's class. Introduction
// (FUN_004b41e0): topic 1 when its class is the player's, else topic 0.
// Gossip (FUN_004b1680): a random topic >= 2 whose class is 7 (any) or the
// player's and, if quest-gated, whose quest state matches — up to 10
// tries, else topic 2. game.exe picks it once per game per NPC; so do we.
// Quest states are the save's flags for the difficulty it was played on.
int talk_topic(const NpcTalk& talk, bool intro, int cls, d2d::rules::Rng& rng,
               const std::function<bool(int quest)>& quest_done);

// NPC speech (FUN_004a10e0 / FUN_004a05e0 / the draw at 0x49d5a0): the
// string's line 0 is the scroll rate (8 if not a number), the rest is
// pre-wrapped. A half-dark 325x122 box at ((W-325)/2, 12-5); FontFormal11
// lines at x+16, 18 px apart, entering at the bottom (baseline top+112)
// and rising by (ms/4)*rate/1024 px. Done once the offset passes
// (lines-1)*18 + 112. A line that meets the box is drawn for the glyph
// rows inside it (FUN_00501df0); one clear of the box is not drawn.
// The voice is the string's sound in the table at 0x72b0e0 (FUN_004e0650,
// speech_sound.hpp), started with the speech (session/update.cpp).
struct Speech {
    int npc = -1;
    std::vector<std::string> lines;
    int rate = 8;
    std::uint32_t start_ms = 0;
    std::uint16_t string = 0;            // string.tbl id
    int voice = 0;                       // Sounds.txt index, 0 = not started, -1 = none
    [[nodiscard]] int offset_px(std::uint32_t now_ms) const { return int(std::uint64_t(now_ms - start_ms) / 4 * std::uint64_t(rate) >> 10); }
    [[nodiscard]] bool done(std::uint32_t now_ms) const {
        return offset_px(now_ms) > std::max(int(lines.size()) - 1, 1) * 18 + 0x70;
    }
};

// The speech box (FUN_0046efd0): half-dark 325x122 at y = 12 - 5.
inline constexpr int kSpeechBoxTop = 12 - 5;
inline constexpr int kSpeechBoxBottom = kSpeechBoxTop + 0x7a;

[[nodiscard]] inline int touch_speech_box_height(int line_count, float top_inset, float bottom_inset) {
    const int wanted = std::max(0x7a, 24 + std::max(line_count, 0) * 18);
    const int max_h = std::max(0x7a, int(float(ui_height()) - bottom_inset - 12.f - top_inset - 10.f));
    return std::min(wanted, max_h);
}

[[nodiscard]] inline int touch_speech_box_top(int box_h, float top_inset, float bottom_inset) {
    return std::max(int(top_inset + 10.f), int(float(ui_height()) - bottom_inset - 12.f - float(box_h)));
}

// FUN_0049d5a0 draws a line whole while it sits in the box, and FUN_00501df0
// draws one that only partly sits there. The glyph is the cell ending on
// the baseline. False: the line is clear of the box.
inline bool speech_line_visible(int baseline, int cell, int box_top = kSpeechBoxTop, int box_bottom = kSpeechBoxBottom) {
    const int glyph_top = baseline - cell + 1;
    return glyph_top < box_bottom && baseline >= box_top;
}

Speech start_speech(const Scene& scene, int npc, std::uint16_t string, std::uint32_t now_ms);

void draw_speech(const Canvas& framebuffer, const Scene& scene, const Speech& speech, std::uint32_t now_ms, bool touch_layout = false);
// The quest log's replay: the same lines rising in its panel, with no box behind them.
void draw_quest_replay(const Canvas& framebuffer, const Scene& scene, const Speech& speech, std::uint32_t now_ms);

// FUN_004b8100: a black box at draw mode 1 (half transparent) in its frame of
// boxpieces (FUN_00452e50 on x .. x + w - 1, y .. y + h - 1), each line's text
// with its baseline at the box top + the heights so far + its own; the
// selected line in text colour 3. That's menu mode 1 (+0x5c, FUN_004b8370),
// which every NPC window d2d opens sets: the menu 0x4b4927, talk 0x4b58fa,
// respec 0x4b5b44, a refused trade 0x4b55c1, hire 0x4b5d26. Mode 2, the
// window's default (FUN_004b7eb0), draws UI\CURSOR\focus16 either side
// instead; d2d has no window left in it.
void draw_npc_menu(const Canvas& framebuffer, const Scene& scene, const NpcMenuState& menu,
                   std::uint32_t now_ms);
// The box darkened to half (draw mode 1).
void shade_box(const Canvas& framebuffer, int x, int y, int width, int height);
// FUN_00452e50: UI\menu\boxpieces round {left, top, last_x, last_y} (rules::box_piece_cels).
void draw_box_frame(const Canvas& framebuffer, const Scene& scene, int left, int top, int last_x, int last_y);

// The character-creation screen over the Character it makes; name entry
// (SDL text input) fills Character::name, capped at 15 chars like D2's
// character record; left/right arrows and non-printable keys are ignored.
struct CharCreateUI : Character {
    int selected = -1;           // the class picked, in the screen's order (kSaveClassToUi), -1 none
    int hovered = -1;            // the class under the mouse, same order, -1 none
    // Hardcore checkbox — the char-create master-table record at 0x70b0b0
    // (kind=6 button, x=319, y=560, w=15, h=16, handle=DAT_007797c0
    // (clickbox.dc6), on_click=FUN_00430730 which sets bit 0x04 of the
    // character-struct flags word at [0x7795d4]+0x1ef — that's the D2S
    // "Character Status" hardcore bit). Label from patchstring.tbl id
    // 0x1406 ("Hardcore"). See docs/research/re/char-create-table.md for
    // the full 33-record breakdown, including the Ladder (bit 0x40) and
    // Expansion (bit 0x20) checkbox records also present in the table.
    bool hardcore = false;
    std::array<ClassUI, 7> classes{};
    EditField edit{ d2d::rules::EditBox(d2d::rules::kNameEdit, 16, d2d::rules::name_edit_allows) };   // the name's box; Character::name follows it
    CreateAnswer ask = CreateAnswer::made;       // the box that's up (create_rules.hpp); `made`, none
    bool ok_live = false;                        // OK takes a click: a class, a valid name, and not since a name was refused
    bool ok_spent = false;                       // it was: till the name changes (FUN_00430620 runs from its box alone)
    std::string ask_text;                        // the box's
    Button ask_close{}, ask_cancel{}, ask_yes{}; // records 0xfa, 0xce, 0xcf
    std::string close_label;                     // 0x13ef CANCEL
    Button ok_btn{};
    Button cancel_btn{};
    // Owned label buffers so Button.label pointers stay live for the
    // frame; sourced from string.tbl by ID.
    std::string ok_label;
    std::string cancel_label;
    std::string hardcore_label;
    std::string expansion_label;   // 0x58cb "Expansion Character"
    // Selected-class name from string.tbl (u16 → UTF-8). Empty when
    // no class is picked yet.
    std::string selected_name;
};

// Set by run_windowed: D2Win buttons (control type 6) play
// sfx\cursor\button.wav when pressed (FUN_00501090).
inline std::function<void()> g_on_button_press;

// A D2Win button's mouse (FUN_00501090 down, FUN_00501150 up): a press on it
// arms it (`pressed`), and a release over it clicks only when armed, so a
// press that began elsewhere (on a button or box under it a moment ago, or
// before the screen opened) clicks nothing. Sets `clicked`; a click runs the
// button's switch or quit and returns true.
// Its box (FUN_00500c20) runs from its record's bottom less its height up to that bottom, a row above its art (rec_top).
constexpr bool over_button(const Button& button, int x, int y) {
    return x >= button.x && x < button.x + button.width && y >= button.y - 1 && y < button.y + button.height - 1;
}
inline bool update_button(Button& button, const Mouse& mouse, Screen& current_screen,
                          std::atomic<bool>& quit) {
    button.hovered = over_button(button, mouse.x, mouse.y);
    if (button.hovered && mouse.press_this_frame) {
        button.pressed = true;
        if (g_on_button_press) g_on_button_press();
    }
    button.clicked = button.hovered && mouse.release_this_frame && button.pressed;   // armed by a press on it (+0x48)
    if (!mouse.down)                          button.pressed = false;
    if (button.clicked) {
        if (button.do_switch) { current_screen = button.goto_screen; return true; }
        if (button.quit)      { quit = true; return true; }
    }
    return false;
}

// A box's buttons start disarmed each time it opens: game.exe builds them
// anew. Ours persist, and one armed when its box closed (Esc with the mouse
// held on it) isn't updated until the box reopens.
inline void disarm(Button& button) {
    button.pressed = false;
    button.clicked = false;
}

// Credits.txt's text (frontend/credits_rules.hpp lays it out).
std::u16string credits_text(std::span<const std::byte> bytes);

}  // namespace d2d::client
