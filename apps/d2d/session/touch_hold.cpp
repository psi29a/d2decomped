// SPDX-License-Identifier: GPL-3.0-or-later
// What a held finger does that a tap doesn't, and its one sign everywhere: broken marks that fill with gold clockwise from the top.
#include "session/touch_hold.hpp"

#include "input/touch/feel.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/potions.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "items/item_use.hpp"
#include "scene.hpp"

#include <d2s_items.hpp>
#include <item_gen.hpp>
#include <wear.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string_view>

namespace d2d::client {

float touch_hold_share(std::uint32_t since, std::uint32_t now, std::uint32_t whole) { return std::clamp(float(now - since) / float(whole), 0.f, 1.f); }

/** What holding an item of the bag does, in a word; none where a hold does nothing. */
std::string_view ClientSession::touch_bag_hold_word(const d2d::d2s::Item& item) const {
    if (identify_with >= 0 || touch_bag.several || touch_bag.moving >= 0 || item.location != d2d::d2s::item_location::kStored || item.panel != d2d::d2s::item_panel::kInventory) return {};
    if (touch_trading()) return "Offer";
    if (use_item.open()) return item.id != use_item.item && use_item_takes(item) ? "Place" : "";
    if (store.npc >= 0) return !store.gamble && d2d::rules::sellable(scene->rules, item) ? "Sell" : "";
    if (touch_merc_up()) return touch_merc_takes(item).any() ? "Equip" : "";
    if (const auto use = item_use(item).kind; use == ItemUseKind::Portal || use == ItemUseKind::Identify) return {};
    if (d2d::rules::beltable(scene->rules, item)) return "Belt";
    return touch_bag_fits_worn(item) ? "Equip" : "";
}

/** A finger resting on an item of the bag, long enough: it's done, and the finger has nothing more in hand. */
void ClientSession::drive_touch_bag_hold() {
    auto& press = touch_bag.press;
    if (press.finger == -1 || press.dragging || press.item < 0 || wall_ms - press.since < kBagHoldMs) return;
    const auto* item = touch_bag_find(press.item);
    const auto word = item ? touch_bag_hold_word(*item) : std::string_view{};
    if (word.empty()) return;
    press.item = -1;
    touch_bag.put_down();
    touch_feel(touch::Feel::Click);
    if (word == "Sell") touch_sell(*item, false);
    else touch_bag_double_tap(*item);
}

/** The marks round the item under a resting finger, and the word for what they lead to. */
void ClientSession::draw_touch_bag_hold(const TouchPainter& paint) const {
    const auto& press = touch_bag.press;
    if (press.finger == -1 || press.dragging || press.item < 0 || wall_ms - press.since < kBagHoldShownMs) return;
    const auto* item = touch_bag_find(press.item);
    const auto word = item ? touch_bag_hold_word(*item) : std::string_view{};
    if (word.empty()) return;
    const auto box = touch_item_box(*item);
    paint.hold_frame(box, touch_hold_share(press.since, wall_ms, kBagHoldMs));
    const auto& font = scene->font;
    const float width = std::round(float(font.measure(word)) + 24.f);
    const touch::Box plate{ std::round(box.centre_x() - width * .5f), std::round(std::max(box.y - 34.f, touch::safe_inset.top + 2.f)), width, 26.f };
    paint.plate(plate, touch_colours::kEdgeGold, 1.f);
    paint.words_centred(font, plate.centre_x(), std::round(plate.centre_y() - float(font.line_height()) * .5f), word, touch_colours::kLit);
}

/** Round the mercenary's portrait while a held finger there would heal. */
void ClientSession::draw_touch_portrait_hold(const TouchPainter& paint) const {
    const auto& sheet = view.merc_sheet;
    if (merc_portrait_x < 0 || !character.expansion || net_game || !sheet || sheet->life <= 0 || sheet->life >= sheet->max_life) return;
    if (!touch::summarize_touch_potions(touch_potions()).strongest_healing_slot) return;
    const auto& hold = touch_merc_hold;
    paint.hold_frame({ touch::to_viewport_x(float(merc_portrait_x)), 13.f, 46.f, 48.f }, hold.finger == -1 || hold.activated ? 0.f : touch_hold_share(hold.started, wall_ms, kPortraitMs));
}

}  // namespace d2d::client
