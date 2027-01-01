// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for panels/store.hpp: the store panel.
#include "panels/store.hpp"

#include "common.hpp"
#include "items/items.hpp"
#include "panels/panels.hpp"
#include "panels/storage_close.hpp"
#include "render/canvas.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <d2s_items.hpp>
#include <hire.hpp>
#include <hire_list.hpp>
#include <item_price.hpp>
#include <item_text.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

namespace d2d::client {

// The window (rules::hire_window_y: 490 x 350, no layout) holds the gold
// header (0x15 high) and "cancel" (0x13b, so 0x150 down), each centred
// (FUN_004b83a0), in menu mode 1 (FUN_004b8370 at 0x4b5d26, as every NPC
// window: draw_npc_menu); the list box (rules::hire_list_box) holds every
// offer, from the first.
NpcMenuState open_hire_menu(const Scene& scene, int npc, const std::vector<d2d::rules::MercOffer>& offers,
                            std::int64_t gold) {
    NpcMenuState menu;
    menu.npc = npc;
    std::string head = string_id(scene, 0xd24);
    if (const auto found = head.find("%d"); found != head.npos) head.replace(found, 2, std::to_string(gold));
    menu.lines.push_back({ std::move(head), 0x15, 0, 0, true });
    menu.lines.push_back({ string_id(scene, 0xd48), 0x13b });
    menu.box_width = 0x1ea; menu.box_height = 0x15e;
    menu.x = d2d::rules::hire_list_x(ui_width()); menu.y = d2d::rules::hire_window_y(ui_height());
    for (auto& line : menu.lines) {
        line.width = scene.font.measure(line.text);
        line.x = (menu.box_width - line.width + 1) / 2 + 1;
    }
    // A row's two lines (rules/hire_list.hpp, FUN_004b5c60); none offered: 0xd25 alone.
    auto& list = menu.list.emplace();
    list.box = d2d::rules::hire_list_box(ui_width(), ui_height());
    const std::string space = string_id(scene, 0xf9b);
    auto stat = [&](std::uint16_t id, int value) {
        return d2d::rules::hire_label(string_id(scene, id)) + string_id(scene, 0xf9d) + space + d2d::rules::hire_number(std::uint32_t(value));
    };
    for (std::size_t i = 0; i < offers.size(); ++i) {
        const auto& offer = offers[i];
        const auto merc = scene.mercs.find(offer.id);
        const std::string name = merc != scene.mercs.end() ? merc_name(scene, merc->second, offer.name) : std::string("?");
        const std::uint16_t desc = merc != scene.mercs.end() ? d2d::rules::hire_desc_string(merc->second.hire_desc) : 0;
        list.rows.push_back({ { name + space + string_id(scene, 0xf9c) + space + stat(0xd28, offer.level) + space + space + stat(0xd26, offer.life) + space + space +
                                    stat(0xd27, offer.def) + space + space + stat(0xd29, offer.cost),
                                space + space + (desc ? d2d::rules::hire_description(string_id(scene, desc)) : std::string()) },
                              offer.name });   // C->S 0x36's name (FUN_004b5c60 -> FUN_0054bbd0)
    }
    if (list.rows.empty()) list.rows.push_back({ { string_id(scene, 0xd25), std::string() }, -1 });
    return menu;
}

Scene::InvLayout store_grid(int panel_x) {
    Scene::InvLayout layout;
    layout.grid_x = panel_x + 16; layout.grid_y = panel_at_y(63); layout.box_w = layout.box_h = 29;
    layout.cols = layout.rows = 10;
    return layout;
}

int store_item_at(const Scene& scene, const Store& store, int mouse_x, int mouse_y, int panel_x) {
    const auto& tab = store.tabs[std::size_t(store.tab)];
    const auto layout = store_grid(panel_x);
    for (std::size_t i = 0; i < tab.size(); ++i) {
        const auto [x, y, width, height] = grid_rect(scene, layout, tab[i]);
        if (mouse_x >= x && mouse_x < x + width && mouse_y >= y && mouse_y < y + height) return int(i);
    }
    return -1;
}

std::array<int, 4> store_button_frames(const Store& store) {
    const bool repair = store.npc >= 0 && d2d::rules::is_repair_vendor(store.hc_idx);
    return { 2, 4, repair ? 6 : 0, repair ? 18 : 10 };
}

// The store panel (FUN_00488400) with its buttons' and stock's hover words (FUN_004886c0), which go to `kept` when set.
void draw_store(const Canvas& framebuffer, const Scene& scene, const Store& store, int mouse_x, int mouse_y, const d2d::rules::Wearer* wearer,
                const std::vector<d2d::d2s::Item>* items, int panel_x, KeptHover* kept) {
    if (store.npc < 0) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    if (scene.store_panel.frames_per_direction() >= 4) {
        const auto& frame = scene.store_panel.frame(0, 0);
        blit_sprite(framebuffer, frame, pal, panel_x, panel_dy());
        blit_sprite(framebuffer, scene.store_panel.frame(0, 1), pal, panel_x + int(frame.width), panel_dy());
        blit_sprite(framebuffer, scene.store_panel.frame(0, 2), pal, panel_x, panel_dy() + int(frame.height));
        blit_sprite(framebuffer, scene.store_panel.frame(0, 3), pal, panel_x + int(frame.width), panel_dy() + int(frame.height));
    }
    for (int i = 0; i < 4; ++i) {
        const bool active = i == store.tab;
        if (scene.store_tabs.frames_per_direction() >= 8) {
            const auto& frame = scene.store_tabs.frame(0, std::uint32_t(active ? i : i + 4));
            blit_sprite(framebuffer, frame, pal, panel_x + 80 * i, panel_at_y(30) - int(frame.height) + 1);
        }
        const std::string label = string_id(scene, kTabString[i]);
        const int width = scene.font.measure(label);
        const int cell = scene.font.sheet().frames_per_direction() > 0 ? int(scene.font.sheet().frame(0, 0).height) : 16;
        const int x = panel_x + kTabLabelX[i] - width / 2, y = panel_at_y(19) - cell + 1;
        if (active) scene.font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x, y, label, 199, 179, 119);
        else        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x, y, label);
    }
    const auto frames = store_button_frames(store);
    for (int i = 0; i < 4; ++i)
        if (std::uint32_t(frames[std::size_t(i)] + 1) < scene.store_buttons.frames_per_direction()) {
            const bool down = store.pressed[std::size_t(i)] || (i < 2 && store.mode == i + 1);
            const auto& frame = scene.store_buttons.frame(0, std::uint32_t(frames[std::size_t(i)] + (down ? 1 : 0)));
            blit_sprite(framebuffer, frame, pal, panel_x - 1 + kStoreButtonX[i], panel_at_y(416) - int(frame.height) + 1);
        }
    for (int i = 0; i < 4; ++i) {
        const int tip_x = panel_x + kStoreButtonX[i];
        if (mouse_x < tip_x || mouse_x >= tip_x + 0x2d || mouse_y <= panel_at_y(371) || mouse_y >= panel_at_y(415)) continue;
        static constexpr std::array<std::pair<int, std::uint16_t>, 5> kTips{ { { 2, 0xd07 }, { 4, 0xd08 }, { 6, 0xd0a }, { 18, 0x276f }, { 10, 0x1030 } } };
        const auto tip = std::ranges::find(kTips, frames[std::size_t(i)], &std::pair<int, std::uint16_t>::first);
        if (tip == kTips.end()) break;
        std::string text = string_id(scene, tip->second);
        if (tip->second == 0x276f) {
            const auto found = text.find("%d");
            if (found != text.npos) text.replace(found, 2, std::to_string(items ? d2d::rules::repair_all_cost(scene.rules, store, *items) : 0));
        }
        // FUN_004886c0 only keeps the words (FUN_00502280): the gold line and the close buttons go under them.
        if (kept) *kept = KeptHover{ { { std::move(text), kTextWhite } }, tip_x, tip_x, panel_at_y(380), panel_at_y(380) };
        else draw_hover_text(framebuffer, scene, { { std::move(text), kTextWhite } }, tip_x, tip_x, panel_at_y(380), panel_at_y(380));
        break;
    }
    // Stock, Monster2 grid.
    const auto layout = store_grid(panel_x);
    const d2d::d2s::Item* hover = nullptr;
    std::array<int, 4> hover_box{};
    for (const auto& item : store.tabs[std::size_t(store.tab)]) {
        const auto [box_x, box_y, width, height] = grid_rect(scene, layout, item);
        if (wearer) tint_cells(framebuffer, scene, item, *wearer, { box_x, box_y, width, height });
        if (const auto* spr = scene.item_sprite(item); spr && spr->frames_per_direction() > 0) {
            const auto& frame = spr->frame(0, 0);
            blit_sprite(framebuffer, frame, scene.item_pal(item, pal), box_x + (width - int(frame.width)) / 2, box_y + (height - int(frame.height)) / 2);
        }
        if (mouse_x >= box_x && mouse_x < box_x + width && mouse_y >= box_y && mouse_y < box_y + height) { hover = &item; hover_box = { box_x, box_y, width, height }; }
    }
    if (hover) {
        const int clvl = wearer ? wearer->lvl : 1;
        // On the NPC's shelf, its store open (FUN_0048dd90's 0x7bcbf0 / 0x721e38).
        auto lines = item_lines(scene, *hover, clvl, wearer, nullptr, { store.header.active_difficulty(), true, true });
        // "Cost: " (0xd01) + the vendor's price, as the store hover shows it (FUN_004b2ad0),
        // on top in the name's colour (add_price_line). At the gamble screen, the gamble
        // price (FUN_00629370).
        const int price = store.gamble ? d2d::rules::gamble_price(scene.rules, hover->code, clvl, store.reduced)
                                    : d2d::rules::item_price(scene.rules, *hover, store.npc_id, false, store.header, store.reduced);
        add_price_line(lines, string_id(scene, 0xd01) + std::to_string(price));
        // Over the item, or under it when there's no room (FUN_0048dd90's 0x721e40 and 0x721e48).
        if (kept) *kept = KeptHover{ std::move(lines), hover_box[0], hover_box[0] + hover_box[2], hover_box[1] + hover_box[3], hover_box[1] };
        else draw_hover_text(framebuffer, scene, lines, hover_box[0], hover_box[0] + hover_box[2], hover_box[1] + hover_box[3], hover_box[1]);
    }
}

void draw_gold(const Canvas& framebuffer, const Scene& scene, const d2d::d2s::Stats& stats, bool store) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int cell = scene.font.sheet().frames_per_direction() > 0 ? int(scene.font.sheet().frame(0, 0).height) : 16;
    auto text = [&](int x, int baseline, const std::string& label) { scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x, baseline - cell + 1, label); };
    if (!store) {
        if (scene.gold_coin.frames_per_direction() > 0) {
            const auto& frame = scene.gold_coin.frame(0, 0);
            blit_sprite(framebuffer, frame, pal, panel_at_x(404), panel_at_y(409) - int(frame.height) + 1);
        }
        text(panel_at_x(428), panel_at_y(408), std::to_string(stats.get(d2d::d2s::kGold)));
        return;
    }
    text(panel_at_x(21), panel_at_y(374), string_id(scene, 0xcf3));
    const auto gold_text = std::to_string(stats.get(d2d::d2s::kGoldBank));
    text(panel_at_x(198) - scene.font.measure(gold_text), panel_at_y(374), gold_text);
}

GoldBoxPart gold_box_at(int mouse_x, int mouse_y) {
    const auto inside = [&](int panel_left, int panel_bottom, int width, int height) {   // in the panels' 640x480 space
        const int left = panel_at_x(panel_left), bottom = panel_at_y(panel_bottom);
        return mouse_x >= left && mouse_x < left + width && mouse_y > bottom - height && mouse_y <= bottom;
    };
    if (inside(144, 159, 15, 12)) return GoldBoxPart::kUp;
    if (inside(144, 172, 15, 12)) return GoldBoxPart::kDown;
    if (inside(170, 227, 32, 32)) return GoldBoxPart::kOk;
    if (inside(275, 227, 32, 32)) return GoldBoxPart::kCancel;
    return GoldBoxPart::kNone;
}

void draw_gold_box(const Canvas& framebuffer, const Scene& scene, const GoldBox& box, std::uint32_t now_ms, int mouse_x, int mouse_y) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int cell = scene.font.sheet().frames_per_direction() > 0 ? int(scene.font.sheet().frame(0, 0).height) : 16;
    const auto bottom_left = [&](const d2d::dc6::Sprite& sprite, std::uint32_t frame, int left, int bottom) {   // the panels' space
        if (frame < sprite.frames_per_direction())
            blit_sprite(framebuffer, sprite.frame(0, frame), pal, panel_at_x(left), panel_at_y(bottom) - int(sprite.frame(0, frame).height) + 1);
    };
    if (scene.gold_dialog.frames_per_direction() > 0) blit_sprite(framebuffer, scene.gold_dialog.frame(0, 0), pal, panel_at_x(135), panel_at_y(80));
    static constexpr std::array<std::uint16_t, 5> kPrompt{ 0xfc1, 0xfc1, 0xfce, 0xfd1, 0xfd2 };
    std::vector<std::string> lines{ std::string{} };   // word-wrapped to 200 px
    const std::string prompt = string_id(scene, kPrompt[std::size_t(std::clamp(box.mode, 0, 4))]);
    for (std::size_t start = 0; start < prompt.size();) {
        const auto end = std::min(prompt.find(' ', start), prompt.size());
        const auto word = prompt.substr(start, end - start);
        const auto joined = lines.back().empty() ? word : lines.back() + " " + word;
        if (!lines.back().empty() && scene.font.measure(joined) > 200) lines.push_back(word);
        else lines.back() = joined;
        start = end + 1;
    }
    int line_y = panel_at_y(80) + 24 - cell + 1;
    for (const auto& line : lines) {
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_at_x(135) + (210 - scene.font.measure(line)) / 2, line_y, line);
        line_y += cell;
    }
    bottom_left(scene.spinner, box.spin > 0 ? 1 : 0, 144, 159);
    bottom_left(scene.spinner, box.spin < 0 ? 3 : 2, 144, 172);
    const int typed = scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, panel_at_x(178), panel_at_y(168) - cell + 1, box.amount.empty() ? std::string("0") : box.amount);
    if (((now_ms / 500) & 1) == 0) scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, typed, panel_at_y(168) - cell + 1, "|");
    bottom_left(scene.store_buttons, box.ok_down ? 17 : 16, 170, 227);
    bottom_left(scene.store_buttons, box.cancel_down ? 11 : 10, 275, 227);
    const auto label = [&](std::uint32_t frame, int panel_left, int panel_bottom, std::uint16_t label_id) {
        if (frame >= scene.store_buttons.frames_per_direction()) return;
        const int left = panel_at_x(panel_left), bottom = panel_at_y(panel_bottom);
        const auto& art = scene.store_buttons.frame(0, frame);
        const int width = int(art.width), height = int(art.height);
        if (mouse_x < left || mouse_x > left + width || mouse_y < bottom - height || mouse_y > bottom) return;
        const std::string words = string_id(scene, label_id);
        scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, left + (width - scene.font.measure(words)) / 2, bottom - height - 5 - cell + 1, words);
    };
    label(16, 170, 227, 0xd49);
    label(10, 275, 227, 0x102e);
}

bool stash_coin_at(int mouse_x, int mouse_y, bool expansion) {
    const int bottom = panel_at_y(42) + stash_gold_drop(expansion);
    return mouse_x >= panel_at_x(73) && mouse_x < panel_at_x(93) && mouse_y > bottom - 18 && mouse_y <= bottom;
}
bool inventory_coin_at(int mouse_x, int mouse_y) {
    return mouse_x >= panel_at_x(403) && mouse_x < panel_at_x(423) && mouse_y > panel_at_y(411) - 18 && mouse_y <= panel_at_y(411);
}

void draw_stash_gold(const Canvas& framebuffer, const Scene& scene, const d2d::d2s::Stats& stats, int mouse_x, int mouse_y,
                     bool expansion) {
    const int drop = stash_gold_drop(expansion);
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int cell = scene.font.sheet().frames_per_direction() > 0 ? int(scene.font.sheet().frame(0, 0).height) : 16;
    auto text = [&](int x, int baseline, const std::string& label) { scene.font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x, baseline - cell + 1, label); };
    if (scene.gold_coin.frames_per_direction() > 0) {
        const auto& frame = scene.gold_coin.frame(0, 0);
        blit_sprite(framebuffer, frame, pal, panel_at_x(75), panel_at_y(40) + drop - int(frame.height) + 1);
    }
    text(panel_at_x(165), panel_at_y(40) + drop, std::to_string(stats.get(d2d::d2s::kGoldBank)));
    // The most the stash holds (stash_max_line: string 0xfd3 through swprintf, 100 characters).
    // FUN_0048edf0 sets no font for it: Font16 as the stash's gold; the frame's font there is not traced.
    const StorageClose max_line = stash_max_line(expansion, panel_dx(), panel_foot());
    text(max_line.left, max_line.bottom, d2d::game::d2_format(string_id(scene, 0xfd3), { std::int64_t(kStashGoldMax) }));
    if (stash_coin_at(mouse_x, mouse_y, expansion)) text(panel_at_x(53), panel_at_y(22) + drop, string_id(scene, 0x101c));
}

}  // namespace d2d::client
