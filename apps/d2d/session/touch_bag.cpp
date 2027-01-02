// SPDX-License-Identifier: GPL-3.0-or-later
// The bag for thumbs: what a tap, a double tap and a drag do, and the card beside it. docs/design/controller-touch.md "The bag".
#include "input/touch/bag.hpp"
#include "input/touch/barter.hpp"
#include "input/touch/feel.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"

#include "common.hpp"
#include "input/pad_hold.hpp"
#include "items/equip_choice.hpp"
#include "items/item_compare.hpp"
#include "items/item_use.hpp"
#include "items/use_item.hpp"
#include "netgame.hpp"
#include "panels/panels.hpp"
#include "panels/storage_close.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include <colour_text.hpp>
#include <d2gs/c2s.hpp>
#include <d2s_items.hpp>
#include <font.hpp>
#include <gamedata.hpp>
#include <inventory.hpp>
#include <item_gen.hpp>
#include <item_price.hpp>
#include <item_text.hpp>
#include <number_text.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <skill_text.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <iterator>
#include <optional>
#include <string>
#include <string_view>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {
namespace {

namespace body = d2d::d2s::body_location;
namespace places = d2d::d2s::item_location;
namespace panels = d2d::d2s::item_panel;

constexpr std::uint32_t kStepMs = 1500, kPickUpMs = 5000, kSpinWaitMs = 400, kSpinMs = 90;
constexpr int kIronWolf = 359;                             // the hireling with a shield (rules::merc_slot)
constexpr int kToSpare = body::kRightArmSwitch - body::kRightArm;
constexpr float kCardLead = 3.f;                            // between the card's lines: the game's font leaves none
constexpr float kCardWide = 233.f, kCardButton = 50.f;       // a button 6 mm high
constexpr float kCardGap = 17.f, kCardPad = 18.f, kCardRule = 14.f;   // to the panel; above and below the words; round the line between the two items

/** The words of an item's properties that help the lower they are: its requirements, and what is taken from the foe (shown as a minus). */
std::vector<std::string> less_is_better(const d2d::game::GameData& data) {
    std::vector<std::string> words;
    for (std::size_t stat = 0; stat < data.stat_desc.size(); ++stat) {
        const auto& desc = data.stat_desc[stat];
        if (stat != std::size_t(d2d::d2s::kRequirementPercent) && desc.func != 20 && desc.func != 21) continue;
        for (const auto& key : { desc.pos, desc.neg }) {
            auto text = d2d::tbl::plain_text(d2d::game::skill_text::key_text(data, key));
            while (text.ends_with('\n') || text.ends_with(' ')) text.pop_back();
            words.push_back(std::move(text));
        }
    }
    return words;
}

namespace touch_card_colours {
constexpr std::array<int, 3> kGold{ 216, 190, 122 }, kWhite{ 255, 255, 255 }, kBetter{ 110, 220, 100 }, kWorse{ 255, 90, 80 };
}  // namespace touch_card_colours

bool in_bag(const d2d::d2s::Item& item) { return item.location == places::kStored && item.panel == panels::kInventory; }
bool spare(int slot) { return slot >= body::kRightArmSwitch; }

int stock_index(const d2d::rules::Store& store, int id) {
    const auto& stock = store.tabs[std::size_t(std::clamp(store.tab, 0, 3))];
    const auto found = std::ranges::find(stock, id, &d2d::d2s::Item::id);
    return found == stock.end() ? -1 : int(found - stock.begin());
}

}  // namespace

/** Which of the stock the finger took, by its place there; -1: none of it. */
int ClientSession::touch_bag_pressed_stock() const {
    return store.npc >= 0 && touch_bag.press.from.part == touch::BagPart::ShopCell ? stock_index(store, touch_bag.press.item) : -1;
}

bool ClientSession::touch_valuable(const d2d::d2s::Item& item) const {
    const auto& tables = scene->rules;
    const auto info = tables.item_info.find(item.code);
    if (info == tables.item_info.end()) return true;
    const auto is_a = [&](std::string_view type) { return d2d::rules::type_is(tables, info->second.type, type); };
    return item.quality >= 5 || item.runeword || is_a("rune") || is_a("gem") || is_a("char") || is_a("ques") || is_a("jewl") || item.code == "box";
}

/** Beside the game's own panel on the left where one is up: a waypoint, the party. The stash and the cube have their place in touch_side(). */
auto ClientSession::touch_bag_layout() const -> touch::BagLayout {
    if (touch_trading()) return touch::barter_bag();
    const bool second = character.header.weapon_set != 0;
    const auto covered = [](touch::BagLayout layout) { layout.life = {}; return layout; };   // the shop's panel or the stash's is there
    if (store.npc >= 0) return covered(touch::bag_layout(touch::bag_edge_at_shop(), second));
    if (touch_merc_up()) return touch::merc_layout(view.merc_sheet->cls == kIronWolf || std::ranges::contains(character.merc_items, int(body::kLeftArm), [](const auto& item) { return int(item.slot); }));
    const auto layout = touch::bag_layout(waypoint.open || party.open || scroll.open ? touch::to_viewport_x(float(panel_dx() + 320)) : 0.f, second);
    return stash_open || cube_open || waypoint.open || party.open || scroll.open || use_item.open() ? covered(layout) : layout;
}

/** Up in place of the game's own inventory, shop, trade and hireling's gear: not where there's no room for it. */
auto ClientSession::touch_bag_up() const -> bool { return touch_page() == touch::Page::Bag; }

auto ClientSession::touch_side() const -> touch::SideLayout {
    if ((!stash_open && !cube_open) || !touch_bag_up()) return {};
    const auto* grid = pad_grid(cube_open ? panels::kCube : panels::kStash);
    return touch::side_layout(touch_bag_layout(), grid->cols, grid->rows, cube_open);
}

auto ClientSession::touch_bag_find(int id) const -> const d2d::d2s::Item* {
    if (id < 0) return nullptr;
    if (held && held->id == id) return &*held;
    if (const auto found = std::ranges::find(character.items, id, &d2d::d2s::Item::id); found != character.items.end()) return &*found;
    const auto worn = std::ranges::find(character.merc_items, id, &d2d::d2s::Item::id);
    return worn == character.merc_items.end() || !touch_merc_up() ? nullptr : &*worn;
}

auto ClientSession::touch_bag_item_at(const touch::BagSpot& spot, float x, float y) const -> const d2d::d2s::Item* {
    const auto layout = touch_bag_layout();
    const auto find = [&](const auto& wanted) -> const d2d::d2s::Item* {
        const auto found = std::ranges::find_if(character.items, wanted);
        return found == character.items.end() ? nullptr : &*found;
    };
    switch (spot.part) {
        case touch::BagPart::WorkSlot: return use_item.state == use_item::State::kPlaced && held ? &*held : nullptr;
        case touch::BagPart::Slot: return find([&](const auto& item) { return item.location == places::kEquipped && item.slot == spot.index; });
        case touch::BagPart::Belt: return find([&](const auto& item) { return item.location == places::kBelt && item.column == spot.index; });
        case touch::BagPart::Cell: {
            const int column = int((x - layout.grid.x) / layout.cell), row = int((y - layout.grid.y) / layout.cell);
            return find([&](const auto& item) {
                const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
                return in_bag(item) && column >= item.column && column < item.column + width && row >= item.row && row < item.row + height;
            });
        }
        case touch::BagPart::SideCell: {
            const auto side = touch_side();
            const int panel = cube_open ? panels::kCube : panels::kStash, column = int((x - side.grid.x) / side.cell), row = int((y - side.grid.y) / side.cell);
            return find([&](const auto& item) {
                const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
                return item.location == places::kStored && item.panel == panel && column >= item.column && column < item.column + width && row >= item.row && row < item.row + height;
            });
        }
        case touch::BagPart::Merc: {
            const auto found = std::ranges::find_if(character.merc_items, [&](const auto& item) { return spot.index > 0 && item.slot == spot.index; });
            return found == character.merc_items.end() ? nullptr : &*found;
        }
        case touch::BagPart::ShopCell: {
            const auto shop = touch_shop();
            const auto& stock = store.tabs[std::size_t(std::clamp(store.tab, 0, 3))];
            const int column = int((x - shop.grid.x) / shop.cell), row = int((y - shop.grid.y) / shop.cell);
            const auto found = std::ranges::find_if(stock, [&](const auto& item) {
                const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
                return column >= item.column && column < item.column + width && row >= item.row && row < item.row + height;
            });
            return found == stock.end() ? nullptr : &*found;
        }
        default: return nullptr;
    }
}

auto ClientSession::touch_bag_slots(const d2d::d2s::Item& item) const -> std::vector<int> {
    std::vector<int> slots;
    if (touch_merc_up()) {
        if (const auto takes = touch_merc_takes(item); takes.slot > 0 && !touch_merc_wears(item)) slots.push_back(takes.slot);
        return slots;
    }
    const int cls = std::max(character.character_class, 0);
    const auto* grid = pad_grid(panels::kInventory);
    const auto wearer = d2d::game::wearer(*scene, cls, character.items, character.stats);
    const int needed = d2d::game::required_level(*scene, item, cls);
    auto items = character.items;
    if (held && held->id == item.id) items.push_back(item);
    for (int slot = body::kFirst; slot <= (character.expansion ? touch::kBodySlots : int(body::kLast)); ++slot)
        if (!(item.location == places::kEquipped && item.slot == slot) && wear_try(scene->rules, items, item.id, slot, wearer, needed, grid->cols, grid->rows).fits) slots.push_back(slot);
    return slots;
}

auto ClientSession::touch_bag_refusal(const d2d::d2s::Item& item) const -> std::string {
    if (!item.identified) return "Identify this first";
    if (touch_merc_up()) return touch_merc_takes(item).any() ? "" : merc_label + " can't use this";
    const int cls = std::max(character.character_class, 0);
    const auto* grid = pad_grid(panels::kInventory);
    const auto choice = equip_choice(scene->rules, character.items, item.id, d2d::game::wearer(*scene, cls, character.items, character.stats),
                                     d2d::game::required_level(*scene, item, cls), grid->cols, grid->rows);
    return !choice.wearable ? "" : choice.no_room ? "No room in the bag for what comes off" : choice.slot < 0 ? "You can't wear this yet" : "";
}

/** What it could take the place of. A shield stands beside a weapon, never for it. */
auto ClientSession::touch_worn_beside(const d2d::d2s::Item& item) const -> std::vector<int> {
    if (touch_merc_up()) {
        const int slot = touch_merc_takes(item).slot;
        const auto found = std::ranges::find_if(character.merc_items, [&](const auto& one) { return slot > 0 && one.slot == slot; });
        return found == character.merc_items.end() ? std::vector<int>{} : std::vector<int>{ found->id };
    }
    auto worn = worn_beside(scene->rules, character.items, item);
    const auto shield = [&](const d2d::d2s::Item* one) {
        const auto info = one ? scene->rules.item_info.find(one->code) : scene->rules.item_info.end();
        return info != scene->rules.item_info.end() && d2d::rules::type_is(scene->rules, info->second.type, "shld");
    };
    if (shield(&item)) std::erase_if(worn, [&](int id) { return !shield(touch_bag_find(id)); });
    return worn;
}

auto ClientSession::touch_bag_compared() const -> int {
    const auto* item = touch_card_item();
    if (!item || item->location == places::kEquipped || store.gamble) return -1;
    const auto worn = touch_worn_beside(*item);
    return worn.empty() ? -1 : std::ranges::contains(worn, touch_bag.beside) ? touch_bag.beside : worn.front();
}

/** Where an item is drawn now, in the bag, on the body, in the belt or beside; empty where it isn't. */
auto ClientSession::touch_item_box(const d2d::d2s::Item& item) const -> touch::Box {
    const auto bag = touch_bag_layout();
    if (use_item.placed() && item.id == use_item.item) return touch_work().slot;
    if (&item == touch_offered_item()) {
        const auto barter = touch_barter();
        const auto [wide, high] = d2d::rules::item_size(scene->rules, item.code);
        return barter.cells(item.panel == 101 ? barter.ours : barter.theirs, item.column, item.row, wide, high);
    }
    if (&item == touch_stock_item()) {
        const auto [wide, high] = d2d::rules::item_size(scene->rules, item.code);
        return touch_shop().cells(item.column, item.row, wide, high);
    }
    if (item.location == places::kEquipped) return spare(item.slot) ? bag.sets[std::size_t(!bag.second) + (item.slot == body::kLeftArmSwitch ? 2 : 0)] : bag.slots[std::size_t(std::clamp(int(item.slot), 0, touch::kBodySlots))];
    if (item.location == places::kBelt) return bag.belt[std::size_t(item.column % 4)];
    const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
    if (in_bag(item)) return { bag.grid.x + float(item.column) * bag.cell, bag.grid.y + float(item.row) * bag.cell, float(width) * bag.cell, float(height) * bag.cell };
    const auto side = touch_side();
    if (item.location != places::kStored || !side.shown() || item.panel != (cube_open ? panels::kCube : panels::kStash)) return {};
    return side.cells(item.column, item.row, width, height);
}

/** The gold window as a card: its amount in the first line, its buttons where the window has them. */
auto ClientSession::touch_gold_card() const -> BagCard {
    BagCard card;
    const auto window = touch::gold_window(touch_bag_layout(), stash_open);
    card.kind = BagCard::Kind::Gold;
    card.box = window.window;
    card.well = window.amount;
    card.title = window.title;
    card.lines = { { stash_open ? "Gold" : touch_trading() ? "Offer Gold" : "Drop Gold", touch_card_colours::kGold }, { std::to_string(touch_bag.gold), touch_card_colours::kWhite } };
    card.choices = { { BagAction::GoldLess, "minus", window.minus }, { BagAction::GoldMore, "plus", window.plus }, { BagAction::GoldHalf, "Half", window.half }, { BagAction::GoldAll, "All", window.all } };
    if (stash_open) card.choices.insert(card.choices.end(), { { BagAction::GoldPutIn, "Deposit", window.act }, { BagAction::GoldTakeOut, "Withdraw", window.other } });
    else if (touch_trading()) card.choices.push_back({ BagAction::GoldOffer, "Offer", window.act });
    else card.choices.push_back({ BagAction::GoldDrop, "Drop", window.act });
    card.choices.push_back({ BagAction::Close, "Cancel", window.cancel });
    return card;
}

/** The card's words, buttons and place: beside the bag, near the item it tells of. */
auto ClientSession::touch_bag_card() const -> BagCard {
    using namespace touch_card_colours;
    const auto& bag = touch_bag;
    if (bag.gold_up) return touch_gold_card();
    BagCard card;
    const auto& font = scene->font;
    const auto wrapped = [&](std::string_view text, const std::array<int, 3>& colour) {
        const auto width = [&](char16_t code) { const auto* glyph = font.find(code); return glyph ? int(glyph->width) : 0; };
        for (auto& line : d2d::font::wrap_edit_box(text, int(kCardWide) - 20, width, scene->language)) card.lines.push_back({ std::move(line), colour });
    };
    const auto lines_of = [&](const d2d::d2s::Item& item) {
        const bool merc_has = touch_merc_wears(item) || (touch_merc_up() && touch_merc_takes(item).slot > 0);
        const auto wearer = merc_has ? d2d::rules::Wearer{ -1, view.merc_sheet->str, view.merc_sheet->dex, view.merc_sheet->level }
                                 : d2d::game::wearer(*scene, std::max(character.character_class, 0), character.items, character.stats);
        if (&item == touch_offered_item()) return item_lines(*scene, item, wearer.lvl, &wearer, nullptr, { character.header.active_difficulty(), true, false, true });
        if (&item == touch_stock_item()) return item_lines(*scene, item, wearer.lvl, &wearer, nullptr, { character.header.active_difficulty(), true, true });
        auto lines = item_lines(*scene, item, wearer.lvl, &wearer, merc_has ? &character.merc_items : &character.items, { .difficulty = character.header.active_difficulty(), .storage_open = stash_open || cube_open });
        // "Right Click to Open", "... to Read", "... to Use": the button under the card says it. What the first two share, in any language.
        const auto to_open = d2d::tbl::plain_text(string_id(*scene, 0x89c)), to_read = d2d::tbl::plain_text(string_id(*scene, 0x89d));
        const auto shared = std::size_t(std::ranges::mismatch(to_open, to_read).in1 - to_open.begin());
        if (shared >= 6) std::erase_if(lines, [&](const auto& line) { return d2d::tbl::plain_text(line.text).starts_with(std::string_view(to_open).substr(0, shared)); });
        return lines;
    };
    const auto colour_of = [](int colour) { const auto rgb = d2d::game::text_rgb(colour); return std::array<int, 3>{ rgb[0], rgb[1], rgb[2] }; };
    const auto name_of = [&](const std::vector<d2d::game::TextLine>& lines) { return lines.empty() ? std::string{} : d2d::tbl::plain_text(lines.front().text); };
    // The name in large letters where it fits on one line so.
    const auto name = [&](const std::vector<d2d::game::TextLine>& lines) {
        if (lines.empty()) return;
        const auto text = name_of(lines);
        if (scene->font24.line_height() > 0 && scene->font24.measure(text) <= int(kCardWide) - 16) card.lines.push_back({ text, colour_of(lines.front().colour), {}, true });
        else wrapped(text, colour_of(lines.front().colour));
    };

    const auto* about = touch_bag_find(bag.sure);
    const auto gold_line = [&](std::string_view before, int price, const std::array<int, 3>& colour) { wrapped(std::string(before) + d2d::tbl::format_int_commas(price) + " gold", colour); };
    if (about) {
        name(lines_of(*about));
        if (bag.ask == TouchBag::Ask::Sell) {
            gold_line("Sell this for ", touch_price(*about, false), kGold);
            card.choices = { { BagAction::Yes, "Sell" }, { BagAction::Keep, "Keep" } };
        } else {
            wrapped("Drop this on the ground?", kGold);
            card.choices = { { BagAction::Drop, "Drop" }, { BagAction::Keep, "Keep" } };
        }
    } else if (bag.ask == TouchBag::Ask::Marked) {
        wrapped(bag.marks.size() == 1 ? "Sell the marked item?" : "Sell the " + std::to_string(bag.marks.size()) + " marked items?", kWhite);
        gold_line("You get ", touch_marked_price(), kGold);
        card.choices = { { BagAction::Yes, "Sell" }, { BagAction::Keep, "Not yet" } };
    } else if (bag.ask == TouchBag::Ask::RepairAll) {
        wrapped("Repair all equipped items?", kWhite);
        gold_line("Costs ", d2d::rules::repair_all_cost(scene->rules, store, character.items), kGold);
        card.choices = { { BagAction::Yes, "Repair" }, { BagAction::Keep, "Not now" } };
    } else if (identify_with >= 0) {
        wrapped("Tap the item to identify", kGold);
        card.choices = { { BagAction::Close, "Cancel" } };
    } else if (const auto* item = touch_card_item()) {
        about = item;
        const bool offered = item == touch_offered_item(), for_sale = item == touch_stock_item(), shop = store.npc >= 0;
        const bool sells = shop && !for_sale && !store.gamble && in_bag(*item) && d2d::rules::sellable(scene->rules, *item);
        const bool repairs = shop && !for_sale && !store.gamble && d2d::rules::is_repair_vendor(store.hc_idx) && d2d::rules::needs_repair(scene->rules, *item);
        const auto lines = lines_of(*item);
        name(lines);
        for (std::size_t at = 1; at < lines.size(); ++at) wrapped(d2d::tbl::plain_text(lines[at].text), colour_of(lines[at].colour));
        if (for_sale) {
            const int price = touch_price(*item, true);
            const auto& stats = character.stats;
            gold_line("Costs ", price, stats.get(d2d::d2s::kGold) + stats.get(d2d::d2s::kGoldBank) < price ? kWorse : kGold);
        }
        if (sells) gold_line("Sells for ", touch_price(*item, false), kGold);
        if (repairs) gold_line("Repair costs ", d2d::rules::repair_cost(scene->rules, *item, store.npc_id, store.header, store.reduced), kGold);
        if (item->location != places::kEquipped) {
            if (const auto refusal = for_sale || shop || offered || touch_trading() || use_item.open() ? std::string{} : touch_bag_refusal(*item); !refusal.empty()) wrapped(refusal, kWorse);
            if (const auto* worn = touch_bag_find(touch_bag_compared())) {
                const auto worn_lines = lines_of(*worn);
                card.rule = int(card.lines.size());
                wrapped((touch_merc_up() ? merc_label + " has: " : "You wear: ") + name_of(worn_lines), kGold);
                std::vector<std::string> labels;
                for (const int id : { 3461, 11018, 3465, 3466, 3467 }) labels.push_back(d2d::tbl::plain_text(string_id(*scene, std::uint16_t(id))));   // defense, block, damage in one hand, two, thrown
                const auto differences = item_differences(lines, worn_lines, labels, less_is_better(*scene));
                for (const auto& difference : differences) {
                    const auto& colour = difference.better ? kBetter : kWorse;
                    if (font.measure(difference.worn) + font.measure(difference.change) + 36 <= int(kCardWide)) card.lines.push_back({ difference.worn, colour, difference.change });
                    else wrapped(difference.text, colour);
                }
                if (differences.empty()) wrapped("No difference", kGold);
            }
        }
        if (offered && item->panel == 101) wrapped("Cancel the trade to take it back", kGold);
        if (for_sale) {
            const auto base = scene->rules.item_base.find(item->code);
            card.choices = { { BagAction::Buy, "Buy" } };
            if (!store.gamble && base != scene->rules.item_base.end() && base->second.multibuy) card.choices.push_back({ BagAction::BuyFull, "Fill up" });
        }
        if (sells) card.choices.push_back({ BagAction::Sell, "Sell" });
        if (repairs) card.choices.push_back({ BagAction::Repair, "Repair" });
        if (touch_merc_up() && in_bag(*item) && touch_merc_takes(*item).any()) card.choices.push_back({ BagAction::Give, "Give" });
        if (const auto use = item_use(*item); !for_sale && !offered && use.kind != ItemUseKind::None && !use.label.empty() && ((!shop && !touch_trading()) || use.kind != ItemUseKind::Cube)) card.choices.push_back({ BagAction::Use, std::string(use.label) });
        if (touch_trading() && !offered && in_bag(*item)) card.choices.push_back({ BagAction::Offer, "Offer" });
        if (use_item.open() && use_item_takes(*item)) card.choices.push_back({ BagAction::Place, "Place" });
        if (stash_open || cube_open) {
            if (in_bag(*item)) card.choices.push_back({ BagAction::PutIn, "Store" });
            else if (item->location == places::kStored) card.choices.push_back({ BagAction::TakeOut, "Take" });
        }
        if (for_sale || sells || repairs) card.choices.push_back({ BagAction::Close, "Cancel" });
    }
    if (card.lines.empty()) return card;
    const auto layout = touch_bag_layout();
    const auto side = touch_side();
    // Left of the panels; over the one the item isn't in where that leaves no room.
    const auto shop_box = touch_shop();
    const auto work = touch_work();
    const float free = (side.shown() ? side.panel.x : work.shown() ? work.panel.x : touch_left_taken() ? touch::to_viewport_x(float(panel_dx())) : layout.panel.x) - touch::safe_inset.left;
    const auto item_box = about ? touch_item_box(*about) : touch::Box{};
    const bool in_shop = about && about == touch_stock_item() && !shop_box.alone;   // its card is over the shop, clear of the piece
    const bool from_side = item_box.shown() && item_box.x < layout.panel.x;
    const float edge = shop_box.shown() && !shop_box.alone ? shop_box.repair.x : free >= kCardWide + kCardGap ? touch::safe_inset.left + free : from_side ? std::min(layout.panel.x + kCardWide + 2 * kCardGap, touch::viewport_width) : layout.panel.x;
    const float beyond = item_box.x + item_box.width + kCardGap;
    const float beside_item = beyond + kCardWide <= layout.panel.x - 8.f ? beyond : item_box.x - kCardWide - kCardGap;
    const float left = std::max(touch::safe_inset.left, std::round(in_shop ? beside_item : edge - kCardWide - kCardGap)), line_high = float(font.line_height()) + kCardLead, name_high = float(scene->font24.line_height()) + kCardLead;
    card.line_high = line_high;
    const float buttons = card.choices.empty() ? 0.f : float((card.choices.size() + 1) / 2) * (kCardButton + 6.f) + 6.f;
    const float highest = touch::safe_inset.top + 8.f, lowest = touch::viewport_height - touch::safe_inset.bottom - 8.f;
    const float extra = kCardPad + (card.lines.front().large ? name_high - line_high : 0.f) + (card.rule >= 0 ? kCardRule : 0.f);
    // What doesn't fit goes from the end: the item's own lines come first.
    const auto room = std::size_t(std::max(1.f, (lowest - highest - extra - buttons) / line_high));
    if (card.lines.size() > room) card.lines.resize(room);
    const float words = extra + line_high * float(card.lines.size()), high = words + buttons;
    const float middle = item_box.shown() ? item_box.centre_y() - 77.f * layout.scale : touch::viewport_height * .45f;
    const float clear_of = in_shop ? shop_box.grid.y + 8.f : shop_box.alone ? shop_box.turn[1].y + shop_box.turn[1].height + 8.f : highest;
    const float top = touch::card_top(middle, high, clear_of, highest, lowest);
    card.box = { left, top, kCardWide, high };
    const float half = (kCardWide - 18.f) * .5f;
    for (std::size_t at = 0; at < card.choices.size(); ++at) {
        const bool alone = at + 1 == card.choices.size() && at % 2 == 0;
        card.choices[at].box = { left + 6.f + float(at % 2) * (half + 6.f), top + words + float(at / 2) * (kCardButton + 6.f), alone ? kCardWide - 12.f : half, kCardButton };
    }
    return card;
}

/** "Pick Up" under the hero, for a few seconds after a drop; none once the item's gone. */
auto ClientSession::touch_bag_pick_up() const -> touch::Box {
    if (touch_bag.dropped < 0 || std::int32_t(touch_bag.dropped_until - wall_ms) <= 0 || touch_bag.moving >= 0) return {};
    if (std::ranges::find(view.ground, touch_bag.dropped, &Loot::GroundItem::id) == view.ground.end()) return {};
    const auto side = touch_side();
    const float left = touch::safe_inset.left, work = touch_work().panel.x, right = side.shown() ? side.panel.x : work > 0.f ? work : touch_left_taken() ? touch::to_viewport_x(float(panel_dx())) : touch_bag_layout().panel.x;
    if (right - left < 100.f) return {};                     // ponytail: no way back beside the stash on a narrow screen; the item lies at the hero's feet
    const float width = std::min(170.f, right - left - 8.f);
    return { std::round((left + right - width) * .5f), std::round(touch::viewport_height * .55f), width, kCardButton };
}

/** A finger while the bag is up. False: the panel on the left's own. */
bool ClientSession::touch_bag_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    auto& bag = touch_bag;
    const bool lifted = phase == touch::Phase::Up;
    if (phase != touch::Phase::Down) {
        if (bag.down.owns(finger)) {                         // a button does its work as it's let go
            const auto now = touch_bag_button(x, y);
            bag.down.inside = now == bag.down.spot;
            if (phase == touch::Phase::Move) return true;
            const auto press = std::exchange(bag.down, {});
            bag.spin = 0;
            if (!lifted || !press.inside) return true;
            if (press.spot.part == BagButton::kChoice) touch_bag_act(BagAction(press.spot.index));
            else if (press.spot.part == BagButton::kPickUp) send(cmd::Pickup{ std::exchange(bag.dropped, -1) });
            else touch_bag_tap({ press.spot.bag, press.spot.index }, -1);
            return true;
        }
        if (bag.press.owns(finger)) {
            if (bag.press.move(x, y) && bag.press.item >= 0) {
                const int piece = touch_bag_pressed_stock();
                bag.press.lifted = wall_ms;
                bag.put_down();
                bag.stock = StoreSelection::capture(store, piece);   // a piece of the shop's stock stays the chosen one
                bag.felt = -1;
                touch_feel(touch::Feel::Click);
            }
            if (bag.press.dragging)
                if (const int place = touch_bag_lands(x, y); place != std::exchange(bag.felt, place) && place >= 0) touch_feel(touch::Feel::Tick);
            if (phase == touch::Phase::Move) return true;
            const auto press = std::exchange(bag.press, {});
            if (!lifted || press.item < 0) return true;
            if (!press.dragging) touch_bag_tap(press.from, press.item);
            else if (press.from.part == touch::BagPart::ShopCell) {
                const auto over = touch_bag_spot(x, y).part;      // anywhere on the bag, it finds its own place
                if (over > touch::BagPart::None && over < touch::BagPart::Side) touch_buy(false);
                bag.stock = {};
            }
            else if (const auto* item = touch_bag_find(press.item)) touch_bag_let_go(*item, x, y, false);
            return true;
        }
        return touch_game_press(finger, phase, x, y) || !touch_left_taken();
    }
    const bool answers = bag.ask && touch_bag_button(x, y).part == BagButton::kChoice;
    const bool on_its_way = touch_work_ask == TouchWorkAsk::Place || bag.work_home || (held && bag.work_item == held->id);   // into the window beside the bag, or back from it
    if (bag.press.finger == -1 && held && bag.moving < 0 && !answers && !use_item.placed() && !on_its_way) {  // what was left in the hand: any finger carries it
        bag.press.begin(finger, held->id, {}, x, y, wall_ms);
        bag.press.dragging = true;
        return true;
    }
    if (const auto button = touch_bag_button(x, y); button.part != BagButton::kNone) {
        // With an item in another finger, only healing: the rest would change what it's over.
        if (bag.down.finger != -1 || (bag.press.finger != -1 && button.bag != touch::BagPart::Life)) return true;
        bag.down = { finger, button, true };
        const auto action = BagAction(button.index);
        if (button.part == BagButton::kChoice && (action == BagAction::GoldLess || action == BagAction::GoldMore)) {
            bag.spin = action == BagAction::GoldMore ? 1 : -1;           // held, it goes on
            bag.spin_next = wall_ms + kSpinWaitMs;
        }
        return true;
    }
    if (touch_bag_card().box.contains(x, y)) return true;
    const auto spot = touch_bag_spot(x, y);
    if (spot.part == touch::BagPart::None) {
        const float legacy_x = touch::to_legacy_x(x);
        if (touch_left_taken() && legacy_x >= float(panel_dx()) && legacy_x < float(panel_dx() + 320)) return false;
        return touch_game_press(finger, phase, x, y);
    }
    if (bag.press.finger != -1 || bag.down.finger != -1 || bag.moving >= 0) return true;
    if (const auto* item = touch_bag_item_at(spot, x, y)) {
        bag.press.begin(finger, item->id, spot, x, y, wall_ms);
        return true;
    }
    touch_bag_tap(spot, -1);
    return true;
}

/** The button under a point: one of the card's, "Pick Up", or one of the bag's own. */
auto ClientSession::touch_bag_button(float x, float y) const -> BagButton {
    const auto card = touch_bag_card();
    for (const auto& choice : card.choices)
        if (choice.box.contains(x, y)) return { BagButton::kChoice, touch::BagPart::None, int(choice.action) };
    if (card.box.contains(x, y)) return {};
    if (touch_bag_pick_up().contains(x, y)) return { BagButton::kPickUp };
    const auto spot = touch_bag_spot(x, y);
    if (spot.part == touch::BagPart::MercPotion && !touch_merc_hurt()) return {};
    constexpr std::array kButtons{ touch::BagPart::OfferAccept, touch::BagPart::OfferCancel, touch::BagPart::WorkDo, touch::BagPart::WorkCancel, touch::BagPart::StashAll, touch::BagPart::MercValues, touch::BagPart::MercPotion, touch::BagPart::ShopTab, touch::BagPart::ShopClose, touch::BagPart::Repair, touch::BagPart::RepairAll,
                                   touch::BagPart::Gamble, touch::BagPart::Several, touch::BagPart::Turn,
                                   touch::BagPart::Tab, touch::BagPart::Close, touch::BagPart::Fill, touch::BagPart::Gold, touch::BagPart::SideClose, touch::BagPart::SideGold, touch::BagPart::Transmute, touch::BagPart::Set, touch::BagPart::Life };
    return std::ranges::contains(kButtons, spot.part) ? BagButton{ BagButton::kPart, spot.part, spot.index } : BagButton{};
}

void ClientSession::touch_bag_tap(const touch::BagSpot& spot, int item_id) {
    auto& bag = touch_bag;
    if (spot.part == touch::BagPart::ShopCell && item_id >= 0) {
        const auto was = bag.stock;
        bag.put_down();
        if (was.id != item_id || was.tab != store.tab) bag.stock = StoreSelection::capture(store, stock_index(store, item_id));
        touch_play_ui_click(touch::UiClick::Inventory, item_id);
        return;
    }
    if (spot.part == touch::BagPart::WorkSlot && item_id >= 0) { touch_work_tap(spot.part); return; }
    if (const auto* item = touch_bag_find(item_id)) {
        bag.stock = {};
        bag.sure = -1;
        bag.ask.reset();
        bag.gold_up = false;
        if (bag.several && identify_with < 0) {
            if (!in_bag(*item) || !d2d::rules::sellable(scene->rules, *item)) touch_tell("This can't be sold");
            else if (std::erase(bag.marks, item->id) == 0) bag.marks.push_back(item->id);
            return;
        }
        if (identify_with >= 0) {
            if (item->identified || item->id == identify_with) { touch_tell("Already identified"); return; }
            send(cmd::IdentifyWith{ std::exchange(identify_with, -1), item->id });
            bag.chosen = item->id;
            return;
        }
        if (bag.taps.tap(item->id, wall_ms)) { touch_bag_double_tap(*item); return; }
        const auto* chosen = touch_bag_find(bag.chosen);
        const bool other = chosen && chosen->location != places::kEquipped && touch_bag_compared() != item->id
            && std::ranges::contains(touch_worn_beside(*chosen), item->id);
        if (other) { bag.beside = item->id; return; }        // the other ring or hand: compared with that one now
        bag.chosen = bag.chosen == item->id ? -1 : item->id;
        bag.beside = -1;
        touch_play_ui_click(touch::UiClick::Inventory, item->id);
        return;
    }
    const bool gold_was_up = bag.gold_up;
    const auto picked = bag.chosen;                          // Repair is about it
    bag.put_down();
    switch (spot.part) {
        case touch::BagPart::WorkSlot:                       // empty: the chosen one goes in
            if (const auto* item = touch_bag_find(picked)) touch_work_place(*item);
            break;
        case touch::BagPart::WorkDo:
        case touch::BagPart::WorkCancel: touch_work_tap(spot.part); break;
        case touch::BagPart::Close: touch_close_page(); break;
        case touch::BagPart::Tab: touch_open_page(touch::kTabs[std::size_t(spot.index)]); break;
        case touch::BagPart::SideClose:                      // the bag stays
            stash_open = cube_open = false;
            bag.stowing.clear();
            touch_play_ui_click(touch::UiClick::Inventory, 1);
            break;
        case touch::BagPart::Transmute:
            touch_play_ui_click(touch::UiClick::Inventory, 2);
            if (net_game) net_game->send_items({ d2d::net::d2gs::c2s::button(0x18) });
            else send(cmd::Transmute{});
            break;
        case touch::BagPart::Set:
            if (character.expansion && spot.index != int(character.header.weapon_set != 0)) { send(cmd::SwapWeapons{}); touch_play_ui_click(touch::UiClick::Assignment, 200); }
            break;
        case touch::BagPart::Fill: touch_fill_belt(); break;
        case touch::BagPart::StashAll: touch_stash_all(); break;
        case touch::BagPart::MercValues: touch_merc_more = !touch_merc_more; break;
        case touch::BagPart::MercPotion: touch_heal_merc(); break;
        case touch::BagPart::Repair: bag.chosen = picked; touch_shop_tap(spot); break;
        case touch::BagPart::Gold:
        case touch::BagPart::SideGold:
            bag.gold_up = !gold_was_up;
            bag.gold = touch_trading() ? std::min<std::int64_t>(net_game->trade.our_gold, character.stats.get(d2d::d2s::kGold)) : 0;
            bag.gold_part = TouchBag::GoldPart::None;
            break;
        case touch::BagPart::Life: touch_globe_tap({ touch::kLife, -1 }); break;
        case touch::BagPart::Offer:
        case touch::BagPart::TheirOffer:
        case touch::BagPart::OfferAccept:
        case touch::BagPart::OfferCancel: touch_barter_tap(spot); break;
        default: touch_shop_tap(spot); break;
    }
}

void ClientSession::touch_bag_act(BagAction action) {
    auto& bag = touch_bag;
    const auto& stats = character.stats;
    const std::int64_t carried = stats.get(d2d::d2s::kGold), bank = stats.get(d2d::d2s::kGoldBank), most = stash_open ? std::max(carried, bank) : carried;
    const auto finish_gold = [&](int mode, std::int64_t limit) {
        // Half and All are of the purse it comes from.
        const std::int64_t from = mode == 4 ? bank : carried, wanted = bag.gold_part == TouchBag::GoldPart::Half ? from / 2 : bag.gold_part == TouchBag::GoldPart::All ? from : bag.gold;
        commit_gold(mode, std::min(wanted, std::max<std::int64_t>(limit, 0)));
        bag.gold_up = false;
    };
    switch (action) {
        case BagAction::Use:
            if (const auto* item = touch_bag_find(bag.chosen)) {
                const auto use = item_use(*item);
                if (item->location == places::kBelt) touch_drink(item->column % 4);
                else if (use.kind == ItemUseKind::Identify) identify_with = item->id;
                else if (item->code == "box") open_cube(item->id);
                else if (use.kind != ItemUseKind::None) send(cmd::UseItem{ item->id });
            }
            bag.chosen = -1;
            break;
        case BagAction::Place: if (const auto* item = touch_bag_find(std::exchange(bag.chosen, -1))) touch_work_place(*item); break;
        case BagAction::Offer: if (const auto* item = touch_bag_find(std::exchange(bag.chosen, -1))) touch_offer(*item, -1, -1); break;
        case BagAction::PutIn:
        case BagAction::TakeOut:
            if (const auto* item = touch_bag_find(std::exchange(bag.chosen, -1)))
                touch_bag_to_grid(*item, action == BagAction::TakeOut ? panels::kInventory : cube_open ? panels::kCube : panels::kStash);
            break;
        case BagAction::Drop:
            if (const auto* item = touch_bag_find(std::exchange(bag.sure, -1))) touch_bag_let_go(*item, 0.f, 0.f, true);
            break;
        case BagAction::Keep: bag.sure = -1; bag.ask.reset(); break;
        case BagAction::Buy:
        case BagAction::BuyFull: touch_buy(action == BagAction::BuyFull); break;
        case BagAction::Sell: if (const auto* item = touch_bag_find(std::exchange(bag.chosen, -1))) touch_sell(*item, false); break;
        case BagAction::Repair: if (const auto* item = touch_bag_find(std::exchange(bag.chosen, -1))) send(cmd::Repair{ item->id }); break;
        case BagAction::Give: if (const auto* item = touch_bag_find(std::exchange(bag.chosen, -1))) touch_give(*item); break;
        case BagAction::Yes:
            if (const auto ask = std::exchange(bag.ask, std::nullopt); ask == TouchBag::Ask::RepairAll) send(cmd::Repair{ -1 });
            else if (ask == TouchBag::Ask::Marked) {
                for (const int id : bag.marks) send(cmd::Sell{ id });
                bag.marks.clear();
                bag.several = false;
            } else if (const auto* item = touch_bag_find(bag.sure)) touch_sell(*item, true);
            bag.sure = -1;
            break;
        case BagAction::GoldLess: bag.gold = std::max<std::int64_t>(0, bag.gold - touch::gold_step(most)); bag.gold_part = TouchBag::GoldPart::None; break;
        case BagAction::GoldMore: bag.gold = std::min(most, bag.gold + touch::gold_step(most)); bag.gold_part = TouchBag::GoldPart::None; break;
        case BagAction::GoldHalf: bag.gold = (carried > 0 ? carried : most) / 2; bag.gold_part = TouchBag::GoldPart::Half; break;
        case BagAction::GoldAll: bag.gold = carried > 0 ? carried : most; bag.gold_part = TouchBag::GoldPart::All; break;
        case BagAction::GoldDrop: finish_gold(1, std::min(carried, std::int64_t(stats.get(d2d::d2s::kLevel)) * 10000)); break;
        case BagAction::GoldOffer: finish_gold(2, carried); break;
        case BagAction::GoldPutIn: finish_gold(3, std::min<std::int64_t>(carried, kStashGoldMax - bank)); break;
        case BagAction::GoldTakeOut: finish_gold(4, bank); break;
        case BagAction::Close:
            bag.put_down();
            identify_with = -1;
            break;
    }
}

namespace {
/** Where an item of the bag would be worn, instead of `compared` where that's one of two. */
auto worn_choice(const ClientSession& session, const d2d::d2s::Item& item, int compared) {
    const auto& scene = session.scene;
    const auto& character = session.character;
    const int cls = std::max(character.character_class, 0);
    const auto* grid = session.pad_grid(panels::kInventory);
    return equip_choice(scene->rules, character.items, item.id, d2d::game::wearer(*scene, cls, character.items, character.stats),
                        d2d::game::required_level(*scene, item, cls), grid->cols, grid->rows, compared);
}
}  // namespace

bool ClientSession::touch_bag_fits_worn(const d2d::d2s::Item& item) const { return worn_choice(*this, item, -1).slot >= 0; }

void ClientSession::touch_bag_double_tap(const d2d::d2s::Item& item) {
    const int compared = touch_bag_compared();
    touch_bag.chosen = touch_bag.beside = -1;
    if (touch_trading()) { if (in_bag(item)) touch_offer(item, -1, -1); return; }
    if (touch_work().shown()) { touch_work_place(item); return; }
    if (touch_merc_up() && in_bag(item)) { touch_give(item); return; }
    if (!in_bag(item)) { touch_bag_to_grid(item, panels::kInventory); return; }   // worn, in the belt, the stash or the cube: into the bag
    const auto use = item_use(item).kind;
    const bool shop = store.npc >= 0;                        // there, only its card reads, opens or drinks
    if ((use == ItemUseKind::Portal && !shop) || use == ItemUseKind::Identify) {                // a scroll goes in the belt too, but it's to be read
        touch_bag.chosen = item.id;
        touch_bag_act(BagAction::Use);
        return;
    }
    if (d2d::rules::beltable(scene->rules, item)) {
        auto trial = character.items;
        const int boxes = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
        if (d2d::rules::auto_belt(scene->rules, trial, item.id, boxes)) send(cmd::AutoBelt{ item.id });
        else touch_tell("No room in the belt");
        return;
    }
    const auto choice = worn_choice(*this, item, compared);
    if (choice.slot >= 0) { touch_bag_carry(item, { cmd::ToBody{ choice.slot } }); return; }
    if (choice.wearable) { touch_tell(touch_bag_refusal(item)); return; }
    touch_bag.chosen = item.id;
    if (use != ItemUseKind::None && !shop) touch_bag_act(BagAction::Use);
}

/** A dragged item let go: worn, in the belt, on a grid, or on the ground. `sure`: onto the ground, asked about already. */
void ClientSession::touch_bag_let_go(const d2d::d2s::Item& item, float x, float y, bool sure) {
    auto& bag = touch_bag;
    const auto& tables = scene->rules;
    const auto layout = touch_bag_layout();
    const auto side = touch_side();
    const auto spot = sure ? touch::BagSpot{} : touch_bag_spot(x, y);
    if (spot.part == touch::BagPart::Offer) {
        const auto [width, height] = d2d::rules::item_size(tables, item.code);
        const auto [column, row] = touch::offer_cell(touch_barter(), x, y, width, height);
        touch_offer(item, column, row);
        return;
    }
    if (touch_trading() && spot.part != touch::BagPart::Cell) return;   // nothing's dropped or worn there
    if (spot.part >= touch::BagPart::Work && spot.part <= touch::BagPart::WorkCancel) { touch_work_place(item); return; }
    if (spot.part >= touch::BagPart::Shop && spot.part <= touch::BagPart::Several) { touch_sell(item, false); return; }
    if (spot.part == touch::BagPart::None && store.npc >= 0) return;   // nothing's dropped at a shop
    auto others = character.items;
    std::erase_if(others, [&](const auto& other) { return other.id == item.id; });
    const float legacy_x = touch::to_legacy_x(x);
    const bool beside = touch_left_taken() && legacy_x >= float(panel_dx()) && legacy_x < float(panel_dx() + 320);
    // A swap needs somewhere for what it lifts.
    const auto fits_after = [&](int swapped, int panel, int column, int row) {
        const auto out = std::ranges::find(others, swapped, &d2d::d2s::Item::id);
        if (out == others.end()) return true;
        auto trial = others;
        const auto& displaced = *out;
        std::erase_if(trial, [&](const auto& other) { return other.id == swapped; });
        auto placed = item;
        placed.location = places::kStored;
        placed.panel = std::remove_cvref_t<decltype(placed.panel)>(panel);
        placed.column = std::remove_cvref_t<decltype(placed.column)>(column);
        placed.row = std::remove_cvref_t<decltype(placed.row)>(row);
        trial.push_back(placed);
        std::vector<const d2d::d2s::Item*> stored;
        for (const auto& other : trial) if (in_bag(other)) stored.push_back(&other);
        const auto* grid = pad_grid(panels::kInventory);
        const auto [width, height] = d2d::rules::item_size(tables, displaced.code);
        return d2d::rules::free_spot(tables, stored, grid->cols, grid->rows, width, height, true).first >= 0;
    };
    switch (spot.part) {
        case touch::BagPart::None:
            if (!sure && beside) return;                     // a panel of the game's own: back where it was
            if (!sure && touch_valuable(item)) { bag.sure = item.id; bag.ask = TouchBag::Ask::Drop; return; }
            bag.dropped = item.id;
            bag.dropped_until = wall_ms + kPickUpMs;
            touch_bag_carry(item, { cmd::Drop{ item.id } });
            return;
        case touch::BagPart::Worn:
        case touch::BagPart::Slot:
        case touch::BagPart::Set: {
            if (spot.part == touch::BagPart::Slot && !spare(spot.index)) {
                const auto worn = std::ranges::find_if(others, [&](const auto& other) { return other.location == places::kEquipped && other.slot == spot.index; });
                if (worn != others.end() && d2d::rules::takes_socket(tables, item, *worn)) { touch_bag_carry(item, { cmd::Socket{ worn->id } }); return; }
            }
            if (item.location == places::kEquipped && spot.part == touch::BagPart::Slot && spot.index == item.slot) return;
            const auto slots = touch_bag_slots(item);
            const int slot = touch::nearest_slot(layout, x, y, slots);
            if (slot < 0) {
                const auto why = !slots.empty() ? std::string("Doesn't fit") : item.location == places::kEquipped ? std::string("Doesn't fit") : touch_bag_refusal(item);
                touch_tell(why.empty() ? "This isn't worn" : why);
                return;
            }
            touch_bag_carry(item, { cmd::ToBody{ spare(slot) ? slot - kToSpare : slot } }, spare(slot));
            return;
        }
        case touch::BagPart::Merc: if (!touch_merc_wears(item)) touch_give(item); return;
        case touch::BagPart::Belt: {
            if (!d2d::rules::beltable(tables, item)) { touch_tell("Only potions and scrolls go in the belt"); return; }
            const int boxes = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
            int box = spot.index;                            // the lowest free one; a full column swaps its first
            for (int above = spot.index; above < boxes; above += 4)
                if (std::ranges::none_of(others, [&](const auto& other) { return other.location == places::kBelt && other.column == above; })) { box = above; break; }
            touch_bag_carry(item, { cmd::ToBelt{ box } });
            return;
        }
        case touch::BagPart::Fill:
            if (in_bag(item) && d2d::rules::beltable(tables, item)) send(cmd::AutoBelt{ item.id });
            return;
        case touch::BagPart::Cell:
        case touch::BagPart::SideCell: {
            const bool own = spot.part == touch::BagPart::Cell;
            const int panel = own ? panels::kInventory : cube_open ? panels::kCube : panels::kStash;
            const auto* grid = pad_grid(panel);
            const auto [width, height] = d2d::rules::item_size(tables, item.code);
            const auto [column, row] = own ? touch::bag_cell(layout, x, y, width, height) : touch::side_cell(side, x, y, width, height);
            if (item.location == places::kStored && item.panel == panel && item.column == column && item.row == row) return;
            using Drop = d2d::rules::HeldDrop;
            const auto drop = d2d::rules::held_on_grid(tables, others, item, panel, grid->cols, grid->rows, column, row,
                                                       scene->layouts().cube_layout.cols, scene->layouts().cube_layout.rows);
            switch (drop.kind) {
                case Drop::kPlace:
                    if (!fits_after(drop.target, panel, column, row)) { touch_tell("No room in the bag to swap"); return; }
                    touch_bag_carry(item, { cmd::ToGrid{ panel, column, row } });
                    return;
                case Drop::kStack: touch_bag_carry(item, { cmd::Stack{ drop.target } }); return;
                case Drop::kSocket: touch_bag_carry(item, { cmd::Socket{ drop.target } }); return;
                case Drop::kTome: touch_bag_carry(item, { cmd::ScrollToBook{ drop.target } }); return;
                case Drop::kCube: touch_bag_carry(item, { cmd::ToCube{ drop.target } }); return;
                case Drop::kCubeFull: touch_tell("The cube is full"); return;
                case Drop::kNone: touch_tell("No room there"); return;
            }
            return;
        }
        default: return;                                     // on the stone: back where it was
    }
}

void ClientSession::touch_bag_to_grid(const d2d::d2s::Item& item, int panel) {
    const auto [column, row] = pad_room(item, panel);
    if (column < 0) { touch_tell(panel == panels::kInventory ? "No room in the bag" : panel == panels::kCube ? "No room in the cube" : "No room in the stash"); return; }
    touch_bag_carry(item, { cmd::ToGrid{ panel, column, row } });
}

/** Whether a grid takes `item` there: free, a swap, a stack, a socket, a book or a cube with room. */
bool ClientSession::touch_bag_room_at(const d2d::d2s::Item& item, int panel, int column, int row) const {
    auto others = character.items;
    std::erase_if(others, [&](const auto& other) { return other.id == item.id; });
    const auto* grid = pad_grid(panel);
    const auto& cube = scene->layouts().cube_layout;
    const auto drop = d2d::rules::held_on_grid(scene->rules, others, item, panel, grid->cols, grid->rows, column, row, cube.cols, cube.rows);
    return drop.kind != d2d::rules::HeldDrop::kNone && drop.kind != d2d::rules::HeldDrop::kCubeFull;
}

/** The body slot or the belt column that would take what's dragged, as a number of its own; -1: neither. */
int ClientSession::touch_bag_lands(float x, float y) const {
    using touch::BagPart;
    const auto* item = touch_bag_find(touch_bag.press.item);
    const auto spot = touch_bag_spot(x, y);
    constexpr int kColumns = 100;                            // past the slots
    if (!item) return -1;
    if (spot.part >= BagPart::Work && spot.part <= BagPart::WorkCancel) return item->id != use_item.item && use_item_takes(*item) ? 2 * kColumns : -1;
    if (spot.part == BagPart::Belt) return d2d::rules::beltable(scene->rules, *item) ? kColumns + spot.index : -1;
    if (spot.part != BagPart::Worn && spot.part != BagPart::Slot && spot.part != BagPart::Set) return -1;
    return touch::nearest_slot(touch_bag_layout(), x, y, touch_bag_slots(*item));
}

/** Lifts `item`, then `steps`, with the sets switched where the spare one's hands are meant, and back again. */
void ClientSession::touch_bag_carry(const d2d::d2s::Item& item, std::vector<Command> steps, bool to_spare) {
    auto& bag = touch_bag;
    if (bag.moving >= 0) return;
    if (use_item.placed()) {                                 // the hand is the window's
        if (use_item.state == use_item::State::kWaiting || use_item.item != item.id) { touch_tell("Take the other item out first"); return; }
        use_item.state = use_item::State::kOpen;
        use_item.item = -1;
        bag.work_home.reset();
    }
    bool switched = false;
    std::vector<Command> all;
    const auto turn = [&](bool second) { if (std::exchange(switched, second) != second) all.emplace_back(cmd::SwapWeapons{}); };
    if (!(held && held->id == item.id)) {
        turn(item.location == places::kEquipped && spare(item.slot));
        const Command lift = touch_merc_wears(item) ? Command(cmd::MercItem{ item.slot }) : Command(cmd::ToCursor{ item.id });
        all.push_back(lift);
    }
    turn(to_spare);
    std::ranges::move(steps, std::back_inserter(all));
    turn(false);
    bag.moving = item.id;
    bag.home_set = character.header.weapon_set;
    bag.steps = std::move(all);
    touch_feel(touch::Feel::Click);
    bag.wait = TouchBag::Wait::None;
}

/** Every potion of the bag the belt takes, each column its own kind. */
void ClientSession::touch_fill_belt() {
    auto trial = character.items;
    const int boxes = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
    bool any = false;
    for (const auto& carried : character.items) {
        if (!in_bag(carried) || !(potion_code(carried.code) || scene->rules.potions.contains(carried.code)) || !d2d::rules::auto_belt(scene->rules, trial, carried.id, boxes)) continue;
        send(cmd::AutoBelt{ carried.id });
        any = true;
    }
    if (!any) touch_tell("No potions");
}

/** Each frame: gold's plus or minus held, and the next step of an item on its way. */
void ClientSession::drive_touch_bag() {
    using Wait = TouchBag::Wait;
    auto& bag = touch_bag;
    const bool shown = touch_bag_up();
    if (!shown) bag.clear();
    drive_touch_bag_hold();
    std::erase_if(bag.marks, [&](int id) {                   // worn or moved to the belt since
        const auto* item = touch_bag_find(id);
        return !item || !in_bag(*item) || !d2d::rules::sellable(scene->rules, *item);
    });
    if (bag.ask == TouchBag::Ask::Marked && bag.marks.empty()) bag.ask.reset();
    if (std::exchange(bag.beside_side, touch_side().shown()) != touch_side().shown()) bag.press.clear();   // what it was over has moved: the item stays
    if (bag.spin != 0 && bag.down.inside && std::int32_t(wall_ms - bag.spin_next) >= 0) {
        touch_bag_act(bag.spin > 0 ? BagAction::GoldMore : BagAction::GoldLess);
        bag.spin_next = wall_ms + kSpinMs;
    }
    const auto waits = [&](Wait what) {
        bag.wait = what;
        bag.wait_until = wall_ms + kStepMs;
    };
    const auto done = [&] {
        switch (bag.wait) {
            case Wait::None: return true;
            case Wait::Lifted: return held && held->id == bag.moving;
            case Wait::Placed: return !held || held->id != bag.moving;
            case Wait::Switched: return int(character.header.weapon_set) != bag.sets_before;
            case Wait::Stowed: return !held;
        }
        return true;
    }();
    if (!done) {
        if (std::int32_t(wall_ms - bag.wait_until) < 0) return;
        // Refused, or part of a stack left over: what's in the hand goes back to the bag, the sets to how they were.
        if (bag.moving >= 0 && int(character.header.weapon_set) != bag.home_set) send(cmd::SwapWeapons{});
        if (bag.wait == Wait::Lifted) { touch_tell("Not now"); bag.dropped = -1; }
        bag.steps.clear();
    }
    bag.wait = Wait::None;
    if (!bag.steps.empty()) {
        const Command next = std::move(bag.steps.front());
        bag.steps.erase(bag.steps.begin());
        if (std::holds_alternative<cmd::SwapWeapons>(next)) {
            bag.sets_before = character.header.weapon_set;
            waits(Wait::Switched);
        } else waits(std::holds_alternative<cmd::ToCursor>(next) || (std::holds_alternative<cmd::MercItem>(next) && std::get<cmd::MercItem>(next).slot > 0) ? Wait::Lifted : Wait::Placed);
        send(next);
        return;
    }
    bag.moving = -1;
    if (shown && drive_touch_barter()) { waits(Wait::Stowed); return; }
    if (shown && drive_touch_work()) return;
    drive_touch_stow();
    if (bag.moving >= 0) return;
    if (!held || !shown || bag.press.finger != -1) return;
    if (const auto [column, row] = pad_room(*held, panels::kInventory); column >= 0) {
        send(cmd::ToGrid{ panels::kInventory, column, row });
        waits(Wait::Stowed);
    }
}

void ClientSession::commit_gold(int mode, std::int64_t gold) {
    if (mode == 2) { if (net_game) net_game->trade_gold(std::uint32_t(gold)); }
    else if (gold > 0 && mode >= 3) {
        if (net_game) net_game->send_items({ d2d::net::d2gs::c2s::button(mode == 3 ? 0x14 : 0x13, std::uint16_t(gold >> 16), std::uint16_t(gold)) });
        else send(cmd::StashGold{ int(gold), mode == 3 });
    } else if (gold > 0) {
        if (net_game) net_game->send_items({ d2d::net::d2gs::c2s::drop_gold(net_game->self_id, std::uint32_t(gold)) });
        else send(cmd::DropGold{ int(gold) });
    }
}

}  // namespace d2d::client
