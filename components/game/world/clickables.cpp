// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): the objects a click sets off that go on by
// themselves, trapped souls, stashes and evil urns. The rest is in this
// directory.
#include "world.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "level.hpp"
#include "log.hpp"
#include "npc.hpp"

#include <clickables.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <drops.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <shrines.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <initializer_list>
#include <optional>
#include <span>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::game {

// A chest round at an object of this level (FUN_00585b90, EDX 0): its act's
// chest class at the area level, off the object's own unit seed. True when it
// made anything; a joined game's drops are the host's.
auto World::object_round(const Npc& object, std::uint32_t now_ms) -> bool {
    const int difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
    const auto& area_levels = game_data->area_level;
    const auto area_level = [&](int id) { return std::size_t(id) < area_levels.size() ? area_levels[std::size_t(id)][std::size_t(difficulty)] : 1; };
    const int here = area_level(level->id), act = d2d::rules::level_act(level->id);
    const auto [low, high] = d2d::rules::kChestLevels[std::size_t(act)];
    std::vector<d2d::rules::Drop> drops;
    return d2d::rules::chest_round(game_data->rules, d2d::rules::chest_tc(act, difficulty, here, area_level(low), area_level(high)),
                                   object.seed, drops, 0, chest_place(object, here, now_ms)) != 0;
}

// Trapped soul (OperateFn 48, FUN_005869f0), stash (51, LAB_00583f10), evil
// urn (68, FUN_00586520), each in mode 0 only. A stash's and an urn's trap
// are armed as a container's (FUN_00582510); both go OP, then ON by event 1
// (World::operated).
auto World::operate_clickable(int npc_index, std::uint32_t now_ms) -> void {
    const auto& object = level->npcs[std::size_t(npc_index)];
    const std::pair<const Level*, int> key{ level, npc_index };
    const int op_ticks = int(object.frames[1]);
    if (object.operate_fn == d2d::rules::operate_fn::kBurningSoul) {
        if (fight.remote_monsters || doors.contains(key)) return;        // a joined game's is the host's
        const auto step = d2d::rules::soul_opened(fight.spawning.objects, op_ticks, [&] { return object_round(object, now_ms); });
        if (step.mode >= 0) set_door_mode(npc_index, step.mode, now_ms);
        if (step.next_frames) object_events.push_back({ level, npc_index, now_ms + std::uint32_t(step.next_frames) * kTickMs });
        return;
    }
    if (operated.contains(key)) return;
    const bool stash = object.operate_fn == d2d::rules::operate_fn::kJungleStash;
    if (!stash && !object_round(object, now_ms)) return;                 // an urn stays shut when its round drops nothing
    operated[key] = now_ms;
    set_footprint(*level, object, object.collision >> 1 & 1);
    if (stash) {
        const auto step = d2d::rules::stash_opened(op_ticks, object.parm[1]);
        object_events.push_back({ level, npc_index, now_ms + std::uint32_t(step.next_frames) * kTickMs });
    } else if (!fight.remote_monsters && d2d::rules::urn_raises(fight.spawning.objects, object.parm[7])) {
        raise_pack(object);
    }
    if (object.trap) {
        const auto& area_levels = game_data->area_level;
        const int difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
        const int here = std::size_t(level->id) < area_levels.size() ? area_levels[std::size_t(level->id)][std::size_t(difficulty)] : 1;
        arm_trap(object.trap, object.x, object.y, here, now_ms);
    }
    d2d::log::info("opened object {} (op {})", npc_index, object.operate_fn);
}

// Event 9 of a trapped soul (FUN_00585ce0), event 10 of a stash
// (LAB_00586850: a round), event 3 of floor spikes (FUN_005818b0) and event 2
// of a well (FUN_00581510: the drink Parm0 + 1 frames ago is back; Parm2 is 1
// in every row, so its mode is the drinks still gone). They come only while the game runs the object's
// room; one due while it wasn't comes as it's run again.
auto World::object_events_frame(std::uint32_t now_ms) -> void {
    for (std::size_t index = 0; index < object_events.size();) {
        auto event = object_events[index];
        if (event.level != level || now_ms < event.due || std::size_t(event.npc) >= level->npcs.size()
            || !fight.near_players(level->npcs[std::size_t(event.npc)].x, level->npcs[std::size_t(event.npc)].y)) {
            ++index;
            continue;
        }
        object_events.erase(object_events.begin() + std::ptrdiff_t(index));
        const auto& object = level->npcs[std::size_t(event.npc)];
        const std::uint32_t at_ms = now_ms - event.due < kTickMs ? event.due : now_ms;
        // Its drops land round who stands here (Loot::standing; the tick sets its own later).
        const auto timed_round = [&] {
            const Crowd crowd = crowd_now();
            const auto* was_standing = std::exchange(loot.standing, &crowd);
            const bool made = object_round(object, at_ms);
            loot.standing = was_standing;
            return made;
        };
        const auto known = doors.find({ level, event.npc });
        const int mode = known == doors.end() ? 0 : known->second.mode;
        if (object.operate_fn == d2d::rules::operate_fn::kWell) {
            if (mode > 0) set_door_mode(event.npc, mode - 1, at_ms);
            continue;
        }
        if (object.object_id == d2d::rules::object_ids::kArcaneSpikes || object.object_id == d2d::rules::object_ids::kTombSpikes) {
            const bool touched = event.count < 2 && spike_strike(object, event.count == 1) > 0;
            const auto step = d2d::rules::spike_step(event.count, mode, touched, int(object.frames[1]));
            if (step.mode >= 0) set_door_mode(event.npc, step.mode, at_ms);
            event.count = std::uint8_t(step.state);
            event.due = at_ms + std::uint32_t(step.next_frames) * kTickMs;
            object_events.insert(object_events.begin() + std::ptrdiff_t(index), event);
            ++index;
            continue;
        }
        if (object.operate_fn != d2d::rules::operate_fn::kBurningSoul) {
            if (!fight.remote_monsters) timed_round();
            continue;
        }
        const auto step = d2d::rules::soul_event(mode, event.count, int(object.frames[3]),
                                                 [&] { soul_burn(object); }, [&] { return timed_round(); });
        if (step.mode >= 0) set_door_mode(event.npc, step.mode, at_ms);
        if (step.next_frames) {
            event.due = at_ms + std::uint32_t(step.next_frames) * kTickMs;
            object_events.insert(object_events.begin() + std::ptrdiff_t(index), event);
            ++index;
        }
    }
}

auto World::room_players_by(const Npc& object, int reach) -> std::vector<Player*> {
    fight.restamp();
    const int room = room_of(*level, object.x, object.y);
    std::vector<Player*> listed;
    std::vector<d2d::rules::RoomUnit> order;
    each_player([&](Player& player) {
        if (!level->rooms.empty() && room_of(*level, player.player.x, player.player.y) != room) return;
        listed.push_back(&player);
        order.push_back({ 0, true, player.player.room_stamp });
    });
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    const std::vector<int> one_room{ 0 };
    std::vector<Player*> reached;
    for (const int listed_at : d2d::rules::room_order(order, one_room)) {
        auto& player = *listed[std::size_t(listed_at)];
        if (player.character.stats.values[d2d::d2s::kLife] <= 0) continue;
        if (d2d::rules::unit_range(subtile(player.player.x) - subtile(object.x), subtile(player.player.y) - subtile(object.y), object.size_x, 2) <= reach)
            reached.push_back(&player);
    }
    return reached;
}

// A soul's burn (FUN_00581680): every player of its room not dead (mode 0x11)
// within Parm0 + 1 subtiles (FUN_006416d0) takes a fire blast (FUN_005dfa00
// type 1) on its seed, the room's list newest first.
auto World::soul_burn(const Npc& soul) -> void {
    using namespace d2d::d2s;
    for (auto* player : room_players_by(soul, soul.parm[0] + 1)) {
        auto& life = player->character.stats.values[kLife];
        const auto& fighter = player->player_combat;
        const int damage = blast(soul, player->player.x, player->player.y, 2, life, int(player->character.stats.get(kLevel)),
                                 int(player->character.stats.get(kDex) + player->psum[kDex]), fighter.defense);
        take_fire_blast(life, player->character.stats.values[kMaxLife], damage, fighter.mdr, fighter.res[0], fighter.absorb_pct[0], fighter.absorb_flat[0]);
        player->struck_by = { 2, soul.object_id, soul.x, soul.y };
    }
}

// Floor spikes' walk (FUN_005818b0): who stands on them, struck by a physical blast (FUN_005dfa00 type 0) once
// `sprung`; before, each gets unit event 0, which the client answers with nothing (0x711ddc's first row).
auto World::spike_strike(const Npc& spikes, bool sprung) -> int {
    using namespace d2d::d2s;
    const auto standing = room_players_by(spikes, 0);
    for (auto* player : standing) {
        if (!sprung) break;
        auto& life = player->character.stats.values[kLife];
        const auto& fighter = player->player_combat;
        const int damage = blast(spikes, player->player.x, player->player.y, 2, life, int(player->character.stats.get(kLevel)),
                                 int(player->character.stats.get(kDex) + player->psum[kDex]), fighter.defense);
        take_blast(life, d2d::rules::blast_taken(damage, fighter.dr_flat, fighter.dr_pct));
        player->struck_by = { 2, spikes.object_id, spikes.x, spikes.y };
    }
    return int(standing.size());
}

// An urn's pack (FUN_00586520, FUN_005a43e0 with champions allowed): the first
// of the level's region types that walks (MonStats2 mWL, FUN_0046c140), a
// champion alone or a unique with 3..6 minions, at a random spot of its room.
auto World::raise_pack(const Npc& urn) -> void {
    auto* region = fight.spawning.region(level->id);
    const int room = room_of(*level, urn.x, urn.y);
    if (!region || room < 0 || fight.mon_level != level) return;
    int row = -1;
    for (std::size_t index = 0; index < region->spawns && index < region->types.size() && row < 0; ++index)
        if (const int type = region->types[index].first; game_data->monsters.types[std::size_t(type)].can_walk) row = type;
    if (row < 0) return;
    lone_pack(row, room);
}

auto World::lone_pack(int row, int room) -> int {
    auto* region = fight.spawning.region(level->id);
    if (!region || room < 0 || fight.mon_level != level) return -1;
    const Crowd crowd = crowd_now();
    const auto spawns = room_pack(*game_data, fight.spawning, *level, std::size_t(room), row, [&](int type, int at_x, int at_y) {
        const auto& shape = game_data->mon_npc[std::size_t(type)].shape;
        const float cell_x = (float(at_x) + 0.5f) / 5, cell_y = (float(at_y) + 0.5f) / 5;
        return !level->unit_blocked(cell_x, cell_y, shape) && !crowd.at(cell_x, cell_y, shape, nullptr);
    });
    const int difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
    auto made = spawn_monsters(*game_data, std::span{ spawns }, *region, rng, difficulty, fight.game_players(), level->id);
    int leader = -1;
    for (auto& monster : made) {
        monster.leader = leader;
        const int slot = fight.add_monster(std::move(monster));
        if (leader < 0) leader = slot;
    }
    d2d::log::info("a pack: {} x{}", game_data->monsters.types[std::size_t(row)].id, made.size());
    return leader;
}

// FUN_005b2a00 (spawn_spot) for a monster a quest makes: the room holding the point (FUN_00463740), the units standing on
// the level now. None (nowhere fits, no room up there): game.exe makes no monster. `anywhere`: FUN_0054dc40 picks the
// point first, as FUN_005a09e0 does for a superunique with AutoPos (x and y 0).
auto World::spawn_near(const Level& where, int type, int x, int y, std::initializer_list<int> radii, bool anywhere) -> std::optional<std::pair<float, float>> {
    Crowd crowd;
    for (const auto& player : players) {
        if (level_of(*player) == &where) {
            crowd.units.push_back(&player->player);
            if (player->merc) crowd.units.push_back(&player->merc->unit);
        }
        for (const auto& pet : player->pets)
            if (pet.monster.alive() && pet.where == &where) crowd.units.push_back(&pet.monster.unit);
    }
    for (const auto& monster : fight.mon_level == &where ? fight.monsters : fight.kept[&where])
        if (monster.targetable()) crowd.units.push_back(&monster.unit);
    const int room = room_of(where, (float(x) + 0.5f) / 5, (float(y) + 0.5f) / 5);
    auto& in_play = fight.spawning.levels[&where];
    if (anywhere) {
        const auto picked = room_free_spot(*game_data, where, crowd, &in_play, type, room);
        if (!picked) return std::nullopt;
        std::tie(x, y) = *picked;
    }
    int at_x = 0, at_y = 0;
    if (!std::ranges::any_of(radii, [&](int radius) { return spawn_spot(*game_data, where, crowd, &in_play, type, x, y, radius, room, at_x, at_y); })) return std::nullopt;
    return std::pair{ (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5 };
}

}  // namespace d2d::game
