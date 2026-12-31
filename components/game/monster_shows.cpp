// SPDX-License-Identifier: GPL-3.0-or-later
// tools/emu/client_shows.py runs game.exe's own; skill-functions.md has the tables.
#include "monster_shows.hpp"

#include "ai.hpp"
#include "level.hpp"

#include <level_ids.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

int subtile(float cells) { return int(std::floor(cells * 5)); }
float centre(int spot) { return (float(spot) + 0.5f) / 5; }

// cltst 44 (FUN_004e27c0): the meteor falling at the target, and the one it threw up with its two bursts.
void hell_meteor(const SightLayer& sights, const MonsterCast& cast) {
    static constexpr int kHeight = 5625, kFall = 25, kRise = 15, kHalfRate = 0x80;
    for (const char* const falling : { "hellmeteordown", "hellmeteorball" })
        if (auto* made = sights.lay(falling, cast.level, centre(cast.to_x), centre(cast.to_y))) made->motion = { { 0, 0, kHeight }, { 0, 0, -kFall } };
    for (const char* const rising : { "hellmeteorup", "hellmeteorball" })
        if (auto* made = sights.lay(rising, cast.level, cast.x, cast.y)) made->motion.velocity = { 0, 0, kRise };
    for (const char* const burst : { "hellmeteorlaunch2", "hellmeteorlaunch1" })
        if (auto* made = sights.lay(burst, cast.level, cast.x, cast.y)) made->anim_rate = kHalfRate;
}

// Its frames run `late` over, and it stays hidden and still till `late` under them are left (FUN_004d30c0's activate test).
void delay(const SightLayer& sights, Missile& made, int late) {
    const int frames = int(made.dies - made.born) / 40;
    made.born = sights.now_ms + std::uint32_t(2 * late) * 40;
    made.dies = sights.now_ms + std::uint32_t(frames + late) * 40;
}

// cltdo 76 (FUN_004f0830): cltmissileb every Param1 subtiles of the way there, each Param2 frames after the last, then cltmissilea.
void death_maul(const SightLayer& sights, const d2d::rules::Skill& skill, const MonsterCast& cast, int anim_rate) {
    const auto trail = sights.game_data.missiles.find(skill.clt_missile_abc[1]);
    if (trail == sights.game_data.missiles.end()) return;
    const int from_x = subtile(cast.x), from_y = subtile(cast.y), way_x = cast.to_x - from_x, way_y = cast.to_y - from_y;
    const int apart = std::max(d2d::rules::ai_distance(way_x, way_y), 1);
    const int step = std::max(trail->second.param1, 1), late = std::max(trail->second.param2, 1);
    const int part_x = step * (way_x * 100 / apart), part_y = step * (way_y * 100 / apart);
    int count = 0;
    for (int at = step; at < apart; at += step, ++count) {
        auto* made = sights.lay(trail->first, cast.level, centre(from_x + part_x * (count + 1) / 100), centre(from_y + part_y * (count + 1) / 100));
        if (!made) return;
        made->dir = cast.facing;
        delay(sights, *made, count * late);
    }
    if (auto* fingers = sights.lay(skill.clt_missile_abc[0], cast.level, centre(cast.to_x), centre(cast.to_y))) {
        if (anim_rate > 0) fingers->anim_rate = anim_rate;
        delay(sights, *fingers, count * late);
    }
}

// Sent at the target at its row's Vel plus a draw of `pace` (FUN_004cd540's flag 4), for `frames`, its picture's over those.
void breathe_out(Missile& made, const MonsterCast& cast, std::span<const int, 5> pace, int frames, d2d::rules::Rng& seed) {
    const int velocity = (made.info->vel + pace[seed.next() % 5]) << 8;
    SightLayer::send(made, cast.to_x - subtile(cast.x), cast.to_y - subtile(cast.y));
    if (const float length = std::hypot(made.velocity_x, made.velocity_y); length > 0) {
        const float share = missile_speed(velocity * 75 / 100) / length;
        made.velocity_x *= share; made.velocity_y *= share;
    }
    made.dies = made.born + std::uint32_t(frames) * 40;
    made.anim_rate = (made.info->anim_len << 8) / frames;
}

// FUN_004e14d0, a breath's flame: three in four unlit, a step of `pace` on its row's Vel, for calc1 frames or, under 1, Param2 - 1
// and its level; its picture's frames over those (FUN_004e1400).
void flame(const SightLayer& sights, const std::string& row, const MonsterCast& cast, int calc1, std::span<const int, 5> pace, d2d::rules::Rng& seed) {
    auto* made = sights.lay(row, cast.level, cast.x, cast.y);
    if (!made) return;
    if ((seed.next() & 3) != 0) made->light = 0;
    breathe_out(*made, cast, pace, std::clamp(calc1 < 1 ? made->info->param2 - 1 + cast.level : calc1, 1, 255), seed);
}

// cltdo 71 (FUN_004efdf0): one of cltmissilea or, one in two, cltmissileb, lit, for its Param2 + cltcalc2 frames, from
// cltcalc1 pixels over the caster's height to as far under the ground.
void imp_flame(const SightLayer& sights, const d2d::rules::Skill& skill, const MonsterCast& cast, std::span<const int, 5> pace, d2d::rules::Rng& seed) {
    const auto calc = [&](std::size_t slot) { return d2d::rules::eval_calc(sights.game_data.skills, skill.clt_calc[slot], {}, skill.id, cast.level); };
    const bool other = !skill.clt_missile_abc[1].empty() && (seed.next() & 1) != 0;
    auto* made = sights.lay(skill.clt_missile_abc[other ? 1 : 0], cast.level, cast.x, cast.y);
    if (!made) return;
    const int height = calc(0) + cast.height, frames = std::max(calc(1) + made->info->param2, 1);
    breathe_out(*made, cast, pace, frames, seed);
    made->motion = { { 0, 0, height }, { 0, 0, -2 * height / frames } };
}

}  // namespace

// FUN_004cd540 for a sight standing at (x, y).
Missile* SightLayer::lay(const std::string& row, int lvl, float x, float y) const {
    const auto found = row.empty() ? game_data.missiles.end() : game_data.missiles.find(row);
    if (found == game_data.missiles.end()) return nullptr;
    auto& made = laid.emplace_back();
    made.info = &found->second;
    made.x = x; made.y = y;
    made.born = now_ms;
    made.dies = now_ms + std::uint32_t(std::max(d2d::rules::missile_range(found->second.range, found->second.lev_range, lvl), 1)) * 40;
    made.level = lvl;
    made.visual_only = true;
    made.client_seed = client_unit_seed(level, room_of(level, x, y));
    made.client_seeded = true;
    return &made;
}

void SightLayer::send(Missile& made, int off_x, int off_y) {
    const float length = std::hypot(float(off_x), float(off_y));
    if (length == 0) return;
    const float speed = missile_speed(*made.info, made.level);
    made.velocity_x = float(off_x) / length * speed; made.velocity_y = float(off_y) / length * speed;
    made.dir = missile_facing(made.x, made.y, float(off_x), float(off_y));
    made.aim_at = offset_target(made.x, made.y, off_x, off_y);
}

// FUN_004c7480: each a roll within `spread` subtiles off (x, y) and sent sixteen on along a diagonal, the first the seed's
// pick, the next the one after. (x, y) comes out where the last lies: the request block it writes is the next call's.
void SightLayer::scatter_gore(const std::string& row, int lvl, float& x, float& y, int spread, int count, d2d::rules::Rng& seed) const {
    static constexpr std::array<std::pair<int, int>, 4> kDiagonal{ { { -16, -16 }, { -16, 16 }, { 16, 16 }, { 16, -16 } } };
    std::uint32_t way = seed.next() & 3;
    const int from_x = subtile(x), from_y = subtile(y);
    for (int made = 0; made < count; ++made) {
        const auto [off_x, off_y] = kDiagonal[way];
        way = (way + 1) & 3;
        x = centre(from_x + seed(2 * spread) - spread);
        y = centre(from_y + seed(2 * spread) - spread);
        if (auto* gore = lay(row, lvl, x, y)) {
            send(*gore, off_x, off_y);
            gore->dir = int(way) * 16;                       // the callback 0x4c7470, on the next one's index
        }
    }
}

// FUN_004af890: each drop on the first subtile round it that's clear of walls, from the one its seed and its facing pick.
void blood_trail(const SightLayer& sights, const Bleeder& bleeder, int count, bool seldom, d2d::rules::Rng& seed) {
    static constexpr std::array<int, 8> kRoundX{ 0, -1, -2, -1, 0, 1, 2, 1 }, kRoundY{ 2, 1, 0, -1, -2, -1, 0, 1 };
    static constexpr std::array<const char*, 4> kBlood{ "blood1", "blood2", "bigblood1", "bigblood2" };
    if (seldom && seed.next() % 25 != 0) return;
    if (bleeder.struck && seed.next() % 3 != 0) return;
    if (bleeder.bleed <= 0) return;
    const int at_x = subtile(bleeder.x), at_y = subtile(bleeder.y);
    for (int drop = 0; drop < (bleeder.extra != 0 ? bleeder.extra : count); ++drop) {
        const std::uint32_t roll = seed.next();
        const auto from = std::size_t((bleeder.moves ? roll % 7 + std::uint32_t(bleeder.facing >> 3) - 3 : roll) & 7);
        std::size_t tried = 0;
        while (tried < 7 && sights.level.blocked(centre(at_x + kRoundX[(from + tried) & 7]), centre(at_y + kRoundY[(from + tried) & 7]), 1)) ++tried;
        if (tried == 7) return;
        const auto spot = (from + tried) & 7;
        const auto row = std::size_t(seed(2 * bleeder.bleed));
        const auto onward = std::size_t(bleeder.facing >> 3 & 7);
        if (auto* made = sights.lay(kBlood[std::min(row, kBlood.size() - 1)], 1, centre(at_x + kRoundX[spot]), centre(at_y + kRoundY[spot])))
            SightLayer::send(*made, kRoundX[onward], kRoundY[onward]);   // sent nowhere: on by its facing (FUN_004c51e0)
    }
}

bool client_breathes(const d2d::rules::Skill& skill) { return skill.clt_do_func == 54 || skill.clt_do_func == 56 || skill.clt_do_func == 71; }
bool client_lays_its_own(const d2d::rules::Skill& skill) { return skill.clt_st_func == 44 || skill.clt_do_func == 76 || client_breathes(skill); }

void monster_start_shows(const SightLayer& sights, const d2d::rules::Skill& skill, const MonsterCast& cast) {
    const auto& rows = skill.clt_missile_abc;
    switch (skill.clt_st_func) {
        case 32: {                                           // FUN_004e0a40 (MagottUp): the earth it throws up, Act II's cltmissileb
            const bool sand = d2d::rules::level_ids::act_of(sights.level.id) == 1 && !rows[1].empty();
            static_cast<void>(sights.lay(rows[sand ? 1 : 0], cast.level, cast.x, cast.y));
            break;
        }
        case 44: hell_meteor(sights, cast); break;
        case 48: static_cast<void>(sights.lay(rows[0], cast.level, cast.x, cast.y)); break;                          // FUN_004f0350: where it leaves
        case 49: if (auto* made = sights.lay(rows[0], cast.level, cast.x, cast.y)) made->dir = cast.facing; break;   // FUN_004f0590; its vines are the server's
        default: break;
    }
}

void monster_do_shows(const SightLayer& sights, const d2d::rules::Skill& skill, const MonsterCast& cast, int calc1, d2d::rules::Rng& seed,
                      std::vector<d2d::rules::Quake>& quakes) {
    static constexpr std::array kBreathPace{ -2, -1, 0, 1, 2 }, kLightPace{ -1, -3, -2, -1, 0 };   // 0x6dbaa0, 0x6dbb38
    const auto& rows = skill.clt_missile_abc;
    switch (skill.clt_do_func) {
        case 54:                                             // FUN_004e1620 (Fetish Inferno): two, each cltmissilea or, one in two, a cltmissileb
            for (int made = 0; made < 2; ++made) {
                const bool other = !rows[1].empty() && (seed.next() & 1) != 0;
                flame(sights, rows[other ? 1 : 0], cast, calc1, kBreathPace, seed);
            }
            break;
        case 56: flame(sights, rows[0], cast, calc1, kLightPace, seed); break;                                       // FUN_004e1a20 (DiabLight)
        case 63: {                                           // FUN_004e2530 (RegurgitatorEat)
            float gore_x = cast.x, gore_y = cast.y;
            sights.scatter_gore(rows[0], cast.level, gore_x, gore_y, 2, 1, seed);
            sights.scatter_gore(rows[1], cast.level, gore_x, gore_y, 4, 5, seed);
            break;
        }
        // ponytail: from its feet. FUN_004efdf0 adds the caster's own height (FUN_004da150), an imp's on its mount (do 74
        // below); MonsterCast's stays 0.
        case 71: imp_flame(sights, skill, cast, kBreathPace, seed); break;
        case 73: static_cast<void>(sights.lay(rows[1], 1, cast.x, cast.y)); break;                                   // 0x4f03c0
        // ponytail: not lifted onto its mount. FUN_004f0430 takes the mount's S7 cel offset in the frame it shows (FUN_004706e0,
        // layer 0xe) as the motion record's (x, 0, -y). Missing: the mount's id in MonsterCast (fight/client_casts.cpp) and
        // the drawer reading that cel for this sight, as world_view's ball_place does for a catapult's ball.
        case 74: static_cast<void>(sights.lay(rows[1], 1, centre(cast.to_x), centre(cast.to_y))); break;
        case 75: quakes.push_back({ 8, 200, 800, 600 }); break;                                                      // FUN_004f0710
        case 76: death_maul(sights, skill, cast, calc1); break;
        case 79: static_cast<void>(sights.lay(rows[0], cast.level, centre(cast.to_x), centre(cast.to_y))); break;    // FUN_004f0e30 (fenris rage): the corpse
        default: break;
    }
}

}  // namespace d2d::game
