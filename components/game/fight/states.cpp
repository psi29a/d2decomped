// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): states, buffs and charge-up skills. The rest is in this directory.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "cues.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "level.hpp"
#include "log.hpp"

#include <combat.hpp>
#include <d2s_items.hpp>
#include <missile_hits.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <pets.hpp>
#include <points.hpp>
#include <rules.hpp>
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
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

// Cloak of Shadows on a monster (FUN_005d6520): its state, with the AI
// toggle at its end whatever the monster, then special AI 10 on one
// swaps_ai lets.
void cloak(const GameData& game_data, Monster& monster, int skill, int lvl, std::uint32_t until, std::uint32_t now_ms) {
    if (put_state(game_data, monster, { skill, lvl, until, true }, now_ms) && swaps_ai(game_data, monster)) ai_toggle(game_data, monster, 10);
}

// A state's end on a monster (its stat list off, FUN_006269f0: the
// callback; FUN_005c3370 toggles an AI-swapping one's AI back).
void end_state(const GameData& game_data, Monster& monster, Monster::SkillState& slot) {
    if (slot.swaps) ai_toggle(game_data, monster, 0);
    if (monster.own_level > 0 && slot.skill >= 0) {             // Conversion's end (FUN_005d01a0): its level and life back, life in proportion
        if (const auto* skill = game_data.skills.get(slot.skill); skill && skill->auratarget == "conversion") {
            // life >> 8 x the old max over this one, MulDiv's 32-bit product and all (bugs.md 61), no fraction
            monster.hit_points = std::max(d2d::rules::mul_div(monster.own_max_life, monster.hit_points - (monster.life_frac > 0), monster.stats.hit_points), 1);
            monster.life_frac = 0;
            monster.stats.level = monster.own_level; monster.stats.hit_points = monster.own_max_life;
            monster.max_life_frac = monster.own_max_life_frac;
            if (monster.hit_points == monster.stats.hit_points) monster.life_frac = std::max(monster.life_frac, monster.max_life_frac);
            monster.own_level = monster.own_max_life = monster.own_max_life_frac = 0;
        }
    }
    slot = {};
}

// A timed state on a monster: a curse state in its curse slot, any other in
// its state's node (FUN_0056e970); and a state's end (fight/).

// A timed state put on a monster (FUN_0056e970) in its state's node: the
// same skill at the same level only runs longer, one at a higher level
// stays (the put fails); else the one there comes off (end_state). Other
// states keep their own nodes (keyed here by the skill's auratargetstate,
// else its aurastate).
// Taunt's do (71, FUN_005d8570) also clears the taunted monster's leader (FUN_005dd330(monster, null), 0x5d8714..
// 0x5d8718: AI control +0xc -1, +0x10 1) right after its put (FUN_005c35c0, return unread), taken or refused,
// so a taunted minion or revived pet never walks back to its leader or owner (FUN_005b0ff0). Taunt's put
// comes only through here (strike.cpp), so d2d does that here, before the put can refuse; strike.cpp's
// Taunt branch also does it for a pick whose put its own gates refuse first (a neutral one, 0x5c35e4).
bool put_state(const GameData& game_data, Monster& monster, Monster::SkillState next, std::uint32_t now_ms) {
    if (const auto* taunt = game_data.skills.get(next.skill); taunt && taunt->srvdofunc == d2d::rules::ServerDoFunction::kTaunt) monster.leader_lost = true;
    // A curse state (States.txt curse, FUN_0063a420) goes in the unit's one curse node (FUN_00625760 ->
    // FUN_006256e0: the first list on the unit with flag 0x20) whoever puts it: Taunt's, Battle Cry's, Cloak's
    // and the Overseer's Bloodlust share it with the curses (FUN_0056e970 0x56ea0a..0x56ead3). Any other
    // state's node is the one whose state word matches (FUN_006256b0 -> FUN_00625650). d2d also finds a
    // node by the same skill, so a skill with no state name finds its own; game.exe has no such node:
    // FUN_0056e970 returns 0 for a put whose state is below 0, before any lookup.
    // On a unit with state 0x39 (Attract) it's refused, a re-cast of Attract included (0x56ea40..0x56ea4a).
    const auto* incoming = game_data.skills.get(next.skill);
    const auto incoming_state = incoming ? game_data.states.find(incoming->auratarget) : game_data.states.end();
    const bool curse = incoming_state != game_data.states.end() && incoming_state->second.curse;
    if (curse && monster.curse.skill >= 0 && now_ms < monster.curse.until)
        if (const auto* held = game_data.skills.get(monster.curse.skill); held && held->auratarget == "attract") return false;
    const auto state_of = [&](int skill_id) -> std::string_view {
        const auto* row = game_data.skills.get(skill_id);
        return !row ? std::string_view{} : !row->auratarget.empty() ? std::string_view(row->auratarget) : std::string_view(row->aurastate);
    };
    const auto key = state_of(next.skill);
    auto node = std::ranges::find_if(monster.states, [&](const Monster::SkillState& held) { return held.skill == next.skill || (!key.empty() && state_of(held.skill) == key); });
    if (!curse && node == monster.states.end()) { monster.states.push_back(next); return true; }
    auto& slot = curse ? monster.curse : *node;
    // Only when the node's state and skill (FUN_006252f0 +0x14, FUN_006260e0 +0x1c) both match the put's
    // are the levels compared (FUN_00626100 +0x20); here the same skill means the same state. Otherwise
    // (another curse in the curse node, say) the node comes off; a new node stores the skill and level
    // (FUN_006260d0, FUN_006260f0) and its end callback (FUN_00625ce0: the put's own, else
    // FUN_0056e900), which end_state is here. The same level again sets the node's end anew: the frame
    // plus the put's length (FUN_00625310 at 0x56eab3).
    if (slot.skill >= 0 && now_ms < slot.until && slot.skill == next.skill) {
        if (slot.level == next.level) { slot.until = next.until; return true; }
        if (slot.level > next.level) return false;
    }
    end_state(game_data, monster, slot);
    slot = next;
    return true;
}

// FUN_0056e580 on the unit taken (Attract FUN_005c3bcc, Conversion FUN_005d0350, Mind Blast FUN_005d7430,
// Revive's corpse FUN_005c5430): its party's owner (FUN_0058f0d0: AI control +0x28 set, +0x2c's unit, a
// monster). When that owner is the unit itself, FUN_0058f260 walks its member list (+0x34): each member's
// +0x2c becomes -1 (+0x30 1, +0x28 the owner's), and the list empties. Otherwise FUN_0058f160 finds the unit
// in its owner's list by id, resets it the same way and unlinks it. No owner found: nothing.
// d2d's party is Monster::party_owner (the owner's Monster::id); the owner's own stays. By id, not by place: a unit
// that left the level and came back has a `gone` copy of the same id before it.
void leave_party(std::span<Monster> monsters, Monster& unit) {
    if (unit.party_owner < 0) return;
    if (unit.party_owner != unit.id) {
        if (std::ranges::contains(monsters, unit.party_owner, &Monster::id)) unit.party_owner = -1;
        return;
    }
    for (auto& member : monsters)
        if (member.id != unit.id && member.party_owner == unit.id) member.party_owner = -1;
}

// DT's start (FUN_005a6520 -> FUN_0058f6c0). The unit's AI control +8 bit 1 says it leads a list: a MonStats
// SetBoss party's leader, its own owner (FUN_005b2830), and a unique or superunique (FUN_005a09e0, FUN_005a49b0).
// Bit 2 (BossXfer, the party leader's only) hands the list on (FUN_0058f530): to its first unit still about,
// alive or dead (FUN_00552f60), which gets both bits (`hands_on`) and owns itself; its list is the dead leader, then each other member prepended
// in turn. Without it (LAB_0058f660) each member's owner id becomes -1; the leader keeps its own.
// d2d: the list is the units whose party_owner is the leader's id, the head the highest party_rank (else id), and
// a member's `leader` (its group, the think's) goes with its owner.
void leader_died(std::span<Monster> monsters, Monster& dead, bool boss_xfer) {
    const bool own = dead.party_owner == dead.id;
    if (!own && dead.boss != d2d::rules::Boss::unique && dead.boss != d2d::rules::Boss::superunique) return;
    const auto rank = [](const Monster& unit) { return unit.party_rank ? unit.party_rank : unit.id; };
    std::vector<Monster*> list;
    for (auto& member : monsters)
        if (&member != &dead && !member.gone && member.party_owner == dead.id) list.push_back(&member);
    if (!own || (!boss_xfer && !dead.hands_on)) {
        for (auto* member : list) member->party_owner = member->leader = -1;
        return;
    }
    if (list.empty()) return;
    std::ranges::sort(list, std::greater{}, [&](const Monster* member) { return rank(*member); });
    auto& heir = *list.front();
    const int index = int(&heir - monsters.data());
    int place = rank(heir);
    heir.party_owner = heir.id;
    heir.hands_on = true;
    heir.leader = index;
    list.front() = &dead;                                // the old leader goes in first
    for (auto* member : list) {
        member->party_owner = heir.id;
        member->leader = index;
        member->party_rank = ++place;
    }
}

void put_slow(const GameData& game_data, Monster& monster, int slow, std::uint32_t now_ms) {
    if (monster.type < 0 || std::size_t(monster.type) >= game_data.monsters.types.size()) return;
    const auto row = std::size_t(monster.type);
    if ((row < game_data.mon_is_npc.size() && game_data.mon_is_npc[row]) || !game_data.monsters.types[row].is_att) return;
    if (now_ms >= monster.slow_until) monster.slow_speed = slow;
    monster.slow_rate = slow;
    monster.slow_until = now_ms + std::uint32_t(d2d::rules::kClaySlowFrames) * 40;
}

auto Fight::skill_element(d2d::rules::Fighter& fighter, const d2d::rules::Skill& skill) -> void {
        if (skill.etype < 0 || skill.etype >= 5) return;
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        const auto env = calc_env();
        auto& [low, high] = fighter.elem[std::size_t(skill.etype)];
        const int len = d2d::rules::elem_length(game_data->skills, skill, env, lvl);
        const std::int64_t elo = d2d::rules::elem_damage(game_data->skills, skill, env, lvl, false, 0, true),
                           ehi = d2d::rules::elem_damage(game_data->skills, skill, env, lvl, true, 0, true);
        if (skill.etype == 3) {                                  // poison: 256ths a tick over its length
            low += int(elo * std::max(len, 1) >> 8); high += int(ehi * std::max(len, 1) >> 8);
            fighter.poison_len = std::max(fighter.poison_len, len);
            return;
        }
        low += int(elo >> 8); high += int(ehi >> 8);
        if (skill.etype == 2) fighter.cold_len = std::max(fighter.cold_len, len);
    }

// A state of the same States.txt group goes off as this one comes on (FUN_0056c740).
auto Fight::add_state(const d2d::rules::Skill& skill, int lvl, std::uint32_t until) -> void {
        replace_state(actor->self_states, skill, { skill.id, lvl, until, actor->next_effect_instance() });
        end_gear_states(*actor, false, state_group(skill.aurastate));
    }

auto Fight::replace_state(std::vector<SelfState>& states, const d2d::rules::Skill& skill, SelfState next) const -> void {
        const int group = state_group(skill.aurastate);
        std::erase_if(states, [&](const SelfState& state) {
            const auto* other = game_data->skills.get(state.skill);
            return state.skill == skill.id || (group != 0 && other && other->aurastate != skill.aurastate && state_group(other->aurastate) == group);
        });
        states.push_back(std::move(next));
    }

auto Fight::state_stat(const d2d::rules::Skill& skill, const SelfState& state, std::size_t index, const d2d::rules::CalcEnv& env) const -> int {
        return state.given ? (*state.given)[index] : d2d::rules::eval_calc(game_data->skills, skill.aura_calc[index], env, skill.id, state.level);
    }

// 0x56cba0 and the client's FUN_004c5fa0: a monster the caster owns (FUN_0058f0d0), its PetType row (FUN_00574a20) with unsummon.
auto Fight::unsummonable(int id) -> Pet* {
        const auto pet = std::ranges::find_if(actor->pets, [&](const Pet& owned) { return owned.monster.id == id && owned.monster.alive() && owned.where == level && !owned.unlisted; });
        if (pet == actor->pets.end()) return nullptr;
        const auto* skill = game_data->skills.get(pet->skill);
        const auto* type = skill ? game_data->pet_type(skill->pettype) : nullptr;
        return type && type->unsummon ? &*pet : nullptr;
    }

// FUN_005ca030 (do 25): on the target when FUN_00554de0 takes it and the caster for one side, a merc or a pet standing for
// its owner: the caster's own, or both players in one party. The state's length and stats are the caster's.
auto Fight::enchant_unit(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms) -> bool {
        const auto env = calc_env();
        const int len = d2d::rules::eval_calc(game_data->skills, skill.auralen, env, skill.id, lvl);
        SelfState state{ skill.id, lvl, len > 0 ? now_ms + std::uint32_t(len) * 40 : ~0u };
        auto& given = state.given.emplace();
        for (std::size_t i = 0; i < given.size(); ++i) given[i] = d2d::rules::eval_calc(game_data->skills, skill.aura_calc[i], env, skill.id, lvl);
        for (Hero* hero : heroes) {
            if (hero != actor && (actor->party < 0 || hero->party != actor->party)) continue;
            state.instance = hero->next_effect_instance();
            if (actor->cast_unit_type == 0) {
                if (hero == actor || int(hero->id) != actor->cast_unit) continue;
                replace_state(hero->self_states, skill, std::move(state));
                end_gear_states(*hero, false, state_group(skill.aurastate));
                return true;
            }
            if (hero->merc && hero->merc->alive() && hero->merc->id == actor->cast_unit) {
                replace_state(hero->merc_self_states, skill, std::move(state));
                end_gear_states(*hero, true, state_group(skill.aurastate));
                return true;
            }
            for (auto& pet : hero->pets)
                if (pet.monster.id == actor->cast_unit && pet.monster.alive() && pet.where == level) {
                    replace_state(pet.buffs, skill, std::move(state));
                    pet_buffs(pet);
                    return true;
                }
        }
        return false;
    }

// FUN_005c9480 (do 18), FUN_005c9c10 (do 23) and do 25 on the merc, the caster an item's cast (FUN_0056f7f0 with the
// merc in ECX): its aurastate for auralen frames at the merc's level, the same skill or another of its States.txt
// group replaced (FUN_0056c740), its aurastats on its stats (merc_state_stats), Blaze's fire where it walks
// (merc_blaze). Its aura events are registered on it as on the player (FUN_005c9480 -> FUN_0056e740, no test of the
// unit's type): Chilling Armor's bolt (return_fire) and Bone / Cyclone Armor's pool (absorb), which stays in the
// state's stats (`given`, 256ths), as FUN_005c6370 reads it from the state's list. An absorbdamage row with no
// bonearmor pool (Energy Shield) isn't taken.
auto Fight::merc_add_state(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms) -> bool {
        if (!actor->merc || lvl < 1) return false;
        if (skill.srvdofunc != ServerDoFunction::kSelfState && skill.srvdofunc != ServerDoFunction::kSelfStateWithMissile
            && skill.srvdofunc != ServerDoFunction::kEnchant) return false;
        const bool pooled = std::ranges::contains(skill.aurastat, d2d::d2s::kBoneArmor);
        if (!pooled && std::ranges::contains(skill.aura_event, "absorbdamage")) return false;
        const int len = d2d::rules::eval_calc(game_data->skills, skill.auralen, merc_calc_env(), skill.id, lvl);
        const std::uint32_t until = len > 0 ? now_ms + std::uint32_t(len) * 40 : ~0u;
        SelfState next{ skill.id, lvl, until, actor->next_effect_instance() };
        if (pooled) {                                            // its stats as cast: the absorbs take from them
            auto& given = next.given.emplace();
            const auto env = merc_calc_env();
            for (std::size_t i = 0; i < given.size(); ++i) given[i] = std::max(d2d::rules::eval_calc(game_data->skills, skill.aura_calc[i], env, skill.id, lvl), 0);
        }
        replace_state(actor->merc_self_states, skill, std::move(next));
        // Its own Frozen Armor (merc_buff) is one of its states too.
        const auto* own = actor->merc_buff.skill >= 0 ? game_data->skills.get(actor->merc_buff.skill) : nullptr;
        const int group = state_group(skill.aurastate);
        if (own && (own->id == skill.id || (group != 0 && state_group(own->aurastate) == group))) actor->merc_buff = {};
        end_gear_states(*actor, true, state_group(skill.aurastate));
        return true;
    }

// FUN_005c9d90 on the merc: under state blaze, its srvmissilea at the merc's subtile on a frame its path entered a new
// one, the merc's own (its level, no synergies). None in a town (FUN_0061ab00, 0x5c9e35).
auto Fight::merc_blaze(std::uint32_t now_ms) -> void {
        if (!actor->merc) return;
        const auto& unit = actor->merc->unit;
        const int at_x = int(std::floor(unit.x * 5)), at_y = int(std::floor(unit.y * 5));
        const bool new_subtile = std::pair{ at_x, at_y } != actor->merc_blaze_subtile;
        actor->merc_blaze_subtile = { at_x, at_y };
        if (!new_subtile || !unit.walking || !actor->merc->alive() || in_town(level)) return;
        const auto blaze = std::ranges::find_if(actor->merc_self_states, [&](const SelfState& state) {
            const auto* row = game_data->skills.get(state.skill);
            return row && row->aurastate == "blaze" && now_ms < state.until;
        });
        if (blaze == actor->merc_self_states.end()) return;
        const auto* skill = game_data->skills.get(blaze->skill);
        const auto found = game_data->missiles.find(skill->srvmissilea);
        if (found == game_data->missiles.end()) return;
        casting_merc = true;
        launch(found->second, *skill, blaze->level, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0,
               found->second.range + found->second.lev_range * blaze->level, now_ms);
        casting_merc = false;
    }

// A state's States.txt group (+0x1e), 0 none (FUN_0056c740's test).
auto Fight::state_group(const std::string& aurastate) const -> int {
        const auto info = game_data->states.find(aurastate);
        return info != game_data->states.end() ? info->second.group : 0;
    }

// Werewolf / Werebear's shift back (do 116, FUN_005c6ec0): every state of
// its aurastate's States.txt group on the player, its own too, comes off
// (FUN_0056c740 with 1: the wolf, the bear, maul, feralrage, ...). False:
// none was on (or the group is 0), so the state goes on instead.
auto Fight::shift_back(const d2d::rules::Skill& skill) -> bool {
        const int group = state_group(skill.aurastate);
        const bool gear_off = end_gear_states(*actor, false, group);   // Trang-Oul's disguise
        return (group != 0 && std::erase_if(actor->self_states, [&](const SelfState& state) {
            const auto* other = game_data->skills.get(state.skill);
            return other && state_group(other->aurastate) == group;
        }) > 0) || gear_off;
    }

auto Fight::self_state(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        std::uint32_t until = actor->pmode_until;
        if (skill.srvstfunc == ServerStartFunction::kBerserk) {
            const auto env = calc_env();
            const int ticks = d2d::rules::eval_calc(game_data->skills, skill.calc[1], env, skill.id, lvl);
            until = now_ms + std::uint32_t(ticks > 0 ? ticks : 10) * 40;
        }
        add_state(skill, lvl, until);
    }

// A self cast's state (FUN_005c9480 and kin): auralen frames — none
// (Bone Armor, Cyclone Armor) lasts until its absorb is spent. Bone /
// Cyclone Armor fill their pool (stat bonearmor, 256ths); Cloak of
// Shadows (FUN_005d6630) refuses a recast while already active, puts its
// passivestat (+item_armor_percent) on the caster, and walks enemies via
// FUN_0056b7e0 (aurafilter 0xE003, area_reach, radius > 0) to apply
// auratargetstate cloaked (FUN_005d6520).
auto Fight::start_state(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms) -> bool {
        if (skill.srvdofunc == ServerDoFunction::kCloakOfShadows) {
            const bool active = std::ranges::any_of(actor->self_states, [&](const SelfState& state) {
                const auto* row = game_data->skills.get(state.skill);
                return now_ms < state.until
                    && (skill.aurastate.empty() ? state.skill == skill.id : (row && row->aurastate == skill.aurastate));
            });
            if (active) return false;
        }
        // Do 124 (FUN_005c8190) holds its length at 1 or more; every other 0 is no end.
        const bool storm = skill.srvdofunc == ServerDoFunction::kStormAroundCaster;
        const int len = storm ? std::max(calc(skill, skill.auralen, lvl), 1) : calc(skill, skill.auralen, lvl);
        const std::uint32_t until = len > 0 ? now_ms + std::uint32_t(len) * 40 : ~0u;
        add_state(skill, lvl, until);
        // Armageddon / Hurricane's first strike: Param4 frames on (FUN_005c8190 -> FUN_004efc80). Every cast of the two
        // draws rand(0x10000) on the caster's seed first (0x5c8225) into the skill record's +0x18 (FUN_00644560), which
        // only Armageddon's pulse reads. tools/emu/druid_state_dos.py runs it.
        if (storm) {
            (skill.aurastate == "armageddon" ? actor->armageddon_next : actor->hurricane_next) = now_ms + std::uint32_t(skill.par[3]) * 40;
            const int word = actor->seed(0x10000);
            if (skill.aurastate == "armageddon") actor->armageddon_word = std::uint32_t(word);
        }
        for (std::size_t k = 0; k < skill.aurastat.size(); ++k)
            if (skill.aurastat[k] == d2d::d2s::kBoneArmor) actor->absorb_pool = calc(skill, skill.aura_calc[k], lvl) >> 8, actor->absorb_frac = std::max(calc(skill, skill.aura_calc[k], lvl), 0) & 255, actor->absorb_skill = skill.id;
            else if (skill.aurastat[k] == d2d::d2s::kBoneArmorMax) actor->absorb_max = calc(skill, skill.aura_calc[k], lvl);
        if (skill.aurastate == "cloak_of_shadows") cloaks.push_back(len);   // its client setfunc 2 (FUN_004d87e0): the dip
        if (skill.srvdofunc == ServerDoFunction::kCloakOfShadows) {
            const int radius = calc(skill, skill.aurarange, lvl);
            const int origin_x = actor->player.x.subtile(), origin_y = actor->player.y.subtile();
            for (auto& monster : monsters)
                if (radius > 0 && monster.alive()
                    && d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, radius)
                    && filter_takes(skill.aura_filter, monster, actor->player.x, actor->player.y, monster.align == 2))
                    cloak(*game_data, monster, skill.id, lvl, until, now_ms);
        }
        return true;
    }

auto Fight::state_of(std::string_view name) const -> const SelfState* {
        for (const auto& state : actor->self_states)
            if (const auto* skill = game_data->skills.get(state.skill); skill && skill->aurastate == name) return &state;
        return nullptr;
    }

// The player's buffs as the fight goes (their aura events, +0x84):
// Frozen Armor freezes a melee attacker for calc1 frames (func 2),
// Shiver Armor hits one with its cold (3), Chilling Armor answers a
// ReturnFire missile with its bolt at the shooter (1); Bone / Cyclone
// Armor absorb physical / elemental (22 / 25) and Energy Shield takes calc1 % of the damage
// from mana at calc2 / 16 mana a point (24). Blaze leaves its fire
// where the player walks; Thunder Storm strikes the monsters within
// Param7 subtiles in turn, every perdelay frames.
// Traced in skills.md "Aura event functions" and "Thunder Storm".
auto Fight::absorb(Foe& foe, std::uint32_t now_ms) -> int {
        using namespace d2d::d2s;
        // The hit in 256ths, as game.exe's damage records hold it: the absorbs below take from it and what they
        // leave keeps its fraction (foe.frac is set to it).
        std::int64_t fine = (std::int64_t(foe.damage) << 8) + foe.frac;
        // A hit the flat and percent reduction took to 0 still goes through the absorbs: game.exe takes the pool from the
        // unreduced physical (0x57c2fc) before it reduces, so only a frame with no blow at all has nothing to absorb.
        if (fine <= 0 && foe.blows.empty()) return 0;
        const auto blows_fine = [&] {
            std::int64_t sum = 0;
            for (const auto& blow : foe.blows) sum += (std::int64_t(blow.damage) << 8) + blow.frac;
            return sum;
        };
        // The merc's own Bone / Cyclone Armor, the same event 0xb on its records (FUN_005c6370 / FUN_005c87a0 take
        // whatever unit holds the state): its pool is the state's (merc_add_state).
        if (foe.hireling) {
            for (auto state = actor->merc_self_states.begin(); state != actor->merc_self_states.end(); ++state) {
                const auto* skill = game_data->skills.get(state->skill);
                if (!skill || !state->given) continue;
                const auto pool_stat = std::ranges::find(skill->aurastat, kBoneArmor);
                if (pool_stat == skill->aurastat.end()) continue;
                const std::int64_t before = blows_fine();
                int& pool = (*state->given)[std::size_t(pool_stat - skill->aurastat.begin())];
                (void)d2d::rules::absorb_blows(foe.blows, pool, skill->aurastate == "cyclonearmor");
                fine += blows_fine() - before;
                if (pool <= 0) actor->merc_self_states.erase(state);
                break;                                           // one armor at a time (its States.txt group)
            }
            foe.frac = int(fine & 255);
            return int(fine >> 8);
        }
        // FUN_0057c1e0 raises the absorb event (0xb) on each record BEFORE it reduces it (the loop at 0x57c378): the
        // states take from the unreduced physical (StruckBlow::raw) and the flat and percent reduction are put back on
        // what is left (settle_blow).
        // Bone Armor (event 22, FUN_005c6370) takes from the physical part
        // (the hit's +8), Cyclone Armor (25, FUN_005c87a0) from fire,
        // lightning and cold (+0x10, +0x1c, +0x24), each blow's own, in
        // landing order (rules::absorb_blows). The pool is in 256ths.
        const auto armor = [&] {
            if ((actor->absorb_pool <= 0 && actor->absorb_frac <= 0) || !std::ranges::contains(actor->self_states, actor->absorb_skill, &SelfState::skill)) return;
            const std::int64_t before = blows_fine();
            const auto* pool_skill = game_data->skills.get(actor->absorb_skill);
            int pool = actor->absorb_pool * 256 + actor->absorb_frac;
            (void)d2d::rules::absorb_blows(foe.blows, pool, pool_skill && pool_skill->aurastate == "cyclonearmor");
            actor->absorb_pool = pool >> 8; actor->absorb_frac = pool & 255;
            if (pool <= 0) std::erase_if(actor->self_states, [&](const SelfState& state) { return state.skill == actor->absorb_skill; });
            fine += blows_fine() - before;
        };
        // Energy Shield (FUN_005ca6c0, an absorb event like the armors') takes calc1 % of each record field while the mana lasts,
        // BEFORE the resistance pass: rules::energy_shield_blows works on the unresisted fields and puts what is left back through
        // the resistances. The mana is in 256ths. Damage no blow carries (loose) is taken from as it stands.
        // calc1 goes in as is (FUN_005ca6c0 has no cap): Skills.txt's own calc1 is min(edmn,95), and one <= 0 takes nothing.
        const auto shield_pass = [&] {
            const auto* energy_shield = state_of("energyshield");   // after the armor's pass, which may drop its state
            if (!energy_shield) return;
            const std::int64_t before_shield = blows_fine();
            const auto* skill = game_data->skills.get(energy_shield->skill);
            d2d::rules::EnergyShield shield{ calc(*skill, skill->calc[0], energy_shield->level), std::max(calc(*skill, skill->calc[1], energy_shield->level), 1),
                                             actor->character.stats.values[kMana] };
            const std::int64_t loose = fine - blows_fine();
            // FUN_0057c6c0 runs a record whole before the next (FUN_0057d4f0): its shield, then its mana drain
            // (FUN_0057aa60, under one point left is none), so the next record's shield has that much less.
            // Baal's inferno (hit 55, FUN_005acb60) writes its drain before FUN_005adf10 rolls its record, on the mana
            // the earlier records left; with none left it returns 1 and rolls none (drop_dry_infernos took such a
            // record out already; this one is marked -1 for it). The pass takes the frame's drain: hurt_side's is then 0.
            foe.mana_drop = 0;
            bool spent = false;                                  // no mana left after a record's shield: the state goes
            for (auto& blow : foe.blows) {
                if (blow.inferno_pct > 0) {
                    const auto left = d2d::rules::inferno_mana(true, int(shield.mana), blow.inferno_pct);
                    if (!left) {
                        const int striker = blow.striker;
                        blow = {};
                        blow.landed = false;
                        blow.striker = striker;
                        blow.inferno_pct = -1;
                        continue;
                    }
                    shield.mana = *left;
                }
                const int mana_drain = blow.mana_drain_fine, stamina_drain = blow.stamina_drain_fine;
                d2d::rules::energy_shield_blows(std::span(&blow, 1), shield);
                foe.mana_burn -= mana_drain - blow.mana_drain_fine;   // what the shield took off the frame's drains
                foe.stamina_drain -= stamina_drain - blow.stamina_drain_fine;
                spent = spent || shield.spent();
                if (blow.mana_drain_fine <= 0) continue;
                blow.mana_found = shield.mana;
                if ((shield.mana -= blow.mana_drain_fine) < 0x100) shield.mana = 0;
                foe.mana_burn -= blow.mana_drain_fine;
            }
            fine += blows_fine() - before_shield;
            if (loose > 0) {
                fine -= shield.take(int(std::min<std::int64_t>(loose, 0x7fffffff)));
                spent = spent || shield.spent();
            }
            actor->character.stats.values[kMana] = shield.mana;
            if (shield.absorbed > 0 && actor->character.character_class == 1 && !dry_absorb) {
                static constexpr std::array<std::string_view, 5> kEnergyShieldHits = { "sorceress_energyshield_hit_1", "sorceress_energyshield_hit_2",
                    "sorceress_energyshield_hit_3", "sorceress_energyshield_hit_4", "sorceress_energyshield_hit_5" };
                cues.cue_on(unit_key(kSoundOnPlayer, actor->id), kEnergyShieldHits[std::size_t(sound_rng(int(kEnergyShieldHits.size())))], now_ms, actor->player.x, actor->player.y);
            }
            if (spent) std::erase_if(actor->self_states, [id = skill->id](const SelfState& state) { return state.skill == id; });
        };
        // The unit's event list runs newest first (FUN_005c0ad0, 0x5c0ad0, puts a node at its head) and a re-cast moves its
        // state's nodes to the front (do 18 FUN_005c9480 / do 23 FUN_005c9c10: FUN_005c0b50 then re-register): self_states is
        // in cast order (add_state), so the later of the two takes from each record first. Each takes from its own pool, so a
        // whole pass over the blows each is the same as both on each record.
        const auto* energy_shield = state_of("energyshield");
        const auto shield_at = energy_shield ? energy_shield - actor->self_states.data() : -1;
        const auto armor_at = std::ranges::find(actor->self_states, actor->absorb_skill, &SelfState::skill) - actor->self_states.begin();
        if (shield_at > armor_at) { shield_pass(); armor(); }
        else { armor(); shield_pass(); }
        // Frozen Armor's test (damagedinmelee, FUN_005cac50) reads the record's +8 after the absorbs lowered
        // it and the reduction ran (FUN_0057dbf0's FUN_0057c1e0, 0x57dc43: event 0xb at 0x57c2fc first): a
        // striker none of whose blows still carries physical is no longer one that damaged the wearer.
        const auto physical_left = [](const d2d::rules::StruckBlow& blow) {
            return blow.raw >= 0 ? d2d::rules::reduce_fine_signed(blow.raw, blow.pct, blow.flat) : blow.physical * 256 + blow.frac;
        };
        std::erase_if(foe.damaged_by, [&](int striker) {
            return std::ranges::none_of(foe.blows, [&](const d2d::rules::StruckBlow& blow) { return blow.striker == striker && physical_left(blow) > 0; });
        });
        foe.frac = int(fine & 255);
        return int(fine >> 8);
    }

// FUN_005adf10 runs each Inferno's hit function (FUN_005acb60) before its record, and FUN_0057c6c0 runs each record
// whole before the next: an Inferno that finds no mana after the earlier records' shield charges returns 1 and
// makes no record, so no hit class, get-hit, armor wear or MonProp event either. Which ones is known only by the
// absorbs, so absorb runs on a copy of the frame (its pools, states and mana put back after) and the records it
// marked -1 come out with what Foe::take and the flight added for them. Only under Energy Shield: with no shield
// nothing but the drains spends the mana, and the flight's running mana already told. Such an Inferno's hit returns 1
// (no record, bit 0): FUN_005adf10 goes to its end (0x5ae193) and returns 2, whatever its CollideKill, so the
// flame ends there (the frame's flight let it on; it's taken out here, by its owner and birth).
auto Fight::drop_dry_infernos(Foe& foe, std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        if (!state_of("energyshield") || std::ranges::none_of(foe.blows, [](const d2d::rules::StruckBlow& blow) { return blow.inferno_pct > 0; })) return;
        Foe trial = foe;
        const int pool = actor->absorb_pool, pool_frac = actor->absorb_frac;
        std::vector<Hero::SelfState> kept_states = actor->self_states;   // kept to put back
        const auto mana = actor->character.stats.values[kMana];
        dry_absorb = true;
        static_cast<void>(absorb(trial, now_ms));   // only its marks are wanted
        dry_absorb = false;
        actor->absorb_pool = pool; actor->absorb_frac = pool_frac;
        actor->self_states = std::move(kept_states);
        actor->character.stats.values[kMana] = mana;
        bool dropped = false;
        for (std::size_t index = trial.blows.size(); index-- > 0;) {
            if (trial.blows[index].inferno_pct >= 0) continue;
            const auto& blow = foe.blows[index];
            --foe.hits;
            foe.damage -= blow.damage; foe.frac -= blow.frac; foe.physical -= blow.physical; foe.elemental -= blow.elemental;
            foe.mana_burn -= blow.mana_drain_fine; foe.stamina_drain -= blow.stamina_drain_fine;
            if (const auto shot = std::ranges::find(foe.shot_by, blow.striker); blow.striker >= 0 && shot != foe.shot_by.end()) foe.shot_by.erase(shot);
            const int owner = blow.striker;
            const std::uint32_t born = blow.inferno_born;
            std::erase_if(missiles, [&](const Missile& missile) {
                return missile.info && missile.info->hit_func == 55 && missile.owner == owner && missile.born == born;
            });
            foe.blows.erase(foe.blows.begin() + std::ptrdiff_t(index));
            dropped = true;
        }
        if (!dropped) return;
        // The last landed record's striker and hit class stand (FUN_0057cee0 copies them per record).
        foe.striker_id = foe.blows.empty() ? -1 : foe.blows.back().striker;
        if (!foe.blows.empty()) foe.hit_class = foe.blows.back().hit_class;
    }

// Frozen Armor (event 2, FUN_005cac50, damagedinmelee) after the absorbs (FUN_0057dbf0 runs 0xb at 0x57dc43,
// before FUN_0057d4f0's FUN_0057c6c0 raises the events): a striker in melee whose blow still did physical damage
// (damaged_by, as absorb left it) is frozen (frozen_armor_freeze); its think at the freeze's end + 1 gives way to
// the thaw's (mon_think).
auto Fight::frozen_armor_events(const Foe& foe, std::uint32_t now_ms) -> void {
        const auto* frozen_armor = state_of("frozenarmor");
        if (!frozen_armor) return;
        for (const int striker : foe.melee_by) {
            const int found = monster_index(striker);
            if (found < 0 || !monsters[std::size_t(found)].alive() || !std::ranges::contains(foe.damaged_by, striker)) continue;
            const auto* skill = game_data->skills.get(frozen_armor->skill);
            frozen_armor_freeze(std::size_t(found), calc(*skill, skill->calc[0], frozen_armor->level), pierce()[2], now_ms);
        }
    }

auto Fight::buff_events(Foe& foe, std::uint32_t now_ms) -> void {
        // Shiver Armor (3, FUN_005cad40, attackedinmelee): its element (FUN_0056e0c0) on any. Frozen
        // Armor's (event 2) runs after the absorbs (hurt_side, past Fight::absorb).
        for (const int striker : foe.melee_by) {
            const int found = this->monster_index(striker);
            if (found < 0 || !monsters[std::size_t(found)].alive()) continue;
            const auto monster_index = std::size_t(found);
            if (const auto* shiver_armor = state_of("shiverarmor")) {
                const auto* skill = game_data->skills.get(shiver_armor->skill);
                land(monster_index, d2d::rules::missile_blow(d2d::rules::missile_damage(game_data->skills, *skill, calc_env(), shiver_armor->level), target_of(monster_index), pierce(),
                                                             actor->seed),   // FUN_0056e0c0 on the caster's seed
                     true, now_ms, player_foe_id());
            }
        }
    }

// The player's or (a hireling foe) its merc's Chilling Armor answering this frame's ReturnFire missiles (FUN_005cab40).
auto Fight::return_fire(const Foe& foe, std::uint32_t now_ms) -> void {
        // Chilling Armor (event 1, FUN_005cab40): a ReturnFire missile's
        // owner, alive and hostile, gets the skill's srvmissilea (+0x48)
        // back from the wearer at where it stands; the merc's the same.
        const SelfState* chilling_armor = nullptr;
        if (!foe.hireling) chilling_armor = state_of("chillingarmor");
        else if (actor->merc && actor->merc->alive())
            for (const auto& state : actor->merc_self_states)
                if (const auto* skill = game_data->skills.get(state.skill); skill && skill->aurastate == "chillingarmor") chilling_armor = &state;
        if (!chilling_armor) return;
        const auto& wearer = foe.hireling ? actor->merc->unit : actor->player;
        for (const int owner : foe.fired_by) {
            const auto* skill = game_data->skills.get(chilling_armor->skill);
            const auto found = game_data->missiles.find(skill->srvmissilea);
            const int shooter = monster_index(owner);
            if (shooter < 0 || !monsters[std::size_t(shooter)].alive() || found == game_data->missiles.end()) continue;
            const auto& shooter_unit = monsters[std::size_t(shooter)].unit;
            casting_merc = foe.hireling;
            launch(found->second, *skill, chilling_armor->level, wearer.x, wearer.y, shooter_unit.x - wearer.x, shooter_unit.y - wearer.y, found->second.range, now_ms);
            casting_merc = false;
        }
    }

auto Fight::monster_return_fire(std::size_t monster_index, const Missile& missile, bool by_merc, std::uint32_t now_ms) -> void {
        // The same event 1 (FUN_005cab40) on a monster in Chilling Armor
        // (UberIzual's): the srvmissilea from it at the shooter, carrying
        // the skill's element at its level.
        const auto& monster = monsters[monster_index];
        const auto* skill = monster.self_state.skill >= 0 ? game_data->skills.get(monster.self_state.skill) : nullptr;
        if (!missile.info || !missile.info->return_fire || !monster.alive() || !skill || skill->aurastate != "chillingarmor") return;
        const auto& shooter = by_merc && actor->merc ? actor->merc->unit : actor->player;
        andariel_missile(*game_data, monster, skill->srvmissilea, shooter.x - monster.unit.x, shooter.y - monster.unit.y, now_ms, pending, monster.self_state.level, skill);
    }

auto Fight::merc_buff_events(Foe& foe, std::uint32_t now_ms) -> void {
        // The same event 2 (FUN_005cac50) on the merc: it reads nothing of its wearer but its calc1 at the
        // wearer's level (0x5cace6) and, through FUN_0057c6c0, the wearer's cold pierce (frozen_armor_freeze).
        const auto* skill = actor->merc_buff.skill >= 0 && now_ms < actor->merc_buff.until ? game_data->skills.get(actor->merc_buff.skill) : nullptr;
        if (!skill || skill->aurastate != "frozenarmor") return;
        const int length = d2d::rules::eval_calc(game_data->skills, skill->calc[0], merc_calc_env(), skill->id, actor->merc_buff.level);
        const int cold_pierce = int(merc_gear().sum[d2d::d2s::kPassiveColdPierce]);
        for (const int striker : foe.damaged_by) {
            const int found = this->monster_index(striker);
            if (found >= 0 && monsters[std::size_t(found)].alive()) frozen_armor_freeze(std::size_t(found), length, cold_pierce, now_ms);
        }
    }

// Frozen Armor's event (2, FUN_005cac50) on a striker whose blow on its wearer did damage: a hit record carrying
// the length (calc1) as its freeze (+0x34) through FUN_0057c6c0, so FUN_0057b230's rule (rules::monster_freeze):
// cut by the cold resist less the wearer's cold pierce; a special (MonStats boss, champions, uniques,
// superuniques) is chilled for it instead (FUN_0057af80: not at coldeffect 0, / MonsterColdDivisor when negative,
// at least a tick; shatter rolled as a blow's chill), any other frozen only at a negative coldeffect for the
// length / MonsterFreezeDivisor. None on state 0x36 (FUN_0057b230's first test).
auto Fight::frozen_armor_freeze(std::size_t monster_index, int length, int cold_pierce, std::uint32_t now_ms) -> void {
        auto& struck = monsters[monster_index];
        if (struck.type < 0 || struck.uninterruptable()) return;
        const auto& struck_type = game_data->monsters.types[std::size_t(struck.type)];
        const auto difficulty = std::size_t(struck.difficulty);
        const int cold_effect = struck_type.diff[difficulty].cold_effect;
        const bool special = struck_type.boss_column || (struck.boss != d2d::rules::Boss::none && struck.boss != d2d::rules::Boss::minion);
        const auto frozen = d2d::rules::monster_freeze(length, target_of(monster_index), cold_pierce, special, cold_effect, game_data->freeze_divisor[difficulty]);
        if (frozen.chill_ticks > 0 && cold_effect != 0) {
            const int divisor = game_data->cold_divisor[difficulty];
            const int ticks = std::max(cold_effect < 0 && divisor != 0 ? frozen.chill_ticks / divisor : frozen.chill_ticks, 1);
            struck.chill_until = std::max(struck.chill_until, now_ms + std::uint32_t(ticks) * 40);
            struck.shatter = struck.seed.next() % 100 < 20 && !struck.npc.dead_col;
        }
        stand(monster_index, frozen, now_ms);
    }

// A frame of the player's timed self states: the states that act by themselves, Blaze (FUN_005c9d90) first.
auto Fight::buff_tick(std::uint32_t now_ms) -> void {
        // FUN_005c9d90: under state blaze, its srvmissilea at the player's subtile, only on a frame its
        // path entered a new one (FUN_006505c0: path +0x34 & 8), and not in a town (FUN_0061ab00, 0x5c9e35).
        const int at_x = int(std::floor(actor->player.x * 5)), at_y = int(std::floor(actor->player.y * 5));
        const bool new_subtile = std::pair{ at_x, at_y } != actor->blaze_subtile;
        actor->blaze_subtile = { at_x, at_y };
        if (const auto* blaze = state_of("blaze"); blaze && actor->player.walking && new_subtile && !in_town(level)) {
            const auto* skill = game_data->skills.get(blaze->skill);
            if (const auto found = game_data->missiles.find(skill->srvmissilea); found != game_data->missiles.end())
                launch(found->second, *skill, blaze->level, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0,
                       found->second.range + found->second.lev_range * blaze->level, now_ms);
        }
        merc_blaze(now_ms);
        // Armageddon / Hurricane (do 124, FUN_005c8190: the state and its
        // timer event, FUN_005417d0(5, ...) at Param4 frames, FUN_004efc80
        // reading Skills +0x154). The event runs the state's srvactivefunc
        // (FUN_0056d790): each run files the next Param4 frames on, so
        // Armageddon (146, FUN_005c8520) drops its control row (hit 56) on a
        // spot within aurarange every 8 frames, Hurricane (145, FUN_005c8380)
        // strikes what's within aurarange with its cold every 20. A run in
        // town takes the state off instead (FUN_0061ab00): Fight::world.
        // Blade Shield: blade_shield, every perdelay frames.
        if (const auto* armageddon = state_of("armageddon"); armageddon && now_ms >= actor->armageddon_next) {
            const auto* skill = game_data->skills.get(armageddon->skill);
            actor->armageddon_next = now_ms + std::uint32_t(std::max(skill->par[3], 1)) * 40;
            // FUN_005c8520: the caster's own seed set to {the record's +0x18, 666} (0x5c8688), rand(1000000) on it
            // the next +0x18; then up to five spots rand(2r + 1) - r off the caster's subtile on each axis, x
            // first (0x5c86c1, 0x5c86d9), the first with a clear line from the caster (FUN_00645950, mask
            // 0x805), a room and a free subtile (FUN_0064cb30 mask 1) taking the row; none, none.
            if (const auto found = game_data->missiles.find(skill->srvmissilea); found != game_data->missiles.end()) {
                const int radius = std::max(calc(*skill, skill->aurarange, armageddon->level), 1);
                const int from_x = int(std::floor(actor->player.x * 5)), from_y = int(std::floor(actor->player.y * 5));
                const auto wall = [&](int line_x, int line_y) { return level->blocked((float(line_x) + 0.5f) / 5, (float(line_y) + 0.5f) / 5, 0x805); };
                const auto spot = d2d::rules::armageddon_spot(actor->seed, actor->armageddon_word, radius, from_x, from_y, [&](int spot_x, int spot_y) {
                    return !d2d::rules::sight_blocked(from_x, from_y, 0, spot_x, spot_y, 0, wall) && !level->blocked((float(spot_x) + 0.5f) / 5, (float(spot_y) + 0.5f) / 5, 0x01);
                });
                if (spot) {
                    launch(found->second, *skill, armageddon->level, (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5, 0, 0, found->second.range, now_ms);
                    falling_rock(*skill, armageddon->level, (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5, now_ms);
                }
            }
        }
        if (const auto* state = state_of("hurricane"); state && now_ms >= actor->hurricane_next) {
            const auto* skill = game_data->skills.get(state->skill);
            if (!skill) {
                actor->hurricane_next = ~0u;
            } else if (!skill->in_town && in_town(level)) {
                // FUN_005c8380 0x5c83e3..0x5c843e: without InTown, a pulse in town strips the state and cancels event 5.
                const int skill_id = skill->id;
                std::erase_if(actor->self_states, [skill_id](const SelfState& held) { return held.skill == skill_id; });
                actor->hurricane_next = ~0u;
            } else if (const int radius = calc(*skill, skill->aurarange, state->level); radius <= 0) {
                // FUN_005c8380 0x5c8458..0x5c8462: aurarange <= 0 cancels event 5 without rolling or striking.
                actor->hurricane_next = ~0u;
            } else {
                actor->hurricane_next = now_ms + std::uint32_t(std::max(skill->par[3], 1)) * 40;
                if (!in_town(level)) {
                    const auto damage = d2d::rules::missile_damage(game_data->skills, *skill, calc_env(), state->level);
                    // FUN_005c8380 builds one 0x70-byte damage record on the caster's seed (FUN_0056e170 then FUN_0056e0c0)
                    // before FUN_0056bad0 -> FUN_0056b7e0 walks the area; FUN_0056ba90 copies that record per target.
                    d2d::rules::MissileRoll roll;
                    if (damage.phys_hi > 0) roll.phys = damage.phys_lo + actor->seed(damage.phys_hi - damage.phys_lo);
                    if (damage.etype >= 0 && damage.etype <= 4 && damage.ehi > 0)
                        roll.element = d2d::rules::aura_element_roll(damage.elo, damage.ehi, actor->seed);
                    // FUN_0056bad0 defaults a 0 aurafilter to 0x8583; FUN_0056b7e0 compares integer-subtile distance.
                    const std::uint32_t filter = skill->aura_filter != 0 ? skill->aura_filter : 0x8583u;
                    const int origin_x = int(std::floor(actor->player.x * 5)), origin_y = int(std::floor(actor->player.y * 5));
                    for (std::size_t j = 0; j < monsters.size(); ++j)
                        if (d2d::rules::area_reach(monsters[j].unit.x.subtile() - origin_x, monsters[j].unit.y.subtile() - origin_y, radius)
                            && filter_takes(filter, monsters[j], actor->player.x, actor->player.y, monsters[j].align == 2))
                            land(j, d2d::rules::missile_blow(damage, target_of(j), pierce(), actor->seed, { .hit = true }, &roll), true, now_ms, player_foe_id());
                }
            }
        }
        if (const auto* state = state_of("bladeshield"); state && now_ms >= actor->blade_next) {
            const auto* skill = game_data->skills.get(state->skill);
            actor->blade_next = now_ms + std::uint32_t(std::max(calc(*skill, skill->perdelay_calc, state->level), 1)) * 40;
            blade_shield(*skill, state->level, actor->player.x, actor->player.y, actor->player_combat, true, player_foe_id(), actor->seed, now_ms);
        }
        // Thunder Storm (do 29, FUN_005ca4d0): a periodic skill (stats 0x15e /
        // 0x15f), every perdelay frames while its state lasts. FUN_0056bd10
        // walks units within integer-subtile Param7 (FUN_005c8bc0, none when
        // <= 0) passing filter 0xa783 (enemies, clear line, not in town) and
        // picks the lowest unsigned id above storm_last, wrapping to the lowest
        // (callback 0x56bcd0, rules::ring_pick). On miss FUN_005ca4d0 resets
        // storm_last to -1 (0x5ca60a); on hit FUN_005ca470 skips in town and
        // FUN_005adf10 lands the srvmissilea bolt on the game seed.
        if (const auto* thunderstorm = state_of("thunderstorm"); thunderstorm && now_ms >= actor->storm_next) {
            const auto* skill = game_data->skills.get(thunderstorm->skill);
            if (!skill) {
                actor->storm_next = ~0u;
            } else {
                actor->storm_next = now_ms + std::uint32_t(std::max(calc(*skill, skill->perdelay_calc, thunderstorm->level), 1)) * 40;
                const int radius = skill->par[6];
                std::vector<int> eligible;
                if (radius > 0 && !in_town(level)) {
                    const int origin_x = actor->player.x.subtile(), origin_y = actor->player.y.subtile();
                    for (const auto& monster : monsters) {
                        if (d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, radius)
                            && filter_takes(0xa783u, monster, actor->player.x, actor->player.y, monster.align == 2))
                            eligible.push_back(monster.id);
                    }
                }
                const int picked_id = d2d::rules::ring_pick(eligible, actor->storm_last);
                if (picked_id < 0) {
                    actor->storm_last = -1;
                } else if (const int best = monster_index(picked_id); best >= 0) {
                    actor->storm_last = picked_id;
                    actor->storm_struck = true;
                    // The bolt is a missile (srvmissilea): its unit seed a game seed step as it's made, its damage on that (FUN_005a89a0).
                    d2d::rules::Rng bolt{ spawning.game.next() };
                    land(std::size_t(best), d2d::rules::missile_blow(d2d::rules::missile_damage(game_data->skills, *skill, calc_env(), thunderstorm->level),
                                                                     target_of(std::size_t(best)), pierce(), bolt), true, now_ms, player_foe_id());
                }
            }
        }
    }

// Hurricane's debris, the client's: States.txt hurricane's cltactivefunc 90, FUN_004f1c80 in the client do
// table 0x727ba8, run each frame by the player tick (FUN_00463390 -> FUN_004c72f0) with the state's skill and
// level (stats 0x15e / 0x15f). Off its rooms or in a town (FUN_0061ab00: level ids 1, 40, 75, 103, 109) none;
// else cltcalc1 (+0x114) times three of FUN_004f1a30. Each: a step of the unit's seed (+0x20) & 7 picks a
// spot 7 subtiles round its subtile (x 0x6dbfa8, y 0x6dbfc8), then the row from cltmissilea / b / c (+0xea /
// +0xec / +0xee): no b, a; no c, a step's bit 0 a (1) or b (0); else a step % 3, 0 b, 1 c, 2 a. It's made
// there (FUN_004cd540, flags 3: the spot, the target the spot plus (spot y, -spot x), a quarter turn on),
// the unit its owner; its height rand(cltcalc2) (+0x118) on the seed (FUN_004da1d0's z, up), and its data
// +0x28 / +0x2c the unit's subtile, the centre missile do 60 (FUN_004d8400) circles (missiles_update).
// The state is the player's own, or on a joined game the host's (Hero::host_states). The seed is the
// client player's, made with it (World::make_client_player).
auto Fight::hurricane_debris(std::uint32_t now_ms) -> void {
        const auto* state = state_of("hurricane");
        for (const auto& [name, held] : actor->host_states)
            if (!state && name == "hurricane") state = &held;
        const auto* skill = state ? game_data->skills.get(state->skill) : nullptr;
        if (!skill || in_town(level)) return;
        auto& unit = actor->player;
        const int room = room_of(*level, unit.x, unit.y);
        if (room < 0) return;
        auto& seed = unit.client_seed;
        auto client_env = calc_env();                   // the calcs' rand() steps the client seed, never the game's
        client_env.rng = &seed;
        const auto client_calc = [&](const d2d::rules::Calc& calc_row) {
            return d2d::rules::eval_calc(game_data->skills, calc_row, client_env, skill->id, state->level);
        };
        const auto row = [&](std::size_t index) -> const GameData::MissileInfo* {
            const auto& name = skill->clt_missile_abc[index];
            const auto found = name.empty() ? game_data->missiles.end() : game_data->missiles.find(name);
            return found == game_data->missiles.end() ? nullptr : &found->second;
        };
        static constexpr int kRoundX[8] = { 7, 5, 0, -5, -7, -5, 0, 5 }, kRoundY[8] = { 0, 5, 7, 5, 0, -5, -7, -5 };
        const int centre_x = int(std::floor(unit.x * 5)), centre_y = int(std::floor(unit.y * 5));
        const int count = client_calc(skill->clt_calc[0]);
        for (int made = 0; made < count * 3; ++made) {
            const auto spot = std::size_t(seed(8));
            const int round_x = kRoundX[spot], round_y = kRoundY[spot];
            const auto* info = row(0);
            if (!info) return;
            if (row(1)) {
                if (!row(2)) { if (seed(2) == 0) info = row(1); }
                else if (const int pick = seed(3); pick == 0) info = row(1);
                else if (pick == 1) info = row(2);
            }
            auto& debris = pending.emplace_back();
            debris.info = info;
            debris.x = (float(centre_x + round_x) + 0.5f) / 5; debris.y = (float(centre_y + round_y) + 0.5f) / 5;
            const float speed = missile_speed(*info, state->level), length = std::hypot(float(round_x), float(round_y));
            debris.velocity_x = float(round_y) / length * speed; debris.velocity_y = float(-round_x) / length * speed;
            debris.dir = missile_facing(debris.x, debris.y, float(round_y), float(-round_x));
            debris.aim_at = std::pair{ (float(centre_x + round_x + round_y) + 0.5f) / 5, (float(centre_y + round_y - round_x) + 0.5f) / 5 };
            debris.born = now_ms;
            debris.dies = now_ms + std::uint32_t(std::max(d2d::rules::missile_range(info->range, info->lev_range, state->level), 1)) * 40;
            debris.level = state->level;
            debris.visual_only = true;
            debris.motion_z = -seed(client_calc(skill->clt_calc[1]));
            debris.target_x = (float(centre_x) + 0.5f) / 5; debris.target_y = (float(centre_y) + 0.5f) / 5;
            debris.subtile_x = centre_x + round_x; debris.subtile_y = centre_y + round_y;
        }
    }

// Aurastats damagepercent (25) and velocitypercent (67) go on its
// damage and pace; Iron Maiden returns calc1 % of its melee damage
// (event domeleedamage), Terror sends it running, Dim Vision and
// Cloak of Shadows blind it, Confuse and Attract make it neutral
// (align 1) for as long: it then fights other monsters, by the target
// kind 3 / 2 its cast set (FUN_005c3de0, FUN_005c3b90; ai.cpp's
// FUN_005dd610).
auto Fight::monster_states(std::uint32_t now_ms) -> void {
        for (auto& monster : monsters) {
            monster.dmg_pct = monster.speed_pct = monster.reflect_pct = monster.anim_pct = monster.attack_pct = 0;
            // Its own alignment (MonStats Align, make_monster) unless a state below sets another. game.exe sets
            // it only at events: Confuse's / Attract's end puts 0 (0x5c3db0 / 0x5c3b00 -> FUN_005543b0 with
            // DL 0) on the evil monsters they reach, so a good one (rogue2, Harrogath's defenders) stays good.
            monster.align = d2d::rules::unit_alignment(monster.row_align);
            monster.afraid = false;
            std::vector<Monster::SkillState*> effects{ &monster.curse, &monster.frenzy, &monster.self_state };
            for (auto& held : monster.states) effects.push_back(&held);
            for (auto* effect : effects) {
                if (effect->skill < 0) continue;
                if (now_ms >= effect->until) { end_state(*game_data, monster, *effect); continue; }
                const auto* skill = game_data->skills.get(effect->skill);
                if (!skill) continue;
                for (std::size_t aura_stat = 0; aura_stat < skill->aurastat.size(); ++aura_stat) {
                    if (skill->aurastat[aura_stat] == 25) monster.dmg_pct += calc(*skill, skill->aura_calc[aura_stat], effect->level);
                    if (skill->aurastat[aura_stat] == 67) monster.speed_pct += calc(*skill, skill->aura_calc[aura_stat], effect->level);
                    // attackrate and other_animrate: each the sum of its lists (FUN_00625480; objects.md), stat 68 the
                    // attack modes', 69 the others' (FUN_00623f50 0x624200 / 0x624334): Decrepify's -50 is 68's alone.
                    if (skill->aurastat[aura_stat] == 68) monster.attack_pct += calc(*skill, skill->aura_calc[aura_stat], effect->level);
                    if (skill->aurastat[aura_stat] == 69) monster.anim_pct += calc(*skill, skill->aura_calc[aura_stat], effect->level);
                }
                const auto& targets = skill->auratarget;
                if (targets == "ironmaiden") monster.reflect_pct += calc(*skill, skill->calc[0], effect->level);
                if (targets == "terror") monster.afraid = true;
                if (targets == "conversion") monster.align = 2;
                if (targets == "confuse" || targets == "attract") monster.align = 1;
            }
            std::erase_if(monster.states, [](const Monster::SkillState& held) { return held.skill < 0; });   // ended (end_state)
            // The chill's (state 0xb, FUN_0057af80): attackrate and other_animrate at its coldeffect, as its
            // velocitypercent (the walk %, monster_update).
            if (now_ms < monster.chill_until) {
                monster.attack_pct += chill_pct(*game_data, monster);
                monster.anim_pct += chill_pct(*game_data, monster);
            }
            // State 0x18 (put_slow): its own list's velocitypercent, attackrate and other_animrate.
            if (now_ms < monster.slow_until) {
                monster.speed_pct -= monster.slow_speed;
                monster.anim_pct -= monster.slow_rate;
                monster.attack_pct -= monster.slow_rate;
            }
            // The enemy auras over it (the player's, the merc's): Holy Freeze's
            // velocitypercent, attackrate and other_animrate, -dm34 each, as its
            // list holds them (FUN_005cedc0, rules::aura_list): 67 and 68 no lower
            // than its MonStats coldeffect (FUN_0057af30), 68 written as 69 too.
            if (monster.alive())
                for (const auto& aura : enemy_auras(monster)) {
                    std::array<int, 6> values{};
                    for (std::size_t aura_stat = 0; aura_stat < aura.skill->aurastat.size(); ++aura_stat)
                        values[aura_stat] = d2d::rules::eval_calc(game_data->skills, aura.skill->aura_calc[aura_stat], aura.env, aura.skill->id, aura.level);
                    for (const auto& [stat, value] : d2d::rules::aura_list(aura.skill->aurastat, values, chill_pct(*game_data, monster))) {
                        if (stat == 67) monster.speed_pct += value;
                        if (stat == 68) monster.attack_pct += value;
                        if (stat == 69) monster.anim_pct += value;
                    }
                }
            // The chill's end (LAB_0057ad80) takes shatter (107) off only while
            // it lives (FUN_005541b0, 0x57ada5): one that died chilled keeps it.
            if (monster.alive() && now_ms >= monster.chill_until) monster.shatter = false;
            if (monster.set_kind && now_ms >= monster.set_until) monster.set_kind = 0;   // event 10 (0x5a7f70 -> FUN_00573120)
        }
    }

auto Fight::charge(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
        charge(actor->charges, skill, skill_level ? skill_level(skill.id) : 1, now_ms, unit_key(kSoundOnPlayer, actor->id), actor->player.x, actor->player.y);
    }

// A charge on `held` (the player's, or a Shadow's), at most 3, auralen on. The level is the first charge's: FUN_005d3320
// writes stat 0x15f only when it makes the state's list (tools/emu/charge_add.py); a release takes the unit's when higher.
auto Fight::charge(std::vector<Charge>& held, const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms, std::uint64_t unit, float x, float y) -> void {
        auto found = std::ranges::find(held, skill.id, &Charge::skill);
        if (found == held.end()) found = held.insert(held.end(), Charge{ skill.id, lvl });
        found->count = std::min(found->count + 1, 3);
        const auto env = calc_env();
        found->until = now_ms + std::uint32_t(std::max(d2d::rules::eval_calc(game_data->skills, skill.auralen, env, skill.id, lvl), 1)) * 40;
        // The client's cltprgfunc for the count (FUN_004c6ac0): 12 / 13 play the prgsound's row, the hit's target always there.
        if (skill.clt_prg_func[std::size_t(found->count - 1)] != 12 && skill.clt_prg_func[std::size_t(found->count - 1)] != 13) return;
        const auto& names = game_data->state_names;
        const auto sound = d2d::rules::sound_ids::charge_up({ .prg_sound = skill.prg_sound, .progressive = skill.progressive,
                                                               .state = int(std::ranges::find(names, skill.aurastate) - names.begin()), .states = int(names.size()),
                                                               .stat = skill.aurastat[0], .stats = int(game_data->rules.stat_cost.size()), .listed = true, .count = found->count });
        cues.cue_on(unit, sound.value_or(0), now_ms, x, y);
    }

auto Fight::add_charges(const std::vector<Charge>& held, d2d::rules::Fighter& fighter, d2d::rules::Swing& swing, bool player_levels) -> void {
        const auto env = calc_env();
        for (const auto& charge : held) {
            const auto* skill = game_data->skills.get(charge.skill);
            if (!skill) continue;
            const int lvl = std::max(charge.level, player_levels && skill_level ? skill_level(charge.skill) : 0);
            const auto bonus = d2d::rules::charge_bonus(game_data->skills, *skill, env, lvl, charge.count);
            swing.ed_pct += bonus.ed_pct;
            swing.ar_pct += bonus.ar_pct;
            fighter.life_steal += bonus.life_steal;
            fighter.mana_steal += bonus.mana_steal;
            if (bonus.etype >= 0 && bonus.etype < 5) {
                auto& [low, high] = fighter.elem[std::size_t(bonus.etype)];
                low += bonus.elem_lo; high += bonus.elem_hi;
                if (bonus.etype == 2) fighter.cold_len = bonus.elem_len;   // FUN_0056c8e0 case 4 sets +0x30
                swing.freeze_len += bonus.freeze_len;
                // A finisher has no calc4 conversion of its own: the charge's is the record's.
                if (bonus.conv_pct > 0 && swing.conv_type < 0) { swing.conv_type = bonus.etype; swing.conv_pct = bonus.conv_pct; }
            }
        }
    }

// The player's charges' progressive_tohit (stat 0x145, their aurastat 325s): Dragon Flight's to-hit % on top of its own.
auto Fight::progressive_tohit() -> int {
        const auto env = calc_env();
        int total = 0;
        for (const auto& charge : actor->charges)
            if (const auto* skill = game_data->skills.get(charge.skill))
                total += d2d::rules::charge_bonus(game_data->skills, *skill, env, std::max(charge.level, skill_level ? skill_level(charge.skill) : 0), charge.count).ar_pct;
        return total;
    }

// FUN_0064b860's pick: a row with a Skill (+0x194 over 0) takes that skill's damage; one with MissileSkill
// (+5 bit 7) the missile's own skill (FUN_0064a280) when that's over 0, else the row's (0x64b9b6..0x64b9c2).
// explodingarrowexp2 (MissileSkill, Skill Exploding Arrow) off a player's Attack arrow (skill 0): Exploding
// Arrow's; off a merc's (RogueMissile, 336): RogueMissile's, which has none.
auto Fight::damage_skill(const Missile& missile) const -> const d2d::rules::Skill* {
        const auto* own = game_data->skills.get(missile.skill);
        if (!missile.info || missile.info->skill.empty()) return nullptr;
        if (missile.info->missile_skill && missile.skill > 0) return own;
        const auto* row_skill = skill_named(missile.info->skill);
        return row_skill ? row_skill : own;
    }

// A row with no Skill: its own physical and element at level lvl with
// their synergies (DmgSymPerCalc, EDmgSymPerCalc on `env`), the weapon
// at its SrcDamage.
auto Fight::row_damage(const GameData::MissileInfo& missile_info, int lvl, const d2d::rules::CalcEnv& env, int skill_id) const -> d2d::rules::MissileDamage {
        auto damage = d2d::rules::row_damage(missile_info.etype, missile_info.emin, missile_info.emax, missile_info.emin_lev, missile_info.emax_lev, missile_info.hitshift, missile_info.elen, missile_info.elen_lev, lvl);
        if (damage.etype >= 0 && lvl >= 1 && !missile_info.edmg_sym.empty()) {   // FUN_0064b100 / FUN_0064b1d0
            damage.elo = missile_elem(*game_data, missile_info, env, skill_id, lvl, false);
            damage.ehi = std::max(missile_elem(*game_data, missile_info, env, skill_id, lvl, true), damage.elo);
        }
        // FUN_0064b860 0x64b94f (FUN_0064aba0): stat 329..332 by the element on each end; magic has none.
        if (missile_info.apply_mastery && env.stat && damage.etype >= 0 && damage.etype <= 3) {
            const int mastery = env.stat(d2d::d2s::kPassiveFireMastery + damage.etype);
            damage.elo += d2d::rules::mul_div(damage.elo, mastery, 100);
            damage.ehi += d2d::rules::mul_div(damage.ehi, mastery, 100);
        }
        // FUN_0064b860's no-Skill branch (row +0x194 < 1): the row's own physical, FUN_0064af20 / FUN_0064aff0.
        damage.phys_lo = missile_phys(*game_data, missile_info, env, skill_id, lvl, false);
        damage.phys_hi = std::max(missile_phys(*game_data, missile_info, env, skill_id, lvl, true), damage.phys_lo);
        damage.srcdam = missile_info.src_damage;
        return damage;
    }

auto Fight::release(std::vector<Charge>& held, std::size_t monster_index, std::uint32_t now_ms, bool player_levels, d2d::rules::Rng& seed) -> void {
        release(held, monsters[monster_index].unit.x, monsters[monster_index].unit.y, now_ms, player_levels, seed);
    }

// The finisher's charges go off at the struck unit's spot (a monster's, a hostile player's): FUN_005d3cf0's prg
// reads only the target's place.
auto Fight::release(std::vector<Charge>& held, float target_x, float target_y, std::uint32_t now_ms, bool player_levels, d2d::rules::Rng& seed) -> void {
        std::vector<d2d::rules::HeldCharge> charges;
        const auto& names = game_data->state_names;
        for (const auto& charge : held)
            if (const auto* skill = game_data->skills.get(charge.skill))
                charges.push_back({ .skill = skill->id, .state = int(std::ranges::find(names, skill->aurastate) - names.begin()), .count = charge.count, .stored = charge.level,
                                    .current = player_levels && skill_level ? skill_level(skill->id) : 0, .prgstack = skill->prgstack, .funcs = skill->prgfunc });
        held.clear();
        for (const auto& release : d2d::rules::charge_releases(charges))
            prg(*game_data->skills.get(release.skill), release.func, release.count, release.level, target_x, target_y, now_ms, seed);
    }

auto Fight::prg(const d2d::rules::Skill& skill, ServerDoFunction func, int count, int lvl, float target_x, float target_y, std::uint32_t now_ms, d2d::rules::Rng& seed) -> void {
        if (int(func) <= 0) return;
        const auto env = calc_env();
        const auto& mname = count <= 1 ? skill.srvmissilea : count == 2 ? skill.srvmissileb : skill.srvmissilec;
        const auto mit = game_data->missiles.find(mname);
        const GameData::MissileInfo* missile_info = mit == game_data->missiles.end() ? nullptr : &mit->second;
        const int clamped = std::clamp(count, 1, 3);
        const int prg_val = d2d::rules::eval_calc(game_data->skills, skill.prgcalc[std::size_t(clamped - 1)], env, skill.id, lvl);
        if (func == ServerDoFunction::kReleaseAreaHit) {
            // Do 38 (FUN_005d3e80 -> FUN_005d3da0 -> FUN_0056b7e0 -> FUN_005d3cb0):
            // radius is prgcalc[charge - 1] (falling back to aurarangecalc at 0x5d3efd);
            // builds ONE 0x70-byte damage record on caster->seed (FUN_0056e170 then
            // FUN_0056e0c0) before the walk, then walks units within integer-subtile
            // area_reach of (target_x, target_y) (none when <= 0) passing skill.aura_filter
            // (0 -> 0x583, kClearLine traced from caster at 0x56b65b) and FUN_0057c6c0's
            // hostility check (align != 2).
            int area_radius = prg_val;
            if (area_radius == 0) area_radius = d2d::rules::eval_calc(game_data->skills, skill.aurarange, env, skill.id, lvl);
            d2d::rules::MissileDamage damage = d2d::rules::missile_damage(game_data->skills, skill, env, lvl);
            damage.srcdam = 0;
            d2d::rules::MissileRoll roll;
            if (damage.phys_hi > 0) roll.phys = damage.phys_lo + seed(damage.phys_hi - damage.phys_lo);
            if (damage.etype >= 0 && damage.etype <= 4 && damage.ehi > 0)
                roll.element = d2d::rules::aura_element_roll(damage.elo, damage.ehi, seed);
            if (area_radius <= 0) return;
            release_sights(skill, lvl, area_radius, target_x, target_y, now_ms);
            const std::array<int, 4> pierce{ int(actor->psum[d2d::d2s::kPassiveFirePierce]), int(actor->psum[d2d::d2s::kPassiveLightningPierce]), int(actor->psum[d2d::d2s::kPassiveColdPierce]), int(actor->psum[d2d::d2s::kPassivePoisonPierce]) };
            const int center_x = int(std::floor(target_x * 5)), center_y = int(std::floor(target_y * 5));
            for (std::size_t i = 0; i < monsters.size(); ++i)
                if (monsters[i].align != 2
                    && d2d::rules::area_reach(monsters[i].unit.x.subtile() - center_x, monsters[i].unit.y.subtile() - center_y, area_radius)
                    && aura_takes(skill, monsters[i], actor->player.x, actor->player.y, false))
                    land(i, d2d::rules::missile_blow(damage, target_of(i, true, now_ms), pierce, seed, { .hit = true }, &roll), true, now_ms, player_foe_id());
            // The walk takes every unit type its filter does: a player hostile to the caster too (FUN_0057c6c0 by the
            // relation bit 8, may_strike), the same record, after the monsters here as the other area walks.
            for (Hero* other : heroes)
                if (may_strike(*other) && d2d::rules::area_reach(other->player.x.subtile() - center_x, other->player.y.subtile() - center_y, area_radius)
                    && player_takes(skill.aura_filter, other->player.x, other->player.y, false, false, actor->player.x, actor->player.y))
                    land_on_player(*other, d2d::rules::missile_blow(damage, player_struck(*other), pierce, seed, { .hit = true }, &roll));
            return;
        }
        // Do 39 (FUN_005d3f90) and do 41 (FUN_005d5080) step the caster's seed first thing and draw on {that low, 666}.
        d2d::rules::Rng scatter{ func == ServerDoFunction::kReleaseScatter ? seed.next() : 0 };
        const std::uint32_t spread_seed = func == ServerDoFunction::kReleaseSpread ? seed.next() : 0;
        // 37 / 143 (FUN_005d4e70, FUN_005d4f40) step it first too and draw nothing on it, a missing missile or not:
        // Fists of Fire's first charge runs 143 with no missile (tools/emu/release_ring.py).
        if (func == ServerDoFunction::kReleaseMissileAtUnits || func == ServerDoFunction::kReleaseMissileAtUnitsSecondScan)
            static_cast<void>(seed.next());
        if ((func == ServerDoFunction::kReleaseNova || func == ServerDoFunction::kReleaseScatter) && missile_info) {
            auto put = [&](float x, float y, float velocity_x, float velocity_y, int range) {
                Missile missile{ missile_info, x, y, velocity_x, velocity_y, missile_heading(velocity_x, velocity_y), now_ms, now_ms + std::uint32_t(std::max(range, 1)) * 40, {} };
                missile.friendly = true; missile.caster = actor->id; missile.skill = skill.id; missile.level = lvl;
                seed_made(missile);
                missiles.push_back(std::move(missile));
                return missiles.size() - 1;
            };
            if (func == ServerDoFunction::kReleaseNova) {
                const auto shared = std::make_shared<std::vector<int>>();
                // FUN_005d4db0: calc1 is added to the velocity (FUN_00663270 + calc1 into FUN_0056d400), the
                // missiles live their row's frames (tools/emu/release_missiles.py).
                const int faster = d2d::rules::eval_calc(game_data->skills, skill.calc[0], env, skill.id, lvl);
                const float speed = missile_speed(d2d::rules::missile_velocity(missile_info->vel + faster, missile_info->vel_lev, lvl));
                const int range = missile_info->range + missile_info->lev_range * lvl;
                for (int k = 0; k < 64; ++k) {
                    const auto [aim_x, aim_y] = d2d::rules::kNovaRing[std::size_t(k)];
                    const float length = std::hypot(float(aim_x), float(aim_y));
                    auto& shot = missiles[put(target_x, target_y, float(aim_x) / length * speed, float(aim_y) / length * speed, range)];
                    shot.struck = shared; shot.aim_at = offset_target(target_x, target_y, aim_x, aim_y);   // FUN_0056d400 round the target
                }
            } else {
                // FUN_005d3f90 falls back to aurarange when prgcalc[clamped - 1] is 0; non-positive fires none.
                const int radius = prg_val != 0 ? prg_val : d2d::rules::eval_calc(game_data->skills, skill.aurarange, env, skill.id, lvl);
                if (radius > 0)
                    for (int k = 0; k < radius * radius; ++k) {
                        const auto [offset_x, offset_y] = d2d::rules::release_scatter_offset(scatter, radius);
                        if (offset_x * offset_x + offset_y * offset_y > radius * radius) continue;
                        const float x = target_x + float(offset_x) / 5, y = target_y + float(offset_y) / 5;
                        if (!level->blocked(x, y, 0x04)) put(x, y, 0, 0, missile_info->range + missile_info->lev_range * lvl);
                    }
            }
            return;
        }
        // 40 (FUN_005d5010, Royal Strike's first): the count's missile standing
        // at the target (FUN_0056ede0: its meteor). 41 (FUN_005d5080, its
        // third): prgcalc of them from the target toward random points
        // round it. 37 / 143 (FUN_005d4e70 -> FUN_005d4150, FUN_005d4f40 ->
        // FUN_005d4870): the count's missile on kReleaseRing, stepping prgcalc
        // entries (else aurarange) while the byte offset stays under 0x100.
        // Flags 3: start at the target, aim relative. Hops are skill 0x118's
        // Param2 + 1 (FUN_004efc20); 143 writes them only for missile row 0x238.
        // Their path callbacks (FUN_005d40f0 for 37, FUN_005d4680 for 143) cap
        // the range at 77 (0x4d) and give the path type 10, a route of points.
        // FUN_005d4680 lays 143's a wobbling route (rules::wobble_route) on the
        // missile's seed (unit +0x20: Missile::seed, which launch takes off the game seed).
        if (!missile_info) return;
        // The client's own releases send the same: 36's ring (prg 10, FUN_004f2e90 -> FUN_004c70d0), 37's (prg 11,
        // FUN_004f2f20 -> FUN_004f2b20, the callback FUN_004f2ac0), 143's (prg 83, FUN_004f2fe0 -> FUN_004f2dd0, the
        // route FUN_004f2be0), 40's (prg 14, FUN_004f33b0), 41's (prg 15, FUN_004f3430 -> FUN_004f3290) and 39's (prg 9).
        if (func == ServerDoFunction::kReleaseAtTarget) {
            if (lvl > 0) launch(*missile_info, skill, lvl, target_x, target_y, 0, 0, missile_info->range, now_ms);
            return;
        }
        if (func == ServerDoFunction::kReleaseSpread) {
            // FUN_005d5080 uses prgcalc[clamped - 1] with no fallback and fires none when <= 0.
            d2d::rules::Rng spread{ spread_seed };
            for (int k = 0; k < prg_val; ++k) {
                const auto [offset_x, offset_y] = d2d::rules::release_spread_offset(spread);
                auto& released = launch(*missile_info, skill, lvl, target_x, target_y, float(offset_x) / 5, float(offset_y) / 5, missile_info->range + missile_info->lev_range * lvl, now_ms);
                released.way_x = offset_x; released.way_y = offset_y;
                released.way_seed = spread.low;
            }
            return;
        }
        if (func == ServerDoFunction::kReleaseMissileAtUnits || func == ServerDoFunction::kReleaseMissileAtUnitsSecondScan) {
            int step = prg_val > 0 ? prg_val : d2d::rules::eval_calc(game_data->skills, skill.aurarange, env, skill.id, lvl);
            if (step < 1) step = 1;
            const bool second = func == ServerDoFunction::kReleaseMissileAtUnitsSecondScan;
            const auto* hop_skill = game_data->skills.get(d2d::rules::kReleaseHopSkill);
            const int hops = d2d::rules::release_ring_hops(hop_skill ? hop_skill->par[1] : 0, missile_info->id, second);
            const int range = std::min(missile_info->range + missile_info->lev_range * lvl, 77);   // FUN_005d40f0 / FUN_005d4680
            d2d::rules::visit_release_ring(step, [&](std::pair<int, int> offset) {
                auto& missile = launch(*missile_info, skill, lvl, target_x, target_y, float(offset.first) / 5, float(offset.second) / 5, range, now_ms);
                if (!second || missile_info->id == d2d::rules::kReleaseHopMissile) missile.hops = hops;
                if (second) {
                    // FUN_005d4870's flags 3: its path's target is the start plus the offset, the type 4 aim its
                    // first frame follows before the route's points (missile_fly).
                    missile.aim_at = std::pair{ target_x + float(offset.first) / 5, target_y + float(offset.second) / 5 };
                    const int from_x = level->world_x * 5 + int(std::floor(target_x * 5)), from_y = level->world_y * 5 + int(std::floor(target_y * 5));
                    missile.route = d2d::rules::wobble_route(from_x, from_y, from_x + offset.first, from_y + offset.second, range, missile_seed(missile, spawning.game));
                }
            });
            return;
        }
        if (std::ranges::find(told, -1000 - int(func)) != told.end()) return;
        told.push_back(-1000 - int(func));
        d2d::log::info("not implemented: {}'s release srvprgfunc {} ({} charges)", skill.name, int(func), count);
    }

// Rabies (do 121, FUN_005c8ad0) after its hit: FUN_005c7db0(target, length, skill, level), with length the skill's
// poison length (FUN_00644f20, flag 1: ELen with its synergy). Nothing below level 1. FUN_005c7b10 puts the skill's
// auratargetstate (rabies) on the unit till the game frame plus length (FUN_006251f0, end FUN_006260b0) with its
// aurastats, only when it isn't on already (FUN_006256b0); when it went on, FUN_005c7ce0 makes srvmissilea
// (rabiesplague, FUN_005d3cf0) through FUN_0059fa30 with flags 0x8000: owner and source the infected unit, its
// data (+0x28 / +0x2c, FUN_0064a710 / FUN_0064a760) the caster's type and id, at the skill and level, and its
// frames the request's +0x4c (flag 0x8000 at 0x59fa30): the length, not the row's Range + LevRange (0x5c7d3f).
// tools/emu/druid_state_dos.py runs the three.
// A contagion's hit (hit 53) calls it too, with its frames left for the length.
auto Fight::rabies_infect(int struck, int length, const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms) -> void {
        if (lvl < 1) return;
        const auto found = skill.srvmissilea.empty() ? game_data->missiles.end() : game_data->missiles.find(skill.srvmissilea);
        const std::uint32_t until = now_ms + std::uint32_t(std::max(length, 0)) * 40;
        float x = 0, y = 0;
        if (struck >= 0) {
            if (std::size_t(struck) >= monsters.size()) return;
            auto& monster = monsters[std::size_t(struck)];
            const bool held = std::ranges::any_of(monster.states, [&](const Monster::SkillState& state) {
                const auto* other = game_data->skills.get(state.skill);
                return now_ms < state.until && other && other->auratarget == skill.auratarget;
            });
            if (held) return;
            monster.states.push_back({ skill.id, lvl, until });
            x = monster.unit.x; y = monster.unit.y;
        } else {
            Hero* hero = hero_of((-struck - 2) / 2);
            if (!hero || (hero->rabies.skill >= 0 && now_ms < hero->rabies.until)) return;
            hero->rabies = { skill.id, lvl, until };
            x = hero->player.x; y = hero->player.y;
        }
        if (found == game_data->missiles.end()) return;
        const auto& plague_info = found->second;
        auto& plague = launch(plague_info, skill, lvl, x, y, 0, 0, length, now_ms);
        plague.infected = struck >= 0 ? monsters[std::size_t(struck)].id : struck;
    }

// rabiesplague's frame (do 30, FUN_005b0010): with its owner (the infected unit) standing (FUN_005541b0) and the
// caster found by its data (FUN_00552f60), it rides the unit's subtile (FUN_005a99e0). Every Param1 (at least 1)
// frames of its age (FUN_0064a3b0: d2d's age less 1, missile do 7's count) SubMissile1 (rabiescontagion) goes from
// it (FUN_0059fa30 flags 2: the plague its source, a target relative to its subtile) to rand(2r + 1) - r on each axis,
// x first, r = Param2, both drawn on the caster's seed (unit +0x20, 0x5b0158); the contagion's data (+0x28) is the
// end frame of the infected unit's rabies state (FUN_006256b0, FUN_00626090), none once the state is gone. No owner
// or no caster: FUN_005adf10(0, 1), the plague ends.
auto Fight::rabies_plague(Missile& plague, const d2d::rules::Skill& skill, int age, std::uint32_t now_ms) -> void {
        float x = 0, y = 0;
        std::optional<std::uint32_t> state_end;
        bool stands = false;
        if (plague.infected >= 0) {
            const auto found = std::ranges::find(monsters, plague.infected, &Monster::id);
            if (found != monsters.end() && found->alive() && found->mode != "DT" && found->mode != "DD") {
                stands = true;
                x = found->unit.x; y = found->unit.y;
                for (const auto& state : found->states)
                    if (const auto* other = game_data->skills.get(state.skill); other && other->auratarget == skill.auratarget && now_ms < state.until) state_end = state.until;
            }
        } else if (const Hero* hero = hero_of((-plague.infected - 2) / 2)) {
            stands = hero->character.stats.values[d2d::d2s::kLife] > 0 && hero->pmode != kModeDT && hero->pmode != kModeDD;
            x = hero->player.x; y = hero->player.y;
            if (hero->rabies.skill >= 0 && now_ms < hero->rabies.until) state_end = hero->rabies.until;
        }
        Hero* caster = hero_of(plague.caster);
        if (!stands || !caster) {
            plague.dies = now_ms;
            return;
        }
        const int ride_x = int(std::floor(x * 5)), ride_y = int(std::floor(y * 5));
        plague.x = (float(ride_x) + 0.5f) / 5; plague.y = (float(ride_y) + 0.5f) / 5;
        if (plague.launched) {                                    // FUN_00650910 moves its path there
            plague.flight.x = (std::uint32_t(level->world_x * 5 + ride_x) << 16) + 0x8000;
            plague.flight.y = (std::uint32_t(level->world_y * 5 + ride_y) << 16) + 0x8000;
        }
        const auto& info = *plague.info;
        const auto sub = info.sub.empty() ? game_data->missiles.end() : game_data->missiles.find(info.sub);
        if (sub == game_data->missiles.end() || (age - 1) % std::max(info.param1, 1) != 0) return;
        const int radius = info.param2;
        const int offset_x = caster->seed(2 * radius + 1) - radius;
        const int offset_y = caster->seed(2 * radius + 1) - radius;
        auto& contagion = launch(sub->second, skill, plague.level, plague.x, plague.y, float(offset_x) / 5, float(offset_y) / 5, sub->second.range, now_ms);
        contagion.aim_at = offset_target(plague.x, plague.y, offset_x, offset_y);
        if (state_end) contagion.data = *state_end / 40;
    }

// Hit 53 (FUN_005aca50) and dmg 11 (FUN_005ad530): frames left, the contagion's data (+0x28) less the game frame;
// over 9 and no more than the owner's poison length (FUN_00644f20, flag 1) it infects (FUN_005c7db0 for those
// frames, returns 2: the damage, on it goes) and the record's poison length is those frames; else hit 53 returns 1
// (it ends, no damage) and dmg 11 clears the poison. The owner is the caster.
auto Fight::contagion_left(const Missile& contagion, int frame) -> std::optional<int> {
        const auto* skill = game_data->skills.get(contagion.skill);
        if (!skill || !hero_of(contagion.caster)) return std::nullopt;
        const int left = int(contagion.data) - frame;
        if (left <= 9 || left > d2d::rules::elem_length(game_data->skills, *skill, calc_env(), contagion.level)) return std::nullopt;
        return left;
    }

}  // namespace d2d::game
