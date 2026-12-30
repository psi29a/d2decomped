// SPDX-License-Identifier: GPL-3.0-or-later
// A missile's flight and the frame's missile update (missile_fly,
// missiles_update): templates on their callbacks, kept out of ai.hpp so an
// edit here recompiles only what flies missiles (fight/tick.cpp, its tests).
#pragma once

#include "ai.hpp"
#include "client_missiles.hpp"
#include "level.hpp"

#include <combat.hpp>
#include <level_ids.hpp>
#include <missile_hits.hpp>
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
#include <optional>
#include <span>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::game {

// One frame of a moving missile's flight (FUN_005ae1f0's move): launched
// on its first, re-aimed at `retarget` when set (FUN_00649970 -> FUN_006492f0:
// the path's one point that unit's subtile, the fine position kept,
// FUN_0064fe40 -> FUN_0064fc60 from it to the point's centre, the room
// followed once the point is outside it; none over 99 subtiles off). Nothing
// moves a flying missile by hand (Blessed Hammer flies its route,
// rules::hammer_route). Its subtiles are the act's; `blocked` tests the 0x04 bit, and a
// subtile off its rooms reads 0x27 (blocked). False: the flight is over (a
// wall, or off its rooms).
template <class Reach>
bool missile_fly(const Level& level, Missile& missile, Reach&& reach) {
    const int origin_x = level.world_x * 5, origin_y = level.world_y * 5;
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    if (!missile.launched) {
        const int from_x = origin_x + subtile(missile.x), from_y = origin_y + subtile(missile.y);
        const int path_velocity = int(std::lround(std::hypot(missile.velocity_x, missile.velocity_y) * 4096 / 5));
        // MaxVel << 8 and Accel go on the path as the missile is made (FUN_0059fa30 / FUN_004cd540 -> FUN_006486d0, FUN_00648700).
        const int max_velocity = missile.info ? missile.info->max_vel << 8 : path_velocity, accel = missile.info ? missile.info->accel : 0;
        if (const auto turned = std::exchange(missile.retarget, std::nullopt)) missile.aim_at = turned;   // a turn on its first frame (FUN_00649970)
        const bool aimed = missile.aim_at.has_value();
        int to_x = aimed ? origin_x + subtile(missile.aim_at->first) : from_x, to_y = aimed ? origin_y + subtile(missile.aim_at->second) : from_y;
        if (to_x == from_x && to_y == from_y) { ++to_x; ++to_y; }   // FUN_0059fa30: target = start moves + (1, 1)
        missile.flight = d2d::rules::MissileFlight::launch(from_x, from_y, to_x, to_y, path_velocity, max_velocity, accel);
        if (!missile.route.empty()) missile.flight.points = missile.route;
        if (missile.bolt >= 0 && aimed) {                    // FUN_005c9290 / FUN_005cd110: 77 frames at most, its wiggle
            missile.dies = std::min(missile.dies, missile.born + 77 * 40);
            d2d::rules::Rng seed{ std::uint32_t(to_x + missile.bolt) };
            if (!missile.wall_maker || seed.next() % 100 >= 20)
                missile.flight.points = d2d::rules::wiggle_points(from_x, from_y, to_x, to_y, int(missile.dies - missile.born) / 40, seed);
        }
        missile.rooms = reach(missile.x, missile.y);
        const auto& room = missile.rooms.empty() ? std::array<int, 4>{} : missile.rooms.front();
        missile.follow = to_x < room[0] || to_y < room[1] || to_x >= room[0] + room[2] || to_y >= room[1] + room[3];   // FUN_006492f0: path flag 1 when the target lies outside the room
        missile.launched = true;
    } else if (const auto retarget = std::exchange(missile.retarget, std::nullopt)) {
        const int to_x = origin_x + subtile(retarget->first), to_y = origin_y + subtile(retarget->second);
        const int at_x = missile.flight.subtile_x(), at_y = missile.flight.subtile_y();
        if (std::abs(to_x - at_x) <= 99 && std::abs(to_y - at_y) <= 99 && to_x != 0 && to_y != 0) {
            std::tie(missile.flight.aim_x, missile.flight.aim_y) = d2d::rules::missile_aim(missile.flight.x, missile.flight.y, (std::uint32_t(to_x) << 16) + 0x8000, (std::uint32_t(to_y) << 16) + 0x8000);
            const auto& room = missile.rooms.empty() ? std::array<int, 4>{} : missile.rooms.front();
            if (to_x < room[0] || to_y < room[1] || to_x >= room[0] + room[2] || to_y >= room[1] + room[3]) missile.follow = true;   // path flag 1
        }
    }
    const auto inside = [](const std::array<int, 4>& rect, int x, int y) { return x >= rect[0] && y >= rect[1] && x < rect[0] + rect[2] && y < rect[1] + rect[3]; };
    // FUN_00463740 reads the room's near list as it is now: a room come up since the list
    // was taken holds its room1, so a miss asks the list again, round its own room.
    const auto reached = [&](int x, int y) {
        const auto in_list = [&] { return std::ranges::any_of(missile.rooms, [&](const auto& rect) { return inside(rect, x, y); }); };
        if (missile.rooms.empty() || in_list()) return true;
        const auto& own = missile.rooms.front();
        missile.rooms = reach((float(own[0] + own[2] / 2 - origin_x) + 0.5f) / 5, (float(own[1] + own[3] / 2 - origin_y) + 0.5f) / 5);
        return missile.rooms.empty() || in_list();
    };
    // FUN_00463740 for a Size 3 rect's rooms (FUN_0064ceb0, rules::missile_rect_off): the missile's own room asks
    // its kept list, any other the near list of that room (missile_rooms round its centre). Each step's end, and
    // the last free point a wall stops it on, must be in its rooms (FUN_0064fb90: `reached`); a Size 3 rect can
    // pass where its centre isn't, whichever level holds that room (missile_rooms). tools/emu/missiles.py --size3.
    const auto holding = [&](const std::array<int, 4>& room, int x, int y) -> std::optional<std::array<int, 4>> {
        if (inside(room, x, y)) return room;
        const auto first_holding = [&](const std::vector<std::array<int, 4>>& rects) -> std::optional<std::array<int, 4>> {
            const auto found = std::ranges::find_if(rects, [&](const auto& rect) { return inside(rect, x, y); });
            if (found == rects.end()) return std::nullopt;
            return *found;
        };
        if (room == missile.rooms.front()) return reached(x, y) ? first_holding(missile.rooms) : std::nullopt;
        return first_holding(reach((float(room[0] + room[2] / 2 - origin_x) + 0.5f) / 5, (float(room[1] + room[3] / 2 - origin_y) + 0.5f) / 5));
    };
    const int size = missile.info ? missile.info->size : 1;
    const auto wall_cells = d2d::rules::missile_wall_cells(size);
    const auto off_rooms = [&](int x, int y) {
        if (size != 3) return std::ranges::any_of(wall_cells, [&](const std::pair<int, int>& cell) { return !reached(x + cell.first, y + cell.second); });
        return !missile.rooms.empty() && d2d::rules::missile_rect_off(missile.rooms.front(), x - 1, y - 1, x + 1, y + 1, holding);
    };
    bool flying = missile.flight.step([&](int x, int y) {
        return off_rooms(x, y) || std::ranges::any_of(wall_cells, [&](const std::pair<int, int>& cell) {
            return level.blocked((float(x + cell.first - origin_x) + 0.5f) / 5, (float(y + cell.second - origin_y) + 0.5f) / 5, 0x04);
        });
    }, reached);
    missile.x = float((double(missile.flight.x) / 65536 - origin_x) / 5);
    missile.y = float((double(missile.flight.y) / 65536 - origin_y) / 5);
    const int at_x = missile.flight.subtile_x(), at_y = missile.flight.subtile_y();
    if (flying && missile.follow && !missile.rooms.empty() && !inside(missile.rooms.front(), at_x, at_y)) {   // FUN_0064fad0
        if (reached(at_x, at_y)) missile.rooms = reach(missile.x, missile.y);
        else flying = missile.flight.stop();
    }
    return flying;
}

// Missiles fly (missile_fly; FUN_005ae1f0): a frame's move, then its
// range, then, from its Activate'th frame, a foe whose footprint holds a
// subtile it entered (rolling its to-hit) spends it either way
// (CollideKill), as does the missile barrier (0x04) or its rooms' end.
// `reach`: missile_rooms for (x, y) cells.
// A standing missile (no velocity) strikes from its own subtile
// (standing_struck). Its physical carries the owner's at SrcDamage / 128
// (monster_shot_phys).
// Flat on the ground: Missiles.txt Xoffset / Yoffset / Zoffset (row +0xa2 /
// +0xa4 / +0xa6) only shift the drawn sprite (the client's FUN_004dc7b0,
// unit type 3); no server code reads them, so a flight and its hits have
// no height.
// A friendly one asks `hits_monster` (true: it struck one, spent), and
// `flight_over` when its flight ends (FUN_00554ca0 gives 2: FUN_005adf10(0,
// 1), its hit with no unit); a monster's hit spawn goes off there too.
// `owner_seed`: a monster owner's unit seed by its id when it isn't among the foes (nullptr none).
// `leech`: hit 31 (firehead) hands its owner, by id, the roll (256ths) its life takes (rules::leech_life).
// `heal`: hit 43 (healing vortex) on the foe it struck, with the missile and its seed: the unit's
// life goes up by rules::vortex_heal of Missile::heal, and the draw is on that seed.
// `view`: the one screen its client shows, a blood splash's (ClientMissiles::view); null, its Range runs out.
// `undrawn`: a client hit 34 (mephistodonotdraw's end) on its owner, by id: that unit no longer drawn.
// `skills`: Skills.txt, for the hits that read the missile's skill as they go off (4, 13); null, they read none.
struct NoOwnerSeed { d2d::rules::Rng* operator()(int /*owner*/) const { return nullptr; } };
struct NoLeech { void operator()(int /*owner*/, int /*rolled*/) const {} };
struct NoHeal { void operator()(const Foe& /*foe*/, const Missile& /*missile*/, d2d::rules::Rng& /*seed*/) const {} };
struct NoUndrawn { void operator()(int /*owner*/) const {} };
template <class Reach, class HitsMonster, class OwnerAlive, class FlightOver, class OwnerSeed = NoOwnerSeed, class Leech = NoLeech, class Heal = NoHeal,
          class Undrawn = NoUndrawn>
void missiles_update(const Level& level, std::vector<Missile>& ms_, std::span<Foe> foes, d2d::rules::Rng& game_seed,
                     std::uint32_t now_ms, Reach&& reach, HitsMonster&& hits_monster, OwnerAlive&& owner_alive, FlightOver&& flight_over,
                     OwnerSeed&& owner_seed = {}, Leech&& leech = {}, Heal&& heal = {}, Undrawn&& undrawn = {},
                     std::vector<d2d::rules::Quake>* quakes = nullptr, const ClientView* view = nullptr,
                     const d2d::rules::SkillTables* skills = nullptr) {
    std::vector<Missile> laid;
    std::vector<int> unseen_owners;
    const ClientMissiles client{ level, now_ms, laid, unseen_owners, &ms_, quakes, view };
    const int frame = int(now_ms / 40);
    // FUN_005a8730, its unit filter: with an owner (EDI), only a unit hostile to it (FUN_00554200)
    // unless the row has CollideFriend (+0x187); never the owner itself (FUN_00554200 returns 0
    // when both are one unit, a pet's owner standing for it). The foes past the
    // players' side are the monsters, with their alignments (Fight::world's monster_foes).
    const auto hostile = [](const Missile& missile, const Foe& foe) {
        if (missile.owner < 0) return true;
        if (foe.monster && foe.monster->id == missile.owner) return false;
        return (missile.info && missile.info->collide_friend) || !d2d::rules::friends(missile.owner_align, foe.monster ? foe.monster->align : 2);
    };
    // FUN_005a8c70 -> FUN_005a8910: the missile's own element (its EType's stat pair, here its src's El row) in
    // 256ths, min + rand(max - min) on its seed (+0x20), none unless both are over 0.
    const auto element_roll = [&](Missile& missile) {
        const auto& element = missile.src.elements[0];
        auto& own = missile_seed(missile, game_seed);
        const int low = element.min << 8, high = element.max << 8;
        return low > 0 && high > 0 ? low + int(own(high - low)) : 0;
    };
    // A missile's owner's unit seed, nullptr with no owner left.
    const auto unit_seed = [&](const Missile& missile) -> d2d::rules::Rng* {
        const auto owner_foe = std::ranges::find_if(foes, [&](const Foe& other) { return other.monster && other.monster->id == missile.owner; });
        return owner_foe != foes.end() && owner_foe->seed ? owner_foe->seed
               : missile.owner_unit_seed                  ? missile.owner_unit_seed.get()
                                                          : owner_seed(missile.owner);
    };
    // A monster's hit 1 (FUN_005a9a70: impfireball, vampirefireball, desertfireball), on the unit it struck or
    // where its flight ended: its record rolled once (element_roll) with ResultFlags OR-ed in (row +0xac), handed
    // to each unit the walk finds (FUN_0056bad0, filter 0x8583: the owner's foes) within the radius of the
    // missile's subtile (rules::area_reach). Each takes the sink's (FUN_0056b9c0): ResultFlags 0 nothing at all
    // (catapult cold ball: bugs.md); else the avoid / evade (FUN_0057dfb0, can-block 0) and, with none, the
    // record (FUN_0057c6c0) through blast_damage. tools/emu/monster_hits.py, test_missile_hit_rules. The filter's
    // 0x100 takes no unit in a town room (rules::kNotInTown, FUN_0061ab00): the foes all stand in the missile's level.
    const auto area_hit = [&](Missile& missile, int cold_length = 0) {
        if (!missile.info || !missile.area_radius || missile.owner < 0 || missile.visual_only) return;
        if (d2d::rules::level_ids::is_town(level.id)) { missile.area_radius.reset(); return; }
        const int radius = *std::exchange(missile.area_radius, std::nullopt);   // once: a unit's hit or its flight's end
        // Hit 24's record (FUN_005a9bf0 -> FUN_005a89a0) has its physical too, rolled before the element; hit 1's, none.
        const auto physical_roll = [&] {
            const int low = missile.src.a2_min << 8, high = missile.src.a2_max << 8;
            return low > 0 && high > 0 ? low + int(missile_seed(missile, game_seed)(high - low)) : 0;
        };
        const int physical = missile.info->hit_func == 14 || missile.info->hit_func == 24 || missile.info->hit_func == 56 ? physical_roll() : 0;
        const int rolled = element_roll(missile);
        const int flags = missile.info->result_flags;
        if (!d2d::rules::area_hit_rolls(flags)) return;
        const auto& element = missile.src.elements[0];
        const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
        for (auto& foe : foes) {
            if (!foe.alive || !hostile(missile, foe)
                || !d2d::rules::area_reach(int(std::floor(foe.x * 5)) - at_x, int(std::floor(foe.y * 5)) - at_y, radius)) continue;
            const auto defended = d2d::rules::defender_rolls(foe.fighter, foe.motion(), true, false, foe.seed ? *foe.seed : game_seed);
            auto* const owner_unit = unit_seed(missile);
            const int scale = owner_unit && d2d::rules::monster_crit(missile.src.crit, *owner_unit) ? 2 : 1;
            d2d::rules::Taken taken;
            if (d2d::rules::area_hit_lands(flags, defended.any()))
                taken = d2d::rules::blast_damage(foe.fighter, physical * scale, element.type, rolled * scale,
                                                 element.type != 2 ? 0 : cold_length > 0 ? cold_length : element.dur, missile.src.prime_evil);
            taken.blocked = defended.blocked;
            taken.dodged = defended.dodged;
            foe.take(taken, missile.owner);
            if (!taken.hit) continue;
            foe.shot_by.push_back(missile.owner);
            foe.struck_by(missile.info->hit_class, scale == 2);
        }
    };
    static constexpr int kWentOff = -1000000;         // in `struck`: a once-only hit has gone off
    // Hit 13 (FUN_005aa8b0: the glacial spikes and the hell meteor), on the unit it struck or where its flight
    // ended, once: its record (FUN_005a8c70, the element alone) walked over sHitPar1 subtiles (under 1, its
    // skill's aurarangecalc, at least 1); sHitPar2 frames (under 1, its auralencalc, no floor) over the
    // record's length when over 0 (FUN_005a8f20: the cold ones; a fire record takes none). FUN_0056bad0
    // returns 1 whatever it walked, so this returns 1: no blow of the missile's own. With no skill, nothing.
    // tools/emu/monster_hit_rest.py. The calcs have no unit env, as the casts' others.
    const auto spike_burst = [&](Missile& missile) {
        if (!skills || !missile.info || missile.info->hit_func != 13 || missile.owner < 0 || missile.friendly || missile.visual_only) return;
        const auto* skill = skills->get(missile.skill);
        if (!skill || std::ranges::contains(*missile.struck, kWentOff)) return;
        missile.struck->push_back(kWentOff);
        const auto calc = [&](const d2d::rules::Calc& expr) { return d2d::rules::eval_calc(*skills, expr, {}, skill->id, missile.level); };
        missile.area_radius = missile.info->hit_par1 > 0 ? missile.info->hit_par1 : std::max(calc(skill->aurarange), 1);
        area_hit(missile, missile.info->hit_par2 > 0 ? missile.info->hit_par2 : calc(skill->auralen));
    };
    // Hit 4 (FUN_005b07a0: the archers' exploding and freezing arrows), on the unit it struck or where its
    // flight ended, once: HitSubMissile1 where it is, with its skill and level. The hit returns 3, so the
    // arrow's own blow is dealt and it ends. The sub's record is FUN_0064b860's: a MissileSkill row
    // (explodingarrowexp2, freezingarrowexp3) carries the arrow's skill's element (MonExplodingArrow's),
    // and its own hit 1 goes off a frame on as its Range ends. tools/emu/monster_hit_rest.py.
    const auto arrow_burst = [&](Missile& missile) {
        const auto* sub = missile.info && missile.info->hit_func == 4 ? missile.info->hit_sub_info : nullptr;
        if (!sub || missile.owner < 0 || missile.friendly || missile.visual_only) return;
        if (std::ranges::contains(*missile.struck, kWentOff)) return;
        missile.struck->push_back(kWentOff);
        Missile blast = missile_from(missile, *sub, missile.x, missile.y, 0, 0, now_ms);
        blast.skill = missile.skill;
        blast.unseen = true;                             // the client's explosion is its own (the arrow's ExplosionMissile)
        const auto* skill = skills ? skills->get(missile.skill) : nullptr;
        if (skill && sub->missile_skill)
            blast.src = missile_blow(*sub, d2d::rules::row_damage(skill->etype, skill->emin, skill->emax, skill->emin_lev, skill->emax_lev,
                                                                  skill->hitshift, skill->elen, skill->elen_lev, missile.level), missile.src.level);
        blast.src.crit = missile.src.crit;
        blast.src.prime_evil = missile.src.prime_evil;
        if (sub->hit_func == 1)
            blast.area_radius = d2d::rules::area_hit_radius(sub->hit_par1, skill != nullptr,
                                                            skill ? d2d::rules::eval_calc(*skills, skill->calc[0], {}, skill->id, missile.level) : 0);
        laid.push_back(std::move(blast));
    };
    // Hit 56 (FUN_005acc50: diablogeddoncontrol), on the unit it struck or where its flight ended, once (a spent
    // marker in `struck`): with an owner (FUN_00552fd0), the record FUN_005a89a0 rolls for the missile with no
    // target (physical first, then its element: as hit 24's) walked over sHitPar1 subtiles of its subtile
    // (FUN_0056bad0; sHitPar1 under 1 is its skill's aurarangecalc, taken here only from `area_radius`, and with no skill
    // (Missile::skill) it ends at once), then
    // HitSubMissile1 where it is (FUN_0056ede0, its skill and level: no blow, no walk is needed for it). It
    // returns 1 whatever happened: the unit it struck takes no blow of its own and the missile ends.
    // tools/emu/monster_hit_slots.py. Not modelled: FUN_0056ede0's own gate, the owner within 100 subtiles.
    const auto armageddon = [&](Missile& missile) {
        if (!missile.info || missile.info->hit_func != 56 || missile.owner < 0 || missile.friendly || missile.visual_only) return;
        if (std::ranges::contains(*missile.struck, kWentOff)) return;
        if (missile.info->hit_par1 < 1 && missile.skill < 0) return;   // no skill for its calc: nothing walked, no sub (FUN_005acc50 returns 1)
        missile.struck->push_back(kWentOff);
        if (missile.info->hit_par1 > 0) missile.area_radius = missile.info->hit_par1;
        area_hit(missile);
        if (const auto* sub = missile.info->hit_sub_info) {
            Missile child = missile_from(missile, *sub, missile.x, missile.y, 0, 0, now_ms);
            child.skill = missile.skill;   // FUN_0056ede0's [0xb]: the skill of the missile that went off (-1 with none)
            laid.push_back(std::move(child));
        }
    };
    // Hit 25 (FUN_005ab820 -> FUN_005ab700: pantherpotgreen), on the unit it struck or where its flight
    // ended: with an owner (FUN_00552fd0), from that unit's subtile, else its own (flags 0x1f: [5] / [6]),
    // HitSubMissile1 at every sHitPar1'th (at least 1) of the eight ways (rules::eight_ways) as the
    // target from there (flag 2), at the sub's Param1 << 7 (flags 4 | 0x10, then x 75 / 100), its skill
    // and level, and level - 1 in [0xd] (flag 8): a SubLoop sub's Range runs on by (SubStop - SubStart)
    // x it. It returns 3: the hit's damage, and it ends. tools/emu/missmode.py 5ab700 / 5ab820. The client's own
    // hit 28 (FUN_004d02e0 -> FUN_004d01d0) sends the same eight.
    const auto leave_goo = [&](const Missile& missile) {
        const auto* sub = missile.info ? missile.info->hit_sub_info : nullptr;
        if (!sub || missile.owner < 0) return;
        Missile goo = missile_from(missile, *sub, missile.x, missile.y, 0, 0, now_ms);
        goo.skill = missile.skill;
        goo.goo_frames = missile.goo_frames;
        goo.unseen = missile.unseen;                 // the server's puddle: no client's (a laying spider's)
        laid.push_back(std::move(goo));
    };
    const auto eight_ring = [&](const Missile& missile, int at_x, int at_y) {
        const auto* sub = missile.info ? missile.info->hit_sub_info : nullptr;
        if (!sub || missile.info->hit_func != 25 || missile.owner < 0) return;
        const int loops = sub->loop_frames(missile.level - 1);
        const float speed = missile_speed((sub->param1 << 7) * 75 / 100);
        const float from_x = (float(at_x) + 0.5f) / 5, from_y = (float(at_y) + 0.5f) / 5;
        for (const auto& [way_x, way_y] : d2d::rules::eight_ways(missile.info->hit_par1)) {
            const float span = std::hypot(float(way_x), float(way_y));
            Missile cloud = missile_from(missile, *sub, from_x, from_y, float(way_x) / span * speed, float(way_y) / span * speed, now_ms);
            cloud.skill = missile.skill;   // [0xb]: FUN_005ab700's skill
            cloud.dies += std::uint32_t(loops) * 40;
            cloud.aim_at = offset_target(from_x, from_y, way_x, way_y);
            laid.push_back(std::move(cloud));
        }
    };
    // FUN_005a9370's spokes (hits 2 and 59): HitSubMissile1 down every `step`'th of the 16 ways of 0x6e2510 / 0x6e24d0
    // from `first`, as the target offset from the start (flag 2), at velocity << 7 x 75 / 100 (flags 0x14), `loops`
    // x the sub's (SubStop - SubStart) frames more in its Range when over 0 (flags 0x1f, [0xd]). `from` is the start
    // (cells), (at_x, at_y) its subtile.
    const auto spokes = [&](const Missile& missile, const GameData::MissileInfo& sub, float from_x, float from_y, int at_x, int at_y,
                            int first, int step, int velocity, int loops) {
        const float speed = missile_speed((velocity << 7) * 75 / 100);
        for (int way = first; way < 16; way += step) {
            const int dx = kRingWayX[std::size_t(way)], dy = kRingWayY[std::size_t(way)];
            const float span = std::hypot(float(dx), float(dy));
            laid.push_back(missile_from(missile, sub, from_x, from_y, float(dx) / span * speed, float(dy) / span * speed, now_ms));
            laid.back().skill = missile.skill;   // [0xb]: FUN_005a9d80 hands on its skill
            laid.back().dies += std::uint32_t(sub.loop_frames(loops)) * 40;
            laid.back().aim_at = { (float(at_x + dx) + 0.5f) / 5.f, (float(at_y + dy) + 0.5f) / 5.f };
        }
    };
    // Hit 2 (FUN_005a9d80 -> FUN_005a9370: the catapult's plague ball, rows 419 and 436), on the unit it struck (from
    // its subtile: 0x5a9dc3 hands the unit on, else the missile) or where its flight ended: with an owner
    // (FUN_00552fd0) and HitSubMissile1, the even ways from 0 in steps of sHitPar2 (at least 1) at the sub's
    // Param1, then from 1 in steps of sHitPar1 at its Param2 (none when sHitPar1 is 0), sHitPar3 loops in
    // [0xd] (flags 0x1f; 0x17 with none). It returns 3: the unit takes the blow, and it ends.
    // tools/emu/monster_hit_slots.py; the player's: Fight::burst, test_plague_ring.
    const auto plague_ring = [&](const Missile& missile, int at_x, int at_y) {
        const auto* sub = missile.info ? missile.info->hit_sub_info : nullptr;
        if (!sub || missile.info->hit_func != 2 || missile.owner < 0 || missile.friendly) return;
        if (std::ranges::contains(*missile.struck, kWentOff)) return;   // once: a unit's hit or its flight's end
        missile.struck->push_back(kWentOff);
        const float from_x = (float(at_x) + 0.5f) / 5, from_y = (float(at_y) + 0.5f) / 5;
        const int loops = std::max(missile.info->hit_par3, 0);
        spokes(missile, *sub, from_x, from_y, at_x, at_y, 0, std::max(missile.info->hit_par2, 1), sub->param1, loops);
        if (missile.info->hit_par1 > 0) spokes(missile, *sub, from_x, from_y, at_x, at_y, 1, missile.info->hit_par1, sub->param2, loops);
    };
    // A monster's guided one (missile do 7, FUN_005ae780: Bone Spirit), before its step: rules::guided_frame, its foe's
    // distance FUN_006416d0's (each axis less half the sizes, (short + 2 long) / 2; the missile's Size 1 halves to 0).
    // When it ends, FUN_005adbb0 frees it (FUN_00555600, its path record with it: FUN_00648460): no hit function (FUN_005adf10 isn't run), no
    // HitSubMissile, and no remove packet (S->C 0x0a, FUN_0053bda0, sends nothing for a missile), so the
    // client's copy flies on to its own end: here the server half goes, the drawn half stays. A turn
    // (FUN_00649970, 0x5ae879) comes before the step (FUN_005ae1f0, 0x5ae886): that frame moves toward the foe.
    const auto guide = [&](Missile& missile) {
        if (missile.friendly || missile.visual_only || (missile.info && int(now_ms - missile.born) < missile.info->activate * 40)) return;
        if (missile.info && (missile.info->srv_do == 7 || missile.info->srv_do == 11) && missile.target >= 2) {          // past the player and merc: found again by id, or lost
            const auto found = std::ranges::find(foes, missile.target_id, &Foe::id);
            missile.target = found == foes.end() ? -1 : int(found - foes.begin());
        }
        if (missile.info && missile.info->srv_do == 7) {
            const Foe* foe = missile.target >= 0 && std::size_t(missile.target) < foes.size() ? &foes[std::size_t(missile.target)] : nullptr;
            const float dx = foe ? foe->x - missile.x : 0, dy = foe ? foe->y - missile.y : 0;
            const int apart = foe ? d2d::rules::unit_range(int(std::floor(foe->x * 5)) - int(std::floor(missile.x * 5)), int(std::floor(foe->y * 5)) - int(std::floor(missile.y * 5)), 0, foe->size) : 0;
            const int frames_left = int(missile.dies - missile.born) / 40 - int(now_ms - missile.born) / 40;   // first run at age 0: all its frames left
            switch (d2d::rules::guided_frame(owner_alive(missile.owner), d2d::rules::level_ids::is_town(level.id), foe && foe->alive, missile.info->param1, frames_left, apart)) {
                case d2d::rules::GuidedFrame::ends: missile.visual_only = true; break;
                case d2d::rules::GuidedFrame::turns: {
                    const float speed = std::hypot(missile.velocity_x, missile.velocity_y), length = std::max(std::hypot(dx, dy), 0.01f);
                    missile.velocity_x = dx / length * speed; missile.velocity_y = dy / length * speed; missile.dir = missile_facing(missile.x, missile.y, dx, dy);
                    missile.retarget = std::pair{ foe->x, foe->y };   // FUN_00649970 at it
                    break;
                }
                case d2d::rules::GuidedFrame::flies: break;
            }
        }
        // The Finger Mages' bolt (do 11, FUN_005aeb60): a step an axis toward its target, near it.
        if (missile.info && missile.info->srv_do == 11 && missile.target >= 0 && std::size_t(missile.target) < foes.size()) {
            const Foe& foe = foes[std::size_t(missile.target)];
            const auto homing = d2d::rules::homing(missile.info->param1, missile.info->param3);
            const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
            const int off_x = int(std::floor(foe.x * 5)) - at_x, off_y = int(std::floor(foe.y * 5)) - at_y;
            const int frames_left = int(missile.dies - now_ms) / 40;
            if (frames_left % homing.every == 0 && d2d::rules::unit_range(off_x, off_y, 0, foe.size) <= missile.info->param2) {
                const int step_x = ((off_x > 0) - (off_x < 0)) * homing.step, step_y = ((off_y > 0) - (off_y < 0)) * homing.step;
                if (step_x != 0 || step_y != 0) {
                    const float speed = std::hypot(missile.velocity_x, missile.velocity_y), length = std::hypot(float(step_x), float(step_y));
                    missile.velocity_x = float(step_x) / length * speed; missile.velocity_y = float(step_y) / length * speed;
                    missile.dir = missile_facing(missile.x, missile.y, float(step_x), float(step_y));
                }
                missile.retarget = std::pair{ (float(at_x + step_x) + 0.5f) / 5, (float(at_y + step_y) + 0.5f) / 5 };
            }
        }
    };
    // The client's do 60 (FUN_004d8400, Hurricane's debris; do 63, FUN_004d7880, Nihlathak's bones, every frame): on an even frame of its age (FUN_0064a3b0) re-aimed a
    // quarter turn on round its centre (data +0x28 / +0x2c: target_x / target_y), at its subtile plus (y - centre y,
    // centre x - x) (FUN_00648ad0, FUN_00649970), then do 1's step (FUN_004d30c0): it goes round. d2d turns its
    // drawn facing with it, as the guided turn above does (not traced in FUN_00649970).
    const auto circle = [&](Missile& missile) {
        if (!missile.visual_only || !missile.info || (missile.info->clt_do != 63 && (missile.info->clt_do != 60 || int(now_ms - missile.born) / 40 % 2 != 0))) return;
        const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
        const int centre_x = int(std::floor(missile.target_x * 5)), centre_y = int(std::floor(missile.target_y * 5));
        missile.retarget = std::pair{ (float(at_x + at_y - centre_y) + 0.5f) / 5, (float(at_y - at_x + centre_x) + 0.5f) / 5 };
        missile.dir = missile_facing(missile.x, missile.y, float(at_y - centre_y), float(centre_x - at_x));
    };
    bool laid_control = false;                           // do 34 laid a submissile this run: it hits at once
    const auto spent = [&](Missile& missile) {
        missile.flight.crossed.clear();
        circle(missile);
        guide(missile);
        const bool moving = missile.velocity_x != 0 || missile.velocity_y != 0;
        // Its flight over, no unit is asked that frame (FUN_005ae1f0 returns after
        // FUN_005adf10(0, 1), before the subtiles' unit test).
        if (moving && !missile_fly(level, missile, reach)) {
            missile.flight_over = true;
            if (missile.friendly) flight_over(missile);
            return true;
        }
        if (now_ms >= missile.dies || (!moving && level.blocked(missile.x, missile.y, 0x04))) return true;
        // A monster's do 2 (FUN_005ae400: the viper's poison javelin): on a frame its flight entered a new
        // subtile, SubMissile1 standing there (FUN_005a9720, flags 5), for Range + LevRange x level frames
        // and its SubLoop's (trail_loops). Its record: a SrcDamage-0 row with SrcMissDmg takes the missile's
        // stats 21 / 22 x SrcMissDmg / 128 (FUN_0064b860, 0x64bd07): its physical only, none of the
        // missile's poison, elements or enchants. Then it strikes as do 1.
        if (!missile.friendly && !missile.visual_only && missile.info && missile.info->srv_do == 2 && missile.info->subs[0]) {
            const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
            if (at_x != missile.subtile_x || at_y != missile.subtile_y) {
                missile.subtile_x = at_x; missile.subtile_y = at_y;
                const auto& cloud_row = *missile.info->subs[0];
                Missile cloud = missile_from(missile, cloud_row, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0, now_ms);
                cloud.dies += std::uint32_t(std::max(missile.trail_loops, 0)) * 40;
                if ((cloud_row.src_damage & 0xff) == 0 && cloud_row.src_miss_dmg > 0) {
                    cloud.src.a2_min = int(std::int64_t(missile.src.a2_min) * cloud_row.src_miss_dmg / 128);
                    cloud.src.a2_max = int(std::int64_t(missile.src.a2_max) * cloud_row.src_miss_dmg / 128);
                    cloud.src.unblockable = !(cloud.src.a2_min > 0 && cloud.src.a2_max > 0);
                }
                laid.push_back(std::move(cloud));
            }
        }
        // A monster's do 12 (FUN_005aeca0: Diablo's diabwallmaker), as do 6 (FUN_005ae680): on a frame its
        // flight entered a new subtile (path flag 8, FUN_006505c0), SubMissile1 standing there (FUN_0059fa30,
        // flags 0x21: start and target that subtile) at its skill and level; it lays nothing once its owner
        // is gone (FUN_00552fd0). Then it strikes as do 1 (FUN_005ae1f0).
        if (!missile.friendly && !missile.visual_only && missile.owner >= 0 && missile.info && missile.info->srv_do == 12 && missile.info->subs[0]) {
            const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
            if (at_x != missile.subtile_x || at_y != missile.subtile_y) {
                missile.subtile_x = at_x; missile.subtile_y = at_y;
                Missile wall = missile_from(missile, *missile.info->subs[0], (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0, now_ms);
                wall.skill = missile.skill;
                if (missile.client_seeded && missile.client_seed(4) != 0) wall.light = 0;   // the client's (do 16, FUN_004d43a0): lit one in four
                laid.push_back(std::move(wall));
            }
        }
        // The client's do 55 (FUN_004d8260, "ancient death center"): every
        // third frame of its age an "ancient death cloud" (`sub`, flags 0x21)
        // from a subtile -1..0 off it each way, sent at that start's -10..9
        // off (x the first draw, y the second), the start x then y by the
        // third and fourth's bit 0: four steps of the missile's client seed
        // (+0x20: client_unit_seed at its spot, made as the client first runs it).
        if (missile.info && missile.info->clt_do == 55 && missile.sub && missile.frame != frame && (int(now_ms - missile.born) / 40) % 3 == 0) {
            missile.frame = frame;
            if (!missile.client_seeded) {
                missile.client_seed = client_unit_seed(level, room_of(level, missile.x, missile.y));
                missile.client_seeded = true;
            }
            auto& seed = missile.client_seed;
            const int off_x = int(seed.next() % 20) - 10, off_y = int(seed.next() % 20) - 10;
            const float from_x = std::floor(missile.x * 5) + float(seed.next() & 1) - 1, from_y = std::floor(missile.y * 5) + float(seed.next() & 1) - 1;
            Missile cloud = missile_from(missile, *missile.sub, (from_x + 0.5f) / 5, (from_y + 0.5f) / 5, 0, 0, now_ms);
            cloud.visual_only = true;
            cloud.aim_at = std::pair{ (from_x + float(off_x) + 0.5f) / 5, (from_y + float(off_y) + 0.5f) / 5 };
            const float speed = missile_speed(*missile.sub, 0), dx = float(off_x), dy = float(off_y), length = std::max(std::hypot(dx, dy), 0.01f);
            cloud.velocity_x = dx / length * speed; cloud.velocity_y = dy / length * speed;
            laid.push_back(std::move(cloud));
        }
        // The client's do 25 (FUN_004d4dc0, towermist) and do 30 (FUN_004d5470, towerchestspawner): its
        // CltSubMissile1 (flags 0x21) on its seed (+0x20). Do 25 every CltParam3'th frame of its age: aimed
        // rand(2 x CltParam1 + 1) - CltParam1 off across then down, from rand(2 x CltParam2 + 1) - CltParam2 off its
        // subtile each way (four draws in that order). Do 30 from its CltParam1'th frame (its data +0x2c set to 1
        // there, 0 as the Countess's death makes it), every CltParam2'th: from its subtile, aimed
        // rand(2 x CltParam3 + 1) - CltParam3 off each way. Then do 1's step (FUN_004d30c0).
        if (missile.info && (missile.info->clt_do == 25 || missile.info->clt_do == 30) && missile.info->clt_sub_info && missile.frame != frame) {
            missile.frame = frame;
            const auto& params = missile.info->clt_params;
            const int age = int(now_ms - missile.born) / 40;
            const bool towermist = missile.info->clt_do == 25;
            const int every = std::max(towermist ? params[2] : params[1], 1);
            if (age % every == 0 && (towermist || age >= params[0])) {
                if (!missile.client_seeded) {
                    missile.client_seed = client_unit_seed(level, room_of(level, missile.x, missile.y));
                    missile.client_seeded = true;
                }
                auto& seed = missile.client_seed;
                const int aim = towermist ? params[0] : params[2];
                const int off_x = seed(2 * aim + 1) - aim, off_y = seed(2 * aim + 1) - aim;
                float from_x = std::floor(missile.x * 5), from_y = std::floor(missile.y * 5);
                if (towermist) {
                    from_x += float(seed(2 * params[1] + 1) - params[1]);
                    from_y += float(seed(2 * params[1] + 1) - params[1]);
                }
                const auto& trail_row = *missile.info->clt_sub_info;
                Missile trail = missile_from(missile, trail_row, (from_x + 0.5f) / 5, (from_y + 0.5f) / 5, 0, 0, now_ms);
                trail.visual_only = true;
                trail.aim_at = std::pair{ (from_x + float(off_x) + 0.5f) / 5, (from_y + float(off_y) + 0.5f) / 5 };
                const float speed = missile_speed(trail_row, 0), length = std::max(std::hypot(float(off_x), float(off_y)), 0.01f);
                trail.velocity_x = float(off_x) / length * speed; trail.velocity_y = float(off_y) / length * speed;
                laid.push_back(std::move(trail));
            }
        }
        // The client's do 9 (FUN_004d39c0, Meteor's centre), its skill's (meteor_centre: none, no do): n the light it
        // grows to, a lit centre's radius up one (FUN_004742d0, at most 18) on an age + 1 that 60 / n divides while
        // under n. At age 0 its CltSubMissile1 and CltSubMissile2 (meteor, meteortail; FUN_004cd540 flags 1) where it
        // stands, each launched CltParam3 x CltParam1 back across and CltParam2 x CltParam1 up at CltParam3 / -CltParam2
        // a frame (FUN_004da1d0 / FUN_004da200): down on it as the centre's CltParam1 frames run out. A player's
        // centre first comes here a frame after its age 0 (Fight::launch's `pending`): its pieces born with it.
        if (missile.info && missile.info->clt_do == 9 && missile.clt_light_to > 0 && missile.clt_frame != frame) {
            missile.clt_frame = frame;
            const int age = int(now_ms - missile.born) / 40;
            const int light_now = missile.light >= 0 ? missile.light : missile.info->light;
            if (missile.info->light > 0 && (age + 1) % (60 / missile.clt_light_to) == 0 && light_now < missile.clt_light_to)
                missile.light = std::min(light_now + 1, 18);
            if (!std::exchange(missile.clt_launched, true)) {
                const int frames = std::max(missile.info->clt_params[0], 1);
                const int fall = std::max(missile.info->clt_params[1], 1), across = std::max(missile.info->clt_params[2], 1);
                for (const auto* row : { missile.info->clt_sub_info, missile.info->clt_sub2_info }) {
                    if (!row) continue;
                    Missile meteor = missile_from(missile, *row, missile.x, missile.y, 0, 0, missile.born);
                    meteor.visual_only = true;
                    meteor.motion = { { -across * frames, 0, fall * frames }, { across, 0, -fall } };
                    laid.push_back(std::move(meteor));
                }
            }
        }
        // The client's do 32 (FUN_004d6c00, radamentdeath): its frames left (FUN_0064a380), the first
        // entry of 0x6db848 under them {300, 25}, {250, 10}, {100, 8}, {75, 6}, {30, 4} (the walk past the
        // end reads {0, 100}), and on a frame left that its period divides, a radamenthandofgod (row 0x15c,
        // `sub`) where it stands (FUN_004cd540, flags 1).
        if (missile.info && missile.info->clt_do == 32 && missile.sub && missile.frame != frame) {
            missile.frame = frame;
            static constexpr std::array<std::array<int, 3>, 6> kHands{ { { 300, 25, 1 }, { 250, 10, 3 }, { 100, 8, 4 }, { 75, 6, 4 }, { 30, 4, 3 }, { 0, 100, 0 } } };   // the last: its holy bolts (hit 37)
            const int left = int((missile.dies - std::min(now_ms, missile.dies)) / 40);
            const auto entry = std::ranges::find_if(kHands.begin(), kHands.end() - 1, [&](const auto& row) { return row[0] < left; });
            if (left % (*entry)[1] == 0) {
                Missile hand = missile_from(missile, *missile.sub, missile.x, missile.y, 0, 0, now_ms);
                hand.visual_only = true;
                hand.clt_count = { (*entry)[2], left };
                laid.push_back(std::move(hand));
            }
        }
        // The client's do 26 (FUN_004d4f20, mephistodeathcontrol), n its CltParam3: when its CltSubMissile1
        // count (data +0x28) is out, one (FUN_004ce530, flags 2) aimed n-ish subtiles off, rand(2n + 1) - n
        // on each axis on its client seed (both 0: x rand(n - 1) + 1), its way that offset, the count CltParam1;
        // likewise its CltSubMissile2 (data +0x2c, flags 0x102: a rand(5) + 1 drawn first, the offset, then its
        // data +0x28 rand(5) once made: its hit 33's count), the count CltParam2; each count steps down a frame.
        const auto client_seed = [&]() -> d2d::rules::Rng& {
            if (!missile.client_seeded) {
                missile.client_seed = client_unit_seed(level, room_of(level, missile.x, missile.y));
                missile.client_seeded = true;
            }
            return missile.client_seed;
        };
        const auto aimed = [&](const GameData::MissileInfo& info, int off_x, int off_y) {
            const float length = std::max(std::hypot(float(off_x), float(off_y)), 0.01f), speed = missile_speed(info, missile.level);
            Missile made = missile_from(missile, info, missile.x, missile.y, float(off_x) / length * speed, float(off_y) / length * speed, now_ms);
            made.visual_only = true;
            made.aim_at = std::pair{ missile.x + float(off_x) / 5, missile.y + float(off_y) / 5 };
            made.way_x = off_x; made.way_y = off_y;
            made.subtile_x = int(std::floor(missile.x * 5)); made.subtile_y = int(std::floor(missile.y * 5));
            return made;
        };
        if (missile.info && missile.info->clt_do == 26 && missile.frame != frame) {
            missile.frame = frame;
            auto& seed = client_seed();
            const int spread = missile.info->clt_params[2];
            const auto offset = [&] {
                int off_x = int(seed(2 * spread + 1)) - spread;
                const int off_y = int(seed(2 * spread + 1)) - spread;
                if (off_x == 0 && off_y == 0) off_x = int(seed(spread - 1)) + 1;
                return std::pair{ off_x, off_y };
            };
            if (const auto* maker = missile.info->clt_sub_info) {
                if (missile.clt_count[0] <= 0) {
                    const auto [off_x, off_y] = offset();
                    laid.push_back(aimed(*maker, off_x, off_y));
                    missile.clt_count[0] = missile.info->clt_params[0];
                }
                --missile.clt_count[0];
            }
            if (const auto* rock = missile.info->clt_sub2_info) {
                if (missile.clt_count[1] <= 0) {
                    (void)seed(5);                                  // record +0x30
                    const auto [off_x, off_y] = offset();
                    laid.push_back(aimed(*rock, off_x, off_y));
                    toss(level, laid.back(), 0);
                    laid.back().clt_count[0] = int(seed(5));        // the rock's data +0x28
                    missile.clt_count[1] = missile.info->clt_params[1];
                }
                --missile.clt_count[1];
            }
        }
        // The client's do 27 (FUN_004d5090, mephistofirewallmaker): on a frame it entered a new subtile its
        // CltSubMissile1 there (mephistofirewall); every CltParam1 frames of its age a client seed step turns
        // its way: & 3 == 0 to ((x - y) x 3 / 4, (y + x) x 3 / 4), == 2 to ((x + y) x 3 / 4, (y - x) x 3 / 4)
        // (each truncated toward 0), else on; either way the flight re-aimed at its subtile plus the way
        // (FUN_00648ad0, FUN_00649970: `retarget`).
        if (missile.info && missile.info->clt_do == 27 && missile.frame != frame) {
            missile.frame = frame;
            const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
            if (const auto* fire = missile.info->clt_sub_info; fire && (at_x != missile.subtile_x || at_y != missile.subtile_y)) {
                missile.subtile_x = at_x; missile.subtile_y = at_y;
                Missile flame = missile_from(missile, *fire, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0, now_ms);
                flame.visual_only = true;
                laid.push_back(std::move(flame));
            }
            if (int(now_ms - missile.born) / 40 % std::max(missile.info->clt_params[0], 1) == 0) {
                const std::uint32_t pick = client_seed().next() & 3;
                const int way_x = missile.way_x, way_y = missile.way_y;
                if (pick == 0) { missile.way_x = (way_x - way_y) * 3 / 4; missile.way_y = (way_y + way_x) * 3 / 4; }
                else if (pick == 2) { missile.way_x = (way_x + way_y) * 3 / 4; missile.way_y = (way_y - way_x) * 3 / 4; }
                missile.retarget = std::pair{ (float(at_x + missile.way_x) + 0.5f) / 5, (float(at_y + missile.way_y) + 0.5f) / 5 };   // FUN_00648ad0, FUN_00649970
            }
        }
        // The client's do 51 (FUN_004d5dd0, table 0x72a398: the recycler delays). At its age (FUN_0064a3b0)
        // CltParam1 (row +0x58) its CltSubMissile1 (+0x1e, the recycler vine, flags 0x2001) where it is, then
        // CltParam3 (+0x60) more each at x / y less CltParam4 (+0x64) plus a draw below 2 x CltParam4 + 1 (x's
        // first) on its client seed (+0x20, FUN_0045c390); at age CltParam2 (+0x5c) its CltSubMissile2 (+0x20,
        // recycler explosion, flags 0x2000 on its unit) with its own ProgSound (+0x34) on that, and that
        // unit's +0xc8 gains 0x40000: the corpse hidden (Monster::corpse_hide_at, set as the cast makes it).
        if (missile.info && missile.info->clt_do == 51 && missile.frame != frame) {
            missile.frame = frame;
            const int age = int(now_ms - missile.born) / 40;
            if (const auto* vine = missile.info->clt_sub_info; vine && age == missile.info->clt_params[0]) {
                Missile first = missile_from(missile, *vine, missile.x, missile.y, 0, 0, now_ms);
                first.visual_only = true;
                laid.push_back(std::move(first));
                const int spread = missile.info->clt_params[3];
                const int from_x = int(std::floor(missile.x * 5)) - spread, from_y = int(std::floor(missile.y * 5)) - spread;
                for (int more = 0; more < missile.info->clt_params[2]; ++more) {
                    auto& seed = client_seed();
                    const int at_x = from_x + int(seed(2 * spread + 1)), at_y = from_y + int(seed(2 * spread + 1));
                    Missile next = missile_from(missile, *vine, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0, now_ms);
                    next.visual_only = true;
                    laid.push_back(std::move(next));
                }
            }
            if (const auto* blast = missile.info->clt_sub2_info; blast && age == missile.info->clt_params[1]) {
                Missile guts = missile_from(missile, *blast, missile.x, missile.y, 0, 0, now_ms);
                guts.visual_only = true;
                guts.birth_sound = missile.info->prog_sound;
                laid.push_back(std::move(guts));
            }
        }
        if (missile.clt_frame != frame && missile.info && missile.info->clt_do != 9) {
            missile.clt_frame = frame;
            client_missile_do(client, missile);
        }
        if (missile.visual_only || (missile.info && int(now_ms - missile.born) < missile.info->activate * 40)) return false;
        if (missile.friendly) return hits_monster(missile);
        // A monster's fire wall: the maker (do 6) lays SubMissile1 where it
        // is each frame; the fire (do 5) burns a foe within half a cell each
        // frame, once a frame for the cast (they share `struck`), its row's
        // element in 256ths less magic damage reduction, then resistance
        // (FUN_0057bf80); the MDR scaled by the row's DamageRate / 1024
        // (FUN_0057c1e0, rules::frame_rate_flat). The life takes the record
        // total in 256ths (0057c852): the fraction is kept (Foe::frac), no draw.
        // A monster's maker (do 31, FUN_005b01f0: Baal's cold missiles; the client's own do 52, FUN_004d5f80):
        // on a frame its flight entered a new subtile, two SubMissile1 from it, sent its way (data +0x28 / +0x2c:
        // way_x, way_y, across the line it was sent on) and the other way; then it strikes as do 1.
        if (missile.info && missile.info->srv_do == 31 && missile.sub && !missile.flight.crossed.empty()) {
            for (const int side : { 1, -1 }) {
                const auto [aim_x, aim_y] = offset_target(missile.x, missile.y, side * missile.way_x, side * missile.way_y);
                const float dx = aim_x - missile.x, dy = aim_y - missile.y, length = std::max(std::hypot(dx, dy), 0.01f);
                const float speed = missile_speed(*missile.sub, missile.level);
                Missile trail = missile_from(missile, *missile.sub, missile.x, missile.y, dx / length * speed, dy / length * speed, now_ms);
                trail.src = missile.src;
                trail.aim_at = std::pair{ aim_x, aim_y };
                laid.push_back(std::move(trail));
            }
        }
        // MonBlizzard's centre (do 8, FUN_005ae8a0 -> FUN_005a9820): SubMissile1 at a random spot round it, on a seed of
        // {its subtile x + its age, 666}, none where a wall or mask 1 is. It hurts no one itself (CollideType 0).
        // The client lays its own (do 10, client_missiles.cpp monster_shards): these go unseen.
        if (missile.info && missile.info->srv_do == 8 && missile.info->subs[0]) {
            const int age = int(now_ms - missile.born) / 40;
            if (missile.frame == frame) return false;
            missile.frame = frame;
            const auto shards = d2d::rules::monster_shards(missile.level, missile.info->param1, missile.info->param2, missile.info->param3);
            if (missile.owner < 0 || age % shards.every != 0) return false;
            d2d::rules::Rng drop{ std::uint32_t(level.world_x * 5 + int(std::floor(missile.x * 5)) + age) };
            const int reach_out = shards.radius - 1;
            const float at_x = missile.x + float(drop(2 * reach_out) - reach_out) / 5, at_y = missile.y + float(drop(2 * reach_out) - reach_out) / 5;
            if (!level.blocked(at_x, at_y, 0x05)) laid.emplace_back(missile_from(missile, *missile.info->subs[0], at_x, at_y, 0, 0, now_ms)).unseen = true;
            return false;
        }
        // A control (do 34, FUN_005b04a0: Baal Taunt's): from its Param1'th
        // frame, each frame one of SubMissile1 / 2 by rand (those with a
        // delay, Param2 / Param3), laid where it is when its age divides by
        // that delay. The pick is on its seed (+0x20) set each frame to {its
        // subtile x, 666} (0x5b0561). Its age is the frames passed: a monster's
        // first runs in the tick it's made (missile-do-34.md).
        if (missile.info && missile.info->srv_do == 34) {   // 0x4d6130: the client's do 56
            const int age = int(now_ms - missile.born) / 40;
            if (missile.frame == frame || age < missile.info->param1) return false;
            missile.frame = frame;
            const std::array delays{ missile.info->param2, missile.info->param3 };
            const int ways = !missile.info->subs[0] || delays[0] < 1 ? 0 : !missile.info->subs[1] || delays[1] < 1 ? 1 : 2;
            if (ways == 0) return true;
            d2d::rules::Rng seed{ std::uint32_t(int(std::floor(missile.x * 5))) };
            if (const int pick = seed(ways); age % delays[std::size_t(pick)] == 0) {
                laid.push_back(missile_from(missile, *missile.info->subs[std::size_t(pick)], missile.x, missile.y, 0, 0, now_ms));
                laid_control = true;
            }
            return false;
        }
        if (missile.info && (missile.info->srv_do == 5 || missile.info->srv_do == 6) && missile.row) {
            if (missile.frame == frame) return false;
            missile.frame = frame;
            if (missile.sub) {
                Missile fire = missile;
                fire.info = missile.sub; fire.sub = nullptr; fire.velocity_x = fire.velocity_y = 0; fire.born = now_ms;
                fire.client_seeded = false;   // a new client unit: its own seed as made
                fire.dies = now_ms + std::uint32_t(std::max(missile.sub->range + missile.sub->lev_range * missile.level, 1)) * 40;
                fire.struck = std::make_shared<std::vector<int>>();   // each flame its own (FUN_005ae1f0 keeps nothing across missiles)
                fire_look(level, missile, fire);
                laid.push_back(std::move(fire));
                return false;
            }
            if (missile.info->srv_do != 5) return false;
            // Keys this frame's: (frame mod 0x40000) x 4096 + the foe's index (the monsters' past the players'
            // side when they're foes); an older frame's go, a wrapped one's at the latest a round later.
            const int keyed = frame % 0x40000;
            std::erase_if(*missile.struck, [&](int key) { return key < 0 || key / 4096 != keyed; });
            // FUN_005ae1f0 -> FUN_00641cb0: the first unit its footprint finds (standing_struck, by the
            // unit's size), that one alone this frame (FUN_005adf10); overlapping flames each burn.
            // FUN_00641cb0 walks its room's near list (room +0 / +0x24: missile.rooms past its own
            // rect, in that order), each room's units newest first (room +0x74; rules::room_order).
            std::vector<int> walk;
            if (missile.rooms.empty()) missile.rooms = reach(missile.x, missile.y);   // a standing one: where it lies
            if (missile.rooms.size() > 1) {
                const int origin_x = level.world_x * 5, origin_y = level.world_y * 5;
                std::vector<int> rooms;
                for (int listed = 1; listed < int(missile.rooms.size()); ++listed) rooms.push_back(listed);
                std::vector<d2d::rules::RoomUnit> listed_units;
                listed_units.reserve(foes.size());
                for (const auto& foe : foes) {
                    const int at_x = origin_x + int(std::floor(foe.x * 5)), at_y = origin_y + int(std::floor(foe.y * 5));
                    const auto holds = std::ranges::find_if(rooms, [&](int listed) {
                        const auto& rect = missile.rooms[std::size_t(listed)];
                        return at_x >= rect[0] && at_y >= rect[1] && at_x < rect[0] + rect[2] && at_y < rect[1] + rect[3];
                    });
                    listed_units.push_back({ holds == rooms.end() ? -1 : *holds, true, foe.room_stamp });
                }
                walk = d2d::rules::room_order(listed_units, rooms);
            } else {
                for (int index = 0; index < int(foes.size()); ++index) walk.push_back(index);   // no rooms kept: the foes' order
            }
            for (const int index : walk) {
                auto& foe = foes[std::size_t(index)];
                const int key = keyed * 4096 + index;
                if (!foe.alive || !hostile(missile, foe) || !standing_struck(missile, foe.x, foe.y, foe.size) || std::ranges::contains(*missile.struck, key)) continue;
                missile.struck->push_back(key);
                const auto& row = *missile.row;
                // The record's element (FUN_005a8910): min + rand(max - min) on the missile's own seed, none unless both are over 0.
                auto& own = missile_seed(missile, game_seed);
                const int row_low = std::min(row.elo, row.ehi), row_high = std::max(row.elo, row.ehi);
                const int rolled = row_low > 0 ? row_low + own(row_high - row_low) : 0;
                const int burn = d2d::rules::resisted_fine(rolled - d2d::rules::frame_rate_flat(foe.fighter.mdr, missile.info->damage_rate),
                                                           foe.fighter.res[std::size_t(std::clamp(row.etype, 0, 2))]);
                const int dealt = burn >> 8;
                foe.damage += dealt; foe.elemental += dealt; foe.frac += burn & 255;
                d2d::rules::StruckBlow blow{ dealt, 0, true, 0, dealt, false, burn & 255 };   // its own record (absorbed alone), no get-hit
                blow.landed = false;
                blow.striker = missile.owner;
                foe.blows.push_back(blow);
                if (missile.owner >= 0) foe.striker_id = missile.owner;
                // Flag 1: FUN_0057cee0 puts its hit class on the unit (+0xb0), the last record's.
                // A soft hit sets unit flag 0x8000, so S->C 0x0c and the struck sound.
                foe.struck_by(missile.info->hit_class);   // the record's too (Fight::drop_dry_infernos reads it back)
                if (soft_hit(missile, game_seed)) ++foe.soft_hits;
                break;
            }
            return false;
        }
        // A LastCollide cloud (rules' last_unit_rule) strikes one foe a frame, never the one it struck
        // last (FUN_005a8730, FUN_0064a400): two in it take turns. Spent only with CollideKill: each hit
        // function returns 3 (end) for it, else 2 (FUN_005adf10).
        static const GameData::MissileInfo kNoRow{};
        const auto& info = missile.info ? *missile.info : kNoRow;   // no row: no hit function, ends on the unit (CollideKill's default)
        const bool last_unit = info.last_unit_rule();
        if (last_unit && missile.last_hit_ms == now_ms) return false;
        for (auto& foe : foes) {
            if (!foe.alive || (moving ? !missile_struck(level, missile, foe.x, foe.y, foe.size) : !standing_struck(missile, foe.x, foe.y, foe.size))) continue;
            if (!hostile(missile, foe)) continue;
            // Hit 10 (FUN_005aa650: the knights' Bone Spirit): a guided one (data +0x28 bit 0, as do 10
            // FUN_005db6d0 sets it at a unit) returns 4 for any unit but its target (path, FUN_00553540): it flies on.
            if (info.hit_func == 10 && missile.target_id != -1 && foe.id != missile.target_id) continue;
            if (last_unit) {
                if (missile.last_hit == foe.id) continue;
                missile.last_hit = foe.id;
                missile.last_hit_ms = now_ms;
            } else {
                const int key = -100 - int(&foe - foes.data());     // a ring's missiles strike each foe once
                if (std::ranges::contains(*missile.struck, key)) continue;
                missile.struck->push_back(key);
            }
            // Its hit function before the damage's roll (FUN_005adf10: the hit's return decides it). None of
            // these rows rolls ToHit, which would come first.
            const int hit_func = info.hit_func;
            // Hit 50 (FUN_005ac800: the plague vines trail) strikes (2: damage, on) while the frames it has flown
            // (FUN_0064a3b0: the frame less 1, as Fight::vine_wilts) are under its total (FUN_0064a300) less sHitPar1;
            // after that it passes the unit by (0). tools/emu/monster_hit_slots.py.
            if (hit_func == 50 && int(now_ms - missile.born) / 40 - 1 >= int(missile.dies - missile.born) / 40 - info.hit_par1) return false;
            if (hit_func == 1 || hit_func == 24) {            // returns 1: the area takes the unit in, no blow of its own
                area_hit(missile);
                return true;
            }
            if (hit_func == 13) {                             // returns 1 too: the walk alone
                spike_burst(missile);
                return true;
            }
            if (hit_func == 56 && !missile.friendly) {   // returns 1 too (also with no owner), after its sub
                armageddon(missile);
                return true;
            }
            // Hit 43 (FUN_005ac350: the overseers' healing vortex, CollideFriend: a minion or a player alike) heals
            // the unit and deals nothing: it returns CollideKill (0x5ac46d), 1 ends, 0 passes the unit by; with no
            // skill it heals nothing and returns 1 (0x5ac3d2).
            if (hit_func == 43) {
                if (!missile.heal) return true;
                heal(foe, missile, missile_seed(missile, game_seed));
                return info.collide_kill;
            }
            // Hit 15 (FUN_005aad40: spidergoolay) leaves its goo and goes on; hit 16 (FUN_005aae10: the goo) holds who
            // stands in it and stays. No blow.
            if (hit_func == 15 && missile.goo_frames > 0) { leave_goo(missile); return false; }
            if (hit_func == 16 && missile.goo_frames > 0) { foe.goo_frames = missile.goo_frames; return false; }
            if (hit_func == 31 && missile.owner >= 0) leech(missile.owner, element_roll(missile));
            if (hit_func == 25) eight_ring(missile, int(std::floor(foe.x * 5)), int(std::floor(foe.y * 5)));
            if (hit_func == 4) arrow_burst(missile);
            if (hit_func == 2) plague_ring(missile, int(std::floor(foe.x * 5)), int(std::floor(foe.y * 5)));
            if (hit_func == 55) {
                const bool player = !foe.monster && !foe.pet;   // unit type 0 (the merc is a monster)
                const int hit_par1 = info.hit_par1;
                const int returned = d2d::rules::inferno_return(player, foe.mana, hit_par1);
                if (const auto left = d2d::rules::inferno_mana(player, foe.mana, hit_par1)) {
                    foe.mana_drop += foe.mana - *left;
                    foe.mana = *left;
                }
                if (returned == 1) return true;              // no mana to take: it ends, no damage
            }
            // Its to-hit on its owner's seed (FUN_0057d9b0, ECX the owner), its damage on its own, the block,
            // avoid and evade on the struck unit's.
            // The owner is a foe only while the monsters are (Fight::world's gate); else a unit d2d doesn't keep
            // (Missile::owner_unit_seed, stamped on a pet's in-flight missiles as it's dropped at its DT's end:
            // Fight::pets_turn), else its seed by its id. With no owner FUN_005ad730 makes no record at
            // all (its FUN_00552fd0 on the missile, 0x5ad750): the unit takes nothing.
            d2d::rules::Rng* const owner_unit = unit_seed(missile);
            if (owner_unit || missile.owner >= 0) {
                std::optional<d2d::rules::MonStats> unowned;   // its critical hit is the owner's: none with no unit left
                if (!owner_unit && missile.src.crit > 0) { unowned = missile.src; unowned->crit = 0; }
                auto taken = d2d::rules::monster_blow(foe.fighter, foe.level, foe.motion(), unowned ? *unowned : missile.src, true, owner_unit ? *owner_unit : game_seed,
                                                      true, false, false, foe.seed,
                                                      missile.seed ? &*missile.seed : nullptr);
                taken.struck_event = info.weapon_share > 0 || missile.skill_share > 0;
                const std::size_t records = foe.blows.size();
                foe.take(taken, missile.owner);
                // Hit 55's drain goes with its record: Energy Shield charges the frame's records in order (Fight::absorb).
                if (hit_func == 55 && !foe.monster && !foe.pet && foe.blows.size() > records) {
                    foe.blows.back().inferno_pct = info.hit_par1;
                    foe.blows.back().inferno_born = missile.born;
                }
                if (taken.hit && missile.owner >= 0) foe.shot_by.push_back(missile.owner);
                if (taken.hit && missile.info) foe.struck_by(info.hit_class, taken.monster_crit);
            }
            if (hit_func == 19 && missile.skill >= 0) foe.marked = { missile.skill, missile.level };   // FUN_005ab110
            if (info.return_fire && missile.owner >= 0) foe.fired_by.push_back(missile.owner);
            // Hits 55 and 50 return 2 whatever their CollideKill (FUN_005acb60, FUN_005ac800): on through.
            // Hit 12 (FUN_005aa730: chain lightning) returns 3 too, with or without a unit to chain to: damage and it ends.
            // Its chain (the next unit within sHitPar1, a copy with +0x28 less 1) needs data +0x28 over 1: a skill's do
            // sets it (do 26, FUN_005ca1b0: calc1) or the chain itself, and no Missiles row lays a chainlightning.
            // A monster's chainlightning is its A1's MissA1 (+0x28 at 0): the one do-26 skill a MonStats row names is
            // the Wills o' the Wisp's, whose think (FUN_005f39b0) uses no skill. So no monster's chains.
            const bool ends = hit_func == 2 || hit_func == 4 || hit_func == 12 || (hit_func != 55 && hit_func != 50 && info.collide_kill);   // hit 2 returns 3, hit 50 2 too
            // The client's copy meets the unit too (ClientCol, FUN_004d30c0 -> FUN_004d2d70): with
            // CollideKill 0 it flies on, but its ExplosionMissile goes off at its spot first.
            if (!ends && moving && info.client_col && info.explosion && !missile.visual_only) {
                const auto* explosion = info.explosion;
                Missile burst{ explosion, missile.x, missile.y, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(explosion->range, 1)) * 40, {} };
                burst.visual_only = true;
                laid.push_back(std::move(burst));
            }
            return ends;
        }
        return false;
    };
    // Gone into a unit or a wall, its ExplosionMissile plays there; run
    // out, only when AlwaysExplode (FUN_004d30c0 -> FUN_004d2d70). An
    // explosion starts at frame 0: RandStart (+0x17c) is read only by the
    // client's grid maker FUN_004ced60, not by FUN_004cdba0 or FUN_0059fa30
    // (missiles.md).
    // One that flies on through units (CollideKill 0) with ClientCol bursts
    // at each unit the client's copy meets (FUN_004d2d70 runs ExplosionMissile
    // before it tests CollideKill, then returns 0); a row with no ClientCol
    // (impfireball, spidergoolay) tests no units there. Not traced: the unit
    // flag the client reads (+0xc4 bit 2) and FUN_004cd310's change to the
    // hit mask; a friendly missile's burst per unit (Fight, not here).
    // As it's laid (hit_as_laid) and at its end Baal Taunt's lightning control (hit 58, FUN_005acdf0;
    // the client's own hit 62, FUN_004d2af0) sends
    // HitSubMissile1 at a random subtile within sHitPar1 (at least 1) of it,
    // drawn x then y on its seed (+0x20) set to {its subtile x, 666};
    // the poison one (hit 59, FUN_005acf20 -> FUN_005a9370) sends it the 8
    // ways of 0x6e2510 / 0x6e24d0's even entries at Param1 << 7, and every
    // sHitPar1'th odd one at Param2 << 7 (FUN_0059fa30 flags 0x14: x 75 / 100). Both lay nothing
    // without an owner (FUN_00552fd0 gates each, FUN_005acdf0 / FUN_005acf20: missile.owner < 0).
    // Hit 36 (FUN_005abf70: the catapults' spike in the air) with no unit: HitSubMissile1 where it is
    // (FUN_0056ede0, its skill and level), whatever its owner; the spike on the ground.
    // Hit 38 (FUN_005ac0a0: the catapults' charged ball): with an owner, a star of its count
    // (Missile::hit_count; FUN_0056d4e0, rules::star_offsets) of HitSubMissile1 from its subtile (flags 3:
    // [5] / [6] its x / y, FUN_0045adf0 / FUN_0045ae20; flag 2, the target that offset on) at the sub's own
    // velocity, its skill and level. Each wanders as Charged Bolt's: the create callback 0x5ac040 is
    // FUN_005c9290's path type 10 on {its target x, 666} (FUN_00650e40), with no index added and its frames
    // at most 255, uncut (catapultchargedballbolt's Range is 20): Missile::bolt 0.
    // Hit 14 (FUN_005aabb0: a meteor), with an owner and a skill: a HitSubMissile1 on every sHitPar2th of the eighteen spots,
    // burning for its skill's frames; its blast is area_hit's.
    // Hit 40 (FUN_005ac250: the spike ball): with an owner, FUN_005d5bf0 for its count and a quarter of it:
    // rules::scatter_targets round its target point (FUN_0056d2c0: a missile made at a point aims a subtile on),
    // on its own seed; each spot gets one HitSubMissile1 from it (flags 0x420: from its spot, the target
    // as is), its Range the frames to get there (flag 0x400, FUN_0056ee90: FUN_006417f0's distance, at least
    // 1, << 16 over the path velocity << 4).
    // 0x4ccd20 and its star 0x4c71f0: the client's hit 46.
    const auto hit_spawn = [&](Missile& missile) {
        if (missile.info && missile.info->hit_func == 15 && missile.goo_frames > 0) { leave_goo(missile); return; }
        const auto* sub = missile.info ? missile.info->hit_sub_info : nullptr;
        if (!sub) return;
        const int hit_func = missile.info->hit_func;
        const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
        const float from_x = (float(at_x) + 0.5f) / 5, from_y = (float(at_y) + 0.5f) / 5;
        const bool monsters = !missile.friendly && !missile.visual_only;   // a player's goes off in Fight::burst
        if (hit_func == 4) {
            arrow_burst(missile);
            return;
        }
        if (monsters && hit_func == 36) {
            laid.push_back(missile_from(missile, *sub, missile.x, missile.y, 0, 0, now_ms));
            return;
        }
        if (missile.owner < 0) return;
        if (monsters && hit_func == 2) {
            plague_ring(missile, at_x, at_y);
            return;
        }
        if (monsters && hit_func == 25) {
            eight_ring(missile, at_x, at_y);
            return;
        }
        if (monsters && hit_func == 14 && missile.fire_frames) {        // FUN_005aabb0 -> FUN_005aaa90
            const auto stride = std::size_t(std::max(missile.info->hit_par2, 1));
            for (std::size_t spot = 0; spot < std::size(d2d::rules::kMeteorFires); spot += stride) {
                const auto& [off_x, off_y] = d2d::rules::kMeteorFires[spot];
                Missile fire = missile_from(missile, *sub, from_x + float(off_x) / 5, from_y + float(off_y) / 5, 0, 0, now_ms);
                fire.row = d2d::rules::row_damage(sub->etype, sub->emin, sub->emax, sub->emin_lev, sub->emax_lev, sub->hitshift, sub->elen, sub->elen_lev, missile.level);
                if (*missile.fire_frames > 0) fire.dies = now_ms + std::uint32_t(*missile.fire_frames) * 40;
                fire.unseen = missile.info->clt_hit == 50;   // the client lays its own (FUN_004d0b90)
                laid.push_back(std::move(fire));
            }
            return;
        }
        if (monsters && hit_func == 38 && missile.hit_count) {
            const float speed = missile_speed(*sub, missile.level);
            for (const auto& [off_x, off_y] : d2d::rules::star_offsets(*missile.hit_count)) {
                const float span = std::max(std::hypot(float(off_x), float(off_y)), 0.01f);
                Missile bolt = missile_from(missile, *sub, from_x, from_y, float(off_x) / span * speed, float(off_y) / span * speed, now_ms);
                bolt.aim_at = offset_target(missile.x, missile.y, off_x, off_y);
                bolt.bolt = 0;
                // The charged ball's bolts name Charged Bolt, so their record is that skill's, not the row's
                // (FUN_0064b860); its SrcDam is 0, so no share of the owner's damage.
                if (const auto* damaging = skills ? record_skill(*skills, *sub, skills->get(missile.skill)) : nullptr)
                    bolt.src = skill_missile_blow(*skills, *sub, *damaging, bolt.level, missile.src.level, {});
                laid.push_back(std::move(bolt));
            }
            return;
        }
        if (monsters && hit_func == 40 && missile.hit_count) {
            const int origin_x = level.world_x * 5, origin_y = level.world_y * 5;
            const int to_x = missile.aim_at ? int(std::floor(missile.aim_at->first * 5)) : at_x + 1;
            const int to_y = missile.aim_at ? int(std::floor(missile.aim_at->second * 5)) : at_y + 1;
            const int velocity = d2d::rules::missile_velocity(sub->vel, sub->vel_lev, missile.level);
            if (!missile.seed) missile.seed.emplace();       // set anew from the target below
            const auto spots = d2d::rules::scatter_targets(*missile.seed, { origin_x + at_x, origin_y + at_y }, { origin_x + to_x, origin_y + to_y },
                                                           *missile.hit_count, *missile.hit_count / 4);
            for (const auto& [spot_x, spot_y] : spots) {
                const int off_x = spot_x - origin_x - at_x, off_y = spot_y - origin_y - at_y;
                const float span = std::max(std::hypot(float(off_x), float(off_y)), 0.01f), speed = missile_speed(velocity);
                Missile spike = missile_from(missile, *sub, from_x, from_y, float(off_x) / span * speed, float(off_y) / span * speed, now_ms);
                spike.aim_at = offset_target(missile.x, missile.y, off_x, off_y);
                lob(level, spike);                            // the client's hit 47 (FUN_004d0a80 -> FUN_004c7700) throws the same
                laid.push_back(std::move(spike));
            }
            return;
        }
        if (hit_func != 58 && hit_func != 59) return;
        const int spread = std::max(missile.info->hit_par1, 1);
        if (missile.info->hit_func == 58) {
            d2d::rules::Rng spot{ std::uint32_t(at_x) };
            int spot_x = at_x - spread + spot(2 * spread + 1);
            int spot_y = at_y - spread + spot(2 * spread + 1);
            const float speed = missile_speed(*sub, missile.level);
            // FUN_0059fa30 (0x59fbbe): moving, with no target unit, a spot on its start subtile goes to (+1, +1).
            if (speed != 0 && spot_x == at_x && spot_y == at_y) { ++spot_x; ++spot_y; }
            const float to_x = float(spot_x) + 0.5f, to_y = float(spot_y) + 0.5f;
            const float dx = to_x / 5 - missile.x, dy = to_y / 5 - missile.y, span = std::max(std::hypot(dx, dy), 0.01f);
            laid.push_back(missile_from(missile, *sub, missile.x, missile.y, dx / span * speed, dy / span * speed, now_ms));
            laid.back().aim_at = { missile.x + dx, missile.y + dy };
            return;
        }
        spokes(missile, *sub, missile.x, missile.y, at_x, at_y, 0, 2, sub->param1, 0);
        spokes(missile, *sub, missile.x, missile.y, at_x, at_y, 1, spread, sub->param2, 0);
    };
    // Do 34 hands the one it just made to FUN_005adf10 (0, 1) (0x5b0620), so it hits as it's laid, and again a frame on
    // as its Range (1) ends. The client's (0x4d6298: FUN_004d2d70) is freed by its first hit: what the second lays goes unseen.
    const auto hit_as_laid = [&] {
        static_cast<void>(client_unit_seed(level, room_of(level, laid.back().x, laid.back().y)));   // its client unit's, before its bolts'
        Missile control = laid.back();                   // a copy: its hit adds to `laid`
        laid.back().unseen = true;
        hit_spawn(control);
    };
    // The client's hit 33 (FUN_004d07e0: mephistoflyingrocksbig's) as it goes off (FUN_004d2d70): its
    // data +0x28 (the count do 26 gave it) CltHitSubMissile1s (flags 0x102) from where it is, each a
    // rand(5) + 1 for its record +0x30, then aimed rand(2n + 1) - n subtiles off on each axis (both 0:
    // x rand(n) + 1), n cHitPar1 (at least 3), its way that offset; all on its client seed (+0x20).
    const auto rock_shards = [&](Missile& missile) {
        const auto* shard = missile.info ? missile.info->clt_hit_subs[0] : nullptr;
        if (!shard || missile.info->clt_hit != 33) return;
        if (!missile.client_seeded) {
            missile.client_seed = client_unit_seed(level, room_of(level, missile.x, missile.y));
            missile.client_seeded = true;
        }
        auto& seed = missile.client_seed;
        const int spread = std::max(missile.info->clt_hit_pars[0], 3);
        const float speed = missile_speed(*shard, missile.level);
        for (int made = 0; made < missile.clt_count[0]; ++made) {
            (void)seed(5);                                          // record +0x30
            int off_x = int(seed(2 * spread + 1)) - spread;
            const int off_y = int(seed(2 * spread + 1)) - spread;
            if (off_x == 0 && off_y == 0) off_x = int(seed(spread)) + 1;
            const float length = std::max(std::hypot(float(off_x), float(off_y)), 0.01f);
            Missile small = missile_from(missile, *shard, missile.x, missile.y, float(off_x) / length * speed, float(off_y) / length * speed, now_ms);
            small.visual_only = true;
            small.aim_at = std::pair{ missile.x + float(off_x) / 5, missile.y + float(off_y) / 5 };
            small.way_x = off_x; small.way_y = off_y;
            small.subtile_x = int(std::floor(missile.x * 5)); small.subtile_y = int(std::floor(missile.y * 5));
            toss(level, small, 0);
            laid.push_back(std::move(small));
        }
    };
    // The client's hit 18 (FUN_004cf9b0, Meteor's centre as it goes off), from its subtile: cHitPar1
    // CltHitSubMissile1s (meteorexplode) at the cross 0x6db0ec / 0x6db0d8 [i % 5] (flags 0x4001: unlit);
    // a CltHitSubMissile2 (whitelightmissile) on it, light radius 12 (flags 0x8001); cHitPar2 CltHitSubMissile3s
    // (firemedium) at 0x6db090 / 0x6db048 [i % 18], then cHitPar3 CltHitSubMissile4s going on down those (flags
    // 0xc001: unlit). Flag 0x8000's Range is the skill's (clt_hit_range).
    const auto meteor_hit = [&](const Missile& missile) {
        if (!missile.info || missile.info->clt_hit != 18) return;
        static constexpr std::array<int, 5> kCrossX{ 0, 4, 0, -4, 0 }, kCrossY{ 0, 0, 4, 0, -4 };
        static constexpr std::array<int, 18> kScatterX{ 2, -2, 0, 0, -3, 0, 3, -1, 1, -1, 2, -4, -3, -1, 0, 1, 3, 4 };
        static constexpr std::array<int, 18> kScatterY{ -2, -2, 2, 5, 3, 3, 3, 2, 1, -1, -1, -2, -2, -3, -4, -3, -3, -2 };
        const auto& rows = missile.info->clt_hit_subs;
        const auto& counts = missile.info->clt_hit_pars;
        const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
        const auto lay = [&](const GameData::MissileInfo& row, int off_x, int off_y, int light, bool skill_range) {
            Missile piece = missile_from(missile, row, (float(at_x + off_x) + 0.5f) / 5, (float(at_y + off_y) + 0.5f) / 5, 0, 0, now_ms);
            piece.visual_only = true;
            piece.light = light;
            if (skill_range) piece.dies = now_ms + std::uint32_t(std::max(missile.clt_hit_range, 0)) * 40;
            laid.push_back(std::move(piece));
        };
        if (rows[0])
            for (int made = 0; made < counts[0]; ++made) lay(*rows[0], kCrossX[std::size_t(made % 5)], kCrossY[std::size_t(made % 5)], 0, false);
        if (rows[1]) lay(*rows[1], 0, 0, rows[1]->light > 0 ? 12 : 0, true);
        int scattered = 0;
        if (rows[2])
            for (; scattered < counts[1]; ++scattered) lay(*rows[2], kScatterX[std::size_t(scattered % 18)], kScatterY[std::size_t(scattered % 18)], 0, true);
        if (rows[3])
            for (const int last = scattered + counts[2]; scattered < last; ++scattered)
                lay(*rows[3], kScatterX[std::size_t(scattered % 18)], kScatterY[std::size_t(scattered % 18)], 0, true);
    };
    std::erase_if(ms_, [&](Missile& missile) {
        // Each client unit takes its seed as it's made (FUN_00465fd0 via FUN_00466730): the room's stream
        // steps once a missile, in the order they come, whether its do draws from it or not. The server's
        // alone (unseen) are no client's units.
        if (!missile.client_seeded && !missile.unseen) {
            missile.client_seed = client_unit_seed(level, room_of(level, missile.x, missile.y));
            missile.client_seeded = true;
        }
        const bool over = spent(missile);
        if (std::exchange(laid_control, false)) hit_as_laid();
        if (!over) return false;
        if (now_ms >= missile.dies || missile.flight_over) {
            const std::size_t before = laid.size();
            hit_spawn(missile);
            if (missile.unseen && missile.info && (missile.info->hit_func == 58 || missile.info->hit_func == 59))
                for (auto& bolt : std::span(laid).subspan(before)) bolt.unseen = true;
            area_hit(missile);                           // FUN_005adf10(0, 1): hit 1 or 24 with no unit
            armageddon(missile);                         // hit 56 the same
            spike_burst(missile);                        // and hit 13
        }
        if (now_ms < missile.dies || (missile.info && missile.info->always_explode)) {
            rock_shards(missile);
            meteor_hit(missile);
            client_missile_hit(client, missile, now_ms < missile.dies && !missile.flight_over);
        }
        // A sight goes off with nothing, but the client's spidergoolay (hit 15, FUN_004e2d40's): AlwaysExplode, so
        // FUN_004d2d70 leaves its ExplosionMissile, the puddle seen.
        if (const auto* explosion = missile.info ? missile.info->explosion : nullptr; explosion && (!missile.visual_only || missile.info->hit_func == 15) && missile.goo_frames == 0 && (now_ms < missile.dies || missile.info->always_explode)) {   // the goo itself is there
            Missile burst{ explosion, missile.x, missile.y, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(explosion->range, 1)) * 40, {} };
            burst.visual_only = true;
            laid.push_back(std::move(burst));
        }
        return true;
    });
    std::ranges::move(laid, std::back_inserter(ms_));
    for (const int owner : unseen_owners) undrawn(owner);
}

}  // namespace d2d::game
