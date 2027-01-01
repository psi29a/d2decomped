// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): sounds, steps, stamina and the 25 Hz tick. The rest is in this
// directory.
#include "world.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "inventory.hpp"
#include "level.hpp"
#include "log.hpp"
#include "loot.hpp"
#include "npc.hpp"
#include "npc_talk.hpp"
#include "protocol.hpp"
#include "spawning.hpp"

#include <ambient_dip.hpp>
#include <combat.hpp>
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <ground_expiry.hpp>
#include <hud_globe.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <light.hpp>
#include <melee_reach.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <npc_talkers.hpp>
#include <object_ids.hpp>
#include <player_relations.hpp>
#include <points.hpp>
#include <quest_clock.hpp>
#include <quests.hpp>
#include <quests_act3.hpp>
#include <quests_act5.hpp>
#include <replenish.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <town_npcs.hpp>
#include <unit_size.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <format>
#include <functional>
#include <iterator>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::game {

// The client's OP counter runs from Start1 at its OP rate (FUN_00624390:
// object_frame_delta, as the client draws it) to FrameCnt1 - 1 (FUN_004bcbb0).
// The operate functions that queue event 1 themselves (FUN_005417d0, on the
// branch that sets mode 1; objects.md has each call's address): at FrameCnt1
// + 1, at FrameCnt1, or (the seals, 0x5b5672) at 2 x FrameCnt1. One that
// reaches FUN_005417d0 through a helper (14's 0x586800) is listed by hand.
int object_op_ticks(const Npc& npc) {
    if (!npc.op_frames) return 0;
    int client = -1;
    if (npc.frames[1] != 1) {
        const int need = (int(npc.frames[1]) - 1 - int(npc.loop_from[1])) * 256;
        const int rate = object_frame_delta_peek(npc, 1);
        if (need <= 0) client = 0;
        else if (rate) client = (need + rate - 1) / rate;
    }
    if (!npc.mode2) return client;
    using namespace d2d::rules::operate_fn;
    int server = 0;
    switch (npc.operate_fn) {
    case kCasket: case kShrine: case kUrn: case kChest: case kBarrel: case kExplodingBarrel: case kCorpse: case kPortal: case kSecretDoor:
    case kWaypoint: case kSlimeDoor: case kTrapObject: case kWirtBody: case kSanctuaryPortal: case kStairs: case kBurningSoul: case kGate: case kEvilUrn: case kJungleStash:
        server = npc.op_frames + 1;
        break;
    case kMoldyTome: case kGibbet: case kGidbinnAltar: case kJournal: case kSewerLever: case kHellforge: case kCompellingOrb: case kAncientsDoor:
        server = npc.op_frames;
        break;
    case kSeal:
        server = npc.op_frames * 2;
        break;
    default:
        return client;
    }
    return client < 0 ? server : std::min(server, client);
}

// Who killed a player, as the slain message names it (FUN_0049eb10's by +7): "" for none.
auto World::killer_name(const Fight::Hero::Striker& killer) const -> std::string {
    if (killer.kind == 0) {                                  // a player: their name (FUN_0054d8a0, 0x54d91f)
        const auto found = std::ranges::find(players, killer.id, [](const auto& player) { return player->id; });
        return found != players.end() ? (*found)->character.name : std::string{};
    }
    if (killer.kind == 1) {
        // FUN_0054d8a0 puts a monster killer owned by a player on that player (FUN_0058f0d0, 0x54d8a0..0x54d8d6).
        if (const auto* owner = fight.pet_owner(killer.id)) return owner->character.name;
        const auto found = std::ranges::find(fight.monsters, killer.id, &Monster::id);
        if (found == fight.monsters.end()) return {};
        if (found->super >= 0 && std::size_t(found->super) < game_data->superuniques.size()) return game_data->superuniques[std::size_t(found->super)].name;
        if (found->type < 0 || std::size_t(found->type) >= game_data->monsters.types.size()) return {};
        const auto& key = game_data->monsters.types[std::size_t(found->type)].name_key;
        const auto text = lookup_string(*game_data, key);
        return text ? u16_to_utf8(*text) : key;
    }
    if (killer.kind == 2 && game_data->builder) {
        if (killer.id == d2d::rules::object_ids::kExplodingBarrel) return string_id(*game_data, 0xc98);
        const auto& builder = *game_data->builder;
        if (const auto row = builder.obj_row.find(std::to_string(killer.id)); row != builder.obj_row.end()) {
            const std::string key(builder.objects.get(row->second, "Name"));
            const auto text = lookup_string(*game_data, key);
            return text ? u16_to_utf8(*text) : key;
        }
    }
    return {};
}

// A town NPC's greeting row (FUN_004e0590, `kind` as rules::greeting_row), never the
// one it said last (twenty draws), 0 none.
auto World::greet_sound(const Npc& npc, int kind) -> int {
        const auto* greeting = d2d::rules::sound_ids::greeting_of(npc.hc_idx);
        if (!greeting) return 0;
        auto& last = greeted_with[npc.hc_idx];
        int row = 0;
        const auto roll = [&](int bound) { return int(fight.sound_rng(bound)); };
        int first = 0;
        for (int tries = 0; tries < 20; ++tries) {
            row = first = d2d::rules::sound_ids::greeting_row(*greeting, kind, day.phase, roll);
            if (row > 0 && std::size_t(row) < game_data->sounds.size())
                row = d2d::rules::sound_ids::group_member(row, game_data->sounds[std::size_t(row)].group, group_last[row], roll);
            if (row != last) break;
        }
        last = row;
        if (first > 0) d2d::rules::sound_ids::group_played(group_last[first], row);
        return row;
    }

// A walking or running player's footsteps (FUN_004caf60): two a cycle of the
// walk's animation, from its start, on the floor tile under them (its DT1
// material, else the level's SoundEnviron Material 1), each at least two
// thirds of a step after the last. The animation's rate is the walk's
// (rules::moving_anim_rate), as the client's footsteps read it (unit +0x4c).
// A fissure's eruption (event 8, FUN_00581250, class 399): in NU or ON the
// object seed steps, the next one is queued that % 250 + 25 frames on, and it
// goes OP till event 1 at FrameCnt1 + 1 frames takes it ON (FUN_00581490);
// one that comes while it's still OP queues nothing more (bugs.md #52).
// Event 1 first when both fall on a frame. Only on the player's level.
// A fissure is made as its room comes up (a preset unit, FUN_005559a0), and
// its init queues the first eruption then: its clock starts on the first
// frame its room is up (a level no rooms are kept for: at once).
// The eruptions due in one frame go in the order they were filed: FUN_005414d0
// walks the frame's bucket from its head, and FUN_005416b0 puts a timer at
// the tail (game-frontier.md "The event lists"), so each draw of the object
// seed falls to the fissure filed first, not the first in the level's list.
// They come after the frame's commands and the players' and monsters' turns:
// the server loop dispatches every queued packet (FUN_0052cfe0 -> FUN_0053f3d0
// -> FUN_0054d750) before the frame (FUN_0052fc20 -> FUN_0052d870), whose
// FUN_005414d0 runs the objects' class (3) after the players' (0) and the
// monsters' (1), so an operate's draw of the object seed (a walk's arrival, a
// click) goes first. A level over the edge with rooms in play runs its own.
auto World::fissure_frame(const Level& fissure_level, std::vector<UnitState>& states, bool kept, std::uint32_t now_ms) -> void {
        const auto in_play = fight.spawning.levels.find(&fissure_level);
        const auto room_up = [&](const Npc& fissure_npc) {
            if (in_play == fight.spawning.levels.end()) return kept;
            const auto& up_rooms = in_play->second.rooms_up;
            const int room = room_of(fissure_level, fissure_npc.x, fissure_npc.y);
            return room < 0 || (std::size_t(room) < up_rooms.size() && up_rooms[std::size_t(room)]);
        };
        std::vector<std::pair<std::uint64_t, std::size_t>> due;   // (filed, its index) of each eruption due now
        for (std::size_t index = 0; index < fissure_level.npcs.size() && index < states.size(); ++index) {
            const auto& npc = fissure_level.npcs[index];
            if (npc.erupts < 0) continue;
            if (!fissures.contains(std::pair{ &fissure_level, int(index) }) && !room_up(npc)) continue;
            auto [entry, fresh] = fissures.try_emplace({ &fissure_level, int(index) });
            auto& fissure = entry->second;
            auto& state = states[index];
            if (fresh) {
                fissure.next_ms = now_ms + std::uint32_t(npc.erupts) * kTickMs;
                fissure.filed = ++timers_filed;
            }
            if (fissure.on_ms && now_ms >= fissure.on_ms) {   // event 1 before the eruption it was filed before
                state.mode = "ON";
                state.mode_ms = std::exchange(fissure.on_ms, 0);
            }
            if (!fissure.stopped && now_ms >= fissure.next_ms) due.emplace_back(fissure.filed, index);
        }
        std::ranges::sort(due);
        for (const auto& [filed, index] : due) {
            const auto& npc = fissure_level.npcs[index];
            auto& fissure = fissures[{ &fissure_level, int(index) }];
            auto& state = states[index];
            if (state.mode == "OP") { fissure.stopped = true; continue; }
            const std::uint32_t at_ms = fissure.next_ms;
            fissure.next_ms = at_ms + std::uint32_t(fight.spawning.objects.next() % 250 + 25) * kTickMs;
            fissure.filed = ++timers_filed;
            fissure.on_ms = at_ms + std::uint32_t(npc.op_frames + 1) * kTickMs;
            state.mode = "OP";
            state.mode_ms = at_ms;
        }
    }

auto World::footstep_frame(std::uint32_t tick_ms) -> void {
        using namespace d2d::rules::sound_ids;
        const int cls = actor->character.character_class;
        const bool walking = actor->player.walking && actor->pmode < 0;
        if (walking && !actor->stepping) actor->walk_from_ms = tick_ms;   // a walk starting: its cycle from here
        actor->stepping = walking;
        if (!walking || fight.dead() || cls < 0 || cls >= 7 || actor->ghost) return;
        const bool run_on = actor->running && actor->character.stats.values[d2d::d2s::kStamina] > 0;   // RN as drawn, in town too
        const bool run = run_on && !in_town(level);
        const auto& anim = fight.player_anim(run_on ? kModeRN : in_town(level) ? kModeTW : kModeWL);
        const auto look = fight.player_disguise(run_on ? kModeRN : kModeWL);
        const int rate = std::max(d2d::rules::moving_anim_rate_base(game_data->move_anim_base(look, run_on), walk_percent(*actor, tick_ms)), 1);
        const int length = int(anim.frames ? anim.frames : anim.cof_frames) * 256, count = 2;
        const int pos = int((tick_ms - actor->walk_from_ms) / 40) * rate % std::max(length, 1);
        if (!footfall(pos, rate, length, count, 0)) return;
        if (tick_ms - actor->step_sound_ms < std::uint32_t(2 * length / (count * rate) / 3) * 40) return;
        actor->step_sound_ms = tick_ms;
        cues.cue_on(unit_key(kSoundOnPlayer, actor->id), footstep(kPlayerVoice[std::size_t(cls)].step, fight.floor_material_at(actor->player.x, actor->player.y), run), tick_ms, actor->player.x, actor->player.y);
    }

// FUN_00623f50's walk %: velocitypercent (100; running, run x 100 / walk;
// chill's -50; the auras' and skills' as they are) plus faster run/walk's
// effective % (FUN_00621740: 150 x v / (150 + v) for any v but 0, a
// negative one too), at least 25. It scales both the walk's velocity and
// its animation.
auto World::walk_percent(const GameData& data, int save_class, bool run, int frw, bool chilled, int velocity_pct) -> int {
        if (data.walk_velocity.empty() || data.run_velocity.size() < data.walk_velocity.size()) return 100;
        const auto row = std::size_t(std::clamp(save_class, 0, int(data.walk_velocity.size()) - 1));
        const int walk = std::max(data.walk_velocity[row], 1);
        const int base = run ? data.run_velocity[row] * 100 / walk : 100;
        const int chill = chilled ? -50 : 0;   // Fight::chill_rate, for any player
        const int effective = frw != 0 && frw != -150 ? 150 * frw / (150 + frw) : 0;
        return std::max(base + effective + velocity_pct + chill, 25);
    }

auto World::walk_percent(const Player& player, std::uint32_t now_ms) const -> int {
        const bool run = player.running && player.character.stats.values[d2d::d2s::kStamina] > 0;
        const int slowed = now_ms < player.slow_until ? player.slow_speed : 0;   // state 0x18's -velocitypercent (Hero::slow_speed)
        return walk_percent(*game_data, player.character.character_class, run, player.player_combat.frw, now_ms < player.chilled, player.player_combat.velocity_pct - slowed);
    }

// A frame's stamina (FUN_00580c20 / FUN_00580810 event 3): a run outside
// town drains it (FUN_0057f240), at 0 the run is a walk (FUN_0057f090: no
// run at stamina 0); then it regens by mode (FUN_00580500).
// The run turns a walk on the frame stamina hits 0 (0x580c5f: FUN_0057f090
// with mode 2, town walk 6), before that frame's regen: a walk at 0 regens
// nothing, even with staminarecoverybonus 1000 (a run's would).
// The end percents FUN_00548760 works out (FUN_005485b0 / FUN_00548640)
// from the healthpot / manapot states (Fight::Regen: 8.8 a ms), then the
// update's own rule; what 0x18 last carried stays in `life_sent`.
// 0x463260: the client's own player at 0.
auto World::life_update_frame(std::uint32_t tick_ms) -> void {
        namespace d2s = d2d::d2s;
        const auto& values = actor->character.stats.values;
        const auto potion = [&](bool life) {
            return std::ranges::find_if(actor->regen, [&](const Fight::Regen& entry) { return !entry.poison && tick_ms < entry.until && (life ? entry.life > 0 : entry.mana > 0); });
        };
        int life_percent = 0, mana_percent = 0;
        const auto stat = [&](int index) { return std::int32_t(values[std::size_t(index)]); };   // game.exe's 32-bit stats
        if (const auto healthpot = potion(true); healthpot != actor->regen.end())
            life_percent = d2d::rules::life_end_percent(stat(d2s::kLife), stat(d2s::kMaxLife), std::int32_t(std::lround(healthpot->life * 40.0)),
                                                        std::int32_t((healthpot->until - tick_ms) / 40));
        if (const auto manapot = potion(false); manapot != actor->regen.end()) {
            const auto& gains = game_data->class_gains[std::size_t(std::max(actor->character.character_class, 0))];
            const int flat = int(actor->psum[d2s::kManaRecovery]) + int(std::lround(manapot->mana * 40.0));
            const auto per_frame = d2d::rules::mana_end_rate(stat(d2s::kMaxMana), gains.mana_regen, actor->player_combat.mana_regen, flat);
            mana_percent = d2d::rules::mana_end_percent(stat(d2s::kMana), stat(d2s::kMaxMana), per_frame, std::int32_t((manapot->until - tick_ms) / 40));
        }
        d2d::rules::life_update_frame(actor->life_sent, int(values[d2s::kLife] >> 8), int(values[d2s::kMaxLife] >> 8), life_percent, mana_percent);
    }

// The floors' items' time (items-lifecycle.md "Ground items' time"). An item
// takes its deadline as it lands (FUN_00558aa0 / FUN_00554a30 ->
// FUN_00558a10): here, on the first pass after. When the room holding it is released (FUN_0052d240 ->
// FUN_005433f0 -> FUN_00542e10, its body FUN_00542e30: sweep_idle_rooms) it is kept as a record
// with a fresh one (FUN_00541b10); when the room comes up again
// (FUN_0052d160 -> FUN_00542b40 -> FUN_00541ac0 / FUN_00541990, once per room1: room1 +0x34
// bit 2, FUN_0061a4d0 asks and FUN_0061a510 sets it) it is gone if
// that ran out, else lies on with at least 15000 frames. Every 1500th frame
// (FUN_0052d310) the sweep takes the items in rooms that are up whose time
// has come (FUN_00558b90) and the kept ones past theirs (FUN_00542ac0). A
// game joined on a game.exe host is that host's to sweep.
// `rooms_came_up`: the pass right after rooms come up (ground_rooms_up):
// new items take their deadline and kept ones in rooms now up wake or go,
// before anyone can pick them up; no item sleeps and nothing is swept.
// A woken item is a new unit (FUN_00541990 -> d2d_item_from_record): the
// game's next item id (FUN_00558cb0). A room's come back oldest first: its
// unit list is pushed at the head (0x533784), its release walks it from
// there and pushes each record at the kept list's head (FUN_00541b10), and
// FUN_00541ac0 walks that from its head; d2d's floor is in drop order.
auto World::ground_expiry_frame(std::uint32_t frame, bool rooms_came_up) -> void {
        if (fight.remote_monsters) return;
        const bool sweep = !rooms_came_up && d2d::rules::ground_sweep_frame(frame);
        const auto sweep_floor = [&](const Level* floor_level, std::vector<Loot::GroundItem>& items) {
            if (!floor_level) return;
            const auto state = fight.spawning.levels.find(floor_level);
            // A level with no rooms brought up (none populated) has none to release: all up.
            const std::vector<bool>* live = state != fight.spawning.levels.end() && !state->second.live.empty() ? &state->second.live : nullptr;
            std::erase_if(items, [&](Loot::GroundItem& lying) {
                const auto deadline = [&] { return d2d::rules::ground_deadline(d2d::rules::ground_life(game_data->rules, lying.item, lying.gold), frame); };
                if (!lying.timed) { lying.expires = deadline(); lying.timed = true; }
                if (lying.room == -2) lying.room = room_of(*floor_level, lying.x, lying.y);
                const bool room_up = !live || (lying.room >= 0 && std::size_t(lying.room) < live->size() && (*live)[std::size_t(lying.room)]);
                if (lying.asleep && room_up) {
                    const auto woke = d2d::rules::ground_wake(lying.expires, frame);
                    if (!woke) return true;
                    lying.expires = *woke;
                    lying.asleep = false;
                    lying.id = lying.item.id = loot.next_id++;
                } else if (!lying.asleep && !room_up && !rooms_came_up) {
                    lying.expires = deadline();
                    lying.asleep = true;
                }
                if (!sweep) return false;
                return lying.asleep ? d2d::rules::asleep_due(lying.expires, frame) : d2d::rules::ground_due(lying.expires, frame);
            });
        };
        sweep_floor(loot.ground_level, loot.ground);
        for (auto& [kept_level, items] : loot.kept) sweep_floor(kept_level, items);
    }

// A client makes its player on S->C 0x59 (FUN_00466200) after the act's rooms
// and units (FUN_0053a2f0): at a game's start (a joiner's on its join) and in
// each new act, the old act freed (FUN_0044e100). Its unit seed is any client
// unit's (FUN_00465fd0): {1, 666}, then its room's seed stepped once.
auto World::make_client_player(Player& player) -> void {
        if (player.player.client_seeded) return;
        player.player.client_seed = client_unit_seed(*level, room_of(*level, player.player.x, player.player.y));
        player.player.client_seeded = true;
    }

// Every player's here (make_client_player).
auto World::make_client_players() -> void {
        for (const auto& player : players)
            if (here(*player)) make_client_player(*player);
    }

// game.exe brings rooms up inside a server frame (FUN_0052d870 -> FUN_0052d160),
// after its count: this tick's last frame, or the next one when the tick has
// stepped none.
auto World::ground_rooms_up() -> void {
        const std::uint32_t frame = day_frames.empty() ? quest_clock.frame + 1 : quest_clock.frame;
        ground_expiry_frame(frame, true);
        if (!fight.remote_monsters) fight.bring_back(frame);
    }

// The items' timers, kind 3 (FUN_00541320 -> FUN_00562da0 -> FUN_00562d30): one
// due this frame gives its item a point of durability or quantity. A point
// that mends a broken item (FUN_0055f900) puts its stats back on
// (FUN_0055d970 -> FUN_0063d1d0, then FUN_0055dbc0).
// The merc's items run too (game.exe's timer is on any item unit), never
// mended: an item's owner id (item data +0xc) is its inventory's owner only
// when that's a player (FUN_0063afd0), else -1.
auto World::replenish_frame(std::uint32_t tick_ms) -> void {
        const auto& tables = game_data->rules;
        bool mended = false;
        const auto due = [&](d2d::d2s::Item& item, bool owned) {
            return item.replenish_in > 0 && --item.replenish_in == 0 && d2d::rules::replenish_fire(tables, item, owned);
        };
        for (auto& item : actor->character.items)
            if (due(item, true)) { d2d::rules::wield_enters(tables, actor->character.items, item); mended = true; }
        bool held_mended = false;
        if (actor->held) held_mended = due(*actor->held, true);
        for (auto& item : actor->character.merc_items) (void)due(item, false);
        for (auto& page : actor->store.tabs) for (auto& item : page) (void)due(item, false);   // the vendor's window: its stock
        if (mended) settle_requirements(*game_data, actor->character);
        if (mended || held_mended) hand_skills(tick_ms);   // FUN_0055f900 -> FUN_0055c5c0, an owner's item
    }

// The same for what lies on the floors, every level's, never mended: an
// item leaving its inventory gets owner id -1 (FUN_0063aaf0 -> FUN_00629ed0).
// And the vendors' stock kept between trades, their gamble lists too (the
// NPC's inventory: owner id -1, as the merc's).
auto World::replenish_ground_frame() -> void {
        const auto due = [&](d2d::d2s::Item& item) {
            if (item.replenish_in > 0 && --item.replenish_in == 0) (void)d2d::rules::replenish_fire(game_data->rules, item, false);
        };
        for (auto& lying : loot.ground) due(lying.item);
        for (auto& [floor, items] : loot.kept) for (auto& lying : items) due(lying.item);
        for (auto& [vendor, stock] : stocks) for (auto& page : stock.tabs) for (auto& item : page) due(item);
        for (auto& [vendor, stock] : kept_gambles) for (auto& page : stock.tabs) for (auto& item : page) due(item);
    }

auto World::drop_new_gold() -> void {
        for (auto& [floor, state] : fight.spawning.levels) {
            if (fight.remote_monsters) state.gold.clear();
            for (const auto& [at_x, at_y, coins] : state.gold) {
                Loot::GroundItem pile;
                pile.item.code = "gld";
                pile.gold = coins;
                pile.label = std::to_string(coins) + " Gold";
                pile.x = (float(at_x) + 0.5f) / 5;
                pile.y = (float(at_y) + 0.5f) / 5;
                loot.number(pile);
                (floor == loot.ground_level ? loot.ground : loot.kept[floor]).push_back(std::move(pile));
            }
            state.gold.clear();
        }
    }

auto World::stamina_frame() -> void {
        using namespace d2d::d2s;
        if (fight.dead()) return;
        const bool town = in_town(level);
        auto& stamina = actor->character.stats.values[kStamina];
        const bool run = actor->player.walking && actor->pmode < 0 && actor->running && stamina > 0;
        if (run && !town) {
            int armor_speed = 0;
            for (const auto& item : actor->character.items)
                if (item.location == d2d::d2s::item_location::kEquipped && item.slot == d2d::d2s::body_location::kTorso)
                    if (const auto found = game_data->rules.item_base.find(item.code); found != game_data->rules.item_base.end()) armor_speed = found->second.speed;
            stamina = std::max<std::int64_t>(0, stamina - d2d::rules::stamina_drain(game_data->run_drain[std::size_t(std::max(actor->character.character_class, 0))],
                                                                                  armor_speed, int(actor->psum[kStaminaDrainPercent])));
        }
        const int mode = actor->pmode >= 0 ? -1 : actor->player.walking ? (run && stamina > 0 ? kModeRN : town ? kModeTW : kModeWL) : town ? kModeTN : kModeNU;
        stamina = d2d::rules::stamina_regen(stamina, actor->character.stats.values[kMaxStamina], mode, int(actor->psum[kStaminaRecoveryBonus]));
    }

// Runs one game frame with these orders; it also steps the day and the environment's
// intensity for the player's act and level (FUN_0061bb80).
// The client runs the look for its own player's level only (split levels: a lead elsewhere looks at nothing here).
auto World::look_viewer() const -> const UnitState* { return here(lead()) ? &lead().player : nullptr; }

// FUN_0056d130 pins the rooms (FUN_0061aed0(room, 0)) of both ends of any portal it opens, town or red,
// FUN_00581410 the preset red portals' and FUN_005888d0 a cage's; FUN_00535430 clears a town pair's as
// it closes, and the CairnStones missile (FUN_005a9930) its own end's (slot 2, the stones done this
// game; the stones' timer FUN_00592d50 leaves it). Slot 6 (Duriel's, object 100) is no FUN_0056d130's.
// The quests' pins that d2d's state tells (drlg.md "The pin"): the staff's two rooms while the way down's
// timer runs (FUN_0059dd80 pins the orifice's room and the one at x - 13, y + 3; FUN_0059d870 clears them,
// none for a staff placed in an earlier game); the gibbet's once open (FUN_00593480); frozen Anya's once
// thawed (FUN_0058abc0); the Chamber's under Baal's light till Tyrael comes (FUN_0058df20, FUN_005ad970); the
// Countess's chests' while their treasure spawners fly (FUN_005954f0, hit func 33 FUN_005abeb0).
auto World::pinned_rooms() const -> std::vector<RoomPosition> {
        std::vector<RoomPosition> pins;
        const auto pin = [&](const Portal& end) { if (end.level) pins.push_back({ end.level, end.x, end.y }); };
        for (std::size_t end = 0; end < portal.size(); ++end)
            if (portal_object(end) != 100 && !(end == 2 && cain.stones_done)) pin(portal[end]);
        for (const auto& cage : cage_portal) pin(cage);
        const auto pin_npc = [&](const Level* where, const Npc& npc) { pins.push_back({ where, npc.x, npc.y }); };
        if (const Level* tomb = tombs.timer_started && !tombs.lair_open && !tombs.later ? game_data->level(tombs.true_tomb) : nullptr)
            if (const auto orifice = std::ranges::find(tomb->npcs, d2d::rules::operate_fn::kOrifice, &Npc::operate_fn);
                orifice != tomb->npcs.end()) {
                pin_npc(tomb, *orifice);
                pins.push_back({ tomb, orifice->x - 13.f / 5, orifice->y + 3.f / 5 });
            }
        for (const auto& [object, when] : operated)
            if (const auto& [where, index] = object; where && where->npcs[std::size_t(index)].operate_fn == d2d::rules::operate_fn::kGibbet)
                pin_npc(where, where->npcs[std::size_t(index)]);
        if (fana.first && (prison.thawing || prison.thaw_step > 0)) pin_npc(fana.first, fana.first->npcs[std::size_t(fana.second)]);
        if (const Level* chamber = tyrael_at ? game_data->level(d2d::rules::level_ids::kWorldstoneChamber) : nullptr)
            pins.push_back({ chamber, baal_fell.first, baal_fell.second });
        for (const auto& spawner : treasure)
            if (spawner.level && spawner.left > 0 && std::size_t(spawner.npc) < spawner.level->npcs.size())
                pin_npc(spawner.level, spawner.level->npcs[std::size_t(spawner.npc)]);
        return pins;
    }

// One game frame (FUN_0052fc20): the movie flags off first, then the level's turns.
auto World::tick(std::span<const Order> orders, std::uint32_t now_ms, std::uint32_t last_ms) -> void {
        // The movie flag goes off on C->S 0x48 (FUN_0054c590 -> FUN_005350b0: player data +0x4c = 0)
        // as the client's movie ends. d2d's screen takes each player's movie and plays it between
        // two ticks (apps/d2d/main.cpp), so a tick that finds theirs not pending is that report.
        each_player_anywhere([](Player& player) { if (player.movie < 0) player.cutscene = false; });
        // The day moves a frame a tick (40 ms); a stall doesn't fast-forward it.
        if (now_ms - day_at > 1000) day_at = now_ms;
        day_frames.clear();
        for (; now_ms - day_at >= kTickMs; day_at += kTickMs) day_frames.push_back(day_at);
        auto sweep_rooms = [&] {
            std::vector<RoomPosition> room_positions;
            room_positions.reserve(players.size());
            for (const auto& player : players)
                room_positions.push_back({ level_of(*player), player->player.x, player->player.y });
            const auto pins = pinned_rooms();
            for (std::size_t at = 0; at < day_frames.size(); ++at) {
                const std::uint32_t frame = quest_clock.frame - std::uint32_t(day_frames.size() - 1 - at);
                const auto freed = sweep_idle_rooms(*game_data, fight.spawning, room_positions, pins);
                if (!fight.remote_monsters) fight.put_away(freed, frame, now_ms);
                step_client_ring(*game_data, fight.spawning, room_positions);   // each active act's client frame (FUN_0044c790 -> FUN_0061b920)
                ground_expiry_frame(frame);   // FUN_0052d310, last in the frame
            }
        };
        first_turn = true;
        if (!split_levels) {
            tick_level(orders, now_ms, last_ms);
            sweep_rooms();
            gidbinn_due = false;                             // a3q3's one look (FUN_005b9a30): this tick's turns only
            hand_out_announced();
            if (turn_done) turn_done();
            return;
        }
        // Stage 9: a turn for each level with players on it, the lead's last.
        for (auto& player : players) if (!player->on_level) player->on_level = level;
        std::vector<const Level*> turns;
        for (const auto& player : players)
            if (player->on_level != lead().on_level && std::ranges::find(turns, player->on_level) == turns.end()) turns.push_back(player->on_level);
        turns.push_back(lead().on_level);
        const Level* const lead_level = lead().on_level;
        auto everyone = std::move(players);
        std::vector<Fight::Hero*> all_heroes = fight.heroes;
        auto between = std::exchange(fight.kills, {});           // kills since the last tick (a debug kill): the lead's level's, for its turn
        std::vector<bool> ticked(everyone.size(), false);
        for (const Level* turn : turns) {
            std::vector<std::size_t> slots;
            for (std::size_t i = 0; i < everyone.size(); ++i) if (!ticked[i] && everyone[i]->on_level == turn) slots.push_back(i);
            if (slots.empty()) continue;                     // all left it this tick (a warp): ticked already
            players.clear();
            fight.heroes.clear();
            for (const auto slot : slots) { ticked[slot] = true; fight.heroes.push_back(everyone[slot].get()); players.push_back(std::move(everyone[slot])); }
            elsewhere.clear();
            for (const auto& other : everyone) if (other) elsewhere.push_back(other.get());
            fight.players_elsewhere = int(std::ranges::count_if(elsewhere, [](const Player* other) {   // game_players: the whole game's, not this level's
                return other->character.stats.values[d2d::d2s::kLife] > 0;
            }));
            swap_to(turn);
            if (turn == lead_level) fight.kills.insert(fight.kills.begin(), between.begin(), between.end());
            act_as(*players.front());
            tick_level(orders, now_ms, last_ms);
            if (turn_done) turn_done();
            for (std::size_t k = 0; k < slots.size(); ++k) everyone[slots[k]] = std::move(players[k]);
            first_turn = false;
        }
        elsewhere.clear();
        fight.players_elsewhere = 0;
        gidbinn_due = false;                                 // a3q3's one look (FUN_005b9a30): on the altar's level's turn, or none
        players = std::move(everyone);
        fight.heroes = std::move(all_heroes);
        act_as(lead());
        swap_to(lead().on_level);                                  // the host's screen: where its player is now
        sweep_rooms();
        hand_out_announced();                                // the joiners have them in their next View
    }

// A player's chat line skips a listener who squelched them (the
// listener's flag 4 toward the speaker) and one the speaker set "not
// heard" (the speaker's flag 2 toward the listener): C->S 0x15's callback
// FUN_0054a470 (FUN_0055b300 at 0x54a4bc and 0x54a4cb), before S->C 0x26.
// Its third skip (FUN_0054a420, asked of both: interacting with a player
// other than the one asked, FUN_00554100's type 0) never comes in d2d: a
// type-0 interaction is only FUN_00566e60's (two players in town, from
// FUN_00548b00 case 0), the start of a trade, and d2d has no trade between
// players (player-frontier.md, FUN_00566b30).
auto World::hand_out_announced() -> void {
        if (announced.empty()) return;
        for (auto& player : players)   // 0x54aa40
            for (const auto& message : announced) {
                if (message.speaker >= 0 && message.speaker != player->id) {
                    const Player* speaker = player_by_id(message.speaker);
                    if (player->relations.get(player->id, message.speaker, d2d::rules::kRelationSquelched) != 0) continue;
                    if (speaker && speaker->relations.get(message.speaker, player->id, d2d::rules::kRelationNotHeard) != 0) continue;
                }
                player->events.push_back(message);
            }
        announced.clear();
    }

// Runs one server frame for the current level: commands, NPCs, combat,
// quests, objects, travel, drops, sounds and the resulting player events.
auto World::tick_level(std::span<const Order> orders, std::uint32_t now_ms, std::uint32_t last_ms) -> void {
        const float elapsed = float(now_ms - last_ms) / 1000.f;
        now = now_ms;
        // The look follows what's worn (compcode::look, the save header's bytes).
        if (!game_data->item_pieces.empty() && !game_data->comp.empty())
            each_player([&](Player& player) {
                std::vector<std::string_view> active_states;
                for (const auto& state : player.self_states) if (const auto* skill = game_data->skills.get(state.skill)) active_states.push_back(skill->aurastate);
                for (const auto name : fight.gear_states(player, false)) active_states.push_back(name);
                player.character.appearance = game_data->look_of(player.character.items, active_states, d2d::compcode::LookTarget::sprite,
                                                                        int(player.character.header.cls), player.pmode);
            });
        // Levels: finished builds come in; the ones next to the player's
        // start building when it changes (GameData::level).
        game_data->poll_levels();
        if (!in_town(level)) each_player([](Player& player) { player.greeted.clear(); });   // FUN_004b3e10: out of town, all greet again
        fight.spawning.game_quests = game_bits;          // the town markers' inits read them as rooms come up
        fight.spawning.tombs_open = tombs.open;          // and a2q4's palace objects the Seven Tombs record
        fight.spawning.tombs_state = tombs.state;
        // a3q7: the Dark Wanderer dead (ai/act3.cpp) marks every player in act 3 (FUN_005bd260: word 0x20 bit 0, if missing).
        if (d2d::rules::level_act(level->id) == 2
            && std::ranges::any_of(fight.monsters, [](const Monster& monster) { return !monster.alive() && monster.type == d2d::rules::monster_ids::kDarkWanderer; }))
            each_player([&](Player&) { if (!d2d::rules::quest::bit(quests(), 0x20, 0)) d2d::rules::quest::set(quests(), 0x20, 0); });
        // FUN_005bd390, once a game: round where he went (0x741538's
        // (dx, dy), from index `quest seed & 1`: 7 or 8; index 7 repeats
        // index 2, bugs.md #20) object 131 at a free spot near each, mode 1,
        // gone 27 frames on (InitFn 59), two ticks after he goes (the record's
        // timer, FUN_005bd4a0), each at the spot FUN_00545340 finds round it
        // (size 3, mask 0x3f11, 100 rings: Level::free_area); none, not made.
        // The mask's unit bits meet whoever stands there: on the player's own
        // level its players, mercs, NPCs and monsters (loot.units_at).
        if (const auto wanderer = std::ranges::find_if(fight.monsters, [](const Monster& monster) { return !monster.alive() && monster.type == d2d::rules::monster_ids::kDarkWanderer; });
            !afterglow_made && wanderer != fight.monsters.end() && !game_data->afterglow.code.empty()) {
            if (afterglow_in == 0 && !afterglow_due) afterglow_in = d2d::rules::quest_timer_steps(2);
        }
        if (const auto wanderer = std::ranges::find_if(fight.monsters, [](const Monster& monster) { return !monster.alive() && monster.type == d2d::rules::monster_ids::kDarkWanderer; });
            !afterglow_made && afterglow_due && wanderer != fight.monsters.end()) {
            afterglow_made = true;
            cues.cue_on(unit_key(kSoundOnMonster, wanderer->id), "object_wanderer_fissure", now_ms, wanderer->unit.x, wanderer->unit.y);
            static constexpr std::array<std::pair<int, int>, 8> kAround{ { { -3, -3 }, { -3, 0 }, { -3, 3 }, { 0, -3 }, { 0, 3 }, { 3, -3 }, { 3, 0 }, { -3, 3 } } };
            const int from_x = int(std::floor(wanderer->unit.x * 5)), from_y = int(std::floor(wanderer->unit.y * 5));
            Crowd glow_crowd;
            if (fight.mon_level == level) {
                for (const auto& one : players) {
                    glow_crowd.units.push_back(&one->player);
                    if (one->merc) glow_crowd.units.push_back(&one->merc->unit);
                }
                for (std::size_t npc_at = 0; npc_at < npc_states.size() && npc_at < level->npcs.size(); ++npc_at)
                    if (level->npcs[npc_at].root != "objects" && !npc_states[npc_at].hidden) glow_crowd.units.push_back(&npc_states[npc_at]);
                for (const auto& monster : fight.monsters)
                    if (monster.targetable()) glow_crowd.units.push_back(&monster.unit);
            }
            loot.standing = &glow_crowd;
            const std::function<int(int, int)> glow_units = [&](int at_x, int at_y) { return loot.units_at(at_x, at_y); };
            for (auto at = std::size_t(fight.spawning.quests.next() & 1); at < kAround.size(); ++at)
                if (const auto spot = fight.mon_level->free_area(from_x + kAround[at].first, from_y + kAround[at].second, 3, 0x3f11, 100, glow_units))   // his level, though the player's left it
                    fires.push_back({ fight.mon_level, &game_data->afterglow, (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5, now_ms, now_ms + 27 * kTickMs });
            loot.standing = nullptr;
            d2d::log::info("the Dark Wanderer's afterglow: {}", std::ranges::count(fires, &game_data->afterglow, &Fire::npc));
        }
        std::erase_if(fires, [&](const Fire& fire) { return fire.gone && now_ms >= fire.gone; });
        if (level != wanted_near) { want_nearby(*game_data, *level); wanted_near = level; }
        each_player([&](Player&) { item_ids(); });
        // This tick's day frames (tick): the day and the quests' timers step
        // once a tick, in the first turn; every turn's players each frame. A
        // timer's level test asks each player's level (each_in_game, level_of);
        // Tyrael's think runs in his own level's turn.
        const std::uint32_t day_end = day_at;
        for (const std::uint32_t frame_at : day_frames) {
            day_at = frame_at;
            if (first_turn) {
                // 0x61bfc0: the client's.
                day.step(act(), level->id);
                replenish_ground_frame();
                const bool quest_step = quest_clock.frame_step();   // the quest timers: every 20th frame (FUN_0052d870)
                credit_party([&] { act1_tick(); act2_tick(); if (quest_step) { act1_quest_step(); act2_quest_step(); act3_quest_step(); act4_quest_step(); act5_quest_step(); } });
            }
            tyrael_frame();
            each_player([&](Player&) { stamina_frame(); replenish_frame(frame_at); life_update_frame(frame_at); footstep_frame(frame_at); find_voice(frame_at); });
        }
        day_at = day_end;
        each_player([&](Player& player) {
            if (player.boost.until && now_ms >= player.boost.until) {     // the state runs out
                if (shrine_code(player.boost.shrine) == 14) player.character.stats.values[d2d::d2s::kStamina] = player.character.stats.values[d2d::d2s::kMaxStamina];
                player.boost = {};
            }
            // Deaths and Find Item drop inside update_fighters (deaths.cpp, strike.cpp).
            // The walk's crowd is built later; this one is who stands as the drop lands.
            Crowd drop_crowd;
            for (const auto& one : players) {
                drop_crowd.units.push_back(&one->player);
                if (one->merc) drop_crowd.units.push_back(&one->merc->unit);
            }
            for (std::size_t i = 0; i < npc_states.size() && i < level->npcs.size(); ++i)
                if (level->npcs[i].root != "objects" && !npc_states[i].hidden) drop_crowd.units.push_back(&npc_states[i]);
            if (!in_town(level)) fight.crowd(drop_crowd);
            loot.standing = &drop_crowd;
            fight.update_fighters(now_ms);
            raise_golem(now_ms);
            loot.standing = nullptr;
        });
        spring_traps(now_ms);
        // Used shrines and chests: OP while it plays, then ON; a shrine back
        // to NU after its reset time (Shrines.txt Reset x 1200 + 1 frames;
        // 0 never).
        for (auto entry = operated.begin(); entry != operated.end();) {
            const auto& [key, when_ms] = *entry;
            const auto npc_index = std::size_t(key.second);
            const auto& npc = key.first->npcs[npc_index];
            const int reset = npc.operate_fn == d2d::rules::operate_fn::kShrine && std::size_t(npc.shrine) < game_data->shrines.size() ? game_data->shrines[std::size_t(npc.shrine)].reset : 0;
            const bool back = reset > 0 && now_ms - when_ms >= d2d::rules::shrine_reset_frames(reset) * kTickMs;
            const auto on_ticks = object_op_ticks(npc);
            const bool never_on = on_ticks < 0;
            const std::uint32_t on_ms = never_on ? 0 : when_ms + std::uint32_t(on_ticks) * kTickMs;
            const bool opening = never_on || now_ms < on_ms;
            const std::string_view mode = back ? std::string_view{} : opening ? "OP" : "ON";
            const bool solid = (npc.collision >> mode_index(mode.empty() ? npc.mode : mode) & 1) != 0;
            // Its footprint in the new mode (ON: FUN_00623830 when HasCollision2 is off; jugs q4 / q5, xj).
            // On another level too: the server ends the mode whoever's near (its room stays up), so
            // the footprint changes as OP turns ON (since the last tick) or as the shrine's back.
            if (key.first != level && (back || (!never_on && last_ms < on_ms && on_ms <= now_ms))) set_footprint(*key.first, npc, solid);
            if (key.first == level && npc_index < npc_states.size()) {
                if (npc_states[npc_index].mode != mode) set_footprint(*level, npc, solid);
                npc_states[npc_index].mode = mode;
                npc_states[npc_index].mode_ms = back ? now_ms : opening ? when_ms : on_ms;   // its animation runs from the mode's start
                // Its message overhead (ShrMsgN, 3683 + row: FUN_00661110 on
                // "%d", 4 chars x 8 + 125 frames).
                // 0x581620: an object's line over at its frame.
                npc_states[npc_index].says = std::uint16_t(npc.operate_fn == d2d::rules::operate_fn::kShrine && !back && now_ms - when_ms < 157u * kTickMs ? 3683 + npc.shrine : 0);
            }
            entry = back ? operated.erase(entry) : std::next(entry);
        }
        object_events_frame(now_ms);
        slime_doors_on(now_ms);
        // Doors in the mode they were left in, animated from the hover if there is one (a click's new Door drops it), else the click.
        for (const auto& [key, door] : doors)
            if (key.first == level && std::size_t(key.second) < npc_states.size())
                std::tie(npc_states[std::size_t(key.second)].mode, npc_states[std::size_t(key.second)].mode_ms) = std::pair{ kObjectModes[std::size_t(door.mode)], door.hovered.value_or(door.when) };
        // The Rogue camp's bonfire (and three sound emitters): the client sets
        // EnvEffect objects NU by day, OP otherwise, at birth and each time the
        // day's type changes (FUN_004bc5e0 via FUN_004bc720 / FUN_004646c0).
        const bool daylight = (day.eclipse ? d2d::rules::kEclipse : d2d::rules::kDay)[std::size_t(day.phase)].type == 0;
        grow_states(npc_states, *level);
        for (std::size_t index = 0; index < level->npcs.size() && index < npc_states.size(); ++index)
            if (level->npcs[index].env_effect) npc_states[index].mode = daylight ? "NU" : "OP";
        Crowd crowd;                           // who's in whose way this frame
        for (const auto& player : players) {
            crowd.units.push_back(&player->player);
            if (player->merc) crowd.units.push_back(&player->merc->unit);
        }
        for (std::size_t i = 0; i < npc_states.size() && i < level->npcs.size(); ++i)
            if (level->npcs[i].root != "objects" && !npc_states[i].hidden) crowd.units.push_back(&npc_states[i]);
        bool in_moor = !in_town(level);           // outside: this level's monsters are about
        // ...or a town's own: a pet's young made there (Fight::enter) think, walk and strike as anywhere.
        const auto monsters_about = [&] { return in_moor || (level == fight.mon_level && !fight.monsters.empty()); };
        const Level* tick_level = level;
        // A barricade door's death opens its blocker on the level it died on: the kills so far here, before a
        // command below (a respawn) or a warp or portal moves `level`; the fight's own after it (below).
        std::size_t barricade_kills = 0;
        const auto open_barricades = [&] {
            for (; !hosted_quests && barricade_kills < fight.kills.size(); ++barricade_kills) barricade_broken(fight.kills[barricade_kills], now_ms);
        };
        open_barricades();
        if (monsters_about()) fight.crowd(crowd);   // the monsters around the player
        loot.standing = &crowd;                // FUN_00555da0: this level's 0x1000 / 0x2000
        drop_wirt_gold(now_ms);
        // Dead: the death plays out, then Resurrect respawns in camp; a
        // swing or a flinch holds the player in place until it ends, and
        // an attack goes on while the button's held (the left skill sent
        // again).
        std::vector<std::pair<float, float>> before;    // where each player stood (the leash)
        for (const auto& player : players) before.emplace_back(player->player.x, player->player.y);
        each_player([&](Player& player) {
            // Local co-op: players walk through each other (one screen; a
            // partner in the way would wall them in). Monsters still meet every player.
            Crowd walk_crowd = crowd;
            std::erase_if(walk_crowd.units, [&](const UnitState* unit) {
                return unit != &player.player && std::ranges::any_of(players, [&](const auto& other) { return &other->player == unit; });
            });
            std::vector<Command> cmds;                  // this player's
            for (const auto& order : orders) if (order.player == player.id) cmds.push_back(order.command);
            // A skill command this tick means the button is still down, left or
            // right. A spell was ignored here, so a held cast stopped after one.
            // A mouse's walk is that button too; a pad's is its stick, which says nothing of the skill's button.
            const bool casts = std::ranges::any_of(cmds, [](const Command& command) { return std::holds_alternative<cmd::UseSkill>(command); });
            const bool walks = std::ranges::any_of(cmds, [](const Command& command) { return std::holds_alternative<cmd::Move>(command); });
            const bool button = casts || (walks && !actor->attack_pad);
            if (walks && !button && actor->pmode < 0) actor->attack_mon = actor->attack_player = -1;   // let go of on the way: the stick steers
            const bool resurrect = std::ranges::any_of(cmds, [](const Command& command) { return std::holds_alternative<cmd::Resurrect>(command); });
            // Back in camp after dying: alone, or in co-op once no one's left alive. A dead
            // hardcore character leaves the game instead (FUN_0054c0e0: flag 4 at 0054c12c,
            // then FUN_0052caf0 drops the client). LAN: a joiner's screen is its own, so no one waits.
            if (fight.player_modes(button, now_ms, elapsed) && resurrect) {
                const auto& header = actor->character.header;
                if (header.hardcore() && header.died()) actor->out = true;
                else if (!shared_screen() || !anyone_alive()) respawn(now_ms);
            }
            if (actor->pmode != actor->last_pmode) {                 // death's stages: the penalty as it starts, the corpse as it ends
                if (actor->pmode == kModeDT) {
                    death_penalty(now_ms);
                    actor->interact_npc = -1;
                    // FUN_00580ec0 -> FUN_005350f0: its interaction ends, the stash's and the waypoint's
                    // (FUN_005854d0) and the Cube's, whose tomes are rebuilt (FUN_00567330).
                    actor->storage_open = actor->waypoint_open = false;
                    if (std::exchange(actor->cube_open, false)) tome_rebuild();
                    actor->character.header.status |= 0x08;   // the save's died bit (FUN_00580ec0: FUN_00538650 with 8 at 00580f7c); 0x44b860
                    // The slain message (FUN_00580ec0 -> FUN_0054d8a0) goes out only with a killer, named as
                    // the client's FUN_0049eb10 shows it: a monster's MonStats NameStr or its SuperUnique's
                    // name, an object's Objects.txt Name ("an Exploding Barrel", 0xc98, for object 0xb).
                    // The killer is the striker of the record that took the life under one point (Fight::hurt_side
                    // walks the frame's blows in landing order). FUN_0054d8a0 swaps a monster killer for its owner (FUN_0058f0d0)
                    // only when that owner is a player: another player's pet (killer_name); a monster's owner
                    // (party_owner) is a monster, so that killer stands as it is.
                    if (const auto killer = killer_name(actor->killer); split_levels && !killer.empty()) {
                        announce({ ev::Message::slain, actor->character.name, killer });
                        d2d::log::info("{} was slain by {}", actor->character.name, killer);
                    }
                }
                if (actor->pmode == kModeDD) { if (shared_screen()) become_ghost(player); else make_corpse(now_ms); fight.pets_die(now_ms); release_orifice(player); }   // co-op (one screen): a ghost, the gear kept; a screen of one's own: a corpse, as game.exe
                actor->last_pmode = actor->pmode;
            }
            const auto dead_too = [](const Command& command) {   // 0x40's FUN_0054c0c0 -> FUN_00546040 tests no mode
                return std::holds_alternative<cmd::Say>(command) || std::holds_alternative<cmd::Phrase>(command) || std::holds_alternative<cmd::UpdateQuests>(command);
            };
            if (fight.dead() && !actor->ghost) {
                for (const auto& command : cmds) if (dead_too(command)) apply(command, now_ms);
            } else {
            for (const auto& command : cmds) {
                if (std::holds_alternative<cmd::Resurrect>(command)) continue;
                if (actor->ghost && !dead_too(command) && !std::holds_alternative<cmd::Move>(command) && !std::holds_alternative<cmd::Run>(command)) continue;   // a ghost only walks
                const auto worn = [&] {
                    std::vector<std::pair<std::uint32_t, int>> worn_now;
                    for (const auto& item : actor->character.items)
                        if (item.location == d2d::d2s::item_location::kEquipped) worn_now.emplace_back(item.id, item.slot + (item.wielded ? 0x100 : 0));
                    return worn_now;
                };
                const auto worn_before = worn();
                const auto header_before = actor->character.header.weapon_set;
                apply(command, now_ms);
                // ItemMode.cpp's server moves end with FUN_0055dbc0: a hand's or body
                // slot's item off (FUN_00560cd0) or on (FUN_005606b0 ..), into the
                // inventory (FUN_00560200), the weapon switch (FUN_005616a0), a mend
                // (FUN_0055f900); d2d's EquipFromBag is a body slot's item on.
                if (std::holds_alternative<cmd::ToBody>(command) || std::holds_alternative<cmd::EquipFromBag>(command) || std::holds_alternative<cmd::ToCursor>(command)
                    || std::holds_alternative<cmd::ToGrid>(command) || std::holds_alternative<cmd::SwapWeapons>(command) || std::holds_alternative<cmd::Buy>(command) || std::holds_alternative<cmd::Sell>(command)
                    || std::holds_alternative<cmd::Repair>(command))
                    settle_requirements(*game_data, actor->character);
                // A body slot's item off or on and the weapon switch then run the hand-skill
                // pass (FUN_00560cd0, FUN_005606b0, FUN_00560f00, FUN_00561220, FUN_00563d20,
                // FUN_005616a0 -> FUN_0055c5c0); a mend's is in deal / replenish_frame.
                if (worn() != worn_before || actor->character.header.weapon_set != header_before) {
                    hand_skills(now_ms);
                    fight.gear_worn(now_ms);
                    // A later cast in this batch picks its missile by the weapon class (Fight::skill_missile): refresh it as update_fighters does.
                    const auto* wielded = d2d::rules::wielded_weapon(game_data->rules, actor->character.items);
                    const auto base = wielded ? game_data->rules.item_base.find(wielded->code) : game_data->rules.item_base.end();
                    actor->player_combat.bow = wielded && base != game_data->rules.item_base.end() && base->second.wclass == "bow";   // FUN_00623c60 1
                }
                else if (std::holds_alternative<cmd::MercItem>(command)) fight.gear_worn(now_ms);   // the merc's: FUN_0054d130, its own lists off or on
            }
            // Busy as the commands left it: one can cut a sequence (Fight::cut_sequence), then pick up or talk this tick.
            const bool busy = actor->pmode >= 0 && !actor->ghost;
            // In reach as the server's interact has it (FUN_005b0f50): an
            // object by rules::object_reach (a player's size 2) with no wall
            // between (FUN_00622b50, 0x804), an NPC under 7 (unit_distance).
            // The client walks on to an NPC till FUN_00480c80 (LAB_00480d06)
            // has it in melee reach (FUN_00622c40, + 1 while it walks:
            // FUN_00622dc0), so that ends the walk first.
            if (actor->interact_npc >= 0) {
                const auto& npc = level->npcs[std::size_t(actor->interact_npc)];
                const auto& state = npc_states[std::size_t(actor->interact_npc)];
                const float npc_x = npc.path.empty() ? npc.x : state.x, npc_y = npc.path.empty() ? npc.y : state.y;
                const auto subtile = [](float cell) { return int(std::floor(cell * 5)); };
                const int from_x = subtile(actor->player.x), from_y = subtile(actor->player.y), to_x = subtile(npc_x), to_y = subtile(npc_y);
                const auto talk_reach = [&] {
                    namespace rules = d2d::rules;
                    const int apart = rules::unit_distance(from_x - to_x, from_y - to_y, 2, npc.size_x);
                    const auto wall = [this](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x804); };
                    const int extra = rules::unit_moving(rules::UnitType::kMonster, state.walking ? 2 : 1, -1) ? 1 : 0;   // walking (WL) or standing
                    return apart < 7 && rules::melee_reach(apart, fight.weapon_range(), false, extra, [&] {   // no NPC is a tentacle
                        return rules::sight_blocked(from_x, from_y, 2, to_x, to_y, npc.size_x, wall);
                    });
                };
                const bool in_reach = npc.root == "objects"
                    ? d2d::rules::object_reach(from_x - to_x, from_y - to_y, 2, npc.size_x, npc.size_y) && !wall_to(npc, from_x, from_y, 2)
                    : talk_reach();
                if (in_reach && !state.hidden && !busy) {
                    if (operable(npc.operate_fn) || npc.operate_fn == d2d::rules::operate_fn::kMoldyTome || npc.operate_fn == d2d::rules::ToolsQuest::kStand || quest_object(npc.operate_fn)) {
                        credit_party([&] { operate(actor->interact_npc, now_ms); });
                    } else if (npc.operate_fn == d2d::rules::operate_fn::kStash) {
                        // 0x564cd0: OperateFn 32's.
                        tome_rebuild();   // the stash's operate (FUN_005bf0c0, object 0x10b): interaction 4, then FUN_0055fa40
                        actor->storage_open = true;   // FUN_00564cd0: FUN_00554120(player, 2, id), kept till its close button
                        actor->events.push_back(ev::OpenUI{ ev::OpenUI::stash, actor->interact_npc });
                    } else if (npc.operate_fn == d2d::rules::operate_fn::kWaypoint) {
                        // FUN_00584e30: touching activates this level's waypoint
                        // (the town's, index 0, always is); an unlit one lights
                        // up (mode 1 → 2) and the panel waits for the next touch.
                        // lit_waypoints: one the player had looks lit, so it opens at once too.
                        const int index = waypoint_index(*game_data, level->id);
                        const bool shown_lit = lit_waypoints && has_waypoint(index);
                        set_waypoint(0);
                        set_waypoint(index);
                        const bool unlit = npc.mode == "NU" && !operated.contains({ level, actor->interact_npc });
                        if (unlit) operated[{ level, actor->interact_npc }] = now_ms;
                        if ((!unlit || shown_lit) && !player_busy(*actor)) {   // 0x584e30: busy, no panel
                            actor->waypoint_open = true;   // FUN_00554120(player, 2, id), till C->S 0x49
                            actor->events.push_back(ev::OpenUI{ ev::OpenUI::waypoint, actor->interact_npc });
                        }
                    } else {
                        if (d2d::rules::is_healer(npc.hc_idx)) { d2d::rules::heal(actor->character.stats); fight.cure(now_ms, false); }
                        // In Hell, a Den of Evil done before the reset existed
                        // opens it on meeting Akara (FUN_0058fd20: quest 41 bits
                        // 13 and 1).
                        if (npc.hc_idx == d2d::rules::monster_ids::kAkara && actor->character.header.active_difficulty() == 2) {
                            auto& quest_bits = quests();
                            namespace quest = d2d::rules::quest;
                            constexpr int kRespec = d2d::rules::kRespecQuest;
                            if (quest::bit(quest_bits, d2d::rules::DenQuest::kQuest, 0) && !quest::bit(quest_bits, kRespec, 1) && !quest::bit(quest_bits, kRespec, 0)) { d2d::rules::quest::set(quest_bits, kRespec, 13); d2d::rules::quest::set(quest_bits, kRespec, 1); }
                        }
                        // The talk's start lists the player among the NPC's talkers (FUN_00548b00
                        // case 1 -> FUN_00573020 -> FUN_00572c10): not while it's with another
                        // NPC (FUN_00554d00), the NPC is dying (mode 0 / 0xc) or the player is busy
                        // (FUN_00535060: an item in the hand, FUN_0063c1e0 of the inventory), nor
                        // with Tristram Cain once a talk with him closed (a1q4 +0x93, FUN_00594610).
                        // FUN_00535060's three arms are one player_busy: the hand, an interaction
                        // (an NPC's talk or the stash) and the movie flag.
                        // ponytail: a trade and other objects' panels aren't kept as interactions
                        // (busy.cpp).
                        const d2d::rules::TalkGate gate{ .interacting = actor->talking[0] >= 0 && actor->talking[0] != actor->interact_npc,
                                                         .dying = state.mode == "DT" || state.mode == "DD",
                                                         .busy = player_busy(*actor),
                                                         .cain_done = npc.hc_idx == d2d::rules::CainQuest::kCain && cain.tristram_talked };
                        const auto joined = npc_talkers[{ level->id, actor->interact_npc }].add(actor->id, gate);
                        // A hire NPC rolls its list as the player joins its talkers (FUN_00572c10 ->
                        // FUN_00576770: classes 0x96 Kashya, 0xc6 Greiz, 0xfc Asheara, 0x203 Qual-Kehk;
                        // FUN_00576070 once, its +0x21), so a free merc (FUN_00579180) finds it rolled.
                        constexpr std::array kHireNpcs{ d2d::rules::monster_ids::kKashya, 0xc6, d2d::rules::monster_ids::kAsheara, d2d::rules::act5_detail::kQualKehk };
                        if (joined == d2d::rules::Join::added && std::ranges::contains(kHireNpcs, npc.hc_idx)) hire_list(act());
                        // Refused, the talk doesn't open: FUN_00572c10 sends its quest talk and its
                        // menu (FUN_00543d10, FUN_0053d670) only for a talker it adds.
                        if (joined != d2d::rules::Join::refused) {
                            auto lines = quest_talk(npc.hc_idx);
                            // Its greeting as the menu opens (FUN_004b66b0, kind 0), unless it has news to tell;
                            // one with a talk record only once a stay in town (its +0x15, Player::greeted), and
                            // its return line (kind 2) when S->C 0x91 named it (+0x12, Player::returning, taken
                            // even when it doesn't greet). That one sends C->S 0x4d: its bit off (FUN_005724c0).
                            const bool gated = has_talk_record(npc.hc_idx);
                            if (!std::ranges::any_of(lines, &d2d::rules::QuestMsg::greet)) {
                                if (npc.hc_idx != 0x20f && actor->pmode < 0) fight.turn_toward(npc_x, npc_y);   // FUN_004644e0
                                const int kind = gated && std::erase(actor->returning, npc.hc_idx) > 0 ? 2 : 0;
                                if (!(gated && std::ranges::contains(actor->greeted, npc.hc_idx))) {
                                    if (gated) actor->greeted.push_back(npc.hc_idx);
                                    cues.cue_on(unit_key(kSoundOnMonster, -1 - actor->interact_npc), greet_sound(npc, kind), now_ms, actor->player.x, actor->player.y);
                                    if (kind == 2) d2d::rules::NpcReturns::heard(congrats(), npc.hc_idx);   // 0x54c690
                                }
                            }
                            actor->events.push_back(ev::OpenUI{ ev::OpenUI::talk, actor->interact_npc, std::move(lines) });
                        }
                    }
                    actor->player.walking = false; actor->interact_npc = -1;
                } else if (state.hidden || (!busy && !actor->player.walking && from_x == to_x && from_y == to_y)) {
                    actor->interact_npc = -1;                         // the target's gone (FUN_00481600, LAB_00481697), or it's here and out of reach; 0x4815a0
                    if (state.hidden) { actor->player.walking = false; actor->player.path.clear(); }
                } else {
                    actor->target_x = npc_x; actor->target_y = npc_y;              // follow a walking NPC
                    // Queued, a walk that stopped tries again whether or not it moved, and
                    // stands meanwhile: no route is no walk (FUN_00481600 -> FUN_004812e0,
                    // LAB_004813c3, FUN_00461250's neutral). A hit waits, as a pick_item's does.
                    if (!busy) actor->player.walking = true;
                }
            }
            if (actor->pick_item >= 0 && loot.index_of(actor->pick_item) < 0) actor->pick_item = -1;   // someone took it
            if (actor->pick_item >= 0 && !busy) {
                const auto ground_index = std::size_t(loot.index_of(actor->pick_item));
                const auto& ground_item = loot.ground[ground_index];
                if (std::hypot(ground_item.x - actor->player.x, ground_item.y - actor->player.y) <= 1.f) {
                    const bool malus = ground_item.item.code == "hdm";
                    const std::string code = ground_item.item.code;
                    if (actor->pick_to_cursor) loot.take_to_cursor(ground_index, actor->held, now_ms);   // FUN_0055cf50: no count
                    else {
                        const auto had = item_ids_now();
                        const auto quantities = item_quantities_now();
                        loot.take(ground_index, now_ms);
                        tome_add_grown(quantities);   // FUN_00560020: into a carried tome, FUN_0055c070
                        tome_add_new(had);   // FUN_00563560: into the belt or the bags (FUN_005600a0), FUN_0055c270
                    }
                    if (loot.index_of(actor->pick_item) < 0) item_event(code, now_ms);   // taken: event 4, into the bags (FUN_00563560) or the hand (FUN_0055cf50, 0x55d0ad)
                    if (malus && holding_malus() && tools.picked_up(quests())) d2d::log::info("Tools of the Trade: the malus picked up (the player's line, FUN_00553380)");
                    actor->pick_item = -1; actor->player.walking = false; actor->player.path.clear();
                } else {
                    actor->target_x = ground_item.x; actor->target_y = ground_item.y; actor->player.walking = true;
                }
            }
            if (autoloot_gold && !fight.dead() && !actor->ghost)  // d2d: walking over gold picks it up (game.exe wants a click)
                for (std::size_t i = loot.ground.size(); i-- > 0;) {
                    auto& ground_item = loot.ground[i];
                    if (ground_item.item.code != "gld") continue;
                    const bool underfoot = std::hypot(ground_item.x - actor->player.x, ground_item.y - actor->player.y) <= 0.5f;
                    if (ground_item.dropped_by == actor->id) { if (!underfoot) ground_item.dropped_by = 0; continue; }
                    if (underfoot) {
                        if (loot.index_of(actor->pick_item) == int(i)) actor->pick_item = -1;
                        loot.take(i, now_ms);
                    }
                }
            const bool to_npc = actor->interact_npc >= 0 && std::size_t(actor->interact_npc) < level->npcs.size();
            bool to_unit = to_npc || actor->take_portal >= 0;   // an NPC, object or portal: a path to the unit
            const UnitState* walk_target = to_npc && std::size_t(actor->interact_npc) < npc_states.size() ? &npc_states[std::size_t(actor->interact_npc)] : nullptr;
            if (const auto target = fight.engage(now_ms)) {
                std::tie(actor->target_x, actor->target_y) = *target; actor->player.walking = true; to_unit = true;
                if (actor->attack_mon >= 0) walk_target = &fight.monsters[std::size_t(actor->attack_mon)].unit;
                else if (const auto* struck = fight.hero_of(actor->attack_player)) walk_target = &struck->player;   // a hostile player (PvP)
            }
            if (actor->player.walking && (actor->pmode < 0 || actor->ghost)) {
                // A route to the target (path type 7), re-planned as
                // FUN_006503f0 has it: a target unit more than 5 subtiles off
                // the path's end on either axis (path +0x14 / +0x16 against
                // the unit's spot; a static object never is), and the path run
                // out short of it. A spot (a click, a drag) is a new path when
                // it moves to another subtile (a new C->S move); a fresh click
                // drops the old path (World::apply's walk_to).
                const auto subtile = [](float value) { return int(std::floor(value * 5)); };
                const int off_x = std::abs(subtile(actor->player.goal_x) - subtile(actor->target_x)), off_y = std::abs(subtile(actor->player.goal_y) - subtile(actor->target_y));
                if (actor->player.path.empty() || (to_unit ? off_x > 5 || off_y > 5 : off_x != 0 || off_y != 0)) {
                    // A clicked warp is a unit target (FUN_00548a50 -> FUN_00580a70 mode 3, type 5): its path is the type 7 request
                    // with a target unit (FUN_00649970; FUN_006498a0 sets the end from the tile unit and near 1), so it is planned as
                    // a walk to a unit. The client's re-issue (to_unit above) does not apply to it: the server re-walks it once.
                    const bool plan_unit = to_unit || actor->take_warp >= 0;
                    actor->player.path = player_walk(*level, actor->player.x, actor->player.y, actor->target_x, actor->target_y, plan_unit, walk_crowd, &actor->player, walk_target);
                    actor->player.goal_x = actor->target_x; actor->player.goal_y = actor->target_y;
                }
                const auto save_class = std::size_t(std::max(actor->character.character_class, 0));
                // FUN_00623f50: the walk velocity (a look's own, FUN_00621360) x a % (at least 25) of 100 (run: run x
                // 100 / walk), faster run/walk's effective % (150 x v / (150 + v)) and chill's -50.
                const int walk = std::max(game_data->move_velocity(fight.player_disguise(kModeWL), int(save_class)), 1);
                const float before_x = actor->player.x, before_y = actor->player.y;
                bool blocked = false;
                actor->player.turns_on = true;
                actor->player.walking = follow_path(*level, actor->player, path_velocity(walk, walk_percent(*actor, now_ms)), walk_crowd, &blocked);
                // The merc's think reads the player's footsteps (FUN_00580c20): walking or
                // running, 25 ms on from the last, over 45 (squared) from it.
                if (const int step_x = int(std::floor(actor->player.x * 5)), step_y = int(std::floor(actor->player.y * 5)); now_ms > actor->footstep_ms + 25) {
                    const auto [last_x, last_y] = actor->footsteps[std::size_t(actor->footstep_cursor == 0 ? 0x13 : actor->footstep_cursor - 1)];
                    if ((step_x - last_x) * (step_x - last_x) + (step_y - last_y) * (step_y - last_y) > 0x2d) fight.footstep(step_x, step_y, now_ms);
                }
                if (!actor->player.walking) {
                    actor->player.path.clear();
                    // A walk to a unit short of it, with a step made and nothing in the way,
                    // paths again from here: the client's queued action keeps it going
                    // (FUN_00481600). One to a spot ends where its path does: a ground click
                    // queues nothing (FUN_00650840's stop, LAB_006508ff). A block ends either
                    // (the snap isn't a step).
                    actor->player.walking = to_unit && !blocked && (subtile(actor->player.x) != subtile(actor->target_x) || subtile(actor->player.y) != subtile(actor->target_y))
                                     && (actor->player.x != before_x || actor->player.y != before_y);
                    // An item or a warp out of reach when the walk ends, blocked or not, gets
                    // one more walk (FUN_00580c20 -> FUN_00548b00, LAB_00580e73, which clears
                    // pending, LAB_00580e88); the second's end is plain idle. In reach, the
                    // pick-up and use_warp take it this tick or the next.
                    const int lying = actor->pick_item >= 0 ? loot.index_of(actor->pick_item) : -1;
                    const bool item_far = lying >= 0 && std::hypot(loot.ground[std::size_t(lying)].x - actor->player.x, loot.ground[std::size_t(lying)].y - actor->player.y) > 1.f;
                    const bool warp_far = actor->take_warp >= 0 && std::size_t(actor->take_warp) < level->warps.size()
                                       && !warp_close(level->warps[std::size_t(actor->take_warp)], actor->player.x, actor->player.y);
                    if (item_far || warp_far) {
                        if (std::exchange(actor->walk_pending, false)) actor->player.walking = true;
                        else actor->pick_item = actor->take_warp = -1;
                    }
                }
            } else if (actor->player.turns_on && actor->player.facing.now != actor->player.facing.goal) {
                // FUN_00463390 advances the turn a step per frame (FUN_00648640, every mode: no return
                // before it): after a walk, and an action's turn (Fight::turn_toward) through its swing.
                turn_frame(actor->player);
            }
            }
        });
        in_moor = !in_town(level);                // a command above may have changed levels
        if (level != tick_level) {
            crowd.units.clear();
            for (const auto& player : players) {
                crowd.units.push_back(&player->player);
                if (player->merc) crowd.units.push_back(&player->merc->unit);
            }
            for (std::size_t i = 0; i < npc_states.size() && i < level->npcs.size(); ++i)
                if (level->npcs[i].root != "objects" && !npc_states[i].hidden) crowd.units.push_back(&npc_states[i]);
            if (monsters_about()) fight.crowd(crowd);
        }
        leash(before);
        // The world goes on with the player dead (game.exe runs the rooms
        // around the corpse till the respawn): monsters see the dead player
        // as not alive (Fight::world) and think on.
        // The "!" (FUN_00544590, from the NPC's think): only the NPC's own act's
        // quests are asked, and objects have no think.
        using ActAlert = bool (World::*)(int);
        static constexpr std::array<ActAlert, 5> kActAlerts{ &World::act1_alert, &World::act2_alert, &World::act3_alert, &World::act4_alert, &World::act5_alert };
        const ActAlert act_alert = kActAlerts[std::size_t(act())];
        // Each NPC heeds the nearest player with a "!" for them (FUN_005dde80, rules::npc_visitor_pick).
        std::vector<const UnitState*> visitors(npc_states.size(), nullptr);
        // Each NPC's talk: a player among this level's talkers for it (FUN_00572dc0), and
        // its visitor busy (FUN_00535060, player_busy).
        std::vector<NpcHeed> talk(npc_states.size());
        for (std::size_t i = 0; i < talk.size(); ++i)
            if (const auto talkers = npc_talkers.find({ level->id, int(i) }); talkers != npc_talkers.end()) talk[i].listed = talkers->second.any();
        {
            std::vector<std::vector<d2d::rules::NpcCandidate>> candidates(npc_states.size());
            each_player([&](Player& player) {
                for (std::size_t i = 0; i < npc_states.size() && i < level->npcs.size(); ++i)
                    if (level->npcs[i].root != "objects")
                        candidates[i].push_back({ int(std::floor(player.player.x * 5)), int(std::floor(player.player.y * 5)), (this->*act_alert)(level->npcs[i].hc_idx) });
            });
            for (std::size_t i = 0; i < npc_states.size(); ++i)
                if (const int pick = d2d::rules::npc_visitor_pick(int(std::floor(npc_states[i].x * 5)), int(std::floor(npc_states[i].y * 5)), candidates[i]); pick >= 0) {
                    visitors[i] = &players[std::size_t(pick)]->player;
                    talk[i].visitor_busy = player_busy(*players[std::size_t(pick)]);
                }
        }
        std::vector<NpcShot> shots;
        // Ormus's walk to the Gidbinn stand (World::gidbinn_stand): his think's quest spot.
        const bool ormus_walks = ormus_walk.level == level;
        NpcQuest ormus{ ormus_walks ? d2d::rules::BladeQuest::kOrmus : -1, ormus_walk.x, ormus_walk.y };
        npc_patrol(*game_data, *level, npc_states, talk, now_ms, elapsed, crowd, visitors, arcane.guard_state == 2, fight.monsters, look_viewer(), &shots, &npc_linger_walks, &ormus);
        if (ormus.reached) ormus_at = level;
        for (const auto& shot : shots)                         // Flavie's arrow, before the fight's frame (the monsters' think)
            fight.npc_shot(level->npcs[shot.npc], int(shot.npc), npc_states[shot.npc].x, npc_states[shot.npc].y, shot.x, shot.y, now_ms);
        for (std::size_t i = 0; i < npc_states.size() && i < level->npcs.size(); ++i)
            if (std::exchange(npc_states[i].greets, false)) {   // unit sound 0x12 to the visitor, at its spot
                const UnitState& heard = visitors[i] ? *visitors[i] : lead().player;
                cues.cue_on(unit_key(kSoundOnMonster, -1 - int(i)), greet_sound(level->npcs[i], 1), now_ms, heard.x, heard.y);
            }
        cain_step(now_ms, elapsed);
        for (const auto& neighbour : level->nearby) {           // over the edge, still in play
            auto& states = other_npcs[neighbour.level];
            if (states.size() > neighbour.level->npcs.size()) states = npc_start(*neighbour.level);   // a new game's
            grow_states(states, *neighbour.level);
            npc_patrol(*game_data, *neighbour.level, states, {}, now_ms, elapsed, Crowd{}, {}, false, {}, nullptr, nullptr, &npc_linger_walks);
        }
        for (std::size_t i = 0; i < npc_states.size() && i < level->npcs.size(); ++i)
            npc_states[i].alert = level->npcs[i].root != "objects" && (this->*act_alert)(level->npcs[i].hc_idx);
        // The player's mode as the merc's think reads it: 2 walk, 3 run, 6 walk in town.
        for (auto& player : players)
            player->owner_mode = !player->player.walking ? 1 : player->running && player->character.stats.values[d2d::d2s::kStamina] > 0 ? 3 : in_moor ? 2 : 6;
        // The fight moves players too (a leap's flight, a knockback's slide:
        // Fight::hurt_side): the leash again after it.
        std::vector<std::pair<float, float>> before_fight;
        for (const auto& player : players) before_fight.emplace_back(player->player.x, player->player.y);
        const bool fought = monsters_about();
        fight.world(fought, now_ms, elapsed, crowd);
        if (!fought && !fight.remote_monsters) each_player([&](Player&) { fight.gear_aura_frame(now_ms); });   // a town's; out of one Fight::aura_pulse runs it
        leash(before_fight);
        fissure_frame(*level, npc_states, true, now_ms);         // the objects' timers after the commands and the fight
        for (const auto& neighbour : level->nearby)
            if (const auto found = other_npcs.find(neighbour.level); found != other_npcs.end()) fissure_frame(*neighbour.level, found->second, false, now_ms);
        open_barricades();                                       // the fight's kills, before a warp or portal below moves `level`
        den_count(now_ms);                                       // the killers' credit, then their party's (den_count)
        for (const auto& kill : hosted_quests ? std::vector<Fight::Kill>{} : fight.kills) {
            const auto killer = std::ranges::find(players, kill.killer, [](const auto& player) { return player->id; });
            act_as(killer == players.end() ? lead() : **killer);   // the hooks read the killer's quests
            credit_party([&] {
                act1_kill(kill, now_ms);
                act2_kill(kill, now_ms);
                act3_kill(kill, now_ms);
                act4_kill(kill, now_ms);
                act5_kill(kill, now_ms);
            });
        }
        act_as(lead());
        fight.kills.clear();
        each_player([&](Player& player) {
            if (std::exchange(player.reassigned, false)) player.events.push_back(ev::Reassigned{});
            if (std::exchange(player.storm_struck, false)) player.events.push_back(ev::Lightning{});
            if (!fight.dead()) {
                use_warp();
                if (actor->portal_due) {
                    actor->portal_due = false;
                    if (const int skill = std::exchange(actor->portal_skill, -1); skill >= 0) read_skill_item(skill, now_ms);
                    else open_portal(now_ms);
                }
                if (actor->take_corpse >= 0 && std::size_t(actor->take_corpse) < actor->corpses.size() && actor->corpses[std::size_t(actor->take_corpse)].level == level) {
                    const auto& corpse = actor->corpses[std::size_t(actor->take_corpse)];
                    if (std::hypot(corpse.x - actor->player.x, corpse.y - actor->player.y) < 2.f) { take_corpse_items(std::size_t(actor->take_corpse), now_ms); actor->take_corpse = -1; }
                    else if (!actor->player.walking) actor->take_corpse = -1;
                }
                use_portal(now_ms);
            }
        });
        worldstone_shakes(now_ms);
        // d2d's own: to all on the level, not only those with the show in their near rooms.
        for (const auto& quake : std::exchange(fight.quakes, {})) each_player([&](Player& player) { player.events.push_back(ev::Quake{ quake }); });
        cloak_dips();
        credit_party([&] {
            act1_update();
            act2_update();
            act3_update(now_ms);
            act4_update(now_ms);
            act5_update(now_ms);
        });
        each_player([&](Player&) { cross_level(); });
        for (const auto& player : players) if (here(*player)) fight.rooms_up(*level, player->player.x, player->player.y, false);
        make_client_players();
        act3_bind_new_bosses();
        init_new_objects();
        hide_paired_red_portals();                 // the states are this level's here
        drop_new_gold();
        ground_rooms_up();
        reopen_doors();
        const auto grown_from = npc_states.size();
        grow_states(npc_states, *level);
        // A quest's NPC or object made outside its room's population (act4 / act5's makes, Tristram's Cain,
        // the palace's NPCs, here from the start and hidden till made) takes its unit id the tick it shows.
        if (const auto filed = fight.spawning.levels.find(level); filed != fight.spawning.levels.end())
            for (std::size_t i = 0; i < level->npcs.size() && i < npc_states.size(); ++i) {
                const auto& npc = level->npcs[i];
                const auto& rooms_up = filed->second.rooms_up;
                const bool room_up = npc.room < 0 || (std::size_t(npc.room) < rooms_up.size() && rooms_up[std::size_t(npc.room)]);
                if (npc.unit_id == 0 && room_up && !npc_states[i].hidden) fight.spawning.number_npc(npc);
            }
        // Their rooms came into play this frame (FUN_0053a8e0): thinks filed from now.
        for (auto index = grown_from; index < npc_states.size(); ++index) file_first_think(npc_states[index], now_ms);
        stones_up();
        each_player([&](Player&) { if (!fight.dead()) fight.apply_regen(now_ms, last_ms); });
        raise_step(elapsed, now_ms);
        if (in_town(level))                                      // the party in a town: its ghosts are up again
            each_player([&](Player& player) { if (player.ghost) revive(player, now_ms); });
        hand_statuses(now_ms);
        loot.standing = nullptr;                                 // the crowd dies with this tick
    }

// Each player's Player::hand_status, at the end of a level's tick (what FUN_00467880 asks).
auto World::hand_statuses(std::uint32_t now_ms) -> void {
        each_player([&](Player& player) {
            const auto& header = player.character.header;
            player.hand_status = { fight.skill_status(int(header.left_skill), now_ms), fight.skill_status(int(header.right_skill), now_ms) };
        });
    }

// State 153 on a unit: each client's setfunc 2 (FUN_004d87e0) dips its
// ambient, in the unit's level.
auto World::cloak_dips() -> void {
        for (const int length : std::exchange(fight.cloaks, {}))
            each_player([&](Player& player) {
                const auto frames = d2d::rules::cloak_dip(length);
                player.events.push_back(ev::AmbientDip{ frames.fade_in, frames.hold, frames.back, level->id });
            });
    }

}  // namespace d2d::game
