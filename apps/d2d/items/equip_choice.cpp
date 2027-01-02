// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for items/equip_choice.hpp.
#include "items/equip_choice.hpp"

#include <d2s_items.hpp>
#include <item_price.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <optional>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

namespace body = d2d::d2s::body_location;

// The item type's body slots (ItemTypes' BodyLoc1 / 2); a shield's off hand first.
std::vector<int> slots_of(const d2d::rules::Tables& tables, const d2d::d2s::Item& item) {
    const auto info = tables.item_info.find(item.code);
    if (info == tables.item_info.end()) return {};
    const auto type = tables.types.find(info->second.type);
    if (type == tables.types.end()) return {};
    std::vector<int> slots;
    for (const int slot : type->second.body)
        if (slot != 0 && std::ranges::find(slots, slot) == slots.end()) slots.push_back(slot);
    if (slots.size() == 2 && d2d::rules::type_is(tables, info->second.type, "shld")) slots = { body::kLeftArm, body::kRightArm };
    return slots;
}

const d2d::d2s::Item* worn_in(const std::vector<d2d::d2s::Item>& items, int slot) {
    const auto found = std::ranges::find_if(items, [&](const auto& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot; });
    return found == items.end() ? nullptr : &*found;
}

}  // namespace

std::vector<int> worn_beside(const d2d::rules::Tables& tables, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Item& item) {
    std::vector<int> worn;
    for (const int slot : slots_of(tables, item))
        if (const auto* there = worn_in(items, slot); there && there->id != item.id) worn.push_back(there->id);
    return worn;
}

// Tried on a copy with the game's own rule (rules::equip), so
// two-handed weapons, bows with arrows and a barbarian's second weapon come
// out as a click on that slot would.
WearTry wear_try(const d2d::rules::Tables& tables, const std::vector<d2d::d2s::Item>& items, int id, int slot, const d2d::rules::Wearer& wearer,
                 int required_level, int cols, int rows) {
    constexpr int kToSwitch = body::kRightArmSwitch - body::kRightArm;
    const auto carried = std::ranges::find(items, id, &d2d::d2s::Item::id);
    if (carried == items.end()) return {};
    WearTry out;
    auto trial = items;
    std::optional<d2d::d2s::Item> hand = *carried;
    std::erase_if(trial, [&](const auto& item) { return item.id == id; });
    if (slot >= body::kRightArmSwitch) {
        for (auto& item : trial) {
            if (item.location != d2d::d2s::item_location::kEquipped) continue;
            if (item.slot == body::kRightArm || item.slot == body::kLeftArm) item.slot += kToSwitch;
            else if (item.slot >= body::kRightArmSwitch) item.slot -= kToSwitch;
        }
        slot -= kToSwitch;
    }
    const auto worn = [](const auto& item) { return item.location == d2d::d2s::item_location::kEquipped; };
    const auto worn_count = std::ranges::count_if(trial, worn);
    if (!d2d::rules::equip(tables, trial, hand, slot, wearer, required_level, cols, rows)) {
        // Refused for room: the other hand's item has nowhere to go (equip's code 7).
        out.no_room = d2d::rules::can_wear(tables, *carried, slot, wearer, required_level);
        return out;
    }
    if (hand) {
        std::vector<const d2d::d2s::Item*> placed;
        for (const auto& item : trial)
            if (item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kInventory) placed.push_back(&item);
        const auto [width, height] = d2d::rules::item_size(tables, hand->code);
        if (d2d::rules::free_spot(tables, placed, cols, rows, width, height, true).first < 0) { out.no_room = true; return out; }
        out.into_hand = hand->id;
    }
    out.fits = true;
    const bool joined = std::ranges::find(trial, id, &d2d::d2s::Item::id) == trial.end();   // a stack, onto the one worn
    out.came_off = joined ? 0 : int(worn_count) + 1 - int(std::ranges::count_if(trial, worn));
    return out;
}

EquipChoice equip_choice(const d2d::rules::Tables& tables, const std::vector<d2d::d2s::Item>& items, int id, const d2d::rules::Wearer& wearer,
                         int required_level, int cols, int rows, int compared) {
    EquipChoice choice;
    const auto carried = std::ranges::find(items, id, &d2d::d2s::Item::id);
    if (carried == items.end() || carried->location == d2d::d2s::item_location::kEquipped) return choice;
    int best_rank = 0;
    for (const int slot : slots_of(tables, *carried)) {
        choice.wearable = true;
        const auto* before = worn_in(items, slot);
        const int there = before ? before->id : -1;
        const auto tried = wear_try(tables, items, id, slot, wearer, required_level, cols, rows);
        if (!tried.fits) { choice.no_room = choice.no_room || tried.no_room; continue; }
        const int rank = tried.came_off == 0 && there < 0 ? 6 : (tried.came_off <= 1 ? 2 : 0) + (there >= 0 && there == compared ? 3 : 1);
        if (choice.slot >= 0 && rank <= best_rank) continue;
        best_rank = rank;
        choice.slot = slot;
        choice.replaces = tried.into_hand;
    }
    if (choice.slot >= 0) choice.no_room = false;
    return choice;
}

}  // namespace d2d::client
