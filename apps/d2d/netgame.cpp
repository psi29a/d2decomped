// SPDX-License-Identifier: GPL-3.0-or-later
#include "netgame.hpp"

#include "game_api.hpp"
#include "panels/party.hpp"
#include "session/item_reconcile.hpp"
#include "session/roster_click.hpp"

#include <ansi.hpp>
#include <d2gs/bit_buffer.hpp>
#include <d2gs/c2s.hpp>
#include <d2gs/c2s_names.hpp>
#include <d2gs/exe_tables.hpp>
#include <d2gs/near_positions.hpp>
#include <d2gs/s2c.hpp>
#include <d2gs/s2c_names.hpp>
#include <d2gs/wire.hpp>
#include <d2s_items.hpp>
#include <join.hpp>
#include <log.hpp>
#include <monster_ids.hpp>
#include <player_relations.hpp>
#include <shake.hpp>
#include <tcp.hpp>

#include <algorithm>
#include <array>
#include <bitset>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <expected>
#include <filesystem>
#include <format>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using d2d::net::d2gs::read_name;
using d2d::net::d2gs::read_u16;
using d2d::net::d2gs::read_u32;

auto key(int type, std::uint32_t id) -> std::uint64_t { return std::uint64_t(type) << 32 | id; }

// States.txt cloak_of_shadows (FUN_004d87e0).
constexpr int kCloakOfShadowsState = 153;

// The S->C ids NetGame acts on (the net log's "used").
auto used_ids() -> std::bitset<256> {
    std::bitset<256> used;
    for (const int id : { 0x89, 0x75, 0x7f, 0x8d, 0x10, 0x26, 0x5a, 0x01, 0x02, 0x03, 0x04, 0x06, 0x09, 0x27, 0x5d, 0x81, 0x9c, 0x9d, 0x42, 0x19, 0x1a, 0x1b, 0x1c, 0x1d, 0x1e, 0x1f, 0x0a, 0x0c, 0x0d, 0x0f, 0x15, 0x18, 0x0e, 0x28, 0x77, 0x78, 0x79, 0x82, 0x8b, 0x8c, 0x8e, 0x65, 0x2c, 0x51, 0x59, 0x5b, 0x5c, 0x67, 0x68, 0x69, 0x6a, 0x6b, 0x6c, 0x6d, 0x95, 0x96, 0xac, 0xab, 0xaf, 0xb3, 0xb4, 0x7a })
        used.set(std::size_t(id));
    return used;
}

// d2d.log's view of the stream (the net log file has all of it):
// warning for an id nobody has looked at, debug every packet, trace bytes.
auto log_packet(std::string_view arrow, std::string_view name, const d2d::net::Bytes& packet) -> void {
    if (packet.empty()) return;
    auto bytes = [&] { std::string out; for (const auto byte : packet) out += std::format(" {:02x}", byte); return out; };
    if (name.empty()) d2d::log::warn("net: {} {:02x} unknown ({} bytes):{}", arrow, packet[0], packet.size(), bytes());
    else d2d::log::debug("net: {} {:02x} {} ({} bytes)", arrow, packet[0], name, packet.size());
    if (d2d::log::enabled(d2d::log::Level::trace)) d2d::log::trace("net: {} {:02x}{}", arrow, packet[0], bytes());
}

auto steady_ms() -> std::uint32_t {
    static const auto start = std::chrono::steady_clock::now();
    return std::uint32_t(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count());
}

constexpr float kWalkSubtilesPerSec = d2d::game::cells_per_sec(6) * 5;   // a player's walk (6)
// The host walks us at most about 0x32 subtiles in one go; a target further
// off gets a 0x15 snap back (live 2026-10-18: none under 45 out, most past
// 50). A longer walk goes in legs this long.
constexpr float kWalkReach = 40;
// A run: velocitypercent + run * 100 / walk - 100 (FUN_00620e80), every class's 9 / 6.
constexpr float kRunSubtilesPerSec = d2d::game::cells_per_sec(9) * 5;
// A walking monster's path to a unit is rebuilt every second client frame
// (40 ms each) toward where the target is then (FUN_004b13a0 -> FUN_00649210).
// FUN_00649210 asks unit +0xc8 bit 13, which two of FUN_004aff60's commands set
// (FUN_006491b0(unit, 1) at 0x4b0106, 0x4b0168) and others clear (0).
constexpr std::uint32_t kFollowRepathMs = 80;

} // namespace

NetGame::NetGame(d2d::net::JoinSession joined, d2d::net::TcpConnection socket, const std::filesystem::path& log_path)
    : session(std::move(joined)), connection(std::move(socket)), log(log_path, used_ids()) {}

auto NetGame::join(const std::string& host, const std::filesystem::path& game_exe, std::vector<std::uint8_t> save,
                   const std::filesystem::path& log_path, int timeout_ms, const d2d::d2s::ItemTables* item_tables, bool auto_party,
                   std::vector<std::pair<int, int>> send_bits, std::vector<std::array<std::uint8_t, 16>> monster_parts,
                   std::uint8_t language, const std::filesystem::path& ignore_file)
    -> std::expected<std::unique_ptr<NetGame>, JoinError> {
    const auto tables = d2d::net::d2gs::load_exe_tables(game_exe);
    if (!tables) return std::unexpected(JoinError{ tables.error() });
    auto session = d2d::net::JoinSession::create(*tables, std::move(save), language);
    if (!session) return std::unexpected(JoinError{ session.error() });
    auto connection = d2d::net::TcpConnection::connect(host, 4000, 5000);
    if (!connection) return std::unexpected(JoinError{ connection.error(), true });
    std::unique_ptr<NetGame> game(new NetGame(std::move(*session), std::move(*connection), log_path));
    game->language = language;
    game->item_tables = item_tables;
    game->auto_party = auto_party;
    game->stat_send_bits = std::move(send_bits);   // before the first 0xaa: join pumps the world in
    if (!ignore_file.empty()) game->ignored.open(ignore_file);   // and the first 0x26 (FUN_00611560 reads it as it's made)
    game->monster_parts = std::move(monster_parts);   // and the first 0xac (the bosses near where we land)
    game->log.note("joining " + host + " as " + game->session.name());
    const auto deadline = steady_ms() + std::uint32_t(timeout_ms);
    while (game->session.state() != d2d::net::JoinState::InGame) {
        if (steady_ms() > deadline) return std::unexpected(JoinError{ "the host didn't put us in the game within " + std::to_string(timeout_ms / 1000) + " s" });
        game->pump(steady_ms(), 0);
        if (game->closed()) {
            if (game->session.state() == d2d::net::JoinState::Refused)
                return std::unexpected(JoinError{ "the host refused the join (reason " + std::to_string(game->session.refused_reason()) + ")",
                                                  false, game->session.refused_reason() });
            return std::unexpected(JoinError{ std::string("the join ended: ") + d2d::net::join_state_name(game->session.state()) + " " + game->session.desync_reason() });
        }
    }
    game->log.note("in the game: map seed " + std::to_string(game->map_seed) + ", difficulty " + std::to_string(game->difficulty));
    return game;
}

auto NetGame::send(const std::vector<d2d::net::Bytes>& packets) -> void {
    for (const auto& packet : packets) {
        // FUN_00478350: a packet the same as the last one sent within 200 ms
        // is dropped (a held button doesn't flood).
        const auto now = steady_ms();
        if (packet == last_sent && now - last_sent_ms < 200) continue;
        last_sent = packet;
        last_sent_ms = now;
        log_packet("C>S", d2d::net::d2gs::c2s_name(packet[0]), packet);
        log.to_host(packet);
        if (auto sent = connection.send(packet); !sent) log.note("send failed: " + sent.error());
    }
}

auto NetGame::steady_now() -> std::uint32_t { return steady_ms(); }

auto NetGame::trade_answer(bool accept) -> void {
    send({ d2d::net::d2gs::c2s::click_button(accept ? 3 : 2) });
    trade.state = accept ? 3 : 0;
}

auto NetGame::trade_accept() -> void {
    send({ d2d::net::d2gs::c2s::click_button(4, std::uint16_t(trade.our_gold >> 16), std::uint16_t(trade.our_gold)) });
    trade.state = 7;
}

// 0x4787b0
auto NetGame::say(std::string_view message, std::string_view target) -> void { send({ d2d::net::d2gs::c2s::chat(message, target, language) }); }
auto NetGame::phrase(std::uint16_t which) -> void { send({ d2d::net::d2gs::c2s::phrase(which) }); }
auto NetGame::merc_item(std::uint16_t slot) -> void {
    item_traffic_ms = steady_ms();                                // an item moves (our cursor's to the merc, or back)
    send({ d2d::net::d2gs::c2s::merc_item(slot) });
}

auto NetGame::friendly_pet(std::uint32_t id) const -> bool {
    const auto pet = std::ranges::find(pets, id, &Pet::id);
    if (pet == pets.end()) return false;
    const auto owner = units.find(key(0, pet->owner));
    return owner == units.end() || (owner->second.flags & 8) == 0;
}

auto NetGame::party_button(std::uint32_t player) -> void {   // 0x49bad0
    auto* record = roster.find(player);
    const auto unit = units.find(key(0, player));
    const int state = record ? record->relation : unit != units.end() ? unit->second.relation : 0;   // FUN_00479eb0: the record's +0x30
    const int action = state == 0 ? 6 : state == 4 ? 7 : state == 2 ? 8 : 9;
    const int guess = state == 0 ? 4 : state == 4 ? 0 : 1;                       // FUN_00479eb0's own guess, until 0x8b
    if (record) record->relation = guess;
    if (unit != units.end()) unit->second.relation = guess;
    if (action == 7 || action == 9) { if (!std::ranges::contains(no_auto_invite, player)) no_auto_invite.push_back(player); }
    else std::erase(no_auto_invite, player);
    send({ d2d::net::d2gs::c2s::party(std::uint8_t(action), player) });
    regroup_roster();                                                             // FUN_00479eb0, after the send
}

auto NetGame::leave_party() -> void {
    for (const auto& [unit_key, unit] : units)                                    // the party left: autoparty doesn't ask them back
        if (unit.type == 0 && unit.id != self_id && unit.relation == 3 && !std::ranges::contains(no_auto_invite, unit.id)) no_auto_invite.push_back(unit.id);
    out_of_party();
    send({ d2d::net::d2gs::c2s::party(9, self_id) });                             // FUN_00479fc0
}

auto NetGame::out_of_party() -> void {
    auto* own = roster.find(self_id);
    if (!own) return;
    own->party = 0xffff;
    own->relation = 1;
    if (const auto self = units.find(key(0, self_id)); self != units.end()) { self->second.party = 0xffff; self->second.relation = 1; }
    regroup_roster();
}

auto NetGame::regroup_roster() -> void { roster.regroup(self_id, d2d::net::d2gs::s2c::roster_by_sort_key(game_flags)); }

auto NetGame::relation(std::uint32_t player, int flag) -> void {   // FUN_0049b990 (session/roster_click.cpp)
    const auto click = d2d::client::roster_box_click(roster, self_id, player, flag);
    if (click.sent.type == 0) return;
    // FUN_00479e20: the ignore list takes the name, or drops it, by the flag alone. A listed player who joins again has a
    // new record with no flags (FUN_0047a6f0 doesn't ask the list), so as in game.exe their button starts off and it
    // takes a click on and one off to hear them.
    if (flag == int(d2d::rules::kRelationSquelched)) {
        const auto& name = roster.find(player)->name;
        if (!(click.sent.enable ? ignored.add(name) : ignored.remove(name))) d2d::log::warn("net: the ignore list wasn't saved");
    }
    if (const auto unit = units.find(key(0, player)); unit != units.end()) unit->second.flags = roster.find(player)->flags;
    send({ d2d::net::d2gs::c2s::relation(std::uint8_t(click.sent.type), click.sent.enable, player) });
    if (click.leaves_party) out_of_party();                       // after the send, 0x47a05b
}

auto NetGame::trade_cancel() -> void {
    send({ d2d::net::d2gs::c2s::click_button(2) });
    auto offered = std::move(trade.ours);
    trade = {};
    trade.ours = std::move(offered);                      // they come back to our bags
    trade.settle_until = steady_ms() + 5000;
    store_items.clear();
}

auto NetGame::trade_gold(std::uint32_t gold) -> void {
    namespace c2s = d2d::net::d2gs::c2s;
    if (trade.state == 5 || trade.state == 7) { send({ c2s::click_button(7) }); trade.state = 3; }
    trade.our_gold = gold;
    send({ c2s::click_button(8, std::uint16_t(gold >> 16), std::uint16_t(gold)) });
}

auto NetGame::trade_settling() const -> bool { return steady_ms() < trade.settle_until; }

auto NetGame::items_quiet() const -> bool {
    // A pick-up the host refuses gets no answer, so `picking` and picking_to_hand keep it (they still
    // match that item's later move): it counts as in flight only for kPickAnswerMs after the ask.
    const bool picks_waiting = (picking != 0 || !picking_to_hand.empty()) && steady_ms() - pick_asked_ms < kPickAnswerMs;
    // A buy the host refuses gets none either: in flight as long after its send (send_items set the time).
    const bool buy_waiting = buying && steady_ms() - item_traffic_ms < kPickAnswerMs;
    return steady_ms() - item_traffic_ms >= 1000 && !picks_waiting && !buy_waiting && !picked_to_hand && picked.empty()
        && when_still.empty() && trade.state == 0 && !trade_settling();
}

auto NetGame::send_items(const std::vector<d2d::net::Bytes>& packets) -> void {
    if (session.state() != d2d::net::JoinState::InGame) return;
    item_traffic_ms = steady_ms();
    for (const auto& packet : packets) {
        if (packet.empty() || packet[0] != 0x20) { send({ packet }); continue; }
        if (when_still.empty()) still_since_ms = steady_ms();
        when_still.push_back(packet);
    }
}

auto NetGame::send_plain(const std::vector<d2d::net::Bytes>& packets) -> void {
    if (session.state() == d2d::net::JoinState::InGame) send(packets);
}

auto NetGame::closed() const -> bool {
    const auto state = session.state();
    return socket_gone || state == d2d::net::JoinState::Closed || state == d2d::net::JoinState::Refused || state == d2d::net::JoinState::Desync;
}

auto NetGame::pump(std::uint32_t now_ms, std::uint32_t elapsed_ms) -> void {
    if (!closed()) {
        if (auto received = connection.receive(0); !received) {
            log.note(received.error());
            d2d::log::warn("net: {}", received.error());
            socket_gone = true;
        } else if (!received->empty()) {
            heard_ms = now_ms;
            auto step = session.receive(*received, now_ms);
            for (const auto& packet : step.packets) {
                log.from_host(packet);
                log_packet("S>C", d2d::net::d2gs::s2c_name(packet[0]), packet);
                handle(packet);
            }
            send(step.to_send);
            if (session.state() == d2d::net::JoinState::Desync) d2d::log::warn("net: the stream broke: {}", session.desync_reason());
        }
        // The host answers our 0x6d every 5 s: silence that long means it's
        // gone without a word (live 2026-10-18: TCP took 18 min to say so).
        if (session.state() == d2d::net::JoinState::InGame && heard_ms != 0 && now_ms - heard_ms > kSilentMs) {
            log.note("the host's said nothing for " + std::to_string(kSilentMs / 1000) + " s");
            d2d::log::warn("net: the host's said nothing for {} s; gone", kSilentMs / 1000);
            socket_gone = true;
        }
        send(session.tick(now_ms));
        // A long walk's next leg, once the host has us near this one's end.
        if (walk_goal_x >= 0 && std::hypot(walk_to_x - host_x, walk_to_y - host_y) < 5)
            move_to(walk_goal_x, walk_goal_y, walk_goal_run);
        // Stopped: no walk sent for as long as the host's player needs to
        // reach the last one from where it last said it was (at a walk's
        // speed, the slower), and no word of walking lately; or 5 s.
        if (!when_still.empty()) {
            const float left = std::hypot(walk_to_x - host_x, walk_to_y - host_y);
            const auto needs = std::uint32_t(std::min(left / kWalkSubtilesPerSec * 1000.f, 4000.f)) + 500;
            if ((steady_ms() - walk_sent_ms >= needs && steady_ms() - walked_ms >= 300) || steady_ms() - still_since_ms >= 5000) {
                item_traffic_ms = steady_ms();                   // the held item packets go out now: in flight from here
                send(std::exchange(when_still, {}));
            }
        }
    }
    // A monster walks its path at MonStats Velocity x stat 0x43 / 100 in any
    // mode (FUN_00462a20, FUN_00620e40's walk); the host's moves set 0x43
    // (FUN_004aff60). Players at a walk.
    for (auto& [unit_key, unit] : units) {
        if (!unit.moving) continue;
        if (unit.follow != 0 && steady_ms() - unit.follow_ms >= kFollowRepathMs) {
            unit.follow_ms = steady_ms();
            // A target that's gone is dropped and the old path kept (FUN_00648b90(path, 0)).
            if (const auto target = units.find(unit.follow); target != units.end()) { unit.goal_x = target->second.x; unit.goal_y = target->second.y; }
            else unit.follow = 0;
        }
        const bool known = unit.type == 1 && unit.cls >= 0 && std::size_t(unit.cls) < monster_velocity.size();
        const float per_sec = known ? d2d::game::cells_per_sec(float(monster_velocity[std::size_t(unit.cls)])) * 5 * float(unit.velocity_pct) / 100.f
                              : unit.running ? kRunSubtilesPerSec : kWalkSubtilesPerSec;
        const float step = per_sec * float(elapsed_ms) / 1000.f;
        const float dx = unit.goal_x - unit.x, dy = unit.goal_y - unit.y, distance = std::hypot(dx, dy);
        if (distance <= step) { unit.x = unit.goal_x; unit.y = unit.goal_y; unit.moving = false; continue; }
        unit.x += dx / distance * step;
        unit.y += dy / distance * step;
    }
}

// The unit's states' stat lists (0xa8 / 0xaa) summed: the rates FUN_00623f50 reads.
auto NetGame::Unit::animation_stats() const -> d2d::net::d2gs::s2c::AnimationStats {
    d2d::net::d2gs::s2c::AnimationStats total;
    for (const auto& [state, stats] : animation_states) {
        total.velocity += stats.velocity;
        total.attack_rate += stats.attack_rate;
        total.ias += stats.ias;
        total.frw += stats.frw;
        total.other_rate += stats.other_rate;
    }
    return total;
}

// One S->C packet from the host into the NetGame's state (game.exe's client
// dispatch, FUN_0045f7b0; net-packets.md lists each).
auto NetGame::handle(const d2d::net::Bytes& packet) -> void {
    auto unit_at = [&](int type, std::uint32_t id) -> Unit& {
        auto& unit = units[key(type, id)];
        unit.type = type;
        unit.id = id;
        return unit;
    };
    auto place = [](Unit& unit, float x, float y) { unit.x = unit.goal_x = x; unit.y = unit.goal_y = y; unit.moving = false; unit.follow = 0; };
    auto walk = [](Unit& unit, float x, float y) { unit.goal_x = x; unit.goal_y = y; unit.moving = true; unit.follow = 0; };
    const std::size_t size = packet.size();
    switch (packet[0]) {
    case 0x01:
        if (size >= 2) difficulty = packet[1];
        if (const auto join_flags = d2d::net::d2gs::s2c::game_flags(packet)) game_flags = *join_flags;
        break;
    case 0x65:   // the roster's sort key (0x479b10): kept on a player in the roster, then the regroup; none: dropped
        if (const auto keyed = d2d::net::d2gs::s2c::roster_key(packet))
            if (auto* record = roster.find(keyed->id)) {
                record->sort_key = keyed->sort_key;
                regroup_roster();
            }
        break;
    case 0x5b:   // player joins (FUN_0047a6f0): +3 the id, +7 class, +8 name, +0x18 level, +0x1a party; a new record goes first, then the regroup
        if (size >= 0x1c) {
            const std::uint32_t id = read_u32(packet, 3);
            auto& player = unit_at(0, id);
            player.cls = packet[7];
            player.name = std::string(read_name(packet, 8, 16));
            player.level = read_u16(packet, 0x18);
            player.party = read_u16(packet, 0x1a);
            auto& record = roster.join(id, player.name);                          // a new record zeroed at the head; a known one where it is; 0x4793c0
            record.cls = player.cls;
            record.name = player.name;
            record.level = player.level;
            record.party = player.party;
            regroup_roster();
        }
        break;
    case 0x03:
        if (size >= 8) { act = packet[1]; map_seed = read_u32(packet, 2); area = read_u16(packet, 6); }
        break;
    case 0x59:   // assign player: id, class, name, x, y (ours comes at 0, 0: its place is the 0x15)
        if (size >= 26) {
            auto& unit = unit_at(0, read_u32(packet, 1));
            unit.cls = packet[5];
            unit.name = std::string(read_name(packet, 6, 16));
            // Ours comes at 0, 0; our corpse from an earlier game comes as a
            // player of our name too, at its spot (live 2026-10-17, then 0x74).
            if (unit.name == session.name() && read_u16(packet, 0x16) == 0 && read_u16(packet, 0x18) == 0) self_id = unit.id;
            place(unit, read_u16(packet, 0x16), read_u16(packet, 0x18));
        }
        break;
    case 0x15:   // reassign: type, id, x, y; 0x45d160
        if (size >= 10) {
            auto& unit = unit_at(packet[1], read_u32(packet, 2));
            place(unit, read_u16(packet, 6), read_u16(packet, 8));
            if (unit.type == 0) unit.mode = -1;   // a player's respawn (C->S 0x41 -> 0x15 in town)
            if (unit.type == 0 && unit.id == self_id) { self_x = host_x = unit.x; self_y = host_y = unit.y; reassigned = true; spot_heard_ms = steady_ms(); }
        }
        break;
    case 0x0f:   // a unit to x, y: the command (1 walk, 0x17 run), s[0], s[1] the target, from the correction (FUN_0045cd40)
        if (const auto move = d2d::net::d2gs::s2c::unit_command(packet); move && move->correction) {
            auto& unit = unit_at(move->type, move->id);
            unit.x = move->correction->first; unit.y = move->correction->second;
            walk(unit, float(move->record[0]), float(move->record[1]));
            unit.running = move->command == 0x17;
        }
        break;
    case 0x10:   // a unit to a unit: the command (0 walk, 0x18 run), s[0] the target's type, s[1] its id (FUN_0045cd90)
        if (const auto move = d2d::net::d2gs::s2c::unit_command(packet); move && move->correction) {
            auto& unit = unit_at(move->type, move->id);
            place(unit, move->correction->first, move->correction->second);
            if (const auto target = units.find(key(int(move->record[0]), move->record[1])); target != units.end() && &target->second != &unit)
                walk(unit, target->second.x, target->second.y);   // once, to where it is: a player's path doesn't follow (FUN_00480780)
            unit.running = move->command == 0x18;
        }
        break;
    case 0x16:   // the near players' places, ours among them (45d2e0)
        // ponytail: one within the drift but walled off from its spot is moved there too (4806ad); no map here.
        for (const auto& spot : d2d::net::d2gs::near_positions(packet)) {
            if (spot.type != 0 || spot.x == 0 || spot.y == 0) continue;
            if (spot.id == self_id) {
                host_x = float(spot.x);
                host_y = float(spot.y);
                spot_heard_ms = steady_ms();
                continue;
            }
            const auto known = units.find(key(0, spot.id));
            if (known == units.end() || known->second.mode == 8 || known->second.mode == 9) continue;   // unknown, dying or dead (0x464820)
            auto& unit = known->second;
            if (!d2d::net::d2gs::drifted(int(unit.x), int(unit.y), spot)) continue;
            unit.x = float(spot.x);
            unit.y = float(spot.y);
            if (!unit.moving) { unit.goal_x = unit.x; unit.goal_y = unit.y; }   // a walk goes on to its goal from there (463180)
        }
        break;
    case 0x18:   // our life, mana, stamina, regeneration and place (FUN_0045d900); stats 6 / 8 / 10 as 0x95's
        if (const auto own = d2d::net::d2gs::s2c::life_mana(packet)) {
            host_x = own->x;
            host_y = own->y;
            spot_heard_ms = steady_ms();
            stat_changes.push_back({ 6, std::int64_t(own->life) << 8, false });
            stat_changes.push_back({ 8, std::int64_t(own->mana) << 8, false });
            stat_changes.push_back({ 10, std::int64_t(own->stamina) << 8, false });
        }
        break;
    case 0x95:   // our life, mana, stamina and place; 0x45da90
    case 0x96:   // ... walk verify: stamina and place alone; 0x45dbe0
        if (const auto own = d2d::net::d2gs::s2c::own_vitals(packet)) {
            host_x = float(own->x);
            host_y = float(own->y);
            spot_heard_ms = steady_ms();
            if (packet[0] == 0x96) walked_ms = steady_ms();
            // Whole points; stats 6 / 8 / 10 take them << 8 (FUN_0045d4b0).
            if (own->life) stat_changes.push_back({ 6, std::int64_t(*own->life) << 8, false });
            if (own->mana) stat_changes.push_back({ 8, std::int64_t(*own->mana) << 8, false });
            stat_changes.push_back({ 10, std::int64_t(own->stamina) << 8, false });
        }
        break;
    case 0x51:   // assign object: +1 type (2), +2 id, +6 Objects.txt row, +8 x, +0xa y, +0xc mode
        if (size >= 12) {
            auto& unit = unit_at(packet[1], read_u32(packet, 2));
            unit.cls = read_u16(packet, 6);
            place(unit, read_u16(packet, 8), read_u16(packet, 0xa));
            if (size >= 13) unit.object_mode = packet[0xc];
            if (size >= 14) unit.object_data = packet[0xd];
        }
        break;
    case 0x09:   // assign warp: +1 type (5), +2 id, +6 LvlWarp row, +7 x, +9 y
        if (size >= 11) {
            auto& unit = unit_at(packet[1], read_u32(packet, 2));
            unit.cls = packet[6];
            place(unit, read_u16(packet, 7), read_u16(packet, 9));
        }
        break;
    case 0x9c: {  // an item in the world: +1 action, +4 id, the item from +8
        if (size < 9 || !item_tables) break;
        const int action = packet[1];
        const std::uint32_t id = read_u32(packet, 4);
        auto parsed = d2d::d2s::parse_net_item(std::as_bytes(std::span(packet)).subspan(8), *item_tables);
        if (!parsed) { log.note("item " + std::to_string(id) + " (0x9c action " + std::to_string(action) + ") didn't parse"); break; }
        if (action == 0 || action == 2 || action == 3) {   // 0x4c25b0, 0x4c26f0, 0x4c2810: actions 0, 2, 3
            own_items.erase(id);
            ground[id] = GroundItem{ id, std::move(parsed->item), parsed->x, parsed->y, parsed->gold };
        } else if (action == 0xb) {
            store_items[id] = std::move(parsed->item);                 // into the open store's stock
        } else if (action == 0xc) {
            store_items.erase(id);
        } else if (trade.state >= 3 && action == 4 && parsed->item.panel == 2
                   && std::ranges::none_of(trade.ours, [&](const auto& offered) { return std::uint32_t(offered.id) == id; })) {
            store_items[id] = std::move(parsed->item);                 // their offer: into page 2 (live, 2026-10-05)
        } else {                                                       // ours, somewhere
            item_traffic_ms = steady_ms();
            ground.erase(id);
            const bool traded = (action == 4 || action == 0xe) && steady_ms() < trade.settle_until
                                && (!own_items.contains(id) || std::ranges::any_of(trade.ours, [&](const auto& offered) { return std::uint32_t(offered.id) == id; }));
            if (traded) std::erase_if(trade.ours, [&](const auto& offered) { return std::uint32_t(offered.id) == id; });
            if ((action == 4 || action == 0xe) && (traded || id == picking || (buying && !own_items.contains(id)))) {
                picked.push_back(parsed->item);
                picking = 0;
                buying = false;
            }
            if (const auto asked = std::ranges::find(picking_to_hand, id); asked != picking_to_hand.end()) {
                picking_to_hand.erase(asked);                         // off the ground to us: answered, whichever way
                if (action == 1) {                                    // asked with the inventory open: onto the cursor
                    picked_to_hand.emplace(id, parsed->item);
                    if (picking == id) picking = 0;
                }
            }
            if (steady_ms() < trade.settle_until) {                   // a trade's resend: the old id at that spot is gone
                const auto& fresh = parsed->item;
                std::erase_if(own_items, [&](const auto& entry) {
                    const auto& held = entry.second;
                    return held.location == fresh.location && held.panel == fresh.panel && held.column == fresh.column && held.row == fresh.row && held.slot == fresh.slot;
                });
            }
            // 0x4c2540, 0x4c2ad0, 0x4c3e00, 0x4c4130, 0x4c43e0: into the bags, the belt or the hand.
            own_items[id] = std::move(parsed->item);
        }
        break;
    }
    case 0x9d: {  // an item owned by a unit: +8 owner type, +9 owner id, the item from +13
        if (size < 14 || !item_tables || packet[8] != 0) break;
        const std::uint32_t id = read_u32(packet, 4), owner = read_u32(packet, 9);
        auto parsed = d2d::d2s::parse_net_item(std::as_bytes(std::span(packet)).subspan(13), *item_tables);
        if (!parsed) { log.note("item " + std::to_string(id) + " (0x9d action " + std::to_string(packet[1]) + ") didn't parse"); break; }
        if (owner == self_id) {                                       // a trade's hand-over frees it (item_reconcile.cpp)
            item_traffic_ms = steady_ms();
            d2d::client::own_item_heard(own_items, trade.ours, store_items, id, packet[1], std::move(parsed->item));
            break;
        }
        d2d::client::worn_item_heard(unit_at(0, owner).worn, id, packet[3], std::move(parsed->item));
        break;
    }
    case 0x42:   // our cursor's item is gone; 0x45e270, 0x4c2050
        item_traffic_ms = steady_ms();
        std::erase_if(own_items, [](const auto& entry) { return entry.second.location == d2d::d2s::item_location::kCursor; });
        break;
    case 0x22:   // item skill (FUN_0045ddb0): +1 type, +3 u32 id, +7 u16 skill, +9 u8 count, +0xb flag (set: ignored)
        if (size >= 12 && packet[11] == 0 && packet[1] == 0 && read_u32(packet, 3) == self_id) {
            const int skill = read_u16(packet, 7);
            const auto found = std::ranges::find(tome_counts, skill, &std::pair<int, int>::first);
            if (found != tome_counts.end()) found->second = packet[9];
            else tome_counts.emplace_back(skill, packet[9]);
        }
        break;
    case 0x19: if (size >= 2) stat_changes.push_back({ 14, packet[1], true }); break;   // gold +=; 0x45d780
    case 0x1a: if (size >= 2) stat_changes.push_back({ 13, packet[1], true }); break;   // experience +=
    case 0x1b: if (size >= 3) stat_changes.push_back({ 13, read_u16(packet, 1), true }); break;
    case 0x1c: if (size >= 5) stat_changes.push_back({ 13, read_u32(packet, 1), false }); break;
    case 0x1d: if (size >= 3) stat_changes.push_back({ packet[1], packet[2], false }); break;   // stat =
    case 0x1e: if (size >= 4) stat_changes.push_back({ packet[1], read_u16(packet, 2), false }); break;
    case 0x1f: if (size >= 6) stat_changes.push_back({ packet[1], read_u32(packet, 2), false }); break;
    case 0x0e:   // object state: an object's (type 2) s[1] the new mode (FUN_0045cd10)
        if (const auto state = d2d::net::d2gs::s2c::unit_command(packet); state && state->type == 2) {
            object_modes.push_back({ state->id, int(state->record[1]) });
            if (const auto known = units.find(key(2, state->id)); known != units.end()) known->second.object_mode = int(state->record[1]);
        }
        break;
    case 0x50:   // quest special: subtype 4 the Cairn Stones' order (FUN_004b9210 -> 0x7bf098, five u16 at +3); 0x45e370
        if (size >= 13 && read_u16(packet, 1) == 4) {
            std::array<int, 5> order{};
            for (std::size_t stone = 0; stone < order.size(); ++stone) order[stone] = read_u16(packet, 3 + 2 * stone);
            stone_order = std::move(order);
        }
        break;
    case 0x89:   // quest flag: 12 starts diablo appears (FUN_0046b650 table 0x7129d8); 1 the Cairn Stones' dip
        // 12 also starts the red fill, 13 ends it (rules::release_light).
        if (size >= 2 && packet[1] == 12) { quest_quakes.push_back(d2d::rules::QuestQuake::diablo); diablo_red = true; }
        if (size >= 2 && packet[1] == 13) diablo_red = false;
        if (size >= 2 && packet[1] == 1) cairn_opened = true;
        if (size >= 2 && packet[1] == 3) unique_events.push_back(3);   // the staff in the orifice (0x46b100)
        break;
    case 0x5d: {   // quest log news: +1 quest record, +2 flags (2: a sound), +3 log state, +4 s16 (quests.md); 0x45e540
        // No flags: the record's log state (its row is its word) and the Quest
        // Log button; flags 0x20: record 0x20's (Rescue on Mount Arreat) its
        // count alone (0x7bf2ac), any other's the state and the count (FUN_004a2cb0).
        const int row = size >= 4 ? d2d::net::d2gs::s2c::quest_word_of_record(packet[1]) : -1;
        const bool arreat_count = size >= 6 && (packet[2] & 0x20) != 0 && packet[1] == 0x20;
        if (row >= 0 && !arreat_count && (packet[2] == 0 || (packet[2] & 0x20) != 0)) quest_log[std::size_t(row)] = packet[3];
        if (row >= 0 && packet[2] == 0) quest_news.push_back(row);
        if (arreat_count) arreat_left = std::int16_t(read_u16(packet, 4));
        else if (size >= 6 && (packet[2] & 0x20) != 0) den_left = std::int16_t(read_u16(packet, 4));
        send({ d2d::net::d2gs::c2s::update_quests() });   // the words behind it (0x28)
        break;
    }
    case 0x61:   // a cinematic (FUN_0053d940 -> the client's FUN_00482ef0): +1 its index
        if (size >= 2) movie = packet[1];
        break;
    case 0x53:   // the act's day (FUN_0061c240): +1 u32 phase, +5 u32 time, +9 u8 eclipse; 0x45e300
        if (size >= 10) sky = Sky{ int(read_u32(packet, 1)), int(read_u32(packet, 5)), packet[9] != 0 };
        break;
    case 0x52:   // player quest info: 41 log states by quest word (FUN_004a40d0 -> 0x7bf355)
        if (size >= 42) { std::copy_n(packet.begin() + 1, 41, quest_log.begin()); quest_log_known = quest_log_answer = true; }
        break;
    case 0x29:   // game quest info: the game's 48 quest words (FUN_0065c4d0 -> 0x7c0d47)
        if (size >= 97) for (std::size_t word = 0; word < 48; ++word) game_quests[word] = read_u16(packet, 1 + 2 * word);
        break;
    case 0x28:   // quest info: +1 6 (the player's own), +7 its 96 quest words (FUN_004b6dd0 -> FUN_0065c4d0)
        if (size >= 103 && packet[1] == 6) {
            quest_words.emplace();
            std::copy_n(packet.begin() + 7, 96, quest_words->begin());
        } else if (size >= 2 && packet[1] != 6) npc_talk_opened = true;   // FUN_004b6dd0 takes the "!" off every NPC (FUN_004b2390)
        break;
    case 0x27:   // NPC info: +1 mode, +2 unit id (the answer to an 0x13 on an NPC); 0x45e0a0
        if (size >= 6) npc_info = read_u32(packet, 2);
        if (const auto lines = d2d::net::d2gs::s2c::npc_lines(packet)) {   // mode 1: its quest lines (built by the host's records, FUN_00543790)
            NpcQuest npc_quest{ .id = lines->id };
            for (const auto& line : lines->lines) npc_quest.lines.push_back({ int(line.message), line.greet });
            npc_quests.push_back(std::move(npc_quest));
        }
        break;
    case 0x8a:   // NPC interaction: +1 type, +2 id (the host's NPC think, LAB_00544660: one of its quests has something for us); 0x45ea40
        if (size >= 6 && packet[1] == 1) npc_alerts.push_back(read_u32(packet, 2));
        break;
    case 0x7a:   // pet list: +1 add (else removed), +2 PetType row, +3 u16 MonStats class, +5 owner, +9 id
        if (size >= 13) {
            const std::uint32_t id = read_u32(packet, 9);
            const auto pet = std::ranges::find(pets, id, &Pet::id);
            if (!packet[1]) { if (pet != pets.end()) pets.erase(pet); }
            else if (pet != pets.end()) { pet->owner = read_u32(packet, 5); pet->pettype = packet[2]; pet->cls = read_u16(packet, 3); }
            else pets.push_back({ id, read_u32(packet, 5), packet[2], read_u16(packet, 3) });
        }
        break;
    case 0x81:   // assign merc: its MonStats class, owner and id (FUN_0045e890)
        if (const auto merc = d2d::net::d2gs::s2c::merc_assign(packet); merc && merc->owner == self_id) merc_id = merc->merc;
        break;
    case 0x0c:   // hit: s[0] the hit class, s[1] life / 128 (FUN_0045cc70)
        if (const auto hit = d2d::net::d2gs::s2c::unit_command(packet)) {
            const int life = int(hit->record[1]);
            auto& unit = unit_at(hit->type, hit->id);
            unit.life = life > 128 ? life & 0x7f : life;
            unit.hit_class = int(hit->record[0]);
        }
        break;
    case 0x69: case 0x6b:   // a monster's unit command at x, y (+5; net-packets.md "The unit command")
    case 0x6a: case 0x6c:   // ... on a unit
        if (const auto command = d2d::net::d2gs::s2c::monster_command(packet)) {
            auto& unit = unit_at(1, command->id);
            if (command->correction) place(unit, command->correction->first, command->correction->second);
            if (command->command == 8 && unit.mode != 8 && unit.mode != 9 && unit.cls == d2d::rules::monster_ids::kAndariel)
                quest_quakes.push_back(d2d::rules::QuestQuake::andariel);
            if (command->command == 8 && unit.mode != 8 && unit.mode != 9 && unit.cls == d2d::rules::monster_ids::kDuriel)
                quest_quakes.push_back(d2d::rules::QuestQuake::duriel);   // the death hook's (0x4ad368), as Andariel's
            unit.mode = command->command;
            unit.mode_ms = steady_ms();
            unit.attack_pose = {};
            unit.attack_aim.reset();
            unit.cast_action = false;
            unit.cast_target = std::nullopt;
            unit.cast_level = 1;
            if (command->point) unit.attack_aim = *command->point;
            else if (command->target) {
                const auto target = units.find(key(command->target->first, command->target->second));
                if (target != units.end() && &target->second != &unit) {
                    unit.attack_aim = {target->second.x, target->second.y};
                    unit.cast_target = target->first;
                }
            }
            command_life(unit, *command);
            if (unit.mode == 8 || unit.mode == 9) { unit.life = 0; unit.moving = false; }   // dying / dead: no hit says so
        }
        break;
    case 0xa7:   // set a state without a stat list (FUN_0045ede0)
        if (size >= 7) {
            auto& states = unit_at(packet[1], read_u32(packet, 2)).states;
            if (!std::ranges::contains(states, int(packet[6]))) states.push_back(packet[6]);
            if (packet[1] == 0 && read_u32(packet, 2) == self_id && !std::ranges::contains(self_states, int(packet[6])))
                self_states.push_back(packet[6]);
        }
        break;
    case 0xa8:   // set state, with its stat list (FUN_0045ee20)
        if (size >= 8 && packet[6] >= 8) {
            const bool own = packet[1] == 0 && read_u32(packet, 2) == self_id;
            auto& unit = unit_at(packet[1], read_u32(packet, 2));
            const int state = packet[7];
            if (own && !std::ranges::contains(self_states, state)) self_states.push_back(state);
            if (!std::ranges::contains(unit.states, state)) unit.states.push_back(state);
            d2d::net::d2gs::BitReader bits{std::span(packet).first(std::min<std::size_t>(size, packet[6])).subspan(8)};
            if (const auto stats = d2d::net::d2gs::s2c::read_state_stats(bits, stat_send_bits)) {
                if (stats->animation.empty()) unit.animation_states.erase(state);
                else unit.animation_states.insert_or_assign(state, stats->animation);
                if (stats->charges > 0) unit.charged_states.insert_or_assign(state, NetGame::Unit::Charged{ stats->skill, stats->level, stats->charges });
                else unit.charged_states.erase(state);
                if (own && stats->skill >= 0) self_state_skills.insert_or_assign(state, std::pair{ stats->skill, stats->level });
                if (state == kCloakOfShadowsState)
                    cloak_casts.push_back({ .skill = stats->skill, .level = stats->level,
                                           .x = own ? host_x : unit.x, .y = own ? host_y : unit.y });
            }
        }
        break;
    case 0xa9:   // end state (FUN_0045ef60)
        if (size >= 7) {
            if (packet[1] == 0 && read_u32(packet, 2) == self_id) { std::erase(self_states, int(packet[6])); self_state_skills.erase(packet[6]); }
            auto& unit = unit_at(packet[1], read_u32(packet, 2));
            std::erase(unit.states, int(packet[6]));
            unit.animation_states.erase(packet[6]);
            unit.charged_states.erase(packet[6]);
        }
        break;
    case 0xaa:   // state snapshot as the unit comes into view (FUN_0045efa0)
        if (size >= 8 && packet[6] >= 8) {
            auto& unit = unit_at(packet[1], read_u32(packet, 2));
            const bool own = packet[1] == 0 && read_u32(packet, 2) == self_id;
            unit.states.clear();
            unit.animation_states.clear();
            unit.charged_states.clear();
            if (own) self_state_skills.clear();
            for (const auto& [state, stats] : d2d::net::d2gs::s2c::state_snapshot(packet, stat_send_bits)) {
                if (!std::ranges::contains(unit.states, state)) unit.states.push_back(state);
                if (!stats) break;
                if (!stats->animation.empty()) unit.animation_states.insert_or_assign(state, stats->animation);
                if (stats->charges > 0) unit.charged_states.insert_or_assign(state, NetGame::Unit::Charged{ stats->skill, stats->level, stats->charges });
                if (own && stats->skill >= 0) self_state_skills.insert_or_assign(state, std::pair{ stats->skill, stats->level });
                if (state == kCloakOfShadowsState)
                    cloak_casts.push_back({ .skill = stats->skill, .level = stats->level,
                                           .x = own ? host_x : unit.x, .y = own ? host_y : unit.y });
            }
        }
        break;
    case 0x0d:   // a unit stops at s[0], s[1]: its unit command (0x13 hit, 8 dying, 9 dead) (FUN_0045ccc0)
        if (const auto stop = d2d::net::d2gs::s2c::unit_command(packet)) {
            auto& unit = unit_at(stop->type, stop->id);
            if (stop->party_life) roster.life_heard(stop->party_life->first, stop->party_life->second);   // FUN_0047a690
            place(unit, float(stop->record[0]), float(stop->record[1]));
            if (unit.type == 0) unit.mode = stop->command;   // a player's death (8, then its corpse's 9): net-packets.md "Player death"
            if (stop->type == 0 && stop->id == self_id && stop->command == 8) died = true;
        }
        break;
    case 0x8c:   // player relation: +1 the player, +5 toward whom, +9 u16 flags (1 loot, 2 not heard, 4 squelched, 8 hostile)
        // 0x4dc4c0: the flags replaced.
        if (size >= 11 && read_u32(packet, 1) == self_id) {
            unit_at(0, read_u32(packet, 5)).flags = read_u16(packet, 9);
            if (auto* record = roster.find(read_u32(packet, 5))) record->flags = read_u16(packet, 9);
        } else if (size >= 11 && read_u32(packet, 5) == self_id)
            if (auto* record = roster.find(read_u32(packet, 1))) record->their_flags = read_u16(packet, 9);
        break;
    case 0x8b:   // relationship: +1 the other player, +5 its state (the party button's, FUN_00479eb0)
        if (size >= 6) {
            unit_at(0, read_u32(packet, 1)).relation = packet[5];
            if (auto* record = roster.find(read_u32(packet, 1))) record->relation = packet[5];   // +0x30 (0x47a350)
        }
        // game.exe's player clicks the party button; d2d has none: it
        // invites a player not yet asked (state 0: 6) and accepts an
        // invite (2: 8) itself.
        if (size >= 6 && auto_party && read_u32(packet, 1) != self_id && (packet[5] == 0 || packet[5] == 2)
            && !(packet[5] == 0 && std::ranges::contains(no_auto_invite, read_u32(packet, 1)))) {
            log.note(std::string(packet[5] == 0 ? "inviting " : "accepting the invite of ") + std::to_string(read_u32(packet, 1)));
            send({ d2d::net::d2gs::c2s::party(packet[5] == 0 ? 6 : 8, read_u32(packet, 1)) });
        }
        break;
    case 0x58:   // the item panel (0x45e490 -> FUN_004c0550): +1 u32 unit, +5 kind (0 an object's opens, 1 shut, 4 wait over, 6 done, 7 refused)
        if (size >= 6 && packet[5] == 0) object_panel = read_u32(packet, 1);
        else if (size >= 6) use_item_reply = packet[5];
        break;
    case 0x77:   // trade button action (FUN_004b8cf0): +1 what
        if (size < 2) break;
        if (packet[1] == 0x15) { cube_opened = true; break; }   // the Cube's open on the host (FUN_0048a460)
        log.note("trade: action " + std::to_string(packet[1]) + " in state " + std::to_string(trade.state));
        switch (packet[1]) {
        case 0: if (trade.state == 0) trade.state = 1; break;                      // our request is out
        case 1: if (trade.state == 0) trade.state = 2; break;                      // someone asks us
        case 5: trade.state = trade.state == 7 ? 7 : 5; break;                     // they accepted
        case 6:                                                                    // open; or a change takes the accepts back
            if (trade.state == 1 || trade.state == 2) { trade.ours.clear(); store_items.clear(); }
            trade.state = 3;
            break;
        case 2: case 0xc: case 0xd: {                                              // closed, done, cancelled: items settle
            auto offered = std::move(trade.ours);
            trade = {};
            trade.ours = std::move(offered);
            trade.settle_until = steady_ms() + 5000;
            store_items.clear();
            break;
        }
        default: break;
        }
        break;
    case 0x78:   // trade with: +1 char[16] name, +0x11 u32 id (FUN_004b9010); 0x45e810
        if (size >= 0x15) { trade.with_name = std::string(read_name(packet, 1, 16)); trade.with = read_u32(packet, 0x11); }
        break;
    case 0x79:   // trade gold: +1 1 ours / 0 theirs, +2 u32 (FUN_004b90d0)
        if (size >= 6) (packet[1] ? trade.our_gold : trade.their_gold) = read_u32(packet, 2);
        break;
    case 0x82:   // portal owner: +1 owner, +5 name, +0x15 the end where we are, +0x19 the other (again on arriving: swapped)
        if (size >= 0x1d && read_u32(packet, 1) == self_id) portal_here = read_u32(packet, 0x15);
        break;
    case 0x8e:   // corpse: +1 add (1) / remove, +2 its player, +6 the corpse's own player unit
        if (size >= 10 && read_u32(packet, 2) == self_id) {
            std::erase(corpses, read_u32(packet, 6));
            if (packet[1] != 0) corpses.push_back(read_u32(packet, 6));
        }
        break;
    case 0xac:   // assign monster: id, MonStats row, x, y, life
        if (size >= 12) {
            auto& unit = unit_at(1, read_u32(packet, 1));
            unit.cls = read_u16(packet, 5);
            place(unit, read_u16(packet, 7), read_u16(packet, 9));
            unit.life = packet[0xb];
            if (const auto tail = d2d::net::d2gs::s2c::monster_tail(packet, unit.cls >= 0 && std::size_t(unit.cls) < monster_parts.size() ? monster_parts[std::size_t(unit.cls)] : std::array<std::uint8_t, 16>{})) {
                if (tail->boss) { unit.boss_flags = tail->boss->flags; unit.super = tail->boss->super; unit.mods = tail->boss->mods; unit.name_seed = tail->boss->name_seed; }
                unit.owner = tail->owner;
            }
        }
        break;
    case 0x67:   // monster to s[0], s[1]; s[4] its velocity % (0: unchanged) (FUN_0045cde0)
        if (const auto move = d2d::net::d2gs::s2c::unit_command(packet)) {
            auto& unit = unit_at(move->type, move->id);
            walk(unit, float(move->record[0]), float(move->record[1]));
            if (d2d::rules::monster_ids::is_council(unit.cls) || unit.mode == 0x15 || unit.mode == 0x16) unit.mode = move->command;
            if (const auto pct = std::int16_t(move->record[4]); pct != 0) {
                unit.velocity_pct = pct;
                unit.animation_base_velocity = pct - unit.animation_stats().velocity;
            }
        }
        break;
    case 0x68:   // monster to a unit (s[0] type, s[1] id), from the correction; s[4] its velocity % (FUN_0045ce30)
        if (const auto move = d2d::net::d2gs::s2c::unit_command(packet); move && move->correction) {
            auto& unit = unit_at(move->type, move->id);
            place(unit, move->correction->first, move->correction->second);
            if (d2d::rules::monster_ids::is_council(unit.cls) || unit.mode == 0x15 || unit.mode == 0x16) unit.mode = move->command;
            if (const auto pct = std::int16_t(move->record[4]); pct != 0) {
                unit.velocity_pct = pct;
                unit.animation_base_velocity = pct - unit.animation_stats().velocity;
            }
            if (const auto target = units.find(key(int(move->record[0]), move->record[1])); target != units.end() && &target->second != &unit) {
                walk(unit, target->second.x, target->second.y);   // then followed (kFollowRepathMs)
                unit.follow = target->first;
                unit.follow_ms = steady_ms();
            }
        }
        break;
    case 0x6d:   // monster stops at x, y
        if (size >= 10) {
            auto& unit = unit_at(1, read_u32(packet, 1));
            place(unit, read_u16(packet, 5), read_u16(packet, 7));
            unit.life = packet[9];
            if (d2d::rules::monster_ids::is_council(unit.cls) || unit.mode == 0x15 || unit.mode == 0x16) unit.mode = 7;
        }
        break;
    case 0x4c:   // a skill on a unit: +1 caster type, +2 id, +6 u16 skill, +9 target type, +0xa id
    case 0x4d:   // ... at x, y: +6 u32 skill, +0xb x, +0xd y
        if (const auto cast = d2d::net::d2gs::s2c::unit_skill(packet)) {
            const auto caster = units.find(key(cast->type, cast->id));
            const bool living_monster = cast->type == 1 && caster != units.end() && caster->second.life != 0;
            if (!living_monster && (cast->type != 0 || cast->id == self_id)) break;
            std::optional<std::pair<float, float>> aim;
            if (cast->point) aim = *cast->point;
            else if (const auto target = units.find(key(cast->target->first, cast->target->second)); target != units.end())
                aim = {target->second.x, target->second.y};
            if (living_monster && !aim) break;
            auto& unit = unit_at(cast->type, cast->id);
            unit.skill = int(cast->skill);
            unit.skill_ms = steady_ms();
            unit.skill_x = unit.x; unit.skill_y = unit.y;
            if (aim) { unit.skill_x = aim->first; unit.skill_y = aim->second; }
            if (aim) unit.cast_starts.push_back(unit.skill);
            unit.attack_aim = aim;
            unit.cast_level = cast->level;
            unit.cast_target = cast->target ? std::optional{key(cast->target->first, cast->target->second)} : std::nullopt;
            if (living_monster) {
                unit.mode = cast->point ? 0x15 : 0x16;
                unit.mode_ms = unit.skill_ms;
                unit.attack_pose = {};
                unit.cast_action = false;
                unit.moving = false;
                unit.follow = 0;
            }
        }
        break;
    case 0x2c:   // unit sound: +1 type, +2 u32 id, +6 u16 sound; a player's Say (0x19..0x20) plays its class's voice (FUN_004cb9c0)
        if (size >= 8 && packet[1] == 0 && read_u32(packet, 2) != self_id && unsigned(read_u16(packet, 6) - 0x19) < 8)
            if (const auto speaker = units.find(key(0, read_u32(packet, 2))); speaker != units.end()) phrases.push_back({ speaker->second.cls, read_u16(packet, 6) - 0x19, read_u32(packet, 2) });
        break;
    case 0x26:   // chat / overhead: +1 type (1 to all, 2 a whisper, 5 overhead), +10 name\0, the message\0; 0x45dfc0
        // FUN_0049f490 drops a line from a player on the ignore list: by the unit's name (+3 type 0, +4 id), else +10's.
        if (size >= 12) {
            const auto* record = packet[3] == 0 ? roster.find(read_u32(packet, 4)) : nullptr;
            const auto* text = reinterpret_cast<const char*>(packet.data());
            if (ignored.ignores(record ? std::string_view(record->name) : std::string_view(text + 10, strnlen(text + 10, size - 10)))) break;
        }
        if (size >= 12 && packet[1] == 5) {                   // +3 unit type, +4 id (FUN_0049f410)
            const auto* text = reinterpret_cast<const char*>(packet.data());
            const std::size_t message_at = 10 + strnlen(text + 10, size - 10) + 1;
            if (message_at <= size) overheads.push_back({ packet[3], read_u32(packet, 4), std::string(text + message_at, strnlen(text + message_at, size - message_at)), packet[2] });
        }
        if (size >= 12 && (packet[1] == 1 || packet[1] == 2 || packet[1] == 6)) {
            const auto* text = reinterpret_cast<const char*>(packet.data());
            const std::string name(text + 10, strnlen(text + 10, size - 10));
            const std::size_t message_at = 10 + name.size() + 1;
            // The client widens it by its language (+2) and may drop it (FUN_0049f490 -> FUN_0049e280).
            if (message_at < size) {
                const std::string_view message(text + message_at, strnlen(text + message_at, size - message_at));
                if (auto shown = d2d::tbl::chat_text(message, packet[2], language)) chat.push_back({ packet[1], packet[8], name, std::move(*shown) });
            }
        }
        break;
    case 0x8d:   // assign party: +1 the player, +5 u16 party (0xffff none); a known record regroups (0x47a330)
        if (size >= 7) {
            unit_at(0, read_u32(packet, 1)).party = read_u16(packet, 5);
            if (auto* record = roster.find(read_u32(packet, 1))) {
                record->party = read_u16(packet, 5);
                regroup_roster();
            }
        }
        break;
    case 0x75:   // party roster: +1 the player, +5 u16 party, +7 u16 level; a known record regroups (FUN_0047a850)
        if (size >= 13) {
            auto& player = unit_at(0, read_u32(packet, 1));
            player.party = read_u16(packet, 5);
            player.level = read_u16(packet, 7);
            if (auto* record = roster.find(read_u32(packet, 1))) {
                record->party = player.party;
                record->level = player.level;
                regroup_roster();
            }
        }
        break;
    case 0x7f:   // party member: +1 is a player, +2 u16 life %, +4 the id, +8 u16 area; a known player regroups (FUN_0047a0d0)
        if (size >= 10 && packet[1] == 1) {
            auto& member = unit_at(0, read_u32(packet, 4));
            member.area = read_u16(packet, 8);
            if (roster.member_heard(read_u32(packet, 4), read_u16(packet, 2), member.area)) regroup_roster();
        }
        else if (size >= 10)   // a pet's (FUN_00479010): its list node's life (+0x1c)
            if (const auto pet = std::ranges::find(pets, read_u32(packet, 4), &Pet::id); pet != pets.end()) pet->life = read_u16(packet, 2);
        break;
    case 0x5a:   // an event message (FUN_0049eb10); 0x45e070
        if (size >= 40) {
            const auto* text = reinterpret_cast<const char*>(packet.data());
            events.push_back({ packet[1], packet[2], packet[7], read_u32(packet, 3), std::string(text + 8, strnlen(text + 8, 16)),
                               std::string(text + 0x18, strnlen(text + 0x18, 16)), read_u16(packet, 0x18) });
        }
        break;
    case 0xab:   // heal: type, id, life
        if (size >= 7) unit_at(packet[1], read_u32(packet, 2)).life = packet[6];
        break;
    case 0x63:   // the waypoint menu's open (FUN_0045e670): +1 its object, then our waypoints
        if (const auto list = d2d::net::d2gs::s2c::waypoint_list(packet)) {
            waypoint_menu = list->object;
            waypoints_known = list->known;
        }
        break;
    case 0x0a:   // remove: type, id (4: an item); a player's roster record stays (FUN_0045cc10 frees only the unit)
        if (size >= 6) {
            units.erase(key(packet[1], read_u32(packet, 2)));   // FUN_00465ee0: off the client's table A, freed
            if (packet[1] == 4) { ground.erase(read_u32(packet, 2)); own_items.erase(read_u32(packet, 2)); store_items.erase(read_u32(packet, 2)); }
        }
        break;
    case 0x5c:   // a player leaves: out of the roster too, then the regroup (0x47a8b0)
        if (size >= 5) {
            units.erase(key(0, read_u32(packet, 1)));
            roster.leave(read_u32(packet, 1));
            regroup_roster();
        }
        break;
    default:
        break;
    }
}

auto NetGame::move_to(float subtile_x, float subtile_y, bool run) -> void {
    if (session.state() != d2d::net::JoinState::InGame || subtile_x < 0 || subtile_y < 0) return;
    walk_goal_x = walk_goal_y = -1;
    if (const float apart = std::hypot(subtile_x - host_x, subtile_y - host_y); (host_x > 0 || host_y > 0) && apart > kWalkReach) {
        walk_goal_x = subtile_x; walk_goal_y = subtile_y; walk_goal_run = run;
        subtile_x = host_x + (subtile_x - host_x) * kWalkReach / apart;
        subtile_y = host_y + (subtile_y - host_y) * kWalkReach / apart;
    }
    send({ d2d::net::d2gs::c2s::move_to(std::uint16_t(subtile_x), std::uint16_t(subtile_y), run) });
    // At a walk's speed (the slower), as when_still's wait; unknown spot: the most.
    const float apart = host_x > 0 || host_y > 0 ? std::hypot(subtile_x - host_x, subtile_y - host_y) : kWalkReach;
    walk_needs_ms = std::uint32_t(std::min(apart / kWalkSubtilesPerSec * 1000.f, 4000.f)) + 500;
    walk_to_x = subtile_x;
    walk_to_y = subtile_y;
    walk_sent_ms = steady_ms();
}

auto NetGame::heard_after_walk() const -> bool {
    return std::int32_t(spot_heard_ms - walk_sent_ms) >= std::int32_t(walk_needs_ms);
}

auto NetGame::host_spot() const -> std::pair<float, float> {
    if (walk_sent_ms != 0 && walk_goal_x < 0 && steady_ms() - walk_sent_ms >= walk_needs_ms && !heard_after_walk()) return { walk_to_x, walk_to_y };
    return { host_x, host_y };
}

auto NetGame::heading_to(float subtile_x, float subtile_y, float reach) const -> bool {
    return walk_sent_ms != 0 && walk_goal_x < 0 && std::hypot(walk_to_x - subtile_x, walk_to_y - subtile_y) <= reach && !heard_after_walk();
}

auto NetGame::swap_weapons() -> void {
    if (session.state() != d2d::net::JoinState::InGame) return;
    item_traffic_ms = steady_ms();                                // the hands' items change places (items_quiet)
    send({ d2d::net::d2gs::c2s::swap_weapons() });
}

auto NetGame::set_running(bool run) -> void {
    if (session.state() == d2d::net::JoinState::InGame) send({ d2d::net::d2gs::c2s::set_running(run) });
}

auto NetGame::hand(int skill, bool left) -> void {
    if (session.state() == d2d::net::JoinState::InGame) select(skill, left, 0xffffffff);
}

auto NetGame::select(int skill, bool left, std::uint32_t item) -> void {
    auto& held = hand_skill[left ? 1 : 0];
    if (held == std::pair{ skill, item }) return;
    held = { skill, item };
    send({ d2d::net::d2gs::c2s::select_skill(skill, left, item) });
}

auto NetGame::skill_at(int skill, bool left, float subtile_x, float subtile_y, std::uint32_t item) -> void {
    if (session.state() != d2d::net::JoinState::InGame || subtile_x < 0 || subtile_y < 0) return;
    select(skill, left, item);
    send({ d2d::net::d2gs::c2s::skill_at(left, std::uint16_t(subtile_x), std::uint16_t(subtile_y)) });
}

auto NetGame::skill_on(int skill, bool left, int type, std::uint32_t id, std::uint32_t item) -> void {
    if (session.state() != d2d::net::JoinState::InGame) return;
    select(skill, left, item);
    send({ d2d::net::d2gs::c2s::skill_on(left, std::uint32_t(type), id) });
}

auto NetGame::interact(int type, std::uint32_t id) -> void {
    if (session.state() == d2d::net::JoinState::InGame) send({ d2d::net::d2gs::c2s::interact(std::uint32_t(type), id) });
}

auto NetGame::waypoint(std::uint32_t id, int level) -> void {
    if (session.state() == d2d::net::JoinState::InGame) send({ d2d::net::d2gs::c2s::waypoint(id, std::uint16_t(level)) });
}

auto NetGame::pick_up(std::uint32_t id, bool to_cursor) -> void {
    if (session.state() != d2d::net::JoinState::InGame) return;
    picking = id;
    pick_asked_ms = steady_ms();
    if (to_cursor && !std::ranges::contains(picking_to_hand, id)) picking_to_hand.push_back(id);
    send({ d2d::net::d2gs::c2s::pick_up(id, to_cursor) });
}

auto NetGame::host_item(const d2d::d2s::Item& local) const -> std::uint32_t { return d2d::client::host_match(local, own_items); }

auto NetGame::nearest(int type, int cls, float subtile_x, float subtile_y, float within) const -> const Unit* {
    const Unit* best = nullptr;
    float best_distance = within;
    for (const auto& [unit_key, unit] : units) {
        if (unit.type != type || (cls >= 0 && unit.cls != cls)) continue;
        const float distance = std::hypot(unit.x - subtile_x, unit.y - subtile_y);
        if (distance <= best_distance) { best = &unit; best_distance = distance; }
    }
    return best;
}

auto NetGame::leave() -> void {
    send(session.leave());
    const auto until = steady_ms() + 1000;
    while (!closed() && steady_ms() < until) pump(steady_ms(), 0);
    d2d::log::info("net: left; {} unknown packets this game", log.unknown_count());
    log.summary();
}
