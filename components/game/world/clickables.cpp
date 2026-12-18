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
#include <span>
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

// Event 9 of a trapped soul (FUN_00585ce0) and event 10 of a stash
// (LAB_00586850: a round). They come only while the game runs the object's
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
        if (object.operate_fn != d2d::rules::operate_fn::kBurningSoul) {
            if (!fight.remote_monsters) timed_round();
            continue;
        }
        const auto state = doors.find({ level, event.npc });
        const auto step = d2d::rules::soul_event(state == doors.end() ? 0 : state->second.mode, event.count, int(object.frames[3]),
                                                 [&] { soul_burn(object); }, [&] { return timed_round(); });
        if (step.mode >= 0) set_door_mode(event.npc, step.mode, at_ms);
        if (step.next_frames) {
            event.due = at_ms + std::uint32_t(step.next_frames) * kTickMs;
            object_events.insert(object_events.begin() + std::ptrdiff_t(index), event);
            ++index;
        }
    }
}

// A soul's burn (FUN_00581680): every player of its room not dead (mode 0x11)
// within Parm0 + 1 subtiles (FUN_006416d0) takes a fire blast (FUN_005dfa00
// type 1) on its seed, the room's list newest first.
auto World::soul_burn(const Npc& soul) -> void {
    using namespace d2d::d2s;
    fight.restamp();
    const int room = room_of(*level, soul.x, soul.y);
    std::vector<Player*> listed;
    std::vector<d2d::rules::RoomUnit> order;
    each_player([&](Player& player) {
        if (!level->rooms.empty() && room_of(*level, player.player.x, player.player.y) != room) return;
        listed.push_back(&player);
        order.push_back({ 0, true, player.player.room_stamp });
    });
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    const std::vector<int> one_room{ 0 };
    for (const int listed_at : d2d::rules::room_order(order, one_room)) {
        auto& player = *listed[std::size_t(listed_at)];
        auto& life = player.character.stats.values[kLife];
        if (life <= 0) continue;
        if (d2d::rules::unit_range(subtile(player.player.x) - subtile(soul.x), subtile(player.player.y) - subtile(soul.y), soul.size_x, 2) > soul.parm[0] + 1) continue;
        const auto& fighter = player.player_combat;
        const int damage = blast(soul, player.player.x, player.player.y, 2, life, int(player.character.stats.get(kLevel)),
                                 int(player.character.stats.get(kDex) + player.psum[kDex]), fighter.defense);
        take_fire_blast(life, player.character.stats.values[kMaxLife], damage, fighter.mdr, fighter.res[0], fighter.absorb_pct[0], fighter.absorb_flat[0]);
        player.struck_by = { 2, soul.object_id, soul.x, soul.y };
    }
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
    const Crowd crowd = crowd_now();
    const auto spawns = room_pack(*game_data, fight.spawning, *level, std::size_t(room), row, [&](int type, int at_x, int at_y) {
        const UnitState probe{ .x = Fine::centre(at_x), .y = Fine::centre(at_y), .shape = game_data->mon_npc[std::size_t(type)].shape };
        return !level->unit_blocked(probe.x, probe.y, probe.shape) && !crowd.at(probe.x, probe.y, &probe);
    });
    const int difficulty = std::clamp(actor->character.header.active_difficulty(), 0, 2);
    auto made = spawn_monsters(*game_data, std::span{ spawns }, *region, rng, difficulty, fight.game_players(), level->id);
    int leader = -1;
    for (auto& monster : made) {
        monster.leader = leader;
        const int slot = fight.add_monster(std::move(monster));
        if (leader < 0) leader = slot;
    }
    d2d::log::info("evil urn: {} x{}", game_data->monsters.types[std::size_t(row)].id, made.size());
}

}  // namespace d2d::game
