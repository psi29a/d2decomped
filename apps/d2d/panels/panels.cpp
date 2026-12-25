// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for panels/panels.hpp: inventory, character, HUD, automap, waypoint panels.
#include "panels/panels.hpp"

#include "common.hpp"
#include "items/items.hpp"
#include "panels/storage_close.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <ai/units.hpp>
#include <ammo_alert.hpp>
#include <automap_cells.hpp>
#include <automap_miniature.hpp>
#include <automap_scroll.hpp>
#include <blend.hpp>
#include <d2s.hpp>
#include <d2s_automap.hpp>
#include <d2s_items.hpp>
#include <drlg.hpp>
#include <durability_alert.hpp>
#include <font.hpp>
#include <help_button.hpp>
#include <hud_glide.hpp>
#include <hud_globe.hpp>
#include <item_text.hpp>
#include <label.hpp>
#include <language.hpp>
#include <level_ids.hpp>
#include <number_text.hpp>
#include <object_ids.hpp>
#include <palette.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <screen_size.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <use_marks.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <functional>
#include <iterator>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {
// FUN_00483e40: a hovered identified, socketed grid item's sockets, each
// GemSocket with what fills it over the item; places in half cells from
// 0x6d91e8, [sockets - 1][width - 1][height - 1] (0, 0: none for that size).
void draw_sockets(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Item& item, int box_w, int box_h, int left, int top,
                  const d2d::palette::Palette& pal) {
    using Place = std::array<std::pair<int, int>, 6>;
    static constexpr std::array<std::array<std::array<Place, 4>, 2>, 6> kPlaces{ {
        { { { { Place{ { { 1, 1 } } }, Place{ { { 1, 2 } } }, Place{ { { 1, 3 } } }, Place{ { { 1, 4 } } } } },
            { { Place{ { { 2, 1 } } }, Place{ { { 2, 2 } } }, Place{ { { 2, 3 } } }, Place{ { { 2, 4 } } } } } } },
        { { { { Place{}, Place{ { { 1, 1 }, { 1, 3 } } }, Place{ { { 1, 2 }, { 1, 4 } } }, Place{ { { 1, 3 }, { 1, 5 } } } } },
            { { Place{ { { 1, 1 }, { 3, 1 } } }, Place{ { { 2, 1 }, { 2, 3 } } }, Place{ { { 2, 2 }, { 2, 4 } } }, Place{ { { 2, 2 }, { 2, 6 } } } } } } },
        { { { { Place{}, Place{}, Place{ { { 1, 1 }, { 1, 3 }, { 1, 5 } } }, Place{ { { 1, 2 }, { 1, 4 }, { 1, 6 } } } } },
            { { Place{}, Place{ { { 1, 1 }, { 3, 1 }, { 2, 3 } } }, Place{ { { 2, 1 }, { 2, 3 }, { 2, 5 } } }, Place{ { { 2, 2 }, { 2, 4 }, { 2, 6 } } } } } } },
        { { { { Place{}, Place{}, Place{}, Place{ { { 1, 1 }, { 1, 3 }, { 1, 5 }, { 1, 7 } } } } },
            { { Place{}, Place{ { { 1, 1 }, { 3, 3 }, { 1, 3 }, { 3, 1 } } }, Place{ { { 1, 2 }, { 3, 4 }, { 1, 4 }, { 3, 2 } } }, Place{ { { 2, 1 }, { 2, 3 }, { 2, 5 }, { 2, 7 } } } } } } },
        { { { { Place{}, Place{}, Place{}, Place{} } },
            { { Place{}, Place{}, Place{ { { 2, 3 }, { 1, 1 }, { 3, 5 }, { 1, 5 }, { 3, 1 } } }, Place{ { { 2, 4 }, { 1, 2 }, { 3, 6 }, { 1, 6 }, { 3, 2 } } } } } } },
        { { { { Place{}, Place{}, Place{}, Place{} } },
            { { Place{}, Place{}, Place{ { { 1, 1 }, { 1, 3 }, { 1, 5 }, { 3, 1 }, { 3, 3 }, { 3, 5 } } }, Place{ { { 1, 2 }, { 1, 4 }, { 1, 6 }, { 3, 2 }, { 3, 4 }, { 3, 6 } } } } } } },
    } };
    if (!item.identified || !item.socketed || item.sockets < 1 || item.sockets > 6 || scene.gem_socket.frames_per_direction() == 0) return;
    const auto [width, height] = d2d::rules::item_size(scene.rules, item.code);
    if (width < 1 || width > 2 || height < 1 || height > 4) return;
    const auto& places = kPlaces[std::size_t(item.sockets - 1)][std::size_t(width - 1)][std::size_t(height - 1)];
    const auto& socket = scene.gem_socket.frame(0, 0);
    for (int i = 0; i < item.sockets; ++i) {
        const auto [col, row] = places[std::size_t(i)];
        const int socket_x = (col - 1) * box_w / 2 + left - 1, bottom = (row + 1) * box_h / 2 + top;
        blit_sprite(framebuffer, socket, pal, socket_x, bottom - int(socket.height) + 1);
        if (std::size_t(i) >= item.socketed_items.size()) continue;
        const auto& gem = item.socketed_items[std::size_t(i)];
        if (const auto* spr = scene.item_sprite(gem); spr && spr->frames_per_direction() > 0) blit_sprite(framebuffer, spr->frame(0, 0), scene.item_pal(gem, pal), socket_x, bottom - box_h);
    }
}
// game.exe's item tooltips don't draw on the spot: FUN_0048dd90 (the
// inventory and storage panels' hovered item, from FUN_0048edf0) hands its
// text to FUN_00502280, which only keeps it, and FUN_00456ee0 draws it with
// FUN_00503000 after the panels and the mini-panel (char-panel.md "Hover
// texts"). So the tooltip sits over the gold and close buttons, and over the
// stash or cube drawn after the inventory.
void hover_text_or_keep(KeptHover* keep, std::vector<std::uint8_t>& framebuffer, const Scene& scene, std::vector<TextLine> lines,
                        int left, int right, int top, int bottom) {
    if (keep) *keep = KeptHover{ std::move(lines), left, right, top, bottom };
    else draw_hover_text(framebuffer, scene, lines, left, right, top, bottom);
}
}  // namespace

void draw_kept_hover(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const KeptHover& kept) {
    draw_hover_text(framebuffer, scene, kept.lines, kept.left, kept.right, kept.top, kept.bottom);
}

// FUN_004839d0, FUN_00483a70: the palette's nearest to a dark red, green or yellow, a quarter of it over what's there.
void draw_held_mark(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const HeldMark& mark, int panel) {
    if (mark.kind < 0 || mark.panel != panel) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const auto colour = pal[pal.nearest(mark.kind == d2d::rules::HeldPlace::kFits ? 0 : 0x80, mark.kind == d2d::rules::HeldPlace::kBarred ? 0 : 0x80, 0)];
    tint_box(framebuffer, mark.rect, { int(colour.r), int(colour.g), int(colour.b) });
}

void draw_inventory(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const Scene::InvLayout& layout,
                    const std::vector<d2d::d2s::Item>& items, int mouse_x , int mouse_y , const d2d::rules::Wearer* wearer ,
                    const std::function<std::string(const d2d::d2s::Item&)>* price, bool weapon_set_two, const d2d::d2s::Header* header,
                    bool player_state_36, KeptHover* tip, const std::vector<d2d::rules::UseMark>* use_marks, bool repairing, bool storage_open) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    // invchar6.dc6 holds two 2x2 panels (256+64 wide, 256+176 tall);
    // frames 4..7 are the inventory, 0..3 the character-stats page.
    if (scene.inv_panel.frames_per_direction() >= 8) {
        const auto& frame = scene.inv_panel.frame(0, 4);
        blit_sprite(framebuffer, frame, pal, layout.panel_x, layout.panel_y);
        blit_sprite(framebuffer, scene.inv_panel.frame(0, 5), pal, layout.panel_x + int(frame.width), layout.panel_y);
        blit_sprite(framebuffer, scene.inv_panel.frame(0, 6), pal, layout.panel_x, layout.panel_y + int(frame.height));
        blit_sprite(framebuffer, scene.inv_panel.frame(0, 7), pal, layout.panel_x + int(frame.width), layout.panel_y + int(frame.height));
    }
    namespace body = d2d::d2s::body_location;
    if (weapon_set_two && scene.inv_tab.frames_per_direction() >= 2)
        for (const auto& [tab_frame, slot] : { std::pair{ 0u, body::kLeftArm }, std::pair{ 1u, body::kRightArm } }) {
            const auto& box = layout.slots[std::size_t(slot)];
            const auto& art = scene.inv_tab.frame(0, tab_frame);
            blit_sprite(framebuffer, art, pal, box[0] - 5, box[1] + box[3] + 4 - int(art.height));
        }
    // Empty body slots show their outline (FUN_0048edf0): each slot's art and
    // frame, at its box's left + dx, bottom + dy (table 0x7220b0). A hand
    // stays bare beside a two-handed weapon (FUN_0063d340 == 2: items +0x11c).
    {
        struct Outline { int slot; const d2d::dc6::Sprite* art; std::uint32_t frame; int dx, dy; };
        const std::array<Outline, 10> outlines{ {
            { body::kTorso, &scene.inv_armor, 0, 2, -2 }, { body::kBelt, &scene.inv_belt, 0, 0, -1 },
            { body::kFeet, &scene.inv_boots, 0, -1, -4 }, { body::kHead, &scene.inv_helm_glove, 1, 0, -1 },
            { body::kGloves, &scene.inv_helm_glove, 0, -1, -2 }, { body::kNeck, &scene.inv_ring_amulet, 0, 0, -1 },
            { body::kRightRing, &scene.inv_ring_amulet, 1, 0, -1 }, { body::kLeftRing, &scene.inv_ring_amulet, 1, 0, -1 },
            { body::kRightArm, &scene.inv_weapons, 0, 0, -2 }, { body::kLeftArm, &scene.inv_weapons, 0, 0, -2 },
        } };
        auto worn = [&](int slot) -> const d2d::d2s::Item* {
            for (const auto& item : items)
                if (item.location == d2d::d2s::item_location::kEquipped && item.slot == slot) return &item;
            return nullptr;
        };
        auto two_handed = [&](const d2d::d2s::Item* item) {
            const auto info = item ? scene.rules.item_info.find(item->code) : scene.rules.item_info.end();
            return info != scene.rules.item_info.end() && info->second.two_handed;
        };
        for (const auto& outline : outlines) {
            if (worn(outline.slot) || outline.art->frames_per_direction() <= outline.frame) continue;
            if (outline.slot == body::kRightArm && two_handed(worn(body::kLeftArm))) continue;
            if (outline.slot == body::kLeftArm && two_handed(worn(body::kRightArm))) continue;
            const auto& box = layout.slots[std::size_t(outline.slot)];
            const auto& art = outline.art->frame(0, outline.frame);
            const int set_two = weapon_set_two && (outline.slot == body::kRightArm || outline.slot == body::kLeftArm) ? 4 : 0;   // as the items
            blit_sprite(framebuffer, art, pal, box[0] + outline.dx + set_two, box[1] + box[3] + outline.dy - set_two - int(art.height));
        }
    }
    auto draw_in = [&](const d2d::d2s::Item& item, int x, int y, int width, int height) {
        const auto* spr = scene.item_sprite(item);
        if (!spr || spr->frames_per_direction() == 0) return;
        const auto& frame = spr->frame(0, 0);
        blit_sprite(framebuffer, frame, scene.item_pal(item, pal), x + (width - int(frame.width)) / 2, y + (height - int(frame.height)) / 2);
    };
    const d2d::d2s::Item* hover = nullptr;
    std::array<int, 4> hover_box{};
    // 0x7bcbe4 is clear while a cursor item is held (FUN_00487000), so the
    // cell under the mouse is green only with an empty hand.
    const bool hand_empty = std::none_of(items.begin(), items.end(), [](const d2d::d2s::Item& entry) {
        return entry.location == d2d::d2s::item_location::kCursor;
    });
    for (const auto& item : items) {
        std::array<int, 4> rect{};
        if (item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kInventory) {
            const auto info = scene.rules.item_info.find(item.code);
            const int item_width = info != scene.rules.item_info.end() ? info->second.width : 1;
            const int item_height = info != scene.rules.item_info.end() ? info->second.height : 1;
            rect = { layout.grid_x + item.column * layout.box_w, layout.grid_y + item.row * layout.box_h, item_width * layout.box_w, item_height * layout.box_h };
        } else if (item.location == d2d::d2s::item_location::kEquipped && item.slot >= d2d::d2s::body_location::kFirst && item.slot <= d2d::d2s::body_location::kLast) {
            rect = layout.slots[std::size_t(item.slot)];
            if (weapon_set_two && (item.slot == body::kRightArm || item.slot == body::kLeftArm)) { rect[0] += 4; rect[1] -= 4; }
        }
        if (rect[2] <= 0) continue;
        if (item.location == d2d::d2s::item_location::kStored && wearer) {
            const bool under_cursor = hand_empty && mouse_x >= rect[0] && mouse_x < rect[0] + rect[2] && mouse_y >= rect[1] && mouse_y < rect[1] + rect[3];
            const bool marked = use_marks && d2d::rules::use_marked(*use_marks, item.id);   // FUN_00625760(item, 2): its use mark
            tint_cells(framebuffer, scene, item, *wearer, rect, header, under_cursor, marked, player_state_36);
        }
        draw_in(item, rect[0], rect[1], rect[2], rect[3]);
        if (mouse_x >= rect[0] && mouse_x < rect[0] + rect[2] && mouse_y >= rect[1] && mouse_y < rect[1] + rect[3]) { hover = &item; hover_box = rect; }
    }
    // A body slot's box (FUN_00487230): none with an item on the cursor; an arm box picks by the hands (arm_box_item).
    const auto worn_at = [&](int slot) -> const d2d::d2s::Item* {
        for (const auto& item : items)
            if (item.location == d2d::d2s::item_location::kEquipped && item.slot == slot) return &item;
        return nullptr;
    };
    for (int slot = d2d::d2s::body_location::kFirst; slot <= d2d::d2s::body_location::kLast; ++slot) {
        auto box = layout.slots[std::size_t(slot)];
        const bool arm = slot == body::kRightArm || slot == body::kLeftArm;
        if (weapon_set_two && arm) { box[0] += 4; box[1] -= 4; }
        if (box[2] <= 0 || mouse_x < box[0] || mouse_x >= box[0] + box[2] || mouse_y < box[1] || mouse_y >= box[1] + box[3]) continue;
        const auto* picked = !hand_empty ? nullptr
                             : arm ? d2d::rules::arm_box_item(scene.rules, slot, worn_at(slot), worn_at(body::kRightArm), worn_at(body::kLeftArm),
                                                             wearer && wearer->cls == d2d::d2s::kBarbarian, repairing)
                                   : worn_at(slot);
        hover = picked;
        if (picked) {
            hover_box = layout.slots[std::size_t(picked->slot)];        // where it's drawn: its sockets centre there
            if (weapon_set_two && (picked->slot == body::kRightArm || picked->slot == body::kLeftArm)) { hover_box[0] += 4; hover_box[1] -= 4; }
        }
        break;
    }
    if (hover && hover->location == d2d::d2s::item_location::kStored) draw_sockets(framebuffer, scene, *hover, layout.box_w, layout.box_h, hover_box[0], hover_box[1], pal);
    if (hover && hover->location == d2d::d2s::item_location::kEquipped) {   // FUN_0048b540: the item's cells centred in its slot
        const auto [width, height] = d2d::rules::item_size(scene.rules, hover->code);
        draw_sockets(framebuffer, scene, *hover, layout.box_w, layout.box_h, hover_box[0] + (hover_box[2] - width * layout.box_w) / 2,
                     hover_box[1] + (hover_box[3] - height * layout.box_h) / 2, pal);
    }
    if (hover) {
        // An NPC's store open (its sell price set), and the game's difficulty: where the hover is read.
        const d2d::game::HoverPlace place{ header ? header->active_difficulty() : 0, price && *price, false, storage_open };
        auto lines = item_lines(scene, *hover, wearer ? wearer->lvl : 1, wearer, &items, place);
        if (price && *price) add_price_line(lines, (*price)(*hover));
        hover_text_or_keep(tip, framebuffer, scene, std::move(lines), hover_box[0], hover_box[0] + hover_box[2],
                           hover_box[1] + hover_box[3], hover_box[1]);
    }
}

int stat_button_at(int mouse_x, int mouse_y) {
    for (int i = 0; i < 4; ++i) {
        const auto& button = kStatButtons[i];
        const int x = mouse_x - panel_dx(), y = mouse_y - panel_dy();
        if (x > button.x && x < button.x + 40 && y > button.y - 22 && y < button.y) return i;
    }
    return -1;
}

void draw_char_panel(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Stats& stats,
                     const PanelStats& panel,
                     std::string_view name, int class_idx, int pressed_button) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int panel_x = panel_dx(), panel_y = panel_dy();
    if (scene.inv_panel.frames_per_direction() >= 8) {
        const auto& frame = scene.inv_panel.frame(0, 0);
        blit_sprite(framebuffer, frame, pal, panel_x, panel_y);
        blit_sprite(framebuffer, scene.inv_panel.frame(0, 1), pal, panel_x + int(frame.width), panel_y);
        blit_sprite(framebuffer, scene.inv_panel.frame(0, 2), pal, panel_x, panel_y + int(frame.height));
        blit_sprite(framebuffer, scene.inv_panel.frame(0, 3), pal, panel_x + int(frame.width), panel_y + int(frame.height));
    }
    // As FUN_004a7d00 draws it: text centred in [x0, x1] as
    // x0 + (x1 - x0 + 1 - w) / 2 (left-aligned when it doesn't fit), y the
    // baseline. Labels in font6, a "Fire\nResistance" pair at y-4 / y+4;
    // values in font16, dropping to font8 when > 999 or too wide (life/
    // mana/stamina); name font16/font8/font6 by length, class font16.
    // Colour (local_8 in FUN_004a7d00): strength .. max stamina blue when
    // their total is over the character's own, red when under (life, mana,
    // stamina themselves stay white). Defense and the resistances take
    // their states' blue / red (red wins); a resistance at its cap is gold
    // unless blue, one below 0 red.
    auto pick = [&](const d2d::font::Font& font) -> const d2d::font::Font& {
        return font.line_height() > 0 ? font : scene.font;
    };
    const auto& f16 = scene.font;
    const auto& font8 = pick(scene.font_small);
    const auto& font6 = pick(scene.font_tiny);
    auto text = [&](const d2d::font::Font& font, int left, int right, int y, const std::string& label, int colour = 0) {
        const int width = font.measure(label);
        const int x = width < right - left + 1 ? left + (right - left + 1 - width) / 2 : left;
        // Glyph cells blit bottom-anchored at y, like any DC6 (font6 cells
        // are 11 tall with the baseline on row 8).
        const int text_y = panel_y + y - int(font.sheet().frame(0, 0).height) + 1;
        static constexpr std::array<std::array<std::uint8_t, 3>, 10> kRgb{ { { 255, 255, 255 }, { 255, 77, 77 }, { 0, 255, 0 }, { 105, 105, 255 }, { 199, 179, 119 },
                                                                              { 255, 255, 255 }, { 255, 255, 255 }, { 255, 255, 255 }, { 255, 255, 255 }, { 255, 255, 100 } } };
        if (colour == 0) font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_x + x, text_y, label);
        else font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_x + x, text_y, label, kRgb[std::size_t(colour)][0], kRgb[std::size_t(colour)][1], kRgb[std::size_t(colour)][2]);
    };
    for (const auto& label : kCharLabels) {
        const auto found = lookup_string(scene, std::uint16_t(label.id));
        if (!found) continue;
        const auto txt = u16_to_utf8(*found);
        if (const auto newline = txt.find('\n'); newline != txt.npos) {
            text(font6, label.left, label.right, label.y - 4, txt.substr(0, newline));
            text(font6, label.left, label.right, label.y + 4, txt.substr(newline + 1));
        } else {
            text(font6, label.left, label.right, label.y, txt);
        }
    }
    for (const auto& value_def : kCharValues) {
        const bool fixed = value_def.id >= d2d::d2s::kLife && value_def.id <= d2d::d2s::kMaxStamina;       // life/mana/stamina, 8.8
        std::int64_t value = fixed ? stats.fixed(value_def.id) : stats.get(value_def.id);
        int colour = 0;                                   // 1 red, 3 blue, 4 gold
        if (value_def.id < d2d::d2s::kLevel && value_def.id != d2d::d2s::kLife && value_def.id != d2d::d2s::kMana && value_def.id != d2d::d2s::kStamina) {   // the maxima already hold theirs (Fight::item_max)
            const auto bonus = panel.bonus[std::size_t(value_def.id)];
            if (value_def.id <= d2d::d2s::kVit) value += bonus;
            colour = bonus > 0 ? 3 : bonus < 0 ? 1 : 0;
        }
        auto state_colour = [&](std::uint8_t bit) { return (panel.red & bit) ? 1 : (panel.blue & bit) ? 3 : 0; };
        auto res = [&](int resist_index, std::uint8_t bit) {
            value = panel.res[std::size_t(resist_index)];
            colour = state_colour(bit);
            if (value >= panel.res_cap[std::size_t(resist_index)]) colour = colour == 3 ? 3 : 4;
            else if (value < 0) colour = 1;
        };
        switch (value_def.id) {
            case d2d::d2s::kNextExperience: value = panel.next; break;
            case d2d::d2s::kArmorClass: value = panel.defense; colour = state_colour(d2d::rules::kPanelDefense); break;
            case d2d::d2s::kFireResist: res(0, d2d::rules::kPanelFire); break;
            case d2d::d2s::kColdResist: res(1, d2d::rules::kPanelCold); break;
            case d2d::d2s::kLightningResist: res(2, d2d::rules::kPanelLightning); break;
            case d2d::d2s::kPoisonResist: res(3, d2d::rules::kPanelPoison); break;
            default: break;
        }
        if (value_def.id == d2d::d2s::kNextExperience && value < 0) continue;                // max level: blank
        // FUN_004a7d00: experience and the next level's through the unsigned
        // comma formatter (FUN_00525350), the stat's dword.
        const bool grouped = value_def.id == d2d::d2s::kExp || value_def.id == d2d::d2s::kNextExperience;
        const std::string txt = grouped ? d2d::tbl::format_uint_commas(static_cast<std::uint32_t>(value)) : std::to_string(value);
        const bool small_font = (fixed || value_def.id == d2d::d2s::kArmorClass) && (value > 999 || f16.measure(txt) >= value_def.right - value_def.left);
        text(small_font ? font8 : f16, value_def.left, value_def.right, value_def.y, txt, colour);
    }
    // The left and right skill's blocks (FUN_004eda20 -> FUN_004ed570): the
    // SkillDesc "str alt" name upper-cased (FUN_00452180) in font6; "Damage"
    // (0xfdd) and its value, font16 unless 11/7 of its font6 width overflows
    // the box, then font6 a pixel up (FUN_004e96e0); "%s\nAttack Rating"
    // (0xfdf; 0xfe1 "%s\nRating" for Attack) at y-4 / y+4 and the value in
    // font16, font8 from 1000 (FUN_004e9940). The numbers come from the
    // server (rules::attack_line).
    // FUN_004eda20's y-1 (records 0 and 6, 0x72d844 / 0x72d88c) is for
    // languages 6..9 (FUN_00525150, language_raises_text).
    // Two values (FUN_004e9870, from FUN_004e99f0 and the handlers like
    // it): each "%d" when its ends are equal, else as above with no min + 1;
    // font6, the first at y-6 (y-7 for languages 6..9, 0x72d8d4), the second
    // at y+2 (0x72d8d0), each in its own colour.
    const bool raised = d2d::game::language_raises_text(scene.language);
    const int first_of_two = raised ? -7 : -6;
    // The hover tooltips (FUN_004a7340..): draw_char_tooltips, after the panel.
    for (std::size_t block = 0; block < 2; ++block) {
        const auto& line = panel.attack[block];
        const auto* skill = scene.skills.get(line.skill);
        if (!skill) continue;
        const auto* rec = &kAttackBlock[block * 6];
        std::string skill_name;
        if (auto found = lookup_string(scene, skill->str_alt)) skill_name = u16_to_utf8(*found);   // 0x4e6e30
        else if (auto fallback = lookup_string(scene, std::uint16_t(0x1506))) skill_name = u16_to_utf8(*fallback);
        for (auto& letter : skill_name) letter = char(std::toupper(static_cast<unsigned char>(letter)));
        text(font6, rec[0].left, rec[0].right, rec[0].y - (raised ? 1 : 0), skill_name);
        if (line.damage) {
            if (auto found = lookup_string(scene, std::uint16_t(0xfdd))) text(font6, rec[1].left, rec[1].right, rec[1].y, u16_to_utf8(*found));
            // FUN_004e96e0: "%d-%d", and past 9999 "%s%d-%dK" (max only) or
            // "%s%dK-%dK" (min too). The figure before K is (value + 500) /
            // 1000; the %s is 0x6cc837, an empty string.
            const auto range_of = [](int low, int high) {
                if (low > 9999) return std::to_string((low + 500) / 1000) + "K-" + std::to_string((high + 500) / 1000) + "K";
                if (high > 9999) return std::to_string(low) + "-" + std::to_string((high + 500) / 1000) + "K";
                return std::to_string(low) + "-" + std::to_string(high);
            };
            if (line.two) {
                text(font6, rec[2].left, rec[2].right, rec[2].y + first_of_two, line.min == line.max ? std::to_string(line.min) : range_of(line.min, line.max), line.damage_colour);
                text(font6, rec[2].left, rec[2].right, rec[2].y + 2, line.min2 == line.max2 ? std::to_string(line.min2) : range_of(line.min2, line.max2), line.colour2);
            } else {
                const auto range = range_of(line.min, std::max(line.max, line.min + 1));
                const bool wide = font6.measure(range) * 11 / 7 > rec[2].right - rec[2].left;
                text(wide ? font6 : f16, rec[2].left, rec[2].right, rec[2].y - (wide ? 1 : 0), range, line.damage_colour);
            }
        }
        if (line.attack_rating != 0 || line.attack_rating2 != 0) {
            if (auto found = lookup_string(scene, std::uint16_t(line.skill == 0 ? 0xfe1 : 0xfdf))) {
                auto label = u16_to_utf8(*found);
                if (const auto placeholder = label.find("%s"); placeholder != label.npos) label.replace(placeholder, 2, skill_name);
                const auto newline = label.find('\n');
                text(font6, rec[3].left, rec[3].right, rec[3].y - 4, label.substr(0, newline));
                if (newline != label.npos) text(font6, rec[3].left, rec[3].right, rec[3].y + 4, label.substr(newline + 1));
            }
            // FUN_004ed570: a second rating (dual wield) draws both, "%d" each, as FUN_004e9870 does.
            if (line.attack_rating2 != 0) {
                text(font6, rec[5].left, rec[5].right, rec[5].y + first_of_two, std::to_string(line.attack_rating), line.ar_colour);
                text(font6, rec[5].left, rec[5].right, rec[5].y + 2, std::to_string(line.attack_rating2), line.ar_colour2);
            } else {
                text(line.attack_rating < 1000 ? f16 : font8, rec[5].left, rec[5].right, rec[5].y, std::to_string(line.attack_rating), line.ar_colour);
            }
        }
    }
    std::string cls = class_idx >= 0 && class_idx < 7 ? kClassKey[class_idx] : "";
    if (auto found = lookup_string(scene, cls)) cls = u16_to_utf8(*found);
    const auto name_size = d2d::tbl::name_font(name);
    const auto& fname = name_size == d2d::tbl::NameFont::font16 ? f16 : name_size == d2d::tbl::NameFont::font8 ? font8 : font6;
    text(fname, 13, 13 + 0xa1 - 0xd - 1, 25, std::string(name));
    text(f16, 0xc1, 0x137 - 1, 25, cls);
    // Unspent stat points (FUN_004a7d00): the skillpoints box at (3, 364)
    // with "Stat Points" / "Remaining" (0xfeb, 0xfec) in font6 centred in
    // 11..88 at baselines 355 / 363 and the count in font16 in 92..127 at
    // 360; each stat's button, levelsocket at (x+5, y+5) under level
    // (frame 1 while pressed) at (x+8, y+1). DC6s anchor bottom-left.
    if (const auto pts = stats.get(d2d::d2s::kStatPts); pts > 0) {
        auto dc6 = [&](const d2d::dc6::Sprite& spr, int frame, int x, int y) {
            if (frame < 0 || spr.frames_per_direction() <= std::uint32_t(frame)) return;
            const auto& frame_ref = spr.frame(0, std::uint32_t(frame));
            blit_sprite(framebuffer, frame_ref, pal, panel_x + x, panel_y + y - int(frame_ref.height) + 1);
        };
        dc6(scene.points_box, 0, 3, 364);
        static constexpr std::pair<int, int> kPointLabels[] = { { 0xfeb, 355 }, { 0xfec, 363 } };    // string id, y
        for (auto [id, label_y] : kPointLabels)
            if (auto found = lookup_string(scene, std::uint16_t(id))) text(font6, 11, 0x59 - 1, label_y, u16_to_utf8(*found));
        text(f16, 0x5c, 0x80 - 1, 360, std::to_string(pts));
        for (int i = 0; i < 4; ++i) {
            const auto& button = kStatButtons[i];
            dc6(scene.level_socket, 0, button.x + 5, button.y + 5);
            dc6(scene.level_button, i == pressed_button ? 1 : 0, button.x + 8, button.y + 1);
        }
    }
}

void draw_hud(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::d2s::Stats& stats, const Hud& hud, int mouse_x, int mouse_y) {
    using namespace d2d::d2s;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int width = ui_width(), height = ui_height();
    auto at_bottom = [&](const d2d::dc6::Sprite& spr, int frame, int x, int bottom) {
        if (frame >= int(spr.frames_per_direction())) return;
        const auto& frame_ref = spr.frame(0, std::uint32_t(frame));
        blit_sprite(framebuffer, frame_ref, pal, x, bottom - int(frame_ref.height));
    };
    // The bar (rules::control_panel_cels): 800ctrlpnl7 at 800x600, Panel\CtrlPnl7 at 640x480.
    const auto cels = d2d::rules::control_panel_cels(g_ui_screen);
    const auto& bar_art = large_screen() ? scene.ctrl_panel : scene.ctrl_panel_small;
    if (int(bar_art.frames_per_direction()) >= cels.count)
        for (int i = 0; i < cels.count; ++i) at_bottom(bar_art, i, cels.x[std::size_t(i)], height);
    // What the globes, the stamina bar and their texts show (FUN_00496dd0:
    // rules::glide), a slot a stat as game.exe's globals at 0x7bef30.
    static std::array<d2d::rules::Glide, 3> glides;
    const auto glided = [&](std::size_t slot, int stat, int max_stat) {
        return std::int64_t(d2d::rules::glide(glides[slot], slot == 0, int(stats.values[std::size_t(stat)]), int(stats.values[std::size_t(max_stat)]), hud.frame));
    };
    const std::int64_t life_shown = glided(0, kLife, kMaxLife), mana_shown = glided(1, kMana, kMaxMana), stamina_shown = glided(2, kStamina, kMaxStamina);
    // Globe fill: only the bottom `rows` rows of the 80x80 cel. A potion's
    // preview goes first (FUN_00496f80 / FUN_00497110): its state's regen
    // x 80 / 100 rows, at most 80, in frame 0 / 1 (not poison's 2) at 25 %
    // over what's there (draw mode 0), the rows above the fill's.
    // 0x4f64e0: the renderer's slot of it.
    auto blit_rows = [&](int frame, int x, int from_row, int to_row, bool quarter) {   // 0x5121a0
        if (frame >= int(scene.globes.frames_per_direction())) return;
        const auto& frame_ref = scene.globes.frame(0, std::uint32_t(frame));
        const int cel_height = int(frame_ref.height), top = height - 13 - cel_height;
        for (int y = std::max(cel_height - to_row, 0); y < cel_height - from_row; ++y)
            for (int left = 0; left < int(frame_ref.width); ++left) {
                const auto idx = frame_ref.pixels[std::size_t(y) * frame_ref.width + std::size_t(left)];
                const int pixel_x = x + left, pixel_y = top + y;
                if (!idx || pixel_x < 0 || pixel_y < 0 || pixel_x >= width || pixel_y >= height) continue;
                const auto colour = pal[idx];
                auto* pixel = framebuffer.data() + (std::size_t(pixel_y) * std::size_t(ui_width()) + std::size_t(pixel_x)) * 4;
                if (quarter) {
                    pixel[0] = std::uint8_t((colour.r + pixel[0] * 3) / 4); pixel[1] = std::uint8_t((colour.g + pixel[1] * 3) / 4); pixel[2] = std::uint8_t((colour.b + pixel[2] * 3) / 4);
                } else {
                    pixel[0] = colour.r; pixel[1] = colour.g; pixel[2] = colour.b;
                }
            }
    };
    auto fill = [&](int frame, int preview_frame, int x, std::int64_t cur, std::int64_t max, int preview) {
        if (max <= 0) return;
        int rows = int(std::clamp<std::int64_t>(cur * 80 / max, 0, 80));
        if (frame != 1 && rows == 1) rows = 2;               // life: 2 rows at least while alive
        if (const int preview_rows = d2d::rules::globe_preview_rows(preview); rows < preview_rows) blit_rows(preview_frame, x, rows, preview_rows, true);
        blit_rows(frame, x, 0, rows, false);
    };
    fill(hud.poisoned ? 2 : 0, 0, 29, life_shown, stats.values[kMaxLife], hud.life_preview);
    fill(1, 1, width - 0x6f, mana_shown, stats.values[kMaxMana], hud.mana_preview);
    at_bottom(scene.globe_glass, 0, 28, height - 5);
    at_bottom(scene.globe_glass, 1, width - 0x6e, height - 9);
    auto str = [&](int id) {
        const auto found = lookup_string(scene, std::uint16_t(id));
        return found ? u16_to_utf8(*found) : std::string{};
    };
    auto put = [&](int x, int y, std::uint8_t red, std::uint8_t green, std::uint8_t blue) {
        if (x < 0 || y < 0 || x >= width || y >= height) return;
        auto* pixel = framebuffer.data() + (std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4;
        pixel[0] = red; pixel[1] = green; pixel[2] = blue;
    };
    constexpr int kWhite = game::kTextWhite, kBlue = game::kTextBlue;   // text colours 0 and 3
    std::vector<HudHover> hovers;   // drawn over the bars, or later in the frame (Hud::hovers)
    auto over = [&](int left, int top, int right, int bottom) { return mouse_x >= left && mouse_x <= right && mouse_y >= top && mouse_y <= bottom; };
    // Experience: the level's share of 119 px.
    const auto lvl = stats.get(kLevel), exp_now = stats.values[kExp];
    if (lvl >= 1 && std::size_t(lvl) < scene.exp_next.size()) {
        const auto next = scene.exp_next[std::size_t(lvl)], prev = scene.exp_next[std::size_t(lvl - 1)];
        if (over(width / 2 - 0x92, height - 0x2b, width / 2 - 0x17, height - 0x22)) {
            auto format = str(0x1043);
            for (auto at = format.find("%u"); at != std::string::npos; at = format.find("%u")) format[at + 1] = 'd';
            hovers.push_back({ width / 2 - 0x92, height - 0x33, { game::d2_format(format, { exp_now, next }), kWhite } });
        }
        if (next > prev) {
            std::int64_t num = exp_now > prev ? exp_now - prev : 0, den = next - prev;
            if (num > 0x226b901) { num >>= 7; den >>= 7; }
            int share = den > 0 ? int(num * 0x77 / den) : 0;
            if (share > 0x77) share = 0;
            const auto colour = pal[0xff];
            if (lvl < 99 && share > 0)
                for (int x = width / 2 - 0x90; x <= width / 2 - 0x90 + share; ++x) {
                    put(x, height - 0x26, colour.r, colour.g, colour.b);
                    put(x, height - 0x25, colour.r, colour.g, colour.b);
                }
        }
    }
    // Run / walk.
    const bool on_run = over_run_button(mouse_x, mouse_y);
    at_bottom(scene.run_button, (hud.running ? 2 : 0) + (hud.run_down && on_run ? 1 : 0), width / 2 - 0x91, height - 10);
    if (on_run) {
        auto text = str(0x1053);
        for (const auto& key : hud.run_keys) {
            if (key.empty()) continue;
            auto special = str(0x1052);
            if (const auto placeholder = special.find("%s"); placeholder != std::string::npos) special.replace(placeholder, 2, key);
            text += special;
        }
        hovers.push_back({ width / 2 - 0x91, height - 0x17, { std::move(text), kWhite } });
    }
    // Stamina (FUN_004975b0): 102 px when full, in the palette entry nearest
    // its colour (FUN_004fb180), at three quarters (draw mode 2); over its
    // most or with a stambarblue state (flag 0x18) all of it, blue. The most
    // is the unit's whole max stamina, stat 0xb (FUN_00625db0).
    auto nearest = [&](int red, int green, int blue) {
        int best = 1 << 30;
        std::uint8_t found = 0;
        const auto source = pal.entries();
        for (std::size_t index = 0; index < 256 && index < source.size(); ++index) {
            const auto& colour = source[index];
            const int distance = (colour.r - red) * (colour.r - red) + (colour.g - green) * (colour.g - green) + (colour.b - blue) * (colour.b - blue);
            if (distance < best) { best = distance; found = std::uint8_t(index); }
        }
        const auto colour = pal[found];
        return std::array<std::uint8_t, 3>{ colour.r, colour.g, colour.b };
    };
    std::int64_t stamina = stamina_shown, stamina_max = stats.values[kMaxStamina];
    auto rgb = nearest(0xf4, 0xc0, 0x4c);
    if (stamina_max + 5 < stamina || hud.stamina_blue) { stamina_max = stamina; rgb = nearest(0, 0, 0xff); }
    const int bar = stamina_max < 1 ? 0 : int(stamina * 0x66 / stamina_max);
    if (stamina_max < 1 || bar < 0x19) rgb = nearest(0xff, 0, 0);
    for (int y = height - 0x1b; y < height - 0x1b + 0x12; ++y)
        for (int x = width / 2 - 0x7f; x < width / 2 - 0x7f + bar; ++x) {
            if (x < 0 || y < 0 || x >= width || y >= height) continue;
            auto* pixel = framebuffer.data() + (std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4;
            for (std::size_t channel = 0; channel < 3; ++channel) pixel[channel] = std::uint8_t((rgb[channel] * 3 + pixel[channel]) / 4);
        }
    if (over(width / 2 - 0x7f, height - 0x1b, width / 2 - 0x19, height - 9)) {
        auto shown = stamina_shown >> 8;
        const auto top = stats.values[kMaxStamina] >> 8;
        const bool more = shown > top;
        if (more) shown = top;
        // Blue past the most, or with shrine_stamina (state 0x88) on.
        hovers.push_back({ width / 2 - 0x4c, height - 0x34, { game::d2_format(str(0x1044), { shown, top }), more || hud.stamina_shrine ? kBlue : kWhite } });
    }
    if (hud.hovers) hud.hovers->insert(hud.hovers->end(), hovers.begin(), hovers.end());
    else draw_hud_hovers(framebuffer, scene, hovers);
    // The globes' text (FUN_00498120): plain, centred, in font16 (scene.font).
    // game.exe sets no font for it: its frame's current one is font16, which
    // its belt key labels set earlier in its draw order (FUN_00456ee0 ->
    // FUN_00499040, SetFont(1) at 0x499053). d2d's own draw order differs.
    // An open FUN_004a2a80 panel's layout (FUN_004a5060) sets font 13 but
    // puts back the one SetFont returned (0x4a5075 saves it, 0x4a511e
    // restores it), so it leaves font16 in place.
    // FUN_00456ee0 calls FUN_00498120 after the New Stats / New Skills buttons (FUN_004a6a70 / 6b30,
    // FUN_004a6da0 / 6e60), so with hud.globe_texts the text waits for the frame to draw it over them.
    std::vector<GlobeText> globes;
    auto globe_text = [&](int centre, std::string text) { globes.push_back({ centre, std::move(text) }); };
    if (hud.life_text || over(0x1e, height - 0x4b, 0x6e, height - 0xf)) {
        auto life = life_shown >> 8;
        if (life_shown > 0 && life < 1) life = 1;
        globe_text(0x41, game::d2_format(str(0x1045), { life, stats.values[kMaxLife] >> 8 }));
    }
    if (hud.mana_text || over(width - 0x6f, height - 0x4b, width - 0x1f, height - 0xf))
        globe_text(width - 0x50, game::d2_format(str(0x1046), { mana_shown >> 8, stats.values[kMaxMana] >> 8 }));
    if (hud.globe_texts) hud.globe_texts->insert(hud.globe_texts->end(), std::make_move_iterator(globes.begin()), std::make_move_iterator(globes.end()));
    else draw_globe_texts(framebuffer, scene, globes);
}

void draw_globe_texts(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<GlobeText>& texts) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    for (const auto& globe : texts) {
        const int text_y = ui_height() - 0x5f - int(scene.font.sheet().frame(0, 0).height) + 1;
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, globe.centre - scene.font.measure(globe.text) / 2, text_y, globe.text);
    }
}

void draw_hud_hovers(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<HudHover>& hovers) {
    for (const auto& hover : hovers) draw_hover_text(framebuffer, scene, { hover.line }, hover.centre, hover.centre, hover.bottom, hover.bottom);
}

// UI 6 / 7 latch on when points are unspent and their panel is shut, off
// when none are left; drawn only while not hidden (FUN_004a6a00 /
// FUN_004a6d50), so on screen that's points and panel shut. The panel
// state (FUN_0045ae90): 1 right open, 2 left, 3 both.
// Their UI 0x16 (party) with UI 1 / 4 cases are both sides open, which
// left_open && right_open already hides (the party is a left panel).
LevelButtons level_buttons(const d2d::d2s::Stats& stats, bool left_open, bool right_open, bool char_open, bool tree_open, bool store_open, bool panel_shown) {
    const int width = ui_width();
    LevelButtons out;
    if (large_screen() && panel_shown)
        return { .stats_x = width / 2 - 0xc2, .skills_x = width / 2 + 0xa3, .on_panel = true, .stats_lit = stats.get(d2d::d2s::kStatPts) != 0, .skills_lit = stats.get(d2d::d2s::kSkillPts) > 0 };
    if ((left_open && right_open) || store_open) return out;
    if (stats.get(d2d::d2s::kStatPts) != 0 && !char_open) out.stats_x = left_open ? width / 2 + 0x28 : 0x28;
    if (stats.get(d2d::d2s::kSkillPts) > 0 && !tree_open) out.skills_x = (right_open ? width - width / 2 : width) - 0x49;
    return out;
}

void draw_level_buttons(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const LevelButtons& buttons, int mouse_x, int mouse_y) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int height = ui_height();
    auto at_bottom = [&](const d2d::dc6::Sprite& spr, int frame, int x, int bottom) {
        if (frame >= int(spr.frames_per_direction())) return;
        const auto& frame_ref = spr.frame(0, std::uint32_t(frame));
        blit_sprite(framebuffer, frame_ref, pal, x, bottom - int(frame_ref.height));
    };
    if (buttons.on_panel) {                                      // frame 2 the empty socket's; its name on the hover box while the mouse is on it
        for (const auto& [x, lit, down, over, label_id] : { std::tuple{ buttons.stats_x, buttons.stats_lit, buttons.stats_down, over_stats_button(buttons, mouse_x, mouse_y), 0xf92 },
                                                            std::tuple{ buttons.skills_x, buttons.skills_lit, buttons.skills_down, over_skills_button(buttons, mouse_x, mouse_y), 0xf93 } }) {
            at_bottom(scene.level_button, !lit ? 2 : down && over ? 1 : 0, x, height - 8);
            if (over) draw_hover_text(framebuffer, scene, { { string_id(scene, std::uint16_t(label_id)), kTextWhite } }, x + 0xf, x + 0xf, height - 0x32, height - 0x32);
        }
        return;
    }
    // The label in font16 (scene.font): FUN_004a6b30 sets no font, and in
    // game.exe's draw order (FUN_00456ee0) the current one is the belt key
    // labels' (FUN_00499040, SetFont(1) at 0x499053).
    auto button = [&](int x, int label_id, bool pressed) {
        if (x < 0 || scene.level_socket.frames_per_direction() == 0) return;
        if (const auto found = lookup_string(scene, std::uint16_t(label_id))) {
            const auto label = u16_to_utf8(*found);
            const int socket_w = int(scene.level_socket.frame(0, 0).width);
            const int text_y = height - 0x8e - int(scene.font.sheet().frame(0, 0).height) + 1;
            scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x + 1 + socket_w / 2 - scene.font.measure(label) / 2, text_y, label);
        }
        at_bottom(scene.level_socket, 0, x, height - 0x69);
        at_bottom(scene.level_button, pressed ? 1 : 0, x + 3, height - 0x6d);
    };
    button(buttons.stats_x, 0xf92, buttons.stats_down && over_stats_button(buttons.stats_x, mouse_x, mouse_y));
    button(buttons.skills_x, 0xf93, buttons.skills_down && over_skills_button(buttons.skills_x, mouse_x, mouse_y));
}

void draw_help_button(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::string& caption, bool down) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const auto place = d2d::rules::help_button(ui_width(), ui_height());
    scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, place.caption_middle - scene.font.measure(caption) / 2, glyph_top(scene.font, place.caption_baseline), caption);
    if (scene.level_socket.frames_per_direction() > 0) blit_at_anchor(framebuffer, scene.level_socket.frame(0, 0), pal, place.frame_left, place.frame_bottom);
    if (scene.level_button.frames_per_direction() > 1) blit_at_anchor(framebuffer, scene.level_button.frame(0, down ? 1 : 0), pal, place.face_left, place.face_bottom);
}

// FUN_00497cf0: FUN_004f6480(cel, x, bottom, -1, 1, 0), in the act's palette:
// draw mode 1, half over what's there (the PL2 50 % table).
void draw_durability_icons(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::rules::DurabilityIcon>& icons) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    for (const auto& icon : icons)
        if (icon.frame >= 0 && icon.frame < int(scene.duro_icon.frames_per_direction()))
            blit_half_at_anchor(framebuffer, scene.duro_icon.frame(0, std::uint32_t(icon.frame)), pal, icon.x, icon.bottom);
}

// FUN_00497c50: FUN_004f6480(cel, x, bottom, -1, 5, 0), drawn as it is.
void draw_ammo_icons(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::rules::AmmoIcon>& icons) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    for (const auto& icon : icons)
        if (icon.frame >= 0 && icon.frame < int(scene.ammo_icon.frames_per_direction()))
            blit_at_anchor(framebuffer, scene.ammo_icon.frame(0, std::uint32_t(icon.frame)), pal, icon.x, icon.bottom);
}

std::array<int, 4> grid_rect(const Scene& scene, const Scene::InvLayout& layout, const d2d::d2s::Item& item) {
    const auto info = scene.rules.item_info.find(item.code);
    return { layout.grid_x + item.column * layout.box_w, layout.grid_y + item.row * layout.box_h,
             (info != scene.rules.item_info.end() ? info->second.width : 1) * layout.box_w,
             (info != scene.rules.item_info.end() ? info->second.height : 1) * layout.box_h };
}

// The Cube panel's bottom as game.exe anchors it: its art's top-left
// quarter ends 0xe0 above it (FUN_0048edf0).
static int cube_bottom(const Scene& scene) {
    return panel_dy() + (scene.cube_panel.frames_per_direction() ? int(scene.cube_panel.frame(0, 0).height) : 0) + 0xe0;
}

bool transmute_at(const Scene& scene, int mouse_x, int mouse_y) {
    const int bottom = cube_bottom(scene);
    return mouse_x > panel_dx() + 0x90 && mouse_x < panel_dx() + 0xb8 && mouse_y > bottom - 0xdf && mouse_y < bottom - 0xb7;
}

void draw_storage(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::d2s::Item>& items,
                  const d2d::dc6::Sprite& art, const Scene::InvLayout& layout, int panel,
                  int mouse_x, int mouse_y, const d2d::rules::Wearer* wearer, bool transmute_down, KeptHover* tip,
                  const d2d::game::HoverPlace& place, const Hud* grid) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    if (panel == d2d::d2s::item_panel::kStash) {
        for (std::uint32_t quarter = 0; quarter < 4 && quarter < art.frames_per_direction(); ++quarter) {
            const auto& frame = art.frame(0, quarter);
            const StorageClose spot = stash_art_spot(int(quarter), panel_dx(), panel_foot());
            blit_sprite(framebuffer, frame, pal, spot.left, spot.bottom - int(frame.height));
        }
    } else if (art.frames_per_direction() >= 4) {
        const auto& frame = art.frame(0, 0);
        blit_sprite(framebuffer, frame, pal, panel_dx(), panel_dy());
        blit_sprite(framebuffer, art.frame(0, 1), pal, panel_dx() + int(frame.width), panel_dy());
        blit_sprite(framebuffer, art.frame(0, 2), pal, panel_dx(), panel_dy() + int(frame.height));
        blit_sprite(framebuffer, art.frame(0, 3), pal, panel_dx() + int(frame.width), panel_dy() + int(frame.height));
    }
    const d2d::d2s::Item* hover = nullptr;
    std::array<int, 4> hover_box{};
    for (const auto& item : items) {
        if (item.location != d2d::d2s::item_location::kStored || item.panel != panel) continue;
        const auto [box_x, box_y, width, height] = grid_rect(scene, layout, item);
        // The cells' colours, as the inventory's: in the stash's and the Cube's states FUN_0048edf0
        // runs the grid tint FUN_00483ff0 on grid 4 (0x48f2ef..0x48f2fc) and grid 3, as on the
        // inventory's grid 0 after them. The Cube's waits out the Transmute flash's first frames (0x48f39d:
        // 0x7bcc10 clear or 0x7bcc14 past 0xd).
        if (grid && wearer && !(panel == d2d::d2s::item_panel::kCube && grid->transmute_flash_held)) {
            const bool under_cursor = mouse_x >= box_x && mouse_x < box_x + width && mouse_y >= box_y && mouse_y < box_y + height;
            const bool marked = grid->use_marks && d2d::rules::use_marked(*grid->use_marks, item.id);
            tint_cells(framebuffer, scene, item, *wearer, { box_x, box_y, width, height }, grid->header, under_cursor, marked, grid->uninterruptable);
        }
        if (const auto* spr = scene.item_sprite(item); spr && spr->frames_per_direction() > 0) {
            const auto& frame = spr->frame(0, 0);
            blit_sprite(framebuffer, frame, scene.item_pal(item, pal), box_x + (width - int(frame.width)) / 2, box_y + (height - int(frame.height)) / 2);
        }
        if (mouse_x >= box_x && mouse_x < box_x + width && mouse_y >= box_y && mouse_y < box_y + height) { hover = &item; hover_box = { box_x, box_y, width, height }; }
    }
    // The Transmute button (miniconvert, frame 0 up / 1 held) at x + 0x90,
    // its bottom 0xbc over the panel's.
    if (panel == d2d::d2s::item_panel::kCube && scene.transmute_button.frames_per_direction() > 1) {
        const auto& frame = scene.transmute_button.frame(0, transmute_down ? 1 : 0);
        blit_sprite(framebuffer, frame, pal, panel_dx() + 0x90, cube_bottom(scene) - 0xbc - int(frame.height) + 1);
    }
    if (hover) draw_sockets(framebuffer, scene, *hover, layout.box_w, layout.box_h, hover_box[0], hover_box[1], pal);
    if (hover) hover_text_or_keep(tip, framebuffer, scene, item_lines(scene, *hover, wearer ? wearer->lvl : 1, wearer, panel < 100 ? &items : nullptr, place), hover_box[0], hover_box[0] + hover_box[2], hover_box[1] + hover_box[3], hover_box[1]);
}

namespace {

// The trade's boxes in the panels' 640x480 space: {x0, y0, x1, y1}.
constexpr std::array<int, 4> kTradeAsk{ 170, 140, 470, 230 }, kTradeYes{ 190, 192, 310, 218 }, kTradeNo{ 330, 192, 450, 218 };
constexpr std::array<int, 4> kTradeAccept{ 221, 383, 255, 417 }, kTradeCancel{ 273, 383, 307, 417 }, kTheirAccept{ 273, 168, 307, 202 };
constexpr std::array<int, 4> kOurGold{ 156, 226, 306, 244 };

// A box on the screen: at the panels' offset.
std::array<int, 4> placed(const std::array<int, 4>& box) { return { panel_at_x(box[0]), panel_at_y(box[1]), panel_at_x(box[2]), panel_at_y(box[3]) }; }
bool inside(const std::array<int, 4>& box, int x, int y) {
    const auto spot = placed(box);
    return x >= spot[0] && x < spot[2] && y >= spot[1] && y < spot[3];
}

void shade(std::vector<std::uint8_t>& framebuffer, const std::array<int, 4>& panel_box, int keep) {   // keep / 4 of the colour
    const auto box = placed(panel_box);
    for (int y = std::max(box[1], 0); y < std::min(box[3], ui_height()); ++y)
        for (int x = std::max(box[0], 0); x < std::min(box[2], ui_width()); ++x)
            for (int channel = 0; channel < 3; ++channel) {
                auto& value = framebuffer[(std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4 + std::size_t(channel)];
                value = std::uint8_t(value * keep / 4);
            }
}

} // namespace

void draw_trade(std::vector<std::uint8_t>& framebuffer, const Scene& scene, int state, const std::string& with, const std::string& our_name,
                const std::vector<d2d::d2s::Item>& theirs, const std::vector<d2d::d2s::Item>& ours, std::uint32_t their_gold,
                std::uint32_t our_gold, const std::string* typing, int mouse_x, int mouse_y, const d2d::rules::Wearer* wearer,
                int difficulty) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    auto centred = [&](const std::array<int, 4>& panel_box, const std::string& text) {
        const auto box = placed(panel_box);
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, (box[0] + box[2]) / 2 - scene.font.measure(text) / 2,
                        (box[1] + box[3]) / 2 - scene.font.line_height() / 2, text);
    };
    if (state == 1 || state == 2) {
        shade(framebuffer, kTradeAsk, 1);
        centred({ kTradeAsk[0], kTradeAsk[1] + 6, kTradeAsk[2], kTradeAsk[1] + 40 }, state == 2 ? with + " wants to trade" : "Asking " + with + " to trade");
        if (state == 2) { shade(framebuffer, kTradeYes, 2); centred(kTradeYes, "Accept"); }
        shade(framebuffer, kTradeNo, 2);
        centred(kTradeNo, state == 2 ? "Decline" : "Cancel");
        return;
    }
    // The trade panel is open (0x7bcbf0 0xb): no "Right Click to Open" under the Horadric Cube.
    const d2d::game::HoverPlace trading{ difficulty, true, false, true };
    draw_storage(framebuffer, scene, theirs, scene.trade_panel, scene.layouts().trade_layout[0], 100, mouse_x, mouse_y, wearer, false, nullptr, trading);
    draw_storage(framebuffer, scene, ours, d2d::dc6::Sprite{}, scene.layouts().trade_layout[1], 101, mouse_x, mouse_y, wearer, false, nullptr, trading);
    // The buttons (the trade draw after the panel, 0x48fb20): buysellbtn
    // frame 0x10 (0x11 once accepted) for ours at x+0xdf and theirs at
    // x+0x113 bottom 0x116 up from the panel's foot; cancel 10 at x+0x113;
    // ours and cancel 0x40 up. Hovered: "Accept Trade" / "Cancel".
    if (std::uint32_t(0x11) < scene.store_buttons.frames_per_direction()) {
        auto button = [&](std::uint32_t frame_index, int x, int bottom) {
            const auto& frame = scene.store_buttons.frame(0, frame_index);
            blit_sprite(framebuffer, frame, pal, x, bottom - int(frame.height) + 1);
        };
        button(state == 7 ? 0x11 : 0x10, panel_dx() + 0xdf, panel_foot() - 0x40);
        button(state == 5 ? 0x11 : 0x10, panel_dx() + 0x113, panel_foot() - 0x116);
        button(10, panel_dx() + 0x113, panel_foot() - 0x40);
    }
    const bool on_accept = inside(kTradeAccept, mouse_x, mouse_y) || inside(kTheirAccept, mouse_x, mouse_y);
    if (on_accept || inside(kTradeCancel, mouse_x, mouse_y)) {
        const auto tip = string_id(scene, on_accept ? 0x1023 : 0x1022);
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, mouse_x - scene.font.measure(tip) / 2, mouse_y - 30, tip);
    }
    // The bars over each grid (FUN_0048edf0's trade branch, 0x48fc58..
    // 0x48fef1, Font16 white): theirs at bottom 0x1b, ours at 0xf2 (panel space;
    // y as these boxes centre them). Each name at x + 0x19, losing its last
    // letter while wider than 0x70; string 0x8a7 centred on x + 0xbb; the
    // gold ("%d", 0 too) ending at x + 0x124.
    auto fitted = [&](std::string name) {
        while (!name.empty() && scene.font.measure(name) > 0x70) name.pop_back();
        return name;
    };
    auto bar = [&](int top, const std::string& name, const std::string& gold) {
        const int text_y = top + 9 - scene.font.line_height() / 2;
        const auto label = string_id(scene, 0x8a7);
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_dx() + 0x19, text_y, fitted(name));
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_dx() + 0xbb - scene.font.measure(label) / 2, text_y, label);
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_dx() + 0x124 - scene.font.measure(gold), text_y, gold);
    };
    bar(panel_at_y(10), with, std::to_string(their_gold));
    bar(panel_at_y(kOurGold[1]), our_name, typing ? *typing + "_" : std::to_string(our_gold));
}

TradeClick trade_click(const Scene& scene, int state, int mouse_x, int mouse_y) {
    if (state == 1 || state == 2) {
        if (state == 2 && inside(kTradeYes, mouse_x, mouse_y)) return TradeClick::kAccept;
        return inside(kTradeNo, mouse_x, mouse_y) ? TradeClick::kDecline : TradeClick::kNone;
    }
    if (inside(kTradeAccept, mouse_x, mouse_y)) return TradeClick::kAccept;
    if (inside(kTradeCancel, mouse_x, mouse_y)) return TradeClick::kDecline;
    if (inside(kOurGold, mouse_x, mouse_y)) return TradeClick::kGold;
    const auto& ours = scene.layouts().trade_layout[1];
    if (mouse_x >= ours.grid_x && mouse_x < ours.grid_x + ours.cols * ours.box_w && mouse_y >= ours.grid_y && mouse_y < ours.grid_y + ours.rows * ours.box_h)
        return TradeClick::kOurGrid;
    return TradeClick::kNone;
}

std::vector<std::array<int, 4>> trade_boxes(const Scene& scene, int state) {
    if (state == 1) return { placed(kTradeNo) };
    if (state == 2) return { placed(kTradeYes), placed(kTradeNo) };
    std::vector<std::array<int, 4>> out = { placed(kTradeAccept), placed(kTradeCancel), placed(kOurGold) };
    const auto& ours = scene.layouts().trade_layout[1];
    for (int row = 0; row < ours.rows; ++row)
        for (int col = 0; col < ours.cols; ++col) {
            const int x = ours.grid_x + col * ours.box_w, y = ours.grid_y + row * ours.box_h;
            out.push_back({ x, y, x + ours.box_w, y + ours.box_h });
        }
    return out;
}

/**
 * Draw belt slots and their configured input hints. Controller direction bindings use arrow glyphs;
 * other bindings retain their labels.
 */
void draw_belt(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const std::vector<d2d::d2s::Item>& items,
               int mouse_x, int mouse_y, const d2d::rules::Wearer* wearer, bool popup, const std::array<std::string, 4>& keys, bool pad_bar,
               const std::function<std::string(const d2d::d2s::Item&)>* price) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const auto& belt = scene.layouts().belts[std::size_t(belt_index(scene, items))];
    const int rows = belt.boxes / 4;
    if (popup && !pad_bar && scene.popbelt.frames_per_direction() > 0) {
        const auto& frame = scene.popbelt.frame(0, 0);
        for (int i = 0; i + 1 < rows; ++i)
            blit_sprite(framebuffer, frame, pal, ui_width() / 2 + 21, ui_height() - 41 - 32 * i - int(frame.height) + 1);
    }
    const d2d::d2s::Item* hover = nullptr;
    std::array<int, 4> hover_box{};
    for (const auto& item : items) {
        if (item.location != d2d::d2s::item_location::kBelt || item.column < 0 || item.column >= belt.boxes || (!popup && item.column > 3)) continue;
        const auto& cell = belt.box[std::size_t(item.column)];
        if (cell[1] <= cell[0]) continue;
        const std::array<int, 4> box = { cell[0], cell[1], cell[2], cell[3] };
        if (const auto* spr = scene.item_sprite(item); spr && spr->frames_per_direction() > 0) {
            const auto& frame = spr->frame(0, 0);
            blit_sprite(framebuffer, frame, scene.item_pal(item, pal), box[0] + (box[1] - box[0] + 1 - int(frame.width)) / 2,
                        box[2] + (box[3] - box[2] + 1 - int(frame.height)) / 2);
        }
        if (const auto base = scene.rules.item_base.find(item.code); item.column < 4 && !keys[std::size_t(item.column)].empty() && base != scene.rules.item_base.end() && base->second.useable) {
            auto name = keys[std::size_t(item.column)];
            if (pad_bar && (name == "Up" || name == "Down" || name == "Left" || name == "Right")) {
                const int centre_x = box[0] + 8, centre_y = box[3] - 10;
                const int direction_x = name == "Right" ? 1 : name == "Left" ? -1 : 0;
                const int direction_y = name == "Down" ? 1 : name == "Up" ? -1 : 0;
                for (int along = -5; along <= 5; ++along)
                    for (int across = -4; across <= 4; ++across) {
                        if (std::abs(across) > (along >= 0 ? 5 - along : 1)) continue;
                        const int pixel_x = centre_x + direction_x * along - direction_y * across;
                        const int pixel_y = centre_y + direction_y * along + direction_x * across;
                        auto* pixel = &framebuffer[(std::size_t(pixel_y) * std::size_t(ui_width()) + std::size_t(pixel_x)) * 4];
                        pixel[0] = 255; pixel[1] = 230; pixel[2] = 150;
                    }
                name.clear();
            }
            while (!name.empty() && scene.font.measure(name) > 0x1c) name.pop_back();
            scene.font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, box[0] + 2, box[3] - 2 - int(scene.font.sheet().frame(0, 0).height) + 1, name, 199, 179, 119);
        }
        if (mouse_x >= box[0] && mouse_x <= box[1] && mouse_y >= box[2] && mouse_y <= box[3]) { hover = &item; hover_box = box; }
    }
    if (hover) {
        auto lines = item_lines(scene, *hover, wearer ? wearer->lvl : 1, wearer);
        if (price && *price) add_price_line(lines, (*price)(*hover));
        draw_hover_text(framebuffer, scene, lines, hover_box[0], hover_box[1] + 1, hover_box[3] + 1, hover_box[2]);
    }
}

// The level type is the LevelDefs row's +0x34 (FUN_00642750), as FUN_00457cf0 reads it.
int automap_cel(const Scene& scene, const Level& level, int orientation, int main, int sub, d2d::rules::Rng& seed) {
    const auto key = [](const Scene::AutomapRule& rule) { return std::pair(rule.level_type, rule.orientation); };
    for (const auto& rule : std::ranges::equal_range(scene.automap_rules, std::pair(level.type, orientation), {}, key)) {
        if (rule.main >= 0 && rule.main != main) continue;
        if (rule.sub0 >= 0 && (sub < rule.sub0 || sub > rule.sub1)) continue;
        return rule.cels[std::size_t(seed(int(rule.cels.size())))];   // FUN_0045c3e0 on the automap's seed
    }
    return -1;
}

// FUN_00457b00 on the cell's list: false when the tree drops it (same (x, y), no group or the group of the cell it meets).
bool Automap::add(const Cell& cell) {
    if (cell.list < 0 || cell.list > 3) return false;
    if (!trees[std::size_t(cell.list)].insert(cell.cel, cell.x, cell.y, d2d::rules::automap_cel_group(cell.cel))) return false;
    cells.push_back(cell);
    return true;
}

std::array<int, 4> automap_cel_counts(const Scene& scene) {
    // A file not there: unchecked (else every record of its cells cut).
    const auto count = [](const d2d::dc6::Sprite& cels) { return cels.frames_per_direction() > 0 ? int(cels.frames_per_direction()) : -1; };
    return { count(scene.automap_cels), count(scene.automap_miniatures[1]), count(scene.automap_miniatures[2]), count(scene.automap_miniatures[3]) };
}

void load_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, std::uint32_t map_seed, int layer,
                  const std::array<int, 4>& cel_counts) {
    if (dir.empty() || name.empty()) return;
    const auto file = d2d::d2s::automap_file(dir, name, map_seed);
    if (file.empty()) return;
    const auto loaded = d2d::d2s::read_automap(file, layer, game::object_seed(map_seed).low, cel_counts);
    if (loaded.cel_file != 0 && loaded.cel_file < 4) automap.cel_file = int(loaded.cel_file);
    for (std::size_t list = 0; list < loaded.lists.size(); ++list)
        for (const auto& cell : loaded.lists[list]) automap.add({ cell.cel, cell.x, cell.y, int(list), true });
}

void automap_town(Automap& automap, const GameData& game_data, int layer) {
    for (const int town_id : { d2d::rules::level_ids::kLutGholein, d2d::rules::level_ids::kPandemoniumFortress, d2d::rules::level_ids::kHarrogath }) {
        const auto built = game_data.levels.find(town_id);
        if (built == game_data.levels.end() || !built->second || built->second->layer != layer) continue;
        const auto& layout = game_data.layouts.layout_of(town_id);
        const auto placed = std::ranges::find(layout, town_id, &d2d::drlg::Placed::level);
        if (placed == layout.end()) continue;
        // FUN_00668100: the level's middle, x + w / 2, y + h / 2; its preset's file (Lut Gholein's by the Rocky Waste).
        const int preset_file = town_id == d2d::rules::level_ids::kLutGholein ? d2d::drlg::lut_gholein_file(game_data.layouts.act2_layout) : 0;
        automap.cel_file = d2d::rules::miniature_cel_file(town_id);
        const auto& town = *built->second;                       // where d2d draws it: its act tiles
        for (const auto& cell : d2d::rules::automap_miniature(town_id, preset_file, town.world_x + placed->width / 2, town.world_y + placed->height / 2))
            automap.add({ cell.cel, cell.x, cell.y, 3 });
    }
}

void save_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, std::uint32_t map_seed, int layer) {
    if (dir.empty() || name.empty()) return;
    d2d::d2s::AutomapLayer fresh;
    fresh.object_seed = game::object_seed(map_seed).low;
    fresh.cel_file = std::uint32_t(automap.cel_file);
    for (const auto& cell : automap.cells)
        if (!cell.saved) fresh.lists[std::size_t(cell.list)].push_back({ std::int16_t(cell.cel), std::int16_t(cell.x), std::int16_t(cell.y) });
    if (std::all_of(fresh.lists.begin(), fresh.lists.end(), [](const auto& list) { return list.empty(); })) return;
    const auto file = d2d::d2s::automap_file(dir, name, map_seed);
    if (file.empty() || !d2d::d2s::append_automap(file, layer, fresh)) return;
    for (auto& cell : automap.cells) cell.saved = true;
}

// FUN_00458dc0 over a room's units: an object the view draws (unit flag
// 0x10000000, FUN_004dc7b0) with an Objects.txt AutoMap cel adds it once
// (flag 0x20000000), at its world px / 10 + (1, -3) (FUN_00457e80): the
// bank (267) only in Acts 3 and 4, the sewer stairs (366) when ON, the
// waypoint 402 only in the Arcane Sanctuary. The view draws the units of
// the player's room and its near rooms whose box meets the view's, those
// in its unit grid (rules::room_in_view, rules::in_unit_grid). A monster
// (unit type 1) with a MonStats2 automapCel (+0x118) the same way, with no
// other condition: in 1.14d only barricadetower (1258).
void automap_icons(const GameData& game_data, const Level& level, Automap& automap, float player_x, float player_y,
                   const std::vector<UnitState>& states, std::span<const d2d::game::Monster> monsters, const d2d::game::Spawning* spawning) {
    const int screen_w = ui_width(), view_h = ui_height() - 40;   // the view (FUN_00476000)
    const float player_act_x = player_x + float(level.world_x), player_act_y = player_y + float(level.world_y);
    const int view_x = int(std::lround((player_act_x - player_act_y) * 80)) - screen_w / 2;   // FUN_0044c990
    const int view_y = int(std::lround((player_act_x + player_act_y) * 40)) - view_h / 2;
    auto rooms = game::missile_rooms(game_data, level, player_x, player_y, spawning);   // act subtiles: the player's room, then its near list
    if (rooms.empty()) return;
    rooms.erase(rooms.begin());
    std::erase_if(rooms, [&](const auto& room) {
        return !d2d::rules::room_in_view(view_x, view_y, screen_w, view_h, room[0] / 5, room[1] / 5, room[2] / 5, room[3] / 5);
    });
    const auto add_icon = [&](const Level& owner, int cel, float x, float y) {
        const float act_x = x + float(owner.world_x), act_y = y + float(owner.world_y);
        const int subtile_x = int(std::floor(act_x * 5)), subtile_y = int(std::floor(act_y * 5));
        if (std::ranges::none_of(rooms, [&](const auto& room) {
                return subtile_x >= room[0] && subtile_y >= room[1] && subtile_x < room[0] + room[2] && subtile_y < room[1] + room[3];
            })) return;
        const int pixel_x = int(std::lround((act_x - act_y) * 80)), pixel_y = int(std::lround((act_x + act_y) * 40));
        if (!d2d::rules::in_unit_grid(view_x, view_y, screen_w, view_h, pixel_x, pixel_y)) return;
        automap.add({ cel, pixel_x / 10 + 1, pixel_y / 10 - 3, 2 });
    };
    const auto add_icons = [&](const Level& owner, const std::vector<UnitState>& owner_states) {
        namespace ids = d2d::rules::object_ids;
        const int act = d2d::rules::level_ids::act_of(owner.id);
        for (std::size_t slot = 0; slot < owner.npcs.size(); ++slot) {
            const auto& npc = owner.npcs[slot];
            if (npc.root != "objects" || npc.automap <= 0) continue;
            const auto* state = slot < owner_states.size() ? &owner_states[slot] : nullptr;
            if (state && state->hidden) continue;
            const float x = state ? state->x : npc.x, y = state ? state->y : npc.y;
            const std::string_view mode = state && !state->mode.empty() ? state->mode : std::string_view(npc.mode);
            if (npc.object_id == ids::kBank && act != 2 && act != 3) continue;
            if (npc.object_id == ids::kSewerStairs && mode != "ON") continue;
            if (npc.object_id == ids::kSanctuaryWaypoint && owner.id != d2d::rules::level_ids::kArcaneSanctuary) continue;
            add_icon(owner, npc.automap, x, y);
        }
    };
    add_icons(level, states);
    for (const auto& monster : monsters)
        if (monster.npc.automap > 0 && !monster.gone) add_icon(level, monster.npc.automap, monster.unit.x, monster.unit.y);
    for (const auto& neighbour : level.nearby)   // a near room can be the next level's
        if (neighbour.level->layer == level.layer) add_icons(*neighbour.level, {});
}

// The automap (FUN_00459700 / FUN_00459440 / FUN_0045a860): its cels
// scrolled round the player, full screen or (mini) at half size in a
// third of the screen's corner, faded by the option, then the marks.
void draw_automap(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const Automap& automap, float player_x, float player_y) {
    const bool mini = automap.mini == 1;
    const auto& cels = mini && scene.automap_cels_small.frames_per_direction() > 0 ? scene.automap_cels_small : scene.automap_cels;
    if (!automap.open || cels.frames_per_direction() == 0) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int screen_w = ui_width(), screen_h = ui_height();
    const int divisor = mini ? 20 : 10;
    // A panel open on one side: the full map moves a quarter over, the mini
    // one goes to the other corner (FUN_00459700).
    const bool on_left = automap.panel_side == 1 ? true : automap.panel_side == 2 ? false : automap.left;
    const int shift = mini ? 0 : automap.panel_side == 1 ? -screen_w / 4 : automap.panel_side == 2 ? screen_w / 4 : 0;
    // The player's cell on their feet, full size (rules/automap_scroll.hpp).
    const auto [scroll_x, scroll_y] = d2d::rules::automap_scroll(int(std::lround((player_x - player_y) * 80)), int(std::lround((player_x + player_y) * 40)),
                                                                 screen_w, screen_h, mini, on_left, automap.portraits, automap.panel_side);
    // The cels' clip: the screen, or the mini map's box (FUN_00459440).
    const int clip_x0 = !mini ? 0 : on_left ? 0 : screen_w - 0x119;
    const int clip_y0 = !mini ? 0 : on_left ? (automap.portraits ? 0x60 : 0) - 0x15 : 0x39;
    const int clip_x1 = !mini ? screen_w - 1 : clip_x0 + 0x117, clip_y1 = !mini ? screen_h - 1 : clip_y0 + 0xe1;
    // Portraits off, the box pokes 0x15 above the screen; D2GFX clips its
    // draws to the screen, so only the pixel writes stop at row 0.
    const int draw_y0 = std::max(clip_y0, 0);
    // The fade (FUN_004576c0's mode; mini takes Centre as Everything):
    // draw modes 0 / 1 / 2 (a quarter, half, three quarters seen), 5 whole.
    const int fade = mini && automap.fade == 1 ? 2 : automap.fade;
    const auto mode_of = [&](int x, int y) {
        if (fade == 2) return 1;
        if (fade == 3) return automap.in_town ? (mini ? 1 : 2) : 5;
        if (fade != 1 || mini) return 5;
        const int centre_x = screen_w / 2 + shift, centre_y = (screen_h - 40) / 2;   // 0x7a5220 / 2, 0x7a521c / 2
        if (x < centre_x - 0x8c || x > centre_x + 0x8c || y < centre_y - 0x96 || y > centre_y + 0x82) return 5;
        const int across = std::abs(centre_x - x), down = std::abs(centre_y - 10 - y);
        const int distance = (down < across ? down + across * 2 : across + down * 2) / 2;
        return distance >= 0x96 ? 5 : distance < 50 ? 0 : distance < 100 ? 1 : 2;
    };
    // List 3, a town's miniature, takes the layer's cel file (FUN_00459700's
    // fourth pass); the centre fade is MaxiMap's alone (FUN_00459440:
    // *param_2 == 0x7a5168), the other fades every file's.
    const auto& miniature = automap.cel_file > 0 && automap.cel_file < 4
                                ? (mini && scene.automap_miniatures_small[std::size_t(automap.cel_file)].frames_per_direction() > 0
                                       ? scene.automap_miniatures_small[std::size_t(automap.cel_file)] : scene.automap_miniatures[std::size_t(automap.cel_file)])
                                : scene.automap_miniatures[0];
    for (int list = 0; list < 4; ++list)                            // a pass a list, as FUN_00459700
    for (const auto& cell : automap.cells) {
        const auto& list_cels = list == 3 ? miniature : cels;
        if (cell.list != list || cell.cel < 0 || std::uint32_t(cell.cel) >= list_cels.frames_per_direction()) continue;
        const auto& frame = list_cels.frame(0, std::uint32_t(cell.cel));
        const int x = cell.x * 10 / divisor - scroll_x, bottom = cell.y * 10 / divisor - scroll_y;
        const int top = bottom - int(frame.height) + 1;
        if (x > clip_x1 || x + int(frame.width) < clip_x0 || bottom < clip_y0 || top > clip_y1) continue;
        const int mode = list == 3 && fade == 1 ? 5 : mode_of(x, bottom);
        constexpr d2d::palette::Blend kShares[]{ d2d::palette::Blend::kAlpha25, d2d::palette::Blend::kAlpha50, d2d::palette::Blend::kAlpha75 };   // the cel's share over what's there (PL2 alpha tables, pl2.md)
        for (int row = 0; row < int(frame.height); ++row)
            for (int column = 0; column < int(frame.width); ++column) {
                const int pixel_x = x + column, pixel_y = top + row;
                const auto index = frame.pixels[std::size_t(row) * frame.width + std::size_t(column)];
                if (index == 0 || pixel_x < clip_x0 || pixel_x > clip_x1 || pixel_y < draw_y0 || pixel_y > clip_y1) continue;
                const auto colour = pal[index];
                auto* pixel = &framebuffer[(std::size_t(pixel_y) * std::size_t(ui_width()) + std::size_t(pixel_x)) * 4];
                const auto mixed = mode < 3 ? d2d::palette::blend(kShares[mode], { pixel[0], pixel[1], pixel[2], 0xFF }, colour) : colour;
                pixel[0] = mixed.r; pixel[1] = mixed.g; pixel[2] = mixed.b;
            }
    }
    // The marks (FUN_0045a860 -> FUN_0045a7f0): the 13-point shape at
    // 0x6d6638 doubled, at (unit px / div - scroll + 8, py / div - scroll
    // - 8), in the palette colour nearest FUN_004fb180(r, g, b) of each
    // mark's (ClientSession::automap_frame picks them as FUN_00459bc0 does). Names
    // in font6, centred, 10 above the mark (FUN_0045a760).
    const auto nearest = [&](int want_r, int want_g, int want_b) {
        const auto colour = pal[pal.nearest(want_r, want_g, want_b)];
        return std::array<std::uint8_t, 3>{ colour.r, colour.g, colour.b };
    };
    const auto mark = [&](float unit_x, float unit_y, const std::array<std::uint8_t, 3>& colour) {
        const int marker_x = int(std::lround((unit_x - unit_y) * 80 / float(divisor))) - scroll_x + 8;
        const int marker_y = int(std::lround((unit_x + unit_y) * 40 / float(divisor))) - scroll_y - 8;
        if (marker_x < clip_x0 - 8 || marker_x > clip_x1 || marker_y < clip_y0 || marker_y > clip_y1) return std::pair{ -1, -1 };
        auto plot = [&](int x, int y) {
            if (x < 0 || y < 0 || x >= screen_w || y >= screen_h) return;
            auto* pixel = &framebuffer[(std::size_t(y) * std::size_t(ui_width()) + std::size_t(x)) * 4];
            pixel[0] = colour[0]; pixel[1] = colour[1]; pixel[2] = colour[2];
        };
        for (int i = 0; i + 1 < 13; ++i) {                   // Bresenham, like a D2GFX line
            int left = marker_x + kMark[i][0] * 2, top = marker_y + kMark[i][1] * 2;
            const int right = marker_x + kMark[i + 1][0] * 2, bottom = marker_y + kMark[i + 1][1] * 2;
            const int dx = std::abs(right - left), dy = -std::abs(bottom - top), step_x = left < right ? 1 : -1, step_y = top < bottom ? 1 : -1;
            for (int err = dx + dy;;) {
                plot(left, top);
                if (left == right && top == bottom) break;
                const int doubled_error = 2 * err;
                if (doubled_error >= dy) { err += dy; left += step_x; }
                if (doubled_error <= dx) { err += dx; top += step_y; }
            }
        }
        return std::pair{ marker_x, marker_y };
    };
    const auto& name_font = scene.font_tiny.line_height() > 0 ? scene.font_tiny : scene.font;
    for (const auto& other : automap.marks) {
        const auto [mark_x, mark_y] = mark(other.x, other.y, nearest(other.rgb[0], other.rgb[1], other.rgb[2]));
        if (mark_x < 0 || other.name.empty()) continue;
        name_font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, mark_x - name_font.measure(other.name) / 2, mark_y - 10 - name_font.line_height() + 1,
                              other.name, other.name_rgb[0], other.name_rgb[1], other.name_rgb[2]);
    }
    mark(player_x, player_y, nearest(0, 0, 0xff));                  // you: blue
    // The top right's lines (FUN_0045ad60): font16 in gold, right-aligned
    // 16 in from the edge, baselines from 0x18 every 0x10.
    int baseline = 0x18;   // 0x459ff0
    for (const auto& line : automap.lines) {
        scene.font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, screen_w - scene.font.measure(line) - 0x10, baseline - scene.font.line_height() + 1,
                               line, 199, 179, 119);
        baseline += 0x10;
    }
}

bool waypoint_act_open(const d2d::d2s::Header& header, int act) {
    static constexpr int kQuest[5] = { -1, 7, 15, 23, 26 };
    return act == 0 || header.quest_flag(header.active_difficulty(), kQuest[act], 0);
}

int waypoint_row_at(const Scene& scene, const WaypointUI& waypoints, const d2d::d2s::Header& header, int mouse_x, int mouse_y) {
    const auto& rows = scene.waypoint_levels[std::size_t(waypoints.tab)];
    for (std::size_t i = 0; i < rows.size() && i < 9; ++i) {
        if (!header.waypoint(header.active_difficulty(), rows[i].waypoint)) continue;
        const int x = panel_dx() + 17, y = panel_dy() + kWpHitTop[i];
        if (mouse_x > x && mouse_x < x + 280 && mouse_y > y && mouse_y < y + 30) return int(i);
    }
    return -1;
}

int waypoint_tab_at(const d2d::d2s::Header& header, bool expansion, int mouse_x, int mouse_y) {
    const int x = mouse_x - panel_dx(), y = mouse_y - panel_dy();
    if (y > 30 || x < 0 || x > 320) return -1;
    const int tab = std::min(x / (expansion ? 64 : 80), expansion ? 4 : 3);
    return waypoint_act_open(header, tab) ? tab : -1;
}

void draw_waypoints(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const WaypointUI& waypoints,
                    const d2d::d2s::Header& header, bool expansion, int current_level, int mouse_x, int mouse_y) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    if (scene.wp_bg.frames_per_direction() >= 4) {
        const auto& frame = scene.wp_bg.frame(0, 0);
        blit_sprite(framebuffer, frame, pal, panel_dx(), panel_dy());
        blit_sprite(framebuffer, scene.wp_bg.frame(0, 1), pal, panel_dx() + int(frame.width), panel_dy());
        blit_sprite(framebuffer, scene.wp_bg.frame(0, 2), pal, panel_dx(), panel_dy() + int(frame.height));
        blit_sprite(framebuffer, scene.wp_bg.frame(0, 3), pal, panel_dx() + int(frame.width), panel_dy() + int(frame.height));
    }
    static constexpr int kTabX[2][5] = { { 3, 81, 159, 237, 0 }, { 3, 67, 129, 191, 253 } };
    const auto& tabs = scene.wp_tabs[expansion ? 1 : 0];
    for (int i = 0; i < (expansion ? 5 : 4); ++i) {
        if (i != waypoints.tab && !waypoint_act_open(header, i)) continue;
        const auto frame_index = std::uint32_t(i * 2 + (i == waypoints.tab ? 0 : 1));
        if (frame_index >= tabs.frames_per_direction()) continue;
        const auto& frame = tabs.frame(0, frame_index);
        blit_sprite(framebuffer, frame, pal, panel_dx() + kTabX[expansion ? 1 : 0][i], panel_dy() + 34 - int(frame.height) + 1);
    }
    const int cell = scene.font.sheet().frames_per_direction() > 0 ? int(scene.font.sheet().frame(0, 0).height) : 16;
    auto text = [&](int x, int baseline, const std::string& label, std::array<std::uint8_t, 3> colour) {
        scene.font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x, baseline - cell + 1, label, colour[0], colour[1], colour[2]);
    };
    const int diff = header.active_difficulty();
    const auto& rows = scene.waypoint_levels[std::size_t(waypoints.tab)];
    const int hover = waypoint_row_at(scene, waypoints, header, mouse_x, mouse_y);
    bool others = false;
    for (const auto& act_levels : scene.waypoint_levels)
        for (const auto& level_row : act_levels) others |= level_row.level != current_level && header.waypoint(diff, level_row.waypoint);
    for (std::size_t i = 0; i < rows.size() && i < 9; ++i) {
        const bool active = header.waypoint(diff, rows[i].waypoint), here = rows[i].level == current_level;
        const int frame_index = here ? 0 : active ? 3 + (hover == int(i)) : -1;
        if (frame_index >= 0 && std::uint32_t(frame_index) < scene.wp_icons.frames_per_direction()) {
            const auto& frame = scene.wp_icons.frame(0, std::uint32_t(frame_index));
            blit_sprite(framebuffer, frame, pal, panel_dx() + 17, panel_dy() + kWpIconBottom[i] - int(frame.height) + 1);
        }
        const auto name = lookup_string(scene, std::string_view(rows[i].name));
        text(panel_dx() + 80, panel_dy() + kWpTextBase[i], name ? u16_to_utf8(*name) : rows[i].name,
             !active ? kTxtGrey : here || hover == int(i) ? kTxtBlue : kTxtWhite);
    }
    const auto title = string_id(scene, others ? 0xf96 : 0xf97);
    text(panel_dx() + 160 - scene.font.measure(title) / 2, panel_at_y(48), title, kTxtWhite);
    if (std::uint32_t(11) < scene.store_buttons.frames_per_direction()) {
        const auto& frame = scene.store_buttons.frame(0, waypoints.cancel_down ? 11 : 10);
        blit_sprite(framebuffer, frame, pal, panel_dx() + 0x111, panel_at_y(417) - int(frame.height) + 1);
    }
    if (mouse_x - (panel_dx() + 0x111) >= 0 && mouse_x - (panel_dx() + 0x111) < 0x24 && mouse_y - 0x183 - panel_dy() >= 0 && mouse_y - 0x183 - panel_dy() < 0x22) {
        const auto cancel = string_id(scene, 0x1022);
        const int width = scene.font.measure(cancel);
        draw_hover_text(framebuffer, scene, { { cancel, kTextWhite } }, panel_dx() + 0x126 - width / 2, panel_dx() + 0x126 + width / 2, panel_at_y(0x183), panel_at_y(0x172));
    }
}

QuestText quest_log_read(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, int quest, const QuestState& quest_state, bool& fresh) {
    const auto text = quest_text(quest_bits, quest, quest_state);
    auto& last = quest_log.last_state[std::size_t(quest)];
    fresh = text.marks && text.state != last;
    if (text.state >= 0) last = text.state;
    return text;
}

// FUN_004a3220: the tab's quests in the table's order, read as the panel
// draws them, then the pick.
static void quest_log_select(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state, bool reset) {
    std::vector<d2d::rules::QuestLogPick> entries;
    for (const auto& entry : kQuestLog) {
        if (entry.act != quest_log.act) continue;
        bool fresh = false;
        const int shown = quest_log_read(quest_log, quest_bits, entry.quest, quest_state, fresh).shown;
        entries.push_back({ entry.slot, shown, fresh });
    }
    const auto act = std::size_t(quest_log.act);
    quest_log.slot = d2d::rules::quest_log_pick(entries, quest_log.pending[act], quest_log.remembered[act]);
    if (reset) quest_log.pending.fill(-1);
}

// The tab's done animations still to play count as seen (FUN_004a2760).
static void quest_log_mark_seen(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state) {
    for (const auto& entry : kQuestLog)
        if (entry.act == quest_log.act && !quest_log.seen[std::size_t(entry.quest)] && quest_text(quest_bits, entry.quest, quest_state).shown == 0)
            quest_log.watch(entry.quest);
}

void quest_log_open(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state, int player_act) {
    quest_log.open = true;
    quest_log.notified = false;
    quest_log.act = d2d::rules::quest_log_act(quest_bits, player_act);
    quest_log.frame.fill(0);
    quest_log.frame_ms.fill(0);
    quest_log.pressed = -1;
    quest_log.close_down = quest_log.last_down = quest_log.replayed = false;
    quest_log_select(quest_log, quest_bits, quest_state, false);
}

// FUN_004a2550 / FUN_004a2600 release the stock sprites; FUN_004a26b0
// resets the same close state before asking UI screen 15 to close.
void quest_log_close(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state) {
    if (!quest_log.open) return;
    quest_log_mark_seen(quest_log, quest_bits, quest_state);
    quest_log.open = false;
    quest_log.pressed = -1;
    quest_log.close_down = quest_log.last_down = quest_log.replayed = false;
}

void quest_log_tab(QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits, const QuestState& quest_state, int act, bool expansion) {
    if (act < 0 || act >= 5 || act == quest_log.act || (act == 4 && !expansion)) return;
    quest_log_mark_seen(quest_log, quest_bits, quest_state);
    quest_log.act = d2d::rules::quest_log_act(quest_bits, act);   // FUN_004a2220
    quest_log.frame.fill(0);
    quest_log.frame_ms.fill(0);
    quest_log_select(quest_log, quest_bits, quest_state, true);
    quest_log.pressed = -1;                   // FUN_004a2390
    quest_log.close_down = quest_log.last_down = false;
}

void quest_log_notify(QuestLog& quest_log, int quest) {
    const auto found = std::ranges::find(kQuestLog, quest, &QuestEntry::quest);
    if (found == kQuestLog.end()) return;
    quest_log.touch_notice.notify(quest);
    if (!quest_log.open) {
        quest_log.button = quest_log.notified = true;
        quest_log.pending[std::size_t(found->act)] = found->slot;     // FUN_004a2c30
    } else if (found->act == quest_log.act) {
        quest_log.slot = found->slot;
    }
}

bool draw_quest_log(std::vector<std::uint8_t>& framebuffer, const Scene& scene, QuestLog& quest_log, const d2d::rules::QuestBits& quest_bits,
                    const QuestState& quest_state, std::uint32_t now_ms, bool expansion, int mouse_x, int mouse_y) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const auto& font = scene.font_formal11.line_height() > 0 ? scene.font_formal11 : scene.font;   // font 8
    const int panel_x = panel_dx(), panel_y = panel_dy();
    bool sound = false;
    auto bottom = [&](const d2d::dc6::Sprite& sprite, std::uint32_t frame, int x, int y) {   // DC6s draw up from their bottom-left
        if (frame >= sprite.frames_per_direction()) return;
        const auto& frame_ref = sprite.frame(0, frame);
        blit_sprite(framebuffer, frame_ref, pal, panel_x + x, panel_y + y - int(frame_ref.height));
    };
    bottom(scene.quest_bg, 0, 0, 256); bottom(scene.quest_bg, 1, 256, 256);
    bottom(scene.quest_bg, 2, 0, 432); bottom(scene.quest_bg, 3, 256, 432);
    // The tabs: the open one's frame 2 x act, the others' + 1, an act not
    // yet reached none.
    const bool classic_tabs = !expansion && scene.quest_tabs_classic.frames_per_direction() > 0;
    const auto& tabs = classic_tabs ? scene.quest_tabs_classic : scene.quest_tabs;
    for (int act = 0; act < (expansion ? 5 : 4); ++act) {
        const int x = expansion ? kQuestTabX[std::size_t(act)] : kQuestTabXClassic[std::size_t(act)];
        if (act == quest_log.act) bottom(tabs, std::uint32_t(act * 2), x, expansion ? 33 : 32);
        else if (d2d::rules::quest_act_open(quest_bits, act, expansion)) bottom(tabs, std::uint32_t(act * 2 + 1), x, expansion ? 33 : 32);
    }
    // Each quest's icon by `shown`: 2 frame 26 (not started); 3 frame 0,
    // 25 while held; 1 frame 24, its questdone plate (by its icon) a row up
    // while held; 0 the done animation. Its socket under it, frame 1 and a
    // row up when picked.
    QuestText picked;
    const QuestEntry* sel = nullptr;
    for (const auto& entry : kQuestLog) {
        if (entry.act != quest_log.act) continue;
        const auto& slot = kQuestSlot[std::size_t(entry.slot)];
        bool fresh = false;
        const auto text = quest_log_read(quest_log, quest_bits, entry.quest, quest_state, fresh);
        const bool held = entry.slot == quest_log.pressed;
        const auto& icon = scene.quest_icons[std::size_t(entry.icon)];
        const auto quest_index = std::size_t(entry.quest);
        if (text.shown == 0 && !quest_log.seen[quest_index]) {   // the done animation
            if (!quest_log.frame_ms[quest_index]) quest_log.frame_ms[quest_index] = now_ms;
            if (now_ms - quest_log.frame_ms[quest_index] > 100) {
                quest_log.frame_ms[quest_index] = now_ms;
                if (++quest_log.frame[quest_index] == 1) sound = true;
            }
            if (quest_log.frame[quest_index] > 24) { quest_log.frame[quest_index] = 24; quest_log.watch(entry.quest); }
            bottom(icon, std::uint32_t(quest_log.frame[quest_index]), slot.x, slot.y);
        } else if (text.shown <= 1) {
            if (held) bottom(scene.quest_done, std::uint32_t(entry.icon), slot.x, slot.y - 1);
            else bottom(icon, 24, slot.x, slot.y);
        } else {
            bottom(icon, text.shown == 2 ? 26u : held ? 25u : 0u, slot.x, slot.y);
        }
        const bool selected = entry.slot == quest_log.slot;
        bottom(scene.quest_sockets, selected ? 1u : 0u, slot.x - 4, slot.y + 5 - (selected ? 1 : 0));
        if (selected && text.shown != 2) { sel = &entry; picked = text; }
    }
    if (std::uint32_t(11) < scene.store_buttons.frames_per_direction()) bottom(scene.store_buttons, quest_log.close_down ? 11u : 10u, 0x116, 422);
    bottom(scene.quest_last, quest_log.last_down ? 1u : 0u, 0xe2, 422);
    // The buttons' hover texts (FUN_00502280, centred, bottom 0x5f above the panel's).
    if (const int button = quest_button_at(mouse_x, mouse_y); button) {
        const int centre = panel_x + (button == 1 ? 0x128 : 0xf1), hover_bottom = panel_y + 480 - 0x5f;
        draw_hover_text(framebuffer, scene, { { string_id(scene, button == 1 ? 0x1030 : 0xe88), kTextWhite } }, centre, centre, hover_bottom, hover_bottom);
    }
    if (!sel) return sound;
    quest_log.touch_notice.review(sel->quest);
    // The name centred at 160, the lines from x 16, wrapped to 270 (FUN_00502970).
    auto line = [&](const std::string& text, int x, int y) { font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_x + x, panel_y + y - font.line_height(), text); };
    const auto name = string_id(scene, std::uint16_t(sel->name));
    line(name, 0xa0 - font.measure(name) / 2, 248);
    if (picked.string && !quest_log.replayed) {
        std::string text = string_id(scene, std::uint16_t(picked.string)), row;
        if (const auto format_at = text.find("%d"); picked.count >= 0 && format_at != std::string::npos) text.replace(format_at, 2, std::to_string(picked.count));   // a format line (FUN_005269d0)
        else if (picked.count >= 0) text += std::to_string(picked.count);
        int y = 270;
        std::size_t start = 0;
        while (start < text.size()) {
            const auto end = std::min(text.find(' ', start), text.size());
            const std::string word = text.substr(start, end - start);
            if (!row.empty() && font.measure(row + " " + word) > 270) { line(row, 16, y); y += 20; row.clear(); }
            row += (row.empty() ? "" : " ") + word;
            start = end + 1;
        }
        if (!row.empty()) line(row, 16, y);
    }
    return sound;
}

QuestLogButton quest_log_button(const QuestLog& quest_log, bool left_open, bool right_open, bool char_open) {
    if (!quest_log.button || quest_log.open || (left_open && right_open)) return {};
    const int width = ui_width(), height = ui_height();
    const bool low = left_open && char_open;            // rows 1 / 3, else 2 (FUN_004a2900)
    const int button_x = left_open ? width / 2 + 0x28 : 0x28;
    return { button_x, button_x + 0x23, height - (low ? 0x8c : 0xc3), height - (low ? 0x69 : 0xa0), height - (low ? 0x8f : 0xc6) };
}

void draw_quest_log_button(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const QuestLogButton& button, bool held, int mouse_x, int mouse_y) {
    if (button.x0 < 0 || scene.level_socket.frames_per_direction() == 0) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    auto at_bottom = [&](const d2d::dc6::Sprite& sprite, int frame, int x, int bottom_y) {
        if (frame >= int(sprite.frames_per_direction())) return;
        const auto& frame_ref = sprite.frame(0, std::uint32_t(frame));
        blit_sprite(framebuffer, frame_ref, pal, x, bottom_y - int(frame_ref.height));
    };
    // The label in font16 (scene.font), as the level buttons': in game.exe's
    // draw order (FUN_00456ee0) the belt key labels set it earlier
    // (FUN_00499040, SetFont(1) at 0x499053).
    const auto label = string_id(scene, 0xf58);
    const int socket_w = int(scene.level_socket.frame(0, 0).width);
    scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, button.x0 + 1 + socket_w / 2 - scene.font.measure(label) / 2,
                    button.label - int(scene.font.sheet().frame(0, 0).height) + 1, label);
    at_bottom(scene.level_socket, 0, button.x0, button.y1);
    at_bottom(scene.level_button, held && over_quest_log_button(button, mouse_x, mouse_y) ? 1 : 0, button.x0 + 3, button.y1 - 4);
}


}  // namespace d2d::client
