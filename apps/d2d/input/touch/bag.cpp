// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/bag.hpp"

#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>
#include <utility>

namespace d2d::client::touch {
namespace {

constexpr float kMargin = 40.f;                              // the drawing's pixels, as PanelFrame::at takes them
constexpr float kLeast = .7f;                                // a square under 5.3 mm there is no thumb's
constexpr float kDragStart = 10.f;
constexpr float kShopWide = 1450.f, kLeastShop = .88f;       // a store's panel; its squares 5.3 mm at the least beside the bag
constexpr float kSideWide = 992.f;                           // the stash's, and the cube's

// The worn things round the hero, as the body has them: {slot, x, y, width, height}.
struct BodyPlace { int slot; float x, y, width, height; };
constexpr std::array<BodyPlace, 10> kBody{ {
    { 4, 40, 172, 300, 264 }, { 5, 1140, 172, 300, 264 }, { 10, 40, 444, 300, 192 }, { 9, 1140, 444, 300, 192 },
    { 1, 570, 24, 340, 190 }, { 3, 570, 222, 340, 264 }, { 8, 570, 494, 340, 142 },
    { 2, 918, 172, 214, 190 }, { 6, 348, 446, 214, 190 }, { 7, 918, 446, 214, 190 },
} };
constexpr std::array<std::array<int, 2>, 2> kHands{ { { 4, 5 }, { 11, 12 } } };   // the set in hand's, the other's
constexpr float kNearSlot = .25f;                            // of a slot's width: further off, a let go means no slot

std::pair<int, int> whole_cell(const Box& grid, float cell, int most_columns, int most_rows, float x, float y, int columns, int rows) {
    const auto place = [&](float along, int size, int most) { return std::clamp(int(std::lround(along / cell - float(size) * .5f)), 0, std::max(0, most - size)); };
    return { place(x - grid.x, columns, most_columns), place(y - grid.y, rows, most_rows) };
}

}  // namespace

BagLayout bag_layout(float left_edge, bool second) {
    BagLayout out;
    const auto frame = panel_frame(std::max(left_edge, viewport_width * .36f), kLeast);
    if (!frame.fits()) return out;
    const auto box_at = [&](float x, float y, float width, float height) { return frame.at(x, y, width, height); };
    out.scale = frame.scale;
    out.panel = frame.panel;
    out.tabs = frame.tabs;
    out.close = frame.close;
    out.second = second;
    out.worn = box_at(kMargin, 24, 1400, 612);
    for (std::size_t number = 0; number < out.sets.size(); ++number) out.sets[number] = box_at((number < 2 ? kMargin : 1140.f) + float(number % 2) * 152.f, 24, 148, 140);
    for (const auto& place : kBody) out.slots[std::size_t(place.slot)] = box_at(place.x, place.y, place.width, place.height);
    for (std::size_t column = 0; column < out.belt.size(); ++column) out.belt[column] = box_at(kMargin + float(column) * 140, 648, 132, 196);
    out.fill = box_at(600, 648, 416, 196);
    out.gold = box_at(1024, 648, 416, 196);
    out.life = globe_beside(frame);
    out.grid = box_at(kMargin, 856, 1400, 560);
    out.cell = out.grid.width / float(kBagColumns);
    return out;
}

BagLayout merc_layout(bool shield) {
    BagLayout out = bag_layout(0.f);
    if (!out.fits()) return out;
    PanelFrame frame;
    frame.scale = out.scale;
    frame.panel = out.panel;
    out.merc = true;
    out.sets = {};
    out.belt = {};
    out.slots = {};
    out.fill = out.gold = {};
    out.who = frame.at(kMargin, 24, 1400, 120);
    out.worn = frame.at(kMargin, 152, 832, 692);
    out.values = frame.at(880, 152, 560, 692);
    // Its hands, head and body: 4, 1, 3, and 5 before them where it has a shield.
    constexpr std::array kThree{ 4, 1, 3 };
    constexpr std::array kFour{ 4, 5, 1, 3 };
    const std::span<const int> slots = shield ? std::span<const int>(kFour) : std::span<const int>(kThree);
    const float step = 840.f / float(slots.size());
    for (std::size_t at = 0; at < slots.size(); ++at) out.slots[std::size_t(slots[at])] = frame.at(kMargin + float(at) * step, 228, step - 8.f, 616);
    out.potion = frame.at(-420, 1020, 385, 140);
    return out;
}

float bag_edge_at_shop() {
    constexpr float kWhole = kPanelWide / 2.4f, kBothWide = kWhole + kShopWide / 2.4f, kRim = kPanelEdge / 2.4f;
    const float room = viewport_width - safe_inset.left, cut = safe_inset.right;
    const float scale = std::min({ 1.f, room / kBothWide, (room - cut) / (kBothWide - kRim) });
    return scale < kLeastShop ? 0.f : viewport_width - std::max(kWhole * scale, (kWhole - kRim) * scale + cut);
}

ShopLayout shop_layout(const BagLayout& bag) {
    ShopLayout out;
    if (!bag.fits()) return out;
    PanelFrame frame;
    frame.scale = bag.scale;
    const float wide = kShopWide * bag.scale / 2.4f;
    out.alone = bag.panel.x - safe_inset.left < wide - 1.f;
    const float left = out.alone ? bag.panel.x : bag.panel.x - wide;
    frame.panel = { left, 0.f, out.alone ? bag.panel.width : wide, viewport_height };
    out.panel = frame.panel;
    if (out.alone) out.close = bag.close;
    for (std::size_t tab = 0; tab < out.tabs.size(); ++tab) out.tabs[tab] = frame.at(kMargin + float(tab) * 346.5f, 24, 338.5f, 160);
    out.grid = frame.at(kMargin, 196, 1200, 1200);
    out.cell = out.grid.width / float(ShopLayout::kSquares);
    const float wide_button = out.alone ? kPanelWide - kPanelEdge - 1252.f : 178.f;     // alone, on into the tabs' place
    out.repair = frame.at(1252, 196, wide_button, 216);
    out.repair_all = frame.at(1252, 420, wide_button, 216);
    out.gamble = frame.at(1252, 644, wide_button, 216);
    out.several = frame.at(1252, 868, wide_button, 216);
    if (out.alone) {
        const float width = std::min(170.f, bag.panel.x - safe_inset.left - 24.f), x = bag.panel.x - width - 12.f;
        out.turn = { Box{ x, 60.f, width, 64.f }, Box{ x, 136.f, width, 64.f } };
    }
    return out;
}

BagSpot shop_spot(const ShopLayout& shop, float x, float y) {
    if (!shop.shown()) return {};
    for (int side = 0; side < int(shop.turn.size()); ++side)   // beside the panel, over the game
        if (shop.turn[std::size_t(side)].contains(x, y)) return { BagPart::Turn, side };
    if (!shop.panel.contains(x, y)) return {};
    if (shop.close.contains(x, y)) return { BagPart::ShopClose };
    if (y < shop.tabs[0].y + shop.tabs[0].height + 6.f) {    // the whole strip, as the bag's
        for (int tab = int(shop.tabs.size()) - 1; tab > 0; --tab)
            if (x >= shop.tabs[std::size_t(tab)].x) return { BagPart::ShopTab, tab };
        return { BagPart::ShopTab, 0 };
    }
    if (shop.grid.contains(x, y)) return { BagPart::ShopCell };
    if (shop.repair.contains(x, y)) return { BagPart::Repair };
    if (shop.repair_all.contains(x, y)) return { BagPart::RepairAll };
    if (shop.gamble.contains(x, y)) return { BagPart::Gamble };
    if (shop.several.contains(x, y)) return { BagPart::Several };
    return { BagPart::Shop };
}

BagSpot bag_spot(const BagLayout& layout, float x, float y) {
    if (past_rim(layout.life, x, y) < 0.f) return { BagPart::Life };   // these two are over the game
    if (layout.merc && layout.potion.contains(x, y)) return { BagPart::MercPotion };
    if (!layout.panel.contains(x, y)) return {};
    PanelFrame frame;
    frame.panel = layout.panel;
    frame.tabs = layout.tabs;
    frame.close = layout.close;
    if (const int tab = frame.tab_at(x, y); tab >= 0) return tab == int(layout.tabs.size()) ? BagSpot{ BagPart::Close } : BagSpot{ BagPart::Tab, tab };
    for (int slot = 1; slot <= kBodySlots; ++slot)
        if (layout.slots[std::size_t(slot)].contains(x, y)) return { layout.merc ? BagPart::Merc : BagPart::Slot, slot };
    for (int number = 0; number < int(layout.sets.size()); ++number)
        if (layout.sets[std::size_t(number)].contains(x, y)) return { BagPart::Set, number % 2 };
    if (layout.worn.contains(x, y)) return layout.merc ? BagSpot{ BagPart::Merc, 0 } : BagSpot{ BagPart::Worn };
    if (layout.values.contains(x, y)) return { BagPart::MercValues };
    for (int column = 0; column < int(layout.belt.size()); ++column)
        if (layout.belt[std::size_t(column)].contains(x, y)) return { BagPart::Belt, column };
    if (layout.fill.contains(x, y)) return { BagPart::Fill };
    if (layout.gold.contains(x, y)) return { BagPart::Gold };
    if (layout.grid.contains(x, y)) return { BagPart::Cell };
    return { BagPart::Panel };
}

SideLayout side_layout(const BagLayout& bag, int columns, int rows, bool cube) {
    SideLayout out;
    if (!bag.fits() || columns <= 0 || rows <= 0) return out;
    PanelFrame frame;
    frame.scale = bag.scale;
    // The game's whole left side where that is narrower than drawn: its squares are smaller for it.
    const float wide = std::min(kSideWide, (bag.panel.x - safe_inset.left) * 2.4f / bag.scale), inner = wide - 2 * kMargin;
    frame.panel = { bag.panel.x - wide * bag.scale / 2.4f, 0.f, wide * bag.scale / 2.4f, viewport_height };
    out.columns = columns;
    out.rows = rows;
    out.panel = frame.panel;
    const Box room = cube ? frame.at((wide - 510.f) * .5f, 250, 510, 680) : frame.at(kMargin, 172, inner, 1216);
    out.cell = std::min(room.width / float(columns), room.height / float(rows));
    out.grid = { room.x + (room.width - out.cell * float(columns)) * .5f, room.y, out.cell * float(columns), out.cell * float(rows) };
    if (cube) {
        out.close = frame.at(wide - kMargin - 136.f, 24, 136, 136);
        out.transmute = frame.at((wide - 730.f) * .5f, 1000, 730, 232);
    } else {
        out.gold = frame.at(kMargin, 24, inner - 372.f, 136);
        out.all = frame.at(wide - kMargin - 364.f, 24, 364, 136);
    }
    return out;
}

BagSpot side_spot(const SideLayout& side, float x, float y) {
    if (!side.shown() || !side.panel.contains(x, y)) return {};
    if (side.close.shown() && x >= side.close.x - 12.f && y < side.close.y + side.close.height + 4.f) return { BagPart::SideClose };
    if (side.all.contains(x, y)) return { BagPart::StashAll };
    if (side.gold.contains(x, y)) return { BagPart::SideGold };
    if (side.transmute.contains(x, y)) return { BagPart::Transmute };
    return { side.grid.contains(x, y) ? BagPart::SideCell : BagPart::Side };
}

WorkLayout work_layout(const BagLayout& bag) {
    WorkLayout out;
    if (!bag.fits()) return out;
    PanelFrame frame;
    frame.scale = bag.scale;
    constexpr float kWide = 1040.f, kLeastWide = 620.f;      // two buttons of 9 mm and their words
    const float wide = std::min(kWide, (bag.panel.x - safe_inset.left) * 2.4f / bag.scale), inner = wide - 2 * kMargin;
    if (wide < kLeastWide) return out;
    frame.panel = { bag.panel.x - wide * bag.scale / 2.4f, 0.f, wide * bag.scale / 2.4f, viewport_height };
    out.panel = frame.panel;
    const float across = std::min(696.f, inner), high = across * 934.f / 720.f, first = std::round(inner * .635f);
    out.title = frame.at(kMargin, 24, inner, 100);
    out.slot = frame.at((wide - across) * .5f, 136 + (903.f - high) * .5f, across, high);
    out.words = frame.at(kMargin, 1052, inner, 176);
    out.act = frame.at(kMargin, 1236, first, 180);
    out.cancel = frame.at(kMargin + first + 8.f, 1236, inner - first - 8.f, 180);
    return out;
}

BagSpot work_spot(const WorkLayout& work, float x, float y) {
    if (!work.shown() || !work.panel.contains(x, y)) return {};
    if (work.act.contains(x, y)) return { BagPart::WorkDo };
    if (work.cancel.contains(x, y)) return { BagPart::WorkCancel };
    return { work.slot.contains(x, y) ? BagPart::WorkSlot : BagPart::Work };
}

GoldWindow gold_window(const BagLayout& bag, bool stash) {
    GoldWindow out;
    const auto box_at = [&](float x, float y, float width, float height) {   // logical units on the drawing, whose panel starts at 637.5
        return Box{ bag.panel.x + (x - 637.5f) * bag.scale, y * bag.scale, width * bag.scale, height * bag.scale };
    };
    if (stash) {
        out = { box_at(154.2f, 125, 375, 366.7f), box_at(181.7f, 187.5f, 70.8f, 70.8f), box_at(260.8f, 193.8f, 161.7f, 58.3f), box_at(430.8f, 187.5f, 70.8f, 70.8f), box_at(181.7f, 268.8f, 157.5f, 64.6f),
                box_at(344.2f, 268.8f, 157.5f, 64.6f), box_at(181.7f, 339.6f, 157.5f, 64.6f), box_at(344.2f, 339.6f, 157.5f, 64.6f), box_at(181.7f, 410.4f, 320, 54.2f), 163.f * bag.scale };
    } else {
        out = { box_at(287, 175, 325, 333), box_at(315, 238, 71, 70), box_at(392, 244, 116, 57), box_at(514, 238, 71, 70), box_at(315, 322, 132, 60), box_at(453, 322, 132, 60), box_at(315, 408, 132, 66), {}, box_at(453, 408, 132, 66), 214.f * bag.scale };
    }
    // Whole on the screen, over the bag's edge where the game's side is narrow.
    const float over = std::max(0.f, safe_inset.left + 4.f - out.window.x);
    for (Box* box : { &out.window, &out.minus, &out.amount, &out.plus, &out.half, &out.all, &out.act, &out.other, &out.cancel }) if (box->shown()) box->x += over;
    return out;
}

std::pair<int, int> bag_cell(const BagLayout& layout, float x, float y, int columns, int rows) { return whole_cell(layout.grid, layout.cell, kBagColumns, kBagRows, x, y, columns, rows); }

std::pair<int, int> side_cell(const SideLayout& side, float x, float y, int columns, int rows) { return whole_cell(side.grid, side.cell, side.columns, side.rows, x, y, columns, rows); }

float card_top(float middle, float high, float clear_of, float highest, float lowest) {
    const float last = std::max(highest, lowest - high);
    return std::round(std::clamp(middle - high * .5f, std::clamp(clear_of, highest, last), last));
}

Box carried_box(float x, float y, std::pair<int, int> size, float cell, float grown) {
    constexpr float kLarger = 1.4f, kShortest = 116.f, kHeldAt = .72f;   // the finger that far down it
    const float most = viewport_height * .42f, longest = float(std::max({ size.first, size.second, 1 }));
    const float full = std::min(std::max(cell * kLarger, kShortest / longest), most / float(std::max(size.second, 1)));
    const float scale = cell + (full - cell) * grown;
    const float wide = std::round(float(size.first) * scale), high = std::round(float(size.second) * scale);
    const float left = std::clamp(x - wide * .5f, safe_inset.left, viewport_width - safe_inset.right - wide);
    const float top = std::clamp(y - high * (.5f + (kHeldAt - .5f) * grown), safe_inset.top, viewport_height - high);
    return { std::round(left), std::round(top), wide, high };
}

int nearest_slot(const BagLayout& layout, float x, float y, std::span<const int> slots) {
    int best = -1;
    float least = 0.f;
    const auto off = [&](const Box& box) { return std::hypot(std::max(0.f, std::abs(x - box.centre_x()) - box.width * .5f), std::max(0.f, std::abs(y - box.centre_y()) - box.height * .5f)); };
    for (const int slot : slots) {
        const auto& box = layout.slots[std::size_t(slot)];
        float away = box.shown() ? off(box) : box.width;
        bool reached = box.shown() && away <= box.width * kNearSlot;
        if (!layout.merc && std::ranges::any_of(layout.sets, [&](const Box& number) { return number.contains(x, y); })) reached = false;
        for (std::size_t set = 0; set < kHands.size(); ++set)    // on a set's number: that hand's side first, the other where only it fits
            for (std::size_t hand = 0; hand < 2; ++hand) {
                const std::size_t number = std::size_t(layout.second) ^ set;
                if (kHands[set][hand] != slot || layout.merc || !(layout.sets[number].contains(x, y) || layout.sets[number + 2].contains(x, y))) continue;
                reached = true;
                away = layout.sets[number + 2 * hand].contains(x, y) ? 0.f : 1.f;
            }
        if (!reached) continue;
        if (best < 0 || away < least) { least = away; best = slot; }
    }
    return best;
}

std::int64_t gold_step(std::int64_t most) {
    std::int64_t step = 1;
    while (step * 20 <= most) step *= 10;
    return step;
}

bool BagPress::move(float at_x, float at_y) {
    x = at_x;
    y = at_y;
    if (dragging || std::hypot(x - start_x, y - start_y) <= kDragStart) return false;
    dragging = true;
    return true;
}

} // namespace d2d::client::touch
