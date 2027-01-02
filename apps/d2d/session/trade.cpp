// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): the trade window with another player, for a game.exe host's trade (NetGame::Trade)
// and d2d's own LAN game's (View::trade). The rest is in this directory.
#include "render/canvas.hpp"
#include "session.hpp"

#include "items/cursor.hpp"
#include "panels/panels.hpp"
#include "session/lan_trade.hpp"

#include <d2gs/c2s.hpp>
#include <d2s_items.hpp>
#include <protocol.hpp>

#include <algorithm>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

namespace d2d::client {

// NetGame::Trade's states: 0 none, 1 we asked, 2 they asked us, 3 and up the window (5 they accepted, 7 we did).
auto ClientSession::trade_state() const -> int { return net_game ? net_game->trade.state : lan_trade_state(view.trade); }

// Accept, a request's or the window's.
auto ClientSession::trade_accept() -> void {
        if (!net_game) { if (const auto pressed = lan_trade_accept(view.trade)) send(*pressed); return; }
        auto& trade = net_game->trade;
        if (trade.state == 2) net_game->trade_answer(true);
        else if (trade.state >= 3 && trade.state != 7) net_game->trade_accept();
    }

// Decline, Cancel or Esc (0x4f 2).
auto ClientSession::trade_decline() -> void {
        if (!net_game) send(cmd::TradeButton{ cmd::TradeButton::cancel });
        else if (net_game->trade.state == 2) net_game->trade_answer(false);
        else net_game->trade_cancel();
    }

// The gold box's OK (FUN_004b9110: 0x4f 8). The host takes the accepts back itself.
auto ClientSession::trade_offer_gold(std::uint32_t gold) -> void {
        if (net_game) net_game->trade_gold(gold);
        else send(cmd::TradeButton{ cmd::TradeButton::gold, gold });
    }

// A click on our grid: the hand's item goes into the offer (0x18, buffer 2); an empty hand lifts the one there.
auto ClientSession::trade_grid_click(int mouse_x, int mouse_y) -> void {
        const auto& grid = scene->layouts().trade_layout[1];
        if (!net_game) {
            if (held) {
                const auto [column, row] = held_grid_cell(*scene, grid, *held, mouse_x, mouse_y);
                send(cmd::ToGrid{ d2d::d2s::item_panel::kTrade, column, row });
                return;
            }
            for (const auto& item : character.items) {
                if (item.location != d2d::d2s::item_location::kStored || item.panel != d2d::d2s::item_panel::kTrade) continue;
                const auto box = grid_rect(*scene, grid, item);
                if (mouse_x >= box[0] && mouse_x < box[0] + box[2] && mouse_y >= box[1] && mouse_y < box[1] + box[3]) { send(cmd::ToCursor{ item.id }); return; }
            }
            return;
        }
        if (!hero.held) return;
        const auto [column, row] = held_grid_cell(*scene, grid, *hero.held, mouse_x, mouse_y);
        const std::uint32_t held_id = net_cursor ? net_cursor : net_game->host_item(*hero.held);
        if (held_id == 0) return;
        net_game->send_items({ d2d::net::d2gs::c2s::cursor_to_grid(held_id, std::uint32_t(column), std::uint32_t(row), 2) });
        auto offered = *hero.held;
        offered.location = d2d::d2s::item_location::kStored;
        offered.panel = kOurOfferPanel;
        offered.column = column;
        offered.row = row;
        offered.id = int(held_id);
        net_game->trade.ours.push_back(std::move(offered));
        hero.held.reset();
        net_cursor = 0;
    }

// The request's box, or the window.
auto ClientSession::draw_player_trade(const Canvas& framebuffer, int mouse_x, int mouse_y) -> void {
        const int state = trade_state();
        if (state == 0) return;
        std::vector<d2d::d2s::Item> theirs, ours;
        std::string with;
        std::uint32_t their_gold = 0, our_gold = 0;
        if (net_game) {
            const auto& trade = net_game->trade;
            for (const auto& [id, stocked] : net_game->store_items) {
                theirs.push_back(stocked);
                theirs.back().location = d2d::d2s::item_location::kStored;
                theirs.back().panel = kTheirOfferPanel;
            }
            ours = trade.ours;
            with = trade.with_name;
            if (with.empty())
                if (const auto partner = net_game->units.find(trade.with); partner != net_game->units.end()) with = partner->second.name;
            their_gold = trade.their_gold; our_gold = trade.our_gold;
        } else {
            theirs = lan_trade_items(view.trade.theirs, kTheirOfferPanel);
            ours = lan_trade_items(character.items, kOurOfferPanel);
            with = view.trade.name;
            their_gold = std::uint32_t(std::max(view.trade.their_gold, 0)); our_gold = std::uint32_t(std::max(view.trade.our_gold, 0));
        }
        draw_trade(framebuffer, *scene, state, with.empty() ? std::string("Another player") : with, character.name, theirs, ours, their_gold,
                   our_gold, nullptr, mouse_x, mouse_y, nullptr, character.header.active_difficulty());
    }

}  // namespace d2d::client
