// SPDX-License-Identifier: GPL-3.0-or-later
// The pad on the item screens and panels: where the d-pad steps, what each
// button does to the item under the cursor, and the action bar that says so.
// d2d's own (deviations.md): game.exe 1.14d has no pad.
#include "session.hpp"

#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/hold_confirm.hpp"
#include "input/pad_glyph.hpp"
#include "input/pad_hints.hpp"
#include "input/pad_hold.hpp"
#include "input/pad_items.hpp"
#include "input/pad_snap.hpp"
#include "input/pad_text.hpp"
#include "input/spinner_step.hpp"
#include "items/cursor.hpp"
#include "items/equip_choice.hpp"
#include "items/identify_prompt.hpp"
#include "items/item_use.hpp"
#include "items/items.hpp"
#include "items/stow.hpp"
#include "items/use_item.hpp"
#include "panels/controls.hpp"
#include "panels/pad_prompt.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "panels/storage_close.hpp"
#include "panels/store.hpp"
#include "render/ingame.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "skills/tree.hpp"
#include "skills/tree_close.hpp"
#include "ui.hpp"

#include <d2s_items.hpp>
#include <dc6.hpp>
#include <gamedata.hpp>
#include <hire_list.hpp>
#include <item_gen.hpp>
#include <item_price.hpp>
#include <item_text.hpp>
#include <level_ids.hpp>
#include <log.hpp>
#include <merc.hpp>
#include <protocol.hpp>
#include <quest_log.hpp>
#include <rules.hpp>
#include <userdir.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

namespace {

constexpr float kHoldDropSeconds = 0.5f;
constexpr std::uint32_t kNoteMs = 1800, kChoreMs = 1500;
// Hold contexts past PadHoldKind's: the item in hand sold, the marked ones sold, and a stat button (+ its row).
constexpr int kSellHeld = 10, kSellMarked = 11, kSpendAll = 20;

namespace panels = d2d::d2s::item_panel;
namespace places = d2d::d2s::item_location;

const d2d::d2s::Item* by_id(const std::vector<d2d::d2s::Item>& items, int id) {
    const auto found = std::ranges::find(items, id, &d2d::d2s::Item::id);
    return id < 0 || found == items.end() ? nullptr : &*found;
}

bool in_bag(const d2d::d2s::Item& item) { return item.location == places::kStored && item.panel == panels::kInventory; }

}  // namespace

/**
 * Return the current panel control for controller focus, or no focus for a self-highlighting
 * radial. Prefer a skill icon when entering the skill tree.
 */
auto ClientSession::pad_focus() const -> std::optional<PadFocus> {
        if (controls.open) {                                            // Configure Controls: the selected row's column
            const auto [focus_x, focus_y] = controls.focus();
            return PadFocus{ 9000 + controls.sel * 2 + controls.column + (controls.pad_page ? 1000 : 0), focus_x, focus_y };
        }
        if (gold_box) {                                                  // its OK
            const auto boxes = pad_boxes();
            return PadFocus{ 6000 + gold_box->mode, boxes[2].centre_x(), boxes[2].centre_y() };
        }
        if (skillbar.picking == 3) return std::nullopt;                // the wheel draws its own highlight
        if (skillbar.picking) {                                         // the hand's skill now, else its button
            const bool on_left = skillbar.picking == 1;
            const auto rows = skillbar.rows(on_left);
            for (std::size_t row = 0; row < rows.size(); ++row)
                for (std::size_t col = 0; col < rows[row].size(); ++col)
                    if (rows[row][col] == skillbar.hand(on_left)) {
                        const auto [icon_x, icon_y] = skillbar.picker_at(rows, on_left, int(row), int(col));
                        return PadFocus{ 3000 + skillbar.picking, icon_x + SkillBar::kIcon / 2, icon_y - SkillBar::kIcon / 2 };
                    }
            return PadFocus{ 3000 + skillbar.picking, (on_left ? SkillBar::kButtonLeftX : SkillBar::button_right_x()) + SkillBar::kIcon / 2, ui_height() - SkillBar::kIcon / 2 };
        }
        if (tree_open && scene) {
            for (const auto& node : scene->rules.class_skills[std::size_t(std::max(character.character_class, 0))])
                if (node.page == tree_tab) {
                    const auto [pixel_x, pixel_y] = skill_icon_at(node);
                    if (pixel_x > -1000) return PadFocus{ 7000 + tree_tab, pixel_x + 24, pixel_y - 24 };
                }
        }
        if (game_menu.open) {                                           // its highlight: the d-pad steps it by key, the cursor follows
            const int count = int(game_menu.rows().size());
            return PadFocus{ 1000 + game_menu.menu * 64 + game_menu.sel, ui_width() / 2, game_menu.top() + game_menu.step() * game_menu.sel + count + game_menu.step() / 2 };
        }
        if (waypoint.open) return PadFocus{ 4000 + waypoint.tab, panel_dx() + 17 + 140, panel_dy() + kWpHitTop[0] + 15 };   // the tab's first row
        if (npc_menu.list) return PadFocus{ 2000 + npc_menu.npc * 64 + 63, npc_menu.x + 2, npc_menu.y + 2 };   // off its rows: they step by the wheel
        if (npc_menu.npc >= 0) {
            int base = npc_menu.y;
            for (const auto& line : npc_menu.lines) {                   // the topmost line you can choose
                base += line.height;
                if (!line.header) return PadFocus{ 2000 + npc_menu.npc * 64 + int(npc_menu.lines.size()), npc_menu.x + npc_menu.box_width / 2, base - 4 };
            }
        }
        if (const int screen_kind = pad_screen(); screen_kind > 0) {         // an item screen: where the cursor last was on it, else its first box
            const auto [at_x, at_y] = pad_items.place[std::size_t(screen_kind)];
            if (at_x != 0 || at_y != 0) return PadFocus{ 5000 + screen_kind, at_x, at_y };
            const auto boxes = pad_boxes();
            const auto side = screen_kind == kPadStore ? pad::SnapSide::Left : pad::SnapSide::Bag;
            int first = pad::box_near(boxes, 0, 0, side, true);
            if (first < 0) first = pad::box_near(boxes, 0, 0, side);
            if (first >= 0) return PadFocus{ 5000 + screen_kind, boxes[std::size_t(first)].centre_x(), boxes[std::size_t(first)].centre_y() };
        }
        return std::nullopt;
    }

// Which item screen is up, for the place the cursor comes back to.
auto ClientSession::pad_screen() const -> int {
    if (gold_box || skillbar.picking || tree_open) return kPadNone;
    if (net_game && net_game->trade.state != 0) return kPadTrade;
    if (store.npc >= 0) return npc_menu.npc >= 0 ? kPadNone : kPadStore;
    if (cube_open) return kPadCube;
    if (stash_open) return kPadStash;
    if (hireling.open) return kPadMerc;
    if (inv_open) return kPadBag;
    return char_open ? kPadCharacter : kPadNone;
}

// The grid of an item page as it is drawn, or nullptr.
auto ClientSession::pad_grid(int panel) const -> const Scene::InvLayout* {
    if (panel == panels::kInventory) return &scene->layouts().inv_layout[std::size_t(std::max(character.character_class, 0))];
    if (panel == panels::kCube) return &scene->layouts().cube_layout;
    if (panel == panels::kStash) return &scene->layouts().stash_layout[character.expansion ? 1 : 0];
    return nullptr;
}

// Where the d-pad stops on the open panels: each item, free cell, body slot
// and button. With an item in hand, only the spots it can go to: a grid
// spot it fits (its whole footprint), a slot that takes it, the shop.
auto ClientSession::pad_boxes() const -> std::vector<pad::SnapBox> {
    std::vector<pad::SnapBox> boxes;
    if (!scene) return boxes;
    using Side = pad::SnapSide;
    const auto add = [&](int left, int top, int width, int height, Side side, int item = -1, std::string name = {}) {
        boxes.push_back({ left, top, width, height, side, item, std::move(name) });
    };
    const auto add_button = [&](int left, int top, int width, int height, Side side, std::string name = {}) {
        boxes.push_back({ left, top, width, height, side, -1, std::move(name), true });
    };
    // A picture's own place, by its left and the row under its foot.
    const auto add_art = [&](const d2d::dc6::Sprite& art, std::uint32_t frame, int left, int foot, std::string name) {
        if (frame >= art.frames_per_direction()) return;
        const auto& picture = art.frame(0, frame);
        add_button(left, foot - int(picture.height), int(picture.width), int(picture.height), Side::Left, std::move(name));
    };
    const auto add_belt = [&](int rows_shown) {
        const auto& belt = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))];
        for (int box = 0; box < std::min(belt.boxes, rows_shown * 4); ++box) {
            const auto& edges = belt.box[std::size_t(box)];
            const auto there = std::ranges::find_if(character.items, [&](const auto& item) { return item.location == places::kBelt && item.column == box; });
            add(edges[0], edges[2], edges[1] - edges[0], edges[3] - edges[2], Side::Bag, there == character.items.end() ? -1 : there->id);
        }
    };
    if (pad_items.belting.item >= 0) { add_belt(4); return boxes; }  // a potion over the belt: its places alone
    if (gold_box) {                                                 // over everything: its spinner and two buttons
        const auto part = [&](int left, int bottom, int width, int height, std::string name) {
            add(panel_at_x(left), panel_at_y(bottom) - height + 1, width, height, Side::Left, -1, std::move(name));
        };
        part(144, 159, 15, 12, "More");
        part(144, 172, 15, 12, "Less");
        part(170, 227, 32, 32, "OK");
        part(275, 227, 32, 32, "Cancel");
        return boxes;
    }
    const auto& inv = *pad_grid(panels::kInventory);
    const int cls = std::max(character.character_class, 0);
    std::vector<int> grids;
    if (inv_open) grids.push_back(panels::kInventory);
    if (cube_open) grids.push_back(panels::kCube);
    else if (stash_open) grids.push_back(panels::kStash);
    for (const int panel : grids) {
        const auto& layout = *pad_grid(panel);
        const Side side = panel == panels::kInventory ? Side::Bag : Side::Left;
        if (held) {
            const auto [width, height] = d2d::rules::item_size(scene->rules, held->code);
            for (int row = 0; row + height <= layout.rows; ++row)
                for (int col = 0; col + width <= layout.cols; ++col) {
                    using Drop = d2d::rules::HeldDrop;
                    const auto& cube = scene->layouts().cube_layout;
                    const auto drop = d2d::rules::held_on_grid(scene->rules, character.items, *held, panel, layout.cols, layout.rows, col, row, cube.cols, cube.rows);
                    if (drop.kind == Drop::kNone || drop.kind == Drop::kCubeFull) continue;
                    if (drop.kind == Drop::kPlace && d2d::rules::held_place_on_grid(scene->rules, character.items, *held, panel, layout.cols, layout.rows, col, row).kind
                                                         == d2d::rules::HeldPlace::kBarred) continue;
                    add(layout.grid_x + col * layout.box_w, layout.grid_y + row * layout.box_h, width * layout.box_w, height * layout.box_h, side);
                }
            continue;
        }
        std::vector<bool> taken(std::size_t(layout.cols * layout.rows));
        for (const auto& item : character.items) {
            if (item.location != places::kStored || item.panel != panel) continue;
            const auto rect = grid_rect(*scene, layout, item);
            add(rect[0], rect[1], rect[2], rect[3], side, item.id);
            const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
            for (int row = item.row; row < item.row + height && row < layout.rows; ++row)
                for (int col = item.column; col < item.column + width && col < layout.cols; ++col) taken[std::size_t(row * layout.cols + col)] = true;
        }
        for (int row = 0; row < layout.rows; ++row)
            for (int col = 0; col < layout.cols; ++col)
                if (!taken[std::size_t(row * layout.cols + col)])
                    add(layout.grid_x + col * layout.box_w, layout.grid_y + row * layout.box_h, layout.box_w, layout.box_h, side);
    }
    if (inv_open) {
        const auto wearer = d2d::game::wearer(*scene, cls, character.items, character.stats);
        const int level_needed = held ? d2d::game::required_level(*scene, *held, cls) : 0;
        for (int slot = d2d::d2s::body_location::kFirst; slot <= d2d::d2s::body_location::kLast; ++slot) {
            const auto& rect = inv.slots[std::size_t(slot)];
            if (rect[2] <= 0) continue;
            const auto worn = std::ranges::find_if(character.items, [&](const auto& item) { return item.location == places::kEquipped && item.slot == slot; });
            if (held && !d2d::rules::can_wear(scene->rules, *held, slot, wearer, level_needed)) continue;
            add(rect[0], rect[1], rect[2], rect[3], Side::Body, worn == character.items.end() ? -1 : worn->id);
        }
        const bool trading = net_game && net_game->trade.state != 0;
        if (!held && character.expansion)                           // the I / II tabs over the hands
            for (const int slot : { d2d::d2s::body_location::kRightArm, d2d::d2s::body_location::kLeftArm })
                if (const auto& rect = inv.slots[std::size_t(slot)]; rect[2] > 0) add_button(rect[0], rect[1] - 0x18, rect[2], 0x15, Side::Body, "Swap weapons");
        if (!held && store.npc < 0 && !trading) add_button(panel_at_x(403), panel_at_y(411) - 17, 20, 18, Side::Bag, stash_open ? "Deposit gold" : "Drop gold");
        if (!held) add_button(inv.panel_x + 0x12, inv.panel_y + 416 - 31, 32, 32, Side::Bag, "Close");
    }
    if (stash_open && !cube_open) {
        if (!held) add_button(panel_at_x(73), panel_at_y(42) + stash_gold_drop(character.expansion) - 17, 20, 18, Side::Left, "Withdraw gold");
        const auto close = stash_close(character.expansion, panel_dx(), panel_foot());
        if (!held) add_button(close.left, close.bottom - 32, 32, 32, Side::Left, "Close");
    }
    if (cube_open && !held) {
        const auto transmute = transmute_box(*scene);
        add_button(transmute[0], transmute[1], transmute[2], transmute[3], Side::Left, "Transmute");
        const auto close = cube_close(panel_dx(), panel_foot());
        add_button(close.left, close.bottom - 32, 32, 32, Side::Left, "Close");
    }
    if (use_item.open()) {   // Imbue, sockets, a name, the staff's orifice: its slot and buttons
        add_button(use_item::kSlotX0, use_item::kSlotY0, use_item::kSlotX1 - use_item::kSlotX0 + 1, use_item::kSlotY1 - use_item::kSlotY0 + 1, Side::Left, use_item.placed() ? "Take back" : "Place");
        auto service = string_id(*scene, use_item::service_label(use_item.hc_idx, use_item.kind));
        if (!service.empty()) service[0] = char(std::toupper(static_cast<unsigned char>(service[0])));
        for (std::size_t index = 0; index < use_item::kButtons.size(); ++index) {
            const auto& button = use_item::kButtons[index];
            add_button(button.x0, button.y0, button.x1 - button.x0, button.y1 - button.y0, Side::Left,
                       index == 0 ? service : "Close");
        }
    }
    if (hireling.open && view.merc_sheet) {
        const auto& sheet = *view.merc_sheet;
        const int takes = held ? d2d::rules::merc_slot(scene->rules, *held, sheet.cls, sheet.str, sheet.dex, sheet.level) : 0;
        for (const int slot : HirelingPanel::kSlots) {
            const auto& rect = scene->layouts().merc_layout.slots[std::size_t(slot)];
            if (rect[2] <= 0 || (held && takes != slot)) continue;
            const auto worn = std::ranges::find(character.merc_items, slot, &d2d::d2s::Item::slot);
            add(rect[0], rect[1], rect[2], rect[3], Side::Left, worn == character.merc_items.end() ? -1 : worn->id);
        }
        const auto close = HirelingPanel::close_box();
        if (!held) add_button(close[0], close[1], 32, 32, Side::Left, "Close");
    }
    if (skillbar.picking) {                                         // the picker's icons and both hands' buttons
        const bool on_left = skillbar.picking == 1;
        const auto rows = skillbar.rows(on_left);
        for (std::size_t row = 0; row < rows.size(); ++row)
            for (std::size_t col = 0; col < rows[row].size(); ++col) {
                const auto [icon_x, icon_y] = skillbar.picker_at(rows, on_left, int(row), int(col));
                add(icon_x, icon_y - SkillBar::kIcon, SkillBar::kIcon, SkillBar::kIcon, Side::Left);
            }
        for (const int left : { SkillBar::kButtonLeftX, SkillBar::button_right_x() }) add(left, ui_height() - SkillBar::kIcon, SkillBar::kIcon, SkillBar::kIcon, Side::Left);
    }
    if (tree_open) {                                                // the tab's skills, the three tabs and Close
        for (const auto& class_skill : scene->rules.class_skills[std::size_t(cls)])
            if (class_skill.page == tree_tab)
                if (const auto [icon_x, icon_y] = skill_icon_at(class_skill); icon_x > -1000) add(icon_x, icon_y - 0x30, 0x30, 0x30, Side::Body);
        for (const int top : { tree_bottom() - 0x174, tree_bottom() - 0x108, tree_bottom() - 0x9c }) add_button(tree_right() - 0x58, top, 0x58, 0x6b, Side::Body);
        const auto close = skill_tree_close(character.character_class, tree_tab, tree_right(), tree_bottom());
        add_button(close.left, close.bottom - 31, 32, 32, Side::Body, "Close");
    }
    if (char_open) {
        if (character.stats.get(d2d::d2s::kStatPts) > 0)
            for (const auto& button : kStatButtons) {
                const auto box = stat_button_box(button);
                add_button(box[0], box[1], box[2], box[3], Side::Left, "Add a point");
            }
        if (!held) {                                                // the ratings whose numbers a hover tells (draw_char_tooltips)
            for (const auto& row : kRatingRows) add_button(panel_dx() + row[0], panel_dy() + row[1], row[2], row[3], Side::Left);
            add_button(panel_dx() + 0x80, panel_dy() + 420 - 31, 32, 32, Side::Left, "Close");
        }
    }
    if (quest_log.open) {                                           // the open acts' tabs, the quests, Close and the last quest
        const auto& tabs = !character.expansion && scene->quest_tabs_classic.frames_per_direction() > 0 ? scene->quest_tabs_classic : scene->quest_tabs;
        for (int act = 0; act < (character.expansion ? 5 : 4); ++act)
            if (act == quest_log.act || d2d::rules::quest_act_open(quest_bits(), act, character.expansion))
                add_art(tabs, std::uint32_t(act * 2 + (act == quest_log.act ? 0 : 1)), panel_dx() + (character.expansion ? kQuestTabX[std::size_t(act)] : kQuestTabXClassic[std::size_t(act)]), panel_dy() + (character.expansion ? 33 : 32), {});
        for (const auto& slot : kQuestSlot) add_art(scene->quest_sockets, 0, panel_dx() + slot.x - 4, panel_dy() + slot.y + 5, {});
        add_art(scene->store_buttons, 10, panel_dx() + 0x116, panel_dy() + 422, "Close");
        add_art(scene->quest_last, 0, panel_dx() + 0xe2, panel_dy() + 422, "Hear it again");
    }
    if (waypoint.open) {                                            // the open acts' tabs, the activated rows, Cancel
        const int tab = character.expansion ? 64 : 80;
        for (int act = 0; act < (character.expansion ? 5 : 4); ++act)
            if (waypoint_act_open(character.header, act)) add_button(panel_dx() + act * tab, panel_dy(), tab, 30, Side::Left);
        const auto& rows = scene->waypoint_levels[std::size_t(waypoint.tab)];
        for (std::size_t row = 0; row < rows.size() && row < 9; ++row)
            if (character.header.waypoint(character.header.active_difficulty(), rows[row].waypoint)) add_button(panel_dx() + 17, panel_dy() + kWpHitTop[row], 280, 30, Side::Left);
        add_button(panel_dx() + 0x111, panel_at_y(417) - 31, 32, 32, Side::Left, "Close");
    }
    if (party.open)
        for (const auto& spot : party.spots(party_rows(), party_own())) add_button(spot.box[0], spot.box[1], spot.box[2], spot.box[3], Side::Left, std::string(spot.name));
    if (net_game && net_game->trade.state != 0)                     // a trade's buttons, gold and our offer's cells
        for (const auto& box : trade_boxes(*scene, net_game->trade.state)) add(box[0], box[1], box[2] - box[0], box[3] - box[1], Side::Left);
    if (belt_up.shown) add_belt(4);
    else if (inv_open && store.npc < 0 && !coop_hud_hidden()) add_belt(1);
    if (npc_menu.npc >= 0 && store.npc < 0) {                       // the lines you can choose
        int base = npc_menu.y;
        for (const auto& line : npc_menu.lines) {
            base += line.height;
            if (!line.header && !npc_menu.list) add(npc_menu.x, base - 4 - line.height / 2, npc_menu.box_width, line.height, Side::Left);
        }
    }
    if (store.npc >= 0) {
        const int store_x = touch_store_panel_x();
        const auto shelf = store_grid(store_x);
        if (held) add(shelf.grid_x, shelf.grid_y, 10 * 29, 10 * 29, Side::Left);
        else {
            for (const auto& stock : store.tabs[std::size_t(store.tab)]) {
                const auto rect = grid_rect(*scene, shelf, stock);
                add(rect[0], rect[1], rect[2], rect[3], Side::Left);
            }
            for (int tab = 0; tab < 4; ++tab)
                if (!store.tabs[std::size_t(tab)].empty()) add_button(store_x + tab * 80, panel_dy(), 79, 30, Side::Left, "Show this shelf");
            const auto frames = store_button_frames(store);
            for (int button = 0; button < 4; ++button) {
                const int frame = frames[std::size_t(button)];
                if (frame == 0) continue;                           // an empty slot
                add_button(store_x - 1 + kStoreButtonX[std::size_t(button)], panel_at_y(416) - 31, 32, 32, Side::Left,
                    frame == 2 ? "Buy" : frame == 4 ? "Sell" : frame == 6 ? "Repair" : frame == 18 ? "Repair all" : "Close");
            }
        }
    }
    return boxes;
}

// One d-pad step of the cursor: the skill tree keeps to its columns.
auto ClientSession::pad_snap(Mouse& mouse, int step_x, int step_y) -> void {
    if (gold_box && step_x == 0) return;                             // pad_buttons' amount
    const auto boxes = pad_boxes();
    int pick = -1;
    if (tree_open) {
        std::vector<pad::Point> points;
        for (const auto& box : boxes) points.push_back({ box.centre_x(), box.centre_y() });
        pick = pad::tree_pick(mouse.x, mouse.y, step_x, step_y, points);
    } else pick = pad::box_step(boxes, mouse.x, mouse.y, step_x, step_y);
    if (pick >= 0) pad_goes(mouse, boxes[std::size_t(pick)]);
}

auto ClientSession::pad_goes(Mouse& mouse, const pad::SnapBox& box) -> void {
    mouse.x = box.centre_x();
    mouse.y = box.centre_y();
    pad_items.side_at[std::size_t(box.side)] = { mouse.x, mouse.y };
}

// The panels' own buttons, before the click and Back go on: the bar's
// question, LT to the other side, Y Compare. What it takes it clears.
auto ClientSession::pad_buttons(pad::Actions& actions, Mouse& mouse) -> void {
    if (gold_box && !game_menu.open) {                               // up and down change the amount, the shoulders take none or all
        const std::int64_t most = std::max<std::int64_t>(character.stats.get(gold_box->mode == 4 ? d2d::d2s::kGoldBank : d2d::d2s::kGold), 0);
        const std::int64_t amount = gold_box->amount.empty() ? 0 : std::stoll(gold_box->amount);
        if (actions.tab_step != 0) gold_box->amount = std::to_string(actions.tab_step > 0 ? most : 0);
        else if (actions.snap_y != 0) {
            gold_box->pad_repeats = actions.snap_held ? gold_box->pad_repeats + 1 : 0;
            gold_box->amount = std::to_string(std::clamp<std::int64_t>(amount - actions.snap_y * pad_gold_step(gold_box->pad_repeats), 0, most));
        }
        actions.tab_step = 0;
    }
    if (party.open && pad_leaves_panel() && actions.drop_press) {      // chat's place: the pad's keyboard opens on it (main.cpp)
        party.open = false;
        chat_typing = std::string{};
        actions = {};
        return;
    }
    pad_items.side_edge = actions.trade_press || actions.drop_press;
    pad_items.side_down = actions.side_down;
    pad_items.stick_edge = actions.stick_press;
    pad_items.stick_down = actions.stick_down;
    if ((pad_repairs() || pad_stows()) && actions.stick_press) std::erase(actions.keys, pad::Key::ToggleRun);
    if (pad_items.ask) {
        const bool leaves = std::ranges::contains(actions.keys, pad::Key::Escape) || actions.rclick_press;
        if (actions.click_press) {
            for (const auto& command : pad_items.ask->commands) send(command);
            actions.click_press = false;
            pad_south_edge = false;
            pad_items.ask.reset();
        } else if (leaves || actions.snap_x != 0 || actions.snap_y != 0 || actions.tab_step != 0 || actions.side_jump) pad_items.ask.reset();
        if (leaves) {
            std::erase(actions.keys, pad::Key::Escape);
            actions.rclick_press = false;
        }
    }
    if (npc_menu.npc >= 0) pad_answer(actions, mouse);
    drive_pad_belting(actions, mouse);
    const int screen_kind = pad_screen();
    // Something is always lit: where the last choice went, the nearest one.
    if (pad_playing && !controls.open && !game_menu.open && !help.open && !gold_box && skillbar.picking != 3)
        if (const auto all = pad_boxes(); pad::box_at(all, mouse.x, mouse.y) < 0)
            if (const int nearest = pad::box_nearest(all, mouse.x, mouse.y); nearest >= 0) pad_goes(mouse, all[std::size_t(nearest)]);
    if (std::exchange(pad_items.screen, screen_kind) != screen_kind) pad_items.side_at = {};
    if (screen_kind == kPadNone) return;
    drive_pad_leaving(mouse);
    const auto boxes = pad_boxes();
    const int under = pad::box_at(boxes, mouse.x, mouse.y);
    if (actions.side_jump && !boxes.empty()) {
        const auto from = under >= 0 ? boxes[std::size_t(under)].side : mouse.x < ui_width() / 2 ? pad::SnapSide::Left : pad::SnapSide::Bag;
        pad_items.side_at[std::size_t(from)] = { mouse.x, mouse.y };
        const auto side = pad::side_jump(boxes, from);
        auto [at_x, at_y] = pad_items.side_at[std::size_t(side)];
        if (const int next = pad::box_near(boxes, at_x, at_y, side, at_x == 0 && at_y == 0); next >= 0) pad_goes(mouse, boxes[std::size_t(next)]);
        else if (const int any = pad::box_near(boxes, at_x, at_y, side); any >= 0) pad_goes(mouse, boxes[std::size_t(any)]);
    }
    if (actions.compare_press && under >= 0) {
        const auto* item = pad_item(boxes[std::size_t(under)], mouse);
        const int count = item && item->location != places::kEquipped ? int(worn_beside(scene->rules, character.items, *item).size()) : 0;
        if (count > 0) pad_items.compare = (pad_items.compare + 1) % (count + 1);
        else if (item) pad_say(item->location == places::kEquipped ? "You are wearing this" : "Nothing worn to compare it with");
    }
    pad_items.place[std::size_t(screen_kind)] = { mouse.x, mouse.y };
}

// An NPC's menu: each line has a button by its place in the list, and Back is the last one, which closes it. The hire
// list steps a row at a time, and Attack / Use is Enter there.
auto ClientSession::pad_answer(pad::Actions& actions, Mouse& mouse) -> void {
    actions.tab_step = 0;
    if (npc_menu.list) {
        if (actions.snap_y != 0) {
            auto moved = npc_menu.list_scroll();
            const auto lines = npc_menu.list_lines();
            d2d::rules::list_step(moved, d2d::rules::list_rows_whole(npc_menu.list->box, lines, moved.first), int(lines.size()), actions.snap_y > 0);
            npc_menu.set_list_scroll(moved);
        }
        if (actions.click_press) actions.keys.push_back(pad::Key::Return);
        actions.click_press = pad_a_edge = false;
        return;
    }
    if (actions.choice < 0) return;
    int base = npc_menu.y, place = 0;
    for (std::size_t index = 0; index + 1 < npc_menu.lines.size(); ++index) {
        const auto& line = npc_menu.lines[index];
        base += line.height;
        if (line.header || place++ != actions.choice) continue;
        mouse.x = npc_menu.x + npc_menu.box_width / 2;
        mouse.y = base - 4;
        actions.keys.clear();
        actions.click_press = actions.click_release = true;
        return;
    }
}

// A potion goes over the belt: left and right pick the place, the confirm button or RT puts it there and what was in it
// goes to the bag, Back puts it where it was.
auto ClientSession::pad_belt_from(const d2d::d2s::Item& item, const Mouse& mouse) -> void {
    if (held || pad_items.chore.item >= 0) return;
    send(cmd::ToCursor{ item.id });
    pad_items.belting = { .item = item.id, .column = item.column, .row = item.row, .from_x = mouse.x, .from_y = mouse.y, .until = now_ms + kChoreMs };
}

auto ClientSession::drive_pad_belting(pad::Actions& actions, Mouse& mouse) -> void {
    auto& belting = pad_items.belting;
    if (belting.item < 0) return;
    const auto done = [&] {
        mouse.x = belting.from_x;
        mouse.y = belting.from_y;
        belting = {};
    };
    const bool in_hand = held && held->id == belting.item;
    if (belting.lifted ? !in_hand || !inv_open : !in_hand && now_ms > belting.until) { done(); return; }
    const bool puts = actions.click_press || actions.right_trigger_press;
    const bool leaves = std::ranges::contains(actions.keys, pad::Key::Escape) || actions.rclick_press;
    actions.click_press = actions.rclick_press = actions.drop_press = actions.side_down = actions.side_jump = actions.compare_press = false;
    pad_items.side_edge = pad_items.side_down = pad_a_edge = pad_south_edge = pad_rt_edge = false;
    actions.tab_step = 0;
    std::erase(actions.keys, pad::Key::Escape);
    if (!in_hand) return;
    const auto boxes = pad_boxes();
    if (!std::exchange(belting.lifted, true)) {                      // where it would go by itself, else the first place
        auto trial = character.items;
        trial.push_back(*held);
        int place = 0;
        if (d2d::rules::auto_belt(scene->rules, trial, belting.item, int(boxes.size())))
            if (const auto* there = by_id(trial, belting.item)) place = std::clamp(there->column, 0, int(boxes.size()) - 1);
        if (!boxes.empty()) pad_goes(mouse, boxes[std::size_t(place)]);
        return;
    }
    if (!puts && !leaves) return;
    const int under = pad::box_at(boxes, mouse.x, mouse.y);
    if (puts && under < 0) return;
    if (puts) send(cmd::ToBelt{ under });
    else send(cmd::ToGrid{ panels::kInventory, belting.column, belting.row });
    pad_items.chore = { .item = belting.item, .next = std::nullopt, .stow = true, .quantity = held ? held->quantity : 0, .until = now_ms + kChoreMs };
    done();
}

// The item on a box: the player's, the mercenary's or the shop's.
auto ClientSession::pad_item(const pad::SnapBox& box, const Mouse& mouse) const -> const d2d::d2s::Item* {
    if (const auto* own = by_id(character.items, box.item)) return own;
    if (const auto* worn_by_merc = hireling.open ? by_id(character.merc_items, box.item) : nullptr) return worn_by_merc;
    if (store.npc < 0 || held || !scene) return nullptr;
    const int stock = store_item_at(*scene, store, mouse.x, mouse.y, touch_store_panel_x());
    return stock < 0 ? nullptr : &store.tabs[std::size_t(store.tab)][std::size_t(stock)];
}

auto ClientSession::pad_say(std::string words) -> void {
    pad_items.note = std::move(words);
    pad_items.note_until = now_ms + kNoteMs;
}

// A free spot for `item` on a page, or {-1, -1}.
auto ClientSession::pad_room(const d2d::d2s::Item& item, int panel) const -> std::pair<int, int> {
    const auto* grid = pad_grid(panel);
    if (!grid || (panel == panels::kCube && item.code == "box")) return { -1, -1 };
    std::vector<const d2d::d2s::Item*> placed;
    for (const auto& there : character.items)
        if (there.id != item.id && there.location == places::kStored && there.panel == panel) placed.push_back(&there);
    const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
    return d2d::rules::free_spot(scene->rules, placed, grid->cols, grid->rows, width, height, panel == panels::kInventory);
}

// `first` lifts `item`; `next` goes once it's in the hand (drive_pad_chore).
// Two commands at once would need the hand filled already, which a joined
// game's isn't.
auto ClientSession::pad_carry(int item, const Command& first, Command next, bool stow) -> void {
    if (held || pad_items.chore.item >= 0) return;
    send(first);
    pad_items.chore = { .item = item, .next = std::move(next), .stow = stow, .until = now_ms + kChoreMs };
}

auto ClientSession::drive_pad_chore() -> void {
    auto& chore = pad_items.chore;
    if (chore.item < 0) return;
    if (now_ms > chore.until) { chore = {}; return; }          // refused: what's in the hand stays there
    if (chore.next) {
        if (!held || held->id != chore.item) return;
        send(*std::exchange(chore.next, std::nullopt));
        chore.quantity = held->quantity;
        if (!chore.stow) chore = {};
        return;
    }
    if (held && held->id == chore.item && held->quantity == chore.quantity) return;   // not taken yet; fewer: the rest of a stack that topped another up
    if (held)
        if (const auto [column, row] = pad_room(*held, panels::kInventory); column >= 0) send(cmd::ToGrid{ panels::kInventory, column, row });
    chore = {};
}

// The item is on its way out from under the cursor: go to the next one once it's gone.
auto ClientSession::pad_leaves(const pad::SnapBox& box, const Mouse& mouse) -> void {
    pad_items.leaving = box.item;
    pad_items.leaving_x = mouse.x;
    pad_items.leaving_y = mouse.y;
    pad_items.leaving_side = box.side;
    pad_items.leaving_until = now_ms + kChoreMs;
}

auto ClientSession::drive_pad_leaving(Mouse& mouse) -> void {
    if (pad_items.leaving < 0) return;
    if (now_ms > pad_items.leaving_until || mouse.x != pad_items.leaving_x || mouse.y != pad_items.leaving_y) { pad_items.leaving = -1; return; }
    if (held || pad_items.chore.item >= 0) return;
    const auto boxes = pad_boxes();
    if (std::ranges::any_of(boxes, [&](const auto& box) { return box.side == pad_items.leaving_side && box.item == pad_items.leaving; })) return;
    pad_items.leaving = -1;
    if (const int next = pad::box_near(boxes, mouse.x, mouse.y, pad_items.leaving_side, true); next >= 0) pad_goes(mouse, boxes[std::size_t(next)]);
}

// Where the Move button sends an item, and the words for it; panel -1: nowhere.
auto ClientSession::pad_move(const d2d::d2s::Item& item, bool worn_by_merc) const -> PadSend {
    if (worn_by_merc) return { panels::kInventory, "Take off" };
    if (item.location == places::kEquipped) return { panels::kInventory, "Take off" };
    if (item.location == places::kBelt || item.panel != panels::kInventory) return { panels::kInventory, "To bag" };
    if (cube_open) return { panels::kCube, "To Cube" };
    if (stash_open) return { panels::kStash, "To stash" };
    if (hireling.open && view.merc_sheet) return { kPadToMerc, "To mercenary" };
    return {};
}

auto ClientSession::pad_moves(const pad::SnapBox& box, const d2d::d2s::Item& item, const Mouse& mouse) -> void {
    const bool worn_by_merc = hireling.open && by_id(character.merc_items, item.id) == &item;
    const auto move = pad_move(item, worn_by_merc);
    if (move.panel < 0) return;
    const Command first = worn_by_merc ? Command(cmd::MercItem{ item.slot }) : Command(cmd::ToCursor{ item.id });
    if (move.panel == kPadToMerc) {
        const auto& sheet = *view.merc_sheet;
        if (d2d::rules::merc_slot(scene->rules, item, sheet.cls, sheet.str, sheet.dex, sheet.level) == 0) { pad_say("Your mercenary can't use this"); return; }
        pad_leaves(box, mouse);
        pad_carry(item.id, first, cmd::MercItem{ 0 }, true);
        return;
    }
    const auto [column, row] = pad_room(item, move.panel);
    if (column < 0) {
        const std::string_view where = move.panel == panels::kCube ? "Cube" : move.panel == panels::kStash ? "stash" : "bag";
        pad_say(item.code == "box" && move.panel == panels::kCube ? "The Cube can't go in itself" : "No room for this in the " + std::string(where));
        return;
    }
    pad_leaves(box, mouse);
    pad_carry(item.id, first, cmd::ToGrid{ move.panel, column, row }, false);
}

// The Move / Drop / Buy button: a press moves, buys or marks; a hold drops,
// or buys a full stack. With nothing on the hold, a press goes at once.
auto ClientSession::drive_pad_side(const pad::SnapBox* box, const Mouse& mouse, float seconds) -> void {
    const auto button = pad::button_of(pad_config.bindings, store.npc >= 0 ? pad::Action::Trade : pad::Action::DropItem);
    const auto* item = box ? pad_item(*box, mouse) : nullptr;
    const bool shop = store.npc >= 0;
    const int stock = shop && !held ? store_item_at(*scene, store, mouse.x, mouse.y, touch_store_panel_x()) : -1;
    std::string press, hold;
    if (identify_with >= 0 || use_item.open() || gold_box || pad_items.belting.item >= 0 || button == pad::Bindings::kNone) {}
    else if (stock >= 0 && item) {
        press = "Buy";
        const auto base = scene->rules.item_base.find(item->code);
        if (!store.gamble && base != scene->rules.item_base.end() && base->second.multibuy) hold = "Buy to fill up";
    }
    else if (shop) {
        if (item && in_bag(*item) && !store.gamble && store.mode == 0 && d2d::rules::sellable(scene->rules, *item))
            press = std::ranges::contains(pad_items.marked, item->id) ? "Unmark" : "Mark to sell";
    }
    else if (held) hold = "Drop";
    else if (item) {
        const bool worn_by_merc = hireling.open && by_id(character.merc_items, item->id) == item;
        press = pad_move(*item, worn_by_merc).words;
        if (!worn_by_merc && item->location == places::kStored) hold = "Drop";
    }
    const int id = held ? held->id : item ? item->id : -1;
    pad_items.side_hold.delay = kHoldDropSeconds;
    auto step = hold_confirm::Step::Idle;
    if (hold.empty() && !pad_items.side_hold.armed) step = pad_items.side_edge && !press.empty() ? hold_confirm::Step::Click : hold_confirm::Step::Idle;
    else step = pad_items.side_hold.step(pad_items.side_edge, pad_items.side_down, !hold.empty(), id, stock, seconds);
    if (pad_items.side_hold.armed) pad_items.ring = { button, pad_items.side_hold.fraction() };
    if (pad_playing) {
        if (!press.empty() && !pad_items.ask) pad_items.bar.push_back(pad::glyph(button) + " " + press);
        if (!hold.empty()) pad_items.bar.push_back(pad::hold_glyph(button) + " " + hold);
    }
    if (pad_items.chore.item >= 0) return;
    if (step == hold_confirm::Step::Click && !press.empty()) {
        if (stock >= 0) buy_stock(stock);
        else if (shop) {
            if (item && std::erase(pad_items.marked, item->id) == 0) pad_items.marked.push_back(item->id);
        }
        else pad_moves(*box, *item, mouse);
    } else if (step == hold_confirm::Step::Act) {
        if (stock >= 0) buy_stock(stock, true);
        else if (held) send(cmd::Drop{ held->id });
        else if (item) {
            pad_leaves(*box, mouse);
            pad_carry(item->id, cmd::ToCursor{ item->id }, cmd::Drop{ item->id }, false);
        }
    }
}

auto ClientSession::pad_repairs() const -> bool {
    return scene && store.npc >= 0 && !store.gamble && !held && identify_with < 0 && !use_item.open() && d2d::rules::is_repair_vendor(store.hc_idx);
}

// The left stick's click asks to repair the item under the cursor; held, everything.
auto ClientSession::drive_pad_repair(const d2d::d2s::Item* item, float seconds) -> void {
    auto& hold = pad_items.repair_hold;
    if (!pad_repairs()) { hold.clear(); return; }
    constexpr auto kStick = pad::Button::LeftStick;
    hold.twice = pad_config.holds == 1;
    hold.delay = pad::kHoldRepairSeconds;
    const auto step = hold.step(pad_items.stick_edge, pad_items.stick_down, true, 0, 0, seconds);
    if (hold.armed) pad_items.ring = { kStick, hold.fraction() };
    const bool own = item && (in_bag(*item) || item->location == places::kEquipped);
    const bool worn_down = own && d2d::rules::needs_repair(scene->rules, *item);
    const std::int64_t purse = character.stats.get(d2d::d2s::kGold) + character.stats.get(d2d::d2s::kGoldBank);
    if (pad_playing && !pad_items.ask) {
        if (worn_down) pad_items.bar.push_back(pad::glyph(kStick) + " Repair");
        if (d2d::rules::repair_all_cost(scene->rules, store, character.items) > 0) pad_items.bar.push_back(pad::hold_glyph(kStick) + (worn_down ? " All" : " Repair all"));
    }
    const auto ask = [&](const std::string& what, std::int64_t cost, int id) {
        if (cost > purse) { pad_say(what + " costs " + std::to_string(cost) + " gold, more than you have"); return; }
        pad_items.ask = PadAsk{ what + " for " + std::to_string(cost) + " gold?", { cmd::Repair{ id } } };
    };
    if (step == hold_confirm::Step::Click) {
        if (worn_down) ask("Repair " + d2d::game::item_label(*scene, *item, character.header.active_difficulty()).text, d2d::rules::repair_cost(scene->rules, *item, store.npc_id, store.header, store.reduced), item->id);
        else pad_say(own ? "This needs no repair" : "Go to one of your items to repair it, or hold for all");
    } else if (step == hold_confirm::Step::Act) {
        if (const int cost = d2d::rules::repair_all_cost(scene->rules, store, character.items); cost > 0) ask("Repair everything", cost, -1);
        else pad_say("Nothing needs repair");
    }
}

auto ClientSession::pad_stows() const -> bool {
    return scene && stash_open && !cube_open && !held && identify_with < 0 && !gold_box && pad_items.belting.item < 0;
}

// The left stick's click held at the stash: everything that needn't stay in the bag goes there, one item after another
// (stays_in_bag), the largest first so more of it fits.
auto ClientSession::drive_pad_stow(float seconds) -> void {
    auto& hold = pad_items.stow_hold;
    auto& queue = pad_items.stowing;
    if (!scene || !stash_open || cube_open) { hold.clear(); queue.clear(); return; }
    if (!queue.empty()) {
        if (pad_items.chore.item >= 0) return;
        if (held) { queue.clear(); return; }                      // refused, or taken up by hand: it's the player's again
        const auto* item = by_id(character.items, queue.back());
        queue.pop_back();
        if (item && in_bag(*item)) {
            if (const auto [column, row] = pad_room(*item, panels::kStash); column >= 0) {
                pad_carry(item->id, cmd::ToCursor{ item->id }, cmd::ToGrid{ panels::kStash, column, row }, true);     // done once it's out of the hand
                ++pad_items.stowed;
            } else ++pad_items.no_room;
        }
        if (queue.empty()) {
            const auto count = [](int items) { return std::to_string(items) + (items == 1 ? " item" : " items"); };
            pad_say(pad_items.no_room == 0 ? count(pad_items.stowed) + " to the stash" : "No room in the stash for " + count(pad_items.no_room));
        }
        return;
    }
    if (!pad_stows()) { hold.clear(); return; }
    constexpr auto kStick = pad::Button::LeftStick;
    hold.twice = pad_config.holds == 1;
    hold.delay = pad::kHoldRepairSeconds;
    const auto goes = [&](const d2d::d2s::Item& item) { return in_bag(item) && !stays_in_bag(scene->rules, item.code); };
    const bool any = std::ranges::any_of(character.items, goes);
    const auto step = hold.step(pad_items.stick_edge, pad_items.stick_down, true, 0, 0, seconds);
    if (hold.armed && any) pad_items.ring = { kStick, hold.fraction() };
    if (pad_playing && !pad_items.ask && any) pad_items.bar.push_back(pad::hold_glyph(kStick) + " Stash all");
    if (step != hold_confirm::Step::Act) return;
    if (!any) { pad_say("Nothing here to send"); return; }
    for (const auto& item : character.items) if (goes(item)) queue.push_back(item.id);
    std::ranges::stable_sort(queue, {}, [&](int id) {
        const auto [width, height] = d2d::rules::item_size(scene->rules, by_id(character.items, id)->code);
        return width * height;
    });
    pad_items.stowed = pad_items.no_room = 0;
}

// The inventory item under the cursor, or nullptr. Not the stash, the cube or the belt.
auto ClientSession::bag_at(int mouse_x, int mouse_y) const -> const d2d::d2s::Item* {
        if (!scene || !inv_open) return nullptr;
        const auto& inventory = touch_enabled ? touch_inv_layout() : scene->layouts().inv_layout[std::size_t(std::max(character.character_class, 0))];
        for (const auto& item : character.items) {
            if (item.location != d2d::d2s::item_location::kStored || item.panel != d2d::d2s::item_panel::kInventory) continue;
            const auto rect = grid_rect(*scene, inventory, item);
            if (mouse_x >= rect[0] && mouse_x < rect[0] + rect[2] && mouse_y >= rect[1] && mouse_y < rect[1] + rect[3]) return &item;
        }
        return nullptr;
    }

/**
 * Resolve the hovered item availability using the shared item-use policy and current player state.
 * The result supplies both inventory prompts and item dispatch.
 */
auto ClientSession::item_use(const d2d::d2s::Item& item) const -> ItemUse {
    const bool potion = potion_code(item.code) || (scene && scene->rules.potions.contains(item.code));
    const bool unidentified = std::ranges::any_of(character.items, [&](const auto& carried) { return carried.id != item.id && !carried.identified; });
    return item_use_action(item.code, item.quantity, potion, level && d2d::rules::level_ids::is_town(level->id), view.dead, unidentified);
}

/**
 * The confirm button's holds (sell, equip, fill the belt, spend all points) and the action bar.
 * A press on an item that has a hold waits for the release, then is the ordinary click.
 */
auto ClientSession::drive_pad_hold(Mouse& mouse, float seconds) -> void {
    pad_items.bar.clear();
    pad_items.ring = {};
    pad_items.cursor = { mouse.x, mouse.y };
    drive_pad_chore();
    const bool shop = store.npc >= 0;
    if (!shop) pad_items.marked.clear();
    std::erase_if(pad_items.marked, [&](int id) { const auto* item = by_id(character.items, id); return !item || !in_bag(*item); });
    const int screen_kind = scene ? pad_screen() : int(kPadNone);
    if (screen_kind == kPadNone && !(scene && gold_box)) {
        pad_hold.clear();
        pad_items.side_hold.clear();
        if (!stash_open) { pad_items.stow_hold.clear(); pad_items.stowing.clear(); }   // closed on the way: the rest stays in the bag
        return;
    }
    const auto boxes = pad_boxes();
    const int under = pad::box_at(boxes, mouse.x, mouse.y);
    const auto* box = under >= 0 ? &boxes[std::size_t(under)] : nullptr;
    const auto* own = box ? by_id(character.items, box->item) : nullptr;
    const d2d::d2s::Item* item = own && own->location == places::kStored ? own : nullptr;

    // What the confirm button's hold does here.
    PadHoldQuery query;
    query.shop = shop;
    query.gamble = store.gamble;
    query.identify = identify_with >= 0;
    query.imbue = use_item.open() || gold_box.has_value();
    query.hand_empty = !held;
    query.bag = item && in_bag(*item);
    query.store_mode = store.mode;
    EquipChoice choice;
    if (item) {
        query.sellable = d2d::rules::sellable(scene->rules, *item);
        query.potion = query.bag && (potion_code(item->code) || scene->rules.potions.contains(item->code));
        const int cls = std::max(character.character_class, 0);
        const auto& grid = *pad_grid(panels::kInventory);
        const auto worn = worn_beside(scene->rules, character.items, *item);
        const int compared = pad_items.compare > 0 && !worn.empty() ? worn[std::min(std::size_t(pad_items.compare), worn.size()) - 1] : -1;
        if (!shop) choice = equip_choice(scene->rules, character.items, item->id, d2d::game::wearer(*scene, cls, character.items, character.stats),
                                         d2d::game::required_level(*scene, *item, cls), grid.cols, grid.rows, compared);
        query.equippable = choice.wearable;
        query.bag = query.bag || (choice.wearable && !shop);         // gear in the stash or Cube goes on from there
    }
    int stat = -1;
    if (char_open && box && character.stats.get(d2d::d2s::kStatPts) > 1 && !held && !gold_box)
        for (int button = 0; button < 4; ++button)
            if (box->x == stat_button_box(kStatButtons[button])[0] && box->y == stat_button_box(kStatButtons[button])[1]) stat = button;
    const bool shelf = shop && held && box && box->side == pad::SnapSide::Left && !store.gamble && d2d::rules::sellable(scene->rules, *held);
    const bool sells_marked = shop && !held && !pad_items.marked.empty() && box && box->side == pad::SnapSide::Bag;
    int context = int(pad_hold_button(query, pad_south_down, pad_rt_down));
    if (pad_south_down && (stat >= 0 || shelf || sells_marked)) context = stat >= 0 ? kSpendAll + stat : shelf ? kSellHeld : kSellMarked;
    if (!pad_south_down && !pad_rt_down && pad_hold.armed) context = pad_hold.context;
    const auto kind = context < kSellHeld ? PadHoldKind(context) : PadHoldKind::None;
    const bool sells = kind == PadHoldKind::Sell || context == kSellHeld || context == kSellMarked;
    pad_hold.twice = pad_items.side_hold.twice = pad_config.holds == 1;
    pad_hold.delay = sells ? pad::kHoldSellSeconds : kind == PadHoldKind::Equip ? pad::kHoldEquipSeconds : pad::kHoldFillSeconds;
    const bool button_down = pad_south_down || (pad_rt_down && kind == PadHoldKind::FillOne);
    const bool edge = pad_south_down ? pad_south_edge : pad_rt_edge;
    const int target = shelf ? held->id : item ? item->id : -1;
    auto step = hold_confirm::Step::Idle;
    if (pad_items.chore.item >= 0 || (pad_hold.armed && !button_down && pad_hold.context != context)) pad_hold.clear();
    else step = pad_hold.step(edge, button_down, context != 0, target, context, seconds);
    const bool tracking = pad_hold.armed && !pad_hold.cancelled;
    if (tracking || step == hold_confirm::Step::Click || step == hold_confirm::Step::Act) mouse.press_this_frame = false;
    if (tracking) pad_items.ring = { pad_south_down ? pad::Button::South : pad::Button::RightTrigger, pad_hold.fraction() };

    if (pad_playing) pad_fill_bar(box, item, query, choice, stat, shelf, sells_marked, mouse);
    drive_pad_side(box, mouse, seconds);
    drive_pad_repair(box ? pad_item(*box, mouse) : nullptr, seconds);
    drive_pad_stow(seconds);
    if (pad_playing) {
        const auto* shown = box ? pad_item(*box, mouse) : nullptr;
        if (shown && !held && shown->location != places::kEquipped && !worn_beside(scene->rules, character.items, *shown).empty())
            pad_items.bar.push_back(pad::glyph(pad::Button::North) + (pad_items.compare == 0 ? " Compare" : " Compare next"));
        if (!gold_box && !pad_items.ask && pad_items.belting.item < 0 && (inv_open || shop)) pad_items.bar.push_back(pad::glyph(pad::Button::LeftTrigger) + " Other side");
    }

    if (step == hold_confirm::Step::Click) {
        if (stat >= 0) send(cmd::StatPoint{ kStatButtons[stat].stat, 1 });
        else if (kind == PadHoldKind::FillOne && item) pad_belt_from(*item, mouse);
        else if (!shelf) {
            const auto click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                                   { inv_open, stash_open, cube_open, belt_open, character.expansion }, mouse.x, mouse.y);
            if (click.cmd) send(*click.cmd);
        }
        return;
    }
    if (step != hold_confirm::Step::Act) return;
    if (stat >= 0) {
        static constexpr std::array<std::string_view, 4> kNames{ "Strength", "Dexterity", "Vitality", "Energy" };
        const int points = int(character.stats.get(d2d::d2s::kStatPts));
        pad_items.ask = PadAsk{ "Put all " + std::to_string(points) + " points in " + std::string(kNames[std::size_t(stat)]) + "?", { cmd::StatPoint{ kStatButtons[stat].stat, points } } };
    }
    else if (context == kSellHeld) send(cmd::Sell{ held->id });
    else if (context == kSellMarked) {
        for (const int id : pad_items.marked) send(cmd::Sell{ id });
        if (box->item >= 0 && std::ranges::contains(pad_items.marked, box->item)) pad_leaves(*box, mouse);
        pad_items.marked.clear();
    }
    else if (!item) return;
    else if (kind == PadHoldKind::Sell) {
        pad_leaves(*box, mouse);
        send(cmd::Sell{ item->id });
    }
    else if (kind == PadHoldKind::Equip) {
        if (choice.slot >= 0) {
            pad_leaves(*box, mouse);
            pad_carry(item->id, cmd::ToCursor{ item->id }, cmd::ToBody{ choice.slot }, choice.replaces >= 0);
        }
        else pad_say(choice.no_room ? "No room in the bag for what you'd take off" : item->identified ? "You can't wear this yet" : "Identify this first");
    }
    else if (kind == PadHoldKind::Fill || kind == PadHoldKind::FillOne) {
        auto trial = character.items;
        const int count = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
        std::vector<int> moved;
        const auto try_item = [&](int carried_id) {
            if (d2d::rules::auto_belt(scene->rules, trial, carried_id, count)) moved.push_back(carried_id);
        };
        try_item(item->id);
        if (kind == PadHoldKind::Fill)
            for (const auto& carried : character.items)
                if (carried.id != item->id && (potion_code(carried.code) || scene->rules.potions.contains(carried.code))) try_item(carried.id);
        if (moved.empty()) pad_say("No room in the belt");
        for (const int carried_id : moved) send(cmd::AutoBelt{ carried_id });
    }
}

// The bar's prompts for the confirm and Use buttons at `box`.
auto ClientSession::pad_fill_bar(const pad::SnapBox* box, const d2d::d2s::Item* item, const PadHoldQuery& query, const EquipChoice& choice, int stat, bool shelf,
                                 bool sells_marked, const Mouse& mouse) -> void {
    auto& bar = pad_items.bar;
    const auto label = [&](pad::Action action) { return pad::glyph(pad_config.bindings, action); };
    const auto confirm = label(pad::Action::Primary) + " ";
    if (pad_items.ask) {
        bar.push_back(confirm + "Yes");
        bar.push_back(label(pad::Action::Back) + " No");
        return;
    }
    if (gold_box) {
        bar.push_back(pad::glyph(pad::Button::DpadUp) + pad::glyph(pad::Button::DpadDown) + " Amount");
        bar.push_back(label(pad::Action::TabNext) + " All");
        bar.push_back(confirm + (box ? box->name : "OK"));
        bar.push_back(label(pad::Action::Back) + " Cancel");
        return;
    }
    if (identify_with >= 0) {
        bar.push_back(identify_prompt(pad_config.bindings, item && item->id != identify_with && !item->identified));
        return;
    }
    if (pad_items.belting.item >= 0) {
        bar.push_back(pad::glyph(pad::Button::DpadLeft) + pad::glyph(pad::Button::DpadRight) + " Slot");
        bar.push_back(confirm + (box && box->item >= 0 ? "Swap" : "Put here"));
        bar.push_back(label(pad::Action::Back) + " Back to bag");
        return;
    }
    if (!box) return;
    if (!box->name.empty()) {
        bar.push_back(confirm + box->name);
        if (stat >= 0) bar.push_back(pad::hold_glyph(pad::Button::South) + " Spend all");
        return;
    }
    if (held) {
        if (shelf) bar.push_back(pad::hold_glyph(pad::Button::South) + " Sell");
        else if (!(query.shop && box->side == pad::SnapSide::Left)) bar.push_back(confirm + (box->side == pad::SnapSide::Body ? "Wear" : "Put down"));
        return;
    }
    const auto* shown = pad_item(*box, mouse);
    if (!shown || query.imbue) return;
    if (query.shop && query.store_mode == 3) { bar.push_back(confirm + "Repair"); return; }
    if (query.shop && box->side == pad::SnapSide::Left) return;       // the shop's: Buy is the side button's
    bar.push_back(confirm + "Pick up");
    if (sells_marked) {
        long long gold = 0;
        for (const int id : pad_items.marked)
            if (const auto* marked = by_id(character.items, id)) gold += d2d::rules::item_price(scene->rules, *marked, store.npc_id, true, store.header, 0);
        bar.push_back(pad::hold_glyph(pad::Button::South) + " Sell " + std::to_string(pad_items.marked.size()) + " marked for " + std::to_string(gold) + " gold");
    }
    else if (pad_hold_kind(query) == PadHoldKind::Sell) bar.push_back(pad::hold_glyph(pad::Button::South) + " Sell");
    else if (pad_hold_kind(query) == PadHoldKind::Fill) {
        bar.push_back(pad::hold_glyph(pad::Button::South) + " Fill belt");
        bar.push_back(pad::glyph(pad::Button::RightTrigger) + " Pick slot");
        bar.push_back(pad::hold_glyph(pad::Button::RightTrigger) + " Belt");
    }
    else if (choice.slot >= 0) bar.push_back(pad::hold_glyph(pad::Button::South) + " Equip");
    if (item)
        if (const auto use = item_use(*item); !use.label.empty())
            bar.push_back((use.kind == ItemUseKind::None ? "" : label(pad::Action::UseItem) + " ") + std::string(use.label));
}

auto ClientSession::pad_bar_text() const -> std::string {
    std::string text = pad_items.ask ? pad_items.ask->text : "";
    for (const auto& prompt : pad_items.bar) text += (text.empty() ? "" : "    ") + prompt;
    return text;
}

// An NPC's menu has its buttons on its lines (pad_answer).
// The other screens have them along the foot.
auto ClientSession::draw_pad_menus(const Canvas& framebuffer) const -> void {
    if (!scene || controls.open || help.open || gold_box || skillbar.picking) return;
    const std::string choose = pad::glyph(pad_config.bindings, pad::Action::Primary), back = pad::glyph(pad_config.bindings, pad::Action::Back);
    if (npc_menu.npc >= 0) {
        const int last = int(npc_menu.lines.size()) - 1;
        const auto answers = pad::choice_buttons(pad_config.bindings);
        int base = npc_menu.y, place = 0;
        for (int index = 0; index <= last; ++index) {
            const auto& line = npc_menu.lines[std::size_t(index)];
            base += line.height;
            const int top = base - 14;                                  // the line's letters stand on its foot
            const auto beside = [&](const std::string& button, int left) {
                darken_box(framebuffer, left - 2, top - 1, prompt_width(*scene, button, 0) + 4, prompt_height(0) + 2, 1);
                draw_prompt(framebuffer, *scene, left, top, button, kPromptGold, {}, 0);
            };
            if (line.header || npc_menu.list) continue;
            // Its own button before it, always the same for its place; the confirm button after the lit one.
            const bool closes = index == last && line.action == NpcMenuState::kClose;
            const std::string own = closes ? back : place < int(answers.size()) ? pad::glyph(answers[std::size_t(place)]) : std::string{};
            if (!closes) ++place;
            if (!own.empty()) beside(own, npc_menu.x - prompt_width(*scene, own, 0) - 4);
            if (index == npc_menu.selected) beside(choose, npc_menu.x + npc_menu.box_width + 4);
        }
        if (npc_menu.list) draw_prompt_plate(framebuffer, *scene, npc_menu.x + npc_menu.box_width / 2, npc_menu.y + npc_menu.box_height + 6, choose + " Hire        " + back + " Close");
        return;
    }
    std::string words;
    if (speech.npc >= 0) words = back + " Close";
    else if (game_menu.open) words = choose + " Select        " + back + " Back";
    else if (waypoint.open) words = choose + " Travel        " + back + " Close";
    else if (tree_open) words = choose + " Learn        " + back + " Close";
    else if (party.open) words = choose + " Select        " + pad::glyph(pad_config.bindings, pad::Action::DropItem) + " Chat        " + back + " Close";
    else if (quest_log.open) words = choose + " Select        " + back + " Close";
    if (!words.empty()) draw_prompt_plate(framebuffer, *scene, ui_width() / 2, ui_height() - (ui_height() >= 600 ? 0x4a : 0x26) - prompt_height() - 6, words);
}

auto ClientSession::draw_pad_hint(const Canvas& framebuffer) -> void {
    const auto screen = [&] {
        if (!scene || !pad_playing || pad_config.hints != 0 || view.dead || pad_items.ask || controls.open || help.open || game_menu.open || chat_typing || looting()) return pad::Hint::None;
        if (skillbar.picking == 3) return pad::Hint::Skills;
        if (pad_field()) {                                           // one after another
            for (const auto hint : { pad::Hint::Field, pad::Hint::Buttons, pad::Hint::Lock })
                if (!pad::seen(pad_config.hints_seen, hint)) return hint;
            return pad::chat_chord(pad_config.bindings) ? pad::Hint::Chat : pad::Hint::None;
        }
        switch (pad_screen()) {
            case kPadStore: return pad_repairs() && !pad::seen(pad_config.hints_seen, pad::Hint::RepairShop) ? pad::Hint::RepairShop : pad::Hint::Shop;
            case kPadStash: return pad::Hint::Stash;
            case kPadBag:   return pad::Hint::Bag;
            default:        return pad::Hint::None;
        }
    }();
    if (const auto done = pad_hint.step(screen, pad_config.hints_seen, now_ms); done != pad::Hint::None) {
        pad_config.hints_seen = pad::see(pad_config.hints_seen, done);
        if (!cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, { { "pad_hints_seen", std::to_string(pad_config.hints_seen) } })) d2d::log::warn("d2d.cfg: pad_hints_seen not saved");
    }
    if (pad_hint.showing != pad::Hint::None)
        draw_prompt_plate(framebuffer, *scene, ui_width() / 2, pad_hint.showing == pad::Hint::Skills ? 8 : 40, pad::hint_text(pad_config.bindings, pad_hint.showing), kPromptFrame);
}

// The shoulders' row, on the shops' own stone tabs: the open screen's lit, larger and lower than the rest.
auto ClientSession::draw_pad_tabs(const Canvas& framebuffer) const -> void {
    const int active = pad_panel();
    if (!scene || active < 0) return;
    constexpr int kTabWidth = 79, kTabHeight = 26, kDrop = 4;
    std::vector<PadTab> tabs;
    for (const auto& tab : kPadTabs)
        if (pad_panel_there(tab.panel)) tabs.push_back(tab);
    const int count = int(tabs.size()), left = (ui_width() - count * kTabWidth) / 2;
    const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const std::string previous = pad::glyph(pad_config.bindings, pad::Action::TabPrev), next = pad::glyph(pad_config.bindings, pad::Action::TabNext);
    const int size = fitting_size(*scene, previous, left - 6, kTabHeight);
    const int button_width = prompt_width(*scene, previous, size), button_top = (kTabHeight - prompt_height(size)) / 2;
    darken_box(framebuffer, left - button_width - 10, 0, count * kTabWidth + 2 * (button_width + 10), kTabHeight + 1, 1);
    for (int index = 0; index < count; ++index) {
        const auto& tab = tabs[std::size_t(index)];
        const bool open = tab.panel == active;
        const int tab_left = left + index * kTabWidth, foot = kTabHeight + (open ? kDrop : 0);
        const auto art = std::uint32_t((index % 4) + (open ? 0 : 4));
        if (art < scene->store_tabs.frames_per_direction()) {
            const auto& frame = scene->store_tabs.frame(0, art);
            blit_sprite(framebuffer, frame, pal, tab_left, foot - int(frame.height));
        }
        if (!open) darken_box(framebuffer, tab_left, 0, kTabWidth, foot, 2);
        draw_prompt_within(framebuffer, *scene, { tab_left + 4, open ? 1 : 0, kTabWidth - 8, foot }, tab.name, open ? kPromptFrame : std::array<std::uint8_t, 3>{ 150, 140, 116 });
    }
    draw_prompt(framebuffer, *scene, left - button_width - 5, button_top, previous, kPromptGold, {}, size);
    draw_prompt(framebuffer, *scene, left + count * kTabWidth + 5, button_top, next, kPromptGold, {}, size);
    if (held || identify_with >= 0 || use_item.open())
        draw_prompt_plate(framebuffer, *scene, ui_width() / 2, kTabHeight + kDrop + 6, "Finish with the item first to change screens");
}

// The frame round the box under the cursor, the marks on items to sell, the
// descriptions and the action bar: over every panel.
auto ClientSession::draw_pad_items(const Canvas& framebuffer, const Mouse& mouse, const KeptHover& tip) const -> void {
    if (!scene || !pad_playing || controls.open || game_menu.open || help.open) return;
    const auto boxes = pad_boxes();
    for (const auto& box : boxes)
        if (box.item >= 0 && std::ranges::contains(pad_items.marked, box.item)) {
            draw_frame(framebuffer, box.x + 1, box.y + 1, box.width - 2, box.height - 2, kPromptRed);
            const int size = fitting_size(*scene, "Sell", box.width - 4, 22);
            draw_prompt(framebuffer, *scene, box.x + 3, box.y + box.height - prompt_height(size) - 1, "Sell", kPromptRed, {}, size);
        }
    const int under = pad::box_at(boxes, mouse.x, mouse.y);
    if (under >= 0) {                                               // a button lights with the frame round it; an item's frame is inside its box
        const auto& box = boxes[std::size_t(under)];
        if (box.button) draw_menu_light(framebuffer, { box.x, box.y, box.width, box.height });
        else draw_frame(framebuffer, box.x, box.y, box.width, box.height, kPromptFrame);
    }
    if (pad_screen() == kPadNone && !gold_box) return;              // draw() showed any description itself
    draw_pad_tips(framebuffer, mouse.x, tip, under >= 0 && !held ? pad_item(boxes[std::size_t(under)], mouse) : nullptr);
    // Its foot: on the panels' lower border; at 640x480, which has none, under their buttons and gold.
    const int foot = ui_height() - (ui_height() >= 600 ? 0x4a : 0x26);
    draw_prompt_bar(framebuffer, *scene, foot, pad_items.bar, pad_items.ring);
    if (pad_items.ask) {                                             // the question in the middle, its answers under it
        const auto label = [&](pad::Action action) { return pad::glyph(pad_config.bindings, action); };
        const std::string answers = label(pad::Action::Primary) + " Yes        " + label(pad::Action::Back) + " No";
        const int width = std::max(prompt_width(*scene, pad_items.ask->text), prompt_width(*scene, answers)) + 48, height = 2 * prompt_height() + 40;
        const int left = (ui_width() - width) / 2, top = ui_height() / 2 - height;
        darken_box(framebuffer, left, top, width, height, 1);
        darken_box(framebuffer, left, top, width, height, 1);
        draw_frame(framebuffer, left, top, width, height, kPromptGold);
        draw_prompt(framebuffer, *scene, (ui_width() - prompt_width(*scene, pad_items.ask->text)) / 2, top + 13, pad_items.ask->text, kPromptFrame);
        draw_prompt(framebuffer, *scene, (ui_width() - prompt_width(*scene, answers)) / 2, top + 26 + prompt_height(), answers);
    }
    if (now_ms < pad_items.note_until) draw_prompt_plate(framebuffer, *scene, ui_width() / 2, foot - prompt_height() * 3 - 12, pad_items.note, kPromptRed);
}

// The description on the half of the screen the item isn't on, its top always
// at the same height; with Compare on, the worn item's to its left.
auto ClientSession::draw_pad_tips(const Canvas& framebuffer, int mouse_x, const KeptHover& tip, const d2d::d2s::Item* item) const -> void {
    if (tip.lines.empty()) return;
    static constexpr int kTop = 40, kGap = 6;
    std::vector<TextLine> worn_lines;
    if (item && pad_items.compare > 0 && item->location != places::kEquipped) {
        const auto worn = worn_beside(scene->rules, character.items, *item);
        const auto* beside = worn.empty() ? nullptr : by_id(character.items, worn[std::min(std::size_t(pad_items.compare), worn.size()) - 1]);
        if (beside) {
            const auto wearer = d2d::game::wearer(*scene, std::max(character.character_class, 0), character.items, character.stats);
            worn_lines = item_lines(*scene, *beside, wearer.lvl, &wearer, &character.items);
            worn_lines.insert(worn_lines.begin(), TextLine{ "You are wearing:", 4 });
        }
    }
    const auto [width, height] = hover_text_size(*scene, tip.lines);
    const auto [worn_width, worn_height] = worn_lines.empty() ? std::pair{ 0, 0 } : hover_text_size(*scene, worn_lines);
    const int half = ui_width() / 2, half_left = mouse_x >= half ? 0 : half;
    // Above the action bar's two rows, on its half.
    const int room = ui_height() - 0x4a - 2 * (prompt_height() + 4) - kTop;
    const auto fit = pad::fit_tips(pad::text_scale(pad_config.text_size), half, room, { width, height }, { worn_width, worn_height }, kGap);
    const auto put = [&](const std::vector<TextLine>& lines, int left, int top, int size_x, int size_y) {
        if (fit.scale <= 1.f) {
            darken_box(framebuffer, left, top, size_x, size_y);          // over a panel's own words
            draw_hover_text(framebuffer, *scene, lines, left + size_x / 2, left + size_x / 2, top, top + size_y);
            return;
        }
        darken_box(framebuffer, left, top, int(float(size_x) * fit.scale), int(float(size_y) * fit.scale));
        draw_enlarged(framebuffer, { half - size_x / 2, 0, size_x, size_y }, left, top, fit.scale,
                      [&](const Canvas& buffer) { draw_hover_text(buffer, *scene, lines, half, half, 0, size_y); });
    };
    const auto large = [&](int size) { return int(float(size) * fit.scale); };
    if (worn_lines.empty()) { put(tip.lines, half_left + (half - large(width)) / 2, kTop, width, height); return; }
    if (fit.scale > 1.f && fit.stacked) {
        put(worn_lines, half_left + (half - large(worn_width)) / 2, kTop, worn_width, worn_height);
        put(tip.lines, half_left + (half - large(width)) / 2, kTop + large(worn_height + kGap), width, height);
        return;
    }
    if (fit.scale > 1.f) {
        const int left = half_left + (half - large(worn_width + kGap + width)) / 2;
        put(worn_lines, left, kTop, worn_width, worn_height);
        put(tip.lines, left + large(worn_width + kGap), kTop, width, height);
        return;
    }
    const int both = worn_width + kGap + width;
    if (both > half && worn_height + kGap + height <= ui_height() - 2 * kTop) {    // too wide: one above the other
        put(worn_lines, half_left + (half - worn_width) / 2, kTop, worn_width, worn_height);
        put(tip.lines, half_left + (half - width) / 2, kTop + worn_height + kGap, width, height);
        return;
    }
    const int left = std::clamp(half_left + (half - both) / 2, 0, std::max(0, ui_width() - both));
    put(worn_lines, left, kTop, worn_width, worn_height);
    put(tip.lines, left + worn_width + kGap, kTop, width, height);
}

auto ClientSession::pad_back(int mouse_x, int mouse_y) const -> bool {
        if (gold_box) return true;                                   // the gold box: B is its Cancel
        if (!scene || held || !(stash_open || cube_open)) return false;
        const auto click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                            { inv_open, stash_open, cube_open, belt_up.shown, character.expansion }, mouse_x, mouse_y);
        return !(click.cmd && std::holds_alternative<cmd::ToCursor>(*click.cmd));
    }

// A store's shoulders: the next tab with stock on it, that way round.
/**
 * Return the active panel in shoulder-navigation order, or -1 when none of those panels is open.
 */
auto ClientSession::pad_panel() const -> int {
        if (controls.open || stash_open || cube_open || store.npc >= 0 || waypoint.open || npc_menu.npc >= 0 || speech.npc >= 0 || skillbar.picking) return -1;
        if (game_menu.open) return kPadGameMenu;
        if (help.open) return 7;
        if (hireling.open) return 6;
        if (tree_open) return 4;
        if (inv_open) return 3;
        if (char_open) return 2;
        if (quest_log.open) return 1;
        if (party.open) return 0;
        return -1;
    }

auto ClientSession::pad_panel_there(int panel) const -> bool { return panel != 6 || (character.expansion && view.merc_sheet); }

auto ClientSession::open_pad_panel(int panel) -> void {
        if (!pad_panel_there(panel)) panel = kPadFirstPanel;
        if (game_menu.open) close_game_menu();
        if (help.open) toggle_help();
        inv_open = char_open = tree_open = quest_log.open = party.open = hireling.open = false;
        inv_close_down = char_close_down = tree_close_down = false;
        if (panel == 0) party.open = true;
        if (panel == 1) toggle_quest_log();
        if (panel == 2) char_open = true;
        if (panel == 3) inv_open = true;
        if (panel == 4) tree_open = true;
        if (panel == 6) hireling.open = inv_open = true;       // its gear beside the bag
        if (panel == 7) toggle_help();
        if (panel == kPadGameMenu) open_game_menu();
        sync_panel_cam();
    }

/**
 * Cycle open gameplay panels with the shoulder inputs, preserving classic/store tab behavior.
 * Refuse a panel switch while item, identification, imbue or gold transactions are pending.
 */
auto ClientSession::pad_tab(int step) -> void {
        if (store.npc < 0) {
            const int current = pad_panel();
            if (current < 0 || held || identify_with >= 0 || use_item.open() || gold_box) return;
            // Left to right; the mercenary's screen is there only with a mercenary.
            const int count = int(std::size(kPadTabs));
            int tab = int(std::ranges::find(kPadTabs, current, &PadTab::panel) - std::begin(kPadTabs));
            do tab = (tab + (step > 0 ? 1 : count - 1)) % count;
            while (!pad_panel_there(kPadTabs[tab].panel));
            open_pad_panel(kPadTabs[tab].panel);
            return;
        }
        for (int i = 1; i < 4; ++i)
            if (const int tab = ((store.tab + step * i) % 4 + 4) % 4; !store.tabs[std::size_t(tab)].empty()) { store.tab = tab; return; }
    }

}  // namespace d2d::client
