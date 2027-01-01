// SPDX-License-Identifier: GPL-3.0-or-later
// What only a client shows of a cast: the missiles its cltstfunc lays as it starts (table 0x727a90, FUN_004c6140) and
// its cltdofunc on the action frame (table 0x727ba8, FUN_004c6680), where the server's own functions send none.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "missile_flight.hpp"
#include "monster_shows.hpp"
#include "player_shows.hpp"
#include "spawning.hpp"

#include <level_ids.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <string>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

int subtile(float cells) { return int(std::floor(cells * 5)); }
float centre(int spot) { return (float(spot) + 0.5f) / 5; }

d2d::rules::Rng& seed_of(const Level& level, UnitState& unit) {
    if (!unit.client_seeded) {
        unit.client_seed = client_unit_seed(level, room_of(level, unit.x, unit.y));
        unit.client_seeded = true;
    }
    return unit.client_seed;
}

// What the client draws of the actor's own missiles laid this frame: Blaze's fires in place of the server's (no client is
// told of a new missile, FUN_0053a500).
void show_laid(Fight& fight, const Level& level, std::uint32_t now_ms) {
    auto& actor = *fight.actor;
    std::vector<Missile> fires;
    const SightLayer sights{ *fight.game_data, level, fires, now_ms };
    for (auto& missile : fight.pending) {
        if (missile.caster != actor.id || missile.visual_only || missile.unseen || missile.look) continue;
        const auto* skill = fight.game_data->skills.get(missile.skill);
        if (!skill) continue;
        if (skill->aurastate == "blaze" && (!missile.by_merc || actor.merc)) {
            auto& unit = missile.by_merc ? actor.merc->unit : actor.player;
            if (!blaze_fire(sights, *skill, { missile.x, missile.y, missile.level, seed_of(level, unit) })) continue;
            missile.unseen = true;
            missile.sound = ++fight.missile_sounds;          // and unheard: the client's own has the TravelSound
        }
    }
    std::ranges::move(fires, std::back_inserter(fight.pending));
}

// FUN_004af4c0: a breath's cltdofunc each frame of its mode (Imp Inferno's too), whatever the server's own pace; DiabLight's (srvdofunc 152) at its
// action, then while state 0xc holds. The server's go unseen and unheard.
void breath_flames(Fight& fight, Monster& monster, bool landed, std::uint32_t now_ms) {
    const auto* skill = fight.game_data->skills.get(monster.skill);
    if (!skill || !client_breathes(*skill) || !monster.alive() || monster.unit.mode_ms != monster.breath_aim->mode_ms) {
        monster.breath_aim.reset();
        return;
    }
    for (auto& missile : fight.missiles)
        if (missile.owner == monster.id && missile.unseen && missile.sound == 0) missile.sound = ++fight.missile_sounds;
    if (!fight.level || !monster.breath_aim->target || now_ms < monster.frozen_until) return;
    if (skill->clt_do_func == 56 && !landed && (monster.breath < 0 || !monster.breath_state)) return;
    const auto& unit = monster.unit;
    const int lvl = skill_level(*fight.game_data, monster, skill->id);
    monster_do_shows({ *fight.game_data, *fight.level, fight.pending, now_ms }, *skill,
                     { unit.x, unit.y, subtile(monster.breath_aim->target->first), subtile(monster.breath_aim->target->second), lvl, unit.facing.now },
                     d2d::rules::eval_calc(fight.game_data->skills, skill->calc[0], {}, skill->id, lvl), seed_of(*fight.level, monster.unit), fight.quakes);
}

}  // namespace

// The actor's Blade Fury as its client shows it (cltdo 6, FUN_004f25a0): the server's blades go unseen and unheard, and the
// client counts and throws its own while the channel lasts. Its row is ClientCol: one ends on the first monster it reaches
// (FUN_004d30c0). ponytail: d2d's server test of who is reached stands in for that step's unit filter (0x72a350), not
// traced; a hostile player lets the client's blade through.
auto Fight::blade_sights(std::uint32_t now_ms) -> void {
    if (!level) return;
    const auto thrown_by_a_client = [this](const Missile& missile) {
        const auto* skill = game_data->skills.get(missile.skill);
        return skill && skill->clt_do_func == 6;
    };
    for (auto& missile : missiles) {
        if (!missile.visual_only || missile.caster != actor->id || !thrown_by_a_client(missile)) continue;
        for (const auto& monster : monsters) {
            if (!monster.targetable() || d2d::rules::friends(2, monster.align)) continue;
            if (!missile_struck(*level, missile, monster.unit.x, monster.unit.y, game_data->monsters.types[std::size_t(monster.type)].size)) continue;
            missile.dies = now_ms;
            break;
        }
    }
    for (auto& missile : pending)
        if (missile.caster == actor->id && !missile.visual_only && !missile.unseen && thrown_by_a_client(missile)) {
            missile.unseen = true;
            missile.sound = ++missile_sounds;              // and unheard
        }
    const auto* skill = game_data->skills.get(actor->channel);
    if (!skill || skill->clt_do_func != 6 || dead()) {
        actor->blade_count = 0;                            // cltst 8 starts it at 0 with the state off (FUN_004f2450)
        return;
    }
    const int lvl = skill_level ? skill_level(skill->id) : 1;
    auto& unit = actor->player;
    if (auto* blade = blade_throw({ *game_data, *level, pending, now_ms }, *skill, { unit.x, unit.y, lvl, unit.client_seed },
                                  subtile(actor->cast_x) - subtile(unit.x), subtile(actor->cast_y) - subtile(unit.y),
                                  calc(*skill, skill->prgcalc[0], lvl), actor->blade_count)) {
        blade->caster = actor->id;
        blade->skill = skill->id;
    }
}

auto Fight::lay_sight(const std::string& name, int lvl, float x, float y, std::uint32_t now_ms) -> Missile* {
    return level ? SightLayer{ *game_data, *level, pending, now_ms }.lay(name, lvl, x, y) : nullptr;
}

auto Fight::send_sight(Missile& made, int off_x, int off_y) -> void { SightLayer::send(made, off_x, off_y); }

auto Fight::sheds_blood(Monster& monster, int count, bool seldom, std::uint32_t now_ms) -> void {
    if (!level) return;
    auto& unit = monster.unit;
    blood_trail({ *game_data, *level, pending, now_ms }, { unit.x, unit.y, unit.facing.now, monster.npc.bleed, monster.mode == "GH", 0 }, count, seldom, seed_of(*level, unit));
}

// A monster's cast that started or landed this frame, on its client unit's seed (monster_shows.hpp).
auto Fight::monster_shows(Monster& monster, std::uint32_t now_ms) -> void {
    const auto landed = std::exchange(monster.landed, {});
    if (landed.skill >= 0) monster.unit.cast_light = 0;
    if (monster.breath_aim) breath_flames(*this, monster, landed.skill >= 0, now_ms);
    if (!level || (monster.skill_sound < 0 && landed.skill < 0)) return;
    const SightLayer sights{ *game_data, *level, missiles, now_ms };
    auto& unit = monster.unit;
    if (const auto* started = monster.skill_sound >= 0 ? game_data->skills.get(monster.skill_sound) : nullptr)
        monster_start_shows(sights, *started, { unit.x, unit.y, monster.skill_x, monster.skill_y, d2d::game::skill_level(*game_data, monster, started->id), unit.facing.now });
    const auto* done = landed.skill >= 0 ? game_data->skills.get(landed.skill) : nullptr;
    if (!done || client_breathes(*done)) return;
    const int lvl = d2d::game::skill_level(*game_data, monster, done->id);
    monster_do_shows(sights, *done, { landed.from_x, landed.from_y, landed.to_x, landed.to_y, lvl, unit.facing.now },
                     d2d::rules::eval_calc(game_data->skills, done->calc[0], {}, done->id, lvl), seed_of(*level, unit), quakes);
}

// The end of FUN_004c6140, FUN_004c5680: a started skill's cltmissile lights its caster, from 1 up to the row's Light,
// till its do (FUN_004c6680) or a player's next command (FUN_00461250).
auto Fight::cast_light(const d2d::rules::Skill& skill) const -> int {
    const auto thrown = game_data->missiles.find(skill.clt_missile);
    return thrown == game_data->missiles.end() ? 0 : std::clamp(thrown->second.light, 0, 18);
}

auto Fight::light_cast(UnitState& unit, const d2d::rules::Skill& skill) const -> void {
    unit.cast_light = cast_light(skill);
    if (unit.cast_light > 0) unit.cast_colour = game_data->missiles.at(skill.clt_missile).light_colour;
}

// A monster's next command (FUN_004aff60) leaves the light on, and so does a start whose cltmissile has none.
auto Fight::light_monster_cast(Monster& monster, const d2d::rules::Skill& skill) const -> void {
    const int light = cast_light(skill);
    if (light <= 0) return;
    light_cast(monster.unit, skill);
    if (++monster.unit.cast_lights == 0) monster.unit.cast_lights = 1;   // 0 is a unit that never had one
}

// A cast's start from (x, y) at (to_x, to_y).
auto Fight::start_sights(const d2d::rules::Skill& skill, int lvl, float x, float y, float to_x, float to_y, std::uint32_t now_ms) -> void {
    const int off_x = subtile(to_x) - subtile(x), off_y = subtile(to_y) - subtile(y);
    if (skill.clt_st_func == 18) {                       // FUN_004f34d0 -> FUN_004c5420, the curses: cursecast from the caster
        if (auto* flash = lay_sight(skill.clt_missile_abc[2], lvl, x, y, now_ms)) send_sight(*flash, off_x, off_y);
    } else if (skill.clt_st_func == 19) {                // FUN_004f3810 -> FUN_004f3680, Teeth and Bone Spear: bonecast two subtiles on
        const int apart = std::max(d2d::rules::ai_distance(off_x, off_y), 1);
        if (auto* flash = lay_sight(skill.clt_missile_abc[2], lvl, centre(subtile(x) + 2 * off_x / apart), centre(subtile(y) + 2 * off_y / apart), now_ms))
            send_sight(*flash, 5 * off_x, 5 * off_y);
    }
}

// Revive's start (cltst 24, FUN_004f4000): a light on the corpse by its MonStats2 SizeX, cltmissileb for 1, cltmissilec
// for 3, else cltmissilea.
auto Fight::revive_sight(const d2d::rules::Skill& skill, int lvl, const Monster& corpse, std::uint32_t now_ms) -> void {
    if (skill.clt_st_func != 24 || corpse.type < 0 || std::size_t(corpse.type) >= game_data->monsters.types.size()) return;
    const int size = game_data->monsters.types[std::size_t(corpse.type)].size;
    if (auto* light = lay_sight(skill.clt_missile_abc[size == 1 ? 1 : size == 3 ? 2 : 0], lvl, corpse.unit.x, corpse.unit.y, now_ms))
        light->dir = light->client_seed(64);
}

// A corpse goes up: Corpse Explosion's do 32 (FUN_004f3c80 -> FUN_004f3a60) by its MonStats2 small / large, Poison
// Explosion's do 33 (FUN_004f3e50 -> FUN_004f3ce0; its clouds are the server's, spot), the raises' do 31
// (FUN_004f38d0).
auto Fight::corpse_sights(const d2d::rules::Skill& skill, int lvl, const Monster& corpse, d2d::rules::Rng& seed, std::uint32_t now_ms) -> void {
    const auto& rows = skill.clt_missile_abc;
    const float x = corpse.unit.x, y = corpse.unit.y;
    const bool has_type = corpse.type >= 0 && std::size_t(corpse.type) < game_data->monsters.types.size();   // FUN_004f3a60 and FUN_004f3ce0 test it, FUN_004f38d0 not
    if (skill.clt_do_func == 31 || (skill.clt_do_func == 33 && has_type)) {
        if (auto* burst = lay_sight(rows[0], lvl, x, y, now_ms)) burst->dir = burst->client_seed(64);
        if (skill.clt_do_func == 33) lay_sight(rows[2], 2, x, y, now_ms);
        return;
    }
    if (skill.clt_do_func != 32 || !level || !has_type) return;
    const auto body = game_data->missiles.find(rows[0]);
    if (body == game_data->missiles.end()) return;
    const auto& kind = game_data->monsters.types[std::size_t(corpse.type)];
    static_cast<void>(seed(3)); static_cast<void>(seed(3));   // a target the scatter overwrites
    const SightLayer sights{ *game_data, *level, pending, now_ms };
    float gore_x = x, gore_y = y;
    if (kind.small) sights.scatter_gore(rows[0], lvl, gore_x, gore_y, 0, 1, seed);
    else if (kind.large) {
        sights.scatter_gore(rows[0], lvl, gore_x, gore_y, 3, 3, seed);
        sights.scatter_gore(body->second.sub, lvl, gore_x, gore_y, 2, 4, seed);
    } else {
        sights.scatter_gore(rows[0], lvl, gore_x, gore_y, 2, 2, seed);
        sights.scatter_gore(body->second.sub2, lvl, gore_x, gore_y, 1, 3, seed);
    }
    lay_sight(rows[1], lvl, x, y, now_ms);
    lay_sight(rows[2], 2, x, y, now_ms);
}

// The do of a skill at a point: the curses' ring (30, FUN_004f3530: cursecenter, laying cltmissilea out to the skill's
// aurarange - 3, at least 2) and Mind Blast's (8, FUN_004f2790: cltmissilea, laying cltmissileb out to it); client do 17
// lays them (client/missiles.cpp).
auto Fight::ring_sight(const d2d::rules::Skill& skill, int lvl, int range, float to_x, float to_y, std::uint32_t now_ms) -> void {
    const bool curse = skill.clt_do_func == 30;
    if (!curse && skill.clt_do_func != 8) return;
    const auto laid = game_data->missiles.find(skill.clt_missile_abc[curse ? 0 : 1]);
    if (laid == game_data->missiles.end()) return;
    if (auto* middle = lay_sight(curse ? "cursecenter" : skill.clt_missile_abc[0], lvl, centre(subtile(to_x)), centre(subtile(to_y)), now_ms)) {
        middle->sub = &laid->second;
        middle->clt_count[0] = curse ? std::max(range - 3, 2) : range;
    }
}

// Sacrifice's blood (34, FUN_004c9490): one of cltmissilea and the cltcalc1 rows from it by number, sent from the
// striker to a spot (0x6daea8 / 0x6dae88) behind it, by its facing as it walks, else any way.
auto Fight::blood_sight(const d2d::rules::Skill& skill, int lvl, const UnitState& unit, int kinds, d2d::rules::Rng& seed, std::uint32_t now_ms) -> void {
    static constexpr std::array<int, 8> kRoundX{ 0, -1, -2, -1, 0, 1, 2, 1 }, kRoundY{ 2, 1, 0, -1, -2, -1, 0, 1 };
    if (skill.clt_do_func != 34) return;
    const int behind = seed(8) + 4;                      // it stands as it strikes
    const auto way = std::size_t((behind - 1 + seed(3)) & 7);
    const auto first = game_data->missiles.find(skill.clt_missile_abc[0]);
    if (first == game_data->missiles.end()) return;
    const int number = first->second.id + (kinds > 0 ? seed(kinds) : 0);
    const auto row = std::ranges::find_if(game_data->missiles, [&](const auto& entry) { return entry.second.id == number; });
    if (row == game_data->missiles.end()) return;
    if (auto* blood = lay_sight(row->first, lvl, unit.x, unit.y, now_ms)) send_sight(*blood, kRoundX[way], kRoundY[way]);
}

// The caster's do (do_sounds): actor's, at its cast point or its corpse.
auto Fight::do_sights(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
    const int lvl = skill_level ? skill_level(skill.id) : 1;
    auto& seed = actor->player.client_seed;
    ring_sight(skill, lvl, calc(skill, skill.aurarange, lvl), actor->cast_x, actor->cast_y, now_ms);
    blood_sight(skill, lvl, actor->player, calc(skill, skill.clt_calc[0], lvl), seed, now_ms);
    if (skill.clt_do_func < 31 || skill.clt_do_func > 33) return;
    const int corpse = corpse_near(actor->cast_x, actor->cast_y, skill.srvstfunc);   // 0x4f3870: its start keeps the spot
    if (corpse >= 0) corpse_sights(skill, lvl, monsters[std::size_t(corpse)], seed, now_ms);
}

// A client frame of the actor's state functions (FUN_004c72f0), after what the frame laid.
// Sanctuary's gleams (States.txt sanctuary's cltactivefunc 86, FUN_004c97c0), a client frame while the aura is on out
// of town (it returns in one, FUN_0061ab00; the others here don't): r the aurarange at the level and r1 at level 1, r² / r1² / (rand(18) + 1) tries of rand(2r + 1) - r each
// way; one inside the circle stands two subtiles down each way from there.
auto Fight::sanctuary_gleams(std::uint32_t now_ms) -> void {
    if (level) show_laid(*this, *level, now_ms);
    blade_sights(now_ms);
    if (const auto* state = level && !dead() ? state_of("shiverarmor") : nullptr; state && now_ms < state->until)
        if (const auto* shiver = game_data->skills.get(state->skill))
            shiver_sparkle({ *game_data, *level, pending, now_ms }, *shiver, { actor->player.x, actor->player.y, state->level, actor->player.client_seed },
                           { calc(*shiver, shiver->clt_calc[0], state->level), calc(*shiver, shiver->clt_calc[1], state->level), calc(*shiver, shiver->clt_calc[2], state->level) }, actor->player.shiver_frames++);   // the skill's own count (FUN_006444a0)
    // The druid's vines' vine_beast (FUN_004f0f30), on the row the client keeps on each.
    constexpr int kVineAttack = 294;
    if (const auto* pods = level ? game_data->skills.get(kVineAttack) : nullptr)
        for (auto& pet : actor->pets) {
            const auto* summoned = game_data->skills.get(pet.skill);
            if (!summoned || summoned->aurastate != "vine_beast" || !pet.monster.alive()) continue;
            auto& unit = pet.monster.unit;
            vine_trail({ *game_data, *level, pending, now_ms }, *pods, { unit.x, unit.y, pet.level, seed_of(*level, unit) },
                       { pet.monster.mode, unit.facing.now, calc(*pods, pods->clt_calc[1], pet.level) }, pet.monster.vine_trail, missiles);
        }
    const auto* skill = actor->aura > 0 ? game_data->skills.get(actor->aura) : nullptr;
    if (!skill || skill->aurastate != "sanctuary" || !level || d2d::rules::level_ids::is_town(level->id) || dead()) return;
    const int lvl = skill_level ? skill_level(skill->id) : 1;
    const int reach = calc(*skill, skill->aurarange, lvl), first = calc(*skill, skill->aurarange, 1);
    if (reach <= 0 || first <= 0) return;
    auto& seed = actor->player.client_seed;
    const int tries = reach * reach / (first * first) / (seed(18) + 1);
    const int at_x = subtile(actor->player.x), at_y = subtile(actor->player.y);
    for (int tried = 0; tried < tries; ++tried) {
        const int off_x = seed(2 * reach + 1) - reach, off_y = seed(2 * reach + 1) - reach;
        if (off_x * off_x + off_y * off_y >= reach * reach) continue;
        if (auto* gleam = lay_sight(skill->clt_missile_abc[0], lvl, centre(at_x + off_x + 2), centre(at_y + off_y + 2), now_ms)) gleam->dir = seed(64);
    }
}

// FUN_004c72f0 (the client's player and monster steps) tests no town, so in one each side's state functions run too (Shiver
// Armor's ice, the vines' pods; sanctuary's own, FUN_004c97c0, returns there) and what they lay flies and ends, striking nothing.
auto Fight::town_sights(std::uint32_t now_ms) -> void {
    if (!level) return;
    Hero& acting = *actor;
    for (Hero* hero : heroes) {
        act_as(*hero);
        sanctuary_gleams(now_ms);
    }
    act_as(acting);
    const auto flying = flight_sounds(now_ms);
    std::vector<Foe> nobody;
    missiles_update(*level, missiles, nobody, spawning.game, now_ms,
        [&](float x, float y) { return missile_rooms(*game_data, *level, x, y, &spawning); },
        [](const Missile&) { return false; }, [](int /*owner*/) { return true; }, [](const Missile&) {});
    landing_sounds(flying, now_ms);
    join_pending(now_ms);
}

// A charge-up's release with two charges (client prg 9, FUN_004f29f0 -> FUN_004f28a0: Fists of Fire, Blades of Ice),
// whose server do 38 sends nothing: cltmissileb (FUN_004f21b0: the second charge's) at each of radius² tries of
// radius - rand(2 radius) inside the circle, on {the target's act subtile x, 666} (EDX at 0x4f2aa7).
auto Fight::release_sights(const d2d::rules::Skill& skill, int lvl, int radius, float x, float y, std::uint32_t now_ms) -> void {
    if (!level) return;
    d2d::rules::Rng scatter{ std::uint32_t(level->world_x * 5 + subtile(x)) };
    for (int tried = 0; tried < radius * radius; ++tried) {
        const auto [off_x, off_y] = d2d::rules::release_scatter_offset(scatter, radius);
        if (off_x * off_x + off_y * off_y <= radius * radius) lay_sight(skill.clt_missile_abc[1], lvl, centre(subtile(x) + off_x), centre(subtile(y) + off_y), now_ms);
    }
}

// A rock of Armageddon's (client prg 92, FUN_004f1d80) for the control the server drops at (x, y): cltmissilea and
// cltmissileb falling on it, cltcalc1 frames of cltcalc3 back across and cltcalc2 down each. The rock's own client
// hit 55 lays its explosion and its fire.
auto Fight::falling_rock(const d2d::rules::Skill& skill, int lvl, float x, float y, std::uint32_t now_ms) -> void {
    const int frames = calc(skill, skill.clt_calc[0], lvl), down = calc(skill, skill.clt_calc[1], lvl), across = calc(skill, skill.clt_calc[2], lvl);
    if (frames < 1 || down < 1 || across < 1) return;
    for (const std::size_t slot : { std::size_t(0), std::size_t(1) })
        if (auto* piece = lay_sight(skill.clt_missile_abc[slot], lvl, x, y, now_ms)) piece->motion = { { across * frames, 0, down * frames }, { -across, 0, -down } };
}

}  // namespace d2d::game
