// SPDX-License-Identifier: GPL-3.0-or-later
#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/loot_chooser.hpp"
#include "input/loot_radial.hpp"
#include "input/pad_glyph.hpp"
#include "input/touch/input.hpp"
#include "items/loot_rank.hpp"
#include "panels/pad_prompt.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "session.hpp"
#include "skills/pad.hpp"
#include <colour_text.hpp>
#include <d2s_items.hpp>
#include <font.hpp>
#include <items/inventory.hpp>
#include <items/item_text.hpp>
#include <items/loot.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// How far an item on the open wheel may be, in tiles: twice the reach that
// lists them, as fetching one walks the character off its spot.
constexpr float kLootListReach = 7.f;

auto ClientSession::loot_choices(const PadPlayer& player_pad, const UnitState& unit, bool for_touch) const -> std::vector<LootChoice> {
    std::vector<LootChoice> choices;
    std::unordered_map<int, int> ranks;
    for (const auto& item : view.ground) {
        const std::array<pad::Candidate, 1> candidate{ pad::Candidate{ item.id, item.x, item.y } };
        if (pad::pick_target(unit.x, unit.y, player_pad.face_x, player_pad.face_y, candidate, -1, for_touch ? pad::Aim{ 3.5f, 3.5f, -.2f } : pad::use_aim(3.5f)) >= 0)
            choices.push_back({ item.id, item.label, item.rgb });
        if (scene) ranks[item.id] = loot_rank(scene->rules, item.item.code, shown_quality(item.rgb), item.gold > 0);
    }
    if (!for_touch) std::ranges::stable_sort(choices, std::greater{}, [&](const LootChoice& choice) { return ranks[choice.id]; });
    return choices;
}

auto ClientSession::open_loot_chooser(const PadPlayer& player_pad, const UnitState& unit, bool for_touch) -> bool {
    auto choices = loot_choices(player_pad, unit, for_touch);
    if (choices.size() < 2) return false;
    loot_chooser.start(std::move(choices), for_touch);
    touch_input.clear();
    touch_ground_finger = -1;
    touch_fingers = 0;
    pad.teleport.clear();
    return true;
}

void ClientSession::commit_loot(int item_id) {
    const auto found = std::ranges::find(view.ground, item_id, &Loot::GroundItem::id);
    const auto& unit = view.player;
    if (found != view.ground.end() && pad_field() && !view.dead) {
        const std::array<pad::Candidate, 1> candidate{ pad::Candidate{ found->id, found->x, found->y } };
        if (pad::pick_target(unit.x, unit.y, touch_player.face_x, touch_player.face_y, candidate, -1, pad::Aim{ 3.5f, 3.5f, -.2f }) >= 0)
            send(cmd::Pickup{ item_id });
    }
    loot_chooser.clear();
}

// Loot::take's own ask, on a copy of what's carried; gold, whether the purse is full or the party may share the pile.
bool ClientSession::bag_takes(int ground_id) const {
    const auto found = std::ranges::find(view.ground, ground_id, &Loot::GroundItem::id);
    if (!scene || found == view.ground.end()) return true;
    if (found->item.code == "gld") return character.stats.get(d2d::d2s::kGold) < character.stats.get(d2d::d2s::kLevel) * 10000 || !party_rows().empty();
    const int save_cls = std::max(character.character_class, 0);
    const auto& grid = scene->layouts().inv_layout[std::size_t(save_cls)];
    const int boxes = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
    const auto worn_by = d2d::game::wearer(*scene, save_cls, character.items, character.stats);
    auto carried = character.items;
    auto item = found->item;
    return d2d::rules::pick_up(scene->rules, carried, item, grid.cols ? grid.cols : 10, grid.rows ? grid.rows : 4, boxes, &worn_by,
                               d2d::game::required_level(*scene, item, save_cls)) != d2d::rules::Pickup::kNoRoom;
}

void ClientSession::loot_pad_event(const pad::Actions& actions) {
    if (!looting()) return;
    if (!pad_field() || view.dead || actions.loot_cancel || actions.cancel || std::ranges::find(actions.keys, pad::Key::Escape) != actions.keys.end()) {
        loot_chooser.clear();
        return;
    }
    if (!actions.move_active) loot_chooser.may_walk = true;
    else if (loot_chooser.may_walk && !actions.skill_busy) {      // off he goes, with nothing to let go of first
        loot_chooser.clear();
        static_cast<void>(loot_chooser.take_controller_close());
        return;
    }
    const auto away = [&](int id) {
        const auto found = std::ranges::find(view.ground, id, &Loot::GroundItem::id);
        return found == view.ground.end() ? -1.f : std::hypot(found->x - view.player.x, found->y - view.player.y);
    };
    loot_chooser.keep([&](int id) { const float tiles = away(id); return tiles >= 0.f && tiles <= kLootListReach; });
    if (!loot_chooser.open) return;
    auto& wheel = loot_chooser.radial;
    if (actions.loot_page) wheel.change_page(actions.loot_page);
    if (actions.loot_step) wheel.step(actions.loot_step);
    wheel.aim(actions.aim_x * actions.aim_magnitude, actions.aim_y * actions.aim_magnitude);
    if (actions.loot_take) wheel.take();
    else if (actions.loot_all) wheel.take_all([&](int id) { return bag_takes(id); });
    // One at a time: a second pick-up's walk would replace the first's.
    constexpr std::uint32_t kWalkMs = 3000, kAtItMs = 700;
    constexpr float kAtIt = 1.5f;                                 // tiles
    if (loot_chooser.asked >= 0 && loot_chooser.asked == wheel.next()) {
        if (const float tiles = away(loot_chooser.asked); tiles < loot_chooser.asked_away - .1f) {      // on the way: a slow walk isn't a refusal
            loot_chooser.asked_away = tiles;
            loot_chooser.asked_until = std::max(loot_chooser.asked_until, now_ms + kAtItMs);
        }
        if (now_ms <= loot_chooser.asked_until) return;
        wheel.refuse(loot_chooser.asked);                         // still lying there
    }
    loot_chooser.asked = wheel.next();
    if (loot_chooser.asked < 0) return;
    send(cmd::Pickup{ loot_chooser.asked });
    loot_chooser.asked_away = away(loot_chooser.asked);
    loot_chooser.asked_until = now_ms + (loot_chooser.asked_away <= kAtIt ? kAtItMs : kWalkMs);
}

namespace {

// The name as the wheel says it: its quality in words first, for eyes that can't tell the colours apart.
[[nodiscard]] std::string wheel_name(const Loot::GroundItem& item, const LootChoice& choice, const d2d::rules::Tables& tables) {
    std::string name = choice.name.empty() ? "Item" : d2d::tbl::plain_text(choice.name);
    std::ranges::replace(name, '\n', ' ');
    const auto info = tables.item_info.find(item.item.code);
    if (info != tables.item_info.end() && info->second.type == "rune") return name;
    switch (shown_quality(choice.rgb)) {
        case 4: return "Magic " + name;
        case 5: return "Set " + name;
        case 6: return "Rare " + name;
        case 7: return shown_unique(tables, item.item.code, choice.rgb) ? "Unique " + name : name;
        case 8: return "Crafted " + name;
        default: return name;
    }
}

// A slot's edge: a plain item's as the skill tray's, else its colour, under the lit one's light.
[[nodiscard]] std::array<std::uint8_t, 3> slot_edge(const std::array<std::uint8_t, 3>& rgb) {
    if (shown_quality(rgb) == 2) return { 74, 64, 42 };
    return { std::uint8_t(rgb[0] * 2 / 3), std::uint8_t(rgb[1] * 2 / 3), std::uint8_t(rgb[2] * 2 / 3) };
}

}  // namespace

// The skill wheel's ring, with the items' pictures on it.
void ClientSession::draw_loot_wheel(std::vector<std::uint8_t>& framebuffer) const {
    const auto& wheel = loot_chooser.radial;
    const auto& palette = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const auto place = wheel_place(fb_width(framebuffer));
    const int count = int(wheel.page_size());
    draw_wheel_ring(framebuffer, *scene, place.centre_x, place.centre_y, place.inner, place.outer, count, wheel.selected_sector());
    for (int sector = 0; sector < count; ++sector) {
        const auto index = wheel.page() * loot_radial::kSectorsPerPage + std::size_t(sector);
        const auto& choice = loot_chooser.choices[index];
        const auto found = std::ranges::find(view.ground, choice.id, &Loot::GroundItem::id);
        if (wheel.state(index) == loot_radial::State::Gone || found == view.ground.end()) continue;
        const float angle = skillpad::wedge_center(sector, count);
        const int left = place.centre_x + int(std::lround(std::cos(angle) * float(place.ring))) - kWheelIcon / 2;
        const int top = place.centre_y + int(std::lround(std::sin(angle) * float(place.ring))) - kWheelIcon / 2;
        const bool coming = wheel.state(index) == loot_radial::State::Asked;
        darken_box(framebuffer, left, top, kWheelIcon, kWheelIcon, 1);
        if (const auto* sprite = scene->item_sprite(found->item); sprite && sprite->frames_per_direction() > 0)
            draw_fitted(framebuffer, sprite->frame(0, 0), scene->item_pal(found->item, palette), { left + 3, top + 3, kWheelIcon - 6, kWheelIcon - 6 }, coming ? 2 : 4);
        if (sector == wheel.selected_sector()) draw_frame(framebuffer, left - 2, top - 2, kWheelIcon + 4, kWheelIcon + 4, kPromptFrame);
        else draw_frame(framebuffer, left, top, kWheelIcon, kWheelIcon, slot_edge(choice.rgb));
    }
    const auto lit = std::ranges::find(loot_chooser.choices, wheel.selected_id(), &LootChoice::id);
    const auto lying = std::ranges::find(view.ground, wheel.selected_id(), &Loot::GroundItem::id);
    if (lit != loot_chooser.choices.end() && lying != view.ground.end()) {
        const int name_top = place.centre_y + place.inner - prompt_height() / 2 - 10;
        draw_prompt_plate(framebuffer, *scene, place.centre_x, name_top, wheel_name(*lying, *lit, scene->rules), lit->rgb);
        if (!bag_takes(lit->id)) draw_prompt_plate(framebuffer, *scene, place.centre_x, name_top - prompt_height() - 8, "No room", kPromptRed);
    }
    const auto confirm = pad_config.swap_confirm ? pad::Button::East : pad::Button::South, back = pad_config.swap_confirm ? pad::Button::South : pad::Button::East;
    const std::string pages = wheel.page_count() < 2 ? "" : "    " + pad::glyph(pad::Button::DpadUp) + " " + pad::glyph(pad::Button::DpadDown)
        + " Page " + std::to_string(wheel.page() + 1) + " of " + std::to_string(wheel.page_count());
    constexpr int kBar = 60;                            // the panel at the foot; no skill buttons over it now
    draw_wheel_prompts(framebuffer, *scene, place, ui_height() - kBar,
                       { pad::glyph(confirm) + " Pick up    " + pad::glyph(pad::Button::West) + " Take all    " + pad::glyph(back) + " Close",
                         pad::tilt_glyph(pad_config.swap_sticks ? pad::Button::LeftStick : pad::Button::RightStick) + " Choose" + pages });
}

void ClientSession::draw_loot(std::vector<std::uint8_t>& framebuffer) {
    if (!loot_chooser.open || !scene) return;
    if (last_device == touch::LastDevice::MouseKeyboard || !pad_field() || view.dead) { loot_chooser.clear(); return; }
    if (!loot_chooser.touch) { draw_loot_wheel(framebuffer); return; }
    const int width = fb_width(framebuffer), height = ui_height();
    const auto& font = scene->font_small;
    const auto& palette = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const auto rect = [&](int x, int y, int rect_width, int rect_height) {
        for (int pixel_y = std::max(0, y); pixel_y < std::min(height, y + rect_height); ++pixel_y)
            for (int pixel_x = std::max(0, x); pixel_x < std::min(width, x + rect_width); ++pixel_x) {
                auto* pixel = &framebuffer[(std::size_t(pixel_y) * std::size_t(width) + std::size_t(pixel_x)) * 4];
                const bool border = pixel_y == y || pixel_y == y + rect_height - 1 || pixel_x == x || pixel_x == x + rect_width - 1;
                if (border) { pixel[0] = 150; pixel[1] = 130; pixel[2] = 50; }
                else { pixel[0] /= 3; pixel[1] /= 3; pixel[2] /= 3; }
            }
    };
    const auto label = [&](const LootChoice& choice, int x, int y, int max_width) {
        std::string remaining = choice.name.empty() ? "Item" : choice.name;
        for (int line = 0; !remaining.empty() && line < 3; ++line) {
            std::size_t end = remaining.size();
            while (end > 1 && font.measure(remaining.substr(0, end)) > max_width) --end;
            if (end < remaining.size()) {
                const auto space = remaining.rfind(' ', end);
                if (space != std::string::npos && space > 0) end = space;
            }
            font.draw_tinted(framebuffer, width, height, palette, x, y + line * 12, remaining.substr(0, end), choice.rgb[0], choice.rgb[1], choice.rgb[2]);
            remaining.erase(0, end);
            while (!remaining.empty() && remaining.front() == ' ') remaining.erase(remaining.begin());
        }
    };
    auto box = LootChooser::list_box();
    box.x += float((width - ui_width()) / 2);
    rect(int(box.x + box.width - 70.f), int(box.y - 48.f), 70, 44);
    font.draw(framebuffer, width, height, palette, int(box.x + box.width - 64.f), int(box.y - 34.f), "Close");
    const int rows = LootChooser::list_rows();
    if (int(loot_chooser.choices.size()) > rows) font.draw(framebuffer, width, height, palette, int(box.x), int(box.y - 28.f), "Swipe to scroll");
    for (int row = 0; row < rows; ++row) {
        const auto index = loot_chooser.scroll + std::size_t(row);
        if (index >= loot_chooser.choices.size()) break;
        const int y = int(box.y) + row * 48;
        rect(int(box.x), y, int(box.width), 46);
        label(loot_chooser.choices[index], int(box.x) + 8, y + 7, int(box.width) - 16);
    }
}

} // namespace d2d::client
