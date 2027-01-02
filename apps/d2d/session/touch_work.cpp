// SPDX-License-Identifier: GPL-3.0-or-later
// The window beside the bag for what an NPC or an object does to an item: Imbue, Add Sockets, Personalize, the staff's orifice.
// use_item.hpp has its states; a finger's asks are taken by drive_use_item, as the old panel's clicks are.
#include "input/touch/bag.hpp"
#include "input/touch/layout.hpp"
#include "items/use_item.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"

#include <d2s_items.hpp>
#include <dc6.hpp>
#include <font.hpp>
#include <protocol.hpp>

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

namespace body = d2d::d2s::body_location;
namespace places = d2d::d2s::item_location;

constexpr int kToSpare = body::kRightArmSwitch - body::kRightArm;
constexpr float kArtWide = 83.f, kArtHigh = 108.f;           // the old panel's picture in its slot, without the slot's bright edge

std::string titled(std::string words) {
    bool first = true;
    for (char& letter : words) {
        if (first) letter = char(std::toupper(static_cast<unsigned char>(letter)));
        first = letter == ' ';
    }
    return words;
}

}  // namespace

auto ClientSession::touch_work() const -> touch::WorkLayout {
    return use_item.open() && inv_open && !touch_trading() && touch_bag_up() ? touch::work_layout(touch_bag_layout()) : touch::WorkLayout{};
}

/** Puts `item` in the window: lifted from where it is, which stays free for it. One that's in already goes back first. */
void ClientSession::touch_work_place(const d2d::d2s::Item& item) {
    auto& bag = touch_bag;
    if (use_item.state == use_item::State::kWaiting || bag.moving >= 0 || (use_item.placed() && use_item.item == item.id)) return;
    bag.put_down();
    if (!use_item_takes(item)) { touch_tell(item.identified ? "This can't go here" : "Identify this first"); return; }
    if (use_item.placed()) {
        bag.work_next = item.id;
        touch_work_ask = TouchWorkAsk::TakeOut;
        return;
    }
    bag.work_home.reset();
    if (item.location == places::kEquipped) {
        const bool spare = item.slot >= body::kRightArmSwitch;
        bag.work_home = TouchBag::WorkHome{ cmd::ToBody{ spare ? item.slot - kToSpare : int(item.slot) }, spare };
    } else if (item.location == places::kStored) bag.work_home = TouchBag::WorkHome{ cmd::ToGrid{ int(item.panel), int(item.column), int(item.row) }, false };
    bag.work_item = item.id;
    touch_bag_carry(item, {});
}

void ClientSession::touch_work_tap(touch::BagPart part) {
    using touch::BagPart;
    const bool placed = use_item.state == use_item::State::kPlaced;
    if (use_item.state == use_item::State::kWaiting) return;
    if (part == BagPart::WorkCancel) touch_work_ask = TouchWorkAsk::Cancel;
    else if (part == BagPart::WorkDo && !placed) touch_tell("Put an item in first");
    else if (part == BagPart::WorkDo) touch_work_ask = TouchWorkAsk::Do;
    else if (part == BagPart::WorkSlot && placed) touch_work_ask = TouchWorkAsk::TakeOut;
}

/** Each frame, once nothing is on its way: true while the hand has something the bag isn't to put away. */
bool ClientSession::drive_touch_work() {
    auto& bag = touch_bag;
    if (use_item.placed()) return true;
    if (!held) {
        bag.work_item = -1;
        bag.work_home.reset();
        if (std::exchange(bag.work_leaves, false)) { inv_open = false; return true; }
        if (const auto* next = touch_bag_find(std::exchange(bag.work_next, -1)); next && use_item.open()) touch_work_place(*next);
        return bag.moving >= 0;
    }
    if (use_item.open() && std::exchange(bag.work_item, -1) == held->id) {
        touch_work_ask = TouchWorkAsk::Place;
        return true;
    }
    if (touch_work_ask == TouchWorkAsk::Place) return true;
    if (const auto home = std::exchange(bag.work_home, std::nullopt); home && bag.press.finger == -1) {
        touch_bag_carry(*held, { home->to }, home->spare);
        return true;
    }
    return false;
}

void ClientSession::draw_touch_work(const TouchPainter& paint, const d2d::d2s::Item* dragged, const touch::BagSpot& over) const {
    using namespace touch_colours;
    using Stone = TouchPainter::Stone;
    const auto work = touch_work();
    if (!work.shown()) return;
    const auto& font = scene->font;
    const auto middle_of = [](const touch::Box& box, const d2d::font::Font& with) { return std::round(box.centre_y() - float(with.line_height()) * .5f); };
    const auto pressed = [&](touch::BagPart part) { return touch_bag.down.on({ BagButton::kPart, part, -1 }); };
    const auto service = titled(string_id(*scene, use_item::service_label(use_item.hc_idx, use_item.kind)));
    const bool staff = use_item.kind == 0, waiting = use_item.state == use_item::State::kWaiting;
    paint.window(work.panel);
    paint.well(work.title);
    const std::string heading = staff ? "Horadric Staff" : service;
    const auto& large = paint.largest(heading, work.title.width - 16.f, work.title.height);
    paint.words_centred(large, work.title.centre_x(), middle_of(work.title, large), heading, kTitle);

    const auto& art = staff ? scene->horadric_panel : scene->use_item_panel;
    paint.fill(work.slot, kDark);
    if (art.frames_per_direction() > 0) {
        const float top = float(use_item::kPanelBottom) - float(art.frame(0, 0).height);
        paint.art(work.slot, art, 0, { .from = { float(use_item::kSlotX0 - use_item::kPanelX) + 3.f, float(use_item::kSlotY0) + 3.f - top, kArtWide, kArtHigh } });
    }
    const auto* inside = use_item.placed() && held && held->id == use_item.item ? &*held : nullptr;
    if (inside && inside != dragged) paint.item(work.slot, *inside, .16f, true);
    const bool fits = dragged && dragged != inside && use_item_takes(*dragged), aimed = fits && over.part >= touch::BagPart::Work && over.part <= touch::BagPart::WorkCancel;
    paint.outline(work.slot, aimed || inside ? kSecond : fits ? kGlow : kEdgeGold, aimed ? 4 : fits ? 3 : 2);

    paint.well(work.words);
    const auto words = waiting ? string_id(*scene, 0xd19) : staff ? std::string("Place the staff here to open the way to the tomb.") : string_id(*scene, use_item::instructions(use_item.hc_idx));
    const auto width = [&](char16_t code) { const auto* glyph = font.find(code); return glyph ? int(glyph->width) : 0; };
    std::vector<std::string> lines;
    float scale = 1.f, step = 0.f;
    for (const float larger : { 1.25f, 1.12f, 1.f }) {       // as large as the box has room for
        scale = larger;
        lines = d2d::font::wrap_edit_box(words, int((work.words.width - 20.f) / scale), width, scene->language);
        step = float(font.line_height()) * scale + 4.f;
        if (step * float(lines.size()) <= work.words.height - 2.f) break;
    }
    step = std::min(step, std::floor((work.words.height - 6.f) / float(std::max<std::size_t>(lines.size(), 1))));
    float y = std::round(work.words.centre_y() - (step * float(lines.size()) - 4.f) * .5f);
    for (const auto& line : lines) {
        paint.words_larger(font, work.words.centre_x(), y, line, kPlain, scale);
        y += step;
    }
    auto foot = paint;
    foot.letters = 1.2f;
    foot.stone_button(work.act, staff ? "Insert" : service, inside && !waiting ? Stone::Lit : Stone::Dead, pressed(touch::BagPart::WorkDo));
    foot.stone_button(work.cancel, "Cancel", waiting ? Stone::Dead : Stone::Plain, pressed(touch::BagPart::WorkCancel));
}

}  // namespace d2d::client
