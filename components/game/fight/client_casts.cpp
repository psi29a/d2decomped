// SPDX-License-Identifier: GPL-3.0-or-later
// What only a client shows of a cast: the missiles its cltstfunc lays as it starts (table 0x727a90, FUN_004c6140) and
// its cltdofunc on the action frame (table 0x727ba8, FUN_004c6680), where the server's own functions send none.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "gamedata.hpp"
#include "level.hpp"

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
#include <string>
#include <utility>

namespace d2d::game {

namespace {

int subtile(float cells) { return int(std::floor(cells * 5)); }
float centre(int spot) { return (float(spot) + 0.5f) / 5; }

}  // namespace

// FUN_004cd540 for a sight standing at (x, y) at `lvl`: none for a row that isn't there.
auto Fight::lay_sight(const std::string& name, int lvl, float x, float y, std::uint32_t now_ms) -> Missile* {
    const auto found = name.empty() ? game_data->missiles.end() : game_data->missiles.find(name);
    if (found == game_data->missiles.end() || !level) return nullptr;
    auto& made = pending.emplace_back();
    made.info = &found->second;
    made.x = x; made.y = y;
    made.born = now_ms;
    made.dies = now_ms + std::uint32_t(std::max(d2d::rules::missile_range(found->second.range, found->second.lev_range, lvl), 1)) * 40;
    made.level = lvl;
    made.visual_only = true;
    made.client_seed = client_unit_seed(*level, room_of(*level, x, y));
    made.client_seeded = true;
    return &made;
}

// ... and sent `off` subtiles on (nothing for a row with no velocity: it stands, facing that way).
auto Fight::send_sight(Missile& made, int off_x, int off_y) -> void {
    const float length = std::hypot(float(off_x), float(off_y));
    if (length == 0) return;
    const float speed = missile_speed(*made.info, made.level);
    made.velocity_x = float(off_x) / length * speed; made.velocity_y = float(off_y) / length * speed;
    made.dir = missile_facing(made.x, made.y, float(off_x), float(off_y));
    made.aim_at = offset_target(made.x, made.y, off_x, off_y);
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
    if (skill.clt_st_func != 24 || corpse.type < 0) return;
    const int size = game_data->monsters.types[std::size_t(corpse.type)].size;
    if (auto* light = lay_sight(skill.clt_missile_abc[size == 1 ? 1 : size == 3 ? 2 : 0], lvl, corpse.unit.x, corpse.unit.y, now_ms))
        light->dir = light->client_seed(64);
}

// FUN_004c7480: `count` of `name` round (x, y), each a roll within `spread` subtiles off it and sent sixteen on along a
// diagonal, the first the seed's pick, the next the one after. (x, y) comes out where the last one lies: the request
// block it writes is the next call's.
auto Fight::scatter_gore(const std::string& name, int lvl, float& x, float& y, int spread, int count, d2d::rules::Rng& seed, std::uint32_t now_ms) -> void {
    static constexpr std::array<std::pair<int, int>, 4> kDiagonal{ { { -16, -16 }, { -16, 16 }, { 16, 16 }, { 16, -16 } } };
    std::uint32_t way = seed.next() & 3;
    const int from_x = subtile(x), from_y = subtile(y);
    for (int made = 0; made < count; ++made) {
        const auto [off_x, off_y] = kDiagonal[way];
        way = (way + 1) & 3;
        x = centre(from_x + seed(2 * spread) - spread);
        y = centre(from_y + seed(2 * spread) - spread);
        if (auto* gore = lay_sight(name, lvl, x, y, now_ms)) {
            send_sight(*gore, off_x, off_y);
            gore->dir = int(way) * 16;                   // the callback 0x4c7470, on the next one's index
        }
    }
}

// A corpse goes up: Corpse Explosion's do 32 (FUN_004f3c80 -> FUN_004f3a60) by its MonStats2 small / large, Poison
// Explosion's do 33 (FUN_004f3e50 -> FUN_004f3ce0; its clouds are the server's, spot), the raises' do 31
// (FUN_004f38d0).
auto Fight::corpse_sights(const d2d::rules::Skill& skill, int lvl, const Monster& corpse, d2d::rules::Rng& seed, std::uint32_t now_ms) -> void {
    const auto& rows = skill.clt_missile_abc;
    const float x = corpse.unit.x, y = corpse.unit.y;
    if (skill.clt_do_func == 31 || skill.clt_do_func == 33) {
        if (auto* burst = lay_sight(rows[0], lvl, x, y, now_ms)) burst->dir = burst->client_seed(64);
        if (skill.clt_do_func == 33) lay_sight(rows[2], 2, x, y, now_ms);
        return;
    }
    if (skill.clt_do_func != 32 || corpse.type < 0) return;
    const auto body = game_data->missiles.find(rows[0]);
    if (body == game_data->missiles.end()) return;
    const auto& kind = game_data->monsters.types[std::size_t(corpse.type)];
    static_cast<void>(seed(3)); static_cast<void>(seed(3));   // a target the scatter overwrites
    float gore_x = x, gore_y = y;
    if (kind.small) scatter_gore(rows[0], lvl, gore_x, gore_y, 0, 1, seed, now_ms);
    else if (kind.large) {
        scatter_gore(rows[0], lvl, gore_x, gore_y, 3, 3, seed, now_ms);
        scatter_gore(body->second.sub, lvl, gore_x, gore_y, 2, 4, seed, now_ms);
    } else {
        scatter_gore(rows[0], lvl, gore_x, gore_y, 2, 2, seed, now_ms);
        scatter_gore(body->second.sub2, lvl, gore_x, gore_y, 1, 3, seed, now_ms);
    }
    lay_sight(rows[1], lvl, x, y, now_ms);
    lay_sight(rows[2], 2, x, y, now_ms);
}

// The do of a skill at a point: the curses' ring (30, FUN_004f3530: cursecenter, laying cltmissilea out to the skill's
// aurarange - 3, at least 2) and Mind Blast's (8, FUN_004f2790: cltmissilea, laying cltmissileb out to it); client do 17
// lays them (client_missiles.cpp).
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

// Sanctuary's gleams (States.txt sanctuary's cltactivefunc 86, FUN_004c97c0), a client frame while the aura is on out
// of town: r the aurarange at the level and r1 at level 1, r² / r1² / (rand(18) + 1) tries of rand(2r + 1) - r each
// way; one inside the circle stands two subtiles down each way from there.
auto Fight::sanctuary_gleams(std::uint32_t now_ms) -> void {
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
