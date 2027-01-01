// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): bosses' events, deaths, experience and thorns. The rest is in this
// directory.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "gamedata.hpp"
#include "level.hpp"
#include "log.hpp"
#include "npc.hpp"

#include <chat_commands.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <hire.hpp>
#include <item_events.hpp>
#include <merc.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <object_ids.hpp>
#include <overlays.hpp>
#include <pets.hpp>
#include <points.hpp>
#include <rules.hpp>
#include <shatter.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <functional>
#include <limits>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

// FUN_005541b0 == 0 for monsters: not gone and not in DT (0) or DD (12).
bool mode_live(const Monster& monster) {
    return !monster.gone && monster.mode != "DT" && monster.mode != "DD";
}

int mon_bin_row(const GameData& game_data, std::size_t bin_id) {
    if (bin_id < game_data.mon_bin.size()) return int(game_data.mon_bin[bin_id]);
    return game_data.mon_bin.empty() ? int(bin_id) : -1;
}

int mon_bin_id_of(const GameData& game_data, int row) {
    if (row < 0) return -1;
    if (game_data.mon_bin.empty()) return row;
    const auto target = std::size_t(row);
    if (target < game_data.mon_bin.size() && game_data.mon_bin[target] == target) return row;
    if (target > 0 && target - 1 < game_data.mon_bin.size() && game_data.mon_bin[target - 1] == target) return row - 1;
    const auto found = std::ranges::find(game_data.mon_bin, target);
    return found != game_data.mon_bin.end() ? int(found - game_data.mon_bin.begin()) : -1;
}

const d2d::rules::MonType* mon_type_at(const GameData& game_data, int type) {
    return type >= 0 && std::size_t(type) < game_data.monsters.types.size() ? &game_data.monsters.types[std::size_t(type)] : nullptr;
}

// Up, right, down, left: where a boss's ring of bolts leaves.
constexpr std::pair<float, float> kCompass[] = { { 0.f, -1.f }, { 1.f, 0.f }, { 0.f, 1.f }, { -1.f, 0.f } };

// FUN_0064d870 with pattern 1 and mask 0x3c01 at the unit's subtile (FUN_005a3910's spot test, FUN_0064d100):
// the subtile and its four neighbours clear of the level's walls (the five terrain probes) and of every other
// unit's stamp (one plus-shaped crowd test at the corpse's subtile, as the grid holds every unit's stamp).
bool rise_spot_blocked(const Level* level, const Crowd& crowd, std::span<const Foe> foes, const UnitState& self) {
    const int sub_x = int(std::floor(self.x * 5)), sub_y = int(std::floor(self.y * 5));
    for (const auto& [off_x, off_y] : { std::pair{ 0, 0 }, std::pair{ -1, 0 }, std::pair{ 1, 0 }, std::pair{ 0, -1 }, std::pair{ 0, 1 } })
        if (level && level->blocked((float(sub_x + off_x) + 0.5f) / 5, (float(sub_y + off_y) + 0.5f) / 5, 0x0c01)) return true;
    constexpr UnitShape kPlus{ 1, 2, 0x3c01 };
    if (crowd.at((float(sub_x) + 0.5f) / 5, (float(sub_y) + 0.5f) / 5, kPlus, &self)) return true;
    return std::ranges::any_of(foes, [&](const Foe& foe) {
        return foe.alive && !foe.monster && std::abs(int(std::floor(foe.x * 5)) - sub_x) + std::abs(int(std::floor(foe.y * 5)) - sub_y) <= 1;
    });
}

}  // namespace

// Dragon Tail's kick blast (FUN_005d7180 -> FUN_0056bad0 -> FUN_0056b7e0):
// if the caster is still alive (FUN_005541b0), fire = mul_div(phys << 8,
// calc1 + passive_fire_mastery, 100) (FUN_00483360, stat 0x149), record
// flags = 9 (hit | knockback), on every unit within aurarangecalc subtiles
// of the kicked target (integer-subtile area_reach) passing FUN_0056bad0's
// default 0x8583 aurafilter (enemies, living, targetable, not in town),
// through fire resistance (with fire pierce on non-immunes and -100 floor).
auto Fight::dragon_tail(const d2d::rules::Skill& skill, std::size_t target, int phys, std::uint32_t now_ms) -> void {
        if (target < monsters.size()) dragon_tail(skill, monsters[target].unit, phys, now_ms);
    }

// Round the kicked unit's spot (`centre`, a monster's or a hostile player's): the walk's 0x8583 takes a player
// its caster is hostile to too (FUN_00554200), the fire field paired at 17 % (FUN_0057c060) and through their
// magic damage reduction, fire resistance less the pierce and gear absorb (FUN_0057c1e0), with the knockback.
auto Fight::dragon_tail(const d2d::rules::Skill& skill, const UnitState& centre, int phys, std::uint32_t now_ms) -> void {
        if (dead()) return;
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        const auto env = calc_env();
        const int radius = d2d::rules::eval_calc(game_data->skills, skill.aurarange, env, skill.id, lvl);
        if (radius <= 0) return;
        const int mastery = env.stat ? env.stat(d2d::d2s::kPassiveFireMastery) : 0;   // stat 0x149 (FUN_005d7180)
        const int pct = d2d::rules::eval_calc(game_data->skills, skill.calc[0], env, skill.id, lvl) + mastery;
        const int phys_fine = phys > 0 ? int(std::min<std::int64_t>(std::int64_t(phys) * 256, std::numeric_limits<int>::max())) : 0;
        const int fire_fine = phys_fine > 0 ? d2d::rules::mul_div(phys_fine, pct, 100) : 0;
        const int fire_pierce = pierce()[0];
        const int center_x = centre.x.subtile(), center_y = centre.y.subtile();
        const float origin_x = centre.x, origin_y = centre.y;
        lay_sight(skill.clt_missile_abc[0], lvl, centre.x, centre.y, now_ms);   // the client's do 7 (FUN_004f2720): dragontail missile on it
        for (std::size_t i = 0; i < monsters.size(); ++i) {
            if (!d2d::rules::area_reach(monsters[i].unit.x.subtile() - center_x, monsters[i].unit.y.subtile() - center_y, radius)
                || !filter_takes(0x8583u, monsters[i], origin_x, origin_y, monsters[i].align == 2)) continue;
            int fire_res = target_of(i, true, now_ms).res[2];
            if (fire_res < 100) fire_res -= fire_pierce;
            fire_res = std::max(fire_res, -100);
            const int fine = fire_fine > 0 ? d2d::rules::resisted_fine(fire_fine, fire_res) : 0;
            land(i, { .hit = true, .knockback = true, .damage = fine >> 8, .frac = fine & 255, .elemental = fine > 0 }, true, now_ms, player_foe_id());
        }
        for (Hero* other : heroes) {
            if (!may_strike(*other) || !d2d::rules::area_reach(other->player.x.subtile() - center_x, other->player.y.subtile() - center_y, radius)
                || !player_takes(0x8583, other->player.x, other->player.y, false, false, origin_x, origin_y)) continue;
            const auto struck = player_struck(*other);
            int fire_res = struck.res[2];
            if (fire_res < 100) fire_res -= fire_pierce;
            fire_res = std::max(fire_res, -100);
            const int field = int(struck.paired(fire_fine));
            d2d::rules::Blow blow{ .hit = true, .knockback = true };
            if (field > 0) {
                const int fine = d2d::rules::elemental_fine(field, struck.mdr << 8, fire_res, true, struck.absorb_pct[0], struck.absorb_flat[0]);
                blow.elem_raw_fine[0] = field;
                blow.elem_fine[0] = fine;
                blow.elem_took[0] = d2d::rules::elemental_took(field, struck.mdr << 8, fire_res, true, struck.absorb_pct[0], struck.absorb_flat[0]);
                blow.sum = fine;
                blow.damage = std::max(fine, 0) >> 8;
                blow.frac = std::max(fine, 0) & 255;
                blow.elemental = fine > 0;
            }
            land_on_player(*other, blow);
        }
    }

// Each leader's list as it dies (DT's start, FUN_005a6520 -> FUN_0058f6c0: leader_died), handed on or given up. In the
// order they died (Monster::death_seq), not the vector's: a member dead before its leader may be given the list, one
// that dies after it may have been given it first. game.exe does it inside the mode change, so this runs before
// whatever reads or changes a list: the monsters' thinks (Fight::world), take_from_party, monsters_cross, boss_events.
auto Fight::pack_deaths() -> void {
        std::vector<Monster*> died;
        for (auto& monster : monsters)
            if (monster.death_seq != monster.list_seq) died.push_back(&monster);
        std::ranges::sort(died, {}, &Monster::death_seq);
        for (auto* const monster : died) {
            monster->list_seq = monster->death_seq;
            const auto* type_info = mon_type_at(*game_data, monster->type);
            leader_died(monsters, *monster, type_info && type_info->boss_xfer);
        }
    }

// A unit Attract, Conversion, Mind Blast or Revive takes (FUN_0056e580: leave_party) leaves the list it is on now: a
// leader dead before that had its own handed on as its DT started, maybe to this unit.
auto Fight::take_from_party(Monster& taken) -> void {
        pack_deaths();
        leave_party(monsters, taken);
    }

// A unique's mods in the fight (uniques.hpp, monsters.md "Boss mods in
// the fight"), each tick: Lightning Enchanted answers a drop in its life
// with 8 charged bolts (FUN_005a29a0: 4 ways, 2 each, level mlvl / 2,
// wandering as Charged Bolt's) at
// most every 10 frames; 4 frames after it dies (the event 7 its death
// queues), Fire Enchanted's blast and Cold Enchanted's nova
// (FUN_005a2bd0: coldunique, level mlvl / 2).
// 0x5a25f0: fire enchanted's as it dies: its blast four frames on.

// A hit taken in GH fires the bolts 2 frames on (event 7,
// FUN_005a37d0).
// Each monster's mod hooks in the fight (monsters.md "Boss mods in the fight"), incl. mod 34's FUN_005a3840 / FUN_005a3910.
auto Fight::boss_events(std::span<Foe> foes, std::uint32_t now_ms) -> void {
        using d2d::rules::Boss;
        radament_redeems(now_ms);
        pack_deaths();
        for (auto& monster : monsters) {
            const bool boss = monster.boss == Boss::unique || monster.boss == Boss::superunique;
            // 0x5a0120, 0x5a0380: the nine mods, and whether it has any.
            const auto has = [&](int id) { return boss && std::ranges::contains(monster.mods, id); };
            const auto* type_info = mon_type_at(*game_data, monster.type);
            const auto family = d2d::rules::family_mods(type_info ? mon_bin_id_of(*game_data, type_info->base) : -1);
            const bool scarab = std::ranges::contains(family, d2d::rules::umod::scarab), mummy = std::ranges::contains(family, d2d::rules::umod::poisondead);
            // Suicideminion (umod 33, every BaseId 0x1cd by FUN_005b21b0, a whipped
            // minion by its sumumod): hook 1 (FUN_005a3e70) puts it from GH
            // straight into death (FUN_005a7e60 mode 0: no credit); dead, its
            // event 7 four frames on is the blast (FUN_005a3ef0).
            const bool suicide = std::ranges::contains(family, d2d::rules::umod::suicideminion) || std::ranges::contains(monster.mods, d2d::rules::umod::suicideminion);
            if (suicide && !monster.gone && monster.mode == "GH") { monster.hit_points = 0; set_mode(*game_data, monster, "DT", now_ms); }
            const int mlvl = std::max(monster.stats.level, 1);
            // Their 8 charged bolts (FUN_005a29a0 / FUN_005a2ee0): 2 at the subtile
            // beside it each way (0x6e2188 / 0x6e2178), wandering as Charged
            // Bolt's (flags 0x21, FUN_005c9290 with 0 and 1).
            // 0x4ad6e0, 0x4ad890, 0x4ad8e0, 0x4ad920: the client's own, by umod.
            auto charged_bolts = [&](const char* name, int bolt_level) {
                const auto ring = std::make_shared<std::vector<int>>();
                for (const auto& [dir_x, dir_y] : kCompass)
                    for (int k = 0; k < 2; ++k) {
                        const std::size_t made = pending.size();
                        boss_missile(monster, name, dir_x, dir_y, ring, now_ms, bolt_level);
                        if (pending.size() == made) continue;
                        auto& bolt = pending.back();
                        bolt.aim_at = { (std::floor(monster.unit.x * 5) + dir_x + 0.5f) / 5, (std::floor(monster.unit.y * 5) + dir_y + 0.5f) / 5 };
                        bolt.bolt = k;
                    }
            };
            // Scarab (FUN_005a2eb0 / FUN_005a2ee0): into GH or DT, 2 frames on,
            // 8 buglightning (4 ways x 2) at its level, steered as lightning enchanted's.
            if (scarab && monster.mode != monster.fx_mode && (monster.mode == "GH" || monster.mode == "DT")) monster.scarab_due.push_back(now_ms + 2 * 40);
            // Poisonhit (MonUMod 23: the Maggot Queen, uber Andariel), hook 0 (FUN_005a4350 -> FUN_005a3490) at the start
            // of every mode asked for but a get-hit, no unique flag needed: the same 4 x 2 of queenpoisoncloud, at its level.
            const bool clouds = std::ranges::contains(monster.mods, d2d::rules::umod::poisonhit);
            for (; monster.clouds_made < monster.mode_starts; ++monster.clouds_made)
                if (clouds) charged_bolts("queenpoisoncloud", mlvl);
            const bool questcomplete = std::ranges::contains(monster.mods, d2d::rules::umod::questcomplete) || std::ranges::contains(family, d2d::rules::umod::questcomplete);
            if (questcomplete && monster.mode != monster.fx_mode && monster.mode == "DT") quest_death(monster, now_ms);
            if (monster.mode != monster.fx_mode && monster.mode == "DT") death_damage(monster, foes, now_ms);
            // Shatter_on_death (MonUMod 35, every frozenhorror1 by FUN_005b21b0):
            // hook 1 0x5a3a80 puts state 107 (shatter) on it as it dies (mode
            // 0), whatever the kill: no corpse to raise or blow up.
            if (std::ranges::contains(family, d2d::rules::umod::shatter) && monster.mode != monster.fx_mode && monster.mode == "DT") monster.shatter = true;
            // Ai_after_death (MonUMod 34, every reanimatedhorde1 by FUN_005b21b0). Hook 1 (FUN_005a3840) is in
            // set_mode, as it dies. Hook 2 (FUN_005a3910, event 7, `rise_at`): a corpse in DD, no unique, not
            // good, its spot free around the corpse (every hero's side), fewer than 2 rises (AI scratch +0x14),
            // takes skill 0x125 in S1: life full, flags 0x4020000 off, scratch + 1, its think 0x33 frames on
            // (`next_act`); a blocked spot tries again aip1 x 10 + 1 frames on. Srvstfunc 61 (0x5d1bf0)
            // takes the unit flags 0xe off (`rising`); its think (FUN_005e1540) puts them back.
            if (type_info && std::ranges::contains(family, d2d::rules::umod::ai_after_death)) {
                const auto& per_difficulty = type_info->diff[std::size_t(std::clamp(monster.difficulty, 0, 2))];
                // A death animation that ran out while no hero was near (monster_update, which ends it, is not
                // called out of range) is over before event 7 is delivered: the corpse is in DD, as FUN_005a3910 finds it.
                if (!monster.gone && monster.mode == "DT" && now_ms >= monster.mode_until) set_mode(*game_data, monster, "DD", now_ms);
                if (monster.rise_at && now_ms >= monster.rise_at) {
                    monster.rise_at = 0;
                    Crowd crowd_now;
                    crowd_around(crowd_now, monster.unit.x, monster.unit.y);
                    const bool corpse = monster.mode == "DD" && !monster.corpse_used && !monster.shatter;
                    const auto rise = d2d::rules::ai_after_death_rise({
                        .dead = monster.mode == "DT" || monster.mode == "DD", .hidden = monster.corpse_used || monster.shatter,
                        .unique = monster.boss == Boss::unique || monster.boss == Boss::superunique,
                        .blocked = rise_spot_blocked(mon_level ? mon_level : level, crowd_now, foes, monster.unit),
                        .can_raise = corpse && type_info->corpse_sel && type_info->velocity != 0,
                        .alignment = monster.align, .scratch = monster.ai_state, .aip1 = per_difficulty.aip[0] });
                    if (rise.kind == d2d::rules::RiseKind::again) monster.rise_at = now_ms + std::uint32_t(rise.frames) * 40;
                    if (rise.kind == d2d::rules::RiseKind::rise) {
                        d2d::log::info("{} rises again", monster.npc.name);
                        monster.hit_points = monster.stats.hit_points;
                        monster.life_frac = monster.max_life_frac;
                        monster.no_exp = monster.no_drop = false;
                        ++monster.ai_state;
                        monster.rising = true;
                        set_mode(*game_data, monster, "S1", now_ms);
                        monster.thought_ms = now_ms;                       // its think (event 2): the rise's 0x33 frames on
                        monster.next_act = now_ms + std::uint32_t(rise.frames) * 40;
                    }
                }
            }
            // Partydead (MonUMod 15, boneprison1..4 by FUN_005b21b0): hook 1 FUN_005a2d10 as it dies,
            // with an owner (FUN_0058f0d0): each of the owner's minions leaves the group and dies
            // (FUN_0058f380 -> FUN_005a2cc0: FUN_005a7e60 mode 0, no credit), then the owner; the
            // first bone has none, so it falls alone.
            if (std::ranges::contains(family, d2d::rules::umod::partydead) && monster.mode != monster.fx_mode && monster.mode == "DT" && monster.party_owner >= 0) {
                const int owner = std::exchange(monster.party_owner, -1);
                for (auto& other : monsters)
                    if ((other.party_owner == owner || other.id == owner) && &other != &monster) {
                        if (other.party_owner == owner) other.party_owner = -1;
                        if (mode_live(other)) { other.hit_points = 0; set_mode(*game_data, other, "DT", now_ms); }
                    }
            }
            // A shattered death (the client's unit command 8, FUN_004aff60 from LAB_004b053e):
            // freeze (1) and shatter (107) carry States.txt hide and shatter, so the corpse is
            // hidden and can't be picked (FUN_0063a320: corpse_used), its hit class's element
            // becomes 0xa0, and FUN_004afc10 breaks it into ice (rules::shatter_rows) from it.
            // Each stands on the corpse unless its row has a speed (rules::shatter_row_made),
            // for its Range + LevRange at level 1, facing a draw below 64 (FUN_004cd540, flags 0x2020).
            // The draw is on the missile's own client seed (+0x20): its room's client stream stepped once,
            // {low, 666} (FUN_00465fd0, client_unit_seed), each made in turn.
            if (monster.mode != monster.fx_mode && monster.mode == "DT" && (monster.shatter || now_ms < monster.frozen_until)) {
                monster.corpse_used = true;
                monster.hit_class = (monster.hit_class & 0xf) | 0xa0;
                const auto rows = d2d::rules::shatter_rows(1, monster.npc.height, false, now_ms < monster.frozen_until);
                for (const int row : { rows.first, rows.second })
                    if (const auto found = game_data->missiles.find(std::string(d2d::rules::shatter_row_name(row)));
                        found != game_data->missiles.end() && d2d::rules::shatter_row_made(found->second.vel, found->second.vel_lev)) {
                        const int ice_frames = d2d::rules::missile_range(found->second.range, found->second.lev_range, 1);
                        auto client_seed = level ? client_unit_seed(*level, room_of(*level, monster.unit.x, monster.unit.y)) : d2d::rules::Rng{ 1 };
                        const int facing = client_seed(64);
                        Missile ice{ &found->second, monster.unit.x, monster.unit.y, 0, 0, facing, now_ms, now_ms + std::uint32_t(std::max(ice_frames, 1)) * 40, {} };
                        ice.visual_only = true;
                        ice.client_seed = client_seed;
                        ice.client_seeded = true;
                        pending.push_back(std::move(ice));
                    }
            }
            // Killself's event (FUN_005a3aa0): alive, 3 frames on while
            // uninterruptable (state 0x36), else into death (FUN_005a7c20 mode 0:
            // no credit). Its player-owner branch (FUN_005750e0) needs a pet,
            // which FUN_005dfbf0's evil-only pick never gives it.
            if (monster.killself_at && now_ms >= monster.killself_at) {
                monster.killself_at = 0;
                if (mode_live(monster)) {
                    if (monster.uninterruptable()) monster.killself_at = now_ms + 3 * 40;
                    else {
                        monster.hit_points = 0;
                        set_mode(*game_data, monster, "DT", now_ms);
                        killed(std::size_t(&monster - monsters.data()), now_ms, false);
                    }
                }
            }
            const bool into_gh = monster.mode != monster.fx_mode && monster.mode == "GH";
            monster.fx_mode = monster.mode;
            while (!monster.scarab_due.empty() && now_ms >= monster.scarab_due.front()) {
                monster.scarab_due.erase(monster.scarab_due.begin());
                d2d::log::info("{} lets off its bugs' lightning", monster.npc.name);
                charged_bolts("buglightning", mlvl);
            }
            if (mode_live(monster)) {
                // Into GH, hook 1 (FUN_005a37d0, after the mode change) queues event 7
                // two frames on. Struck otherwise (event 4: FUN_0057cee0's soft path, a
                // burner's soft hit too), hook 4 (FUN_005a2ba0) fires at once, but not
                // in GH: it tests mode 3 (FUN_0057cee0 sets GH before its event 4).
                // Event 4 comes of result flag 4 (a landed hit) or 0x4000, its mode the
                // one at the hit (Fight::land, Fight::burn); a burn's or a poison's drop
                // in life raises none.
                bool fire = false;
                if (has(d2d::rules::umod::lightning)) {
                    if (into_gh) monster.bolts_due = now_ms + 2 * 40;
                    if (monster.struck_event) fire = true;
                }
                if (monster.bolts_due && now_ms >= monster.bolts_due) { monster.bolts_due = 0; fire = true; }
                if (fire && now_ms - monster.bolts_at >= 10 * 40) {
                    monster.bolts_at = now_ms;
                    d2d::log::info("{} lets off charged bolts", monster.npc.name);
                    charged_bolts("lightunique", 0);
                }
            } else if (!monster.gone && (boss || mummy || suicide) && !monster.fx_done) {
                if (!monster.fx_at) monster.fx_at = now_ms + 4 * 40;
                else if (now_ms >= monster.fx_at) {
                    monster.fx_done = true;
                    // Poisondead (FUN_005a3800 / FUN_005a2c20): corpsepoisoncloud (155) on its spot at its level,
                    // a standing cloud (srvdofunc 3, CollideKill 0): its Size 1 footprint, one foe a frame, never
                    // the one it struck last (missiles_update's last_unit_rule; tools/emu/standing_rehit.py).
                    if (mummy) {
                        d2d::log::info("{} leaves a poison cloud", monster.npc.name);
                        // 0x4ad510: the client's.
                        boss_missile(monster, "corpsepoisoncloud", 0, 0, std::make_shared<std::vector<int>>(), now_ms, mlvl);
                    }
                    if (has(d2d::rules::umod::fire)) fire_blast(monster, foes, now_ms);
                    if (suicide) suicide_blast(monster, foes, now_ms);
                    if (has(d2d::rules::umod::cold)) {
                        const auto ring = std::make_shared<std::vector<int>>();
                        for (int k = 0; k < 64; ++k) {
                            const auto [aim_x, aim_y] = d2d::rules::kNovaRing[std::size_t(k)];
                            const std::size_t had = pending.size();
                            boss_missile(monster, "coldunique", float(aim_x), float(aim_y), ring, now_ms);
                            if (pending.size() > had) pending.back().aim_at = offset_target(monster.unit.x, monster.unit.y, aim_x, aim_y);   // FUN_0056d400
                        }
                    }
                }
            }
            monster.struck_event = false;
        }
        pack_deaths();                                      // those the mods above killed (killself, suicideminion)
    }

auto Fight::start_show(std::string_view name, float x, float y, std::uint32_t now_ms) -> Missile* {
        const auto found = game_data->missiles.find(std::string(name));
        if (found == game_data->missiles.end()) return nullptr;
        auto& control = missiles.emplace_back();
        control.info = &found->second;
        control.x = x; control.y = y;
        control.born = now_ms; control.dies = now_ms + std::uint32_t(std::max(found->second.range, 1)) * 40;
        control.visual_only = true;
        return &control;
    }

// FUN_005dfbf0: each monster the unit finder takes within radius subtiles
// of the boss (flags 0x583: alive, unit +0xc4 & 4 and & 8, d2d's
// targetable(); not in town, which no boss here is), evil (FUN_006259b0)
// and not diabloclone (0x14d), undead (FUN_0063e990) when the hook asks
// (Blood Raven's), gets killself (MonUMod 21, FUN_005a4850(0x15, 0)), its
// event 7 first + rand(end - first) frames on. Mephisto's
// (FUN_005dfdb0) is mephistodeathcontrol (299) on himself; Radament's also
// radamentdeath (347) at his spot (FUN_0056ede0).
// The finder is FUN_0065a950 / FUN_0065ac70. FUN_0065a6b0 keeps the boss's
// own room when the square of the radius lies inside it; otherwise the
// near list, and FUN_0065a710 lets every room of that list through
// (bugs.md #23). A unit in none of those rooms is missed, however close.
// FUN_0065ac70 walks each room's unit list from its head (room +0x74, next
// at +0xe8). FUN_0064c2c0 inserts at the head (FUN_00619f60), so each room's draws run
// newest first. monsters is oldest first.
// Radament's radamentdeath at his spot is drawn too: its client do 32 (missile_flight.hpp) lays the
// Hands of God; Mephisto's mephistodeathcontrol on him (FUN_005dfdb0), its client do 26 the fire wall
// makers (do 27, laying their fires) and the flying rocks.
auto Fight::quest_death(Monster& boss, std::uint32_t now_ms) -> void {
        const auto row = [&](int bin_row) { return bin_row >= 0 ? mon_bin_row(*game_data, std::size_t(bin_row)) : -1; };
        const auto radament = game_data->missiles.find("radamentdeath");
        if (const auto hands = game_data->missiles.find("radamenthandofgod");
            boss.type == row(0xe5) && radament != game_data->missiles.end() && hands != game_data->missiles.end()) {
            // 0x46ba90: the client's.
            Missile death{ &radament->second, boss.unit.x, boss.unit.y, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(radament->second.range, 1)) * 40, {} };
            death.visual_only = true;                               // a server do 19 / client do 32 row with no cel of its own: what shows is the client's
            death.sub = &hands->second;
            death.owner = boss.id;
            death.seed = d2d::rules::Rng{ spawning.game.next() };     // FUN_0056ede0 -> FUN_0059fa30: a server missile's step
            missiles.push_back(std::move(death));
        }
        if (const auto control = game_data->missiles.find("mephistodeathcontrol"); boss.type == row(0xf2) && control != game_data->missiles.end()) {
            Missile death{ &control->second, boss.unit.x, boss.unit.y, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(control->second.range, 1)) * 40, {} };
            death.visual_only = true;                               // CelFile null: what shows is its client do 26's
            death.owner = boss.id;
            death.level = 1;
            death.seed = d2d::rules::Rng{ spawning.game.next() };     // FUN_0059fa30: a server missile's step
            missiles.push_back(std::move(death));
        }
        // Sights the hook makes on the dying unit at level 1 (FUN_004cd540): Blood Raven's (class 0x10b, FUN_0046b680:
        // her bolts' control, its first due in 50 frames, a smoke and a spirit), Duriel's (0xd3, FUN_0046bb90: the
        // cave-in), the Maggot Queen's (0x11c, FUN_0046bb10), Izual's (0x100, FUN_0046bc10), the rest of Mephisto's (FUN_0046b9a0: the hole, and the blasts over his body),
        // Andariel's (156, FUN_0046ba50), Shenk's (0x1df: his first ball in 25 frames, from the side of his TransLvl) and Baal's (0x220, 0x46bc90).
        // As mephistodonotdraw ends its client hit 34 (0x4ccca0) stops drawing Mephisto (Monster::undrawn).
        struct Sight { int bin_row; const char* name; int count; };
        static constexpr std::array<Sight, 11> kSights{ { { 0x10b, "brdeathcontrol", 50 }, { 0x10b, "brdeathspirits1", 0 }, { 0x10b, "brdeathsmokes1", 0 },
                                                         { 0xd3, "durieldeathcontrol", 0 }, { 0x11c, "queendeathcenter", 0 }, { 0x100, "izual control", 0 }, { 0xf2, "mephistoholedelay", 0 }, { 0xf2, "mephistodonotdraw", 0 },
                                                         { 156, "andycontrol0", 0 }, { 0x1df, "overseercontrol", 25 }, { 0x220, "baalfx control", 0 } } };
        if (missile_direction(boss.unit.facing.now, 16) != boss.unit.dir) face(boss.unit, boss.unit.dir);
        for (const auto& sight : kSights) {
            const auto found = game_data->missiles.find(sight.name);
            if (boss.type != row(sight.bin_row) || found == game_data->missiles.end()) continue;
            auto& made = missiles.emplace_back();
            made.info = &found->second;
            made.x = boss.unit.x; made.y = boss.unit.y;
            made.born = now_ms; made.dies = now_ms + std::uint32_t(std::max(found->second.range, 1)) * 40;
            made.visual_only = true;
            made.owner = boss.id;
            made.level = 1;
            made.dir = boss.unit.facing.now;
            made.clt_count = { sight.count, sight.bin_row == 0x1df ? boss.npc.trans_lvl : 0 };
        }
        const auto subtile = [](float value) { return int(std::floor(value * 5)); };
        // The Countess (class 0x2d, corruptrogue3): the hook's case 0x2d (FUN_0046b710) at her treasure chest
        // (object 371) in her room (FUN_0065a620), else 15 subtiles up and left of her: a towermist (FUN_004cd540,
        // flags 0x420) and a towerchestspawner (0x4cdb40), client missiles with no cel of their own.
        const auto mist = game_data->missiles.find("towermist"), spawner = game_data->missiles.find("towerchestspawner");
        if (boss.type == row(0x2d) && level && mist != game_data->missiles.end() && spawner != game_data->missiles.end()) {
            const int own_room = room_of(*level, boss.unit.x, boss.unit.y);
            const auto chest = std::ranges::find_if(level->npcs, [&](const auto& npc) {
                return npc.root == "objects" && npc.object_id == d2d::rules::object_ids::kLargeChestR && room_of(*level, npc.x, npc.y) == own_room;
            });
            const bool at_chest = chest != level->npcs.end();
            const int at_x = at_chest ? subtile(chest->x) : subtile(boss.unit.x) - 15, at_y = at_chest ? subtile(chest->y) : subtile(boss.unit.y) - 15;
            for (const auto* made : { &mist->second, &spawner->second }) {
                Missile sight{ made, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(made->range, 1)) * 40, {} };
                sight.visual_only = true;
                sight.owner = boss.id;
                missiles.push_back(std::move(sight));
            }
        }
        for (const auto& hook : d2d::rules::killself_hooks(radament != game_data->missiles.end() ? radament->second.range : 0)) {
            if (boss.type != row(hook.monstats_row) || !level) continue;
            const int from_x = subtile(boss.unit.x), from_y = subtile(boss.unit.y);
            const int own_room = room_of(*level, boss.unit.x, boss.unit.y);
            std::vector<int> rooms;
            if (const auto room_rect = own_room >= 0 ? level_room(*level, std::size_t(own_room)) : std::nullopt;
                room_rect && room_rect->x * 5 < from_x - hook.radius && room_rect->y * 5 < from_y - hook.radius
                    && from_x + hook.radius < (room_rect->x + room_rect->width) * 5 && from_y + hook.radius < (room_rect->y + room_rect->height) * 5)
                rooms.push_back(own_room);
            else {
                for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, boss.unit.x, boss.unit.y))
                    if (room_level == level) rooms.push_back(near_room);
            }
            restamp();                                               // the lists as they stand now (FUN_0064c2c0 re-files a unit as it changes rooms)
            std::vector<d2d::rules::RoomUnit> units;
            units.reserve(monsters.size());
            for (const auto& other : monsters) {
                const int off_x = subtile(other.unit.x) - from_x, off_y = subtile(other.unit.y) - from_y;
                const int other_room = room_of(*level, other.unit.x, other.unit.y);
                const bool undead = other.type >= 0 && std::size_t(other.type) < game_data->monsters.types.size() && game_data->monsters.types[std::size_t(other.type)].undead;
                const bool take = std::ranges::contains(rooms, other_room) && other.targetable() && other.align == 0 && other.type != row(0x14d)
                    && off_x * off_x + off_y * off_y <= hook.radius * hook.radius && (!hook.undead_only || undead);
                units.push_back({ other_room, take, other.unit.room_stamp });
            }
            for (const int index : d2d::rules::room_order(units, rooms)) {
                auto& other = monsters[std::size_t(index)];
                const std::uint32_t due = now_ms + std::uint32_t(hook.first + boss.seed(hook.end - hook.first)) * 40;
                if (!other.killself_at || due < other.killself_at) other.killself_at = due;
            }
            d2d::log::info("{} is dead: those about it die with it", boss.npc.name);
        }
    }

// A boss's missile from where it stands, at level mlvl / 2 (at least
// 1), the row's own element (FUN_0064b100 ..).
auto Fight::boss_missile(const Monster& monster, const char* name, float dx, float dy, const std::shared_ptr<std::vector<int>>& ring, std::uint32_t now_ms, int missile_level) -> void {
        const auto found = game_data->missiles.find(name);
        if (found == game_data->missiles.end()) return;
        const auto& missile_info = found->second;
        const int lvl = missile_level > 0 ? missile_level : std::max(monster.stats.level / 2, 1);   // the enchanted mods' mlvl / 2 by default
        const auto damage = d2d::rules::row_damage(missile_info.etype, missile_info.emin, missile_info.emax, missile_info.emin_lev, missile_info.emax_lev, missile_info.hitshift, missile_info.elen, missile_info.elen_lev, lvl);
        d2d::rules::MonStats stats;
        stats.level = monster.stats.level;
        stats.to_hit = monster.stats.to_hit;
        stats.no_hit_roll = !missile_info.to_hit;                   // ToHit 0: no roll (FUN_005adf10)
        // Poison (3) is kept as monster poison is: x 10 makes it 256ths a frame
        // (combat.hpp, FUN_005a4f50's stats 0x39 / 0x3a); the rest in points.
        if (damage.etype == 3) stats.elements[0] = { damage.etype, 100, damage.elo / 10, std::max(damage.ehi / 10, 1), damage.elen, "A2" };
        else if (damage.etype >= 0) stats.elements[0] = { d2d::rules::el_type_of_skill(damage.etype), 100, damage.elo >> 8, std::max(damage.ehi >> 8, 1), damage.elen, "A2" };
        const float speed = missile_speed(missile_info, lvl), distance = std::max(std::hypot(dx, dy), 0.01f);
        Missile x{ &missile_info, monster.unit.x, monster.unit.y, dx / distance * speed, dy / distance * speed, missile_heading(dx, dy), now_ms, now_ms + std::uint32_t(std::max(missile_info.range, 1)) * 40, stats };
        x.struck = ring; x.level = lvl; x.owner = monster.id; x.owner_align = monster.align;
        seed_made(x);
        pending.push_back(std::move(x));
    }

// Umod 33's blast (FUN_005a3ef0): its A1 damage (FUN_006538a0 kind 8:
// MonLvl's A1MinD / A1MaxD), min + rand(max - min) on its seed, as physical
// and, by its aip1 (MonStats +0x56), fire (1) or cold for aip1 frames (2
// up); on its spot (FUN_0056ecb0) suicidefireexplode (427) for fire,
// suicideiceexplode (428) for cold, else suicidecorpseexplode (426)
// (0x5a4002..0x5a414b); everyone within its aip4 (+0x68) subtiles
// (FUN_0057e090, flags 0x581). Every suicideminion row has aip1 15: cold.
auto Fight::suicide_blast(Monster& monster, std::span<Foe> foes, std::uint32_t now_ms) -> void {
        const auto* type_info = mon_type_at(*game_data, monster.type);
        if (!type_info) return;
        const auto& aip = type_info->diff[std::size_t(std::clamp(monster.difficulty, 0, 2))].aip;
        const int low = monster.stats.a1_min, high = monster.stats.a1_max;
        const int pts = high > low ? low + monster.seed(high - low) : low;
        const int element = aip[0];
        const int elem_type = element == 1 ? 0 : element >= 2 ? 2 : -1;
        const int elem_fine = elem_type >= 0 ? pts << 8 : 0;
        const int chill = element >= 2 ? element : 0;
        for (auto& foe : foes) {
            if (!blast_reaches(monster, foe, aip[3])) continue;
            const int scale = d2d::rules::monster_crit(monster.stats.crit, monster.seed) ? 2 : 1;   // FUN_005ad730
            foe.take(d2d::rules::blast_damage(foe.fighter, (pts << 8) * scale, elem_type, elem_fine * scale, chill, monster.stats.prime_evil), monster.id);
        }
        if (element >= 1) death_look(element == 1 ? "suicidefireexplode" : "suicideiceexplode", monster, now_ms);
        death_look("suicidecorpseexplode", monster, now_ms);   // the client's, on top (FUN_004adbc0)
        d2d::log::info("{} blows up ({} physical{})", monster.npc.name, pts, element == 1 ? " + fire" : element >= 2 ? " + cold" : "");
    }

// FUN_0057e090's area: FUN_0065aa40 takes a unit whose subtile is within
// `radius` (dx² + dy² <= r²), then FUN_00645950 the bare line from the
// blast to it (FUN_0064e260) clear of mask 0x805.
auto Fight::blast_reaches(const Monster& monster, const Foe& foe, int radius) const -> bool {
        if (!foe.alive) return false;
        const int from_x = int(std::floor(monster.unit.x * 5)), from_y = int(std::floor(monster.unit.y * 5));
        const int to_x = int(std::floor(foe.x * 5)), to_y = int(std::floor(foe.y * 5));
        if ((to_x - from_x) * (to_x - from_x) + (to_y - from_y) * (to_y - from_y) > radius * radius) return false;
        return !mon_level || !d2d::rules::sight_blocked(from_x, from_y, 0, to_x, to_y, 0, [&](int at_x, int at_y) {
            return mon_level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x805);
        });
    }

// Fire Enchanted's death blast (uniques.hpp fire_blast): physical and
// fire, each a 64th of the roll in 256ths, on everyone within
// difficulty + 4 subtiles.
auto Fight::fire_blast(Monster& monster, std::span<Foe> foes, std::uint32_t now_ms) -> void {
        const auto [low, high] = d2d::rules::fire_blast(monster.stats.hit_points, monster.difficulty);
        const int fine = (low + monster.seed(high - low)) << 6;   // FUN_005a2620: rand(high - low) on its seed (0x5a27d6), << 6 at 0x5a2819
        for (auto& foe : foes) {
            if (!blast_reaches(monster, foe, monster.difficulty + 4)) continue;
            const int hurt = d2d::rules::monster_crit(monster.stats.crit, monster.seed) ? fine * 2 : fine;   // FUN_005ad730
            foe.take(d2d::rules::blast_damage(foe.fighter, hurt, 0, hurt, 0, monster.stats.prime_evil), monster.id);
        }
        for (const char* const look : { "monstercorpseexplode", "fireexplosion" }) death_look(look, monster, now_ms, true);   // FUN_004ad1a0, with row 0x99a's sound
        cues.cue_on(unit_key(kSoundOnMonster, monster.id), "necromancer_corpseexp_1", now_ms, monster.unit.x, monster.unit.y);
        d2d::log::info("{} explodes ({} fire, {} physical)", monster.npc.name, fine >> 8, fine >> 8);
    }

// What the client puts on a soul let go: Redemption's state 99 (setfunc 10, FUN_004d9180) and rest in peace's 172
// (setfunc 17, FUN_004d96b0), the `redemption` missile standing on the corpse.
auto Fight::redeemed_look(const Monster& corpse, std::uint32_t now_ms) -> void {
        cues.cue_on(unit_key(kSoundOnMonster, corpse.id), "paladin_redeemed_soul", now_ms, corpse.unit.x, corpse.unit.y);
        const auto found = game_data->missiles.find("redemption");
        if (found == game_data->missiles.end()) return;
        Missile soul{ &found->second, corpse.unit.x, corpse.unit.y, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(found->second.range, 1)) * 40, {} };
        soul.visual_only = true;
        pending.push_back(std::move(soul));
    }

auto Fight::corpse_guts(const Monster& monster, std::uint32_t now_ms) -> void { death_look("monstercorpseexplode", monster, now_ms); }

auto Fight::death_look(std::string_view missile, const Monster& monster, std::uint32_t now_ms, bool about) -> void {
        const auto found = game_data->missiles.find(std::string(missile));
        if (found == game_data->missiles.end()) return;
        constexpr std::array<std::pair<int, int>, 5> kSpots{ { { 0, 0 }, { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 } } };
        for (const auto& [off_x, off_y] : std::span(kSpots).first(about ? kSpots.size() : 1)) {
            Missile look{ &found->second, monster.unit.x + float(off_x) / 5, monster.unit.y + float(off_y) / 5, 0, 0, 0, now_ms, now_ms + std::uint32_t(std::max(found->second.range, 1)) * 40, {} };
            look.visual_only = true;
            pending.push_back(std::move(look));
        }
    }

// MonStats deathDmg at the death mode's start (FUN_005a6ff0 0x5a7053), by BaseId:
// - 0xd4, the Undead Stygian Dolls: rules::doll_blast on every player within 5 subtiles in a clear line
//   (FUN_0057e090, filter 0x581), and their guts;
// - 0x1b9, the siege beasts (FUN_005a6eb0): the imp riding it casts its Skill1 (Imp Teleport) at the free spot nearest,
//   which lets it off; no such spot, or an imp no longer evil, and it dies too (FUN_0057ccb0);
// - any other (the windows, Baal's clone: FUN_005a6df0): a 32nd of the life of each player in its room, under 3 off and
//   in sight of it (mask 0x3c01).
auto Fight::death_damage(Monster& monster, std::span<Foe> foes, std::uint32_t now_ms) -> void {
        const auto* type_info = mon_type_at(*game_data, monster.type);
        if (!type_info || !type_info->death_dmg) return;
        constexpr std::size_t kUndeadDoll = 0xd4, kSiegeBeast = 0x1b9;
        const auto is_player = [](const Foe& foe) { return foe.alive && !foe.pet && !foe.monster; };
        if (type_info->base == mon_bin_row(*game_data, kUndeadDoll)) {
            const int difficulty = std::clamp(monster.difficulty, 0, 2);
            const int most = type_info->diff[std::size_t(difficulty)].max_hp;
            const auto& levels = game_data->monsters.lvl;
            if (levels.empty()) return;
            const auto& row = levels[std::min(std::size_t(std::max(monster.stats.level, 0)), levels.size() - 1)];
            const auto [low, high] = d2d::rules::doll_blast(type_info->no_ratio ? most : d2d::rules::mul_div(row.hit_points[std::size_t(difficulty)], most, 100), difficulty);
            const int fine = (low + monster.seed(high - low)) << 7;
            for (auto& foe : foes) {
                if (!is_player(foe) || !blast_reaches(monster, foe, 5)) continue;
                const int hurt = d2d::rules::monster_crit(monster.stats.crit, monster.seed) ? fine * 2 : fine;
                foe.take(d2d::rules::blast_damage(foe.fighter, hurt, -1, 0, 0, monster.stats.prime_evil), monster.id);
            }
            corpse_guts(monster, now_ms);
            d2d::log::info("{} blows up ({} physical)", monster.npc.name, fine >> 8);
            return;
        }
        if (type_info->base == mon_bin_row(*game_data, kSiegeBeast)) {
            if (monster.bound < 0 || std::size_t(monster.bound) >= monsters.size()) return;
            auto& rider = monsters[std::size_t(monster.bound)];
            const auto* rider_type = mon_type_at(*game_data, rider.type);
            if (!rider.riding || !mode_live(rider) || !rider_type) return;
            const auto skill = game_data->skills.by_name.find(rider_type->skill[0]);
            const auto* where = mon_level ? mon_level : level;
            Crowd around;
            crowd_around(around, rider.unit.x, rider.unit.y);
            const auto spot = where ? free_spot_near(*where, around, &rider.unit, rider.unit.x.subtile(), rider.unit.y.subtile(), rider.unit.shape.size, 0x3c01) : std::nullopt;
            if (rider.align == 0 && spot && skill != game_data->skills.by_name.end()) {
                rider.skill = rider.skill_sound = skill->second;
                rider.skill_x = spot->first; rider.skill_y = spot->second; rider.skill_unit = -1; rider.at_point = true;
                rider.unit.walking = false;
                set_mode(*game_data, rider, rider_type->sk_mode[0].empty() ? "S1" : std::string_view(rider_type->sk_mode[0]), now_ms);
                rider.struck = false;
            } else {
                rider.hit_points = 0;
                set_mode(*game_data, rider, "DT", now_ms);
                killed(std::size_t(monster.bound), now_ms, false);
            }
            return;
        }
        const Level* here = mon_level ? mon_level : level;
        if (!here) return;
        const int dying_x = monster.unit.x.subtile(), dying_y = monster.unit.y.subtile(), size = type_info->size;
        const auto wall = [&](int at_x, int at_y) { return here->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x3c01); };
        for (auto& foe : foes) {
            if (!is_player(foe) || room_of(*here, foe.x, foe.y) != room_of(*here, monster.unit.x, monster.unit.y)) continue;
            const int player_x = int(std::floor(foe.x * 5)), player_y = int(std::floor(foe.y * 5));
            if (d2d::rules::unit_distance(player_x - dying_x, player_y - dying_y, size, foe.size) >= 3
                || d2d::rules::sight_blocked(player_x, player_y, foe.size, dying_x, dying_y, size, wall)) continue;   // from the player (0x5a6e2a)
            const auto struck = std::ranges::find_if(heroes, [&](const Hero* hero) { return -2 - 2 * hero->id == foe.id; });
            if (struck == heroes.end()) continue;
            const int hurt = int((*struck)->character.stats.values[d2d::d2s::kLife] >> 5);
            foe.take(d2d::rules::blast_damage(foe.fighter, hurt, -1, 0, 0, monster.stats.prime_evil), monster.id);
        }
    }

auto Fight::killed(std::size_t monster_index, std::uint32_t now_ms, bool credit, KillRecord record) -> void {
        auto& monster = monsters[monster_index];
        const auto [players, nearby] = drop_counts();
        if (!credit) {                                      // a monster's kill (FUN_0057e7b0: no player behind it)
            if (!monster.no_drop && mon_type_at(*game_data, monster.type)) loot.drop(monster, spawning.game, now_ms, players, nearby);
            kills.push_back({ monster.type, monster.unit.x, monster.unit.y, monster.stats.level, monster.super, monster.id, 0, monster.align });
            return;
        }
        // Who gets the experience (FUN_0057e990): alone (FUN_00554630 -1:
        // in no party, wherever they stand; FUN_0057e510), the killer; in a
        // party (FUN_005405a0: the killer's party on its level; local co-op is
        // one), its members alive within 80 subtiles of the dead (dx² + dy²
        // <= 0x1900, FUN_0057e5a0) share it by level (rules::party_shares) —
        // one of them leaves it all the killer's, none nobody's.
        Hero& killer = *actor;
        if (!monster.no_exp) merc_share(monster, now_ms);
        if (monster.no_exp) {
        } else if (heroes.size() == 1 || killer.party < 0) {
            gain_exp(monster.stats.exp, monster, now_ms);
        } else {
            std::vector<Hero*> members;
            std::vector<int> levels;
            const auto subtile = [](float value) { return int(std::floor(value * 5)); };
            for (Hero* hero : heroes) {
                if (hero != &killer && hero->party != killer.party) continue;
                act_as(*hero);
                const int dx = subtile(monster.unit.x) - subtile(hero->player.x), dy = subtile(monster.unit.y) - subtile(hero->player.y);
                if (dead() || std::uint32_t(dx * dx + dy * dy) > 0x1900u || members.size() >= 8) continue;
                members.push_back(hero);
                levels.push_back(int(hero->character.stats.get(d2d::d2s::kLevel)));
            }
            if (members.size() == 1) members = { &killer };
            const auto shares = d2d::rules::party_shares(monster.stats.exp, levels);
            for (std::size_t i = 0; i < members.size(); ++i) {
                act_as(*members[i]);
                gain_exp(shares[i], monster, now_ms);
            }
            act_as(killer);
        }
        if (record != KillRecord::none) {                  // both event-9 hooks (kill_events: which kills raise none)
            reanimate_roll(monster);
            kill_events(monster, record, now_ms);
        }
        if (!monster.no_drop && mon_type_at(*game_data, monster.type)) {
            const auto merc_sum = merc_blow ? merc_gear().sum : d2d::rules::StatSum{};
            loot.drop(monster, spawning.game, now_ms, players, nearby, int(merc_sum[std::size_t(d2d::d2s::kMagicFind)]), int(merc_sum[std::size_t(d2d::d2s::kGoldFind)]));
        }
        // 0x5a01e0, 0x5a0200, 0x5a03a0: the SuperUniques row, -1 for any other.
        kills.push_back({ monster.type, monster.unit.x, monster.unit.y, monster.stats.level, monster.super, monster.id, killer.id, monster.align });
    }

// An item's reanimate (stat 155, item event 31 on a kill: FUN_005c09e0): the
// victim a monster but no champion, unique or superunique (FUN_005a0180 mask
// 0xc), summed by MonStats row across the killer's worn gear (FUN_0055b800's
// dedup + FUN_00625500), a draw of rand(100) on the killer's own unit seed
// (FUN_0045c3e0) under that sum; walks FUN_0058f0d0 up the owner chain to the
// owning player (so a merc's gear raises the kill for its player) and hooks
// event 0xd on the victim (FUN_005c0ad0). Each distinct row rolls in turn; the
// first passing row is the one that rises and marks the corpse used (state 0xad).
auto Fight::reanimate_roll(Monster& monster) -> void {
        if (monster.boss == d2d::rules::Boss::champion || monster.boss == d2d::rules::Boss::unique
            || monster.boss == d2d::rules::Boss::superunique)
            return;
        if (merc_blow && !actor->merc) return;
        const auto& items = merc_blow ? actor->character.merc_items : actor->character.items;
        auto& killer_seed = merc_blow ? actor->merc->seed : actor->seed;
        std::vector<std::pair<int, int>> by_row;
        for (const auto& prop : gear_props(*game_data, items)) {
            if (prop.stat != d2d::d2s::kReanimate) continue;
            const auto found = std::ranges::find(by_row, prop.param, &std::pair<int, int>::first);
            if (found != by_row.end()) found->second += prop.value;
            else by_row.emplace_back(prop.param, prop.value);
        }
        for (const auto& [row, chance] : by_row) {
            if (chance < 1) continue;
            if (killer_seed(100) >= chance || monster.reanimate_row >= 0) continue;
            monster.reanimate_row = row;
            monster.reanimate_for = actor->id;
        }
    }

// FUN_00535760 passes over one dying or dead (FUN_005541b0).
auto Fight::game_players() const -> int {
        const auto living = std::ranges::count_if(heroes, [](const Hero* hero) { return hero->character.stats.values[d2d::d2s::kLife] > 0; });
        return d2d::rules::game_players(int(living) + players_elsewhere, players_setting);
    }

// The death (FUN_005a6920) raises event 10 on the victim, then event 9 (kill) on its killer with the victim as the
// other and no record (0x5a6af4..0x5a6aff): a poison's kill too. A hit's kill raises them in FUN_0057c6c0 with the
// hit's record (0x57c945..0x57c970), and none for a record whose result flags have 0x20 (a reflected one: Iron
// Maiden's, thorns'); the killer of a monster's or a pet's kill is that unit, with no gear (KillRecord::none).
// Three of its item handlers top up a pool: item_manaafterkill (stat 138, FUN_005c0130) only on a player killer's mana (0x5c0145);
// item_healafterkill (stat 86, FUN_005c01d0) on any killer's life; item_healafterdemonkill (stat 139, FUN_005c0260) the
// same, the victim a demon (FUN_0063e940: MonStats +0xd & 0x20); item_restinpeace (stat 108, FUN_005c0770) marks the victim. Each
// value is its stat over the killer's gear (rules::event_value), the new pool rules::pool_after_kill, its
// overlay 0x98 (stealmana) / 0x97 (steallife) on the killer (FUN_00621e40).
// Skill on kill (stat 196, FUN_005c0470) rolls with the record the kill carries: none (rolls), a weapon's (hit flag
// 0x20: rolls), another's (none rolled), the victim the other. All four run as the killer's event-9 hooks do, the
// newest key first (worn_hooks; skills.md "Item stats").
auto Fight::kill_events(Monster& monster, KillRecord record, std::uint32_t now_ms) -> void {
        constexpr int kStealLife = 0x97, kStealMana = 0x98;
        if (merc_blow && (!actor->merc || !actor->merc->alive())) return;
        const auto props = gear_props(*game_data, merc_blow ? actor->character.merc_items : actor->character.items);
        auto& values = actor->character.stats.values;
        const auto pool = [](std::int64_t fine) { return int(std::clamp<std::int64_t>(fine, std::numeric_limits<int>::min(), std::numeric_limits<int>::max())); };
        const auto top_up_life = [&](int heal) {
            if (merc_blow) {
                if (const auto life = d2d::rules::pool_after_kill(actor->merc->life_fine(), merc_max_life() << 8, heal)) {
                    actor->merc->set_life_fine(*life);
                    d2d::rules::add_one_shot(actor->merc->one_shots, kStealLife, now_ms);
                }
            } else if (const auto life = d2d::rules::pool_after_kill(pool(values[d2d::d2s::kLife]), pool(values[d2d::d2s::kMaxLife]), heal)) {
                values[d2d::d2s::kLife] = *life;
                d2d::rules::add_one_shot(actor->one_shots, kStealLife, now_ms);
            }
        };
        const auto* type_info = mon_type_at(*game_data, monster.type);
        const bool demon = type_info && type_info->demon;
        const std::array stats{ d2d::rules::kStatManaAfterKill, d2d::rules::kStatSkillOnKill, d2d::rules::kStatRestInPeace, d2d::rules::kStatHealAfterKill, d2d::rules::kStatHealAfterDemonKill };
        for (const auto& hook : worn_hooks(merc_blow, stats)) {
            if (hook.stat == d2d::rules::kStatSkillOnKill)
                item_event_skill(d2d::rules::event_skill(hook), merc_blow, int(&monster - monsters.data()), record != KillRecord::no_record, record == KillRecord::weapon, now_ms);
            else if (hook.stat == d2d::rules::kStatManaAfterKill && !merc_blow) {
                if (const auto mana = d2d::rules::pool_after_kill(pool(values[d2d::d2s::kMana]), pool(values[d2d::d2s::kMaxMana]),
                                                                 d2d::rules::event_value(props, d2d::rules::kStatManaAfterKill))) {
                    values[d2d::d2s::kMana] = *mana;
                    d2d::rules::add_one_shot(actor->one_shots, kStealMana, now_ms);
                }
            } else if (hook.stat == d2d::rules::kStatRestInPeace) {
                // Slain monsters rest in peace (FUN_005c0770): state 172, udead but not hidden, so the body lies there
                // and nothing raises, eats or explodes it.
                monster.corpse_used = true;
                monster.corpse_hide_at = std::numeric_limits<std::uint32_t>::max();
                redeemed_look(monster, now_ms);
            } else if (hook.stat == d2d::rules::kStatHealAfterKill) top_up_life(d2d::rules::event_value(props, d2d::rules::kStatHealAfterKill));
            else if (hook.stat == d2d::rules::kStatHealAfterDemonKill && demon) top_up_life(d2d::rules::event_value(props, d2d::rules::kStatHealAfterDemonKill));
        }
    }

// Event 0xd as the death ends (mode 0's end, 0x5a72b0: into DD) runs
// FUN_005c07a0: on a corpse still usable (FUN_00645510) the row is made at
// it (FUN_005b2f20 radius -1, flags 0x4a: none where it won't fit), the
// player its owner (FUN_0058f030: no PetType list node), alignment 2, its
// think 25 frames on, MonUMod 21 with event 7 1500 frames on; the corpse
// used (state 0xad). States 96 (revive) and 118 on it are their looks.
// It then sets the new unit's +0xc4 bit 31 (0x5c0900) and redoes its pattern
// (FUN_00649ca0 -> FUN_00648580 with the unit's SizeX): 1 -> 3 and 2 -> 4, a pet's
// (Npc::owned_shape; an interact row keeps its own), made before the unit is stamped.
auto Fight::reanimate_rise(std::uint32_t now_ms, const Crowd& crowd) -> void {
        for (auto& corpse : monsters) {
            if (corpse.reanimate_row < 0 || corpse.mode != "DD") continue;
            const int row = std::exchange(corpse.reanimate_row, -1);
            Hero* owner = hero_of(corpse.reanimate_for);
            if (!owner || !corpse.usable_corpse() || row < 0 || std::size_t(row) >= game_data->monsters.types.size()) continue;
            const int from_x = int(std::floor(corpse.unit.x * 5)), from_y = int(std::floor(corpse.unit.y * 5));
            int at_x = 0, at_y = 0;
            if (!spawn_spot(*game_data, *level, crowd, &spawning.levels[level], row, from_x, from_y, -1, room_of(*level, corpse.unit.x, corpse.unit.y), at_x, at_y))
                continue;
            corpse.corpse_used = true;
            sheds_blood(corpse, 5, false, now_ms);                 // state 0xad's look (States setfunc 18, FUN_004d9740)
            death_look("corpseexplosion", corpse, now_ms);
            cues.cue_on(unit_key(kSoundOnMonster, corpse.id), "necromancer_corpseexp_1", now_ms, corpse.unit.x, corpse.unit.y);
            Pet& pet = owner->pets.emplace_back();
            pet.monster = make_monster(*game_data, row, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, rng, corpse.difficulty, true, game_players(), level->id,
                                       d2d::rules::Rng{ spawning.game.next() }, spawning.region(level->id));
            pet.monster.id = spawning.next_monster_id++;
            pet.monster.unit.shape = pet.monster.npc.owned_shape();   // 0x5c0900 bit 31, then FUN_00649ca0's pattern
            pet.monster.align = 2;
            pet.monster.aware = true;
            pet.monster.next_act = now_ms + 25 * 40;
            pet.skill = -1;
            pet.where = level;
            pet.until = now_ms + 1500 * 40;
            pet.killself = true;
            pet.unlisted = true;
            d2d::log::info("{} rises for {}", pet.monster.npc.name, owner->character.name);
        }
    }

// A level gained raises the merc's levelup event (12) after FUN_00572840 (FUN_0057e860, 0x57e979), no other:
// its gear's skills on level-up (death_level_skills).
auto Fight::merc_share(const Monster& monster, std::uint32_t now_ms) -> void {
        auto& header = actor->character.header;
        if (!actor->merc || !actor->merc->alive() || monster.stats.exp <= 0) return;
        const int merc_level = actor->merc_st.level;
        auto award = d2d::rules::kill_award(int(std::min<std::int64_t>(monster.stats.exp, 0x7fffffff)), merc_level, monster.stats.level,
                                            int(merc_gear().sum[std::size_t(d2d::d2s::kAddExperience)]),
                                            game_data->exp_ratio, game_data->exp_ratio_shift, game_data->max_level);
        if (const auto* row = d2d::rules::hireling_row(game_data->rules, header.expansion(), header.merc_type, merc_level)) {   // FUN_0057e3f0: a level's span / 64 at most
            const auto need = [&](std::int64_t at_level) { return std::uint32_t((at_level + 1) * at_level * at_level * row->exp_per_level); };
            award = std::min<std::int64_t>(award, (need(merc_level + 1) - need(merc_level)) >> 6);
        }
        header.merc_exp = d2d::rules::merc_kill_exp(header.merc_exp, award, merc_blow, merc_level,
                                                    int(actor->character.stats.get(d2d::d2s::kLevel)));
        merc_level_stats();
        if (actor->merc_st.level > merc_level) {
            // FUN_0057e860 -> FUN_00572840: the level-up sets its base max life (stat 7, 0x5729d1)
            // and its life (stat 6, 0x5729dc) to the same value, its items' max life left out.
            actor->merc->set_life_fine(actor->merc_st.life * 256);
            d2d::log::info("{}'s mercenary reaches level {}", actor->character.name, actor->merc_st.level);
            death_level_skills(d2d::rules::kStatSkillOnLevelUp, true, -1, now_ms, {});
        }
    }

// The players in the game (game_players: the /players count when it's
// larger) and those of the killer's party alive on the level (FUN_005405a0
// with FUN_005404f0; no party, the killer), for NoDrop (Loot::drop); alone,
// game_players() and 1.
auto Fight::drop_counts() -> std::pair<int, int> {
        if (heroes.size() == 1) return { game_players(), 1 };
        Hero& was = *actor;
        int alive = 0;
        for (Hero* hero : heroes) {
            if (hero != &was && (was.party < 0 || hero->party != was.party)) continue;
            act_as(*hero);
            alive += dead() ? 0 : 1;
        }
        act_as(was);
        return { game_players(), std::max(alive, 1) };
    }

auto Fight::gain_exp(std::int64_t share, const Monster& monster, std::uint32_t now_ms) -> void {
        const auto save_class = std::size_t(std::max(actor->character.character_class, 0));
        const auto exp = d2d::rules::kill_award(int(std::min<std::int64_t>(share, 0x7fffffff)), int(actor->character.stats.get(d2d::d2s::kLevel)), monster.stats.level,
                                                int(actor->psum[d2d::d2s::kAddExperience]), game_data->exp_ratio, game_data->exp_ratio_shift, game_data->max_level);   // item_addexperience: the experience shrine
        const auto before = actor->character.stats;
        const int levels_gained = d2d::rules::gain_exp(actor->character.stats, exp, game_data->exp_next, game_data->class_gains[save_class], game_data->max_level);
        d2d::log::info("{} killed {} (+{} exp){}", actor->character.name, monster.npc.name, exp, levels_gained ? std::format(", level {}", actor->character.stats.get(d2d::d2s::kLevel)) : "");
        if (levels_gained) {
            levelled_up(before, now_ms);
            // The server's unit sound event 2 (FUN_00570880 → FUN_00553380),
            // sent to the player alone as S→C 0x2C; the client plays
            // Sounds.txt 7, cursor_level_up, not placed (FUN_004cb9c0).
            cues.cue(d2d::rules::sound_ids::kCursorLevelUp, now_ms, actor->player.x, actor->player.y);
        }
    }

// The level-up's refill (FUN_00570880: FUN_00625d10 / FUN_00625d60 / FUN_00625db0) reads the maxima at the new
// level: game.exe recomputes the totals keyed on the level stat as it changes (FUN_006266c0, op 2's
// base `level`), so the gear's per-level life, mana and stamina (216, 217, 242) and the shares of
// its per-level vitality and energy (op 9 / op 8) are in them before the refill. rules::gain_exp
// refilled to the old ones; update_fighters keeps item_max[k] as the gear's share it last added,
// so the growth goes into both and the next frame adds nothing twice. The items' max life / mana %
// (76 / 77, op 11) is of the raw maximum, which the level's own gain raised: its share grows too.
// Battle Orders' share raises the current with it in update_fighters. Life only above 0.
// Then the levelup event (12, FUN_0057e510 0x57e58a: every experience gain that moves the level, once however
// many it moves) with no other: the gear's skills on level-up (stat 199) at the player's own spot.
auto Fight::levelled_up(const d2d::d2s::Stats& before, std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        const auto was = panel_stats(*game_data, actor->character.header, actor->character.items, before);
        actor->character.panel = panel_stats(*game_data, actor->character.header, actor->character.items, actor->character.stats);
        const auto& now = actor->character.panel;
        constexpr std::array<std::pair<std::size_t, std::size_t>, 3> kMax{ { { kMaxLife, kLife }, { kMaxMana, kMana }, { kMaxStamina, kStamina } } };
        const std::array<std::int64_t, 2> orders{ actor->bo_life, actor->bo_mana };
        auto& values = actor->character.stats.values;
        for (std::size_t k = 0; k < kMax.size(); ++k) {
            std::int64_t grown = (now.bonus[kMax[k].first] - was.bonus[kMax[k].first]) * 256 + now.per_level_max[k] - was.per_level_max[k];
            if (k < orders.size()) {                      // update_fighters' item_share, of the raw maximum then and now
                const auto share = [&](std::int64_t maximum, const PanelStats& panel) {
                    return (maximum - actor->item_max[k] - orders[k] + panel.max_flat[k] * 256) * panel.max_percent[k] / 100;
                };
                grown += share(values[kMax[k].first], now) - share(before.values[kMax[k].first], was);
            }
            values[kMax[k].first] += grown;
            actor->item_max[k] += grown;
            if (kMax[k].second != kLife || values[kLife] > 0) values[kMax[k].second] = values[kMax[k].first];
        }
        // The level's last step, FUN_0055f500, before its caller's event: each item worn now off and on again.
        gear_worn(now_ms);
        d2d::rules::relink_hooks(gear_hung_props(*game_data, actor->character.items), actor->hook_filing);
        gear_auras_relinked(now_ms);
        death_level_skills(d2d::rules::kStatSkillOnLevelUp, false, -1, now_ms, {});
    }

auto Fight::merc_strike(std::size_t target, const d2d::rules::Swing& swing, std::uint32_t now_ms) -> void {
        auto fighter = merc_fighter();
        cast_in_hooks(fighter, target, true, now_ms);
        const int thorns = monsters[target].props.thorns;
        // No steal divisor: FUN_0057c420 divides a player's leech by DifficultyLevels' LifeStealDivisor / ManaStealDivisor
        // (0x57c49e..0x57c4ce), a hireling's not (it joins that path at 0x57c4d1); land() heals the merc.
        const auto struck = merc_target(target);                   // its divisors 1
        auto own = actor->merc ? &actor->merc->seed : &rng;              // the hireling's seed (+0x20)
        const auto blow = d2d::rules::player_blow(fighter, struck, actor->merc_st.level, *own, swing, nullptr, &monsters[target].seed);
        merc_blow = true;
        const bool landed = land(target, blow, false, now_ms, merc_foe_id(), true);   // event 7, as the player's (Fight::hit)
        merc_blow = false;
        // A MonProp thorns monster's flat value back on the merc, a melee
        // striker as the player is (FUN_005bf670 -> FUN_0057c1e0: flat DR before % DR).
        if (landed && thorns > 0) actor->merc_hurt += d2d::rules::reduce_fine(thorns << 8, fighter.dr_pct, fighter.dr_flat) >> 8;
    }

// A MonProp thorns monster (stat 78, damagedinmelee func 6, FUN_005bf670):
// its flat value back on the player's melee blow as physical damage, through
// the striker's damage reduction (FUN_0057c6c0 -> FUN_0057c1e0: flat DR before
// % DR, in 256ths). The main strike and Dragon Flight's kick. FUN_0057c1e0
// reads the unit's full stats, so a kick's thorns go through the weapon's
// damage reduction too: player_combat, not pf_kick.
auto Fight::player_thorns(std::size_t target, const d2d::rules::Blow& blow) -> void {
        const auto& hero = actor->player_combat;
        if (const int thorns = monsters[target].props.thorns; blow.hit && thorns > 0)
            actor->self_hurt += d2d::rules::reduce_fine(thorns << 8, hero.dr_pct, hero.dr_flat);
}

// A curse's damagepercent (Weaken) is in the blow before its roll: pet_swing's, or a Shadow's shadow_fighter.
auto Fight::pet_strike(Pet& pet, std::size_t target, const d2d::rules::Blow& blow, std::uint32_t now_ms) -> void {
        if (target >= monsters.size() || !mon_type_at(*game_data, monsters[target].type)) return;
        const int thorns = monsters[target].props.thorns;
        const int target_life = monsters[target].life_fine();               // as FUN_005c6530 reads it: before the blow's loss
        const bool landed = land(target, blow, false, now_ms, pet.monster.id);
        // Blood Golem's life steal (its skill's domeleedamage event, func 23: rules::blood_golem_steal), on the
        // golem before the struck one's thorns come back (event 5 before event 1 / 2, FUN_0057c6c0).
        if (const auto* skill = game_data->skills.get(pet.skill); landed && skill && !dead()) {   // an owner dying: none at all (0x5c65d4)
            for (std::size_t event = 0; event < 3; ++event) {
                if (skill->aura_event[event] != "domeleedamage" || skill->aura_event_func[event] != 23) continue;
                const auto& victim = monsters[target];
                const auto* victim_type = mon_type_at(*game_data, victim.type);
                const int drain = victim_type ? victim_type->diff[std::size_t(std::clamp(victim.difficulty, 0, 2))].drain : 0;
                const int owner_max = int(actor->character.stats.values[d2d::d2s::kMaxLife]);
                // The steal reads blow.phys_fine, the swing's physical with any Weaken in it (pet_swing, FUN_0057b420).
                const auto lives = d2d::rules::blood_golem_steal(true, drain, victim.align == 0, blow.phys_fine, target_life,
                                                                 d2d::rules::calc_dm(skill->par[0], skill->par[1], pet.level), skill->par[2], true,
                                                                 { int(actor->character.stats.values[d2d::d2s::kLife]), pet.monster.life_fine() }, owner_max,
                                                                 pet.monster.max_life_fine());
                actor->character.stats.values[d2d::d2s::kLife] = lives.owner_life;
                pet.monster.set_life_fine(lives.golem_life);
            }
        }
        // Its item_slow's domeleedamage (func 19, FUN_005c0310; Clay Golem's aurastat, hooked by FUN_005c4470
        // 0x5c4686..0x5c46f2): the struck monster slowed (rules::item_slow, put_slow).
        if (auto& victim = monsters[target]; landed && pet.slow != 0)
            if (const auto* victim_type = mon_type_at(*game_data, victim.type)) {
                const bool boss = victim_type->boss_column;
                if (const int slow = d2d::rules::item_slow(pet.slow, 1, victim.target(*game_data).special, boss, false, victim.boss == d2d::rules::Boss::superunique))
                    put_slow(*game_data, victim, slow, now_ms);
            }
        // Its stupidity's domeleedamage (stat 113 func 9, FUN_005bfaa0; the Raven's MonProp, druidhawk's -1), on
        // its own seed against the struck monster's level (rules::stupidity_level). A level gives FUN_005c39c0's
        // Dim Vision (Skills.txt row 71, 0x47): its auralen (+0x60) at that level over the difficulty's
        // AiCurseDivisor (+0x1c, 0 none), put by FUN_005c35c0 with the record's +8 set: a monster not neutral
        // (FUN_006259b0) that swaps_ai lets (FUN_0056e2f0), curse_takes (FUN_005c3420), then special AI 10 by
        // its state (FUN_005c34b0). Neither FUN_005c39c0 nor the put (FUN_0056e970) holds the length to a floor.
        if (auto& victim = monsters[target]; landed && pet.monster.props.stupidity != 0 && victim.type >= 0) {
            constexpr int kDimVision = 71;
            const int dim = d2d::rules::stupidity_level(pet.monster.props.stupidity, pet.monster.stats.level, victim.stats.level, false, pet.monster.seed);
            if (const auto* row = game_data->skills.get(kDimVision); row && dim > 0 && victim.align != 1 && victim.align != 2
                                                                    && swaps_ai(*game_data, victim) && curse_takes(*game_data, victim)) {
                int length = calc(*row, row->auralen, dim);
                if (const int divisor = game_data->curse_divisor[std::size_t(std::clamp(game_difficulty, 0, 2))]; divisor != 0) length /= divisor;
                if (put_state(*game_data, victim, { kDimVision, dim, now_ms + std::uint32_t(std::max(length, 0)) * 40, true }, now_ms))
                    ai_toggle(*game_data, victim, 10);
            }
        }
        // A MonProp thorns monster's flat value back on the pet (FUN_005bf670 -> FUN_0057c1e0),
        // through its physical resistance including active buffs/curses (Fade, Amplify Damage, Decrepify).
        if (landed && thorns > 0) {
            const int dr_pct = std::max(pet.monster.target(*game_data).res[0] + pet_buff_stat(pet, d2d::d2s::kDamageResist), -100);
            const int fine = d2d::rules::reduce_fine(thorns << 8, dr_pct, 0);
            pet_hurt(pet, fine >> 8, now_ms, 0, false, fine & 255);
        }
    }

}  // namespace d2d::game
