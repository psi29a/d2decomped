// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): hosting d2d players over the LAN (docs/design/lan-host.md). A joiner
// is a World player like a local co-op partner; its commands come over the socket and
// its own View goes back each tick. The rest is in this directory.
#include "session.hpp"

#include "audio/audio.hpp"
#include "load.hpp"
#include "panels/panels.hpp"
#include "session/lan_cues.hpp"
#include "session/lan_left.hpp"
#include "session/lan_recovery.hpp"
#include "ui.hpp"

#include <cues.hpp>
#include <d2gs/refusal.hpp>
#include <gamedata.hpp>
#include <lan.hpp>
#include <level.hpp>
#include <level_builder.hpp>  // IWYU pragma: keep (GameData::builder's type)
#include <level_ids.hpp>
#include <log.hpp>
#include <protocol.hpp>
#include <replication.hpp>
#include <rules.hpp>
#include <sound_mix.hpp>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <span>
#include <string>
#include <thread>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

namespace {
// D2D_LAN_SAVE_SECONDS (tests): a joiner's save goes back this often too, besides the game's autosave
// (session/autosave.hpp). 0: only with that one.
auto lan_save_ms() -> std::uint32_t {
    if (const char* seconds = std::getenv("D2D_LAN_SAVE_SECONDS")) return std::uint32_t(std::max(1, std::atoi(seconds))) * 1000u;
    return 0;
}
auto steady_ms() -> std::uint32_t {
    return std::uint32_t(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count());
}
}  // namespace

auto ClientSession::lan_poll() -> void {
        if (!lan_host || !scene) return;
        d2d::net::lan::Bytes info(9);
        for (int shift = 0; shift < 32; shift += 8) info[std::size_t(shift / 8)] = std::uint8_t(scene->map_seed >> shift);
        info[4] = std::uint8_t(scene->difficulty);
        info[5] = std::uint8_t(world.act());
        lan_host->welcome_info = std::move(info);
        // A trade done: both files at once, so no older one still has what was given away. One that fails is tried
        // again; a player who leaves takes theirs along.
        if (std::exchange(lan_trades_seen, world.trades_done) != world.trades_done) {
            for (auto& lan_player : lan_players) lan_player.trade_save.owe();
            lan_trade_save.owe();
        }
        const auto save_ms = steady_ms();
        for (auto& lan_player : lan_players)
            if (lan_player.trade_save.due(save_ms)) lan_player.trade_save.attempted(lan_send_save(lan_player), save_ms);
        if (lan_trade_save.due(save_ms)) {
            world.act_as(world.lead());
            const auto unsaved = world.save();
            if (!unsaved.empty()) d2d::log::warn("{}: {}", world.lead().character.name, unsaved);
            lan_trade_save.attempted(unsaved.empty() || !world.characters, save_ms);   // no store (--no-save): none to write
        }
        for (auto& event : lan_host->poll()) {
            using Type = d2d::net::lan::Host::Event::Type;
            if (event.type == Type::Joined) {
                auto joining = character_of_bytes(*scene, std::as_bytes(std::span(event.hello.save)));
                if (!joining) { lan_host->kick(event.client, "the host couldn't read your character"); continue; }
                if (world.players.size() >= 4) { lan_host->kick(event.client, "the game is full"); continue; }
                // game.exe's join checks, in its order (FUN_00569d80, d2s-header.md), and its texts (tcpip-menu.md).
                const auto& asking = joining->header;
                const auto& hosting = hero.character.header;
                const auto reason = d2d::net::d2gs::join_refusal(std::uint32_t(asking.status | asking.progression << 8),
                                                                 { .expansion = hosting.expansion(), .hardcore = hosting.hardcore(), .difficulty = scene->difficulty });
                if (reason != 0) {
                    lan_host->kick(event.client, string_id(*scene, d2d::net::d2gs::refusal_string(reason, asking.expansion())));
                    d2d::log::info("lan: {} refused (reason {:#x})", joining->name, reason);
                    continue;
                }
                auto& seated = world.join(*joining, true);   // on their own machine: their own level (World::split_levels), the host's screen stays one
                const int seat_id = seated.id;
                const auto& raw = event.hello.save;
                lan_players.push_back({ .client = event.client, .id = seat_id, .view_enc = {}, .orders = {},
                                        .save = std::vector<std::byte>(reinterpret_cast<const std::byte*>(raw.data()), reinterpret_cast<const std::byte*>(raw.data()) + raw.size()),
                                        .saved_ms = steady_ms() });
                d2d::log::info("lan: {} joined as player {} (client {})", joining->name, seat_id, event.client);
                world.announce({ ev::Message::joined, joining->name, {} });
            } else if (event.type == Type::Command) {
                const auto found = std::ranges::find(lan_players, event.client, &LanPlayer::client);
                if (found == lan_players.end()) continue;
                if (auto command = d2d::game::decode(event.command)) found->orders.push_back(std::move(*command));
                else d2d::log::warn("lan: client {} sent a command that doesn't decode ({} bytes)", event.client, event.command.size());
            } else if (event.type == Type::Resync) {
                const auto found = std::ranges::find(lan_players, event.client, &LanPlayer::client);
                if (found == lan_players.end()) continue;
                found->view_enc.reset();              // the next View is whole
                d2d::log::info("lan: player {} asked for a whole View", found->id);
            } else if (event.type == Type::Left) {
                const auto found = std::ranges::find(lan_players, event.client, &LanPlayer::client);
                if (found == lan_players.end()) continue;
                if (event.goodbye) {                  // still connected: their last save, then close
                    lan_send_save(*found);
                    lan_host->close(event.client);
                }
                lan_remove(*found, event.reason, !event.goodbye);
                lan_players.erase(found);
            }
        }
        if (const auto every = lan_save_ms(); every != 0) {
            const auto now = steady_ms();
            for (auto& lan_player : lan_players)
                if (now - lan_player.saved_ms >= every) lan_send_save(lan_player);
        }
    }

auto ClientSession::lan_send_save(LanPlayer& lan_player) -> bool {
        lan_player.saved_ms = steady_ms();
        const auto found = std::ranges::find_if(world.players, [&](const auto& seated) { return seated->id == lan_player.id; });
        if (found == world.players.end()) return false;
        world.act_as(**found);
        auto bytes = world.save_bytes(lan_player.save);
        world.act_as(world.lead());
        if (!bytes) { d2d::log::warn("lan: player {}'s save: {}", lan_player.id, bytes.error()); return false; }
        const auto sent = lan_host->send_save(lan_player.client, std::span(reinterpret_cast<const std::uint8_t*>(bytes->data()), bytes->size()));
        if (sent) lan_player.save = std::move(*bytes);
        d2d::log::info("lan: player {}'s save sent ({} bytes){}", lan_player.id, lan_player.save.size(), sent ? "" : ": not delivered");
        return sent;
    }

auto ClientSession::lan_remove(LanPlayer& lan_player, const std::string& why, bool dropped) -> void {
        const auto* saved_store = std::exchange(world.characters, nullptr);   // their save is theirs: none written here
        if (const auto found = std::ranges::find_if(world.players, [&](const auto& seated) { return seated->id == lan_player.id; }); found != world.players.end())
            world.announce(lan_left((*found)->character.name, dropped));
        world.leave(lan_player.id);
        world.characters = saved_store;
        // FUN_0052c900: a player gone, everyone still in is saved too.
        for (auto& other : lan_players)
            if (&other != &lan_player) lan_send_save(other);
        world.act_as(world.lead());
        if (const auto unsaved = world.save(); !unsaved.empty()) d2d::log::warn("{}: {}", world.lead().character.name, unsaved);
        d2d::log::info("lan: player {} left ({})", lan_player.id, why);
    }

// The host's save of our character into its file; one that can't be written is kept, to try again (lan_client_frame).
auto ClientSession::lan_write_save(std::span<const std::byte> save) -> void {
        const std::string why = lan_store ? lan_store->save_bytes(character.name, save) : std::string("no save folder");
        d2d::log::info("lan: the host's save of {}: {}", character.name, why.empty() ? "written" : why);
        std::vector<std::byte> unwritten;
        if (!why.empty() && lan_store) unwritten.assign(save.begin(), save.end());
        lan_unwritten = std::move(unwritten);
        lan_owed.attempted(lan_unwritten.empty(), steady_ms());
    }

// Goodbye to the host, its last save of us written; one still unwritten is tried a last time.
auto ClientSession::lan_leave() -> void {
        if (lan_owed.owed) lan_write_save(std::vector(lan_unwritten));
        if (!lan_client || !lan_client->connected()) return;
        lan_client->leave();
        // The host answers with our last save and closes; wait a little for it.
        for (int wait = 0; wait < 300 && lan_client->connected(); ++wait) {
            for (auto& event : lan_client->poll()) {
                if (event.type == d2d::net::lan::Client::Event::Type::Save) lan_write_save(std::as_bytes(std::span(event.view)));
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
        lan_client.reset();
    }

// Each joiner's pending cinematic, then its View, after the host's tick.
auto ClientSession::lan_publish() -> void {
        if (!lan_host || !scene) return;
        for (auto& lan_player : lan_players) {
            const auto found = std::ranges::find_if(world.players, [&](const auto& seated) { return seated->id == lan_player.id; });
            // S->C 0x61 to its client (FUN_0053d940), whichever level's turn it is; its movie flag goes off next tick.
            if (found != world.players.end() && (*found)->movie >= 0 && lan_host->send_movie(lan_player.client, (*found)->movie)) (*found)->movie = -1;
            // Split levels: this turn's level only (a leaver: on its new level's). World::tick leaves the others out of `players`.
            const bool on_turn = found != world.players.end() && world.here(**found);
            // The tick's sounds (publish takes them after): this turn's, and what other levels' turns put on the joiner itself.
            const auto cues_here = joiner_cues(world.cues.due, lan_cue_from, game::unit_key(game::kSoundOnPlayer, lan_player.id), on_turn, lan_player.kept_cues);
            if (!on_turn) continue;
            world.act_as(**found);
            auto out = world.view();
            world.act_as(world.lead());
            out.clock_ms = world.now;                      // inside the tick: its time, not world_ms (the last one's)
            // Those it could hear where it stands go as delays from now: its clock isn't ours, it adds its
            // own (lan_client_frame).
            for (const auto& cue : cues_here) {
                if (cue.sound <= 0 || std::size_t(cue.sound) >= world.game_data->sounds.size()) continue;
                const auto& row = world.game_data->sounds[std::size_t(cue.sound)];
                const auto [screen_x, screen_y2] = d2d::rules::screen_offset(cue.x - out.player.x, cue.y - out.player.y);
                if (!d2d::rules::sound_mix_pixels(std::clamp(row.volume, 0, 255), row.falloff, screen_x, screen_y2).audible) continue;
                auto heard = cue;
                heard.when_ms = cue.when_ms > world_ms ? cue.when_ms - world_ms : 0;
                out.sounds.push_back(heard);
            }
            out.events = std::move((*found)->events);
            (*found)->events.clear();
            lan_player.quest_notices.record(out, out.level ? d2d::rules::level_ids::act_of(out.level->id) : 0);
            lan_player.panel_history.record(out, (*found)->storage_open,
                (*found)->orifice.first == out.level ? (*found)->orifice.second : -1);
            const auto bytes = encode_view(*scene, out, lan_player.view_enc);
            if (!lan_host->send_view(lan_player.client, bytes)) lan_player.view_enc.reset();   // gone: lan_poll drops it
        }
        lan_cue_from = world.cues.due.size();
    }

// Each level's list to the host's keys: what's there and the same stays (its
// anims are loaded), the rest is made as the host made it: an NPC from its
// MonStats recipe, an object from objects.txt at the host's spot. A shrine's
// kind or a chest's lock aren't the host's rolls (the host resolves them).
auto ClientSession::lan_take_npcs() -> void {
        const GameData& game_data = *world.game_data;
        const auto same = [](const Npc& npc, const View::NpcKey& key) {
            const bool who = npc.root == "objects" ? key.object_id == npc.object_id && key.hc_idx < 0 : key.object_id == 0 && key.hc_idx == npc.hc_idx;
            return who && std::abs(npc.x - key.x) < 0.5f && std::abs(npc.y - key.y) < 0.5f;
        };
        for (std::size_t at = 0; at < view.npc_keys.size();) {
            const int level_id = view.npc_keys[at].level;
            std::size_t end = at;
            while (end < view.npc_keys.size() && view.npc_keys[end].level == level_id) ++end;
            const auto keys = std::span(view.npc_keys).subspan(at, end - at);
            at = end;
            const Level* found = game_data.level(level_id);
            if (!found) continue;
            auto& into = const_cast<Level&>(*found);          // GameData owns its levels mutable (gamedata.cpp)
            std::size_t kept = 0;
            while (kept < keys.size() && kept < into.npcs.size() && same(into.npcs[kept], keys[kept])) ++kept;
            if (kept == keys.size() && into.npcs.size() == keys.size()) continue;
            into.npcs.resize(kept);
            for (const auto& key : keys.subspan(kept)) {
                const std::size_t before = into.npcs.size();
                if (key.object_id > 0 && game_data.builder) {
                    d2d::rules::Rng rgn{ std::uint32_t(key.object_id) ^ std::uint32_t(key.x * 5) << 16 ^ std::uint32_t(key.y * 5) };   // the rolls are the host's; this keeps ours the same each time
                    add_object(game_data, game_data.builder->objects, game_data.builder->obj_row, into, key.object_id, int(key.x * 5), int(key.y * 5), rgn);
                } else if (key.hc_idx >= 0 && std::size_t(key.hc_idx) < game_data.mon_bin.size() && game_data.mon_bin[std::size_t(key.hc_idx)] < game_data.mon_npc.size()) {
                    auto npc = game_data.mon_npc[game_data.mon_bin[std::size_t(key.hc_idx)]];
                    if (!npc.code.empty()) into.npcs.push_back(std::move(npc));
                }
                if (into.npcs.size() == before) {            // nothing to make of it (the host had the same tables, so hardly ever): the index stays
                    Npc blank;
                    blank.root = key.object_id > 0 ? "objects" : "monsters";
                    blank.object_id = key.object_id; blank.hc_idx = key.hc_idx;
                    into.npcs.push_back(std::move(blank));
                }
                auto& made = into.npcs.back();
                made.x = key.x; made.y = key.y; made.palace = key.palace; made.quest = key.quest;
            }
            d2d::log::info("lan: level {}'s NPC list laid out as the host's: {} kept, {} made", level_id, kept, keys.size() - kept);
        }
    }

// One joiner frame: the host's cinematic (S->C 0x61), its Views and its save.
auto ClientSession::lan_client_frame(const Mouse& mouse, Audio& audio, std::uint32_t frame_ms) -> void {
        if (!lan_client) return;
        auto events = lan_client->poll();
        // S->C 0x61: the screen's player's cinematic, as a game.exe host's (walk.cpp); the ending leaves the game.
        for (const auto& event : events)
            if (event.type == d2d::net::lan::Client::Event::Type::Movie) hero.movie = event.movie;
        drain_lan_events(events, lan_lost,
            [&](std::vector<std::uint8_t>& bytes) {
                // A View that doesn't apply (TCP keeps them in order, so a bug) leaves us behind the
                // host's encoder: ask once for a whole one, drop the rest until one applies.
                // D2D_LAN_BAD_VIEW=n (tests): the nth View arrives cut in half, as a bug would send it.
                static const int bad_view = std::getenv("D2D_LAN_BAD_VIEW") ? std::atoi(std::getenv("D2D_LAN_BAD_VIEW")) : 0;
                if (++lan_views == bad_view) { bytes.resize(bytes.size() / 2); d2d::log::info("lan: View {} cut (D2D_LAN_BAD_VIEW)", lan_views); }
                const auto queued = cues.due.size();
                std::vector<Event> recovered_panels;
                const auto clock_before = lan_host_clock;
                const auto result = lan_recovery.receive(bytes, view, quest_log.shown,
                    [&](std::span<const std::uint8_t> payload) { return take_view(payload, nullptr); },
                    [&] {
                        d2d::log::info("lan: asking the host for a whole View");
                        return lan_client->send_resync();
                    },
                    [&] { return view_act(); },
                    [&](int quest) { quest_log_notify(quest_log, quest); },
                    [&](const Event& recovered) { recovered_panels.push_back(recovered); });
                if (result != LanViewResult::applied) return result;
                if (lan_times_stale(clock_before, lan_host_clock, bytes)) {
                    d2d::log::info("lan: the host's clock moved on ours: asking for a whole View");
                    static_cast<void>(lan_client->send_resync());   // a host gone: the next poll says so
                }
                for (auto cue = cues.due.begin() + std::ptrdiff_t(queued); cue != cues.due.end(); ++cue) cue->when_ms += frame_ms;   // the host's delays, on our clock
                const std::uint32_t to_ours = lan_host_clock.follow(view.clock_ms, frame_ms);   // the missiles' times too: their animation, motion and end
                for (auto& shot : view.missiles) {
                    shot.born = lan_host_clock.born(shot.host_born, view.clock_ms, frame_ms);
                    if (shot.dies != 0) shot.dies += to_ours;
                }
                if (std::getenv("D2D_LAN_SOUNDS") && cues.due.size() > queued) d2d::log::info("lan: {} sounds from the host", cues.due.size() - queued);
                for (const auto& said : view.events) {
                    if (const auto* traded = std::get_if<ev::TradeResult>(&said)) trade_result(*traded, mouse.x, mouse.y);
                    handle(said, audio, frame_ms);
                }
                for (const auto& recovered : recovered_panels) handle(recovered, audio, frame_ms);
                return result;
            },
            [&](std::span<const std::uint8_t> bytes) { lan_write_save(std::as_bytes(bytes)); });
        if (lan_owed.due(steady_ms()) || (lan_owed.owed && !lan_lost.empty())) lan_write_save(std::vector(lan_unwritten));
        if (!lan_lost.empty()) d2d::log::warn("lan: out of the host's game: {}", lan_lost);
    }

}  // namespace d2d::client
