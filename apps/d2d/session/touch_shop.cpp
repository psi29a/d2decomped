// SPDX-License-Identifier: GPL-3.0-or-later
// The bag at a shop and beside the mercenary's gear: buying, selling, repairs, what the mercenary takes. docs/design/controller-touch.md "The pages".
#include "input/touch/bag.hpp"
#include "input/touch/barter.hpp"
#include "input/touch/feel.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/potions.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"

#include "items/stow.hpp"
#include "panels/store_selection.hpp"
#include "scene.hpp"

#include <d2s_items.hpp>
#include <item_gen.hpp>
#include <item_price.hpp>
#include <merc.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

namespace places = d2d::d2s::item_location;
namespace panels = d2d::d2s::item_panel;

bool in_bag(const d2d::d2s::Item& item) { return item.location == places::kStored && item.panel == panels::kInventory; }

}  // namespace

bool ClientSession::touch_merc_up() const { return hireling.open && view.merc_sheet && store.npc < 0 && !stash_open && !cube_open; }

auto ClientSession::touch_shop() const -> touch::ShopLayout {
    return store.npc >= 0 && touch_bag_up() ? touch::shop_layout(touch_bag_layout()) : touch::ShopLayout{};
}

/** What's under a point of the bag's page: the bag's own, the stash's or the cube's, the shop's. */
auto ClientSession::touch_bag_spot(float x, float y) const -> touch::BagSpot {
    const auto shop = touch_shop();
    if (shop.alone) {
        for (int side = 0; side < int(shop.turn.size()); ++side)
            if (shop.turn[std::size_t(side)].contains(x, y)) return { touch::BagPart::Turn, side };
        if (!touch_bag.bag_side) return touch::shop_spot(shop, x, y);
    }
    if (const auto spot = touch::barter_spot(touch_barter(), x, y); spot.part != touch::BagPart::None) return spot;
    if (const auto spot = touch::bag_spot(touch_bag_layout(), x, y); spot.part != touch::BagPart::None) return spot;
    if (touch_trading()) return touch::BagSpot{};
    if (shop.shown()) return shop.alone ? touch::BagSpot{} : touch::shop_spot(shop, x, y);
    if (use_item.open()) return touch::work_spot(touch_work(), x, y);
    return touch::side_spot(touch_side(), x, y);
}

bool ClientSession::touch_left_taken() const { return left_panel_open() && !touch_side().shown() && !touch_shop().shown() && !touch_work().shown() && !touch_barter().shown(); }

auto ClientSession::touch_stock_item() const -> const d2d::d2s::Item* {
    const int index = touch_bag.stock.index(store);
    return index < 0 ? nullptr : &store.tabs[std::size_t(store.tab)][std::size_t(index)];
}

/** The one the card is about: the shop's or an offer's, else the hero's or the mercenary's. */
auto ClientSession::touch_card_item() const -> const d2d::d2s::Item* {
    const auto* stock = touch_offered_item() ? touch_offered_item() : touch_stock_item();
    return stock ? stock : touch_bag_find(touch_bag.chosen);
}

/** What the seller asks for one of the stock, or pays for one of yours. */
int ClientSession::touch_price(const d2d::d2s::Item& item, bool stock) const {
    if (!stock) return d2d::rules::item_price(scene->rules, item, store.npc_id, true, store.header);
    return store.gamble ? d2d::rules::gamble_price(scene->rules, item.code, int(character.stats.get(d2d::d2s::kLevel)), store.reduced)
                        : d2d::rules::item_price(scene->rules, item, store.npc_id, false, store.header, store.reduced);
}

int ClientSession::touch_marked_price() const {
    int sum = 0;
    for (const int id : touch_bag.marks) if (const auto* item = touch_bag_find(id)) sum += touch_price(*item, false);
    return sum;
}

/** The chosen piece of the stock; its card stays while there's more of it. */
void ClientSession::touch_buy(bool full) {
    const int index = touch_bag.stock.index(store);
    if (index < 0) return;
    if (held) { touch_tell("Put down what you hold first"); return; }
    buy_stock(index, full);
}

/** Sells one from the bag; one it would hurt to lose is asked about, unless `sure`. */
void ClientSession::touch_sell(const d2d::d2s::Item& item, bool sure) {
    auto& bag = touch_bag;
    if (store.gamble) { touch_tell("Nothing is bought here now"); return; }
    if (!in_bag(item) && !(held && held->id == item.id)) { touch_tell("Take it off first"); return; }
    if (!d2d::rules::sellable(scene->rules, item)) { touch_tell("This can't be sold"); return; }
    if (!sure && touch_valuable(item)) {
        bag.sure = item.id;
        bag.ask = TouchBag::Ask::Sell;
        return;
    }
    send(cmd::Sell{ item.id });
}

/** The shop's own buttons. */
void ClientSession::touch_shop_tap(const touch::BagSpot& spot) {
    using touch::BagPart;
    auto& bag = touch_bag;
    if (store.npc < 0) return;
    const bool repairer = d2d::rules::is_repair_vendor(store.hc_idx) && !store.gamble;
    switch (spot.part) {
        case BagPart::ShopClose: touch_close_page(); break;
        case BagPart::ShopTab:
            if (store.tabs[std::size_t(spot.index)].empty()) { touch_tell("Nothing there"); break; }
            store.tab = spot.index;
            touch_play_ui_click(touch::UiClick::Inventory, 300 + spot.index);
            break;
        case BagPart::Turn:
            if (spot.index == 0 && bag.several) {            // the bag's side has no other button for it
                if (!bag.marks.empty()) { bag.ask = TouchBag::Ask::Marked; break; }
                bag.several = false;
            }
            bag.bag_side = spot.index == 1;
            touch_play_ui_click(touch::UiClick::Inventory, 310 + spot.index);
            break;
        case BagPart::Repair: {
            if (!repairer) break;
            const auto* item = touch_bag_find(bag.chosen);
            if (!item) touch_tell("Tap what to repair first");
            else if (!d2d::rules::needs_repair(scene->rules, *item)) touch_tell("This needs no repair");
            else send(cmd::Repair{ item->id });
            break;
        }
        case BagPart::RepairAll:
            if (!repairer) break;
            if (d2d::rules::repair_all_cost(scene->rules, store, character.items) > 0) bag.ask = TouchBag::Ask::RepairAll;
            else touch_tell("Nothing needs repair");
            break;
        case BagPart::Gamble: {
            if (net_game || touch_gambler != store.npc) break;   // ponytail: in a joined game gambling is chosen in the talk menu
            const int npc = store.npc;
            const bool gambles = !store.gamble;
            send(cmd::CloseTrade{});
            send(cmd::OpenTrade{ npc, gambles });
            store = {};                                      // its own tab again, not the last one's
            bag.several = false;
            bag.marks.clear();
            touch_play_ui_click(touch::UiClick::Inventory, 320);
            break;
        }
        case BagPart::Several:
            if (store.gamble) break;
            if (bag.several && !bag.marks.empty()) { bag.ask = TouchBag::Ask::Marked; break; }
            bag.several = !bag.several;
            if (bag.several) { bag.bag_side = true; touch_tell("Tap what to sell", touch::Feel::Tick); }
            break;
        default: break;
    }
}

/** As the game's own close button, at once: the page behind is free. */
void ClientSession::touch_leave_shop() {
    send(cmd::CloseTrade{});
    store = {};
    inv_open = false;
}

/** The body slot the mercenary would have this in, or that it's a potion for it. */
auto ClientSession::touch_merc_takes(const d2d::d2s::Item& item) const -> MercTakes {
    if (!view.merc_sheet || view.merc_sheet->life <= 0) return {};
    const auto& tables = scene->rules;
    const auto info = tables.item_info.find(item.code);
    const auto is_a = [&](std::string_view type) { return info != tables.item_info.end() && d2d::rules::type_is(tables, info->second.type, type); };
    if (is_a("hpot") || is_a("apot") || is_a("wpot")) return { 0, true };
    const auto& sheet = *view.merc_sheet;
    return { d2d::rules::merc_slot(tables, item, sheet.cls, sheet.str, sheet.dex, sheet.level) };
}

bool ClientSession::touch_merc_wears(const d2d::d2s::Item& item) const { return std::ranges::contains(character.merc_items, item.id, &d2d::d2s::Item::id); }

bool ClientSession::touch_merc_hurt() const {
    return view.merc_sheet && view.merc_sheet->life > 0 && view.merc_sheet->life < view.merc_sheet->max_life && touch::summarize_touch_potions(touch_potions()).healing > 0;
}

void ClientSession::touch_give(const d2d::d2s::Item& item) {
    const auto takes = touch_merc_takes(item);
    if (!takes.any()) { touch_tell(touch_bag_refusal(item)); return; }
    const auto old = std::ranges::find(character.merc_items, takes.slot, &d2d::d2s::Item::slot);
    if (takes.slot > 0 && old != character.merc_items.end()) {
        // ponytail: the host's id for what comes off isn't known in time, so no swap in one go there.
        if (net_game) { touch_tell("Take the old one off first"); return; }
        std::vector<const d2d::d2s::Item*> placed;
        for (const auto& there : character.items) if (there.id != item.id && in_bag(there)) placed.push_back(&there);
        const auto* grid = pad_grid(panels::kInventory);
        const auto [width, height] = d2d::rules::item_size(scene->rules, old->code);
        if (!grid || d2d::rules::free_spot(scene->rules, placed, grid->cols, grid->rows, width, height, true).first < 0) { touch_tell("No room in the bag for what comes off"); return; }
    }
    touch_bag_carry(item, { cmd::MercItem{ 0 } });
}

/** The belt's best healing potion, to the mercenary. */
void ClientSession::touch_heal_merc() {
    if (!view.merc_sheet || view.merc_sheet->life <= 0) return;
    if (net_game) { touch_tell("Drag a potion onto " + merc_label); return; }   // ponytail: the belt packet has no word for the mercenary yet
    const auto entries = touch_potions();
    const auto slot = touch::summarize_touch_potions(entries).strongest_healing_slot;
    if (!slot) { touch_tell("No healing potion in the belt"); return; }
    if (view.merc_sheet->life >= view.merc_sheet->max_life) { touch_tell(merc_label + " is not hurt"); return; }
    if (touch_settings.refill) touch_refill.drunk(entries, *slot, wall_ms);
    send(cmd::UseBelt{ *slot, true });
    touch_tell("A potion for " + merc_label, touch::Feel::Click);
}

/** The mercenary's portrait in the fight: held, a potion for it; tapped, its page. */
bool ClientSession::touch_portrait_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    auto& hold = touch_merc_hold;
    const float left = touch::to_viewport_x(float(merc_portrait_x));
    const bool on_portrait = merc_portrait_x >= 0 && character.expansion && view.merc_sheet && x >= left - 4.f && x < left + 50.f && y < 84.f;
    if (phase == touch::Phase::Down) {
        if (!on_portrait || hold.finger != -1) return false;
        hold.begin(finger, wall_ms);
        return true;
    }
    if (hold.finger != finger) return false;
    if (phase == touch::Phase::Move) return true;
    const bool tapped = phase == touch::Phase::Up && on_portrait && !hold.activated;
    hold.clear();
    if (!tapped) return true;
    touch_shut_pages();
    hireling.open = true;
    touch_play_ui_click(touch::UiClick::Back, 3);
    return true;
}

/** All of the bag that's not of use there, the small things last, as a controller's hold sends it. */
void ClientSession::touch_stash_all() {
    auto& bag = touch_bag;
    bag.stowing.clear();
    bag.stowed = bag.no_room = 0;
    for (const auto& item : character.items) if (in_bag(item) && !stays_in_bag(scene->rules, item.code)) bag.stowing.push_back(item.id);
    if (bag.stowing.empty()) { touch_tell("Nothing here to send"); return; }
    std::ranges::stable_sort(bag.stowing, {}, [&](int id) {
        const auto [width, height] = d2d::rules::item_size(scene->rules, touch_bag_find(id)->code);
        return width * height;
    });
}

/** The next of them, once the hand is free. */
void ClientSession::drive_touch_stow() {
    auto& bag = touch_bag;
    if (bag.stowing.empty()) return;
    if (held || !stash_open || cube_open) { bag.stowing.clear(); return; }
    const auto* item = touch_bag_find(bag.stowing.back());
    bag.stowing.pop_back();
    if (item && in_bag(*item)) {
        if (const auto [column, row] = pad_room(*item, panels::kStash); column >= 0) {
            touch_bag_carry(*item, { cmd::ToGrid{ panels::kStash, column, row } });
            ++bag.stowed;
        } else ++bag.no_room;
    }
    if (!bag.stowing.empty()) return;
    const auto count = [](int items) { return std::to_string(items) + (items == 1 ? " item" : " items"); };
    touch_tell(bag.no_room == 0 ? count(bag.stowed) + " to the stash" : "No room in the stash for " + count(bag.no_room), bag.no_room == 0 ? touch::Feel::Click : touch::Feel::Refused);
}

}  // namespace d2d::client
