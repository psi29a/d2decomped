// SPDX-License-Identifier: GPL-3.0-or-later
// A trade with another player by touch: the question before it, and your offer over your bag with theirs beside it. netgame.hpp has
// the trade itself; where things are is barter.cpp's alone.
#include "input/touch/bag.hpp"
#include "input/touch/barter.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "netgame.hpp"
#include "scene.hpp"

#include <d2s_items.hpp>
#include <inventory.hpp>
#include <wear.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::client {

bool ClientSession::touch_trading() const {
    return net_game && net_game->trade.state >= 3 && touch::touch_interface_visible(touch_enabled, last_device);
}

auto ClientSession::touch_barter() const -> touch::BarterLayout {
    return touch_trading() && touch_bag_up() ? touch::barter_layout(touch_bag_layout()) : touch::BarterLayout{};
}

/** Over the game, which goes on under it; not while something else has the screen. */
auto ClientSession::touch_trade_ask() const -> touch::AskWindow {
    if (!net_game || net_game->trade.state < 1 || net_game->trade.state > 2 || !scene || !have_world || !touch::touch_interface_visible(touch_enabled, last_device)) return {};
    if (game_menu.open || controls.open || help.open || touch_arranging || touch_death_shown() || touch_quick_chat() || touch_talks() || touch_speaks()) return {};
    return touch::barter_ask(net_game->trade.state == 1);
}

bool ClientSession::touch_trade_ask_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    using touch::PagePart;
    const auto window = touch_trade_ask();
    if (!window.window.shown()) {
        const bool own = touch_trade_press.owns(finger);     // its question has gone
        if (own && phase != touch::Phase::Move) touch_trade_press = {};
        return own;
    }
    const touch::PageSpot spot{ window.yes.contains(x, y) ? PagePart::Yes : window.no.contains(x, y) ? PagePart::No : PagePart::Panel };
    if (phase == touch::Phase::Down) {
        if (!window.window.contains(x, y)) return false;
        if (touch_trade_press.finger == -1) touch_trade_press = { finger, spot, true };
        return true;
    }
    if (!touch_trade_press.owns(finger)) return false;
    touch_trade_press.inside = spot == touch_trade_press.spot;
    if (phase == touch::Phase::Move) return true;
    const auto press = std::exchange(touch_trade_press, {});
    if (phase != touch::Phase::Up || !press.inside || spot.part == PagePart::Panel) return true;
    touch_play_ui_click(touch::UiClick::Back, 3);
    if (net_game->trade.state == 1) net_game->trade_cancel();
    else if (spot.part == PagePart::Yes && use_item.open()) touch_tell("Cancel first");   // an item is in an NPC's window
    else net_game->trade_answer(spot.part == PagePart::Yes);
    return true;
}

auto ClientSession::touch_offer_places() const -> std::vector<touch::OfferPlace> {
    std::vector<touch::OfferPlace> places;
    if (net_game)
        for (const auto& item : net_game->trade.ours) {
            const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
            places.push_back({ int(item.column), int(item.row), width, height });
        }
    return places;
}

/** What's on a square of either offer; `id` its host's id, -1 with nothing there. */
auto ClientSession::touch_offered_at(const touch::BagSpot& spot, int& id) const -> const d2d::d2s::Item* {
    id = -1;
    if (!net_game || (spot.part != touch::BagPart::Offer && spot.part != touch::BagPart::TheirOffer)) return nullptr;
    const int column = spot.index % touch::kBagColumns, row = spot.index / touch::kBagColumns;
    const auto pressed = [&](const d2d::d2s::Item& item) {
        const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
        return column >= item.column && column < item.column + width && row >= item.row && row < item.row + height;
    };
    if (spot.part == touch::BagPart::Offer) {
        const auto found = std::ranges::find_if(net_game->trade.ours, pressed);
        if (found == net_game->trade.ours.end()) return nullptr;
        id = int(found->id);
        return &*found;
    }
    const auto found = std::ranges::find_if(net_game->store_items, [&](const auto& entry) { return pressed(entry.second); });
    if (found == net_game->store_items.end()) return nullptr;
    id = int(found->first);
    return &found->second;
}

/** The one of either offer whose card is up. */
auto ClientSession::touch_offered_item() const -> const d2d::d2s::Item* {
    if (touch_bag.offered < 0 || !touch_trading()) return nullptr;
    if (const auto own = std::ranges::find(net_game->trade.ours, touch_bag.offered, &d2d::d2s::Item::id); own != net_game->trade.ours.end()) return &*own;
    const auto theirs = net_game->store_items.find(std::uint32_t(touch_bag.offered));
    return theirs == net_game->store_items.end() ? nullptr : &theirs->second;
}

/** Lifts an item of the bag; once it's in the hand, drive_touch_barter() offers it. */
void ClientSession::touch_offer(const d2d::d2s::Item& item, int column, int row) {
    auto& bag = touch_bag;
    if (bag.moving >= 0 || bag.offering) return;
    const auto taken = touch_offer_places();
    const auto [width, height] = d2d::rules::item_size(scene->rules, item.code);
    if (column < 0) std::tie(column, row) = touch::offer_room(taken, width, height);
    if (!touch::offer_free(taken, { column, row, width, height })) { touch_tell("No room there"); return; }
    bag.put_down();
    bag.offering = TouchBag::Offering{ item.id, column, row };
    touch_bag_carry(item, {});
}

void ClientSession::touch_barter_tap(const touch::BagSpot& spot) {
    using touch::BagPart;
    const bool on_its_way = touch_bag.moving >= 0 || touch_bag.offering;
    if (spot.part == BagPart::OfferCancel) net_game->trade_cancel();
    else if (spot.part == BagPart::OfferAccept && net_game->trade.state == 7) touch_tell("Waiting for " + trade_partner());
    else if (spot.part == BagPart::OfferAccept && !on_its_way) net_game->trade_accept();
    else if (spot.part == BagPart::Offer || spot.part == BagPart::TheirOffer) {
        int id = -1;
        if (!touch_offered_at(spot, id)) return;
        touch_bag.offered = id;
    } else return;
    touch_play_ui_click(touch::UiClick::Inventory, spot.part == BagPart::OfferAccept ? 2 : 1);
}

/** Each frame, before the bag's own: a trade begun has the screen to itself, one ended leaves the bag. */
void ClientSession::drive_touch_trade() {
    const int now = net_game ? net_game->trade.state : 0, before = std::exchange(touch_traded, now);
    if (now >= 3 && before < 3) {
        touch_shut_pages();
        touch_input.clear();
        inv_open = true;
    } else if (now < 3 && before >= 3) {
        touch_bag.press.clear();                             // an item on its way or in the hand goes back to the bag by itself
        touch_bag.down = {};
        touch_bag.put_down();
        touch_bag.offering.reset();
    }
    if (now == 0) touch_trade_press = {};
}

/** Once nothing is on its way: true as what was lifted for the offer goes into it. */
bool ClientSession::drive_touch_barter() {
    const auto offering = std::exchange(touch_bag.offering, std::nullopt);
    if (!offering || !touch_trading() || !held || !hero.held || held->id != offering->item || hero.held->id != offering->item) return false;
    trade_offer(offering->column, offering->row);
    if (hero.held) return false;                             // the host doesn't know it: back in the bag
    held.reset();
    return true;
}

void ClientSession::draw_touch_trade_ask(const Canvas& framebuffer) const {
    using namespace touch_colours;
    const auto window = touch_trade_ask();
    if (!window.window.shown()) return;
    TouchPainter paint(framebuffer, *scene);
    const bool ours = net_game->trade.state == 1;
    const auto words = ours ? "Asking " + trade_partner() + " to trade" : trade_partner() + " wants to trade";
    if (!ours) { paint.fill({ 0.f, 0.f, touch::viewport_width, touch::viewport_height }, {}, .6f); paint.letters = 1.2f; }   // the game goes on under it
    paint.window(window.window);
    paint.well(window.words);
    const auto& font = paint.largest(words, window.words.width - 16.f, window.words.height);
    paint.words_centred(font, window.words.centre_x(), std::round(window.words.centre_y() - float(font.line_height()) * .5f), words, kLit);
    if (!ours) paint.stone_button(window.yes, "Accept", TouchPainter::Stone::Lit, touch_trade_press.on({ touch::PagePart::Yes }));
    paint.stone_button(window.no, ours ? "Cancel" : "Decline", TouchPainter::Stone::Plain, touch_trade_press.on({ touch::PagePart::No }));
}

}  // namespace d2d::client
