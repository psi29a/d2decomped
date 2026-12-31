// SPDX-License-Identifier: GPL-3.0-or-later
// The monsters of a level or a room left behind (inactive-monsters.md).
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "gamedata.hpp"
#include "level.hpp"

#include <monsters.hpp>
#include <monsters/left_behind.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <span>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

// Out of whatever it was at, on its feet: a leap's end where it was to land.
void stop_acting(const GameData& game_data, Monster& monster, std::uint32_t now_ms) {
    if (monster.leaping) { monster.unit.x = monster.leap_to_x; monster.unit.y = monster.leap_to_y; }
    monster.leaping = monster.nesting = monster.whirl = false;
    monster.leap_until = 0;
    monster.diab_run = 0;
    monster.skill = monster.charging = -1;
    monster.seq_done = 0;
    monster.seq_once = false;
    monster.struck = true;
    set_mode(game_data, monster, "NU", now_ms);
}

// Up from under the ground, or down from the air.
void on_the_ground(Monster& monster) {
    if (monster.aloft) { monster.unit.shape.pattern = 1; monster.unit.shape.mask = 0x3c01; }
    monster.aloft = monster.buried = false;
}

// Every timed state on it runs out now: Fight::monster_states ends each its own way, a conversion's level and life too.
void end_states(Monster& monster, std::uint32_t now_ms) {
    for (auto* const held : { &monster.curse, &monster.frenzy, &monster.self_state }) held->until = std::min(held->until, now_ms);
    for (auto& held : monster.states) held.until = std::min(held.until, now_ms);
    for (auto* const until : { &monster.poison_until, &monster.bleed_until, &monster.chill_until, &monster.stunned_until, &monster.frozen_until,
                               &monster.stun_until, &monster.no_heal_until, &monster.slow_until, &monster.just_hit_until, &monster.set_until,
                               &monster.laid_until })
        *until = std::min(*until, now_ms);
    monster.dot_acc = 0;
}

// Its think starts over but for what a record keeps, its commands and last mode forgotten and its first-sight taunt to come
// again: the monster that comes back has an AI control of its own, zeroed (58ebc0).
void forget(const GameData& game_data, Monster& monster) {
    const auto& types = game_data.monsters.types;
    const int base = monster.type >= 0 && std::size_t(monster.type) < types.size() ? types[std::size_t(monster.type)].base : -1;
    const auto back = d2d::rules::back_from_record({ monster.type, base, { monster.ai_state, monster.ai_state2, monster.ai_state3 }, monster.no_exp, monster.no_drop });
    monster.ai_state = back.scratch[0]; monster.ai_state2 = back.scratch[1]; monster.ai_state3 = back.scratch[2];
    monster.no_exp = back.no_exp; monster.no_drop = back.no_drop;
    monster.ai_command = monster.command_until = 0;
    monster.command_foe = monster.command_corpse = -1;
    monster.left_mode = "NU";
    monster.first_sight = false;
}

}  // namespace

// The level's monsters whose rooms stayed up went on without a player (an open town portal's room is never freed,
// FUN_0061aed0; any other lasts 132 frames): their swings ended, and struck no one. d2d doesn't run a level with no
// player on it, so what ended meanwhile ends here.
// ponytail: they don't walk or heal meanwhile, as game.exe's do, and a whirl still under way is cut short: its path wasn't run,
// so where it would be by now isn't known.
auto Fight::stand_down(std::uint32_t now_ms) -> void {
        for (auto& monster : monsters) {
            if (!monster.alive() || monster.away || monster.buried || monster.aloft || monster.riding || monster.rising) continue;
            if (monster.mode == "NU" || monster.mode == "WL" || monster.mode == "RN") continue;
            // A leap still in the air lands as it would have, its strike to come; a nest not done is laid.
            const bool in_the_air = monster.leaping && (monster.leap_until == 0 || monster.leap_until > now_ms);
            if (monster.mode_until > now_ms && (in_the_air || monster.nesting)) continue;
            if (monster.mode_until > now_ms && monster.seq_mode.empty() && !monster.uninterruptable() && monster.diab_run == 0) {
                const auto action = monster.scheduled_action_ms.value_or(monster.unit.mode_ms + action_due_ms(*game_data, monster, monster.mode));
                if (action <= now_ms) monster.struck = true;
                continue;
            }
            stop_acting(*game_data, monster, now_ms);
        }
    }

// FUN_0052d240 -> FUN_005433f0 -> FUN_005431f0 -> FUN_005421a0: a freed room's monsters become records, with no mode,
// target, path or state. d2d keeps the monster itself where it is, stopped, since others hold its place in the list.
// ponytail: the live evil ones alone; who isn't kept (corpses, friends, `restore` 0) stays, and a riding imp and its
// mount go on as they are (inactive-monsters.md "Where d2d differs").
auto Fight::put_away(std::span<const std::pair<const Level*, std::size_t>> freed, std::uint32_t frame, std::uint32_t now_ms) -> void {
        for (const auto& [freed_level, freed_room] : freed) {
            const auto kept_list = kept.find(freed_level);
            if (freed_level != mon_level && kept_list == kept.end()) continue;
            for (auto& monster : freed_level == mon_level ? monsters : kept_list->second) {
                if (!monster.alive() || monster.away || !monster.killable || monster.rising || monster.riding || monster.bound >= 0) continue;
                if (d2d::rules::unit_alignment(monster.row_align) != 0) continue;
                if (room_of(*freed_level, monster.unit.x, monster.unit.y) != int(freed_room)) continue;
                stop_acting(*game_data, monster, now_ms);
                on_the_ground(monster);
                end_states(monster, now_ms);
                forget(*game_data, monster);
                monster.steps.clear();
                monster.step = monster.budget = 0;
                monster.chase = monster.searched = -1;
                monster.aware = monster.sighted = monster.force_sight = monster.fleeing = monster.wandering = false;
                monster.bolts_due = monster.killself_at = 0;
                monster.scarab_due.clear();
                monster.away = Monster::Away{ frame, freed_room };
                away_on.insert(freed_level);
            }
        }
    }

// FUN_0052d160 -> FUN_00542b40 -> FUN_005424f0: the room is up again and its monsters stand there, with the life they
// had, or all of it after 7500 frames (0x542819).
// ponytail: each on its own spot; game.exe moves one whose spot was taken up to 5 off.
auto Fight::bring_back(std::uint32_t frame) -> void {
        constexpr std::uint32_t kHealedAfter = 0x1d4c;
        std::erase_if(away_on, [&](const Level* const slept_on) {
            const auto rooms = spawning.levels.find(slept_on);
            const auto kept_list = kept.find(slept_on);
            if (rooms == spawning.levels.end() || (slept_on != mon_level && kept_list == kept.end())) return true;
            const auto& live = rooms->second.live;
            if (std::ranges::find(live, true) == live.end()) return false;
            bool some_left = false;
            for (auto& monster : slept_on == mon_level ? monsters : kept_list->second) {
                if (!monster.away) continue;
                if (monster.away->room >= live.size() || !live[monster.away->room]) { some_left = true; continue; }
                if (monster.alive() && !monster.lifeless && frame - monster.away->frame >= kHealedAfter) {
                    monster.hit_points = monster.stats.hit_points;
                    monster.life_frac = monster.max_life_frac;
                }
                monster.away.reset();
                monster.unit.room_level = nullptr;               // a unit made anew: the last on its room's list (restamp)
                monster.unit.made_stamp = 0;
            }
            return !some_left;
        });
    }

}  // namespace d2d::game
