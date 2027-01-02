// SPDX-License-Identifier: GPL-3.0-or-later
// Act 5's think inputs (rules/thinks/act5.hpp reads them), the traps' and
// the rest the levels place.
#include "ai.hpp"
#include "ai/units.hpp"
#include "level.hpp"

#include "gamedata.hpp"
#include "internal.hpp"
#include "spawning.hpp"

#include <monsters.hpp>
#include <quests_act5.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdlib>
#include <optional>
#include <span>
#include <string>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

struct Act5Ai : ThinkCtx {
    [[nodiscard]] int bin_base(std::size_t bin_id) const {
        if (bin_id < game_data.mon_bin.size()) return int(game_data.mon_bin[bin_id]);
        return game_data.mon_bin.empty() ? int(bin_id) : -1;
    }
    [[nodiscard]] int base_of(const Monster& other) const {
        return other.type >= 0 && std::size_t(other.type) < game_data.monsters.types.size()
                 ? game_data.monsters.types[std::size_t(other.type)].base : -1;
    }
    [[nodiscard]] static bool mode_dead(const Monster& other) { return other.mode == "DT" || other.mode == "DD"; }
    [[nodiscard]] static bool mode_live(const Monster& other) { return !other.gone && !mode_dead(other); }
    // The Minion's command's unit (its in reach by melee) and its last
    // frame: only Cry Help sends a minion one.
    void minion() {
        if (monster.ai_command != 1 || monster.command_foe < 0) return;   // not under Cry Help
        input.command_unit = std::ranges::any_of(foes, [&](const Foe& sent) { return sent.id == monster.command_foe && sent.alive; });
        input.command_until = monster.command_until;
    }
    void succubus() { input.target_player = !target->pet && !target->monster; }
    // The Overseer's search (FUN_005e26d0; Nihlathak's too, FUN_005ee5d0) over
    // the near order: friendly (FUN_00554200) live minions (base 0x1c5) not in
    // Bloodlust (state 0x8d, the whip's), counted; the first under half life
    // within 24 (squared 0x240; Nihlathak's 0), the first not special (data
    // +0x16 & 8, FUN_005a0180) within 20 (0x190; his 25, 0x271).
    void minion_search(int hurt_reach, int free_reach) {
        const int minion = bin_base(0x1c5);
        const auto lusted = [&](const Monster& other) {
            const auto* lust = game_data.skills.get(other.curse.skill);             // a curse state: put_state's curse slot
            return lust && lust->srvdofunc == d2d::rules::ServerDoFunction::kOverseerWhip && now_ms < other.curse.until;
        };
        for (const int found : near_order([&](const Monster& other) {
                 const int base = base_of(other);
                 return &other != &monster && base >= 0 && base == minion && mode_live(other)
                     && d2d::rules::friends(monster.align, other.align) && !lusted(other);
             })) {
            const auto& other = pack[std::size_t(found)];
            ++input.young;
            const int off_x = subtile(other.unit.x) - x, off_y = subtile(other.unit.y) - y, squared = off_x * off_x + off_y * off_y;
            const int life = other.life_pct();
            if (kin < 0 && squared <= hurt_reach && life < 50) kin = found;
            if (aid < 0 && squared <= free_reach && (other.boss == d2d::rules::Boss::none || other.boss == d2d::rules::Boss::minion)) aid = found;
        }
        input.hurt_minion = kin >= 0; input.free_minion = aid >= 0;
    }
    // The Overseer's warcry goes at the unit that last struck at it
    // (FUN_005de830: unit +0xa0, not dying or dead, its enemy).
    void overseer() {
        minion_search(0x240, 0x190);
        const auto struck = std::ranges::find(foes, monster.struck_by, &Foe::id);
        if (monster.struck_by != -1 && struck != foes.end() && struck->alive && !struck->friend_of(monster.align)) {
            input.attacker = true;
            second = &*struck;
        }
    }
    // Nihlathak's Corpse Explosion (FUN_0056e390): the first unused,
    // corpseSel DD corpse within 10, squared subtile distance <= 100.
    void nihlathak() {
        monster.quest_think = true;                       // FUN_005ee5d0's first call: FUN_0058bc40 (World::act5_update)
        minion_search(0, 0x271);
        corpse = first_near([&](const Monster& other) {
            const int off_x = subtile(other.unit.x) - x, off_y = subtile(other.unit.y) - y;
            return !other.gone && other.mode == "DD" && !other.corpse_used && !other.shatter
                && other.type >= 0 && std::size_t(other.type) < game_data.monsters.types.size()
                && game_data.monsters.types[std::size_t(other.type)].corpse_sel && off_x * off_x + off_y * off_y <= 100;
        });
        input.corpse = corpse >= 0;
    }
    // The spawner's (FUN_005e2b70 via FUN_005dd0b0 mode 1) counts near living minions and suicide minions
    // (0x1cd) not under Confuse / Attract / Conversion (FUN_006259b0 0).
    void minion_spawner() {
        const int minion = bin_base(0x1c5);
        const int suicide = bin_base(0x1cd);
        input.young = int(near_order([&](const Monster& other) {
            const int base = base_of(other);
            return &other != &monster && mode_live(other) && base >= 0 && (base == minion || base == suicide) && other.align == 0;
        }).size());
    }
    // The Ancients: Madawc's Shout on him; which by class, a foe picked (the
    // target), awake (a5q5's record, set by World::act5_update); Talic's state 0x36.
    void ancient() {
        input.skill_state = std::ranges::any_of(monster.states, [&](const Monster::SkillState& held) { return held.skill >= 0 && held.skill == skill_id(game_data, type_info.skill[0]) && now_ms < held.until; });
        input.asleep = monster.asleep;
        input.state36 = monster.uninterruptable();
        input.ancient = type_info.id == "ancientbarb2" ? 1 : type_info.id == "ancientbarb3" ? 2 : 0;
        input.picked = targeted;
        input.self_size = type_info.size; input.target_size = target->size;
    }
    void baal_taunt() { input.target_still = target->neutral; }
    // The evil hut's class (FUN_005e61b0: at its first think with a target, AI control +0x3c still -1): picked from
    // its level's region by FUN_005e6020, a step of its unit seed; ai_state3 holds it + 2 (the think uses +0x14 /
    // +0x18 only). Its Nest's young are MonStats spawn's (FUN_0056e620 takes +0x3c only for a row with none), so
    // the class itself reaches only the client (FUN_00571f90, S->C 0x98).
    void generic_spawner() {
        if (!targeted || monster.ai_state3 != 0 || !spawning || std::size_t(level.id) >= spawning->regions.size()) return;
        const auto& region = spawning->regions[std::size_t(level.id)];
        monster.ai_state3 = d2d::rules::spawner_class(game_data.monsters, region, monster.seed) + 2;
    }
    // The putrid defiler's find (FUN_005dd0b0 mode 1 with FUN_005efa50):
    // the first monster Impregnate takes (FUN_005d2140) within 25
    // (FUN_005dc380), in near-room then newest-unit order; in reach
    // (FUN_00622c40) it casts at it.
    void putrid_defiler() {
        kin = first_near([&](const Monster& host) {
            return &host != &monster && impregnable(game_data, host)
                && d2d::rules::near_distance(subtile(host.unit.x) - x, subtile(host.unit.y) - y, type_info.size) <= 25;
        });
        input.defile = kin >= 0;
        if (kin >= 0) {
            const auto& host = pack[std::size_t(kin)];
            input.reach = d2d::rules::unit_distance(subtile(host.unit.x) - x, subtile(host.unit.y) - y, type_info.size, game_data.monsters.types[std::size_t(host.type)].size) <= type_info.melee_rng + 1;
        }
    }
    // The Imp reads imp1..imp4's aips (MonStats 0x1ec..0x1ef). Its ride
    // word (+0x14) names the siege beast or tower that took it (FUN_005e17e0):
    // found (FUN_00552f60), dead (FUN_005541b0), ridden (FUN_00552fd0), its
    // alignment (FUN_006259b0), its spot; its own alignment first. Riding,
    // its mount found, dead or its alignment (FUN_005e2d80: one branch).
    void imp() {
        if (monster.ai_state == 0 && monster.special != 16) monster.ai_state = -1;   // its init, FUN_005e2fd0 (rules::ai_toggle)
        const int clamped_diff = std::clamp(monster.difficulty, 0, 2);
        for (std::size_t k = 0; k < 4; ++k) {
            const int imp_row = bin_base(0x1ec + k);
            input.imp_aip[k] = imp_row >= 0 && std::size_t(imp_row) < game_data.monsters.types.size()
                             ? game_data.monsters.types[std::size_t(imp_row)].diff[std::size_t(clamped_diff)].aip
                             : std::array<int, 8>{};
        }
        int mount = -1;
        if (monster.special == 16) {
            mount = monster.bound >= 0 && std::size_t(monster.bound) < pack.size() && !pack[std::size_t(monster.bound)].gone ? monster.bound : -1;
        } else if (monster.ai_state != -1) {
            const auto found = std::ranges::find_if(pack, [&](const Monster& other) { return other.id == monster.ai_state && !other.gone; });
            if (found != pack.end()) mount = int(found - pack.begin());
        }
        if (mount >= 0) {
            const auto& ride = pack[std::size_t(mount)];
            input.command_unit = true;
            input.command_busy = mode_dead(ride) || ride.align != 0;
            const bool ride_bound = ride.bound >= 0 && std::size_t(ride.bound) < pack.size() && !pack[std::size_t(ride.bound)].gone;
            input.rider = monster.special == 16 || ride_bound;
            kin = mount;
            input.kin_x = subtile(ride.unit.x); input.kin_y = subtile(ride.unit.y);
        }
        input.riding = monster.riding;
        input.state69 = monster.special != 16 && monster.align != 0;
    }
    // The siege beast's and the barricade tower's rider (FUN_00552fd0) and
    // whether it's dead (FUN_005541b0); the first imp to take on in mode
    // 1's order (FUN_005e1720: alive, BaseId imp1, FUN_00650d70 friends,
    // FUN_006259b0 align 0, ride word -1, within the beast's aip1 / the
    // tower's 20, squared <=).
    void mount_search(int reach) {
        const Monster* rider = monster.bound >= 0 && std::size_t(monster.bound) < pack.size() && !pack[std::size_t(monster.bound)].gone
                             ? &pack[std::size_t(monster.bound)] : nullptr;
        input.rider = rider != nullptr;
        input.command_busy = rider && mode_dead(*rider);
        const int imp = bin_base(0x1ec);
        imp_found = first_near([&](const Monster& other) {
            const int off_x = subtile(other.unit.x) - x, off_y = subtile(other.unit.y) - y;
            const int base = base_of(other);
            return &other != &monster && mode_live(other) && base >= 0 && base == imp
                && d2d::rules::friends(monster.align, other.align) && other.align == 0
                && other.ai_state == -1 && off_x * off_x + off_y * off_y <= reach * reach;
        });
        input.imp_near = imp_found >= 0;
    }
    // The siege beast's own alignment (FUN_006259b0: not 0 under Confuse /
    // Attract / Conversion, Monster::align).
    void siege_beast() {
        input.state69 = monster.align != 0;
        mount_search(input.aip[0]);
    }
    void siege_tower() { mount_search(20); }
    // The arrow traps' level kind is drawn when one first fires there (in
    // range, lined up, past its frame; FUN_005fb650): Act 1's (levels below
    // 40) the spike, else rand(3) on that trap's seed.
    void arrow(int off) {
        if (level.trap_kind < 0 && input.aip[0] <= input.dist && input.dist <= input.aip[1] && std::abs(off) < 3 && monster.ai_state < frame)
            level.trap_kind = level.id < 40 ? 0 : monster.seed(3);
        input.trap_kind = level.trap_kind;
    }
    void right_arrow() { arrow(target_x - x); }
    void left_arrow() { arrow(target_y - y); }
    // The desert turret's lines (FUN_005e0980 at 0x5e0b99 / 0x5e0bcd ->
    // FUN_005fd470 skill 0xcb, 0x5fd66b..0x5fd6d8): non-town near room (FUN_00463740,
    // !FUN_0061ab00) and clear line (FUN_00645910, mask 0x805) to each step
    // and to the target.
    void desert_turret() {
        auto wall = [this](int at_x, int at_y) { return wall805(at_x, at_y); };
        for (std::size_t step = 0; step < input.ray_clear.size(); ++step) {
            const auto& [step_x, step_y] = d2d::rules::kTurretStep[step];
            input.ray_clear[step] = line_usable(x + step_x * input.aip[4], y + step_y * input.aip[4], wall);
        }
        input.usable = line_usable(target_x, target_y, wall);
    }
    // A minion under Cry Help (AI command 1, FUN_0058f730): the unit it's sent
    // at, while that lives, is its target (the Minion think, command kind 1).
    void cry_help_search() {
        if (monster.ai_command != 1 || monster.command_foe < 0) return;
        if (const auto sent = std::ranges::find(foes, monster.command_foe, &Foe::id); sent != foes.end() && sent->alive) {
            target = &*sent;
            best = d2d::rules::ai_distance(int(std::floor(sent->x * 5)) - int(std::floor(unit.x * 5)), int(std::floor(sent->y * 5)) - int(std::floor(unit.y * 5)));
            monster.aware = true;
        }
    }
    // Whether the catapult spotter's catapult is destroyed (FUN_005edf70 -> FUN_005429b0): the class 19 before its
    // own, dead in one of the three rooms behind it. The spots looked at are one, two and three of its own room's
    // sizes from that room's corner, against its TransLvl's way (0x6ea9d0: 0 +y, 1 and 2 +x, 3 -x). game.exe looks in
    // the room up that holds the spot, or in the records of the put-away room whose corner is the spot. d2d keeps a
    // put-away room's monsters where they stood, so such a room is one no longer in LevelState::live, and it counts
    // only from its corner. A catapult's corpse can't be used up (MonStats2 corpseSel 0) and always leaves its
    // record (restore 2), so it's never lost. One that never came up isn't dead: its spotter goes on.
    // Only this level's rooms are looked at: no act 5 map tried had a spotter's three spots in another level.
    void catapult_spotter() {
        input.strike_spot = [part = *this](int at_x, int at_y) { return part.strike_spot(at_x, at_y); };
        static constexpr std::array<std::pair<int, int>, 4> kFacing{ { { 0, 1 }, { 1, 0 }, { 1, 0 }, { -1, 0 } } };
        const int own = room_of(level, unit.x, unit.y);
        if (own < 0 || type_info.trans_lvl < 0 || std::size_t(type_info.trans_lvl) >= kFacing.size()) return;
        const auto rect = level_room(level, std::size_t(own));
        if (!rect) return;
        const auto [way_x, way_y] = kFacing[std::size_t(type_info.trans_lvl)];
        const int catapult = monster.type - 0x13;
        for (int step = 1; step <= 3 && !input.catapult_gone; ++step) {
            const int tile_x = rect->x - way_x * rect->width * step, tile_y = rect->y - way_y * rect->height * step;
            const int room = room_of(level, float(tile_x), float(tile_y));
            if (room < 0) continue;
            const bool room_up = !rooms_in_play || std::size_t(room) >= rooms_in_play->live.size() || rooms_in_play->live[std::size_t(room)];
            const auto there = level_room(level, std::size_t(room));
            if (!room_up && there && (there->x != tile_x || there->y != tile_y)) continue;
            input.catapult_gone = std::ranges::any_of(pack, [&](const Monster& other) {
                return other.type == catapult && !other.gone && mode_dead(other) && room_of(level, other.unit.x, other.unit.y) == room;
            });
        }
    }
    // Where its strike at (at_x, at_y) goes (FUN_005ee040 -> FUN_0064e7e0(its room, &spot, 2, 0x805, 3) ->
    // FUN_0064dea0): the point if its plus is clear of walls, missile walls and doors, else the nearest such spot in
    // rings 3 apart. Each spot's room is looked up from the last one found (0x64e043, 0x64e13c), the first from the
    // spotter's: a point in neither its room nor that one's near list finds none, and the search with it (0x64df1d).
    [[nodiscard]] std::optional<std::pair<int, int>> strike_spot(int at_x, int at_y) const {
        const int own = room_of(level, unit.x, unit.y);
        if (own < 0) return std::nullopt;
        NearHolder current{ &level, std::size_t(own) };
        const auto enter = [&](int spot_x, int spot_y) {
            const auto found = near_room_holder(game_data, *current.level, current.room, spot_x + (level.world_x - current.level->world_x) * 5,
                                                spot_y + (level.world_y - current.level->world_y) * 5, spawning);
            if (found) current = *found;
            return found.has_value();
        };
        if (!enter(at_x, at_y)) return std::nullopt;
        const auto spot = nearest_spot(at_x, at_y, [&](int spot_x, int spot_y) {
            return enter(spot_x, spot_y) && !level.unit_blocked((float(spot_x) + 0.5f) / 5, (float(spot_y) + 0.5f) / 5, 0x805);
        }, 3);
        return spot && enter(spot->first, spot->second) ? spot : std::nullopt;
    }
    // The catapult spotter's strike: its raw skill id in A1 at a point.
    bool catapult_spotter_skill() {
        if (act.act != d2d::rules::MonAct::skill) return false;
        use("A1", act.n);
        monster.skill_x = act.x; monster.skill_y = act.y; monster.at_point = true;
        return true;
    }
    void imp_aim() {
        aim_map_point();
        aim_kin();
    }
    // Wussie (FUN_005ee3c0; a5q2's prisoners): no target. Its cage's portal
    // open: unless one of its cage has gone through, 4 or more off it it
    // walks at it 70 % (FUN_005dec80 flags 7: one that can't set off has
    // sight forced, then walk_failed), else rand(100) < 10 wanders 4, else
    // stands 10; there (or after the first) it's gone through. Else a
    // player within 16: its door broken, the portal opens (FUN_005888d0),
    // still caged it cries (FUN_00588dd0; rand(1000) < 100 its help-me
    // line, RescueQuest::kHelpMe). Then it stands 25.
    // With its door broken it goes into list 8 (FUN_005b1990, while +0xd0
    // is 0xb: in none), so evil monsters can find it. The portal stands
    // still, so a walk at it is a spot move pathed as at a unit (near 1).
    bool wussie() {
        auto& view = monster.wussie;
        if (view.portal) {
            if (!view.cage_left && d2d::rules::ai_distance(view.portal_x - x, view.portal_y - y) >= 4) {   // FUN_005dc5c0
                if (monster.seed(100) < 70) {
                    unit.goal_x = (float(view.portal_x) + 0.5f) / 5; unit.goal_y = (float(view.portal_y) + 0.5f) / 5;
                    if (set_off(false, nullptr, true)) return true;
                    monster.force_sight = true;
                    const auto failed = d2d::rules::walk_failed(monster.seed);
                    if (failed.act == d2d::rules::MonAct::idle) idle(failed.n); else walk_to(failed.x, failed.y, false);
                    return true;
                }
                if (monster.seed(100) < 10) { const auto wander = d2d::rules::think_wander(monster.seed, 4); walk_to(wander.x, wander.y, false); return true; }
                idle(10);
                return true;
            }
            view.left = true;
            monster.gone = true;
            return true;
        }
        if (view.player) {
            if (view.door_broken) { view.open_portal = true; monster.listed = true; }
            else { view.cried = true; monster.help_sound = monster.seed(1000) < 100; }
        }
        idle(25);
        return true;
    }
    // BaalThrone (134, FUN_005ef320; AI control +0x14 the waves sent, +0x18
    // flags, +0x1c the frame of the next think): till then it stands. With
    // no other living friendly monster within 64 subtiles (FUN_005dd0b0
    // mode 3 -> FUN_005dc870: FUN_00554200/00650d70 friends and near_distance < 0x40):
    // flag 1 set, the next of five waves (FUN_005ef210: skill 286 in S3 at
    // 13 subtiles south, its Subject the wave's superunique 61..65; 100
    // frames on, flag 2, flag 1 off), or after the fifth he turns into
    // baalcrabstairs (FUN_00574370(0x22f), think BaalToStairs) and stands 5;
    // flag 1 unset, skill 285 (Baal Corpse Explode) in S3, flag 1, 250
    // frames on, and unit event 0x10 (FUN_00553380: the client plays its
    // Taunt). Before that cast the client is sent the next wave's class
    // (S->C 0xa4, FUN_00571c00: the superunique's +4; after fallenshaman5
    // and unraveler5 fallen5 and skmage_cold3 too) to load its art: d2d
    // loads a unit's when it comes. With others near: Skill1 (Decrepify) in
    // Sk1mode at the target, unless he's in its aurastate (+0x80, none) or
    // the target in its auratargetstate (+0x82), on seed(100) < aip1; else
    // stands 10. Its srvdo 141 (FUN_005d2e80): each corpse
    // within Param5 (40) + (lvl - 1) x Param6 (0) subtiles (FUN_0056dcc0,
    // flags 0x3002) goes up as Corpse Explosion (FUN_005c50b0 ->
    // FUN_005c4df0), whose damage is calc1..calc2 % of its life: the row
    // has neither, so it hurts no one (bugs.md); the corpses are spent.
    // The corpses are FUN_0056dcc0's (flags 0x3002, radius 40): baal_corpse_spent.
    // They're spent on S3's action frame (FUN_0056f7f0 runs the do-func).
    bool baal_throne() {
        // 0x5ef34d passes (frame - ai_state3) < 0 to FUN_005de080 -> FUN_005416b0,
        // which clamps the next event frame to frame + 1.
        if (frame < monster.ai_state3) { idle(1); return true; }
        const bool others = first_near([&](const Monster& other) {
            return &other != &monster && mode_live(other) && d2d::rules::friends(monster.align, other.align)
                && d2d::rules::near_distance(subtile(other.unit.x) - x, subtile(other.unit.y) - y, type_info.size) < 0x40;
        }) >= 0;
        const auto has_state = [&](const std::string& state_name) {
            if (state_name.empty()) return false;
            const auto matches = [&](const Monster::SkillState& held) {
                if (held.skill < 0 || now_ms >= held.until) return false;
                const auto* held_row = game_data.skills.get(held.skill);
                return held_row && (held_row->aurastate == state_name || held_row->auratarget == state_name);
            };
            return matches(monster.curse) || matches(monster.self_state) || matches(monster.frenzy)
                || std::ranges::any_of(monster.states, matches);
        };
        if (others) {
            const int curse = skill_id(game_data, type_info.skill[0]);
            const auto* row = curse > 0 ? game_data.skills.get(curse) : nullptr;
            if (curse <= 0 || !target || !row || has_state(row->aurastate)
                || (!row->auratarget.empty() && std::ranges::contains(target->states, row->auratarget))
                || monster.seed(100) >= per_difficulty.aip[0]) {
                idle(10);
                return true;
            }
            monster.chase = target->id;
            turn_to(unit, subtile(target->x), subtile(target->y));
            monster.skill = curse;
            set_mode(game_data, monster, type_info.sk_mode[0], now_ms);
            monster.skill_x = subtile(target->x); monster.skill_y = subtile(target->y);
            return true;
        }
        if (monster.ai_state2 & 1) {
            if (monster.ai_state >= 5) { monster.baal_leaves = true; idle(5); return true; }
            if (monster.ai_state < 0) return true;
            monster.baal_wave = 61 + monster.ai_state;
            set_mode(game_data, monster, "S3", now_ms);
            monster.skill = -1;
            monster.next_act = monster.mode_until;                 // the cast plays out before the next think
            ++monster.ai_state;
            monster.ai_state3 = frame + 100;
            monster.ai_state2 = (monster.ai_state2 | 2) & ~1;
            return true;
        }
        // 0x5ef3a4..0x5ef3cb: waves 0..4 look up SuperUnique 61 + wave and bail early if missing or class < 0.
        if (monster.ai_state >= 0 && monster.ai_state <= 4 && !game_data.superuniques.empty()) {
            const std::size_t su_index = std::size_t(61 + monster.ai_state);
            if (su_index >= game_data.superuniques.size() || game_data.superuniques[su_index].type < 0) return true;
        }
        set_mode(game_data, monster, "S3", now_ms);
        monster.skill = skill_id(game_data, "Baal Corpse Explode");   // 285
        monster.next_act = monster.mode_until;
        monster.ai_state2 |= 1;
        monster.ai_state3 = frame + 250;
        monster.taunt_sound = true;
        return true;
    }
    // BaalToStairs (138, FUN_005ef620 / FUN_005ef5e0): searches near rooms for
    // the Chamber's portal (object 563) within unit_range <= 25 (FUN_006416d0).
    // Within aip1 it enters (FUN_0058e600, state 0x92); else walks with path type 7.
    bool baal_to_stairs() {
        std::vector<int> rooms;
        for (const auto& [room_level, near_room] : near_rooms(game_data, level, unit.x, unit.y))
            if (room_level == &level) rooms.push_back(near_room);
        bool saw_portal = false;
        bool found = false;
        int portal_x = 0;
        int portal_y = 0;
        int best_dist = 0;
        for (const auto& npc : level.npcs) {
            if (npc.object_id != d2d::rules::EveQuest::kChamberPortal) continue;
            saw_portal = true;
            if (!std::ranges::contains(rooms, room_of(level, npc.x, npc.y))) continue;
            const int npc_x = subtile(npc.x);
            const int npc_y = subtile(npc.y);
            const int dist = d2d::rules::unit_range(npc_x - x, npc_y - y, type_info.size, npc.size_x);
            if (dist <= 25) {
                found = true;
                portal_x = npc_x;
                portal_y = npc_y;
                best_dist = dist;
                break;
            }
        }
        if (!saw_portal && monster.chamber_portal) {
            const auto [fallback_x, fallback_y] = *monster.chamber_portal;
            if (std::ranges::contains(rooms, room_of(level, (float(fallback_x) + 0.5f) / 5.f, (float(fallback_y) + 0.5f) / 5.f))) {
                const int dist = d2d::rules::unit_range(fallback_x - x, fallback_y - y, type_info.size, 0);
                if (dist <= 25) {
                    found = true;
                    portal_x = fallback_x;
                    portal_y = fallback_y;
                    best_dist = dist;
                }
            }
        }
        if (!found) { idle(25); return true; }
        if (best_dist < per_difficulty.aip[0]) { monster.baal_in = true; monster.gone = true; return true; }
        monster.next_path_type = 7;
        walk_to(portal_x - x, portal_y - y, false);
        return true;
    }
};

constexpr auto kRows = std::to_array<AiRow>({
    { .ai_name = "SiegeBeast", .prep = &part_as<Act5Ai, &Act5Ai::siege_beast> },
    { .ai_name = "Minion", .search = &part_as<Act5Ai, &Act5Ai::cry_help_search>, .prep = &part_as<Act5Ai, &Act5Ai::minion> },
    { .ai_name = "Succubus", .prep = &part_as<Act5Ai, &Act5Ai::succubus> },
    { .ai_name = "SuccubusWitch", .prep = &part_as<Act5Ai, &Act5Ai::succubus> },
    { .ai_name = "Overseer", .prep = &part_as<Act5Ai, &Act5Ai::overseer>, .aim = &part_as<ThinkCtx, &ThinkCtx::aim_kin> },
    { .ai_name = "MinionSpawner", .prep = &part_as<Act5Ai, &Act5Ai::minion_spawner> },
    { .ai_name = "GenericSpawner", .prep = &part_as<Act5Ai, &Act5Ai::generic_spawner> },
    { .ai_name = "SiegeTower", .prep = &part_as<Act5Ai, &Act5Ai::siege_tower> },
    { .ai_name = "Imp", .prep = &part_as<Act5Ai, &Act5Ai::imp>, .aim = &part_as<Act5Ai, &Act5Ai::imp_aim> },
    { .ai_name = "PutridDefiler", .prep = &part_as<Act5Ai, &Act5Ai::putrid_defiler>, .aim = &part_as<ThinkCtx, &ThinkCtx::aim_kin> },
    { .ai_name = "BaalTentacle", .prep = &part_as<ThinkCtx, &ThinkCtx::baal_rider> },
    { .ai_name = "BaalTaunt", .prep = &part_as<Act5Ai, &Act5Ai::baal_taunt> },
    { .ai_name = "Ancient", .thinks_alone = true, .prep = &part_as<Act5Ai, &Act5Ai::ancient> },
    { .ai_name = "Nihlathak", .thinks_alone = true, .prep = &part_as<Act5Ai, &Act5Ai::nihlathak>, .aim = &part_as<ThinkCtx, &ThinkCtx::aim_map_point> },
    { .ai_name = "ClawViperEx", .prep = &part_as<ThinkCtx, &ThinkCtx::charge_line> },
    { .ai_name = "Sarcophagus", .prep = &part_as<ThinkCtx, &ThinkCtx::nest> },
    { .ai_name = "Trap-RightArrow", .prep = &part_as<Act5Ai, &Act5Ai::right_arrow> },
    { .ai_name = "Trap-LeftArrow", .prep = &part_as<Act5Ai, &Act5Ai::left_arrow> },
    { .ai_name = "DesertTurret", .prep = &part_as<Act5Ai, &Act5Ai::desert_turret>, .aim = &part_as<ThinkCtx, &ThinkCtx::aim_ground> },
    { .ai_name = "NpcBarb", .thinks_alone = true },
    { .ai_name = "HellMeteor", .aim = &part_as<ThinkCtx, &ThinkCtx::aim_ground> },
    { .ai_name = "CatapultSpotter", .prep = &part_as<Act5Ai, &Act5Ai::catapult_spotter>, .skill = &part_as<Act5Ai, &Act5Ai::catapult_spotter_skill> },
    { .ai_name = "Wussie", .thinks_alone = true, .think = &part_as<Act5Ai, &Act5Ai::wussie> },
    { .ai_name = "BaalThrone", .thinks_alone = true, .think = &part_as<Act5Ai, &Act5Ai::baal_throne> },
    { .ai_name = "BaalToStairs", .think_targeted = &part_as<Act5Ai, &Act5Ai::baal_to_stairs> },
});

}  // namespace

const std::span<const AiRow> kAct5Ais{ kRows };

}  // namespace d2d::game
