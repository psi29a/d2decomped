// SPDX-License-Identifier: GPL-3.0-or-later
// item_reconcile.hpp: a joined game's own items brought back to the host's places.
#include "item_reconcile.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

// The host's ids in a stable order (the map's own isn't), so a reconcile picks the same spot each run.
std::vector<std::uint32_t> host_ids(const std::unordered_map<std::uint32_t, d2d::d2s::Item>& host) {
    std::vector<std::uint32_t> ids;
    ids.reserve(host.size());
    for (const auto& entry : host) ids.push_back(entry.first);
    std::ranges::sort(ids);
    return ids;
}

void take_place(d2d::d2s::Item& item, const d2d::d2s::Item& from) {
    item.location = from.location;
    item.panel = from.panel;
    item.column = from.column;
    item.row = from.row;
    item.slot = from.slot;
}

// The same item, as far as a host packet tells (its uid is 0 there): what it was made as and its
// stats, not its place, durability or quantity (those change in play).
bool same_item(const d2d::d2s::Item& left, const d2d::d2s::Item& right) {
    const auto same_props = [](const std::vector<d2d::d2s::ItemProp>& one, const std::vector<d2d::d2s::ItemProp>& other) {
        return std::ranges::equal(one, other, [](const d2d::d2s::ItemProp& first, const d2d::d2s::ItemProp& second) {
            return first.stat == second.stat && first.param == second.param && first.value == second.value;
        });
    };
    return left.code == right.code && left.quality == right.quality && left.ilvl == right.ilvl && left.prefix == right.prefix
        && left.suffix == right.suffix && left.rare1 == right.rare1 && left.rare2 == right.rare2 && left.affixes == right.affixes
        && left.set_id == right.set_id && left.unique_id == right.unique_id && left.runeword_id == right.runeword_id
        && left.ethereal == right.ethereal && left.sockets == right.sockets && left.picture == right.picture && same_props(left.props, right.props);
}

}  // namespace

std::uint32_t host_match(const d2d::d2s::Item& local, const std::unordered_map<std::uint32_t, d2d::d2s::Item>& host,
                         const std::vector<std::uint32_t>& taken) {
    using namespace d2d::d2s::item_location;
    for (const auto id : host_ids(host)) {
        const auto& item = host.at(id);
        if (item.code != local.code || item.location != local.location || std::ranges::contains(taken, id)) continue;
        const bool same = local.location == kStored ? item.panel == local.panel && item.column == local.column && item.row == local.row
                        : local.location == kEquipped ? item.slot == local.slot
                        : local.location == kBelt ? item.column == local.column
                        : true;                                    // the cursor holds one
        if (same) return id;
    }
    return 0;
}

// Where game.exe's client has it after the message (tools/emu/item_client_places.py runs its handlers):
// - out of a grid (0x9d action 5, FUN_004c2c80), off the body (8, FUN_004c3380) or out of the belt (0x9c action
//   0xf, FUN_004c42a0): onto the cursor, or with header flag 0x20 (FUN_006287a0, a mask test) freed. A trade's
//   hand-over is sent so: FUN_005670e0 sends each of the giver's offered items (FUN_0053d010 -> FUN_0053cef0
//   action 5, the flag set by FUN_006287b0(&flags, 0x20, 1)) and the taker gets a new one, 0x9c action 4 into
//   its bags (FUN_00560200). So is a potion drunk from the belt (FUN_00561e70). The partner's offer is copies
//   the host keeps on our page 2, so one taken back out (FUN_00567400 -> FUN_00560420) is heard as ours too.
// - onto the body over the other hand (7, FUN_004c3070): the host (FUN_00563d20) sends only the item put on; the
//   other hand's goes to the cursor untold. The table 0x4c3358 names that hand.
// - as sent: onto the body (6, FUN_004c2e90; 0x14, FUN_004c4aa0); an exchange with the hand, both items sent (9,
//   FUN_004c3920: 0x80 FUN_004c3760, 0x40 FUN_004c35f0; 0x9c's 0xd, FUN_004c40d0, FUN_004c3f60 the grid's; 0x10,
//   FUN_004c45c0, FUN_004c44d0 the belt's); a new one in the hand (0x16, FUN_004c2340; 0x9c's 0x12, FUN_004c20b0);
//   the weapon switch (0x17, FUN_004c3b00); one told again where it lies (0x9c's 0xa, FUN_004c3b30).
// ponytail: NetGame stores 0x9c's items as sent without asking here, so one used up in the belt stays till its place is taken.
void own_item_heard(std::unordered_map<std::uint32_t, d2d::d2s::Item>& host, std::vector<d2d::d2s::Item>& offered,
                    std::unordered_map<std::uint32_t, d2d::d2s::Item>& theirs, std::uint32_t id, int action, d2d::d2s::Item&& item) {
    constexpr int kOutOfGrid = 5, kOverOtherHand = 7, kOffBody = 8, kOutOfBelt = 0xf;
    if ((action == kOutOfGrid || action == kOffBody || action == kOutOfBelt) && (item.flags & 0x20) != 0) {
        host.erase(id);
        theirs.erase(id);
        std::erase_if(offered, [&](const d2d::d2s::Item& gave) { return std::uint32_t(gave.id) == id; });
        return;
    }
    using namespace d2d::d2s::item_location;
    if (action == kOutOfGrid) item.location = kCursor;
    if (action == kOverOtherHand) {
        using namespace d2d::d2s::body_location;
        const int emptied = item.slot == kRightArm || item.slot == kRightArmSwitch ? kLeftArm
                          : item.slot == kLeftArm || item.slot == kLeftArmSwitch ? kRightArm : 0;
        for (auto& entry : host)
            if (emptied != 0 && entry.second.location == kEquipped && entry.second.slot == emptied)
                entry.second.location = kCursor;
    }
    host[id] = std::move(item);
}

// The host sends each filled socket's item after the item, first to last, whenever it sends the item again too
// (item-units-verified.md), and the client puts it at the end of the item's own list (FUN_004c4990).
// ponytail: NetGame skips a 0x9d whose owner is an item, so nothing asks here yet and an item it hears has empty sockets.
bool socketed_heard(std::unordered_map<std::uint32_t, d2d::d2s::Item>& items, std::uint32_t parent, d2d::d2s::Item&& socketed) {
    const auto found = items.find(parent);
    if (found == items.end()) return false;
    found->second.socketed_items.push_back(std::move(socketed));
    return true;
}

// A swap (7, 9) or weapon-set switch (0x17, FUN_004c3980) replaces the
// item's old entry and the one in its new slot. FUN_00623d60 reports
// component 5 for the wielded throwing weapon and 6 for the off-hand one.
void worn_item_heard(std::unordered_map<std::uint32_t, d2d::d2s::Item>& worn, std::uint32_t id,
                     int component, d2d::d2s::Item&& item) {
    std::erase_if(worn, [&](const auto& entry) { return entry.first == id || entry.second.slot == item.slot; });
    if (item.location != d2d::d2s::item_location::kEquipped) return;

    constexpr int kWeaponComponent = 5;
    using namespace d2d::d2s::body_location;
    item.wielded = component == kWeaponComponent && (item.slot == kRightArm || item.slot == kLeftArm);
    // The host can report the new wielded weapon without resending the other hand.
    if (item.wielded)
        for (auto& entry : worn) entry.second.wielded = false;
    worn[id] = std::move(item);
}

int reconcile_items(std::vector<d2d::d2s::Item>& items, std::optional<d2d::d2s::Item>& held,
                    const std::unordered_map<std::uint32_t, d2d::d2s::Item>& host, const ItemSize& size_of) {
    using namespace d2d::d2s::item_location;
    std::vector<std::uint32_t> taken;
    std::vector<std::size_t> astray;                      // `items` indices the host has nowhere
    for (std::size_t index = 0; index < items.size(); ++index) {
        const auto id = host_match(items[index], host, taken);
        if (id != 0) taken.push_back(id);
        else astray.push_back(index);
    }
    bool held_astray = false;
    if (held) {
        auto on_cursor = *held;                           // its code at the cursor's place, a copy to ask with
        on_cursor.location = kCursor;
        const auto id = host_match(on_cursor, host, taken);
        if (id != 0) taken.push_back(id);
        else held_astray = true;
    }
    // A host item no local one matches, like `local`, in the bags, the stash, the cube, the belt or on the
    // body (not the cursor, nor a trade's page: d2d keeps an offer apart); 0 none. `exact`: the same item
    // (same_item), else any of its code.
    const auto free_of = [&](const d2d::d2s::Item& local, bool exact) -> std::uint32_t {
        using namespace d2d::d2s::item_panel;
        for (const auto id : host_ids(host)) {
            const auto& item = host.at(id);
            const bool placed = item.location == kEquipped || item.location == kBelt
                             || (item.location == kStored && (item.panel == kInventory || item.panel == kCube || item.panel == kStash));
            const bool like = exact ? same_item(item, local) : item.code == local.code;
            if (like && placed && !std::ranges::contains(taken, id)) return id;
        }
        return 0;
    };
    // The plan: each astray item its own host copy's place first, so two rings of one code don't swap
    // places (and host ids); then any spare place of its code for one the host changed (a socket filled,
    // an identify). Index items.size() is the hand's item.
    std::vector<std::pair<std::size_t, std::uint32_t>> plan;
    if (held_astray) astray.push_back(items.size());
    const auto local_at = [&](std::size_t index) -> const d2d::d2s::Item& { return index < items.size() ? items[index] : *held; };
    for (const bool exact : { true, false })
        for (const auto index : astray) {
            if (std::ranges::contains(plan, index, &std::pair<std::size_t, std::uint32_t>::first)) continue;
            if (const auto id = free_of(local_at(index), exact); id != 0) {
                plan.emplace_back(index, id);
                taken.push_back(id);
            }
        }
    // Where each local item would lie with the plan done: a grid's cells (by size), a body slot, a belt box.
    struct Spot { int location = 0, panel = 0, column = 0, row = 0, slot = 0, width = 1, height = 1; };
    const auto spot_of = [&](const d2d::d2s::Item& item, const d2d::d2s::Item& place) {
        const auto [width, height] = size_of ? size_of(item) : std::pair{ 1, 1 };
        return Spot{ place.location, place.panel, place.column, place.row, place.slot, width, height };
    };
    const auto clash = [](const Spot& one, const Spot& other) {
        if (one.location != other.location) return false;
        if (one.location == kEquipped) return one.slot == other.slot;
        if (one.location == kBelt) return one.column == other.column;
        if (one.location != kStored || one.panel != other.panel) return false;
        return one.column < other.column + other.width && other.column < one.column + one.width
            && one.row < other.row + other.height && other.row < one.row + one.height;
    };
    const auto final_spot = [&](std::size_t index) {
        const auto& item = local_at(index);
        const auto move = std::ranges::find(plan, index, &std::pair<std::size_t, std::uint32_t>::first);
        if (move != plan.end()) return spot_of(item, host.at(move->second));
        return index < items.size() ? spot_of(item, item) : Spot{ kCursor };   // the hand's, kept: on the cursor
    };
    // A move that would lie on another item (where that one ends up: moved too, as two swapped, or staying)
    // is dropped, till none clash; a dropped one stays where it is, for a later pass.
    const std::size_t locals = items.size() + (held ? 1 : 0);
    for (bool dropped = true; dropped;) {
        dropped = false;
        for (auto move = plan.begin(); move != plan.end(); ++move) {
            const auto spot = final_spot(move->first);
            bool lies_on = false;
            for (std::size_t other = 0; other < locals && !lies_on; ++other)
                lies_on = other != move->first && clash(spot, final_spot(other));
            if (lies_on) {
                plan.erase(move);
                dropped = true;
                break;
            }
        }
    }
    int moved = 0;
    for (const auto& [index, id] : plan) {
        if (index < items.size()) {
            take_place(items[index], host.at(id));
            ++moved;
        }
    }
    if (const auto hand = std::ranges::find(plan, items.size(), &std::pair<std::size_t, std::uint32_t>::first); hand != plan.end()) {
        auto back = std::move(*held);
        held.reset();
        take_place(back, host.at(hand->second));
        items.push_back(std::move(back));
        ++moved;
    }
    return moved;
}

}  // namespace d2d::client
