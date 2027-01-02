// SPDX-License-Identifier: GPL-3.0-or-later
// The bag for thumbs, drawn: its marble and worn frame, the items, the belt, gold, the card beside it.
#include "input/touch/bag.hpp"
#include "input/touch/barter.hpp"
#include "input/touch/belt.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/sign.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "netgame.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <dc6.hpp>
#include <font.hpp>
#include <gamedata.hpp>
#include <hire_list.hpp>
#include <inventory.hpp>
#include <item_price.hpp>
#include <item_text.hpp>
#include <number_text.hpp>
#include <rules.hpp>
#include <vendor.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {
namespace {

namespace places = d2d::d2s::item_location;
namespace panels = d2d::d2s::item_panel;

constexpr TouchColour kWornFill{ 58, 31, 18 }, kTarget{ 255, 181, 58 }, kUnfit{ 90, 22, 16 };
constexpr TouchColour kBehind{ 62, 62, 104 }, kChosen{ 122, 26, 18 };            // an item's squares, and the chosen one's

/** A part of a 320 x 432 panel, whose art is in four pieces: 256 + 64 wide, 256 + 176 high. */
d2d::dc6::Frame panel_part(const d2d::dc6::Sprite& art, std::uint32_t first, int left, int top, int width, int height) {
    d2d::dc6::Frame part;
    if (art.frames_per_direction() < first + 4 || width <= 0 || height <= 0) return part;
    part.width = std::uint32_t(width);
    part.height = std::uint32_t(height);
    part.pixels.resize(std::size_t(width) * std::size_t(height));
    for (int row = 0; row < height; ++row)
        for (int column = 0; column < width; ++column) {
            const int x = left + column, y = top + row;
            const auto& piece = art.frame(0, first + (x >= 256 ? 1 : 0) + (y >= 256 ? 2 : 0));
            const int inner_x = x % 256, inner_y = y % 256;
            if (x < 0 || y < 0 || inner_x >= int(piece.width) || inner_y >= int(piece.height)) continue;
            part.pixels[std::size_t(row) * std::size_t(width) + std::size_t(column)] = piece.pixels[std::size_t(inner_y) * piece.width + std::size_t(inner_x)];
        }
    return part;
}

touch::Box inset(const touch::Box& box, float margin) { return { box.x + margin, box.y + margin, box.width - 2 * margin, box.height - 2 * margin }; }

}  // namespace

namespace {

/** What's kept of the inventory's own art: its squares. */
struct BagArt {
    const d2d::dc6::Sprite* made_from = nullptr;
    d2d::dc6::Frame squares;
};
BagArt& bag_art(const Scene& scene) {
    static BagArt art;
    if (art.made_from != &scene.inv_panel || art.squares.width == 0) {
        art = { &scene.inv_panel, panel_part(scene.inv_panel, 4, 17, 254, 294, 118) };
    }
    return art;
}

/** `columns` x `rows` of the inventory's own squares, whole ones only: a 10 x 4 board of them, laid again where there are more. */
void draw_squares(const TouchPainter& paint, const Scene& scene, const touch::Box& grid, int columns, int rows, float cell) {
    paint.fill(grid, touch_colours::kDark);
    const auto& art = bag_art(scene).squares;
    if (art.width == 0) return;
    const float wide = float(art.width) / float(touch::kBagColumns), high = float(art.height) / float(touch::kBagRows);
    for (int top = 0; top < rows; top += touch::kBagRows)
        for (int left = 0; left < columns; left += touch::kBagColumns) {
            const auto across = float(std::min(touch::kBagColumns, columns - left)), down = float(std::min(touch::kBagRows, rows - top));
            paint.art({ grid.x + float(left) * cell, grid.y + float(top) * cell, across * cell, down * cell }, art, { .from = { 0.f, 0.f, across * wide, down * high } });
        }
}

/** An item on its squares: blue behind it, red and a gold edge while it's chosen. */
void draw_stored(const TouchPainter& paint, const d2d::d2s::Item& item, const touch::Box& box, bool chosen) {
    if (chosen) paint.fill(box, kChosen, .69f);
    else paint.fill(inset(box, 2.f), kBehind, .82f);
    paint.item(box, item, .03f, true);
    if (chosen) paint.outline(box, touch_colours::kSecond, 3);
}

float middle_of(const touch::Box& box, const d2d::font::Font& font) { return std::round(box.centre_y() - float(font.line_height()) * .5f); }

}  // namespace

/** The stash or the cube, in a panel of its own beside the bag's. */
void ClientSession::draw_touch_side(TouchPainter& paint, const d2d::d2s::Item* dragged) const {
    using namespace touch_colours;
    const auto side = touch_side();
    if (!side.shown()) return;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    const auto pressed = [&](touch::BagPart part) { return touch_bag.down.on({ BagButton::kPart, part, -1 }); };
    paint.panel(side.panel);
    if (cube_open) {
        const touch::Box title{ side.transmute.x, side.close.y, side.close.x - 8.f - side.transmute.x, side.close.height };
        paint.well(title);
        paint.words_centred(large, title.centre_x(), middle_of(title, large), "Horadric Cube", kLit);
        paint.icon_button(side.close, { .beside = true }, TouchPainter::Stone::Plain, pressed(touch::BagPart::SideClose));
        paint.bright_frame(inset(side.grid, -5.f), kWornFill);
        paint.stone_button(side.transmute, "Transmute", TouchPainter::Stone::Lit, pressed(touch::BagPart::Transmute));
    } else {
        paint.stone_button(side.all, "Stash All", TouchPainter::Stone::Plain, pressed(touch::BagPart::StashAll));
        const auto gold = with_commas(character.stats.get(d2d::d2s::kGoldBank));
        paint.icon_button(side.gold, { .words = gold, .sign = touch::Sign::Coins, .beside = true }, TouchPainter::Stone::Lit, pressed(touch::BagPart::SideGold));
    }
    draw_squares(paint, *scene, side.grid, side.columns, side.rows, side.cell);
    for (const auto& item : character.items) {
        if (item.location != places::kStored || item.panel != (cube_open ? panels::kCube : panels::kStash)) continue;
        const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
        const auto box = side.cells(item.column, item.row, width, height);
        if (dragged && item.id == dragged->id) { paint.fill(inset(box, 2.f), kDark, .7f); continue; }
        if (identify_with >= 0 && item.identified) paint.level = .34f;
        draw_stored(paint, item, box, item.id == touch_bag.chosen);
        paint.level = 1.f;
    }
}

/** What stands beside the bag: an item's card, a question, or the gold window. */
void ClientSession::draw_touch_card(const TouchPainter& paint) const {
    using namespace touch_colours;
    using Stone = TouchPainter::Stone;
    const auto card = touch_bag_card();
    if (!card.box.shown()) return;
    const auto& font = scene->font;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    const auto choice_pressed = [&](BagAction action) { return touch_bag.down.on({ BagButton::kChoice, touch::BagPart::None, int(action) }); };
    if (card.kind == BagCard::Kind::Gold) {
        using Part = TouchBag::GoldPart;
        const auto part = touch_bag.gold_part;                   // of whichever purse it's taken from
        if (stash_open) paint.fill({ 0.f, 0.f, touch_bag_layout().panel.x, touch::viewport_height }, {}, .55f);
        paint.window(card.box);
        const float high = 36.f * touch_bag_layout().scale;
        paint.well({ card.box.x + 24.f, std::round(card.title - high * .5f), card.box.width - 48.f, high });
        paint.words_centred(large, card.box.centre_x(), std::round(card.title - float(large.line_height()) * .5f), card.lines[0].text, kLit);
        paint.well(card.well);
        paint.words_centred(large, card.well.centre_x(), middle_of(card.well, large), stash_open && part == Part::Half ? "Half" : stash_open && part == Part::All ? "All" : with_commas(touch_bag.gold), kPlain);
        for (const auto& choice : card.choices) {
            const bool pressed = choice_pressed(choice.action);
            switch (choice.action) {
                case BagAction::GoldLess: if (stash_open) paint.minus_button(choice.box, true, pressed); else paint.sign_button(choice.box, false, pressed); break;
                case BagAction::GoldMore: if (stash_open) paint.plus_button(choice.box, true, pressed); else paint.sign_button(choice.box, true, pressed); break;
                case BagAction::Close: paint.stone_button(choice.box, choice.words, Stone::Plain, pressed); break;
                case BagAction::GoldHalf: paint.stone_button(choice.box, choice.words, part == Part::Half ? Stone::Lit : Stone::Plain, pressed); break;
                case BagAction::GoldAll: paint.stone_button(choice.box, choice.words, part == Part::All ? Stone::Lit : Stone::Plain, pressed); break;
                default: paint.stone_button(choice.box, choice.words, Stone::Lit, pressed); break;
            }
        }
        return;
    }
    paint.fill(card.box, kDark, .93f);
    paint.outline({ card.box.x - 1.f, card.box.y - 1.f, card.box.width + 2.f, card.box.height + 2.f }, kEdge, 2);
    float y = card.box.y + 10.f;
    for (std::size_t at = 0; at < card.lines.size(); ++at) {
        const auto& line = card.lines[at];
        if (int(at) == card.rule) {
            paint.fill({ card.box.x + 12.f, std::round(y + 5.f), card.box.width - 24.f, 2.f }, { 176, 144, 78 });
            y += 14.f;
        }
        if (line.change.empty()) paint.words_centred(line.large ? large : font, card.box.centre_x(), std::round(y), line.text, line.colour);
        else {
            static_cast<void>(paint.words(font, card.box.x + 15.f, std::round(y), line.text, kPlain));   // where they end isn't needed
            static_cast<void>(paint.words(font, card.box.x + card.box.width - 17.f - float(font.measure(line.change)), std::round(y), line.change, line.colour));
        }
        y += line.large ? float(large.line_height()) + card.line_high - float(font.line_height()) : card.line_high;
    }
    for (const auto& choice : card.choices)
        paint.stone_button(choice.box, choice.words, choice.action == BagAction::Keep || choice.action == BagAction::Close ? Stone::Plain : Stone::Lit, choice_pressed(choice.action));
}

/** What the hero wears, the belt and the gold. */
void ClientSession::draw_touch_worn(TouchPainter& paint, const touch::BagLayout& layout, const d2d::d2s::Item* dragged, const touch::BagSpot& over) {
    using namespace touch_colours;
    const auto& bag = touch_bag;
    const auto& font = scene->font;
    const float line_high = float(font.line_height());
    const auto pressed = [&](touch::BagPart part) { return bag.down.on({ BagButton::kPart, part, -1 }); };
    const auto fitting = dragged ? touch_bag_slots(*dragged) : std::vector<int>{};
    const bool on_worn = over.part == touch::BagPart::Worn || over.part == touch::BagPart::Slot || over.part == touch::BagPart::Set;
    const int goes_to = on_worn ? touch::nearest_slot(layout, bag.press.x, bag.press.y, fitting) : -1;
    const auto spare = [](int slot) { return slot > d2d::d2s::body_location::kLast; };
    // The two weapon sets' numbers over the hands: the one in hand is lit on both sides.
    for (std::size_t at = 0; character.expansion && at < layout.sets.size(); ++at) {
        const auto& box = layout.sets[at];
        const bool second = at % 2 == 1, in_hand = second == layout.second;
        paint.stone_button(box, {}, in_hand ? TouchPainter::Stone::Chosen : TouchPainter::Stone::Plain, bag.down.on({ BagButton::kPart, touch::BagPart::Set, int(at % 2) }));
        paint.numeral(touch::round_box(box.centre_x(), box.centre_y(), std::min(box.width, box.height) * .55f), second, in_hand ? kLit : kPlain);
        if (!in_hand && std::ranges::any_of(fitting, spare)) paint.outline(box, spare(goes_to) ? kSecond : kTarget, spare(goes_to) ? 4 : 2);
    }
    const int compared = touch_bag_compared();
    const auto wearer = d2d::game::wearer(*scene, std::max(character.character_class, 0), character.items, character.stats);
    const auto worn_in = [&](int slot) -> const d2d::d2s::Item* {
        const auto found = std::ranges::find_if(character.items, [&](const auto& item) { return item.location == places::kEquipped && item.slot == slot; });
        return found == character.items.end() ? nullptr : &*found;
    };
    const auto two_handed = [&](const d2d::d2s::Item* item) {
        const auto info = item ? scene->rules.item_info.find(item->code) : scene->rules.item_info.end();
        return info != scene->rules.item_info.end() && info->second.two_handed && !(info->second.one_or_two && character.character_class == d2d::d2s::kBarbarian);
    };
    for (int slot = 1; slot <= int(d2d::d2s::body_location::kLast); ++slot) {
        const auto& box = layout.slots[std::size_t(slot)];
        const bool fits = std::ranges::contains(fitting, slot);
        paint.ground(box, false);
        const auto* item = worn_in(slot);
        paint.level = (dragged && !fits) || (!dragged && use_item.open() && item && !use_item_takes(*item)) ? .34f : 1.f;
        const int other = d2d::rules::other_side(slot);
        const auto* across = item || other == 0 ? nullptr : worn_in(other);
        if (item && !(dragged && item->id == dragged->id)) paint.item(box, *item, .06f, true);
        else if (const float seen = paint.level; !item && two_handed(across) && slot != 6 && slot != 7) {   // a two-handed one fills both; any other empty slot is bare
            paint.level = seen * .3f;
            paint.item(box, *across, .06f, true);
            paint.level = seen;
        }
        if (item && !d2d::rules::requirements_hold(scene->rules, character.items, *item, wearer, d2d::game::required_level(*scene, *item, std::max(character.character_class, 0)))) paint.fill(inset(box, 1.f), kUnfit, .35f);
        const bool lit = item && (item->id == bag.chosen || item->id == compared);
        paint.well_edge(box);
        if (slot == goes_to || lit || fits) paint.outline(box, slot == goes_to || lit ? kSecond : kTarget, slot == goes_to ? 4 : 2);
        paint.level = 1.f;
    }

    // The belt's four columns, how full each is, and Fill.
    touch::BeltStock stock;
    for (const auto& item : character.items) if (item.location == places::kBelt) stock.add(item.column);
    const int rows = std::max(1, scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes / 4);
    const bool to_belt = dragged && d2d::rules::beltable(scene->rules, *dragged);
    for (std::size_t column = 0; column < layout.belt.size(); ++column) {
        const auto& box = layout.belt[column];
        const bool aimed = to_belt && over.part == touch::BagPart::Belt && over.index == int(column);
        paint.ground(box);
        const auto first = std::ranges::find_if(character.items, [&](const auto& item) { return item.location == places::kBelt && item.column == int(column); });
        const float foot = 22.f * layout.scale;
        if (first != character.items.end()) paint.item({ box.x, box.y + 3.f, box.width, box.height - foot - 3.f }, *first, .02f, true);
        const int count = stock.count(column);
        paint.words_centred(font, box.centre_x(), std::round(box.y + box.height - foot * .55f - line_high * .5f), std::to_string(count) + "/" + std::to_string(rows), count <= std::min(2, rows - 1) ? kLit : kPlain);
        const bool chosen = first != character.items.end() && first->id == bag.chosen;
        if (aimed || chosen || to_belt) paint.outline(box, aimed || chosen ? kSecond : kTarget, aimed ? 4 : 2);
    }
    using Stone = TouchPainter::Stone;
    paint.icon_button(layout.fill, { .words = "Fill", .sign = touch::Sign::Potion, .beside = true }, Stone::Plain, pressed(touch::BagPart::Fill));
    paint.icon_button(layout.gold, { .words = with_commas(character.stats.get(d2d::d2s::kGold)), .sign = touch::Sign::Coins, .beside = true }, bag.gold_up ? Stone::Chosen : Stone::Lit, pressed(touch::BagPart::Gold));
}

/** The mercenary's gear, name and values, and its potion's button over the game. */
void ClientSession::draw_touch_merc(TouchPainter& paint, const touch::BagLayout& layout, const d2d::d2s::Item* dragged, const touch::BagSpot& over) const {
    using namespace touch_colours;
    if (!view.merc_sheet) return;
    const auto& sheet = *view.merc_sheet;
    const auto& font = scene->font;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    const float line_high = float(font.line_height());
    const auto row = scene->mercs.find(character.header.merc_type);
    paint.well(layout.who);
    const float name_end = float(paint.words(large, layout.who.x + 10.f, middle_of(layout.who, large), merc_label, kLit));
    std::string skill;
    if (row != scene->mercs.end())
        if (const auto id = d2d::rules::hire_desc_string(row->second.hire_desc)) skill = d2d::rules::hire_description(string_id(*scene, id));
    const float skill_at = layout.who.x + layout.who.width - 12.f - float(font.measure(skill));
    if (!skill.empty()) static_cast<void>(paint.words(font, skill_at, middle_of(layout.who, font), skill, kOld));   // its end isn't needed
    std::string level_words = "Level " + std::to_string(sheet.level);
    // By its MonStats row, whose own name is a dummy's: Hireling.txt's words for them.
    const std::string_view kind = sheet.cls == 0x10f ? " Rogue Scout" : sheet.cls == 0x152 ? " Desert Mercenary" : sheet.cls == 0x167 ? " Iron Wolf" : sheet.cls == 0x230 || sheet.cls == 0x231 ? " Barbarian" : "";
    if (float(font.measure(level_words + std::string(kind))) < skill_at - name_end - 30.f) level_words += kind;
    paint.words_centred(font, std::round((name_end + skill_at) * .5f), middle_of(layout.who, font), level_words, kPlain);

    const auto takes = dragged && !touch_merc_wears(*dragged) ? touch_merc_takes(*dragged) : MercTakes{};
    const touch::Box title{ layout.worn.x, layout.worn.y, layout.worn.width, 68.f * layout.scale / 2.4f };
    paint.well(title);
    paint.words_centred(font, title.centre_x(), middle_of(title, font), "Equipped", kLit);
    const int compared = touch_bag_compared();
    for (int slot = 1; slot <= touch::kBodySlots; ++slot) {
        const auto& box = layout.slots[std::size_t(slot)];
        if (!box.shown()) continue;
        paint.ground(box, false);
        paint.level = dragged && takes.slot != slot && !takes.drinks ? .34f : 1.f;
        const auto found = std::ranges::find_if(character.merc_items, [&](const auto& item) { return item.slot == slot; });
        const auto* item = found == character.merc_items.end() ? nullptr : &*found;
        if (item && !(dragged && dragged->id == item->id)) paint.item(box, *item, .06f, true);
        paint.well_edge(box);
        const bool lit = item && (item->id == touch_bag.chosen || item->id == compared), aimed = takes.slot == slot && over.part == touch::BagPart::Merc;
        if (lit || takes.slot == slot) paint.outline(box, lit || aimed ? kSecond : kTarget, aimed ? 4 : 2);
        paint.level = 1.f;
    }
    if (takes.drinks) paint.outline(layout.worn, over.part == touch::BagPart::Merc ? kSecond : kTarget, 3);

    paint.well(layout.values);
    using Row = std::pair<std::string_view, std::string>;
    const auto number = [](std::int64_t value) { return d2d::tbl::format_int_commas(int(value)); };
    const std::array<Row, 6> first{ Row{ "Life", std::to_string(std::max(sheet.life, 0)) + " of " + std::to_string(sheet.max_life) }, Row{ "Damage", std::to_string(sheet.min) + "-" + std::to_string(sheet.max) },
                                    Row{ "Defense", number(sheet.defense) }, Row{ "Experience", number(sheet.exp) }, Row{ "Next Level", number(sheet.next) }, Row{ "More", "" } };
    const std::array<Row, 6> rest{ Row{ "Strength", number(sheet.str) }, Row{ "Dexterity", number(sheet.dex) }, Row{ "Resist fire", number(sheet.res[0]) }, Row{ "Resist cold", number(sheet.res[2]) },
                                   Row{ "Resist lightning", number(sheet.res[1]) }, Row{ "Resist poison", number(sheet.res[3]) } };
    const float step = layout.values.height / 6.2f;
    float y = layout.values.y + step * .6f;
    for (const auto& [words, value] : touch_merc_more ? rest : first) {
        const bool hint = value.empty();
        static_cast<void>(paint.words(font, layout.values.x + 12.f, std::round(y - line_high * .5f), words, hint ? kOld : kTitle));   // as above
        if (!hint) static_cast<void>(paint.words(font, layout.values.x + layout.values.width - 12.f - float(font.measure(value)), std::round(y - line_high * .5f), value, kPlain));
        y += step;
    }
    if (touch_merc_hurt() && !dragged) {
        const std::string words = "Heal " + merc_label;
        paint.stone_button(layout.potion, float(large.measure(words)) < layout.potion.width - 16.f ? words : "Heal", TouchPainter::Stone::Lit, touch_bag.down.on({ BagButton::kPart, touch::BagPart::MercPotion, -1 }));
    }
}

/** A store's stock beside the bag or in its place, and its buttons. */
void ClientSession::draw_touch_shop(TouchPainter& paint, const d2d::d2s::Item* dragged) const {
    using Stone = TouchPainter::Stone;
    const auto shop = touch_shop();
    if (!shop.shown()) return;
    const auto pressed = [&](touch::BagPart part, int index = -1) { return touch_bag.down.on({ BagButton::kPart, part, index }); };
    if (shop.alone) {
        paint.stone_button(shop.turn[0], touch_bag.several && !touch_bag.marks.empty() ? "Sell " + std::to_string(touch_bag.marks.size()) : "Shop", touch_bag.bag_side && !touch_bag.several ? Stone::Plain : Stone::Lit, pressed(touch::BagPart::Turn, 0));
        paint.stone_button(shop.turn[1], "Bag", touch_bag.bag_side ? Stone::Lit : Stone::Plain, pressed(touch::BagPart::Turn, 1));
        if (touch_bag.bag_side) return;
    }
    paint.panel(shop.panel);
    static constexpr std::array<std::string_view, 4> kTabs{ "Armor", "Weapons", "Weapons II", "Misc" };
    for (std::size_t tab = 0; tab < shop.tabs.size(); ++tab)
        paint.stone_button(shop.tabs[tab], kTabs[tab], store.tab == int(tab) ? Stone::Chosen : store.tabs[tab].empty() ? Stone::Dead : Stone::Plain, pressed(touch::BagPart::ShopTab, int(tab)), "Weapons II");
    if (shop.close.shown()) paint.icon_button(shop.close, { .words = "Close" }, Stone::Plain, pressed(touch::BagPart::ShopClose));

    draw_squares(paint, *scene, shop.grid, touch::ShopLayout::kSquares, touch::ShopLayout::kSquares, shop.cell);
    const auto wearer = d2d::game::wearer(*scene, std::max(character.character_class, 0), character.items, character.stats);
    const auto* chosen = touch_stock_item();
    for (const auto& item : store.tabs[std::size_t(std::clamp(store.tab, 0, 3))]) {
        const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
        const auto box = shop.cells(item.column, item.row, width, height);
        if (&item == dragged) { paint.fill(inset(box, 2.f), touch_colours::kDark, .7f); continue; }
        draw_stored(paint, item, box, &item == chosen);
        if (&item != chosen && !d2d::rules::requirements_hold(scene->rules, character.items, item, wearer, d2d::game::required_level(*scene, item, std::max(character.character_class, 0)))) paint.fill(inset(box, 2.f), kUnfit, .35f);
    }
    if (dragged && dragged != chosen) paint.outline(shop.grid, touch::shop_spot(shop, touch_bag.press.x, touch_bag.press.y).part != touch::BagPart::None ? touch_colours::kSecond : kTarget, 3);

    if (d2d::rules::is_repair_vendor(store.hc_idx) && !store.gamble) {
        const auto* own = touch_bag_find(touch_bag.chosen);
        paint.stone_button(shop.repair, "Repair", own && d2d::rules::needs_repair(scene->rules, *own) ? Stone::Lit : Stone::Plain, pressed(touch::BagPart::Repair));
        paint.stone_button(shop.repair_all, "Repair All", d2d::rules::repair_all_cost(scene->rules, store, character.items) > 0 ? Stone::Plain : Stone::Dead, pressed(touch::BagPart::RepairAll));
    }
    if (!net_game && touch_gambler == store.npc) paint.stone_button(shop.gamble, store.gamble ? "Trade" : "Gamble", Stone::Plain, pressed(touch::BagPart::Gamble));
    if (!store.gamble) paint.stone_button(shop.several, touch_bag.marks.empty() ? "Sell" : "Sell " + std::to_string(touch_bag.marks.size()), touch_bag.several ? Stone::Chosen : Stone::Plain, pressed(touch::BagPart::Several));
}

/** Both offers, the gold in them and the answers; the bag's own squares are under yours. */
void ClientSession::draw_touch_barter(TouchPainter& paint, const d2d::d2s::Item* dragged) const {
    using namespace touch_colours;
    using Stone = TouchPainter::Stone;
    constexpr TouchColour kYes{ 20, 84, 24 }, kYesEdge{ 110, 220, 100 };
    const auto barter = touch_barter();
    if (!barter.shown()) return;
    const auto& trade = net_game->trade;
    const auto& font = scene->font;
    const auto pressed = [&](touch::BagPart part) { return touch_bag.down.on({ BagButton::kPart, part, -1 }); };
    const auto line = [&](const touch::Box& box, const std::string& words, const TouchColour& colour) { paint.words_centred(font, box.centre_x(), middle_of(box, font), words, colour); };
    const auto heading = [&](const touch::Box& box, const std::string& words, float room) {
        const auto& large = paint.largest(words, room, box.height);
        static_cast<void>(paint.words(large, box.x + 12.f, middle_of(box, large), words, kLit));   // its end isn't needed
    };
    const auto partner = trade_partner();
    const bool they_accept = trade.state == 5, we_accept = trade.state == 7;
    paint.panel(barter.panel);
    paint.well(barter.heading);
    const auto gold = with_commas(trade.their_gold);
    const auto& number = scene->font24.line_height() > 0 ? scene->font24 : font;
    const float gold_wide = float(number.measure(gold)), high = barter.heading.height;
    static_cast<void>(paint.words(number, barter.heading.x + barter.heading.width - gold_wide - 14.f, middle_of(barter.heading, number), gold, kLit));   // as above
    const touch::Box coins{ barter.heading.x + barter.heading.width - gold_wide - 20.f - high, barter.heading.y, high, high };
    paint.figure(inset(coins, high * .16f), touch::Sign::Coins, 4);
    heading(barter.heading, partner + " offers", coins.x - barter.heading.x - 18.f);
    paint.well(barter.answer);
    if (they_accept) { paint.fill(inset(barter.answer, 2.f), kYes); paint.outline(barter.answer, kYesEdge, 2); }
    line(barter.answer, partner + (they_accept ? " accepts" : " is still choosing"), they_accept ? kLit : kPlain);
    TouchPainter large_words = paint;                        // the two that end it
    large_words.letters = 1.5f;
    large_words.stone_button(barter.accept, we_accept ? "Accepted" : "Accept Trade", we_accept ? Stone::Chosen : Stone::Lit, pressed(touch::BagPart::OfferAccept));
    large_words.letters = 1.15f;
    large_words.stone_button(barter.cancel, "Cancel", Stone::Plain, pressed(touch::BagPart::OfferCancel));
    paint.well(barter.own);
    heading(barter.own, "Your offer", barter.own.width - 24.f);
    paint.well(barter.told);
    line(barter.told, we_accept ? "Waiting for " + partner : "Drag items up to offer them", kPlain);

    const auto* shown = touch_offered_item();
    const auto wearer = d2d::game::wearer(*scene, std::max(character.character_class, 0), character.items, character.stats);
    const auto draw_one = [&](const touch::Box& offer, const d2d::d2s::Item& item, bool theirs) {
        const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
        const auto box = barter.cells(offer, item.column, item.row, width, height);
        draw_stored(paint, item, box, &item == shown);
        if (theirs && &item != shown && !d2d::rules::requirements_hold(scene->rules, character.items, item, wearer, d2d::game::required_level(*scene, item, std::max(character.character_class, 0)))) paint.fill(inset(box, 2.f), kUnfit, .35f);
    };
    draw_squares(paint, *scene, barter.theirs, touch::kBagColumns, touch::kBagRows, barter.cell);
    for (const auto& [id, item] : net_game->store_items) draw_one(barter.theirs, item, true);
    draw_squares(paint, *scene, barter.ours, touch::kBagColumns, touch::kBagRows, barter.cell);
    for (const auto& item : trade.ours) draw_one(barter.ours, item, false);
    if (dragged) paint.outline(barter.ours, kTarget, 3);
}

/** The item in the hand: it grows as it's lifted and stays under the finger. Its place. */
touch::Box ClientSession::draw_touch_carried(const TouchPainter& paint, const d2d::d2s::Item& item, float cell) const {
    constexpr float kGrowMs = 120.f;
    const auto& press = touch_bag.press;
    const float grown = std::clamp(float(wall_ms - press.lifted) / kGrowMs, 0.f, 1.f);
    const auto box = touch::carried_box(press.x, press.y, d2d::rules::item_size(scene->rules, item.code), cell, grown);
    paint.item(box, item, 0.f, true);
    return box;
}

void ClientSession::draw_touch_bag(TouchPainter& paint) {
    using namespace touch_colours;
    const auto& bag = touch_bag;
    const auto layout = touch_bag_layout();
    const auto& font = scene->font;
    const auto pressed = [&](touch::BagPart part) { return bag.down.on({ BagButton::kPart, part, -1 }); };

    // The free side first: the stick, and what a drag over it means.
    const bool dragging = bag.press.dragging && bag.press.item >= 0;
    const bool buying = dragging && bag.press.from.part == touch::BagPart::ShopCell;
    const auto* dragged = !dragging ? nullptr : buying ? touch_stock_item() : touch_bag_find(bag.press.item);
    const auto side = touch_side();
    const auto shop = touch_shop();
    const auto over = dragged ? touch_bag_spot(bag.press.x, bag.press.y) : touch::BagSpot{};
    const bool beside = touch_left_taken();
    const auto barter = touch_barter();
    if (!beside && !shop.shown() && !touch_work().shown() && !barter.shown()) draw_touch_stick(paint);
    paint.level = 1.f;
    draw_touch_side(paint, dragged);
    draw_touch_work(paint, dragged, over);
    draw_touch_shop(paint, dragged);
    if (shop.alone && !bag.bag_side) {
        if (!dragged) draw_touch_card(paint);
        else static_cast<void>(draw_touch_carried(paint, *dragged, shop.cell));
        draw_touch_told(paint, shop.grid.centre_x(), shop.grid.centre_y());
        return;
    }

    paint.panel(layout.panel);
    touch::PanelFrame frame;
    frame.scale = layout.scale;
    frame.panel = layout.panel;
    frame.close = layout.close;
    frame.tabs = layout.tabs;
    if (barter.shown()) paint.level = .34f;                  // the other pages wait till the trade ends
    draw_touch_tabs(paint, frame, layout.merc ? touch::Page::More : touch::Page::Bag, bag.down.inside && bag.down.finger != -1 && bag.down.spot.bag == touch::BagPart::Tab ? bag.down.spot.index : -1, pressed(touch::BagPart::Close));

    paint.level = 1.f;
    if (barter.shown()) {
        paint.icon_button(frame.close, { .words = "Close" }, TouchPainter::Stone::Plain, pressed(touch::BagPart::Close));
        draw_touch_barter(paint, dragged);
        paint.icon_button(layout.gold, { .words = with_commas(net_game->trade.our_gold), .sign = touch::Sign::Coins, .beside = true }, bag.gold_up ? TouchPainter::Stone::Chosen : TouchPainter::Stone::Lit, pressed(touch::BagPart::Gold));
    } else if (layout.merc) draw_touch_merc(paint, layout, dragged, over);
    else draw_touch_worn(paint, layout, dragged, over);
    draw_touch_life(paint, layout.life);

    // The bag's own squares.
    draw_squares(paint, *scene, layout.grid, touch::kBagColumns, touch::kBagRows, layout.cell);
    const auto cells = [&](int column, int row, int width, int height) {
        return touch::Box{ layout.grid.x + float(column) * layout.cell, layout.grid.y + float(row) * layout.cell, float(width) * layout.cell, float(height) * layout.cell };
    };
    for (const auto& item : character.items) {
        if (item.location != places::kStored || item.panel != panels::kInventory) continue;
        const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
        const auto box = cells(item.column, item.row, width, height);
        if (dragged && item.id == dragged->id) { paint.fill(inset(box, 2.f), kDark, .7f); continue; }
        if ((identify_with >= 0 && item.identified) || (use_item.open() && !use_item_takes(item))) paint.level = .34f;
        draw_stored(paint, item, box, item.id == bag.chosen);
        paint.level = 1.f;
        if (std::ranges::contains(bag.marks, item.id)) paint.outline(box, kLit, 4);
    }
    if (use_item.placed() && bag.work_home)                  // the place of the item in the window
        if (const auto* home = std::get_if<cmd::ToGrid>(&bag.work_home->to); home && home->panel == panels::kInventory && held) {
            const auto [width, height] = d2d::rules::item_size(scene->rules, held->code);
            paint.outline(inset(cells(home->col, home->row, width, height), 2.f), kDimGold, 1);
        }
    if (buying) paint.outline(layout.grid, over.part > touch::BagPart::None && over.part < touch::BagPart::Side ? kSecond : kTarget, 3);

    // The item in the hand, over everything but the line round where it would go.
    if (dragged) {
        const auto [width, height] = d2d::rules::item_size(scene->rules, dragged->code);
        const bool on_side = over.part == touch::BagPart::SideCell;
        const bool on_grid = on_side || (over.part == touch::BagPart::Cell && !buying);
        const auto [column, row] = !on_grid ? std::pair{ 0, 0 } : on_side ? touch::side_cell(side, bag.press.x, bag.press.y, width, height) : touch::bag_cell(layout, bag.press.x, bag.press.y, width, height);
        const auto lands = !on_grid ? touch::Box{} : on_side ? side.cells(column, row, width, height) : cells(column, row, width, height);
        const bool fits = on_grid && touch_bag_room_at(*dragged, !on_side ? panels::kInventory : cube_open ? panels::kCube : panels::kStash, column, row);
        const bool on_offer = over.part == touch::BagPart::Offer;
        if (on_offer) {
            const auto [place, line] = touch::offer_cell(barter, bag.press.x, bag.press.y, width, height);
            const auto box = barter.cells(barter.ours, place, line, width, height);
            const bool free = touch::offer_free(touch_offer_places(), { place, line, width, height });
            paint.fill(box, free ? kSecond : kFoe, .22f);
            paint.outline(box, free ? kSecond : kFoe, 3);
        }
        if (on_grid) paint.fill(lands, fits ? kSecond : kFoe, .22f);
        const auto carried = draw_touch_carried(paint, *dragged, layout.cell);
        if (const int slot = buying ? -1 : touch_bag_lands(bag.press.x, bag.press.y); slot >= 0 && slot < int(layout.slots.size())) paint.outline(layout.slots[std::size_t(slot)], kSecond, 4);
        if (on_grid) paint.outline(lands, fits ? kSecond : kFoe, 3);
        const bool on_panel = beside && touch::to_legacy_x(bag.press.x) >= float(panel_dx());
        const bool sells = !buying && over.part >= touch::BagPart::Shop && over.part <= touch::BagPart::Several;
        const bool buys = buying && over.part > touch::BagPart::None && over.part < touch::BagPart::Side;
        if (sells || buys || (over.part == touch::BagPart::None && !on_panel && !shop.shown() && !barter.shown())) {
            const float under = carried.y + carried.height + 6.f;
            const touch::Box plate{ std::round(carried.centre_x() - 75.f), under + 34.f > touch::viewport_height ? carried.y - 36.f : under, 150.f, 30.f };
            paint.well(plate);
            paint.words_centred(font, plate.centre_x(), middle_of(plate, font), sells ? "Sell" : buys ? "Buy" : "Drop", kLit);
        }
    }

    if (const auto box = touch_bag_pick_up(); box.shown()) paint.stone_button(box, "Pick Up", TouchPainter::Stone::Lit, bag.down.on({ BagButton::kPickUp }));
    if (!dragged) draw_touch_card(paint);
    draw_touch_bag_hold(paint);
    draw_touch_told(paint, layout.grid.centre_x(), layout.grid.centre_y());
}

}  // namespace d2d::client
