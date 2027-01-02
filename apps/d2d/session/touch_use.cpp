// SPDX-License-Identifier: GPL-3.0-or-later
// What's in reach, for a thumb: the button that gets, uses or talks, with the name of what it would take; in the fight and beside a page.
#include "input/touch/gestures.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/sign.hpp"
#include "session.hpp"
#include "session/touch_hold.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"

#include <colour_text.hpp>
#include <font.hpp>
#include <items/loot.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>

namespace d2d::client {
namespace {

/** What the button does with what is in reach. */
std::string_view use_label(const ClientSession& town, const ClientSession::PadPick& pick) {
    if (pick.kind == ClientSession::PadPick::kItem) return "Get";
    if (pick.kind == ClientSession::PadPick::kWarp) return "Enter";
    if (pick.id <= -3000) return "Get";
    if (pick.id >= 0 && town.level && std::size_t(pick.id) < town.level->npcs.size() && town.level->npcs[std::size_t(pick.id)].root != "objects") return "Talk";
    return "Use";
}

/** What the thing to use is, where it has a sign: a hand does for the rest. */
std::optional<touch::Sign> use_sign(const ClientSession& town, const ClientSession::PadPick& pick) {
    namespace works = d2d::rules::operate_fn;
    using touch::Sign;
    if (pick.kind == ClientSession::PadPick::kWarp) return Sign::Door;
    if (pick.kind != ClientSession::PadPick::kThing || pick.id < 0 || !town.level || std::size_t(pick.id) >= town.level->npcs.size()) return {};
    const auto& thing = town.level->npcs[std::size_t(pick.id)];
    if (thing.root != "objects") return Sign::Speech;
    switch (thing.operate_fn) {
        case works::kCasket: case works::kChest: case works::kTrapObject: case works::kStash: case works::kCubeChest: case works::kScrollChest: case works::kShaftChest:
        case works::kKhalimHeart: case works::kKhalimEye: case works::kKhalimBrain: return Sign::Chest;
        case works::kDoor: case works::kTrapDoor: case works::kSecretDoor: case works::kSlimeDoor: return Sign::Door;
        case works::kShrine: return Sign::Shrine;
        case works::kWaypoint: return Sign::Waypoint;
        default: return {};
    }
}

}  // namespace

void ClientSession::touch_use(const PadPick& pick) {
    if (pick.kind == PadPick::kItem) send(cmd::Pickup{ pick.id });
    else if (pick.kind == PadPick::kWarp) send(cmd::Move{ pick.x, pick.y, true });
    else if (pick.kind == PadPick::kThing) send(cmd::Interact{ pick.id });
}

/** Beside a page the game goes on: what lies there has its name, and the button stands by the stick. */
bool ClientSession::touch_beside() const {
    if (touch_page() == touch::Page::None || view.dead || npc_menu.npc >= 0 || speech.npc >= 0 || store.npc >= 0 || use_item.open() || touch_trading() || touch_effect.modal) return false;
    return !left_panel_open() && !touch_side().shown() && !loot_chooser.open && touch_page_ask == PageAsk::None && !touch_bag.gold_up;
}

auto ClientSession::touch_beside_box() const -> touch::Box {
    if (!touch_beside() || (touch_interact_pick.kind != PadPick::kItem && touch_interact_pick.kind != PadPick::kThing && touch_interact_pick.kind != PadPick::kWarp)) return {};
    const auto page = touch_page();
    auto box = touch::beside_use(touch::layout_boxes());
    const auto globe = page == touch::Page::Bag ? touch_bag_layout().life : touch::page_layout(page).box(touch::PagePart::Globe);
    if (globe.shown() && std::hypot(globe.centre_x() - box.centre_x(), globe.centre_y() - box.centre_y()) < (globe.width + box.width) * .5f + 6.f) box.y = globe.y - box.height - 6.f;
    const float edge = page == touch::Page::Bag ? touch_bag_layout().panel.x : touch::page_layout(page).frame.panel.x;
    const auto card = page == touch::Page::Bag ? touch_bag_card().box : touch::Box{};
    const bool covered = card.shown() && box.x < card.x + card.width && box.x + box.width > card.x && box.y < card.y + card.height && box.y + box.height > card.y;
    return covered || box.x + box.width > edge ? touch::Box{} : box;
}

/** A finger on that button: it does its work as it's let go. */
bool ClientSession::touch_beside_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    const auto box = touch_beside_box();
    const bool pressed = box.shown() && touch::past_rim(box, x, y) < touch::kButtonReach;
    if (phase == touch::Phase::Down) {
        if (!pressed || touch_beside_finger != -1) return false;
        touch_beside_finger = finger;
        return true;
    }
    if (finger != touch_beside_finger) return false;
    if (phase == touch::Phase::Move) return true;
    touch_beside_finger = -1;
    if (phase == touch::Phase::Up && pressed) touch_use(touch_interact_pick);
    return true;
}

/** The button, with the sign of what it works on or the controller's hand. Over it, the name. */
void ClientSession::draw_touch_use(const TouchPainter& paint, const touch::Box& box) const {
    using namespace touch_colours;
    if (!box.shown()) return;
    const auto& pick = touch_interact_pick;
    const auto caption = use_label(*this, pick);
    const auto& small = scene->font_small;
    const auto lying = pick.kind == PadPick::kItem ? std::ranges::find(view.ground, pick.id, &Loot::GroundItem::id) : view.ground.end();
    const auto reach = pick.kind == PadPick::kItem && touch_page() == touch::Page::None ? loot_choices(touch_player, view.player, true).size() : 0;
    if (reach > 1) paint.hold_ring(box, touch_get_hold.finger != -1 && touch_get_inside ? touch_hold_share(touch_get_hold.started, wall_ms, touch::kHoldMs) : 0.f);
    paint.round_button(box, touch_pressed(touch::kInteract) ? kSecond : kEdgeGold, [&](const touch::Box& inside) {
        if (const auto sign = use_sign(*this, pick)) paint.action_filled(inside, *sign);
        else paint.action(inside, skillpad::kInteract);
    });
    const float wide = float(small.measure(caption)) + 14.f;
    const touch::Box foot{ std::round(box.centre_x() - wide * .5f), std::round(box.y + box.height - 17.f), std::round(wide), 18.f };
    paint.plate(foot, kDimGold, 1.f);
    paint.words_centred(small, foot.centre_x(), std::round(foot.centre_y() - float(small.line_height()) * .5f), caption, kSecond);

    if (reach > 1) paint.badge(box, std::to_string(reach), kPlain, true);
    if (pick.kind == PadPick::kNone || touch_helping()) return;   // its place while the buttons are moved; Help has names of its own there
    // Whom or what: the words after the verb, a drop's in its own colour.
    std::string name = lying != view.ground.end() ? d2d::tbl::plain_text(lying->label) : pick_label(pick);
    if (lying == view.ground.end())
        for (const std::string_view verb : { "Pick up ", "Use ", "Talk to ", "Enter " })
            if (name.starts_with(verb)) { name.erase(0, verb.size()); break; }
    std::ranges::replace(name, '\n', ' ');
    if (name.empty() || name == caption) return;
    const auto& font = scene->font;
    const float width = float(font.measure(name)) + 20.f;
    const float left = std::max(touch::safe_inset.left + 4.f, std::min(box.centre_x() - width * .5f, box.x + box.width + 6.f - width));   // clear of the skills at its right
    touch::Box plate{ std::round(left), std::round(box.y - 30.f), std::round(width), 26.f };
    // Beside the bag it goes under the button where an item's card is over it, and nowhere if the life globe is there.
    const auto over = [&](const touch::Box& other) { return other.shown() && plate.x < other.x + other.width && plate.x + plate.width > other.x && plate.y < other.y + other.height && plate.y + plate.height > other.y; };
    if (touch_page() == touch::Page::Bag && over(touch_bag_card().box)) {
        plate.y = std::round(box.y + box.height + 6.f);
        if (over(touch_bag_layout().life)) return;
    }
    paint.plate(plate, kDimGold);
    const TouchColour colour = lying != view.ground.end() ? TouchPainter::legible(lying->rgb) : kPlain;
    paint.words_centred(font, plate.centre_x(), std::round(plate.centre_y() - float(font.line_height()) * .5f), name, colour);
}

}  // namespace d2d::client
