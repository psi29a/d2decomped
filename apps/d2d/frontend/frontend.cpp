// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for frontend/frontend.hpp: title, character select, cinematics screens.
#include "frontend/frontend.hpp"

#include "frontend/connecting_rules.hpp"

#include "common.hpp"
#include "frontend/create_rules.hpp"
#include "frontend/credits_rules.hpp"
#include "frontend/edit_field.hpp"
#include "frontend/menu_dim.hpp"
#include "frontend/title_rules.hpp"
#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"
#include "panels/pad_prompt.hpp"
#include "render/canvas.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"
#include "session/touch_paint.hpp"
#include "ui.hpp"

#include <button_label.hpp>
#include <class_anim.hpp>
#include <d2s.hpp>
#include <font.hpp>
#include <palette.hpp>
#include <text_box.hpp>
#include <text_units.hpp>
#include <unicode.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

// Behind every box but the join box and PLEASE WAIT.
static void dim_menu(const Canvas& framebuffer) {
    const auto dim = menu_dim(int(kScreenWidth), int(kScreenHeight));
    framebuffer.darken(dim.left, dim.top, dim.right, dim.bottom, 1, 2);
}

// FUN_004fd060 adds colour-4 text through FUN_004fc9b0; FUN_004fbf30
// draws the resulting rows. See frontend-text-box.md for the Latin path.
static void draw_text_box(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::font::Font& font,
                          const std::string& line, int x, int y, int width, int height,
                          std::uint8_t shade = 255, int margin_x = 0, int margin_y = 0,
                          int flags = d2d::font::kTextBoxCentre) {
    const auto rows = d2d::font::text_box_rows(line, x, y, width, height, font.line_height(),
        [&](std::string_view text) { return font.measure(text); }, margin_x, margin_y, d2d::font::text_row_space(scene.language, font.tbl_height()), flags);
    for (const auto& row : rows) {
        font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, scene.pal,
                                 row.x, row.baseline, row.text, shade, shade, shade);
    }
}

constexpr int kFingerHigh = 83;                              // a menu's button for a finger: 10 mm on a phone

// A kind 6 button's label (FUN_00500db0 / FUN_00500c50, frontend-menu-table.md
// "Button labels"): FontExocet10 or FontRidiculous by the button's height,
// bottom-anchored on its baseline, multiplied onto the chrome (draw mode
// 4), 2 left and 2 down when pressed, and never recoloured on hover.
// `label2` is a second line under the first. The colour is cleared to 0
// every frame (0x500fba), so a disabled button's label is drawn the same.
static void draw_button_label(std::vector<std::uint8_t>& framebuffer, const Scene& scene,
                              const d2d::palette::Palette& pal, const Button& button,
                              std::string_view label, bool pressed, std::string_view label2 = {}) {
    const auto& wanted = d2d::font::button_label_font(button.height).exocet10 ? scene.font_exocet10 : scene.font_ridiculous;
    const auto& font = wanted.line_height() > 0 ? wanted : scene.font;
    const int bottom = button.y + button.height - 1;
    const int lines = label2.empty() ? 1 : 2;
    for (int line = 0; line < lines; ++line) {
        const auto text = line == 0 ? label : label2;
        if (text.empty()) continue;
        const auto spot = d2d::font::button_label_spot(button.x, bottom, button.width, button.height,
                                                       font.measure(text), font.tbl_height(), pressed, lines, line);
        font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, pal, spot.x, spot.baseline,
                                  text, 255, 255, 255, /*multiply=*/true);
    }
}

// A disabled button's chrome (FUN_004f96f0(button, 0)) is drawn at mode 1
// (slot +0x84, FUN_00511fb0): the 50/50 alpha table, each channel half the
// chrome's and half what's under it (frontend-menu-table.md "Button
// labels"), in RGB without the table's snap to the palette.
template <typename Draw>
static void draw_chrome(std::vector<std::uint8_t>& framebuffer, int top, int height, bool disabled, const Draw& draw) {
    if (!disabled) { draw(); return; }
    const int first = std::clamp(top, 0, int(kScreenHeight));
    const int last = std::clamp(top + height, first, int(kScreenHeight));
    const std::size_t row_bytes = std::size_t(fb_width(framebuffer)) * 4;
    const std::size_t begin = std::size_t(first) * row_bytes;
    const std::vector<std::uint8_t> under(framebuffer.begin() + std::ptrdiff_t(begin),
                                          framebuffer.begin() + std::ptrdiff_t(std::size_t(last) * row_bytes));
    draw();
    for (std::size_t index = 0; index < under.size(); ++index) {
        if (index % 4 == 3) continue;   // alpha
        auto& channel = framebuffer[begin + index];
        channel = std::uint8_t((channel + under[index]) / 2);
    }
}

static void draw_button_chrome(std::vector<std::uint8_t>& framebuffer, const d2d::palette::Palette& pal,
                               const Button& button, bool pressed, bool disabled = false) {
    if (!button.chrome) return;
    const int height = button.chrome->frames_per_direction() > 0
                     ? std::max(button.height, int(button.chrome->frame(0, 0).height)) : button.height;
    draw_chrome(framebuffer, button.y, height, disabled,
                [&] { blit_button_chrome(framebuffer, pal, *button.chrome, button.x, button.y, pressed); });
}

// A screen's Exit or OK on a pad: the button that does it, and its word. False with the mouse, whose button it draws.
static bool draw_pad_button(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const Button& button, pad::Button with, bool disabled, const char* word = nullptr) {
    if (!g_pad_prompts.menus) return false;
    const std::string words = pad::glyph(with) + " " + (word ? word : button.label ? button.label : "");
    const int size = std::max(g_pad_prompts.size, 1);
    draw_prompt(framebuffer, scene, button.x + (button.width - prompt_width(scene, words, size)) / 2, button.y + (button.height - prompt_height(size)) / 2, words,
                disabled ? std::array<std::uint8_t, 3>{ 96, 90, 76 } : kPromptGold, {}, size);
    return true;
}

static void draw_logo(std::vector<std::uint8_t>& framebuffer, const Scene& scene, std::uint32_t elapsed_ms) {
    // "DIABLO II" animated logo halves — per RE records at 0x708e30 and
    // 0x708e60, both anchored at (400, 120). Each DC6 frame's bottom-left
    // origin (per DCC convention) places itself relative to that anchor.
    // Black silhouettes first, then fire fills on top with the warm-tint
    // hack (PL2 hue-variation colormap remains a follow-up).
    const auto n_logo = scene.logo_bl.frames_per_direction();
    const auto frame_index = (n_logo == 0) ? 0u
        : std::uint32_t((elapsed_ms / kBaseFrameMs) % n_logo);
    constexpr int kLogoAnchorX = 400;
    constexpr int kLogoAnchorY = 120;
    blit_at_anchor    (framebuffer, scene.logo_bl.frame(0, frame_index), scene.pal, kLogoAnchorX, kLogoAnchorY);
    blit_at_anchor    (framebuffer, scene.logo_br.frame(0, frame_index), scene.pal, kLogoAnchorX, kLogoAnchorY);
    blit_additive  (framebuffer, scene.logo_fl.frame(0, frame_index), scene.pal, kLogoAnchorX, kLogoAnchorY);
    blit_additive  (framebuffer, scene.logo_fr.frame(0, frame_index), scene.pal, kLogoAnchorX, kLogoAnchorY);
}

// FUN_0042fb20: record 2's picture, the burning logo and record 4's box, its two lines in FontFormal12 and colour 4.
void render_trademark(std::vector<std::uint8_t>& framebuffer, const Scene& scene, std::uint32_t elapsed_ms) {
    blit_dc6_grid(framebuffer, scene.trademark, scene.pal, 0, 0, scene.bg_tiles_across);
    draw_logo(framebuffer, scene, elapsed_ms);
    const std::array lines{ scene.title_expansion ? trademark_years(string_id(scene, 0x557a), "2001") : trademark_years(string_id(scene, 0x13f0), "2000"),
                            string_id(scene, 0x13f1) };
    const auto& font = scene.font_formal12;
    const auto gold = scene.sky_pl2.text_palette(scene.pal, 4);
    for (const auto& row : d2d::font::text_box_rows({ lines.begin(), lines.end() }, 100, 580, 600, 80, font.line_height(), [&](std::string_view text) { return font.measure(text); },
                                                       0, 0, d2d::font::text_row_space(scene.language, font.tbl_height())))
        font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, gold, row.x, row.baseline, row.text, 255, 255, 255);
}

/** A menu's buttons laid out for a finger, on the touch pages' own stone: their art is too low to draw out. False: they're the menu's own size. */
static bool draw_finger_buttons(std::vector<std::uint8_t>& framebuffer, const Scene& scene, std::span<const Button> buttons) {
    if (buttons.empty() || buttons.front().height < kFingerHigh) return false;
    const Canvas canvas(framebuffer);
    const TouchPainter paint(canvas, scene, &scene.pal);
    for (const auto& button : buttons)
        paint.stone_button({ float(button.x), float(button.y), float(button.width), float(button.height) }, button.label ? button.label : "", TouchPainter::Stone::Plain, button.hovered && button.pressed);
    return true;
}

void render_title(std::vector<std::uint8_t>& framebuffer,
                  const Scene& scene,
                  std::span<const Button> buttons,
                  std::uint32_t elapsed_ms,
                  std::string_view version) {
    // Full-screen background — no need to clear; the 4×3 grid tiles fill
    // exactly 800×600 with no gaps.
    blit_dc6_grid(framebuffer, scene.background, scene.pal, 0, 0, scene.bg_tiles_across);

    // Diablo2.dc6 (menu record 0x708e00) is the CLASSIC-D2 static DIABLO II
    // logo — a 320×151 pre-baked title asset. In LoD it stays LOADED but
    // never drawn: the animated D2logo{Black,Fire}{L,R} pieces replace it,
    // and gameselectscreenEXP.dc6 already has "EXPANSION SET / Lord of
    // Destruction" baked into the background. Drawing both stacks two
    // "DIABLO II"s at different anchors — Bret caught the doubled letters.
    // RE: game.exe gates the classic-mode fallback on DAT_007795ec == 0
    // (the "expansion installed" flag; see char-create-table.md). We
    // never load classic-only, so `logo_static` is intentionally unused.
    (void)scene.logo_static;

    draw_logo(framebuffer, scene, elapsed_ms);

    // Buttons — chrome frames from RE'd assets: 2-frame (normal/pressed)
    // for Short/Medium, 4-frame two-piece composite for Wide/Narrow. No
    // hover frame or hover colour exists.
    if (!draw_finger_buttons(framebuffer, scene, buttons)) for (const auto& button : buttons) {
        const bool pressed = button.hovered && button.pressed;
        if (button.chrome) blit_button_chrome(framebuffer, scene.pal, *button.chrome, button.x, button.y, pressed);
        if (button.label) draw_button_label(framebuffer, scene, scene.pal, button, button.label, pressed);
    }
    // FUN_004336c0 record 0x115: (0, 599), 200x40, Font16, alignment 2.
    if (!version.empty()) {
        const auto box = title_version_box();
        const int text_x = box.x + (box.width - scene.font.measure(version)) / 2;
        scene.font.draw(framebuffer, kScreenWidth, kScreenHeight, scene.pal,
                        text_x, rec_top(box.bottom, box.height), version);
    }
}

int charselect_max_scroll(int count) {
    return std::max(0, (count + 1) / 2 * 2 - kSlots);
}

std::string class_name(const Scene& scene, int save_cls) {   // 0x437f60
    const int class_index = kSaveClassToUi[std::clamp(save_cls, 0, 6)];
    if (auto found = lookup_string(scene, kClassKey[class_index])) return u16_to_utf8(*found);
    return kClassKey[class_index];
}

std::string level_class_line(const Scene& scene, const d2d::d2s::Header& header) {
    const std::string cls = class_name(scene, header.cls);
    std::string level = "Level";
    if (auto found = lookup_string(scene, std::uint16_t(0xfd9))) level = u16_to_utf8(*found);
    return level + " " + std::to_string(header.level) + " " + cls;
}

int title_tier(const d2d::d2s::Header& header) {
    const int progression = header.progression;
    return header.expansion() ? (progression < 5 ? 0 : progression < 10 ? 1 : progression < 15 ? 2 : 3)
                              : (progression < 4 ? 0 : progression < 8 ? 1 : progression < 12 ? 2 : 3);
}

std::string char_title(const d2d::d2s::Header& header) {
    int tier = title_tier(header);
    if (tier == 0) return {};
    if (header.hardcore()) tier += 3;
    const bool female = header.cls == d2d::d2s::kAmazon || header.cls == d2d::d2s::kSorceress || header.cls == d2d::d2s::kAssassin;
    static constexpr const char* kClassic[2][7] = {
        { "", "Sir ",  "Lord ", "Baron ",    "Count ",    "Duke ",    "King "  },
        { "", "Dame ", "Lady ", "Baroness ", "Countess ", "Duchess ", "Queen " },
    };
    static constexpr const char* kLod[2][7] = {
        { "", "Slayer ", "Champion ", "Patriarch ", "Destroyer ", "Conqueror ", "Guardian " },
        { "", "Slayer ", "Champion ", "Matriarch ", "Destroyer ", "Conqueror ", "Guardian " },
    };
    return (header.expansion() ? kLod : kClassic)[female][tier];
}

int charselect_slot_at(int x, int y) {
    for (int i = 0; i < kSlots; ++i) {
        const int slot_x = kSlotX[i % 2], slot_y = kSlotY[i / 2];
        if (x >= slot_x && x < slot_x + kSlotW && y >= slot_y && y < slot_y + kSlotH) return i;
    }
    return -1;
}

void draw_save_figure(const Canvas& canvas, const Scene& scene, const d2d::d2s::Header& header, int x, int y, std::uint32_t elapsed_ms) {
    // Portrait: the character's own composite (FUN_00438ad0 builds it
    // from the save's appearance bytes; FUN_004380f0 parks it at slot
    // x + 30, slot bottom - 13). Town-neutral, or NU for a living
    // LoD hardcore character. COF row 0 (FUN_005051a0(anim, 0)): facing 0 of 64, south, whose DCC direction is 4
    // (tools/emu/select_figure.py). It starts over as its last frame would come (FUN_00503ba0).
    // A dead hardcore one is the ghost: class 8 (female) / 9 (male),
    // both token RH in 0x72e050, and past class 6 the root is monsters:
    // monsters\RH, TN, one TR layer, half seen through.
    // 0x438030: the dead hardcore figure's class.
    constexpr int kSouth = 4;
    if (header.hardcore() && header.died()) {
        static const Npc ghost = [] { Npc npc; npc.root = "monsters"; npc.code = "RH"; npc.base_w = "HTH"; npc.comp[1] = "lit"; return npc; }();
        draw_composite(canvas, scene.npc_anim(ghost, "TN"), scene.pal, kSouth, elapsed_ms, x, y, draw_mode(1), false);
    } else {
        const bool is_ghost = header.hardcore() && (header.expansion() || header.cls < 5);
        draw_composite(canvas, scene.composite(header.cls, is_ghost ? kModeNU : kModeTN, header.look()),
                       scene.pal, kSouth, elapsed_ms, x, y, -1, false);
    }
}

void render_charselect(std::vector<std::uint8_t>& framebuffer,
                       const Scene& scene,
                       const CharSelectUI& select_ui,
                       std::uint32_t elapsed_ms) {
    const auto& pal = scene.pal;   // char-select shares the Sky palette
    blit_dc6_grid(framebuffer, scene.charselect_bg, pal, 0, 0, scene.bg_tiles_across);

    for (int i = 0; i < kSlots; ++i) {
        const int x = kSlotX[i % 2], y = kSlotY[i / 2];
        // LoD draws ONE frame: the gold charselectbox (record 0x96) moved
        // onto the selected slot while it's on screen (FUN_004390a0). The
        // grey box is classic-only (record 0x97, FUN_0043b080).
        // Two-frame composite: main 256-wide half + 16-wide sliver.
        const int save_index = select_ui.scroll + i;   // save index shown in this slot
        const auto& box = scene.charselect_box;
        if (save_index == select_ui.selected && box.frames_per_direction() >= 2) {
            blit_sprite(framebuffer, box.frame(0, 0), pal, x,       y);
            blit_sprite(framebuffer, box.frame(0, 1), pal, x + 256, y);
        }
        if (save_index >= int(scene.saves.size())) continue;
        const auto& header = scene.saves[std::size_t(save_index)];
        // One row each (FUN_004fcff0 / FUN_004fc9b0 append): the title alone
        // (0x4382b2; FUN_00505640 gives "" untitled, so the row is there,
        // empty), the name (0x438352), both colour 1 hardcore / 4; the level
        // line, colour 0; 0x58cb, colour 2. FUN_004fcff0 reads its text as
        // UTF-8 into 0x400 units (FUN_00526e40).
        const auto& name_rgb = header.hardcore() ? kTextRed : kTextGold;
        const auto as_utf8 = [](std::string_view text) { return u16_to_utf8(tbl::copy_utf8(text, 0x400)); };
        std::vector<std::pair<std::string, const std::uint8_t*>> lines;
        lines.emplace_back(as_utf8(char_title(header)), name_rgb);
        lines.emplace_back(as_utf8(header.name), name_rgb);
        lines.emplace_back(level_class_line(scene, header), nullptr);
        if (header.refused) lines.emplace_back(header.version < d2d::d2s::kMinVersion ? "BEFORE PATCH 1.10" : "DAMAGED SAVE", kTextRed);
        else if (header.expansion()) {
            std::string exp = "EXPANSION CHARACTER";
            if (auto found = lookup_string(scene, std::uint16_t(0x58cb))) exp = u16_to_utf8(*found);
            lines.emplace_back(std::move(exp), kTextGreen);
        }
        std::vector<std::string_view> texts;
        for (const auto& line : lines) texts.emplace_back(line.first);
        // Record 0x84+i: (x, bottom y + 92), 200x92, Font16, margins 76 / 3,
        // flags 0x20 (left-aligned, no wrap).
        const auto rows = d2d::font::text_box_rows(texts, x, y + kSlotH - 1, 200, 92, scene.font.line_height(),
            [&](std::string_view text) { return scene.font.measure(text); }, 76, 3,
            d2d::font::text_row_space(scene.language, scene.font.tbl_height(), true), d2d::font::kTextBoxNoWrap);
        for (std::size_t row = 0; row < rows.size(); ++row) {
            const std::uint8_t* rgb = lines[row].second;
            scene.font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, pal, rows[row].x, rows[row].baseline,
                                            rows[row].text, rgb ? rgb[0] : 255, rgb ? rgb[1] : 255, rgb ? rgb[2] : 255);
        }
    }

    // Record 0x9c (85, bottom 78), 466x42, Font42, flags 0x22: FUN_004390a0
    // puts the selected character's name there, colour 0 (0x4391f9).
    if (select_ui.selected >= 0 && select_ui.selected < int(scene.saves.size()))
        draw_text_box(framebuffer, scene, scene.font42, scene.saves[std::size_t(select_ui.selected)].name, 85, 78, 466, 42,
                      255, 0, 0, d2d::font::kTextBoxCentre | d2d::font::kTextBoxNoWrap);

    if (const int max = charselect_max_scroll(int(scene.saves.size()));
        max > 0 && scene.charselect_scroll.frames_per_direction() >= 5) {
        const auto& sprite = scene.charselect_scroll;
        blit_sprite(framebuffer, sprite.frame(0, select_ui.bar.down_held ? 3 : 1), pal, kScrollX, kScrollDownTop);
        if (sprite.frames_per_direction() >= 6)
            for (int offset = 20, bottom = kScrollBottom - 1; offset < kScrollH; offset += 10)
                blit_sprite(framebuffer, sprite.frame(0, 5), pal, kScrollX, rec_top(bottom -= 10, kScrollArrow));
        blit_sprite(framebuffer, sprite.frame(0, select_ui.bar.up_held ? 2 : 0), pal, kScrollX, kScrollUpTop);
        // Thumb: pos/max in rows (the widget counts rows, we store saves).
        const int thumb_bottom = (kScrollH - 30) * (select_ui.scroll / 2) / (max / 2)
                               - kScrollH + 19 + kScrollBottom;
        blit_sprite(framebuffer, sprite.frame(0, 4), pal, kScrollX, rec_top(thumb_bottom, kScrollArrow));
    }

    // No saves: the panel stays empty. FUN_0043ae30 adds no text for an empty list and FUN_004380f0 draws only saves.

    // Buttons. TallButtonBlank is single-piece 168x60 (frames 0/1 for
    // normal/pressed); the medium OK/EXIT chrome uses blit_button_chrome.
    auto draw_tall = [&](const Button& button, bool disabled = false) {
        if (!button.chrome) return;
        const bool pressed = button.hovered && button.pressed;
        const auto& frame = button.chrome->frame(0, pressed ? 1 : 0);
        draw_chrome(framebuffer, button.y, int(frame.height), disabled,
                    [&] { blit_sprite(framebuffer, frame, pal, button.x, button.y); });
        draw_button_label(framebuffer, scene, pal, button, button.label ? button.label : "", pressed,
                          button.label2 ? button.label2 : "");
    };
    // Convert-to-expansion only applies to a classic character.
    const bool classic_pick = select_ui.selected >= 0 && select_ui.selected < int(scene.saves.size())
                           && !scene.saves[std::size_t(select_ui.selected)].expansion();
    const bool asks = select_ui.confirm_delete || select_ui.confirm_convert || select_ui.pick_difficulty || !select_ui.popup.empty();
    if (!g_pad_prompts.menus) {
        draw_tall(select_ui.create_btn);
        draw_tall(select_ui.convert_btn, !classic_pick);
        draw_tall(select_ui.delete_btn);
    } else if (!asks) {                                      // a pad's own buttons, at the foot between Exit and Play
        std::string words = pad::glyph(pad::Button::West) + " New character";
        if (classic_pick) words += "      " + pad::glyph(pad::Button::Back) + " To expansion";
        if (select_ui.selected >= 0 && select_ui.selected < int(scene.saves.size())) words += "      " + pad::glyph(pad::Button::North) + " Delete";
        const int size = std::max(g_pad_prompts.size, 1), width = prompt_width(scene, words, size);
        const int left = select_ui.cancel_btn.x + select_ui.cancel_btn.width, right = select_ui.ok_btn.x;
        const int middle = select_ui.cancel_btn.y + select_ui.cancel_btn.height / 2 - (width > right - left ? prompt_height(size) + 12 : 0);   // no room beside them: over them
        draw_prompt(framebuffer, scene, (left + right - width) / 2, middle - prompt_height(size) / 2, words, kPromptGold, {}, size);
    }

    for (const Button* button : {&select_ui.cancel_btn, &select_ui.ok_btn}) {
        if (g_pad_prompts.menus && asks) continue;           // the box has its own prompts
        if (!button->chrome || draw_pad_button(framebuffer, scene, *button, button == &select_ui.ok_btn ? g_pad_prompts.confirm : g_pad_prompts.back,
                                               button == &select_ui.ok_btn && !button->do_switch, button == &select_ui.ok_btn ? "PLAY" : nullptr)) continue;
        // OK is disabled until a save is picked (do_switch is gated on that
        // each frame, before this draw).
        draw_button_chrome(framebuffer, pal, *button, button->hovered && button->pressed,
                           button == &select_ui.ok_btn && !button->do_switch);
        if (button->label)
            draw_button_label(framebuffer, scene, pal, *button, button->label, button->hovered && button->pressed);
    }
    // The figures come after the panel's texts and buttons, before a box (tools/emu/menu_dim.py): a wide weapon
    // covers the text beside it.
    for (int i = 0; i < kSlots; ++i) {
        const int x = kSlotX[i % 2], y = kSlotY[i / 2];
        const int save_index = select_ui.scroll + i;
        if (save_index >= int(scene.saves.size())) break;
        draw_save_figure(framebuffer, scene, scene.saves[std::size_t(save_index)], x + 30, y + kSlotH - 1 - 13, elapsed_ms);
    }
    if (asks) dim_menu(framebuffer);
    if (select_ui.confirm_delete) {
        // DELETE's question: PopUpOKCancel2 (record 0xd6), the text (0xd9), NO / YES.
        blit_dc6_grid(framebuffer, scene.popup_ok_cancel, pal, 268, rec_top(350, 176), 2);
        draw_text_box(framebuffer, scene, scene.font, select_ui.delete_text, 268, 320, 264, 120, 255, 10, 8);
        for (const auto& [button, label] : { std::pair{ &select_ui.popup_no, &select_ui.no_label }, std::pair{ &select_ui.popup_yes, &select_ui.yes_label } }) {
            blit_button_chrome(framebuffer, pal, scene.cancel_button, button->x, button->y, button->hovered && button->pressed);
            draw_button_label(framebuffer, scene, pal, *button, *label, button->hovered && button->pressed);
        }
        return;
    }
    if (select_ui.confirm_convert) {
        // CONVERT's question: records 0xda..0xdd (0x439be0), its three lines in Font8, colour 4.
        blit_dc6_grid(framebuffer, scene.popup_ok_cancel, pal, 268, rec_top(350, 176), 2);
        const auto& font = scene.font_small;
        const auto gold = scene.sky_pl2.text_palette(pal, 4);
        const std::vector<std::string_view> texts(select_ui.convert_text.begin(), select_ui.convert_text.end());
        for (const auto& row : d2d::font::text_box_rows(texts, 268, 310, 264, 120, font.line_height(), [&](std::string_view text) { return font.measure(text); }, 9, 0,
                                                           d2d::font::text_row_space(scene.language, font.tbl_height())))
            font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, gold, row.x, row.baseline, row.text, 255, 255, 255);
        for (const auto& [button, label] : { std::pair{ &select_ui.popup_no, &select_ui.no_label }, std::pair{ &select_ui.popup_yes, &select_ui.yes_label } }) {
            blit_button_chrome(framebuffer, pal, scene.cancel_button, button->x, button->y, button->hovered && button->pressed);
            draw_button_label(framebuffer, scene, pal, *button, *label, button->hovered && button->pressed);
        }
        return;
    }
    if (select_ui.pick_difficulty) {
        blit_dc6_grid(framebuffer, scene.difficulty_levels, pal, 237, rec_top(400, 200), 2);
        // Record 0xab: Font24 (its font pair at 0x7089bc: font 7), text
        // colour 7 (FUN_004fc9b0) through the Sky PL2's shift (char-select's palette), centred (flags 2).
        const int heading_width = scene.font24.measure(select_ui.difficulty_heading);
        scene.font24.draw(framebuffer, kScreenWidth, kScreenHeight, scene.sky_pl2.text_palette(pal, 7), 264 + (272 - heading_width) / 2,
                          rec_top(260, 35) + (35 - scene.font24.line_height()) / 2, select_ui.difficulty_heading);
        for (int index = 0; index < 3; ++index) {
            const Button& button = select_ui.difficulty_btn[std::size_t(index)];
            const std::string& label = select_ui.difficulty_label[std::size_t(index)];
            const bool enabled = index < 2 || select_ui.hell_open;   // FUN_004f96f0(button, 0) greys it
            const bool pressed = enabled && button.hovered && button.pressed;
            draw_button_chrome(framebuffer, pal, button, pressed, !enabled);
            draw_button_label(framebuffer, scene, pal, button, label, pressed);
        }
        return;
    }
    if (select_ui.popup.empty()) return;
    // FUN_00433380 on a Sky screen: PopUpOK (record 0xde), the message
    // (0xe0, Font24) and OK (0xe1).
    blit_dc6_grid(framebuffer, scene.popup_ok, pal, 268, rec_top(350, 176), 2);
    draw_text_box(framebuffer, scene, scene.font24, select_ui.popup, 268, 300, 264, 100, 255, 10, 8);
    const auto& ok = select_ui.popup_ok;
    blit_button_chrome(framebuffer, pal, scene.cancel_button, ok.x, ok.y, ok.hovered && ok.pressed);
    draw_button_label(framebuffer, scene, pal, ok, select_ui.ok_label, ok.hovered && ok.pressed);
}

CreditsUI credits_ui(const Scene& scene) {
    CreditsUI credits;
    const auto& font = scene.font_formal10;
    credits.columns = credits_columns(scene.credits, [&](std::u16string_view text) { return font.measure(d2d::tbl::units_text(text)); }, font.line_height());
    const auto found = lookup_string(scene, std::uint16_t(0x13ed));
    credits.exit_label = found ? u16_to_utf8(*found) : "EXIT";
    credits.exit = Button{ 33, rec_top(578, 35), 128, 35, nullptr, &scene.medium_button, Screen::Title, true };
    return credits;
}

void render_credits(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CreditsUI& credits, std::uint32_t elapsed_ms, bool with_exit) {
    // creditsbckgexpand.dc6 has the same 4×3 sub-frame grid as the title
    // background; both add up to exactly 800×600.
    blit_dc6_grid(framebuffer, scene.credits_bg, scene.pal, 0, 0, scene.bg_tiles_across);
    const auto& font = scene.font_formal10;
    const int pitch = font.line_height() + kCreditsSpace;
    const auto [top, up] = credits_scroll(elapsed_ms, pitch);
    const std::array colours{ scene.sky_pl2.text_palette(scene.pal, 1), scene.sky_pl2.text_palette(scene.pal, 4) };
    constexpr int kMostRows = 32;                                // a box draws no more (FUN_004fbf30)
    for (int column = 0; column < int(credits.columns.size()); ++column) {
        const auto& rows = credits.columns[std::size_t(column)];
        for (int row = top; row < std::min(top + kMostRows, int(rows.size())); ++row) {
            const auto& shown = rows[std::size_t(row)];
            if (shown.text.empty()) continue;
            const std::string text = d2d::tbl::units_text(shown.text);
            const int width = font.measure(text);
            const int x = column == kCreditsLeft ? 400 - width : column == kCreditsRight ? 410 : 280 + (kCreditsWidth - width) / 2;
            font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, colours[shown.colour == 1 ? 0 : 1], x, kCreditsBottom - kCreditsHeight + 15 - up + (row - top) * pitch, text, 255, 255, 255);
        }
    }
    if (!with_exit) return;
    const bool pressed = credits.exit.hovered && credits.exit.pressed;
    draw_button_chrome(framebuffer, scene.pal, credits.exit, pressed, false);
    draw_button_label(framebuffer, scene, scene.pal, credits.exit, credits.exit_label, pressed);
}

// Each class's step before its draw (FUN_00500480, rules::class_anim_step) on the frame it showed, then the
// frame it shows now (FUN_005005b0, rules::class_anim_frame): idle and hovered follow the mouse, a step that
// reached its frames - 2 goes on to the next state from frame 0.
void advance_char_states(CharCreateUI& create_ui,
                         const Scene& scene,
                         std::uint32_t elapsed_ms) {
    for (std::size_t i = 0; i < 7; ++i) {
        auto& class_ui = create_ui.classes[i];
        const auto shown_frames = int(scene.class_anims[i][class_ui.state].frames_per_direction());
        const auto step = d2d::rules::class_anim_step(class_ui.state, class_ui.frame, shown_frames, create_ui.hovered == int(i));
        class_ui.state = step.state;
        if (step.restart) {
            class_ui.state_start_ms = elapsed_ms;
            class_ui.frame = 0;
        }
        class_ui.frame = d2d::rules::class_anim_frame(class_ui.state, elapsed_ms - class_ui.state_start_ms,
                                                      int(scene.class_anims[i][class_ui.state].frames_per_direction()),
                                                      d2d::rules::kClassAnims[i][class_ui.state].delay);
    }
}

// The class under the mouse, -1 none: hit inside its current animation's
// first frame, drawn at the record's (x, y) (FUN_005003a0); the record's
// w x h isn't used.
static int class_under(const CharCreateUI& create_ui, const Scene& scene, const Mouse& mouse) {
    for (int i = 0; i < 7; ++i) {
        const auto position = kClassPos[i];
        const auto& class_ui = create_ui.classes[std::size_t(i)];
        const auto& anim = scene.class_anims[std::size_t(i)][class_ui.state];
        if (anim.frames_per_direction() == 0) continue;
        const auto& frame = anim.frame(0, 0);
        const int left = position.x + frame.offset_x, bottom = position.y + frame.offset_y;
        if (mouse.x >= left && mouse.x < left + int(frame.width) && mouse.y >= bottom - int(frame.height) && mouse.y < bottom) return i;
    }
    return -1;
}

void handle_charcreate_click(CharCreateUI& create_ui,
                             const Scene& scene,
                             const Mouse& mouse,
                             std::uint32_t elapsed_ms) {
    create_ui.hovered = class_under(create_ui, scene, mouse);
    if (!mouse.release_this_frame) return;
    // The checkboxes toggle on their own 15 x 16 boxes only (FUN_00501090,
    // the type 6 control's mouse-down): the labels beside them, 0xBD
    // (339, 581, 100 x 32) and 0xD3 (339, 561, 200 x 32), are text controls
    // with no callback (record +0x20 = 0), so FUN_004fc2f0 passes the click
    // on. Hardcore 0xBE at (319, 560); Expansion Character 0xD4 at (319, 540),
    // shown with a class picked and clearable only for the five classic
    // classes (FUN_00433bf0; Druid and Assassin get the locked 0xD5).
    const auto in_box = [&](int top) {
        return mouse.x >= kHardcoreX && mouse.x < kHardcoreX + kHardcoreW && mouse.y >= top && mouse.y < top + kHardcoreH;
    };
    const bool shown = create_ui.selected >= 0;               // the boxes come with a class
    if (shown && kUiToSaveClass[std::size_t(create_ui.selected)] < 5 && in_box(kExpansionY)) {
        create_ui.expansion = !create_ui.expansion;
        return;
    }
    if (shown && in_box(kHardcoreY)) {
        create_ui.hardcore = !create_ui.hardcore;
        return;
    }
    // A class click (FUN_00433bf0, then the control's push, FUN_00500790): refused while any class steps
    // (d2d_anim_advance returns 0 for fw and bw); else every selected class steps back, and the clicked one steps
    // forward from hovered and is picked, or, when it was the one picked, nothing is.
    // 0x500310, 0x500340.
    const int picked = create_ui.hovered;
    if (picked < 0) return;
    if (std::ranges::any_of(create_ui.classes, [](const ClassUI& class_ui) {
            return class_ui.state == d2d::rules::kClassForward || class_ui.state == d2d::rules::kClassBack;
        }))
        return;
    for (auto& class_ui : create_ui.classes)
        if (class_ui.state == d2d::rules::kClassSelected) {
            class_ui.state = d2d::rules::kClassBack;
            class_ui.state_start_ms = elapsed_ms;
            class_ui.frame = 0;
        }
    if (create_ui.selected == picked) {
        create_ui.selected = -1;
        return;
    }
    auto& cur = create_ui.classes[std::size_t(picked)];
    if (cur.state == d2d::rules::kClassIdle || cur.state == d2d::rules::kClassHovered) {
        cur.state = d2d::rules::kClassForward;
        cur.state_start_ms = elapsed_ms;
        cur.frame = 0;
    }
    create_ui.selected = picked;
    create_ui.expansion = true;   // each pick ticks it again (status |= 0x20)
}

ClassWords class_words(const Scene& scene, int shown_class) {
    // 0x430840, 0x430870, 0x4308a0, 0x4308e0, 0x430920, 0x430950, 0x430980: a class's hover each.
    static constexpr std::uint16_t kName[7] = { 0xfa7, 0xfa9, 0xfa8, 0xfab, 0xfaa, 0x2771, 0x2772 };   // BA NE PA AM SO DZ AS
    static constexpr std::uint16_t kDesc[7] = { 0x140a, 0x1409, 0x140c, 0x1408, 0x140b, 0x57f6, 0x57f7 };
    const auto class_index = std::size_t(shown_class);
    const auto name = lookup_string(scene, kName[class_index]), about = lookup_string(scene, kDesc[class_index]);
    return { name ? u16_to_utf8(*name) : kClassKey[class_index], about ? u16_to_utf8(*about) : std::string{} };
}

void draw_heroes(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CharCreateUI& create_ui, std::uint32_t elapsed_ms) {
    // fechar palette per FUN_00435580 RE.
    const auto& pal = scene.charselect_pal;

    blit_dc6_grid(framebuffer, scene.charcreate_bg, pal, 0, 0, scene.bg_tiles_across);

    // Campfire — records 0x70ae70 (345, 470) and 0x70aea0 (345, 454), the
    // same fire.dc6 twice. A one-sprite widget draws at (x, y) less its
    // first frame's offsets (FUN_005005b0), so (x, y) is that frame's
    // bottom-left; an animation set (the classes) draws at (x, y) itself.
    const auto fire_frames = scene.fire.frames_per_direction();
    if (fire_frames > 0) {
        const auto fire_frame = std::uint32_t(((elapsed_ms + 7) / kBaseFrameMs) % fire_frames);
        // Shadow first, then main flame on top.
        const auto& first = scene.fire.frame(0, 0);
        blit_additive(framebuffer, scene.fire.frame(0, fire_frame), pal, 345 - first.offset_x, 454 - first.offset_y);
        blit_additive(framebuffer, scene.fire.frame(0, fire_frame), pal, 345 - first.offset_x, 470 - first.offset_y);
    }

    // Per-class draw (FUN_005005b0): the state's frame at the record's (x, y), each frame's own DC6 offset placing
    // its pixels, then the state's overlay at the same frame in its own draw mode (3 additive: the Sorceress's
    // and the Necromancer's glow; 5 opaque: the Barbarian's axe, the Paladin's sword). advance_char_states
    // picked the state and the frame.
    for (std::size_t i = 0; i < 7; ++i) {
        const auto& class_ui = create_ui.classes[i];
        const auto position = kClassPos[i];
        const auto& spr = scene.class_anims[i][class_ui.state];
        const auto frame_index = std::uint32_t(class_ui.frame);
        if (spr.frames_per_direction() <= frame_index) continue;
        blit_at_anchor(framebuffer, spr.frame(0, frame_index), pal, position.x, position.y);
        const auto& overlay = scene.class_overlays[i][class_ui.state];
        if (overlay.frames_per_direction() <= frame_index) continue;
        if (d2d::rules::kClassAnims[i][class_ui.state].overlay_mode == 3)
            blit_additive(framebuffer, overlay.frame(0, frame_index), pal, position.x, position.y);
        else
            blit_at_anchor(framebuffer, overlay.frame(0, frame_index), pal, position.x, position.y);
    }
}

void render_charcreate(std::vector<std::uint8_t>& framebuffer,
                       const Scene& scene,
                       const CharCreateUI& create_ui,
                       std::uint32_t elapsed_ms) {
    const auto& pal = scene.charselect_pal;
    draw_heroes(framebuffer, scene, create_ui, elapsed_ms);

    if (create_ui.selected < 0) {
        const auto label = lookup_string(scene, std::uint16_t(0x1407));   // FUN_00435580: box 0xae
        const std::string caption = label ? u16_to_utf8(*label) : "Select Hero Class";
        const int width = scene.font.measure(caption);
        scene.font.draw_tinted(framebuffer, kScreenWidth, kScreenHeight, pal, int(kScreenWidth)/2 - width/2, 22, caption,
                           255, 208, 80);
    }

    // Hover handlers call FUN_004307a0. FUN_00433bf0 sets the same two
    // texts before recording the pick, after which hover no longer
    // clears them: boxes 0xc5 (0, bottom 180, 800 x 100; font30)
    // and 0xc6 (250, bottom 210, 300 x 100; font16), records 0x70b200 /
    // 0x70b230, both centred and wrapped by FUN_004fc9b0 (text_box_rows,
    // which cuts a spaceless CJK line between units). Names 0xfa7.. /
    // patchstring 0x2771..; descriptions string.tbl 0x1408.. /
    // expansionstring 0x57f6 (Druid), 0x57f7 (Assassin).
    // The record's +0x28 pair {font, word} (0x7089b4: 2, 0; 0x7089c4: 1, 0)
    // goes to the box's +0x94 / +0x98 (FUN_004fc7a0); the draw sets font
    // +0x94 (0x4fbfdb) and never reads +0x98. Each line's colour is the
    // one it was added with (line +0x14): 0, white, for both (the pushes
    // at 0x4307c1 / 0x4307e7 before FUN_004fc9b0).
    const int shown_class = create_ui.selected >= 0 ? create_ui.selected : create_ui.hovered;
    if (shown_class >= 0) {
        const auto& name_font = scene.font30.line_height() > 0 ? scene.font30 : scene.font;
        const auto words = class_words(scene, shown_class);
        draw_text_box(framebuffer, scene, name_font, words.name, 0, 180, 800, 100);
        if (!words.about.empty()) draw_text_box(framebuffer, scene, scene.font, words.about, 250, 210, 300, 100);
    }

    // Name-entry field — per RE record 0x70b290: (319, 519, 169, 26)
    // with textbox.dc6 chrome. Draw the chrome, then the typed name
    // centered inside. Prompt "Character Name" shows above the box.
    // It, the tick boxes and OK show with a class picked (FUN_00433bf0, FUN_00435580).
    const bool picked = create_ui.selected >= 0;
    if (picked && scene.textbox.frames_per_direction() > 0) {
        // Above-box prompt (string.tbl id 0x1405 = "Character Name"; a
        // TBL scan of the 0x1380..0x1500 id band confirmed this).
        std::string np_owned;
        const char* nprompt = "CHARACTER NAME";
        if (auto found = lookup_string(scene, std::uint16_t(0x1405))) {
            np_owned = u16_to_utf8(*found);
            if (!np_owned.empty()) nprompt = np_owned.c_str();
        }
        // The name edit control stays where it is (create_label_lift).
        const int prompt_y = kNameTop - 14 - create_label_lift(scene.language);
        scene.font.draw_tinted(framebuffer, kScreenWidth, kScreenHeight, pal, 321, prompt_y,
                           nprompt, 200, 200, 200);
        blit_sprite(framebuffer, scene.textbox.frame(0, 0), pal, 319, kNameTop);
        draw_edit_field(framebuffer, scene, pal, create_ui.edit, elapsed_ms);
    }

    // Hardcore checkbox — chrome from clickbox.dc6 (frame 0 unchecked,
    // 1 checked). Label rendered to the LEFT of the box in the pale
    // grey D2 uses for inactive-but-toggleable text; goes bright gold
    // when checked.
    if (picked && scene.clickbox.frames_per_direction() >= 2 && !create_ui.hardcore_label.empty()) {
        const auto& frame = scene.clickbox.frame(0, create_ui.hardcore ? 1 : 0);
        blit_sprite(framebuffer, frame, pal, kHardcoreX, kHardcoreY);
        // Label rendered right of the box — RE'd hitbox 0x70b080 sits at
        // x=339 (20px right of the box's x=319), covering the label's
        // click zone.
        const int line_height = scene.font.line_height();
        const int label_x = kHardcoreX + kHardcoreW + 5;
        const int label_y = kHardcoreY + (kHardcoreH - line_height) / 2 - create_label_lift(scene.language);
        if (create_ui.hardcore)
            scene.font.draw_tinted(framebuffer, kScreenWidth, kScreenHeight, pal, label_x, label_y,
                               create_ui.hardcore_label, 255, 208, 80);
        else
            scene.font.draw_tinted(framebuffer, kScreenWidth, kScreenHeight, pal, label_x, label_y,
                               create_ui.hardcore_label, 180, 180, 180);
    }

    // Expansion Character, with a class picked: clickbox for a classic
    // class, the grey locked box for Druid / Assassin; its label as Hardcore's.
    if (create_ui.selected >= 0 && scene.clickbox.frames_per_direction() >= 2) {
        const bool locked = kUiToSaveClass[std::size_t(create_ui.selected)] >= 5;
        const auto& box = locked && scene.clickbox_grey.frames_per_direction() > 0 ? scene.clickbox_grey.frame(0, 0) : scene.clickbox.frame(0, create_ui.expansion ? 1 : 0);
        blit_sprite(framebuffer, box, pal, kHardcoreX, kExpansionY);
        const int label_y = kExpansionY + (kHardcoreH - scene.font.line_height()) / 2 - create_label_lift(scene.language);
        const auto shade = create_ui.expansion ? std::array<std::uint8_t, 3>{ 255, 208, 80 } : std::array<std::uint8_t, 3>{ 180, 180, 180 };
        scene.font.draw_tinted(framebuffer, kScreenWidth, kScreenHeight, pal, kHardcoreX + kHardcoreW + 5, label_y, create_ui.expansion_label, shade[0], shade[1], shade[2]);
    }

    // OK / EXIT buttons at the bottom — MediumSelButtonBlank chrome.
    // OK is disabled (no class picked yet or empty name): its chrome at half.
    for (const Button* button : {&create_ui.cancel_btn, &create_ui.ok_btn}) {
        const bool disabled = (button == &create_ui.ok_btn) && !create_ui.ok_live;
        if (!button->chrome || (button == &create_ui.ok_btn && !picked)) continue;
        if (g_pad_prompts.menus && create_ui.ask != CreateAnswer::made) continue;
        if (draw_pad_button(framebuffer, scene, *button, button == &create_ui.ok_btn ? pad::Button::Start : g_pad_prompts.back, disabled)) continue;
        draw_button_chrome(framebuffer, pal, *button, button->hovered && button->pressed, disabled);
        if (button->label)
            draw_button_label(framebuffer, scene, pal, *button, button->label, button->hovered && button->pressed);
    }

    // OK's boxes: a refusal (FUN_00433460: records 0xf7, 0xf9, 0xfa) or hardcore's warning (FUN_00430520: 0xcd..0xd0).
    if (create_ui.ask == CreateAnswer::made) return;
    dim_menu(framebuffer);
    const bool warning = create_ui.ask == CreateAnswer::warn_hardcore;
    blit_dc6_grid(framebuffer, warning ? scene.popup_warning : scene.popup_refusal, pal, 268, rec_top(350, 176), 2);
    // A line at each newline (FUN_004330a0).
    const auto& font = warning ? scene.font : scene.font24;
    std::vector<std::string_view> texts;
    for (std::string_view rest = create_ui.ask_text; !rest.empty();) {
        const auto end = rest.find('\n');
        texts.push_back(rest.substr(0, end));
        rest = end == std::string_view::npos ? std::string_view{} : rest.substr(end + 1);
    }
    for (const auto& row : d2d::font::text_box_rows(texts, 268, 320, 264, 120, font.line_height(), [&](std::string_view text) { return font.measure(text); }, 10, 8,
                                                    d2d::font::text_row_space(scene.language, font.tbl_height())))
        font.draw_tinted_baseline(framebuffer, kScreenWidth, kScreenHeight, pal, row.x, row.baseline, row.text, 255, 255, 255);
    const auto place = [&](const Button& button, const std::string& label) {
        blit_button_chrome(framebuffer, pal, scene.popup_button, button.x, button.y, button.hovered && button.pressed);
        draw_button_label(framebuffer, scene, pal, button, label, button.hovered && button.pressed);
    };
    if (warning) {
        place(create_ui.ask_cancel, create_ui.close_label);
        place(create_ui.ask_yes, create_ui.ok_label);
    } else place(create_ui.ask_close, create_ui.close_label);
}

int cinematics_unlocked(const std::string& seen) {
    auto has = [&](const char* key) { return seen.find(key) != std::string::npos; };
    if (has("d2xout")) return 7;
    if (has("d2xintro")) return 6;
    if (has("act4end")) return 5;
    if (has("act4start")) return 4;
    if (has("act3start")) return 3;
    if (has("act2start")) return 2;
    return 1;
}

CinematicsUI cinematics_ui(const Scene& scene, int unlocked) {
    CinematicsUI cinematics;
    cinematics.unlocked = unlocked;
    auto str = [&](std::uint16_t id, const char* fallback) {
        const auto found = lookup_string(scene, id);
        return found ? u16_to_utf8(*found) : std::string(fallback);
    };
    static constexpr int kBottom[7] = { 181, 224, 268, 310, 353, 396, 439 };
    for (int i = 0; i < 7; ++i) {
        cinematics.labels[std::size_t(i)] = str(std::uint16_t(0x5525 + i), "?");
        cinematics.entry[std::size_t(i)] = Button{ 262, rec_top(kBottom[i], 35), 272, 35, nullptr, &scene.btn_wide };
    }
    cinematics.cancel_label = str(0x13ef, "CANCEL");
    cinematics.cancel = Button{ 334, rec_top(488, 35), 128, 35, nullptr, &scene.medium_button,
                        Screen::Title, true };
    cinematics.heading = str(0x13fa, "SELECT CINEMATICS");
    return cinematics;
}

void render_cinematics(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CinematicsUI& cinematics) {
    blit_dc6_grid(framebuffer, scene.background, scene.pal, 0, 0, scene.bg_tiles_across);
    if (scene.cinematics_panel.frames_per_direction() >= 4) {
        const auto& panel = scene.cinematics_panel.frame(0, 0);
        const int x = 237, y = rec_top(505, 427);
        blit_sprite(framebuffer, panel, scene.pal, x, y);
        blit_sprite(framebuffer, scene.cinematics_panel.frame(0, 1), scene.pal, x + int(panel.width), y);
        blit_sprite(framebuffer, scene.cinematics_panel.frame(0, 2), scene.pal, x, y + int(panel.height));
        blit_sprite(framebuffer, scene.cinematics_panel.frame(0, 3), scene.pal, x + int(panel.width), y + int(panel.height));
    }
    // The heading (FUN_004313d0): record 0x3e (262, bottom 153, 272 x 35),
    // its pair at 0x7089bc (font 7, Font24), centred (flags 2), the text
    // added by FUN_004fd060 in colour 4 (gold: push 4 at 0x4fd064) through
    // the Sky PL2's shift (the screen's palette\sky, 0x4313e8). One line
    // sits as draw_text_box's.
    {
        const int width = scene.font24.measure(cinematics.heading);
        scene.font24.draw(framebuffer, kScreenWidth, kScreenHeight, scene.sky_pl2.text_palette(scene.pal, 4), 262 + (272 - width) / 2,
                          rec_top(153, 35) + (35 - scene.font24.line_height()) / 2, cinematics.heading);
    }
    // Labels bind here: the UI is returned by value, so pointers into its
    // own strings can't live in the Buttons.
    auto draw = [&](Button button, const std::string& label, bool enabled) {
        button.label = label.c_str();
        const bool pressed = enabled && button.hovered && button.pressed;
        draw_button_chrome(framebuffer, scene.pal, button, pressed, !enabled);
        draw_button_label(framebuffer, scene, scene.pal, button, label, pressed);
    };
    for (int i = 0; i < 7; ++i) draw(cinematics.entry[std::size_t(i)], cinematics.labels[std::size_t(i)], i < cinematics.unlocked);
    draw(cinematics.cancel, cinematics.cancel_label, true);
}

// The endgame screen (FUN_0044e770), its art and palette by DAT_007a04f4
// (the game's expansion flag): ui\menu\endgame or endgame2, each on its own
// palette\<name>\pal.dat; endgameok either way.
EndgameUI endgame_ui(const Scene& scene, const d2d::d2s::Header& header) {
    EndgameUI endgame;
    endgame.expansion = header.expansion();
    endgame.background = d2d::dc6::Sprite(scene.mpqs.read(endgame.expansion ? R"(data\global\ui\menu\endgame2.dc6)" : R"(data\global\ui\menu\endgame.dc6)"));
    endgame.ok = d2d::dc6::Sprite(scene.mpqs.read(R"(data\global\ui\menu\endgameok.dc6)"));
    endgame.pal = d2d::palette::Palette(scene.mpqs.read(endgame.expansion ? R"(data\global\palette\endgame2\pal.dat)" : R"(data\global\palette\endgame\pal.dat)"));
    auto str = [&](std::uint16_t id) {
        const auto found = lookup_string(scene, id);
        return found ? u16_to_utf8(*found) : std::string{};
    };
    endgame.lines = { str(0x13ea), str(0x13eb), str(0x13ec) };
    endgame.ok_label = str(0x13ee);
    endgame.name = header.name;
    // FUN_005068a0 on the game's difficulty: the title that difficulty earns.
    auto earned = header;
    earned.progression = std::uint8_t((header.active_difficulty() + 1) * (header.expansion() ? 5 : 4));
    endgame.titled = char_title(earned) + header.name;
    return endgame;
}

bool endgame_on_ok(int x, int y) {
    return x >= int(kScreenWidth) / 2 - 0x30 && x <= int(kScreenWidth) / 2 + 0x30 && y >= int(kScreenHeight) - 0x70 && y <= int(kScreenHeight) - 0x50;
}

// Classic (FUN_0044e770 with DAT_007a04f4 clear): two 320x480 halves
// bottom-anchored at (0, 256) (0, H-1) / (W/2, 256) (W/2, H); in font42
// gold, centred: 0x13ea at baseline 62, 0x13eb at 107, the name at 187,
// 0x13ec at 232, the title just earned and the name at 277 (FUN_0044d3e0,
// FUN_0044e5a0). LoD (set; the leave forced 800x600, FUN_0044ba20(2)):
// twelve 256-wide cels at x 0, 256, 512, 768 on bottoms 256, 512, 600;
// 0x13ea at 100, no 0x13eb, the name at 187, 0x13ec at 272 (0x110), the
// title and name at 357 (0x165). endgameok at (W/2-48, H-80) with 0x13ee
// in font16 (pressed: 2 left, 2 down); its click (FUN_0044e4f0) goes on to
// the main menu.
void render_endgame(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const EndgameUI& endgame, bool with_ok) {
    constexpr int kWidth = int(kScreenWidth), kHeight = int(kScreenHeight);
    std::fill(framebuffer.begin(), framebuffer.end(), std::uint8_t{0});
    for (std::size_t i = 3; i < framebuffer.size(); i += 4) framebuffer[i] = 0xFF;
    const int cels = std::min(d2d::client::endgame_cels(endgame.expansion), int(endgame.background.frames_per_direction()));
    for (int cel = 0; cel < cels; ++cel) {
        const auto& frame = endgame.background.frame(0, cel);
        const auto spot = d2d::client::endgame_cel(endgame.expansion, cel, kWidth, kHeight);
        blit_sprite(framebuffer, frame, endgame.pal, spot.left, spot.bottom - int(frame.height));
    }
    // 0x44d390
    auto centred = [&](const d2d::font::Font& font, const std::string& text, int baseline, const std::uint8_t* tint, int shift = 0) {
        font.draw_tinted(framebuffer, kScreenWidth, kScreenHeight, endgame.pal, kWidth / 2 - font.measure(text) / 2 - shift,
                         baseline - font.line_height() + 1, text, tint[0], tint[1], tint[2]);
    };
    const auto baselines = d2d::client::endgame_baselines(endgame.expansion);
    centred(scene.font42, endgame.lines[0], baselines.heading, kTextGold);
    if (baselines.second != 0) centred(scene.font42, endgame.lines[1], baselines.second, kTextGold);
    centred(scene.font42, endgame.name, baselines.name, kTextGold);
    centred(scene.font42, endgame.lines[2], baselines.known_as, kTextGold);
    centred(scene.font42, endgame.titled, baselines.title, kTextGold);
    if (!with_ok) return;
    if (endgame.ok.frames_per_direction() >= 2) {
        const auto& button = endgame.ok.frame(0, endgame.pressed ? 1 : 0);
        blit_sprite(framebuffer, button, endgame.pal, kWidth / 2 - 0x30, kHeight - 0x50 - int(button.height));
    }
    static constexpr std::uint8_t kWhite[3] = { 255, 255, 255 };
    const int press = endgame.pressed ? 2 : 0;
    centred(scene.font, endgame.ok_label, kHeight - 0x58 + press, kWhite, press);
}

TitleUI other_multiplayer_ui(const Scene& scene, bool by_touch) {
    TitleUI menu;
    menu.labels.reserve(3);
    menu.buttons.reserve(3);
    // OPEN BATTLE.NET does nothing (deviations.md, Approximations #16).
    struct Entry { int y; int tbl_id; const char* fallback; Screen target; };
    static constexpr Entry kEntries[] = { { 310, 0x13fb, "OPEN BATTLE.NET", Screen::OtherMultiplayer },
                                          { 350, 0x13fc, "TCP/IP GAME", Screen::TcpIp },
                                          { 568, 0x13ef, "CANCEL", Screen::Title } };
    for (const auto& [top, tbl_id, fallback, target] : kEntries) {
        const auto found = lookup_string(scene, std::uint16_t(tbl_id));
        menu.labels.push_back(found ? u16_to_utf8(*found) : std::string(fallback));
        menu.buttons.push_back(Button{ 264, rec_top(top, 35), 272, 35, menu.labels.back().c_str(), &scene.btn_wide,
                                       target, target != Screen::OtherMultiplayer });
    }
    if (by_touch) for (std::size_t at = 0; at < menu.buttons.size(); ++at) {
        auto& button = menu.buttons[at];
        button.x = 142;
        button.y = at < 2 ? 296 + int(at) * 90 : 508;
        button.width = 516;
        button.height = kFingerHigh;
    }
    return menu;
}

// FUN_0042ff20: loopback means no network; HOST, JOIN and the label go dark.
void tcpip_address(TcpIpUI& tcpip, const std::string& own_ip) {
    tcpip.has_ip = own_ip != "127.0.0.1";
    tcpip.ip = tcpip.has_ip ? own_ip : tcpip.no_address;
}

TcpIpUI tcpip_ui(const Scene& scene, const std::string& own_ip) {
    auto str = [&](std::uint16_t id, const char* fallback) {
        const auto found = lookup_string(scene, id);
        return found ? u16_to_utf8(*found) : std::string(fallback);
    };
    TcpIpUI tcpip;
    tcpip.heading = str(0x13fd, "TCP/IP Options");
    tcpip.ip_label = str(0x1401, "Your IP Address is: ");
    tcpip.no_address = str(0x1404, "Cannot detect a valid TCP/IP address.");
    tcpip_address(tcpip, own_ip);
    tcpip.host_label = str(0x13fe, "HOST GAME");
    tcpip.join_label = str(0x13ff, "JOIN GAME");
    tcpip.cancel_label = str(0x13ef, "CANCEL");
    tcpip.ok_label = str(0x13ee, "OK");
    tcpip.host_text = str(0x1402, "");
    tcpip.join_text = str(0x1403, "");
    tcpip.prompt = str(0x2b1f, "Enter Host IP Address to Join Game");
    // HOST GAME hosts d2d players (lan-host.md); JOIN GAME tries a d2d host, then a game.exe one.
    tcpip.host = Button{ 265, rec_top(206, 35), 272, 35, nullptr, &scene.btn_wide };
    tcpip.join = Button{ 265, rec_top(264, 35), 272, 35, nullptr, &scene.btn_wide };
    tcpip.cancel = Button{ 39, rec_top(571, 35), 128, 35, nullptr, &scene.medium_button, Screen::OtherMultiplayer, true };
    tcpip.box_cancel = Button{ 281, rec_top(337, 32), 96, 32, nullptr, &scene.cancel_button };
    tcpip.box_ok = Button{ 421, rec_top(337, 32), 96, 32, nullptr, &scene.cancel_button };
    tcpip.no_connect = str(0x145b, "Cannot Connect to Server");
    tcpip.popup_ok = Button{ 351, rec_top(337, 32), 96, 32, nullptr, &scene.cancel_button };
    return tcpip;
}

void render_tcpip(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const TcpIpUI& tcpip, std::uint32_t elapsed_ms) {
    blit_dc6_grid(framebuffer, scene.tcpip_bg, scene.pal, 0, 0, 4);
    constexpr std::uint8_t kGrey = 105;
    auto button = [&](const Button& place, const std::string& label, bool enabled) {
        const bool pressed = enabled && place.hovered && place.pressed;
        draw_button_chrome(framebuffer, scene.pal, place, pressed, !enabled);
        draw_button_label(framebuffer, scene, scene.pal, place, label, pressed);
    };
    auto text = [&](const d2d::font::Font& font, const std::string& line, int x, int y, int width, int height, bool enabled = true) {
        draw_text_box(framebuffer, scene, font, line, x, y, width, height, enabled ? 255 : kGrey);
    };
    // FUN_00432ef0 changes records 0x103 and 0x10c for language 9.
    text(scene.font42, tcpip.heading, 100, scene.language == 9 ? 70 : 76, 600, 40);
    text(scene.font, tcpip.ip_label, 270, 156, 272, 40, tcpip.has_ip);
    text(scene.font, tcpip.ip, 265, 171, 272, 40);
    button(tcpip.host, tcpip.host_label, tcpip.has_ip);
    button(tcpip.join, tcpip.join_label, tcpip.has_ip);
    button(tcpip.cancel, tcpip.cancel_label, true);
    // The buttons' hover texts (FUN_00430120 / FUN_00430160 show records 0x108 / 0x109).
    if (!tcpip.box_open && tcpip.has_ip && (tcpip.host.hovered || tcpip.join.hovered))
        draw_text_box(framebuffer, scene, scene.font_formal11,
                      tcpip.host.hovered ? tcpip.host_text : tcpip.join_text, 265, 520, 272, 210,
                      255, tcpip.join.hovered ? 2 : 0);
    if (!tcpip.box_open) return;
    // The join box: PopUpOKCancel2 (0x10f), its prompt (0x10c), IPAddressBox
    // (0x10e) and the edit line (0x10d, FontFormal12, from its left edge).
    blit_dc6_grid(framebuffer, scene.popup_ok_cancel, scene.pal, 268, rec_top(350, 176), 2);
    text(scene.font, tcpip.prompt, 300, scene.language == 9 ? 238 : 250, 200, 50);
    if (scene.ip_box.frames_per_direction() > 0) blit_sprite(framebuffer, scene.ip_box.frame(0, 0), scene.pal, 291, rec_top(270, 26));
    draw_edit_field(framebuffer, scene, scene.pal, tcpip.edit, elapsed_ms);
    button(tcpip.box_cancel, tcpip.cancel_label, true);
    button(tcpip.box_ok, tcpip.ok_label, true);
}

void render_tcpip_popup(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const TcpIpUI& tcpip) {
    if (tcpip.popup.empty()) return;
    dim_menu(framebuffer);
    // FUN_00433380 on a Sky screen: PopUpOK (0xde), the message (0xe0, Font24), OK (0xe1).
    blit_dc6_grid(framebuffer, scene.popup_ok, scene.pal, 268, rec_top(350, 176), 2);
    draw_text_box(framebuffer, scene, scene.font24, tcpip.popup, 268, 300, 264, 100, 255, 10, 8);
    const auto& ok = tcpip.popup_ok;
    blit_button_chrome(framebuffer, scene.pal, scene.cancel_button, ok.x, ok.y, ok.hovered && ok.pressed);
    draw_button_label(framebuffer, scene, scene.pal, ok, tcpip.ok_label, ok.hovered && ok.pressed);
}

void render_connecting(std::vector<std::uint8_t>& framebuffer, const Scene& scene) {
    // FUN_0042f6e0's DAT_007795f0 == 0 branch: records 0xde, 0xdf and
    // 0xe0.  Record 0xdf is hidden, so only PopUpOK and its text remain.
    constexpr auto layout = connecting_screen(false);
    blit_dc6_grid(framebuffer, scene.popup_ok, scene.pal, layout.box_x,
                  rec_top(layout.box_bottom, layout.box_height), 2);
    const auto found = lookup_string(scene, layout.string_id);
    const std::string text = found ? u16_to_utf8(*found) : "PLEASE WAIT";
    draw_text_box(framebuffer, scene, scene.font24, text, layout.text_x,
                  layout.text_bottom, layout.text_width, layout.text_height,
                  255, 10, 8);
}

TitleUI title_ui(const Scene& scene, bool coop, bool by_touch) {
    struct Spec {
        int x, y, width, height;
        std::uint16_t tbl_id;
        const char* fallback;
        const d2d::dc6::Sprite* chrome;
        bool do_switch = false;
        Screen goto_screen = Screen::Title;
        bool quit = false;
    };
    // ID map derived from menu records — see docs/research/re/frontend-menu-table.md.
    const auto primary_bottoms = title_primary_bottoms(scene.title_expansion);
    const Spec specs[] = {
        {264, primary_bottoms[0], 272, 35, 0x13f2, "SINGLE PLAYER", &scene.btn_wide,
            true, title_single_player_creates(!scene.saves.empty()) ? Screen::CharCreate : Screen::CharSelect, false},
        {264, primary_bottoms[1], 272, 35, 0x13f3, "BATTLE.NET",        &scene.btn_wide2},
        {264, primary_bottoms[2], 272, 25, 0,      "GATEWAY: LOCAL",    &scene.btn_narrow},
        {264, primary_bottoms[3], 272, 35, 0x13f4, "OTHER MULTIPLAYER", &scene.btn_wide,
            true, Screen::OtherMultiplayer, false},
        {264, 528, 135, 25, 0x13f6, "CREDITS",           &scene.btn_short,
            true, Screen::Credits, false},
        {402, 528, 135, 25, 0x13f7, "CINEMATICS",        &scene.btn_short,
            true, Screen::Cinematics, false},
        {264, 568, 272, 35, 0x13f5, "EXIT DIABLO II",    &scene.btn_wide,
            false, Screen::Title, true},
    };
    TitleUI title;
    title.version = std::string(title_version_box().text);
    title.labels.reserve(sizeof(specs) / sizeof(specs[0]));
    title.buttons.reserve(title.labels.capacity());
    for (const auto& spec : specs) {
        std::string label;
        if (spec.tbl_id) {
            if (auto found = lookup_string(scene, spec.tbl_id)) label = u16_to_utf8(*found);
        }
        if (by_touch && spec.quit) label = string_id(scene, 0x13ed);   // Exit, as on the other screens
        if (label.empty() && spec.fallback) label = by_touch && spec.quit ? "EXIT" : spec.fallback;
        if (coop && spec.tbl_id == 0x13f2) label += " / COOP";   // d2d: local co-op starts here too (deviations.md)
        title.labels.push_back(std::move(label));
        title.buttons.push_back(Button{
            spec.x, rec_top(spec.y, spec.height), spec.width, spec.height,
            title.labels.back().c_str(),
            spec.chrome, spec.goto_screen, spec.do_switch, spec.quit, false, false,
        });
    }
    if (by_touch) {                                          // the same order, the short ones side by side
        struct Place { int x, row, width; };
        static constexpr std::array<Place, 7> kPlaces{ { { 142, 0, 516 }, { 142, 1, 319 }, { 464, 1, 194 }, { 142, 2, 516 }, { 142, 3, 170 }, { 315, 3, 170 }, { 488, 3, 170 } } };
        for (std::size_t at = 0; at < std::min(kPlaces.size(), title.buttons.size()); ++at) {
            auto& button = title.buttons[at];
            button.x = kPlaces[at].x;
            button.y = 248 + kPlaces[at].row * 87;
            button.width = kPlaces[at].width;
            button.height = kFingerHigh;
        }
    }
    return title;
}

}  // namespace d2d::client
