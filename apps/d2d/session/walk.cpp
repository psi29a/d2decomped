// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): walking, and handling the frame's events. The rest is in this directory.
#include "session.hpp"

#include "audio/audio.hpp"
#include "common.hpp"
#include "input/touch/input.hpp"
#include "internal.hpp"
#include "items/use_item.hpp"
#include "panels/automap_reveal.hpp"
#include "panels/panels.hpp"
#include "panels/store.hpp"
#include "platform.hpp"
#include "render/ingame.hpp"
#include "render/unit_slide.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"
#include "session/autosave.hpp"
#include "session/item_reconcile.hpp"
#include "session/lan_ignore.hpp"
#include "session/lan_left.hpp"
#include "ui.hpp"

#include <ambient_dip.hpp>
#include <automap_step.hpp>
#include <cairn_effect.hpp>
#include <cues.hpp>
#include <d2gs/c2s.hpp>
#include <d2s_items.hpp>
#include <inventory.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <log.hpp>
#include <quest_log_send.hpp>
#include <quests.hpp>
#include <shake.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <warp_fade.hpp>
#include <wear.hpp>
#include <weather.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <functional>
#include <initializer_list>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

// S->C 0x89 event 1, LAB_0046aee0: find StoneAlpha (object 17) in the
// client's room-near list, ask FUN_004cdb40 for client missile 0x120 at its
// subtile, then start FUN_0046ae50 from that missile row's Param1 and Range.
auto ClientSession::cairn_opened(std::uint32_t frame_ms) -> void {
    if (!level) return;
    const auto stones = world.game_data->missiles.find("cairnstones");
    if (stones == world.game_data->missiles.end()) return;
    const auto rooms_near = d2d::game::near_rooms(*world.game_data, *level, hero.player.x, hero.player.y);
    const auto stone = std::ranges::find_if(level->npcs, [&](const Npc& candidate) {
        return candidate.object_id == 17 && std::ranges::any_of(rooms_near, [&](const auto& room) { return room.first == level && room.second == candidate.room; });
    });
    const auto spot = stone == level->npcs.end() ? std::optional<std::pair<int, int>>{}
                                                 : std::pair{ int(std::lround(stone->x * 5.f - 0.5f)), int(std::lround(stone->y * 5.f - 0.5f)) };
    const auto effect = d2d::rules::cairn_client_event(true, true, spot, stones->second.param1, stones->second.range);
    if (!effect) return;
    cairn_flash = View::Shot{ &stones->second, (float(effect->subtile_x) + 0.5f) / 5.f, (float(effect->subtile_y) + 0.5f) / 5.f, 0, frame_ms };
    dip.start(effect->dip.fade_in, effect->dip.hold, effect->dip.back, d2d::rules::level_ids::kStonyField);
}

/**
 * Advance the client gameplay frame, synchronize joined-world state and drive player movement. Run
 * controller and optional touch commands through the existing world dispatch path.
 */
auto ClientSession::walk(const Mouse& mouse, bool over_ui, Audio& audio, std::uint32_t frame_ms, std::uint32_t last_ms) -> void {
        frame_now = frame_ms;
        if (net_game) {
            // The transport's timeouts (heard_ms, kSilentMs) run on NetGame::steady_now(), the clock the join handshake started on, not the frame clock (which steps 40 ms a frame when headless).
            net_game->pump(NetGame::steady_now(), wall_ms - wall_last_ms);
            // The host moved us (a correction, later warps and waypoints): there we are.
            // Only a spot on d2d's level: a warp's or waypoint's lands as d2d
            // takes it too (the same exit spot, FUN_005550b0).
            world.host_warps = true;
            if (net_game->take_reassign() && level) {
                net_moving_until = 0;
                rain.reassign(rain.rng, level->id, d2d::rules::level_ids::act_of(level->id));
                rain_cam_reset = true;
                d2d::rules::automap_pause(automap_reveal.step);     // FUN_004654c0 -> FUN_00459140
                const float to_x = (net_game->self_x + 0.5f) / 5.f - float(level->world_x), to_y = (net_game->self_y + 0.5f) / 5.f - float(level->world_y);
                const auto inside = [](const Level& where, float cell_x, float cell_y) {
                    return cell_x >= 0 && cell_y >= 0 && cell_x < float(where.ds1.width()) && cell_y < float(where.ds1.height());
                };
                if (!inside(*level, to_x, to_y))
                    d2d::log::info("net: the host put us at {}, {}, off level {} (the warp asked for: {})", net_game->self_x, net_game->self_y, level->id, net_warp_to);
                if (inside(*level, to_x, to_y)) {
                    hero.player.x = to_x;
                    hero.player.y = to_y;
                    hero.player.walking = false;
                    hero.interact_npc = -1;
                } else if (const Level* landed = [&]() -> const Level* {
                               // The warp asked for, else the last 0x03's area, else the
                               // act's level that holds the spot (a quest's door: Duriel's lair).
                               for (const int id : { net_warp_to, net_game->area })
                                   if (const Level* asked = id >= 0 ? world.game_data->level(id) : nullptr; asked && asked->ds1.width() > 0
                                       && inside(*asked, (net_game->self_x + 0.5f) / 5.f - float(asked->world_x), (net_game->self_y + 0.5f) / 5.f - float(asked->world_y))) return asked;
                               for (int id = 1; id < 137; ++id)
                                   if (d2d::rules::level_ids::act_of(id) == d2d::rules::level_ids::act_of(level->id))
                                       if (const Level* holder = world.game_data->level(id); holder && holder->ds1.width() > 0
                                           && inside(*holder, (net_game->self_x + 0.5f) / 5.f - float(holder->world_x), (net_game->self_y + 0.5f) / 5.f - float(holder->world_y))) return holder;
                               return nullptr;
                           }(); landed) {
                    // The host took the warp we asked for: there with it; else
                    // where its last 0x03 said (a caravan, a boat: a new act).
                    const float there_x = (net_game->self_x + 0.5f) / 5.f - float(landed->world_x), there_y = (net_game->self_y + 0.5f) / 5.f - float(landed->world_y);
                    if (inside(*landed, there_x, there_y)) world.arrive(landed, there_x, there_y, "the host's warp");
                    net_warp_to = -1;
                    level = world.level;
                }
            }
            // The host's player is the truth: d2d's walked on where the host's
            // couldn't (a door only d2d opened, a wall the host's path won't
            // take); 2 s that far apart and d2d goes back to where the host has us.
            // Counted from when d2d stops: mid-walk the host's place (0x95 / 0x96,
            // about every 2 s) lags 30+ subtiles behind (live 2026-10-25).
            if (level && net_game->host_x > 0) {
                const float drift = std::hypot((hero.player.x + float(level->world_x)) * 5.f - net_game->host_x, (hero.player.y + float(level->world_y)) * 5.f - net_game->host_y);
                const float back_x = net_game->host_x / 5.f - float(level->world_x), back_y = net_game->host_y / 5.f - float(level->world_y);
                if (hero.player.walking || drift < 15.f || back_x < 0 || back_y < 0 || back_x >= float(level->ds1.width()) || back_y >= float(level->ds1.height())) net_drift_ms = 0;
                else if (net_drift_ms == 0) net_drift_ms = frame_ms;
                else if (frame_ms - net_drift_ms > 2000) {
                    d2d::log::info("net: {:.0f} subtiles from the host's player; back to it", drift);
                    hero.player.x = back_x; hero.player.y = back_y; hero.player.walking = false; hero.interact_npc = -1;
                    net_drift_ms = 0;
                }
            }
            // The host killed us: d2d's death plays (DT, DD, the corpse); a
            // click then sends 0x41 and respawns here too.
            if (net_game->take_death() && !world.fight.dead()) world.fight.die(frame_ms);
            // The host's quest log news (0x5d): the Quest Log button, as the
            // single-player path raises it on a log change (FUN_004a2cb0).
            // Our quest words as the host has them (0x28): the quest log
            // and the NPCs' talk read these.
            if (net_game->quest_words) {
                hero.character.header.quests[std::size_t(std::clamp(hero.character.header.active_difficulty(), 0, 2))] = *net_game->quest_words;
                net_game->quest_words.reset();
            }
            // The host's FUN_00544190 has made the act test; FUN_004a2cb0 makes none.
            for (const int quest : net_game->quest_news) quest_log_notify(quest_log, quest);
            net_game->quest_news.clear();
            for (const int unique : std::exchange(net_game->unique_events, {})) unique_event(unique, frame_ms);
            for (const auto kind : std::exchange(net_game->quest_quakes, {}))
                if (kind != d2d::rules::QuestQuake::diablo || level->id == d2d::rules::level_ids::kChaosSanctuary)
                    quest_quakes.push_back({ kind, frame_ms });
            // 0x89 event 1 (LAB_0046aee0): with a StoneAlpha (object 17) in the
            // rooms near the player's (FUN_0065a620(room, 2, 0x11)), the
            // ambient dips from missile cairnstones in level 4, as
            // World::cain_operate's; FUN_004cdb40 at 0x46af25 also makes
            // client missile 0x120 at that stone for the row's Range.
            if (std::exchange(net_game->cairn_opened, false)) cairn_opened(frame_ms);
            if (const auto order = std::exchange(net_game->stone_order, std::nullopt)) scroll.order = *order;   // S->C 0x50 subtype 4
            // State 153 on a unit (0xa8 / 0xaa): its setfunc (FUN_004d87e0) dips
            // the ambient in the level of the unit's room, one the act has.
            for (const auto& cast : std::exchange(net_game->cloak_casts, {}))
                if (const auto frames = d2d::rules::state_cloak_dip(world.game_data->skills, cast.skill, cast.level); frames && level)
                    for (int id = 1; id < 137; ++id)
                        if (d2d::rules::level_ids::act_of(id) == d2d::rules::level_ids::act_of(level->id))
                            if (const Level* holder = world.game_data->level(id); holder && holder->ds1.width() > 0) {
                                const float cell_x = cast.x / 5.f - float(holder->world_x), cell_y = cast.y / 5.f - float(holder->world_y);
                                if (cell_x >= 0 && cell_y >= 0 && cell_x < float(holder->ds1.width()) && cell_y < float(holder->ds1.height())) {
                                    dip.start(frames->fade_in, frames->hold, frames->back, id);
                                    break;
                                }
                            }
            if (net_game->movie >= 0) hero.movie = std::exchange(net_game->movie, -1);
            // The host's states on us with a skill in their list: the client's state funcs run on them
            // (Hurricane's debris, Fight::hurricane_debris).
            hero.host_states.clear();
            for (const auto& [row, skill] : net_game->self_state_skills)
                if (std::ranges::contains(net_game->self_states, row) && std::size_t(row) < scene->state_names.size())
                    hero.host_states.emplace_back(scene->state_names[std::size_t(row)], d2d::game::Fight::SelfState{ .skill = skill.first, .level = skill.second });
            // Our stats as the host sets them: attributes, points, life / mana /
            // stamina and their maxima (8.8 fixed point, as in a save), level,
            // experience, gold. The host's word wins over d2d's own regen.
            // The maxima (7, 9, 11) are the character's own, as a save keeps
            // them (Miriam: 714 / 409 / 423): our items' and Battle Orders'
            // shares stay on top (Fight::own_stats).
            for (const auto& change : net_game->stat_changes) {
                if (change.id < 0 || change.id > 15) continue;
                auto& value = hero.character.stats.values[std::size_t(change.id)];
                value = change.add ? value + change.value : change.value;
                if (!change.add && (change.id == d2d::d2s::kMaxLife || change.id == d2d::d2s::kMaxMana || change.id == d2d::d2s::kMaxStamina)) {
                    const auto which = std::size_t(change.id - d2d::d2s::kMaxLife) / 2;   // life, mana, stamina
                    value += hero.item_max[which] + std::array<std::int64_t, 3>{ hero.bo_life, hero.bo_mana, 0 }[which];
                }
                if (std::getenv("D2D_NET_STATS")) d2d::log::info("net stat {} = {}", change.id, value);
            }
            net_game->stat_changes.clear();
            // What the host put in our bags (a pick-up, a buy): where the host put
            // it, so it keeps matching the host's item.
            for (auto& item : net_game->picked) {
                item.id = world.loot.next_id++;
                hero.character.items.push_back(std::move(item));
                world.cues.cue("item_pickup", 0, hero.player.x, hero.player.y);
            }
            net_game->picked.clear();
            // ...or onto our cursor (asked with the inventory open; FUN_004c2650 plays no sound). The
            // host's answer wins (rules::put_back_held). game.exe's client can't hold an item then: its
            // cursor moves only on the host's word, but d2d moves items locally first. An item taken into
            // the hand and put down again (0x19 then 0x18) before this answer was refused twice by the host
            // (0x18's FUN_00560200 places only a cursor item, mode 4): the reconcile below puts it back.
            if (auto to_hand = std::exchange(net_game->picked_to_hand, std::nullopt); to_hand) {
                if (hero.held) {
                    const std::uint32_t was = net_cursor ? net_cursor : net_game->host_item(*hero.held);
                    const auto host_copy = net_game->own_items.find(was);
                    d2d::rules::put_back_held(hero.character.items, hero.held, host_copy != net_game->own_items.end() ? &host_copy->second : nullptr);
                }
                to_hand->second.id = world.loot.next_id++;
                hero.held = std::move(to_hand->second);
                net_cursor = to_hand->first;
            }
            // Any local-first move the host refused: once no item traffic is in flight, each item d2d has
            // where the host has none of its code goes to a host place of its code no item of ours holds.
            if (net_game->items_quiet()) {
                const bool was_held = hero.held.has_value();
                auto& items = hero.character.items;
                const auto in_hand = [](const d2d::d2s::Item& item) {
                    return item.location == d2d::d2s::item_location::kEquipped
                        && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm);
                };
                std::vector<int> hands_before;
                for (const auto& item : items)
                    if (in_hand(item)) hands_before.push_back(item.id);
                const auto size_of = [&](const d2d::d2s::Item& item) { return d2d::rules::item_size(scene->rules, item.code); };
                if (const int moved = d2d::client::reconcile_items(items, hero.held, net_game->own_items, size_of); moved > 0) {
                    d2d::log::info("net: {} item(s) back where the host has them", moved);
                    // The requirements pass a host move ends with (FUN_0055dbc0): gear a refused move left short of
                    // them (a strength item out) comes on again with it back.
                    d2d::game::settle_requirements(*world.game_data, hero.character);
                    // The hands as a move into them leaves them (FUN_0063d1d0, wield_enters): one out of a hand is
                    // wielded no more (wield_leaves cleared it as it left), one back in one enters it, and with
                    // none wielded then, a hand's item that may be takes it.
                    for (auto& item : items)
                        if (!in_hand(item)) item.wielded = false;
                    for (auto& item : items)
                        if (in_hand(item) && !std::ranges::contains(hands_before, item.id)) d2d::rules::wield_enters(scene->rules, items, item);
                    if (std::ranges::none_of(items, &d2d::d2s::Item::wielded))
                        for (auto& item : items)
                            if (in_hand(item)) d2d::rules::wield_enters(scene->rules, items, item);
                }
                if (was_held && !hero.held) net_cursor = 0;            // the hand's item went back: none on the host's cursor
            }
            // The waypoints the host says we have (0x63) are the menu's: FUN_0049cf90 fills its record from the
            // packet, so one the host granted shows here too.
            if (const auto known = std::exchange(net_game->waypoints_known, std::nullopt)) {
                auto& record = hero.character.header.waypoints[std::size_t(hero.character.header.active_difficulty())];
                std::ranges::copy_n(known->begin(), record.size(), record.begin());
            }
            // A trade's end: the host sends our items again (a cancel, all
            // of them, new ids; live 2026-10-05): one item a spot, the last.
            if (net_game->trade_settling()) {
                auto& items = hero.character.items;
                for (std::size_t later = items.size(); later-- > 0;)
                    for (std::size_t earlier = 0; earlier < later; ++earlier)
                        if (items[earlier].location == items[later].location && items[earlier].panel == items[later].panel && items[earlier].column == items[later].column
                            && items[earlier].row == items[later].row && items[earlier].slot == items[later].slot && items[earlier].location != d2d::d2s::item_location::kEquipped) {
                            items.erase(items.begin() + std::ptrdiff_t(earlier));
                            --later;
                            break;
                        }
            }
            // The open store shows the host's stock (its ids, for 0x32), by tab.
            if (hero.store.npc >= 0 && net_game->trade_npc && net_game->store_items.size() != net_store_shown) {
                net_store_shown = net_game->store_items.size();
                for (auto& tab : hero.store.tabs) tab.clear();
                for (const auto& [id, stocked] : net_game->store_items) {
                    auto item = stocked;
                    item.id = int(id);
                    hero.store.tabs[std::size_t(std::clamp(item.panel - 1, 0, 3))].push_back(std::move(item));   // page 2 weapons, 4 misc (Akara's, recorded)
                }
            }
            // Once, a while in: how many of our items the host's match (the net
            // log says which don't).
            if (!net_items_checked && net_game->steady_now() > 3000 && !net_game->own_items.empty()) {
                net_items_checked = true;
                int matched = 0;
                for (const auto& item : hero.character.items) {
                    if (net_game->host_item(item)) ++matched;
                    else net_game->log.note("our " + item.code + " (location " + std::to_string(item.location) + ", panel " + std::to_string(item.panel) + " at "
                                            + std::to_string(item.column) + "," + std::to_string(item.row) + ", slot " + std::to_string(item.slot) + ") has no host item");
                }
                d2d::log::info("net: {} of our {} items match the host's ({} it has)", matched, hero.character.items.size(), net_game->own_items.size());
            }
            // d2d's walks of its own (up to an NPC, an object, an item, a melee
            // target): the host's player follows where ours is, every 300 ms
            // (a target the host can't stand on, an NPC's spot, it'd refuse).
            // Not while a warp or portal is being taken: ours may already
            // be in the next area, the host's isn't yet. Nor on a click's walk: the
            // host has its target, and our spot sent then (live 2026-10-25: 40 ms
            // after the click, before ours moved) stopped the host's where it stood.
            const bool area_change = (net_operate != 0 && net_operate_moves) || frame_ms < net_moving_until || net_game->holding();
            if (!hero.player.walking && net_game->steady_now() - net_clicked_ms > 500) net_clicked_walk = false;
            if (hero.player.walking && !net_clicked_walk && frame_ms - net_follow_ms >= 300 && !area_change) {
                net_follow_ms = frame_ms;
                net_game->move_to((hero.player.x + float(level->world_x)) * 5.f, (hero.player.y + float(level->world_y)) * 5.f, view.running);
            }
            // A trade walked to: asked for once the host has us within 6.
            if (net_trade_pending >= 0) {
                const auto vendor = net_game->units.find(std::uint64_t(1) << 32 | std::uint32_t(net_trade_pending));
                if (vendor == net_game->units.end() || frame_ms - net_trade_ms > 8000) {
                    net_game->log.note("the trade's NPC couldn't be reached on the host");
                    net_trade_pending = -1;
                    net_trade_asked = false;
                } else if (const float apart = std::hypot(net_game->host_x - vendor->second.x, net_game->host_y - vendor->second.y); apart > 6.f) {
                    if (frame_ms - net_follow_ms >= 500) {                      // she walks: after her, 2 out
                        net_follow_ms = frame_ms;
                        net_game->move_to(vendor->second.x + (net_game->host_x - vendor->second.x) / apart * 2.f,
                                          vendor->second.y + (net_game->host_y - vendor->second.y) / apart * 2.f, view.running);
                    }
                } else if (!net_trade_asked && net_game->steady_now() - net_game->walked_ms >= 500) {
                    // Asked once we've stopped, as a recorded host dropped it
                    // from a walking player. The cause isn't traced: the
                    // dispatcher's gate (FUN_0054d750 -> FUN_0057eec0) lets a
                    // walking player through (network.md). As a real client
                    // (recorded through d2proxy): where we see the NPC (0x59),
                    // then 0x13; the host answers with NPC info.
                    namespace c2s = d2d::net::d2gs::c2s;
                    net_game->npc_info = 0;
                    net_game->send_items({ c2s::unit_position(1, std::uint32_t(net_trade_pending), std::uint32_t(vendor->second.x), std::uint32_t(vendor->second.y)),
                                           c2s::interact(1, std::uint32_t(net_trade_pending)) });
                    net_trade_asked = true;
                } else if (net_trade_asked && net_game->npc_info == std::uint32_t(net_trade_pending)) {
                    // Talking: start the chat, then the trade (1), gamble (2: unverified) or travel (0).
                    namespace c2s = d2d::net::d2gs::c2s;
                    const auto host_npc = std::uint32_t(net_trade_pending);
                    if (net_trade_kind > 0) net_game->trade_npc = host_npc;
                    if (net_chat_npc != host_npc || net_trade_kind < 0) net_game->send_items({ c2s::npc_chat(true, 1, host_npc) });   // a talk: again, its first came before the 0x13 landed
                    net_chat_npc = host_npc;
                    if (net_trade_kind >= 0) net_game->send_items({ c2s::npc_action(std::uint32_t(net_trade_kind), host_npc, std::uint32_t(net_trade_extra)) });
                    net_trade_pending = -1;
                    net_trade_asked = false;
                }
            }
            // An object operated here: the host operates it only near
            // (FUN_00548b00 → FUN_00584540, range < 0x33) and drops a walking
            // player's 0x13 (FUN_0054d750), so it goes once the host has us
            // stopped close by; until then the host's player walks there.
            if (net_operate != 0) {
                const auto object = net_game->units.find(std::uint64_t(net_operate_type) << 32 | net_operate);
                // A warp: to its mouth (the host takes 0x13 within 0x33 and walks
                // the rest, FUN_00548b00 case 5; under 5 it warps).
                const bool warp = net_operate_type == 5 || net_operate_waypoint >= 0;   // a waypoint too: its object fills its tile
                const float spot_x = warp ? net_warp_x : object == net_game->units.end() ? 0.f : object->second.x;
                const float spot_y = warp ? net_warp_y : object == net_game->units.end() ? 0.f : object->second.y;
                if (object == net_game->units.end() || frame_ms - net_operate_ms > (warp ? 15000u : 8000u)) {
                    net_game->log.note("object " + std::to_string(net_operate) + " couldn't be reached on the host");
                    net_operate = 0;
                    net_warp_to = -1;
                } else if (const auto [at_x, at_y] = net_game->host_spot(); std::hypot(at_x - spot_x, at_y - spot_y) > (warp ? 2.f : 4.f)) {
                    // Not sent again while the last walk's still on its way
                    // there: each would restart host_spot's wait.
                    if (frame_ms - net_follow_ms >= 500 && !net_game->heading_to(spot_x, spot_y, warp ? 2.f : 4.f)) {
                        net_follow_ms = frame_ms;
                        net_game->move_to(spot_x, spot_y, view.running);
                    }
                } else if (net_game->steady_now() - net_game->walked_ms >= 500) {
                    if (net_operate_type == 0 && net_game->units.contains(net_operate) && net_game->corpses.end() == std::ranges::find(net_game->corpses, net_operate))
                        net_game->trade_request(net_operate);            // a player, not our corpse: a trade
                    else net_game->interact(net_operate_type, net_operate);
                    if (net_operate_waypoint >= 0) net_game->waypoint(net_operate, net_operate_waypoint);   // in reach and 10 s on from a level change, it goes at once
                    if (net_operate_waypoint >= 0) { net_waypoint_object = net_operate; net_waypoint_level = net_operate_waypoint; net_waypoint_ms = frame_ms; net_waypoint_tries = 0; net_game->waypoint_menu = 0; }
                    net_operate = 0;
                    net_operate_waypoint = -1;
                    if (net_operate_moves) net_moving_until = frame_ms + 5000;
                }
            }
            // Until the host moves us: its menu open (0x63) takes the level
            // (0x49); out of reach it walks us up and stops, so both again
            // (live 2026-10-18: a 0x49 before the menu, or within 10 s of a
            // level change, is dropped).
            if (net_waypoint_level >= 0) {
                if (net_warp_to < 0) {                               // there: the reassign took us
                    net_waypoint_level = -1;
                } else if (net_game->waypoint_menu == net_waypoint_object) {
                    net_game->waypoint(net_waypoint_object, net_waypoint_level);   // pending till the reassign: the retries below if it's dropped
                    net_game->waypoint_menu = 0;
                    net_waypoint_ms = frame_ms;
                } else if (frame_ms - net_waypoint_ms > 3000 && net_waypoint_tries < 3 && net_game->steady_now() - net_game->walked_ms >= 500) {
                    // Out of its reach the host walks us up (FUN_00548a50) and
                    // stops: again from there.
                    net_game->interact(2, net_waypoint_object);
                    net_game->waypoint(net_waypoint_object, net_waypoint_level);
                    net_waypoint_ms = frame_ms;
                    ++net_waypoint_tries;
                } else if (frame_ms - net_waypoint_ms > 3500) {
                    net_game->log.note("the host didn't open waypoint " + std::to_string(net_waypoint_object));
                    net_waypoint_level = -1;
                    net_warp_to = -1;
                }
            }
            // The host's doors (0x0e: opened by anyone, a monster too): d2d's
            // door nearest the host's object, to its mode and footprint.
            for (const auto& [id, mode] : net_game->object_modes) {
                const auto object = net_game->units.find(std::uint64_t(2) << 32 | id);
                if (object == net_game->units.end() || mode < 0 || mode > 2) continue;
                int door = -1;
                float best = 4.f;
                for (std::size_t i = 0; i < level->npcs.size(); ++i) {
                    const auto& npc = level->npcs[i];
                    if (npc.root != "objects" || !World::is_door(npc.operate_fn)) continue;
                    if (const float apart = std::hypot((npc.x + float(level->world_x)) * 5.f - object->second.x, (npc.y + float(level->world_y)) * 5.f - object->second.y); apart < best) { best = apart; door = int(i); }
                }
                if (door >= 0) world.set_door_mode(door, mode, frame_ms);
            }
            net_game->object_modes.clear();
            // A pick-up walked to: asked for once both of us are there.
            if (net_pick >= 0) {
                const auto found = net_game->ground.find(std::uint32_t(net_pick));
                if (found == net_game->ground.end()) {
                    net_pick = -1;
                } else if (std::hypot(net_game->host_x - float(found->second.x), net_game->host_y - float(found->second.y)) < 4.f
                           || (!hero.player.walking && std::hypot((hero.player.x + float(level->world_x)) * 5.f - float(found->second.x),
                                                                   (hero.player.y + float(level->world_y)) * 5.f - float(found->second.y)) < 4.f)) {
                    net_game->pick_up(found->first, inv_open);   // as game.exe's client: the inventory as it sends (FUN_00480930)
                    net_pick = -1;
                }
            }
            // A warp d2d's player set off for: the host's warp unit there (0x13).
            if (hero.take_warp >= 0 && hero.take_warp != net_warp_sent && std::size_t(hero.take_warp) < level->warps.size()) {
                const auto& warp = level->warps[std::size_t(hero.take_warp)];
                if (const auto* unit = net_game->nearest(5, -1, (warp.unit_x + float(level->world_x)) * 5.f, (warp.unit_y + float(level->world_y)) * 5.f, 15.f)) {
                    net_operate_type = 5; net_operate = unit->id; net_operate_ms = frame_ms; net_operate_moves = true; net_operate_waypoint = -1;   // as an object's: once the host has us there, stopped
                    // Its mouth: where one comes out (the free spot nearest the unit,
                    // then ExitWalk, FUN_005550b0). The unit sits in the rocks, and
                    // the host's walk to it (FUN_00548a50) stalls from the wrong side;
                    // game.exe's client walks round to the mouth first (live 2026-10-17).
                    const auto [free_x, free_y] = level->nearest_free(warp.unit_x, warp.unit_y);
                    net_warp_x = (free_x + warp.exit_x + float(level->world_x)) * 5.f;
                    net_warp_y = (free_y + warp.exit_y + float(level->world_y)) * 5.f;
                    net_warp_to = warp.destination;
                }
            }
            net_warp_sent = hero.take_warp;
        }
        // The skill buttons: a change goes to the World (0x3c), which runs a
        // right-button aura (a Paladin's).
        if (std::uint32_t(skillbar.left) != character.header.left_skill) net.send(cmd::SelectSkill{ skillbar.left, true });
        if (std::uint32_t(skillbar.right) != character.header.right_skill || (view.aura != 0) != (scene->skills.get(skillbar.right) && scene->skills.get(skillbar.right)->aura))
            net.send(cmd::SelectSkill{ skillbar.right, false });
        focused().charged = skillbar.items();        // the save keeps which items they come from (World::save_header)
        // The skill shrine's +all skills while its boost lasts.
        skillbar.extra.clear();
        for (const auto& [id, value] : view.boost) if (id == d2d::d2s::kAllSkills) skillbar.extra.push_back({ .stat = d2d::d2s::kAllSkills, .value = value });
        // The NPC the client's talking with (it stands meanwhile), when that changes:
        // an item panel keeps the talk till it shuts (FUN_004b3fe0). Asked again once
        // the frame's windows opened, so a menu shut before the next frame is told too.
        // Each report goes as its player's order (order_as).
        const auto talk_order = [&](int player_id, int npc) { order_as(player_id, cmd::Chat{ npc }); };
        const auto report_talk = [&] {
            const int owner = focus_id();
            const int talk = npc_menu.npc >= 0 ? npc_menu.npc : speech.npc >= 0 ? speech.npc : use_item.open() ? use_item.npc : store.npc;
            if (talk == talking_sent && owner == talking_for) return;
            if (owner != talking_for && talking_sent >= 0) talk_order(talking_for, -1);   // the last owner's talk shut with the screen (take_focus)
            if (owner == talking_for || talk >= 0) talk_order(owner, talk);
            talking_sent = talk;
            talking_for = owner;
        };
        report_talk();
        // A joined game, as game.exe's client: 0x2f opens a talk, 0x30 shuts
        // it (the host's quests' "talk closed", FUN_00543d50). Checked every
        // frame, so a talk opened before the host's NPC is known opens once it is.
        if (net_game) {
            namespace c2s = d2d::net::d2gs::c2s;
            if (const auto* waited = net_interact_pending >= 0 ? net_npc(net_interact_pending) : nullptr) {
                net_trade_pending = int(waited->id);
                net_trade_kind = -1; net_trade_extra = 0;
                net_trade_ms = frame_now;
                net_trade_asked = false;
                net_interact_pending = -1;
            }
            const int talk = talking_sent;
            const auto* host_npc = talk >= 0 && level && std::size_t(talk) < level->npcs.size() && level->npcs[std::size_t(talk)].root != "objects" ? net_npc(talk) : nullptr;
            if (net_chat_npc && (!host_npc || host_npc->id != net_chat_npc)) { net_game->send_items({ c2s::npc_chat(false, 1, net_chat_npc) }); net_chat_npc = 0; }
            if (host_npc && host_npc->id != net_chat_npc) { net_chat_npc = host_npc->id; net_game->send_items({ c2s::npc_chat(true, 1, net_chat_npc) }); }
        }
        if (mouse.press_this_frame || !mouse.down) hold_interact = false;
        if (lan_client) for (const auto& command : net.receive()) send(command);   // the UI's (belt, items, points, waypoints) go to the host, in order
        // An act's load runs no game frame (FUN_0044efa0 skips FUN_00481600 till 0x04): no input from the mouse,
        // pad or touch the frame after the change, whichever order the event and this stage came in.
        if (!act_load.take_input()) {
            bool mouse_walks = false;                       // the mouse asked for a walk this frame (sent or not at its cadence)
            for (auto& command : input(mouse, over_ui)) {
                auto* move = std::get_if<cmd::Move>(&command);
                mouse_walks = mouse_walks || move != nullptr;
                if (move && !click_goes(*move, frame_ms)) continue;
                if (mouse.press_this_frame && std::holds_alternative<cmd::Interact>(command)) hold_interact = true;   // set before the tick applies it
                send(command);
            }
            // The screen's pad plays the screen's player (local co-op: a partner's while they have it).
            const Send to_world = [this](const Command& command) { send(command); };
            const bool touch_field_walk = touch_enabled && last_device == touch::LastDevice::Touch && touch_shows_field_controls();
            const UnitState& walk_from = lan_client ? view.player : focused().player;   // a LAN client's own World never moves: the host's View
            if (!touch_field_walk)
                pad_walk(pad, walk_from, view.running, view.dead && !view.ghost, pad_walks(), to_world);   // a ghost walks
            else if (pad.walking) {
                to_world(cmd::Move{ walk_from.x, walk_from.y, true });
                pad.walking = false;
            }
            const bool field = !loot_chooser.open && pad_field() && !game_menu.open && !chat_typing && !gold_box;
            key_walk_frame(field && !coop_typing(), pad.walking || mouse_walks, to_world);
            apply_skill_pad(pad, focused().player, view.dead, !loot_chooser.open && pad_field(), focused().character.name, int(focused().character.header.right_skill),
                            focused().character.header.expansion(), skill_actions, to_world);
            if (const int panel = std::exchange(pad.wants_panel, -1); panel >= 0) open_assigned_panel(panel);
            drive_touch();
        }
        // Fixed ticks of kTickMs on the game clock (rules::GameClock: a stall, a pause
        // and the ticks past five a frame never reach it).
        if (world_ms == 0) world_ms = frame_ms - std::min<std::uint32_t>(frame_ms - last_ms, kTickMs);
        if (lan_client) {
            for (const auto& command : net.receive()) send(command);
            lan_client_frame(mouse, audio, frame_ms);
            return;
        }
        lan_poll();
        bool ticked = false, autosave = false;
        lan_cue_from = 0;                                   // the frame's cues (publish takes them after its ticks): each turn sends from where the last left off
        // A game menu opened this frame stops it now: the clock's pause starts with the next frame.
        const bool paused = !net_game && !lan_host && (game_menu.open || controls.open);
        for (int ticks = 0; !paused && frame_ms - world_ms >= kTickMs && ticks < 5; ++ticks) {
            prev_x = view.player.x; prev_y = view.player.y;
            std::vector<Order> orders;
            for (auto& command : net.receive()) orders.push_back({ focus_id(), std::move(command) });   // the screen's player's
            for (auto& command : lead_orders) orders.push_back({ hero.id, std::move(command) });       // the first player's field play meanwhile
            lead_orders.clear();
            for (auto& coop_player : coop) {                // the other co-op players' (their pads')
                for (auto& command : coop_player.orders) orders.push_back({ coop_player.id, std::move(command) });
                coop_player.orders.clear();
            }
            for (auto& lan_player : lan_players) {          // the LAN joiners'
                for (auto& command : lan_player.orders) orders.push_back({ lan_player.id, std::move(command) });
                lan_player.orders.clear();
            }
            world.split_levels = lan_host.has_value();     // hosting: each player on their own level (lan-host stage 9)
            world.turn_done = world.split_levels ? std::function<void()>([this] { lan_publish(); }) : std::function<void()>{};
            world.fight.screen = tick_screen();
            const std::uint32_t frame_before = world.quest_clock.frame;
            world.tick(orders, world_ms + kTickMs, world_ms);
            if (autosave_due(frame_before, world.quest_clock.frame)) autosave = true;
            world_ms += kTickMs;
            ticked = true;
        }
        if (autosave && !net_game) save();                  // FUN_0052ca10: every player's (a joined game.exe host sends us ours)
        if (ticked && focused().interact_npc < 0) hold_interact = false;   // talked, gone, or nothing queued (a portal, corpse or non-menu unit sets none)
        if (!ticked && view.level == world.level) return;
        if (ticked && g_unit_slide && view.level == world.level) remember_slides(view, slide_from);   // where the View had them: the slide's start
        else slide_from.clear();
        publish();
        // What the World said, handled once the View it came in is here
        // (the hire list's offers come with it).
        for (const auto& event : view.events) {
            if (const auto* traded = std::get_if<ev::TradeResult>(&event)) trade_result(*traded, mouse.x, mouse.y);
            handle(event, audio, frame_ms);
        }
        // A partner's: a window to open (an NPC talked to, the stash) takes
        // the screen when it's free; the rest is the screen's business only.
        for (auto& other : world.players) {
            if (other->id == focus_id()) continue;
            if (std::ranges::contains(lan_players, other->id, &LanPlayer::id)) continue;   // a LAN joiner's are its View's (lan_publish)
            const auto said = std::exchange(other->events, {});
            for (const auto& event : said)
                if (std::holds_alternative<ev::MusicCue>(event)) handle(event, audio, frame_ms);
            // The last window asked for, unless a quest shut it again (S->C 0x62); a
            // 0x5d's unclickable NPC is the shared screen's.
            const Event* opens = nullptr;
            for (const auto& event : said)
                if (const auto* asked = std::get_if<ev::OpenUI>(&event)) {
                    if (asked->kind == ev::OpenUI::unclickable) handle(event, audio, frame_ms);
                    else opens = asked->kind == ev::OpenUI::shut ? nullptr : &event;
                }
            if (!opens) continue;
            if (!focus_free()) {
                // A talk whose menu never shows ends at once: off the NPC's talkers; a stash's
                // or a waypoint's shuts as its close button would, or it stays their interaction
                // (FUN_00564d50, FUN_00584f60).
                const auto& asked = std::get<ev::OpenUI>(*opens);
                const auto kind = asked.kind;
                if (kind == ev::OpenUI::talk) talk_order(other->id, -1);
                else if (kind == ev::OpenUI::stash) order_as(other->id, cmd::CloseStorage{ false });
                else if (kind == ev::OpenUI::waypoint) order_as(other->id, cmd::Waypoint{ asked.npc, 0 });
                continue;
            }
            take_focus(other->id);
            handle(*opens, audio, frame_ms);
            break;
        }
        report_talk();
        if (net_game) net_quests(frame_ms);
    }

// The NPC's windows shut as S->C 0x62 does on the client (LAB_004b5320 ->
// FUN_004b3c20: menu, store, item panel and speech); another NPC's stay.
auto ClientSession::shut_npc_windows(int npc) -> void {
        if (npc < 0) return;
        if (store.npc == npc) { send(cmd::CloseTrade{}); store = {}; inv_open = false; }
        if (npc_menu.npc == npc) npc_menu = {};
        if (speech.npc == npc) speech = {};
        if (use_item.npc == npc) use_item = {};
        if (menu_after_speech == npc) menu_after_speech = -1;
    }

// One World event on the client: its line, sound, panel or log entry (a quest's log
// entry only in the record's act, FUN_00544190: rules::quest_log_send_in_act).
auto ClientSession::handle(const Event& event, Audio& audio, std::uint32_t frame_ms) -> void {
        if (const auto* message = std::get_if<ev::Message>(&event)) {   // a LAN game's line for everyone, as game.exe words them
            auto text = [&](std::uint16_t id) { return string_id(*scene, id); };
            auto named = [&](std::uint16_t id) { auto pattern = text(id); if (const auto spot = pattern.find("%s"); spot != std::string::npos) pattern.replace(spot, 2, message->name); return pattern; };
            switch (message->kind) {
            case ev::Message::chat:   // "name: text", the name gold; a listed speaker's is dropped
                if (!d2d::client::lan_line_ignored(lan_ignored, *message)) add_chat(message->name + text(0xfd0) + message->text, 0, message->name.size());
                break;
            case ev::Message::joined: if (message->name != character.name) add_chat(named(0xe39), 4); break;             // "%s joined our world..."
            case ev::Message::left: {                                                                                     // "%s left our world..." / " dropped due to timeout."
                auto line = named(lan_left_string(message->sub));
                add_chat(message->sub == 1 ? message->name + line : line, 4);
                break;
            }
            case ev::Message::slain: add_chat(message->name + (message->text.empty() ? text(0xe41) : text(0xe3f) + message->text), 4); break;   // " was slain." / " was slain by " + the killer
            case ev::Message::party: {                                                                                    // 0x5a event 7: its colour byte by type (FUN_005a5690, jump table 0x5a5720)
                const int sub = message->sub;
                const int colour = sub == 1 || sub == 2 ? 4 : sub == 3 ? 8 : sub == 4 ? 0 : sub == 5 || sub == 7 || sub == 8 ? 2 : sub == 6 || (sub >= 9 && sub <= 11) ? 9 : 3;
                if (auto line = party_text(sub, message->name); !line.empty()) add_chat(line, colour);
                break;
            }
            case ev::Message::hostile_cooldown: add_chat(text(0x2a38), 0); break;                                          // 0x5a event 0x10 (FUN_00566d90 colour 0, FUN_0049eb10)
            }
            return;
        }
        if (const auto* level_changed = std::get_if<ev::LevelChanged>(&event)) {
            net_interact_pending = -1;                    // its index was the old level's
            // Another act: the server's 0x05 and 0x03 (FUN_0053acc0), the loading screen till 0x04.
            const bool same_act = d2d::rules::level_ids::act_of(level_changed->from->id) == d2d::rules::level_ids::act_of(level->id);
            if (!same_act) act_load.changed();
            // A warp in the loaded act: the host's 0x15 with flag 1 finds our player in a room, so the world
            // fades in from black (FUN_004654c0 -> FUN_004dbfe0), unless the player's current skill has
            // Skills.txt warp (a Teleport's or Dragon Flight's reassign, ev::Reassigned, never fades). After
            // an act's load the 0x15 (FUN_0053a2f0 -> FUN_005394a0) finds no player: 0x03 freed the old act's
            // rooms and the units' paths in them (FUN_0061afd0 -> FUN_0061a840), and the 0x59 that makes it
            // again comes after, with the rooms (FUN_00537b50). So an act change shows the loading screen only.
            if (same_act && level_changed->warp && d2d::rules::warp_fade_starts(true, true, level_changed->warp_skill, 1)) warp_fade.start(frame_ms);
            if (level_changed->from->layer != level->layer) {
                // A layer change saves the old layer's map and loads the
                // new one's (FUN_00458d40).
                save_automap(automap, automap_dir(world), character.name, automap_seeds(*scene), level_changed->from->layer);
                const bool seen = other_automaps.count(level->layer) != 0;
                other_automaps[level_changed->from->layer] = std::move(automap);
                automap = std::move(other_automaps[level->layer]);
                if (!seen) load_automap(automap, automap_dir(world), character.name, automap_seeds(*scene), level->layer, automap_cel_counts(*scene));
                if (level_changed->keep_map) automap.open = other_automaps[level_changed->from->layer].open;
            }
            hovered_npc = -1;
            // The slide carries on in the new level's cells (a warp's
            // distance still snaps).
            const float shift_x = float(level_changed->from->world_x - level->world_x);
            const float shift_y = float(level_changed->from->world_y - level->world_y);
            prev_x += shift_x;
            prev_y += shift_y;
            if (level_changed->warp) {
                rain_cam_reset = true;
            } else {
                cam_x += shift_x;
                cam_y += shift_y;
                rain_cam_x += shift_x;
                rain_cam_y += shift_y;
            }
            npc_menu = {}; store = {}; speech = {}; waypoint = {}; use_item = {}; menu_after_speech = -1;
            unclickable_npcs.clear();                             // its units come anew, clickable
            cairn_flash.reset();
            shake = {}; quest_quakes.clear(); audio.stop_quake();
            spark_trail.clear();                                  // the trails were the last level's
            level_ms = frame_ms;                                  // its song comes in 3 s later
            rain.reassign(rain.rng, level->id, d2d::rules::level_ids::act_of(level->id));   // the host's 0x15 for the warp
            d2d::rules::automap_pause(automap_reveal.step);
            return;
        }
        if (const auto* shaken = std::get_if<ev::Quake>(&event)) { shake.start(shaken->quake.power, shaken->quake.rise, shaken->quake.hold, shaken->quake.fall, frame_ms); return; }
        if (const auto* quake = std::get_if<ev::QuestQuake>(&event)) { quest_quakes.push_back({ quake->kind, frame_ms }); return; }
        if (const auto* stones = std::get_if<ev::StoneOrder>(&event)) { scroll.order = stones->order; return; }   // 0x7bf098, 0x7bf254 = 0
        if (const auto* cursor = std::get_if<ev::UseCursor>(&event)) {   // S->C 0x3f: the identify cursor, as a right-click on the scroll
            if (scene && std::ranges::contains(character.items, cursor->item, &d2d::d2s::Item::id)) {
                identify_with = cursor->item;
                audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorIdentifyReady, 1.f, 0);
            }
            return;
        }
        if (const auto* ambient_dip = std::get_if<ev::AmbientDip>(&event)) {
            if (ambient_dip->level == d2d::rules::level_ids::kStonyField) cairn_opened(frame_ms);
            else dip.start(ambient_dip->fade_in, ambient_dip->hold, ambient_dip->back, ambient_dip->level);
            return;
        }
        if (std::holds_alternative<ev::Lightning>(event)) { rain.set_off(); return; }
        if (std::holds_alternative<ev::Reassigned>(event)) {
            rain.reassign(rain.rng, level->id, d2d::rules::level_ids::act_of(level->id));
            rain_cam_reset = true;
            d2d::rules::automap_pause(automap_reveal.step);
            return;
        }
        if (const auto* news = std::get_if<ev::QuestNews>(&event)) {
            if (d2d::rules::quest_log_send_in_act(news->quest, view_act())) {
                if (news->quest > 0 && std::size_t(news->quest) < quest_log.shown.size())   // FUN_004a2cb0: the state byte into 0x7bf380
                    quest_log.shown[std::size_t(news->quest)] = std::uint8_t(news->state >= 0 ? news->state : view.quest_log[std::size_t(news->quest)]);
                quest_log_notify(quest_log, news->quest);
            }
            return;
        }
        if (const auto* logs = std::get_if<ev::QuestLogs>(&event)) {
            quest_log.shown = logs->states;
            quest_log_answered(quest_log, quest_bits(), quest_state());
            return;
        }
        if (const auto* music = std::get_if<ev::MusicCue>(&event)) { audio.quest_music(*scene, music->sound, frame_ms, music->jingle_ms, music->back_ms, music->from_block); return; }
        if (std::holds_alternative<ev::TradeResult>(event)) return;   // walk() opens its box, at the mouse
        if (const auto* unique = std::get_if<ev::UniqueEvent>(&event)) { unique_event(unique->event, frame_ms); return; }
        if (const auto* service = std::get_if<ev::ServiceResult>(&event)) {   // S->C 0x58 (FUN_004c0550)
            if (service->kind == 0) {                                          // an object's panel opens (FUN_004c0380)
                open_object_item(service->npc);
            } else if (service->npc == use_item.npc) {
                use_item_reply(service->kind, &audio);
            }
            return;
        }
        if (const auto* object_speech = std::get_if<ev::Speech>(&event)) {   // FUN_004a1600 mode 2: the speech box, heard at once
            speech = start_speech(*scene, object_speech->npc, std::uint16_t(object_speech->string), frame_ms);
            send(cmd::QuestMessage{ object_speech->npc, object_speech->string });
            menu_after_speech = -1;
            return;
        }
        const auto& open_ui = std::get<ev::OpenUI>(event);
        if (open_ui.kind == ev::OpenUI::shut) {   // S->C 0x62 (0x4b5320): a quest took the NPC away
            shut_npc_windows(open_ui.npc);
            return;
        }
        if (open_ui.kind == ev::OpenUI::unclickable) {   // the 0x5d with it (LAB_004a2c70 / LAB_004a2c90)
            unclickable_npcs.push_back(open_ui.npc);
            return;
        }
        if (open_ui.kind == ev::OpenUI::stash) {
            report_storage_closes();                // a close earlier this frame first
            stash_open = inv_open = true; char_open = quest_log.open = false;
            return;
        }
        if (open_ui.kind == ev::OpenUI::trade) { inv_open = true; char_open = stash_open = cube_open = quest_log.open = false; return; }
        if (open_ui.kind == ev::OpenUI::hire) {
            npc_menu = open_hire_menu(*scene, open_ui.npc, hire_offers, character.stats.get(d2d::d2s::kGold) + character.stats.get(d2d::d2s::kGoldBank));
            return;
        }
        if (open_ui.kind == ev::OpenUI::waypoint) {
            waypoint = { .open = true, .tab = view_act(), .npc = open_ui.npc };   // on the act's own tab
            inv_open = char_open = stash_open = cube_open = quest_log.open = false;
            return;
        }
        // A joined game's lines are the host's (0x27, net_quests): ones that
        // came first, else none till they come.
        auto lines = open_ui.quest;
        if (net_game) {
            const auto* host_npc = net_npc(open_ui.npc);
            const bool early = host_npc && host_npc->id == net_early_quest.id && world_ms - net_early_ms < 3000;
            lines = early ? net_early_quest.lines : std::vector<d2d::rules::QuestMsg>{};
            net_early_quest = {};
        }
        open_menu(open_ui.npc);
        take_npc_quest(open_ui.npc, std::move(lines), frame_ms);
    }

}  // namespace d2d::client
