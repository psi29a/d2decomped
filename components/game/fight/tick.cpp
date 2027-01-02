// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): casting, targets and the fight's part of the tick. The rest is in this
// directory.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "client/ask.hpp"
#include "cues.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "level.hpp"
#include "log.hpp"
#include "missile_flight.hpp"
#include "spawning.hpp"

#include <aura_filter.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <item_events.hpp>
#include <item_price.hpp>
#include <level_ids.hpp>
#include <melee_reach.hpp>
#include <merc.hpp>
#include <missile_hits.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <motion.hpp>
#include <overlays.hpp>
#include <points.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <start_sight.hpp>
#include <unit_size.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <functional>
#include <limits>
#include <map>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

int mon_bin_row(const GameData& game_data, std::size_t bin_id) {
    if (bin_id < game_data.mon_bin.size()) return int(game_data.mon_bin[bin_id]);
    return game_data.mon_bin.empty() ? int(bin_id) : -1;
}

const d2d::rules::MonType* mon_type_at(const GameData& game_data, int type) {
    return type >= 0 && std::size_t(type) < game_data.monsters.types.size() ? &game_data.monsters.types[std::size_t(type)] : nullptr;
}

}  // namespace

// A monster's or summon's max damage is its last swing's
// (rules::swing_max_damage), the merc's its max damage stats (merc_foe).
// None has a left skill: every FUN_005701b0 call with EDX 1 is a player's
// (FUN_0055c5c0, FUN_0056af80 test unit type 0; FUN_0055da70 /
// FUN_00580280 put a player's saved hands back).
// Diablo's score of a pet or monster (FUN_005e8530 reads any unit's stats
// so): its resists as stats 0x24 / 0x25 / 0x27 / 0x29 / 0x2b, raw, and its
// aura as its right skill (FUN_005701b0 sets it: a merc's FUN_005e4d30, a
// summon's FUN_005c4470, Aura Enchanted's FUN_005a1650) at its level.
// A monster's or summon's max damage is its last swing's (rules::swing_max_damage),
// the merc's its max damage stats (merc_foe).
// None has a left skill: every FUN_005701b0 call with EDX 1 is a player's
// (FUN_0055c5c0, FUN_0056af80 test unit type 0; FUN_0055da70 / FUN_00580280
// put a player's saved hands back).
d2d::rules::DiabloPick unit_pick(const GameData& game_data, std::array<int, 5> res, int aura, int aura_level, int max_damage) {
    d2d::rules::DiabloPick pick;
    pick.max_damage = max_damage;
    std::tie(pick.damage_resist, pick.magic_resist, pick.fire_resist, pick.light_resist, pick.cold_resist) = std::tuple{ res[0], res[1], res[2], res[3], res[4] };
    if (const auto* skill = aura > 0 ? game_data.skills.get(aura) : nullptr) { pick.right_skill = skill->id; pick.right_level = aura_level; pick.right_rank = skill->attack_rank; }
    return pick;
}

// A cast's cost (FUN_0056bfe0): a charged entry's (Hero::charge, for
// that skill) is a charge and no mana, else the skill's mana.

// A cast's cost (FUN_0056bfe0, after the skill's start or do function):
// from a charged entry for that skill, one charge (FUN_0056bec0) and no
// mana; else its mana.
auto Fight::from_charges(int skill) const -> bool { return actor->item_charge.item >= 0 && actor->item_charge.skill == skill; }

// The cast's entry still there at cast time (FUN_00647840): its item
// active, the same level, charges left.
auto Fight::charge_live() const -> bool {
        const auto& cast = actor->item_charge;
        return std::ranges::any_of(charged_skills(actor->character.items),
                                   [&](const ChargedSkill& had) { return had.item == cast.item && had.skill == cast.skill && had.level == cast.level; });
    }

auto Fight::cast_level(int skill) const -> int {
        if (from_charges(skill) && !charge_live()) return 0;
        return skill_level ? skill_level(skill) : 0;
    }

auto Fight::can_pay(const d2d::rules::Skill& skill) const -> bool {
        if (from_charges(skill.id)) return charge_live();
        return actor->character.stats.values[blood_mana() ? d2d::d2s::kLife : d2d::d2s::kMana] >= cost_of(skill, cast_level(skill.id));
    }

auto Fight::cost_of(const d2d::rules::Skill& skill, int lvl) const -> int { return from_charges(skill.id) ? 0 : d2d::rules::mana_formula(skill, lvl); }

// Whether the player's skill can go now (FUN_00647960), game.exe's status: 0, or the first
// of 3 no row, 7 level 0, 6 aura, 5 passive, 2 the weapon (skill_refused), 1 mana (cost_of),
// 4 restrict (Skill::restrict_form), 1 startmana x 256 out of state inferno, 8 skilldelay on
// and the skill's delay above 0.

// In state 0x72 (Blood Mana's curse, curses[0]) the cost is asked of life (FUN_00647540: stat 6,
// not 8). FUN_00647840's status 2 (an entry's item at 0 charges) never comes: the stat hook takes
// the entry away at 0 (SKILLS_AddOrRemoveItemSkill, skills.md "Item charges"), as charged_skills
// does.
auto Fight::skill_status(int skill, std::uint32_t now_ms) -> int {
        const auto* row = game_data->skills.get(skill);
        if (!row) return 3;
        const int lvl = cast_level(skill);
        if (lvl <= 0) return 7;
        if (row->aura) return 6;
        if (row->passive) return 5;
        if (skill_refused(*game_data, actor->character, skill)) return 2;
        const auto mana = actor->character.stats.values[d2d::d2s::kMana];
        if ((blood_mana() ? actor->character.stats.values[d2d::d2s::kLife] : mana) < cost_of(*row, lvl)) return 1;
        // FUN_00644060: restrict 0 refuses a player in a restrict state (FUN_0063a510: wolf, bear), 2 asks for
        // one and for one of State1..3 (the list ends at the first empty), any other value passes.
        if (row->restrict_form == 0 || row->restrict_form == 2) {
            const bool shifted = std::ranges::any_of(actor->self_states, [&](const auto& held) {
                const auto* held_row = game_data->skills.get(held.skill);
                const auto found = held_row ? game_data->states.find(held_row->aurastate) : game_data->states.end();
                return found != game_data->states.end() && found->second.restrict_form;
            });
            bool listed = false;
            for (const auto& name : row->restrict_states) {
                if (name.empty()) break;
                if (state_of(name)) { listed = true; break; }
            }
            if (row->restrict_form == 0 ? shifted : !(shifted && listed)) return 4;
        }
        if (row->startmana > 0 && mana < std::int64_t(row->startmana) * 256 && now_ms >= actor->burning) return 1;   // FUN_006440f0
        if (now_ms < actor->skill_delay && d2d::rules::eval_calc(game_data->skills, row->delay, calc_env(), skill, lvl) > 0) return 8;   // FUN_006478f0
        return 0;
    }

// The client's ask before a skill goes (FUN_004610c0): status 1, 2 or 4 on a skill with
// AttackNoMana asks again for Attack (0), which goes in its place, silently. 0 or 5 goes:
// the skill that goes.

// Else -1 and the status's line (0x711ddc): 1 needmana, 2..4 impossible, 6..8 none.
auto Fight::ask(int skill, std::uint32_t now_ms) -> int {
        int status = skill_status(skill, now_ms);
        if (const auto* row = game_data->skills.get(skill); row && row->attack_no_mana && (status == 1 || status == 2 || status == 4)) {
            skill = 0;
            status = skill_status(skill, now_ms);
        }
        if (status == 0 || status == 5) return skill;
        if (status == 1) need_mana(now_ms);
        else if (status >= 2 && status <= 4) impossible(now_ms);
        return -1;
    }

// FUN_0056f640 after its InTown test (0x56f6eb..0x56f74b), before the start function and the cost: a row
// with lineofsight (+0x18f) takes the target point (FUN_0056d2c0: the target unit's subtile, else the
// path's), and FUN_00645950 walks it to the caster's subtile under the row's mask (rules::start_sight_open).
// A blocked line returns 0 with no sound (the InTown refusal's FUN_005809d0 is its own branch): nothing paid,
// no mode. The client's start (FUN_004c6140, 0x4c617d..0x4c61e2) tests the same before its cltstfunc.
// A pet's cast (FUN_005a75c0 -> FUN_0056faf0 -> FUN_0056f640: a Shadow's Psychic Hammer and sentries, shadow_cast)
// and an item's start (+8 & 2, item_cast) ask it from their own caster.
// A joined client's command carries floats (protocol.cpp), game.exe's a word per axis: a point that isn't
// finite, or is farther off than any level, is refused before it's turned into subtiles.
auto Fight::start_sight_open(const d2d::rules::Skill& skill, float target_x, float target_y,
                             std::optional<std::pair<float, float>> from) const -> bool {
        if (skill.line_of_sight == 0 || !level) return true;
        constexpr float kFarCells = 65536.f;
        if (!std::isfinite(target_x) || !std::isfinite(target_y) || std::abs(target_x) > kFarCells || std::abs(target_y) > kFarCells) return false;
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        const auto [from_x, from_y] = from.value_or(std::pair{ float(actor->player.x), float(actor->player.y) });
        return d2d::rules::start_sight_open(skill.line_of_sight, sub(target_x), sub(target_y), sub(from_x), sub(from_y),
                                            [this](int at_x, int at_y, int mask) {
                                                return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, std::uint16_t(mask));
                                            });
    }

// The end of the swing skill's do (FUN_0056f7f0 at LAB_0056fa93): its delay (Skills.txt
// `delay`, frames) above 0 puts the player in skilldelay till now plus it (FUN_0056ef90).
// An SQ skill (anim 0x12) only while its sequence position (unit +0x38, units.md) is under
// a row: only an event on row 0, Charge's, whose delay is 0. Dragon Flight's events (rows 9,
// 14) never start it, so the sequence path doesn't call this. A shift back (shift_back)
// starts it too (FUN_0056f020).
auto Fight::start_delay(std::uint32_t now_ms) -> void {
        const auto* row = game_data->skills.get(actor->swing_skill);
        if (!row) return;
        const int lvl = skill_level ? skill_level(row->id) : 1;
        if (const int delay = d2d::rules::eval_calc(game_data->skills, row->delay, calc_env(), row->id, lvl); delay > 0) actor->skill_delay = now_ms + std::uint32_t(delay) * 40;
    }

// FUN_004c6680's guard runs min(delay, 12) frames from the do (client_skill_guard); a cast's do comes on its
// SC mode's action frame at the player's cast rate (set_pmode's), so the guard ends that far on. Till then
// game.exe's client is in its own cast mode, which takes no new skill either.
auto Fight::ground_cast_guard(int skill, std::uint32_t now_ms) -> std::uint32_t {
        const auto* row = game_data->skills.get(skill);
        if (!row) return 0;
        const int lvl = skill_level ? skill_level(row->id) : 1;
        const int delay = d2d::rules::eval_calc(game_data->skills, row->delay, calc_env(), row->id, lvl);
        if (delay <= 0) return 0;
        const auto& anim = player_anim(kModeSC);
        const std::uint32_t action = anim.frames && anim.action >= 0
            ? std::uint32_t(d2d::rules::cast_action_ticks(anim.action, int(anim.speed ? anim.speed : 256), actor->player_combat.fcr)) * 40 : 0;
        return client_skill_guard(now_ms + action + std::uint32_t(delay) * 40, now_ms + action);
    }

auto Fight::pay(const d2d::rules::Skill& skill, int lvl) -> void {
        auto& mana = actor->character.stats.values[d2d::d2s::kMana];
        actor->last_paid = 0;
        if (from_charges(skill.id)) (void)use_charge(actor->character.items, actor->item_charge);
        else if (blood_mana()) { if (skill.mana != 0 || skill.lvlmana != 0) (void)blood_pay(d2d::rules::mana_cost(skill, lvl)); }   // FUN_0056bfe0 -> FUN_005d2b60
        else { actor->last_paid = d2d::rules::mana_paid(skill, lvl, mana); mana -= actor->last_paid; }
    }

auto Fight::blood_mana() const -> bool {
        const auto* curse = game_data->skills.get(actor->curses[0].skill);
        return curse && curse->auratarget == "blood_mana";
    }

// Short of it the state goes and life is set to 1 (0x100), false; paid, the state goes once life is
// under the curse's Param5 (+0x158) points.
auto Fight::blood_pay(std::int64_t cost) -> bool {
        auto& life = actor->character.stats.values[d2d::d2s::kLife];
        const auto* curse = game_data->skills.get(actor->curses[0].skill);
        if (life < cost) { actor->curses[0] = {}; life = 0x100; return false; }
        life -= cost;
        if (curse && life < std::int64_t(curse->par[4]) * 256) actor->curses[0] = {};
        return true;
    }

// A skill with no start function pays in its do, on the cast mode's action frame (FUN_0056f7f0 ->
// FUN_0056bfe0): a cast cut off before it costs nothing, and short of the mana by then it pays nothing
// (mana_paid) and stands. A start function pays at the command unless the row has UseManaOnDo
// (FUN_0056f640, 0x56f78c; V read): Plague Javelin and Blade Fury have both and pay in the do.
// cast_summon and start_swing still pay at the command through pay(); in game.exe
// their srvstfunc-none rows (summons, Smite, Frenzy, Double Swing, Hunger) also pay in the do
// (0x56f773, 0x56fa57; V read): not moved, not claimed.
// A get-hit start clears the queued event (FUN_0057fe30 -> FUN_00553990 -> FUN_00540e60 at
// 0x57fe78; V read), so a cut cast pays nothing; the oracle models that, it does not run it.
auto Fight::owe(const d2d::rules::Skill& skill, int lvl) -> void {
        if (skill.srvstfunc == ServerStartFunction::kNone || skill.use_mana_on_do) actor->owed = { skill.id, lvl };
        else pay(skill, lvl);
    }

auto Fight::settle_cast() -> void {
        const auto owed = std::exchange(actor->owed, {});
        actor->last_paid = 0;                                   // nothing owed: nothing to give back
        const auto* skill = owed.skill >= 0 ? game_data->skills.get(owed.skill) : nullptr;
        if (skill) pay(*skill, owed.lvl);
    }

// Holy Shield (FUN_005c9480): the holyshield state for auralencalc
// ticks, its aurastats (toblock dm56) on the player. Without a shield
// it is refused before this (weapon_gate: itypea1 shld).

// Its row has no auraevent and no passivestat, so the aura events
// (+0x84) and the passive part (FUN_005c6dc0) add nothing (skills.md).
auto Fight::cast(int skill, std::uint32_t now_ms, std::optional<std::pair<float, float>> point, int unit, int unit_type) -> bool {
        const auto* skill_row = game_data->skills.get(skill);
        if (!skill_row || dead() || actor->pmode >= 0 || !self_cast(*skill_row)) return false;
        if (ask(skill, now_ms) != skill) return false;
        // Armageddon's line runs from the point the command names (the path's, FUN_0056d2c0).
        const auto [at_x, at_y] = point.value_or(std::pair{ actor->player.x, actor->player.y });
        if (!start_sight_open(*skill_row, at_x, at_y)) return false;
        if (skill_row->srvdofunc == ServerDoFunction::kUnsummon && (unit_type != 1 || !unsummonable(unit))) return false;
        actor->cast_unit = unit; actor->cast_unit_type = unit_type;
        // Thunder Storm's start (srvstfunc 13, FUN_005c91c0): the skill record's +0x18 (the last struck unit's id,
        // storm_last) back to -1 and its +0x1c to 1, which makes the cast's do (FUN_005ca4d0) put the state on, the
        // periodic runs having +0x1c 0 strike instead. So a fresh cast starts the bolts' ring over (rules::ring_pick).
        if (skill_row->srvstfunc == d2d::rules::ServerStartFunction::kThunderStorm) actor->storm_last = -1;
        const int lvl = cast_level(skill);
        owe(*skill_row, lvl);
        actor->swing_skill = skill;
        actor->attack_mon = actor->attack_player = -1;
        set_pmode(kModeSC, now_ms);
        actor->pstruck = false;
        return true;
    }

// Frenzy's state (FUN_005d8c70): each call raises it a level (Frenzy: at the do
// after a landed blow, Fight::strike; Feral Rage and Maul: on the hit), up to the skill's (Feral Rage's and Maul's, FUN_005c77c0: up to their
// calc2, level / 2 + 3), for auralencalc ticks; its aurastats (velocitypercent
// dm34, attackrate dm56) are taken at that level.
auto Fight::frenzy(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        const auto env = calc_env();
        const auto found = std::ranges::find(actor->self_states, skill.id, &SelfState::skill);
        const int most = skill.srvdofunc == ServerDoFunction::kStackingStrike ? d2d::rules::eval_calc(game_data->skills, skill.calc[1], env, skill.id, lvl) : lvl;
        const int frenzy_charges = std::min(found == actor->self_states.end() ? 1 : found->level + 1, most);
        const auto until = now_ms + std::uint32_t(std::max(d2d::rules::eval_calc(game_data->skills, skill.auralen, env, skill.id, lvl), 1)) * 40;
        if (found == actor->self_states.end()) actor->self_states.push_back({ skill.id, frenzy_charges, until, actor->next_effect_instance(), {}, most });
        else *found = { skill.id, frenzy_charges, until, found->instance, {}, most };
    }

auto Fight::next_target() -> bool {
        const auto* skill = game_data->skills.get(actor->swing_skill);
        if (skill && skill->srvdofunc == ServerDoFunction::kRepeatedHit) { other_target(); return actor->attack_mon >= 0; }
        return actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < monsters.size() && monsters[std::size_t(actor->attack_mon)].alive();
    }

// The range of the weapon in hand (FUN_00622870: FUN_0063c9b0's, the
// right hand's else the left's; its rangeadder), 0 with none.
auto Fight::weapon_range() const -> int {
        for (const int slot : { d2d::d2s::body_location::kRightArm, d2d::d2s::body_location::kLeftArm }) {
            const auto held = std::ranges::find_if(actor->character.items, [&](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot; });
            if (held == actor->character.items.end()) continue;
            const auto info = game_data->rules.item_info.find(held->code);
            if (info != game_data->rules.item_info.end() && d2d::rules::type_is(game_data->rules, info->second.type, "weap") && (held->flags & 0x4100u) == 0) return info->second.range_adder;
        }
        return 0;
    }

auto Fight::in_reach() const -> std::vector<int> {   // 0x4c7bd0: melee range + 4
        std::vector<int> out;
        if (d2d::rules::level_ids::is_town(level->id)) return out;
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        const auto wall = [&](std::uint16_t mask) { return [this, mask](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, mask); }; };
        const int range = weapon_range(), radius = range + 4, player_x = sub(actor->player.x), player_y = sub(actor->player.y);
        const auto rooms = near_rooms(*game_data, *level, actor->player.x, actor->player.y);
        for (std::size_t i = 0; i < monsters.size(); ++i) {
            const auto& monster = monsters[i];
            if (!monster.targetable() || monster.align == 2) continue;   // a converted one is no foe (FUN_00554200)
            if (!std::ranges::contains(rooms, std::pair{ level, room_of(*level, monster.unit.x, monster.unit.y) })) continue;
            const int dx = sub(monster.unit.x) - player_x, dy = sub(monster.unit.y) - player_y;
            if (dx * dx + dy * dy > radius * radius) continue;
            const auto* type_info = mon_type_at(*game_data, monster.type);
            const int size = type_info ? type_info->size : 0;
            const int base = type_info ? type_info->base : -1;
            const int apart = d2d::rules::unit_distance(dx, dy, 2, size);
            const bool tentacle = base >= 0 && (base == mon_bin_row(*game_data, 0x102) || base == mon_bin_row(*game_data, 0x105));
            const bool melee = d2d::rules::melee_reach(apart, range, tentacle, 0,
                                                       [&] { return d2d::rules::sight_blocked(player_x, player_y, 2, player_x + dx, player_y + dy, size, wall(0x804)); });
            if (melee && !d2d::rules::sight_blocked(player_x, player_y, 0, player_x + dx, player_y + dy, 0, wall(0x04))) out.push_back(int(i));
        }
        return out;
    }

auto Fight::engage(std::uint32_t now_ms) -> std::optional<std::pair<float, float>> {
        if (actor->attack_mon < 0 && actor->attack_player >= 0 && actor->pmode < 0) {   // a hostile player: up to them, then the swing
            const Hero* struck = hero_of(actor->attack_player);
            if (!struck || !may_strike(*struck)) { actor->attack_player = -1; return std::nullopt; }
            const auto* skill = game_data->skills.get(actor->attack_skill);
            const float apart = std::hypot(struck->player.x - actor->player.x, struck->player.y - actor->player.y);
            if (skill && moving_skill(*skill) && (skill->srvdofunc != ServerDoFunction::kCharge || apart > kMeleeReach)) {   // as at a monster (below)
                actor->player.dir = direction16(struck->player.x - actor->player.x, struck->player.y - actor->player.y);
                actor->move_x = struck->player.x; actor->move_y = struck->player.y;
                if (!start_swing(now_ms)) actor->attack_player = -1;
                return std::nullopt;
            }
            if (melee_reach_to(*struck, false)) {
                turn_toward(struck->player.x, struck->player.y);
                if (!start_swing(now_ms)) actor->attack_player = -1;
                return std::nullopt;
            }
            return std::pair{ struck->player.x, struck->player.y };
        }
        if (actor->attack_mon < 0 || actor->pmode >= 0) return std::nullopt;
        if (std::size_t(actor->attack_mon) >= monsters.size()) { actor->attack_mon = -1; return std::nullopt; }
        const auto& target = monsters[std::size_t(actor->attack_mon)];
        // Dead, or turned to the player's side while the button was held (Conversion): dropped, as
        // World::apply turns a fresh command on it away.
        // 0x4814a0
        if (!target.alive() || target.ally_not_interact(*game_data, mon_level ? mon_level->id : 0)) { actor->attack_mon = -1; return std::nullopt; }
        const auto* skill = game_data->skills.get(actor->attack_skill);
        if (skill && (missile_skill(*skill) || spot_skill(*skill))) {   // from here, at it
            static_cast<void>(cast_missile(actor->attack_skill, target.unit.x, target.unit.y, now_ms));   // refused, a held button asks again next tick
            return std::nullopt;
        }
        if (skill && moving_skill(*skill) && (skill->srvdofunc != ServerDoFunction::kCharge || std::hypot(target.unit.x - actor->player.x, target.unit.y - actor->player.y) > kMeleeReach)) {
            turn_toward(target.unit.x, target.unit.y);
            actor->move_x = target.unit.x; actor->move_y = target.unit.y;                  // Whirlwind to it, Charge and Leap Attack at it
            static_cast<void>(start_swing(now_ms));   // refused, it dropped the target itself
            return std::nullopt;
        }
        if (melee_reach_to(target, false)) {
            turn_toward(target.unit.x, target.unit.y);
            static_cast<void>(start_swing(now_ms));   // refused, it dropped the target itself
            return std::nullopt;
        }
        return std::pair{ target.unit.x, target.unit.y };
    }

// The monster is in the player's melee reach (FUN_00622c40: the unit distance and the line of mask
// 0x804), as the walk's end has it (`blow` false) or as the blow's to-hit test does (true).
auto Fight::melee_reach_to(const Monster& target, bool blow, bool allow_moving) const -> bool {
        // FUN_00622c40(player, monster, extra): within the weapon's range + extra + 1 by FUN_00641530
        // (always at 0 or less; a tentacle or its head within the range + 8) and no wall of mask 0x804
        // on the line (FUN_00622aa0). The client ends its walk, and the server starts the swing, with
        // `extra` 1 while the monster moves (FUN_00622dc0: FUN_00480c80 at 0x480d0f, FUN_00549ba0 at
        // 0x549cc8); the blow asks again with `extra` 1 for a player (FUN_0057ec10 at 0x57eca6).
        // Passing `allow_moving = false` enforces literal `extra = 0` (e.g. Sacrifice start FUN_005ce790 at 0x5ce7ec).
        const auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        const int from_x = sub(actor->player.x), from_y = sub(actor->player.y), to_x = sub(target.unit.x), to_y = sub(target.unit.y);
        const auto* type_info = mon_type_at(*game_data, target.type);
        const int size = type_info ? type_info->size : 0;
        const int base = type_info ? type_info->base : -1;
        const int watcher_row = mon_bin_row(*game_data, 0x102), tentacle_row = mon_bin_row(*game_data, 0x105), vulture_row = mon_bin_row(*game_data, 0x6e);
        const bool tentacle = base >= 0 && (base == watcher_row || base == tentacle_row);
        const bool vulture = base >= 0 && base == vulture_row;
        const int mode = (target.unit.walking || target.mode == "WL") ? 2 : target.mode == "RN" ? 0xf : target.mode == "S1" ? 8 : target.mode == "S2" ? 9 : 1;
        const int extra = blow || (allow_moving && d2d::rules::unit_moving(d2d::rules::UnitType::kMonster, mode, vulture ? 0x6e : -1)) ? 1 : 0;
        const auto wall = [this](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x804); };
        return d2d::rules::melee_reach(d2d::rules::unit_distance(from_x - to_x, from_y - to_y, 2, size), weapon_range(), tentacle, extra,
                                       [&] { return d2d::rules::sight_blocked(from_x, from_y, 2, to_x, to_y, size, wall); });
    }

// The same for a player (FUN_00622c40 on two players: size 2 each, `extra` 1 while it walks or runs or for the blow).
auto Fight::melee_reach_to(const Hero& target, bool blow, bool allow_moving) const -> bool {
        const auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        const int from_x = sub(actor->player.x), from_y = sub(actor->player.y), to_x = sub(target.player.x), to_y = sub(target.player.y);
        const int extra = blow || (allow_moving && target.player.walking) ? 1 : 0;
        const auto wall = [this](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x804); };
        return d2d::rules::melee_reach(d2d::rules::unit_distance(from_x - to_x, from_y - to_y, 2, 2), weapon_range(), false, extra,
                                       [&] { return d2d::rules::sight_blocked(from_x, from_y, 2, to_x, to_y, 2, wall); });
    }

auto Fight::crowd(Crowd& crowd_out) -> void {
        for (auto& monster : monsters)
            if (monster.targetable() && std::abs(monster.unit.x - actor->player.x) < 12 && std::abs(monster.unit.y - actor->player.y) < 12) {
                crowd_out.units.push_back(&monster.unit);
                crowd_out.held.emplace_back(&monster.landing_mark, &monster.leaping);   // its landing while it leaps (FUN_005d9d50), one taken this frame too
                crowd_out.held.emplace_back(&monster.landing_mark, &monster.nesting);
            }
        for (auto& pet : actor->pets)                                 // pets stand in the way too (Bone Wall)
            if (pet.monster.alive() && pet.where == level) crowd_out.units.push_back(&pet.monster.unit);
        for (auto* hero : heroes) crowd_out.held.emplace_back(&hero->landing_mark, &hero->landing_held);
    }

// The same about (x, y): the monsters within 12 of it and every hero's pets on the level (FUN_0064d870's
// grid holds every unit's stamp, wherever the acting player stands).
auto Fight::crowd_around(Crowd& crowd_out, float x, float y) -> void {
        for (auto& monster : monsters)
            if (monster.targetable() && std::abs(monster.unit.x - x) < 12 && std::abs(monster.unit.y - y) < 12) {
                crowd_out.units.push_back(&monster.unit);
                crowd_out.held.emplace_back(&monster.landing_mark, &monster.leaping);   // its landing while it leaps (FUN_005d9d50), one taken this frame too
                crowd_out.held.emplace_back(&monster.landing_mark, &monster.nesting);
            }
        for (auto* hero : heroes) {
            crowd_out.held.emplace_back(&hero->landing_mark, &hero->landing_held);
            for (auto& pet : hero->pets)
                if (pet.monster.alive() && pet.where == level) crowd_out.units.push_back(&pet.monster.unit);
        }
    }

auto Fight::player_foe(std::uint32_t now_ms) -> Foe {
        Foe foe{ actor->player.x, actor->player.y, int(actor->character.stats.get(d2d::d2s::kLevel)), !dead(), actor->player.walking, actor->player_combat };
        foe.running = actor->owner_mode == 3;                   // RN (World: walking with run on and stamina)
        foe.neutral = actor->pmode < 0 && actor->owner_mode == 1;   // mode 1: no swing, cast or get-hit, not moving
        foe.id = player_foe_id();
        foe.room_stamp = actor->player.room_stamp;
        foe.seed = &actor->seed;
        foe.life_pct = int(std::int64_t(actor->character.stats.get(d2d::d2s::kLife)) * 100 / std::max<std::int64_t>(actor->character.stats.get(d2d::d2s::kMaxLife), 1));
        foe.max_life = int(actor->character.stats.values[d2d::d2s::kMaxLife]); foe.max_mana = int(actor->character.stats.values[d2d::d2s::kMaxMana]);
        foe.mana = int(actor->character.stats.values[d2d::d2s::kMana]);
        // Diablo's score of the player (FUN_005e8530).
        const auto stat = [&](int id) { return int(actor->psum[std::size_t(id)]); };
        auto& pick = foe.pick;
        pick.damage_resist = stat(0x24); pick.magic_resist = stat(0x25); pick.fire_resist = stat(0x27); pick.light_resist = stat(0x29); pick.cold_resist = stat(0x2b);
        pick.max_damage = stat(0x16) + stat(0x31) + stat(0x33) + stat(0x35) + stat(0x37) + (stat(0x3a) >> 8);
        pick.state_b = now_ms < actor->chilled;
        const auto hand = [&](std::uint32_t id, int& out_id, int& out_level, int& out_rank) {
            const auto* skill = game_data->skills.get(int(id));
            out_id = skill ? skill->id : -1; out_level = skill && skill_level ? skill_level(skill->id) : skill ? 1 : 0; out_rank = skill ? skill->attack_rank : 0;
        };
        hand(actor->character.header.left_skill, pick.left_skill, pick.left_level, pick.left_rank);
        hand(actor->character.header.right_skill, pick.right_skill, pick.right_level, pick.right_rank);
        on_foe_states(foe, 0, now_ms);
        return foe;
    }

auto Fight::merc_foe(std::uint32_t now_ms) -> Foe {
        if (now_ms >= actor->curses[1].until) actor->curses[1] = {};   // merc_fighter reads one still on
        if (now_ms >= actor->merc_holy_freeze.until) actor->merc_holy_freeze = {};   // a boss's Holy Freeze too (event 12, FUN_00627460)
        std::erase_if(actor->merc_potion_states, [now_ms](const PotionState& state) { return now_ms >= state.until; });
        std::erase_if(actor->merc_self_states, [now_ms](const SelfState& state) { return now_ms >= state.until; });
        Foe foe{ actor->merc ? float(actor->merc->unit.x) : 0.f, actor->merc ? float(actor->merc->unit.y) : 0.f, actor->merc_st.level, actor->merc && actor->merc->mode != "DT",
                 actor->merc && actor->merc->unit.walking, merc_fighter() };
        foe.fighter.prime_evil_pct = 200;                // a hireling under a prime evil's blow (FUN_0057c060)
        foe.pet = true;                                  // the merc: its MonStats class's size
        foe.hireling = true;
        if (actor->merc) { foe.room_stamp = actor->merc->unit.room_stamp; foe.seed = &actor->merc->seed; }
        foe.id = merc_foe_id();
        foe.listed = actor->merc ? actor->merc_listed : 0;
        foe.neutral = actor->merc && actor->merc->mode == "NU";
        foe.life_pct = actor->merc ? int(std::int64_t(actor->merc->hit_points) * 100 / std::max(merc_max_life(), 1)) : 0;
        if (const int row = actor->merc_npc ? game_data->monsters.row(actor->merc_npc->id) : -1; row >= 0) {
            const auto& type_info = game_data->monsters.types[std::size_t(row)];
            foe.size = type_info.size; foe.threat = type_info.threat;
            foe.knock_under = type_info.large ? 0x20 : type_info.small ? 0x80 : 0x40;   // as a monster's (monster_foe_props); crush a hireling's 10
        }
        // The merc's curse's damageresist (Amplify Damage's -100 %) for
        // Diablo's score; merc_fighter has all its aurastats.
        int curse_dr = 0;
        for (const auto& [id, value] : curse_stats(actor->curses[1], calc_env()))
            if (id == d2d::d2s::kDamageResist) curse_dr += value;
        if (actor->merc) {                                          // its stats for Diablo's score: base + gear + curse, raw (no penalty or cap)
            const auto sum = merc_gear().sum;
            const auto stat = [&](int id) { return int(sum[std::size_t(id)]); };
            int aura_level = 0;
            for (std::size_t k = 0; k < actor->merc_ids.size(); ++k) if (actor->merc_ids[k] == actor->merc_aura) aura_level = actor->merc_levels[k];
            foe.pick = unit_pick(*game_data, { stat(0x24) + curse_dr, stat(0x25), actor->merc_st.resist + stat(0x27), actor->merc_st.resist + stat(0x29), actor->merc_st.resist + stat(0x2b) },
                                 actor->merc_aura, aura_level,
                                 stat(0x16) + stat(0x31) + stat(0x33) + stat(0x35) + stat(0x37) + (stat(0x3a) >> 8));   // 0x16 holds no base (merc_fighter)
        }
        on_foe_states(foe, 1, now_ms);
        return foe;
    }

// The states on the player (which 0) or the merc (1) the AIs read (their skills'
// +0x82; the player's shrine state, a curse to FUN_00625760), and the zealots'
// spare (FUN_0065c310(pcdata +0x10 + diff * 4, 0x15, 0): a pet's owner's, FUN_0058f090).
auto Fight::on_foe_states(Foe& foe, std::size_t which, std::uint32_t now_ms) const -> void {
        for (const auto* held : { &actor->curses[which], &actor->marks[which] })
            if (const auto* skill = now_ms < held->until ? game_data->skills.get(held->skill) : nullptr) foe.states.push_back(skill->auratarget);
        if (const auto& boost = actor->boost; which == 0 && now_ms < boost.until && boost.shrine > 0 && std::size_t(boost.shrine) < game_data->shrines.size())
            if (const auto state = d2d::rules::shrine_state(game_data->shrines[std::size_t(boost.shrine)].code); !state.empty()) foe.states.push_back(state);
        foe.a3q5_done = zealots_spare();
    }

auto Fight::zealots_spare() const -> bool {
        return d2d::rules::quest::bit(actor->character.header.quests[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))], 0x15, 0);
    }

// A LastCollide row passes the unit it struck last (FUN_005a8730); a
// Pierce row with a charge left flies on, as skill_missile_hits'.
auto Fight::plain_missile_hits(Missile& missile, std::size_t monster_index, std::uint32_t now_ms) -> bool {
        // The merc's plain shot (a missile row with no Skill, so the owner's weapon damage x SrcDamage / 128, FUN_0064b860)
        // as its swing's blow (merc_strike): its gear's elements, leech, Crushing Blow (halved), Open Wounds, item_slow,
        // which a record with SrcDamage carries into the owner's event 6 (record flag 0x20, 0x5ad893).
        // Its row's own physical (rogue1's MinDamage / MaxDamage 1, Fight::merc_shot) goes in the roll with the weapon's.
        // FUN_005adf10 runs hit function 4 (FUN_005b07a0) before the arrow's record: the merc's explodingarrow
        // makes explodingarrowexp2 with RogueMissile as its skill. That skill has no damage, but the sub-missile's
        // other hit effects still run when it lands.
        if (missile.by_merc && missile.info && missile.info->hit_func == 4) {
            const auto rogue_skill = game_data->skills.by_name.find("RogueMissile");
            if (rogue_skill != game_data->skills.by_name.end()) {
                Missile hit = missile;
                hit.skill = rogue_skill->second;
                burst(hit, now_ms, int(monster_index));
            }
        }
        d2d::rules::Swing flight{ .srcdam = missile.info ? missile.info->src_damage : 128 };
        flight.missile = true;
        if (missile.by_merc && missile.info) {
            flight.row_lo = missile_phys(*game_data, *missile.info, merc_calc_env(), -1, missile.level, false);
            flight.row_hi = missile_phys(*game_data, *missile.info, merc_calc_env(), -1, missile.level, true);
        }
        auto struck = missile.by_merc ? merc_target(monster_index) : target_of(monster_index);
        struck.life_steal_divisor = struck.mana_steal_divisor = 1;   // a hireling's leech: no divisor (merc_target; the plain path's other owners too)
        // The to-hit and the crits on its owner's seed, the physical on its own, the block on the struck unit's.
        flight.crit = missile.crit;
        auto& own_seed = missile_seed(missile, spawning.game);
        auto& struck_seed = monsters[monster_index].seed;
        d2d::rules::Fighter shooter;
        if (missile.by_merc && actor->merc) {
            shooter = merc_fighter();
            cast_in_hooks(shooter, std::size_t(monster_index), true, now_ms);
        }
        auto blow = missile.by_merc && actor->merc ? d2d::rules::player_blow(shooter, struck, actor->merc_st.level, owner_seed(missile), flight, &own_seed, &struck_seed)
                                                   : d2d::rules::player_blow(d2d::rules::simple_fighter(missile.min, missile.max, missile.attack_rating), struck, missile.by_merc ? actor->merc_st.level : missile.level,
                                                                             owner_seed(missile), {}, &own_seed, &struck_seed);
        if (missile.info) blow.hit_class = missile.info->hit_class;   // an arrow's, not hand to hand's (as a skill's missile, Missiles.txt HitClass)
        land(monster_index, blow, false, now_ms, merc_foe_id());
        monster_return_fire(monster_index, missile, true, now_ms);
        missile.last_hit = int(monster_index);
        missile.struck->push_back(int(monster_index));
        // FUN_005adf10 -> FUN_005ada80: a charge left flies on, one fewer, while the merc has skill_pierce or item_pierce.
        if (missile.info && missile.info->pierce && missile.pierce > 0 && pierce_armed(true)) {
            --missile.pierce;
            return false;
        }
        return true;
    }

auto Fight::near_players(float x, float y) const -> bool {
        return std::ranges::any_of(heroes, [&](const Hero* hero) { return std::abs(x - hero->player.x) < 30 && std::abs(y - hero->player.y) < 30; });
    }

auto Fight::restamp() -> void {
        if (!level) return;
        const auto seen = [&](UnitState& unit) {
            const int room = room_of(*level, unit.x, unit.y);
            if (room == unit.room_seen && unit.room_level == level) return;   // the same room of the same level
            unit.room_seen = room;
            unit.room_level = level;
            unit.room_stamp = ++room_stamps;
            if (unit.made_stamp == 0) unit.made_stamp = unit.room_stamp;
        };
        for (Hero* hero : heroes) {
            seen(hero->player);
            if (hero->merc) seen(hero->merc->unit);
            for (auto& pet : hero->pets) if (pet.where == level) seen(pet.monster.unit);
        }
        for (auto& monster : monsters) seen(monster.unit);
    }

// A frame of the level's units and missiles; in a town with no monsters about, only what still runs there (FUN_004c72f0).
auto Fight::world(bool in_moor, std::uint32_t now_ms, float elapsed, const Crowd& crowd) -> void {
        if (mon_level) {
            const auto [fought, first] = fought_at.try_emplace(mon_level, now_ms);
            if (!first && now_ms - fought->second > 2 * 40) stand_down(now_ms);
            fought->second = now_ms;
        }
        Hero& acting = *actor;
        frame_crowd = &crowd;
        struct Release { const Crowd*& held; ~Release() { held = nullptr; } } release{ frame_crowd };
        // The rooms' dying rings (ring_deaths, dying_near): every unit that can start dying, where it stands:
        // the other levels' kept monsters too (one can die as its level's turn ends, before its ring is put).
        spawning.each_unit = [this](const std::function<void(const Level&, const Monster&)>& visit) {
            if (mon_level)
                for (const auto& monster : monsters) visit(*mon_level, monster);
            for (const auto& [kept_level, kept_monsters] : kept)
                if (kept_level && kept_level != mon_level)
                    for (const auto& monster : kept_monsters) visit(*kept_level, monster);
            if (!level) return;
            for (const Hero* hero : heroes) {
                for (const auto& pet : hero->pets) visit(pet.where ? *pet.where : *level, pet.monster);
                if (hero->merc) visit(*level, *hero->merc);
            }
        };
        ring_deaths(spawning);                             // last frame's, before a raised unit can die again
        if (now_ms >= acting.curses[0].until) acting.curses[0] = {};   // its state's end, in town too (blood_mana asks for it gone)
        // The mercs' curses, potion states and self states end in town too, each hero's (merc_turn runs for all of them
        // below): merc_fighter (a sheet, a walk) reads one still held, and merc_foe, which drops them out of
        // town, doesn't run there.
        const auto merc_states_end = [now_ms](Hero& hero) {
            if (now_ms >= hero.curses[1].until) hero.curses[1] = {};
            if (now_ms >= hero.merc_holy_freeze.until) hero.merc_holy_freeze = {};
            std::erase_if(hero.merc_potion_states, [now_ms](const PotionState& state) { return now_ms >= state.until; });
            std::erase_if(hero.merc_self_states, [now_ms](const SelfState& state) { return now_ms >= state.until; });
        };
        merc_states_end(acting);
        for (Hero* hero : heroes) merc_states_end(*hero);
        // Monsters think while a player is near (D2 runs the rooms around
        // each player); what they hit comes off that player's life, and a hit
        // of a twelfth of max life or more makes them flinch (GH).
        // Armageddon / Hurricane's next run in town takes its state off when InTown is unset
        // (FUN_005c8520 / FUN_005c8380 on FUN_0061ab00); buff_tick runs only out of town.
        // With InTown set on Hurricane, keep the state and reschedule (or cancel on aurarange <= 0)
        // without rolling or striking.
        if (in_town(level)) {
            std::erase_if(actor->self_states, [&](const SelfState& state) {
                const auto* skill = game_data->skills.get(state.skill);
                if (!skill || skill->srvdofunc != ServerDoFunction::kStormAroundCaster) return false;
                auto& next = skill->aurastate == "armageddon" ? actor->armageddon_next : actor->hurricane_next;
                if (now_ms < next) return false;
                if (!skill->in_town) {
                    next = ~0u;
                    return true;
                }
                if (skill->aurastate == "hurricane") {
                    const int radius = calc(*skill, skill->aurarange, state.level);
                    next = radius <= 0 ? ~0u : now_ms + std::uint32_t(std::max(skill->par[3], 1)) * 40;
                }
                return false;
            });
        }
        if (in_moor) {
            // Each player's side: the player and the merc, then everyone's
            // pets; the monsters (Confuse, Attract) after them.
            restamp();
            pack_deaths();                                 // last frame's and the players' kills: before anyone thinks
            // pets .. pets_end: this side's pet foes, the next side's after them (rebind_pet_foes stops at pets_end).
            struct Side { Hero* hero; std::size_t at = 0, pets = 0, pets_end = 0; };
            std::vector<Side> sides;
            std::vector<Foe> foes;
            for (Hero* hero : heroes) {
                act_as(*hero);
                sides.push_back({ hero, foes.size() });
                foes.push_back(player_foe(now_ms));
                foes.push_back(merc_foe(now_ms));
            }
            for (auto& side : sides) {
                act_as(*side.hero);
                side.pets = foes.size();
                for (auto& pet : actor->pets) foes.push_back(pet_foe(pet));
                side.pets_end = foes.size();
                for (std::size_t k = side.pets; k < foes.size(); ++k) foes[k].a3q5_done = zealots_spare();
            }
            // A boss's enemy aura takes the pets too: FUN_00554200 puts a summon on its owner's side (FUN_0058f0d0).
            monster_auras(foes, now_ms);
            // With Confuse or Attract about, every monster is a foe too, after
            // the players' lists (lists 8 / 9, FUN_005dd0b0 mode 5's units),
            // hit as a player is (combat.md). Its death drops; the player
            // gets the experience when the killer or the dead one carries
            // its curse (FUN_0057e7b0: the stat list's owner, flag 0x800).
            // The monsters' missiles fly with these foes too (missiles_update).
            // A monster's poison reaches a monster foe through take_blows, and
            // monster_blow uses that foe's block chance as it does a player's.
            // A monster has no mana (FUN_00573cb0 sets no stat 8), so a Mana Burn
            // on one takes nothing, as here.
            // A poison or bleeding kill is its state's owner's (Monster::poison_owner, monster_dots).
            // 0x63a690: whether it is under one.
            const std::size_t allies = foes.size();
            // `for_missiles`: a monster's CollideFriend missile in flight (FUN_005a8730) strikes its owner's
            // friends, so the monsters are foes then too, aligned or not.
            const auto monster_foes = [&](bool for_missiles) {
                const bool collide_friend = for_missiles && std::ranges::any_of(missiles, [](const Missile& missile) {
                    return missile.owner >= 0 && !missile.friendly && missile.info && missile.info->collide_friend;
                });
                // A shot of a monster on the players' side (a revived pet's: alignment 2) strikes the monsters hostile to it.
                const bool sided_shot = for_missiles && std::ranges::any_of(missiles, [](const Missile& missile) { return missile.owner >= 0 && !missile.friendly && missile.owner_align != 0; });
                if (collide_friend || sided_shot || std::ranges::any_of(monsters, [](const Monster& monster) { return monster.align || monster.set_kind; }))
                    for (auto& monster : monsters) foes.push_back(monster_foe(monster, now_ms));
            };
            monster_foes(false);
            std::vector<Monster> born;
            auto* rooms_in_play = &spawning.levels[level];
            act_as(*heroes.front());
            for (std::size_t i = 0; i < monsters.size(); ++i) {
                auto& monster = monsters[i];
                if (monster.away || !near_players(monster.unit.x, monster.unit.y)) continue;
                const std::size_t made_from = missiles.size();
                const int from_x = monster.unit.x.subtile(), from_y = monster.unit.y.subtile();
                const auto deaths_before = deaths_started_count();
                const bool thorns_kill = monster_update(*game_data, *level, monster, foes, rng, now_ms, elapsed, crowd, missiles, monsters, &born, &area_seen, &open_door,
                                                        rooms_in_play, game_players(), &spawning);
                if (deaths_started_count() != deaths_before) pack_deaths();   // one its think killed: before the next one's
                spider_lays(*game_data, monster, from_x, from_y, now_ms, missiles);
                monster_shows(monster, now_ms);
                // What its think made takes its unit seed off the game seed now, in the order made, as game.exe
                // seeds a missile as it's made (a visual-only one none).
                seed_missiles(made_from);
                if (thorns_kill) killed(i, now_ms, true, KillRecord::none);   // on a player's thorns: a reflected record raises no event 9
            }
            const auto monster_blows = [&] {
                for (std::size_t i = allies; i < foes.size(); ++i) land_on_monster(i - allies, foes[i], now_ms);
            };
            monster_blows();
            for (const auto& side : sides)
                if (foes[side.at].blessed) side.hero->wisp_blessing = { foes[side.at].blessed, now_ms + 0x1a5e00u * 40 };   // FUN_006251f0: 0x1a5e00 frames
            // Impregnate's state off at a death (FUN_005d21b0): the skill's summon
            // (painworm1, else 0x227) in its summode at the dead one
            // (FUN_005b2490: the level's own of its family, level_monster, by
            // FUN_005b23c0 -> FUN_005b2a00 radius 1 in the dead one's room,
            // spawn_spot; none: no worm).
            for (auto& monster : monsters)
                if (!monster.alive() && std::exchange(monster.impregnated, false)) {
                    const int skill_id = std::exchange(monster.impregnate_skill, -1);
                    for (const char* const look : { "monstercorpseexplode", "pain worm appear" }) death_look(look, monster, now_ms);   // FUN_004adce0 as the state goes
                    cues.cue_on(unit_key(kSoundOnMonster, monster.id), "necromancer_corpseexp_1", now_ms, monster.unit.x, monster.unit.y);
                    const int fallback_id = game_data->skills.by_name.contains("Impregnate") ? game_data->skills.by_name.at("Impregnate") : -1;
                    const auto* impregnate = game_data->skills.get(skill_id >= 0 ? skill_id : fallback_id);
                    int base_worm = -1;
                    if (impregnate && !impregnate->summon.empty()) {
                        base_worm = game_data->monsters.row(impregnate->summon);
                    }
                    if (base_worm < 0) {
                        constexpr std::size_t kPainwormBin = 0x227;
                        if (kPainwormBin < game_data->mon_bin.size()) base_worm = int(game_data->mon_bin[kPainwormBin]);
                        else if (game_data->mon_bin.empty() && kPainwormBin < game_data->monsters.types.size()) base_worm = int(kPainwormBin);
                    }
                    if (base_worm < 0) continue;
                    const int worm_type = level_monster(*game_data, *level, base_worm);
                    if (worm_type < 0 || std::size_t(worm_type) >= game_data->monsters.types.size()
                        || std::size_t(worm_type) >= game_data->mon_npc.size()) continue;
                    int at_x = 0, at_y = 0;
                    if (!spawn_spot(*game_data, *level, crowd, &spawning.levels[level], worm_type, int(std::floor(monster.unit.x * 5)), int(std::floor(monster.unit.y * 5)), 1,
                                    room_of(*level, monster.unit.x, monster.unit.y), at_x, at_y)) continue;
                    auto young = make_monster(*game_data, worm_type, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, rng, monster.difficulty, true, game_players(), level->id,
                                              d2d::rules::Rng{ spawning.game.next() }, spawning.region(level->id));
                    young.aware = true;
                    constexpr std::array<std::string_view, 16> kMonModes{ "DT", "NU", "WL", "GH", "A1", "A2", "BL", "SC", "S1", "S2", "S3", "S4", "DD", "KB", "SQ", "RN" };
                    const std::string_view spawn_mode = impregnate && std::ranges::contains(kMonModes, std::string_view(impregnate->summode))
                        ? std::string_view(impregnate->summode) : std::string_view("NU");
                    set_mode(*game_data, young, spawn_mode, now_ms);
                    d2d::log::info("a painworm comes out of {}", monster.npc.name);
                    born.push_back(std::move(young));
                }
            foes.resize(allies);
            std::vector<int> born_ids;
            for (auto& young : born) {
                if (young.owner_born >= 0 && std::size_t(young.owner_born) < born_ids.size()) young.party_owner = born_ids[std::size_t(young.owner_born)];
                add_monster(std::move(young));
                born_ids.push_back(spawning.next_monster_id - 1);
            }
            boss_events(foes, now_ms);
            monster_dots(now_ms, elapsed);
            for (auto& monster : monsters) { monster.in_aura = false; monster.res_cut = {}; }
            // Each pet foe's blows and Crushing Blows the pet loop applied (a monster missile's come after: missiles_update).
            std::vector<std::size_t> pet_blows_taken(allies, 0), pet_crushes_taken(allies, 0);
            for (const auto& side : sides) {
                act_as(*side.hero);
                if (now_ms >= actor->curses[0].until) actor->curses[0] = {};   // its state's end (blood_mana asks for it gone)
                monster_states(now_ms);
                buff_events(foes[side.at], now_ms);
                if (actor->merc) merc_buff_events(foes[side.at + 1], now_ms);
                buff_tick(now_ms);
                aura_pulse(now_ms);
                for (auto& monster : monsters) monster.in_aura = monster.in_aura || (monster.alive() && in_aura(monster));   // its auratargetstate shows (states.md)
                // Its resists as the client reads them (FUN_004526c0: GetUnitStat, the states' stats in): the curse
                // and this side's auras; two sides' Convictions are one state, so the deepest cut stands.
                for (std::size_t i = 0; i < monsters.size(); ++i)
                    if (auto& monster = monsters[i]; monster.alive() && (monster.in_aura || monster.curse.skill >= 0 || !monster.states.empty() || monster.self_state.skill >= 0)) {
                        const auto base = monster.target(*game_data).res, now = target_of(i, monster.align != 2).res;   // none on its side
                        for (std::size_t k = 0; k < 6; ++k) monster.res_cut[k] = std::min(monster.res_cut[k], now[k] - base[k]);
                    }
                // Each pet foe's own pet, found by id: an item's summon since the foes were made (item_cast, from a
                // kill in monster_dots or Blade Shield's hit in buff_tick) adds to or drops from the pets (CodeRabbit on #1068).
                for (std::size_t slot = side.pets; slot < side.pets_end; ++slot) {
                    auto& foe = foes[slot];
                    const auto owned = std::ranges::find(actor->pets, foe.id, [](const Pet& candidate) { return candidate.monster.id; });
                    if (owned == actor->pets.end()) continue;
                    auto& pet = *owned;
                    for (const auto& blow : foe.blows) {   // a record a blow, as the monsters'
                        unit_drain_heal(blow, pet.monster.alive() ? pet.monster.life_fine() : 0);
                        pet_hurt(pet, blow.damage, now_ms, blow.hit_class, blow.marked, blow.frac);
                    }
                    for (const int divisor : foe.crushed) pet_crushed(pet, divisor, foe.pick.damage_resist, now_ms);   // after the hits (FUN_005bffc0)
                    pet_poisoned(pet, foe, now_ms);
                    if (foe.knocked_from && pet.monster.alive()) knock_back(pet.monster, foe.knocked_from->first, foe.knocked_from->second, now_ms);
                    clay_slows(pet, foe, now_ms);
                    if (const auto curse = monster_curse(foe.cursed, now_ms); curse.skill >= 0 && pet.monster.alive()) { pet.curse = curse; pet_buffs(pet); }
                    put_goo(pet.monster, foe.goo_frames, now_ms);
                    if (foe.flashed >= 0) d2d::rules::add_one_shot(pet.monster.one_shots, foe.flashed, now_ms);
                    pet_blows_taken[slot] = foe.blows.size();
                    pet_crushes_taken[slot] = foe.crushed.size();
                    foe.poison = foe.poison_ticks = 0;   // taken: what's left after the missiles is theirs
                    foe.knocked_from.reset();
                }
                pets_turn(now_ms, elapsed, crowd, false);     // their regeneration after the missiles' blows, below
                // pets_turn may drop pets (and shift the rest): each pet foe's seed back on its own pet, found by
                // id; one gone is no longer there to strike (CodeRabbit on #815).
                rebind_pet_foes(std::span(foes).subspan(side.pets, side.pets_end - side.pets), actor->pets);
                player_shots(now_ms);
                hurricane_debris(now_ms);                    // the client player tick's state funcs (FUN_004c72f0)
                sanctuary_gleams(now_ms);
            }
            missile_tick(now_ms);
            // The merc's arrows strike the first live monster they reach.
            const auto reach = [&](float x, float y) { return missile_rooms(*game_data, *level, x, y, &spawning); };
            const auto flying = flight_sounds(now_ms);
            monster_foes(true);                                  // a monster's missile strikes the monsters hostile to its owner (FUN_005a8730)
            // Hit 55 (FUN_005acb60) reads the mana as it stands when the missile lands: Prayer's payments
            // (aura_pulse) come after player_foe's copy.
            for (const auto& side : sides) foes[side.at].mana = int(side.hero->character.stats.values[d2d::d2s::kMana]);
            // An item's summon in the pass (item_cast, on a hit or a kill) adds to or drops from its side's pets: each
            // pet foe's seed back on its pet, found by id, before the next missile can strike one (CodeRabbit on #1068).
            const auto rebind_summoned = [&] {
                if (!item_summoned) return;
                item_summoned = false;
                for (const auto& side : sides) rebind_pet_foes(std::span(foes).subspan(side.pets, side.pets_end - side.pets), side.hero->pets);
            };
            struct AfterStrike {
                const decltype(rebind_summoned)& rebind;
                ~AfterStrike() { rebind(); }
            };
            missiles_update(*level, missiles, foes, spawning.game, now_ms, reach, [&](Missile& missile) {
                const AfterStrike after{ rebind_summoned };
                if (Hero* caster = hero_of(missile.caster)) act_as(*caster);
                merc_blow = casting_merc = missile.by_merc;
                const bool moving = missile.velocity_x != 0 || missile.velocity_y != 0;
                if (missile.skill >= 0 && bolt_heals_ally(missile, now_ms)) return true;   // Holy Bolt on a party member: spent
                for (std::size_t i = 0; i < monsters.size(); ++i) {
                    auto& monster = monsters[i];
                    if (!monster.targetable()) continue;
                    // FUN_005a8730: the player's side's missile passes a monster on its side (rogue2, a converted
                    // one) by, unless CollideFriend (FUN_00554200: the owner, a player, against its alignment).
                    if (d2d::rules::friends(2, monster.align) && !(missile.info && missile.info->collide_friend)) continue;
                    const auto* type_info = mon_type_at(*game_data, monster.type);
                    const int size = type_info ? type_info->size : 0;
                    if (moving ? !missile_struck(*level, missile, monster.unit.x, monster.unit.y, size) : !standing_struck(missile, monster.unit.x, monster.unit.y, size)) continue;
                    if (missile.row_cloud) {                       // a shrine's gas cloud: its poison on each monster it reaches, once
                        if (std::ranges::contains(*missile.struck, int(i))) continue;
                        missile.struck->push_back(int(i));
                        land(i, d2d::rules::missile_blow(*missile.row, target_of(i), {}, missile_seed(missile, spawning.game)), true, now_ms, -1);
                        continue;
                    }
                    if (missile.row) {                             // a shrine's potion: its hit function (shrine_potion_burst)
                        shrine_potion_burst(missile, now_ms);
                        return true;
                    }
                    if (missile.skill >= 0) {
                        if (std::ranges::contains(*missile.struck, int(i))) continue;
                        if (skill_missile_hits(missile, i, now_ms)) return true;
                        // FUN_005ae1f0: one unit a frame, its hit ends the missile's frame.
                        if (missile.info && (missile.info->next_hit || missile.info->last_unit_rule()) && missile.last_hit_ms == now_ms) return false;
                        continue;
                    }
                    // A Pierce arrow keeps its struck list, as a skill's Pierce row does (missiles.md); LastCollide passes the last one by.
                    if (std::ranges::contains(*missile.struck, int(i)) || (missile.info && missile.info->last_collide && missile.last_hit == int(i))) continue;
                    return plain_missile_hits(missile, i, now_ms);
                }
                if (missile.friendly && missile.owner < 0)   // a player's, their merc's or a shrine's at a hostile player (player_missile_hits)
                    for (Hero* struck : heroes) {
                        if (!may_strike(*struck)) continue;
                        if (moving ? !missile_struck(*level, missile, struck->player.x, struck->player.y, 2) : !standing_struck(missile, struck->player.x, struck->player.y, 2)) continue;
                        if (player_missile_hits(missile, *struck, now_ms)) return true;
                    }
                // A CollideFriend row with no hit function (cairnstonessky): FUN_005a8730 passes its own side too,
                // the caster included, so CollideKill spends it on them; FUN_0057c6c0 (0x57c6d5) takes nothing off
                // one not hostile. FUN_005ad730's avoid rolls on the unit are not modelled.
                if (missile.friendly && missile.owner < 0 && missile.info && missile.info->collide_friend && missile.info->collide_kill && missile.info->hit_func == 0) {
                    const auto met = [&](const UnitState& unit, int size) {
                        return moving ? missile_struck(*level, missile, unit.x, unit.y, size) : standing_struck(missile, unit.x, unit.y, size);
                    };
                    const auto met_monster = [&](const Monster& unit) {
                        const auto* type_info = mon_type_at(*game_data, unit.type);
                        return unit.targetable() && met(unit.unit, type_info ? type_info->size : 0);
                    };
                    for (const Hero* mate : heroes) {
                        if (may_strike(*mate)) continue;
                        if (mate->pmode != kModeDT && mate->pmode != kModeDD && met(mate->player, 2)) return true;
                        if (mate->merc && met_monster(*mate->merc)) return true;
                        if (std::ranges::any_of(mate->pets, [&](const Pet& pet) { return pet.where == level && !pet.untargetable && met_monster(pet.monster); })) return true;
                    }
                }
                return false;
            }, [&](int owner) {
                const int index = monster_index(owner);
                if (index >= 0) return monsters[std::size_t(index)].alive();
                const auto* pet = pet_monster(owner);            // a revived pet's shot (FUN_005ae780's owner test)
                return pet && pet->alive();
            },
            [&](Missile& missile) {                       // its flight over: the hit with no unit, as where its Range runs out
                const AfterStrike after{ rebind_summoned };
                if (missile.row && !missile.row_cloud) { shrine_potion_burst(missile, now_ms); return; }   // AlwaysExplode
                if (missile.skill < 0 || !missile.info || !std::ranges::contains(kNoUnitHit, missile.info->hit_func)) return;
                if (Hero* caster = hero_of(missile.caster)) act_as(*caster);
                merc_blow = casting_merc = missile.by_merc;
                burst(missile, now_ms);
            }, [&](int owner) -> d2d::rules::Rng* {                     // a monster shooter not among the foes: its own seed
                const int index = monster_index(owner);
                if (index >= 0) return &monsters[std::size_t(index)].seed;
                if (owner >= kNpcOwner && std::size_t(owner - kNpcOwner) < level->npcs.size()) return &level->npcs[std::size_t(owner - kNpcOwner)].seed;
                auto* pet = pet_monster(owner);
                return pet ? &pet->seed : nullptr;
            }, [&](int owner, int rolled) { leech_shooter(owner, rolled); },
            [&](const Foe& foe, const Missile& missile, d2d::rules::Rng& seed) { vortex_heals(foe, missile, seed, now_ms); },
            [&](int owner) { if (const int index = monster_index(owner); index >= 0) monsters[std::size_t(index)].undrawn = true; }, &quakes, screen ? &*screen : nullptr, &game_data->skills);
            if (actor) {                                         // an Inferno that finds no mana makes no record: out before the hooks read them
                Hero& was_acting = *actor;
                for (const auto& side : sides) {
                    act_as(*side.hero);
                    drop_dry_infernos(foes[side.at], now_ms);
                }
                act_as(was_acting);
            }
            war_cry_reach(*game_data, *level, missiles, monsters, now_ms);   // a monster's nova on its allies (hit 18): the subtiles it just crossed
            merc_blow = casting_merc = false;
            for (auto& foe : foes)                               // the shooters' hit hooks: MonProp's events (knock, crush), Cursed
                for (const int owner : foe.shot_by)
                    if (const int shooter = monster_index(owner); shooter >= 0) {
                        monprop_hit(monsters[std::size_t(shooter)], foe, true);
                        cursed_hit(*game_data, *level, monsters[std::size_t(shooter)], foes, foe, monsters);
                    }
            monster_blows();                                     // the monsters' missiles' blows on monsters
            foes.resize(allies);
            for (const auto& side : sides) {
                act_as(*side.hero);
                return_fire(foes[side.at], now_ms);              // the missiles that reached the player just now
                if (actor->merc) return_fire(foes[side.at + 1], now_ms);   // ... and its merc
            }
            landing_sounds(flying, now_ms);
            for (auto& monster : monsters) {
                if (near_players(monster.unit.x, monster.unit.y)) monster_sounds(monster, now_ms);
                else { monster.seq_sounds = 0; monster.skill_sound = -1; }   // a far Jab's event-3 rows and skill start go unheard, not saved for later
            }
            join_pending(now_ms);
            for (const auto& side : sides) {
                act_as(*side.hero);
                hurt_side(std::span(foes).subspan(side.at, 2), now_ms);
                // A monster's missile that struck a pet (missiles_update: Foe::take, monprop_hit) after the pet loop read
                // its foe: those blows, Crushing Blows, poison and knockback now, in the pet loop's order, the pet found
                // by its id (pets_turn may have dropped or added some).
                for (std::size_t slot = side.pets; slot < side.pets_end; ++slot) {
                    const auto& foe = foes[slot];
                    const auto pet = std::ranges::find_if(actor->pets, [&](const Pet& owned) { return owned.monster.id == foe.id; });
                    if (pet == actor->pets.end()) continue;
                    for (std::size_t index = pet_blows_taken[slot]; index < foe.blows.size(); ++index) {
                        const auto& blow = foe.blows[index];
                        unit_drain_heal(blow, pet->monster.alive() ? pet->monster.life_fine() : 0);
                        pet_hurt(*pet, blow.damage, now_ms, blow.hit_class, blow.marked, blow.frac);
                    }
                    for (std::size_t index = pet_crushes_taken[slot]; index < foe.crushed.size(); ++index)
                        pet_crushed(*pet, foe.crushed[index], foe.pick.damage_resist, now_ms);
                    pet_poisoned(*pet, foe, now_ms);
                    if (foe.knocked_from && pet->monster.alive()) knock_back(pet->monster, foe.knocked_from->first, foe.knocked_from->second, now_ms);
                }
                pets_regen(now_ms);                              // after every hit this frame (pets.cpp, FUN_005414d0's order)
            }
        }
        else town_sights(now_ms);
        // An item's reanimate rises once this frame's foes, which list each side's pets, are done with.
        if (in_moor) reanimate_rise(now_ms, crowd);
        for (Hero* hero : heroes) {
            act_as(*hero);
            // In town each pet runs its own think as out of it: the AI driver
            // (FUN_005b1740) and its steps before the think (FUN_005b10e0,
            // FUN_005b1650, FUN_005b13e0) test no town; the thinks test the
            // pet's room themselves (pets.hpp). The last level's monsters stay
            // out of their sight: Fight::enter keeps them through a town.
            if (!in_moor) {
                auto elsewhere = std::exchange(monsters, {});
                try { pets_turn(now_ms, elapsed, crowd); } catch (...) { monsters = std::move(elsewhere); throw; }
                monsters = std::move(elsewhere);
            }
            if (actor->merc && actor->merc_npc) merc_turn(now_ms, elapsed, crowd, !in_moor);
        }
        act_as(acting);
    }

// A monster as a foe of the monsters' side's blows and shots (a converted or confused one's, a revived pet's): its
// swing, armor, block and resistances, its unit pick (Diablo's), its cold (state 0xb).
auto Fight::monster_foe(Monster& monster, std::uint32_t now_ms) -> Foe {
        // Its curse, cries and the auras over it count whoever strikes it: stats on the unit, which FUN_0057be00 reads
        // as the defender's total (FUN_00625480, 0x57be11); a curse's value as FUN_005c3540 stored it (target_of). The
        // player's own enemy auras don't reach one on the player's side (alignment 2).
        const std::less<const Monster*> before;
        const bool held = !monsters.empty() && !before(&monster, monsters.data()) && before(&monster, monsters.data() + monsters.size());
        const auto target = held ? target_of(std::size_t(&monster - monsters.data()), monster.align != 2, now_ms) : monster.target(*game_data);
        auto fighter = d2d::rules::simple_fighter(monster.stats.a1_min, monster.stats.a1_max, monster.stats.to_hit, target.armor_class);
        fighter.block = target.block;
        fighter.dr_pct = target.res[0];       // its physical resistance (FUN_0057bf80's percent, as player_blow's res[0])
        // Its elements' resistances as they are: FUN_0057be00 floors a monster's at -100 with no upper cap (a player's is
        // capped at 75 + its max, 95 at most), 100 or more immune (combat.md "Resists", tools/emu/sk_resist.py).
        for (std::size_t k = 0; k < 4; ++k) { fighter.res_total[k] = target.res[2 + k]; fighter.res[k] = std::max(fighter.res_total[k], -100); }
        fighter.res_magic = std::max(target.res[1], -100);               // magic: the same, no cap
        const auto* type_info = mon_type_at(*game_data, monster.type);
        Foe foe{ monster.unit.x, monster.unit.y, monster.stats.level, monster.targetable() && monster.mode != "DT", monster.unit.walking, std::move(fighter) };
        foe.size = type_info ? type_info->size : 0; foe.threat = type_info ? type_info->threat : 0; foe.monster = &monster; foe.id = monster.id; foe.room_stamp = monster.unit.room_stamp;
        foe.seed = &monster.seed;
        monster_foe_props(*game_data, monster, foe);
        foe.pick = unit_pick(*game_data, { target.res[0], target.res[1], target.res[2], target.res[3], target.res[4] }, monster.aura, monster.aura_lvl,
                             d2d::rules::swing_max_damage(monster.swing_stats(), monster.swing_mode));
        foe.pick.state_b = now_ms < monster.chill_until;   // state 0xb, cold
        return foe;
    }

// Hit 31 (firehead, FUN_005abd70) writes stat 6 on the owner FUN_00552fd0 finds (FUN_00552f60's hash walk by id): a wild
// Vampire or a revived one. Neither tests the unit's mode, so a dead owner whose unit stays takes the life too: its
// corpse's stat 6 goes up and it stays a corpse (Monster::alive() reads the mode as well as the life).
// ponytail: d2d finds a dead owner for as long as its Monster entry stands. game.exe's goes when its room is freed,
// or sooner when Raise Skeleton or RegurgitatorEat consumes it (missiles.md "When a dead unit leaves the hash").
// A life written here to such a corpse is read by nothing.
auto Fight::leech_shooter(int owner, int rolled) -> void {
        const int index = monster_index(owner);
        Monster* shooter = index >= 0 ? &monsters[std::size_t(index)] : pet_monster(owner);
        if (!shooter || shooter->gone) return;
        shooter->set_life_fine(d2d::rules::leech_life(shooter->life_fine(), shooter->max_life_fine(), rolled));
    }

// Hit 43 (FUN_005ac350, the overseers' healing vortex) writes stat 6 on the unit it struck (0x5ac463), whoever it is:
// the row's CollideFriend lets it strike a player as well as a minion. The ProgOverlay (+0x36, healing) is a
// one-shot on it (FUN_00621e40, 0x5ac44d) when its life wasn't at its max. Written as the missile strikes, as
// game.exe does; the frame's blows on a player land after (hurt_side). The foes are taken as the frame began: a unit
// an earlier missile killed this frame takes the draw (0x5ac413 comes first) but no life, so its corpse stays one.
auto Fight::vortex_heals(const Foe& foe, const Missile& missile, d2d::rules::Rng& seed, std::uint32_t now_ms) -> void {
        if (!missile.heal || !missile.info) return;
        const auto [low, high] = *missile.heal;
        const int overlay = game_data->overlay_row(missile.info->prog_overlay);
        const auto draw_only = [&] { static_cast<void>(seed(high - low)); };
        Monster* unit = nullptr;
        int max_life = 0;
        for (Hero* hero : heroes) {
            if (foe.id == -2 - 2 * hero->id) {                  // player_foe_id
                auto& life = hero->character.stats.values[d2d::d2s::kLife];
                if (life <= 0) { draw_only(); return; }
                const auto healed = d2d::rules::vortex_heal(int(life), int(hero->character.stats.values[d2d::d2s::kMaxLife]), low, high, seed);
                life = healed.life;
                if (healed.overlay && overlay > 0) d2d::rules::add_one_shot(hero->one_shots, overlay, now_ms);
                return;
            }
            if (foe.id == -3 - 2 * hero->id && hero->merc) {     // merc_foe_id: its max life is the merc's own (merc_max_life)
                unit = &*hero->merc;
                Hero* const was = actor;
                act_as(*hero);
                max_life = merc_max_life() << 8;
                if (was) act_as(*was);
            }
        }
        if (!unit) {
            const int index = monster_index(foe.id);
            unit = index >= 0 ? &monsters[std::size_t(index)] : pet_monster(foe.id);
            if (unit) max_life = unit->max_life_fine();
        }
        if (!unit || !unit->alive()) { draw_only(); return; }
        const auto healed = d2d::rules::vortex_heal(unit->life_fine(), max_life, low, high, seed);
        unit->set_life_fine(healed.life);
        if (healed.overlay && overlay > 0) d2d::rules::add_one_shot(unit->one_shots, overlay, now_ms);
    }

// A pet's monster by its unit id, any hero's (a revived pet's shot names it as its owner), or none.
auto Fight::pet_monster(int id) -> Monster* {
        for (auto* hero : heroes)
            for (auto& pet : hero->pets)
                if (pet.monster.id == id) return &pet.monster;
        return nullptr;
    }

auto Fight::pet_owner(int id) const -> Hero* {
        for (auto* hero : heroes)
            if (std::ranges::contains(hero->pets, id, [](const Pet& pet) { return pet.monster.id; })) return hero;
        return nullptr;
    }

// The blows a monster foe took landing on its monster: one damage record a landed blow (FUN_0057c6c0 then
// FUN_0057cee0's monster branch, which a pet or a hireling takes too: its own armor pool, then its get-hit on its
// own class and mark), its Crushing Blows after the hits, less its own damageresist (FUN_005bffc0), and a knockback
// as the player's (knock_back); a kill is credited when it or a melee striker of it is cursed, or a pet's,
// its blow or its shot (its owner's: FUN_0057e7b0 takes a monster killer's owner, FUN_0058f0d0).
auto Fight::land_on_monster(std::size_t monster_index, const Foe& foe, std::uint32_t now_ms, bool by_pet) -> void {
        const auto cursed = [&](const Monster& monster) { return monster.curse.skill >= 0 && now_ms < monster.curse.until; };
        auto& struck = monsters[monster_index];
        // A monster's curse on it (a Cursed boss's Amplify Damage, cursed_hit): its put (FUN_0056e970), as a pet's.
        if (const auto curse = monster_curse(foe.cursed, now_ms); curse.skill >= 0 && struck.alive())
            static_cast<void>(put_state(*game_data, struck, { curse.skill, curse.level, curse.until }, now_ms));   // a refused put is no curse
        const bool was_alive = struck.alive();
        bool dead = was_alive && take_blows(struck, foe, now_ms);
        for (const int divisor : foe.crushed)
            if (!dead && struck.alive()) dead = hurt(*game_data, struck, int(crushing_blow(struck.hit_points, divisor, struck.target(*game_data).res[0])), now_ms);
        if (!dead && was_alive && struck.alive() && foe.knocked_from) knock_back(struck, foe.knocked_from->first, foe.knocked_from->second, now_ms);
        // A revived pet's shot: its owner's kill, credited as that hero (the missiles' blows land under the last to act).
        Hero* shot_owner = nullptr;
        for (const int shooter : foe.shot_by)
            if (const auto found = std::ranges::find(revived_ids, shooter, &std::pair<int, int>::first); found != revived_ids.end() && !shot_owner) shot_owner = hero_of(found->second);
        if (!dead) return;
        // The killer is a monster or a pet, with no gear: its event 9 has nothing to roll (KillRecord::none).
        const auto kill = [&] { killed(monster_index, now_ms, by_pet || shot_owner || cursed(struck) || std::ranges::any_of(foe.melee_by, [&](int striker) { const int at_index = this->monster_index(striker); return at_index >= 0 && cursed(monsters[std::size_t(at_index)]); }), KillRecord::none); };
        if (!shot_owner) { kill(); return; }
        Hero& acting = *actor;
        act_as(*shot_owner);
        kill();
        act_as(acting);   // back to the hero who was acting
    }

// What the monsters did to the acting player (`side` [0]) and their merc ([1])
// this frame: the merc's life and flinch, then the player's poison, chill,
// stun, knockback, curses, Mana Burn, block, armour wear and life.
// A monster's curse as it takes hold: its auralen, dimvision's and terror's
// over AiCurseDivisor, 25 frames at least; skill -1 for none. Then the
// target's curse_resistance (stat 0x6d) as FUN_0056e970 puts a curse state
// (FUN_0063a420): 100 or more none, else the length less that % of it
// (d2d_rules_mul_div).
auto Fight::rebind_pet_foes(std::span<Foe> pet_foes, std::vector<Pet>& pets) -> void {
        for (auto& foe : pet_foes) {
            if (!foe.pet) break;
            const auto owned = std::ranges::find(pets, foe.id, [](const Pet& pet) { return pet.monster.id; });
            foe.seed = owned != pets.end() ? &owned->monster.seed : nullptr;
            if (owned == pets.end()) foe.alive = false;
        }
    }

auto Fight::monster_curse(const Foe::Cast& cursed, std::uint32_t now_ms, int curse_resistance) -> Hero::Curse {
        const auto* skill = game_data->skills.get(cursed.skill);
        if (!skill) return {};
        int length = calc(*skill, skill->auralen, cursed.level);
        if (const int divisor = game_data->curse_divisor[std::size_t(std::clamp(game_difficulty, 0, 2))]; divisor != 0 && (skill->auratarget == "dimvision" || skill->auratarget == "terror"))
            length /= divisor;
        length = std::max(length, 25);
        const auto frames = d2d::rules::curse_duration(length, curse_resistance);
        if (!frames) return {};
        return { skill->id, cursed.level, now_ms + std::uint32_t(*frames) * 40, cursed.pick };
    }

auto Fight::curse_stats(const Hero::Curse& curse, const d2d::rules::CalcEnv& env) const -> std::vector<std::pair<int, int>> {
        const auto* skill = curse.skill >= 0 ? game_data->skills.get(curse.skill) : nullptr;
        if (!skill) return {};
        // Picks 2 and 3 carry only aura events, and those do nothing on a player in 1.14d:
        // pick 2's Iron Maiden func (FUN_005c5f50) returns the struck's calc3 % (calc2 on a
        // player) of the picked row, Life Tap's, both empty: a 0 hit with no result flags;
        // pick 3's Life Tap func (FUN_005c61e0) heals the striker Decrepify's calc1 %,
        // empty: 0, and its prgoverlay (+0x10c) is none. bugs.md #43.
        if (curse.pick >= 0) return d2d::rules::monster_curse_stats(curse.pick, skill->par[6]);
        std::vector<std::pair<int, int>> stats;
        for (std::size_t k = 0; k < skill->aurastat.size(); ++k)
            if (skill->aurastat[k] >= 0) stats.emplace_back(skill->aurastat[k], d2d::rules::eval_calc(game_data->skills, skill->aura_calc[k], env, skill->id, curse.level));
        return stats;
    }

// FUN_005809d0 starts a get-hit only if FUN_0057edd0 (the modes) and FUN_0057eec0 (the used skill) both agree. The second refuses a unit
// whose used skill's Skills.txt `interrupt` is clear (Zeal, Smite, Charge, Jab, Strafe, Fend, Whirlwind, Frenzy, Concentrate, Kick, the
// scrolls and tomes); the used-skill pointer lives from the skill's start to the end of its swing or cast (idle, walk and run clear it),
// so only a swing or a cast is held by it. FUN_0057edd0 allows a get-hit from A1, A2, SC, TH, and from KK while its end event is queued.
auto Fight::skill_in_use() const -> bool {
        return attack_mode(actor->pmode) || actor->pmode == kModeA2 || actor->pmode == kModeSC || actor->pmode == kModeTH;
    }

auto Fight::hit_interrupts() -> bool {
        if (uninterruptable()) return false;   // state 0x36 is FUN_0057eec0's first test (0x57eec7): a Leap, Leap Attack or Whirlwind under way refuses every new mode
        if (!skill_in_use()) return true;
        const auto* used = game_data->skills.get(actor->swing_skill);
        // The barrel kick (World::operate) swings KK with no skill id; game.exe starts it with the unit's skill 1, Kick (FUN_005868a0 -> FUN_00580a70), whose `interrupt` is blank.
        if (actor->pmode == kModeKK && actor->swing_skill == 0)
            if (const auto kick = game_data->skills.by_name.find("Kick"); kick != game_data->skills.by_name.end()) used = game_data->skills.get(kick->second);
        if (!used) return true;
        if (!used->interrupt) return false;
        // Under the Concentration aura's state (0x2a, 0x57ef51) a rand(100) on the unit's seed (+0x20, 0x57ef72)
        // under that state's stat 164 (skill_concentration: its Param5) holds the swing; else Concentrate's state
        // (0xf, its swing's aurastate: self_state) does (0x57ef85). A monster is cut all the same (0x57ef94).
        if (const auto hold = actor->psum[d2d::d2s::kSkillConcentration]; hold > 0 && std::int64_t(actor->seed(100)) < hold) return false;
        return std::ranges::none_of(actor->self_states, [&](const SelfState& state) {
            const auto* skill = game_data->skills.get(state.skill);
            return skill && skill->aurastate == "concentrate";
        });
    }

// A swing or cast that a get-hit cut off: nothing of it goes on (its repeats, sequence and movement), as when it ends.
auto Fight::cancel_swing() -> void {
        actor->kicks_left = 0;
        actor->seq = {};
        actor->seq_loop = 0;
        actor->smove = {};
        actor->landing_held = false;
        actor->charge_next_do = 0;
        actor->item_charge = {};
    }

// Resolves one side's queued blows on the player and its allies, with the hits sent back (Iron Maiden's
// record, FUN_005c5f50) and their get-hit gate (FUN_0057cee0).
// A record's drain heal (rules::drain_hit) reads the target's life, mana and stamina as the records before left it: its
// +8 capped at that life (0x57c7f8..0x57c820), then the gear absorb's life back (FUN_0057a980, 0x57c844, capped at the
// max) and the total off (0x57c85e). A dead target runs nothing (FUN_005541b0, 0x57c77f), so neither does a record
// after the one that killed it; a striker its strike events killed stays dead. The heal stops at the striker's max life
// (FUN_006272b0 on stat 6).
// Under Energy Shield, absorb took each record's mana drain after its shield charge (StruckBlow::mana_found).
auto Fight::drain_preview() const -> DrainPreview {
        using namespace d2d::d2s;
        const auto& values = actor->character.stats.values;
        return { values[kLife], values[kMana], values[kStamina], values[kMaxLife], dead() };
    }

auto Fight::drain_heal(const d2d::rules::StruckBlow& blow, DrainPreview& preview) -> void {
        if (preview.over) return;
        const std::int64_t mana = blow.mana_found >= 0 ? blow.mana_found : preview.mana;
        const auto hit = d2d::rules::drain_hit(std::clamp<std::int64_t>(d2d::rules::physical_now(blow), 0, preview.life), blow, mana, preview.stamina);
        if (const int index = monster_index(blow.striker); index >= 0 && hit.heal > 0 && monsters[std::size_t(index)].alive())
            heal_fine(monsters[std::size_t(index)], hit.heal);
        preview.mana = hit.mana; preview.stamina = hit.stamina;
        if (const std::int64_t took = d2d::rules::blow_absorbed(blow); took > 0) preview.life = std::max(std::min(preview.life + took, preview.max_life), preview.life);
        if (const auto total = d2d::rules::blow_total(blow); total > 0 && (preview.life -= total) < 0x100) preview.over = true;
    }

// A merc's or a pet's record from a monster goes through the same FUN_0057c6c0 (0x57c826): the target's life caps the
// physical the drain reads; a unit with no mana or stamina gives none of those. A monster's stamina (stat 10) is never
// written; a pet's mana neither (Fight::merc_mana_back: only a merc's own leech fills a non-player's).
auto Fight::unit_drain_heal(const d2d::rules::StruckBlow& blow, std::int64_t target_life, std::int64_t* target_mana) -> void {
        if (target_life < 0x100) return;
        const auto hit = d2d::rules::drain_hit(std::clamp<std::int64_t>(d2d::rules::physical_now(blow), 0, target_life), blow, target_mana ? *target_mana : 0, 0);
        if (target_mana) *target_mana = hit.mana;
        if (const int index = monster_index(blow.striker); index >= 0 && hit.heal > 0 && monsters[std::size_t(index)].alive())
            heal_fine(monsters[std::size_t(index)], hit.heal);
    }

// Iron Maiden's reflect on what the absorbs and the reduction left of the blow's physical: a melee hit's
// FUN_0057dbf0 runs FUN_0057c1e0 (its event 0xb, the absorbs; 0x57dc43) as it stores the record, and
// FUN_0057d4f0 hands it to FUN_0057c6c0 (0x57d5c7), which raises the striker's domeleedamage (0x57c7e3).
auto Fight::iron_maiden_back(const d2d::rules::StruckBlow& blow, std::uint32_t now_ms) -> void {
        if (!blow.reflect || blow.striker < 0) return;
        const int index = monster_index(blow.striker);
        if (index < 0) return;
        auto& striker = monsters[std::size_t(index)];
        const auto* maiden = striker.curse.skill >= 0 ? game_data->skills.get(striker.curse.skill) : nullptr;
        if (!maiden || maiden->auratarget != "ironmaiden" || !striker.alive()) return;
        const int physical = blow.raw >= 0 ? int(std::max<std::int64_t>(d2d::rules::reduce_fine_signed(blow.raw, blow.pct, blow.flat), 0)) : blow.physical << 8;
        if (const auto back = d2d::rules::iron_maiden_fine(true, false, false, physical, striker.reflect_pct, 0, 0)) {
            const int fine = d2d::rules::resisted_fine(*back, std::max(striker.target(*game_data).res[0], -100));
            const bool out_of_gh = striker.mode != "GH";
            if (hurt(*game_data, striker, fine >> 8, now_ms, fine & 255, maiden->hit_class, false, 0, record_gets_hit(maiden->result_flags | 0x20))) { killed(std::size_t(index), now_ms, true, KillRecord::none); return; }   // FUN_005c5f50's record: ResultFlags | 0x20, a GH only with flag 4 (FUN_0057cee0)
            if (out_of_gh) striker.struck_event = true;   // 0x4021: FUN_0057cee0's 0x4000 branch raises event 4
        }
    }

// The struck player's own event 1 / 2 (FUN_0057c6c0 0x57c7ed..0x57c7f3, after its striker's 5 / 6, before the
// striker's heal at 0x57c826), for a record that raises it (StruckBlow::struck_event). item_damagetomana (stat
// 114, FUN_005bfbb0): a player wearer, the record total (+0x4c) above 0, mana under the most: mana + MulDiv(total,
// value, 100) (rules::mana_from_damage), overlay 0x98 (stealmana).
auto Fight::struck_events(const d2d::rules::StruckBlow& blow, std::uint32_t now_ms) -> void {
        constexpr int kStealMana = 0x98;
        if (!blow.struck_event) return;
        auto& values = actor->character.stats.values;
        const auto clamped = [](std::int64_t value) { return int(std::clamp<std::int64_t>(value, std::numeric_limits<int>::min(), std::numeric_limits<int>::max())); };
        if (const auto mana = d2d::rules::mana_from_damage(clamped(values[d2d::d2s::kMana]), clamped(values[d2d::d2s::kMaxMana]), clamped(d2d::rules::blow_total(blow)),
                                                          int(actor->psum[d2d::rules::kStatDamageToMana]))) {
            values[d2d::d2s::kMana] = *mana;
            d2d::rules::add_one_shot(actor->one_shots, kStealMana, now_ms);
        }
        get_hit_casts(blow, false, now_ms);
    }

// Skill when struck (stat 201, FUN_005c05a0): the record's result flag 4 (StruckBlow::landed), a roll on the
// wearer's seed (FUN_0045c3e0), cast by the wearer on its striker, or at its own spot with none, flag 0. The merc
// files the same hooks: the monster stat initialiser (FUN_00573cb0) installs FUN_0055b800 as a player's does.
auto Fight::get_hit_casts(const d2d::rules::StruckBlow& blow, bool merc, std::uint32_t now_ms) -> void {
        if (!blow.struck_event || (merc && (!actor->merc || !actor->merc->alive()))) return;
        const int other = blow.striker >= 0 ? monster_index(blow.striker) : -1;
        auto& seed = merc ? actor->merc->seed : actor->seed;
        for (const auto& event_skill : worn_event_skills(d2d::rules::kStatSkillOnGetHit, merc)) {
            const auto* row = game_data->skills.get(event_skill.skill);
            if (d2d::rules::get_hit_cast(event_skill.chance, blow.landed, other >= 0, row != nullptr, seed).cast)
                static_cast<void>(item_cast({ .skill = event_skill.skill, .level = event_skill.level, .target = other, .merc = merc }, now_ms));   // a refused cast is no cast
        }
    }

// Thorns' percent (FUN_005d10c0, rules::thorns_back_fine) on what the absorbs and the reduction left of a melee
// blow's physical (+8, any sign), resisted on its striker (FUN_0057c1e0, res[0]): a record of 0x4021, no get-hit roll.
auto Fight::thorns_back(const d2d::rules::StruckBlow& blow, std::uint32_t now_ms) -> void {
        if (blow.thorns_pct <= 0 || blow.striker < 0) return;
        const int physical = blow.raw >= 0 ? d2d::rules::reduce_fine_signed(blow.raw, blow.pct, blow.flat) : blow.physical << 8;
        const auto back = d2d::rules::thorns_back_fine(physical, blow.thorns_pct, false);
        if (!back) return;
        if (const int index = monster_index(blow.striker); index >= 0) {
            auto& striker = monsters[std::size_t(index)];
            if (!striker.alive()) return;
            const int back_fine = std::max(d2d::rules::resisted_fine(*back, std::max(striker.target(*game_data).res[0], -100)), 0);
            const bool out_of_gh = striker.mode != "GH";
            if (hurt(*game_data, striker, back_fine >> 8, now_ms, back_fine & 255, 0, false, 0, record_gets_hit(0x4021))) { killed(std::size_t(index), now_ms, true, KillRecord::none); return; }
            if (out_of_gh) striker.struck_event = true;   // 0x4021: FUN_0057cee0's 0x4000 branch raises event 4
            return;
        }
        for (auto* owner : heroes)                        // another player's pet (pet_hits_player)
            for (auto& pet : owner->pets)
                if (pet.monster.id == blow.striker && pet.monster.alive()) {
                    const int back_fine = std::max(d2d::rules::resisted_fine(*back, std::max(pet.monster.target(*game_data).res[0], -100)), 0);
                    const bool out_of_gh = pet.monster.mode != "GH";
                    pet_hurt(pet, back_fine >> 8, now_ms, 0, false, back_fine & 255, record_gets_hit(0x4021));
                    if (out_of_gh && pet.monster.alive()) pet.monster.struck_event = true;   // 0x4021's event 4, as the monster's
                }
    }

// A player's frame of blows and its merc's, taken off their life after their states' absorbs (FUN_0057c6c0).
auto Fight::hurt_side(std::span<Foe> side, std::uint32_t now_ms) -> void {
        // Other players' blows on this one (hit_player), as a monster's land in its frame: the striker a player
        // (Foe's id for a player, -2 - 2 x Hero::id), so a death they cause names them (FUN_0054d8a0).
        for (const auto& [taken, striker, knocked_from, stun_ticks] : std::exchange(actor->player_blows, {})) {
            side[0].take(taken, -2 - 2 * striker);
            if (taken.hit) actor->struck_by = { 0, striker };
            if (taken.hit) side[0].stun_ticks = std::max(side[0].stun_ticks, stun_ticks);   // a Stun's or Smite's, as a monster's Smite
            if (taken.hit && knocked_from) side[0].knocked_from = knocked_from;   // as a monster's swing (below)
        }
        // Another player's pets' swings (their owner hostile to this one: pets_turn), as a monster's: the striker
        // the pet (its Monster::id), whom FUN_0058f0d0 takes to its owner at the death.
        for (const auto& hits : std::exchange(actor->pet_hits, {})) {
            side[0].take_from(hits);
            if (hits.striker_id >= 0) actor->struck_by = { 1, hits.striker_id };
        }
        side[1].damage += std::exchange(actor->merc_hurt, 0);      // its swings' thorns (merc_strike), its poison (apply_regen)
        if (side[1].poison > 0 && side[1].poison_ticks > 0) {       // one at a time: a new one at least as strong replaces it (FUN_0057ac50)
            const double rate = side[1].poison / 256.0 / 40.0;      // its life is whole points, the poison 256ths a frame
            if (now_ms >= actor->merc_poison_until || rate >= actor->merc_poison_rate) {
                actor->merc_poison_rate = rate;
                actor->merc_poison_until = now_ms + std::uint32_t(side[1].poison_ticks) * 40;
            }
            // FUN_0057ac50 files a monster's event 3 (its regeneration) for the next frame, the merc's too.
            if (actor->merc && actor->merc->hit_points > 0) actor->merc->stats.regen = d2d::rules::merc_life_regen(actor->merc_st.life);
        }
        // Its Bone / Cyclone Armor's absorbs (event 0xb, inside FUN_0057c1e0) come first: the drains read what is left.
        if (actor->merc && actor->merc->hit_points > 0 && actor->merc->mode != "DT") side[1].damage = absorb(side[1], now_ms);
        // Each record's drain heals its striker on the merc's life as the records before left it (unit_drain_heal).
        if (actor->merc && actor->merc->hit_points > 0 && actor->merc->mode != "DT") {
            std::int64_t life = actor->merc->life_fine();
            const std::int64_t max_life = std::int64_t(merc_max_life()) << 8;
            for (const auto& blow : side[1].blows) {
                if (life < 0x100) break;
                get_hit_casts(blow, true, now_ms);   // its event 1 / 2 (0x57c7f3), before the striker's heal
                unit_drain_heal(blow, life, &actor->merc_mana);
                if (const std::int64_t took = d2d::rules::blow_absorbed(blow); took > 0) life = std::max(std::min(life + took, max_life), life);
                life -= std::max<std::int64_t>(d2d::rules::blow_total(blow), 0);
            }
        }
        // What the merc's gear absorb took off the blows is given back as life first, a blow at a time, capped at its max life
        // (FUN_0057c6c0 -> FUN_0057a980, 0x57c844, as for the player below); the blows' totals come off after.
        if (actor->merc && actor->merc->hit_points > 0 && actor->merc->mode != "DT" && !side[1].blows.empty()) {
            const std::int64_t life = actor->merc->life_fine();
            actor->merc->set_life_fine(int(life + d2d::rules::absorb_heal(side[1].blows, life, std::int64_t(merc_max_life()) << 8)));
        }
        if (actor->merc && actor->merc->mode != "DT")           // Crushing Blows, after the hits (monprop_hit)
            for (const int divisor : side[1].crushed) {
                side[1].damage += int(crushing_blow(std::max(actor->merc->hit_points - side[1].damage, 0), divisor, side[1].pick.damage_resist));
            }
        if (actor->merc && side[1].knocked_from && actor->merc->hit_points > side[1].damage && actor->merc->mode != "DT")
            knock_back(*actor->merc, side[1].knocked_from->first, side[1].knocked_from->second, now_ms);   // as a monster's, before its get-hit
        // FUN_0057cb00's size test (rules::get_hit) once per landed blow, as game.exe tests one damage
        // record at a time (FUN_0057c6c0 then FUN_0057cee0 per hit): the divisor by that blow's hit class
        // (16 for every Act 1 melee class and any blow with an element), 37.5 % from that share of max
        // life, 75 % from twice it, sure from four times; every blow rolls; a hit inside a get-hit starts no new one (FUN_0057edd0).
        // What the unit's states absorbed (Bone Armor, Cyclone Armor, Energy Shield: absorb, the merc's armors above) is off the
        // blows already: an armor's from each blow's own part (rules::absorb_blows).
        // The merc's life carries the 256ths as a monster's (hurt).
        if (actor->merc && side[1].frac > 0 && actor->merc->mode != "DT") {
            actor->merc->life_frac += side[1].frac;
            side[1].damage += actor->merc->life_frac >> 8;
            actor->merc->life_frac &= 255;
        }
        if (actor->merc && (side[1].damage > 0 || side[1].frac > 0) && actor->merc->mode != "DT") {
            actor->merc->hit_points -= side[1].damage;
            if (actor->merc->hit_points == 1 && actor->merc->life_frac > 0) actor->merc->hit_points = 0;   // under one whole point is dead (hurt, 0057c86c)
            if (actor->merc->hit_points <= 0) actor->merc->life_frac = 0;
            // Still alive, a hurt unit with a regeneration (total stat 0x4a) files its event 3 for the
            // next frame (FUN_0057c6c0, 0x57c8fd..0x57c92f): the merc's runs from its first hurt (apply_regen).
            else if (const int regen = d2d::rules::merc_life_regen(actor->merc_st.life); regen + merc_gear().sum[d2d::d2s::kHitPointRegeneration] != 0)
                actor->merc->stats.regen = regen;
            auto& unit = actor->merc->unit;
            const auto mode = actor->merc->hit_points <= 0                                     ? std::string_view("DT")
                            : actor->merc->mode != "KB" && d2d::rules::struck_big(side[1].blows, std::int64_t(merc_max_life()) << 8, actor->merc->seed) ? std::string_view("GH")
                                                                                                   : actor->merc->mode;
            if (mode != actor->merc->mode) {
                // Its killed event (10) as the hit takes the life (FUN_0057c6c0 0x57c95e), the last striker the other:
                // its gear's skills on death (stat 197, FUN_005c0670), before DT.
                if (mode == "DT")
                    death_level_skills(d2d::rules::kStatSkillOnDeath, true, side[1].striker_id >= 0 ? monster_index(side[1].striker_id) : -1, now_ms, {});
                if (mode == "DT") start_dying(*actor->merc);                // DT's start (FUN_005a6ff0): its room's ring
                actor->merc->mode = mode; unit.mode_ms = now_ms; unit.walking = false; unit.path.clear();
                actor->merc->mode_until = now_ms + (mode == "GH" ? d2d::game::get_hit_ms(game_data->npc_timing(actor->merc->npc, mode), merc_fighter().fhr) : game_data->npc_timing(actor->merc->npc, mode).length_ms());
            }
        }
        auto& foe = side[0];
        // The last landed blow's hit class (unit +0xb0), before a knockback's GH plays its impact.
        // The client gets it on every landed hit, a get-hit or not: FUN_0057cee0 copies it with
        // result flag 1, and a hit too small for a GH sets unit flag 0x8000, so FUN_00597cf0 sends
        // it in S->C 0x0c. A later block plays its class.
        // State 0x36 (uninterruptable) would drop result flag 4 (no 0x0c), but it's never on a
        // struck player: only the death sets it, and clears it at once (FUN_0054c0e0).
        if (foe.hits > 0 || foe.soft_hits > 0) actor->struck_class = actor->shown_class = foe.hit_class;
        // Poison works on the player over its ticks (a negative potion).
        // One poison at a time: a new one at least as strong replaces it
        // (and its length), a weaker one is ignored (FUN_0057ac50).
        if (foe.poison > 0 && foe.poison_ticks > 0) {
            const Regen poison{ -foe.poison / 40.0, 0, now_ms + std::uint32_t(foe.poison_ticks) * 40, true };
            const auto old = std::ranges::find_if(actor->regen, [](const Regen& regen_entry) { return regen_entry.poison; });
            if (old == actor->regen.end()) actor->regen.push_back(poison);
            else if (poison.life <= old->life) *old = poison;
        }
        if (foe.chill_ticks > 0) actor->chilled = std::max(actor->chilled, now_ms + std::uint32_t(foe.chill_ticks) * 40);   // only ever lengthened (FUN_0057af80)
        if (foe.stun_ticks > 0) actor->stunned = now_ms + std::uint32_t(std::min(foe.stun_ticks, 250)) * 40;          // state 21, a new one's length (FUN_0057aae0)
        // Knockback (result flag 8: FUN_0057cee0's player branch, mode 0x13,
        // FUN_0057f090): path type 8, 5 subtiles on from the attacker;
        // with no room it stays (FUN_0057f020, NU).
        // The KB mode is drawn as GH (PlrMode.txt "Knock back": GH), the
        // player sliding there a subtile a frame (knock_moved: FUN_00623f50's
        // KB velocity 0x1000). KB's frame is the walk's (0x732c10[0x13] =
        // FUN_00580c20): the path's end is the mode's (FUN_0057f020, NU), so
        // it lasts the slide, not FHR's get-hit.
        // In the air (client do 43 / 44, FUN_004c8670), at the class's run velocity (FUN_004c85b0).
        // 0x4c8c60: the client's Leap, event by event.
        const auto airborne = [&](float from_x, float from_y, float to_x, float to_y, std::uint32_t took_off) {
            const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
            actor->player.jump = d2d::rules::leap_toss(d2d::rules::ai_distance(subtile(to_x) - subtile(from_x), subtile(to_y) - subtile(from_y)),
                                                       game_data->run_velocity[std::size_t(std::max(actor->character.character_class, 0))]);
            actor->player.jump_step = int(now_ms - took_off) / 40;
        };
        actor->player.jump = {};
        if (actor->leap) airborne(actor->leap->from_x, actor->leap->from_y, actor->leap->to_x, actor->leap->to_y, actor->leap->start);
        else if (actor->smove.active && actor->smove.fly) airborne(actor->smove.from_x, actor->smove.from_y, actor->smove.target_x, actor->smove.target_y, actor->smove.took_off);
        if (actor->leap) {                                          // Leap's flight, then its landing's knockback (FUN_005da120, FUN_0056bad0)
            const float done = std::clamp(float(now_ms - actor->leap->start) / float(std::max<std::uint32_t>(actor->leap->lands - actor->leap->start, 1)), 0.f, 1.f);
            actor->player.x = actor->leap->from_x + (actor->leap->to_x - actor->leap->from_x) * done; actor->player.y = actor->leap->from_y + (actor->leap->to_y - actor->leap->from_y) * done;
            actor->player.goal_x = actor->player.x; actor->player.goal_y = actor->player.y;
            if (now_ms >= actor->leap->lands && (actor->seq.empty() || actor->seq_struck >= 2)) {   // there, and its landing event come
                if (const auto* skill = game_data->skills.get(actor->leap->skill)) {
                    // Do 77's blast (FUN_0056bad0 from 0x5da443) walks FUN_0056b7e0 round the leaper's own subtile:
                    // whole subtiles, the place inside one no part; a radius of 0 or less takes nobody (0x56b80d;
                    // tools/emu/leap_knock_reach.py).
                    const int radius = calc(*skill, skill->calc[0], actor->leap->level);
                    const int from_x = actor->player.x.subtile(), from_y = actor->player.y.subtile();
                    for (std::size_t j = 0; j < monsters.size() && radius > 0; ++j)
                        if (monsters[j].targetable() && d2d::rules::area_reach(monsters[j].unit.x.subtile() - from_x, monsters[j].unit.y.subtile() - from_y, radius)) {
                            d2d::rules::Blow blow{ .hit = true };
                            blow.knockback = true;
                            land(j, blow, true, now_ms, player_foe_id());
                        }
                }
                if (actor->character.character_class == 4) cues.cue_on(unit_key(kSoundOnPlayer, actor->id), "barbarian_leap_land", now_ms, actor->player.x, actor->player.y);
                actor->leap.reset();
                actor->landing_held = false;
                actor->player.jump = {};                                   // down (FUN_004c8970 puts its height at 0)
            }
        }
        if (actor->knock) {
            if (actor->pmode == kModeGH) {
                const float dx = (*actor->knock)[2] - (*actor->knock)[0], dy = (*actor->knock)[3] - (*actor->knock)[1], length = std::hypot(dx, dy);
                const float done = length > 0 ? d2d::game::knock_moved(now_ms - actor->player.mode_ms, length) / length : 1.f;
                actor->player.x = (*actor->knock)[0] + dx * done; actor->player.y = (*actor->knock)[1] + dy * done;
            }
            if (actor->pmode != kModeGH || now_ms >= actor->pmode_until) actor->knock.reset();   // done, or cut short
        }
        bool knocked_now = false;   // this call started a knock: game.exe's flag chain is knockback OR get-hit per hit (LAB_0057d364)
        // FUN_00580a70 asks FUN_0057edd0 for new mode 0x13 first (0x580adc): it refuses a knockback in a get-hit (a slide, drawn as GH
        // with `knock` set, is allowed: 0x13 from 0x13) and in a block, like a big hit's mode 4 (tools/emu/mode_switch.py compare-knock).
        if (foe.knocked_from && !attack_mode(actor->pmode) && actor->pmode != kModeBL && (actor->pmode != kModeGH || actor->knock)) {
            const auto [from_x, from_y] = *foe.knocked_from;
            const float dx = actor->player.x - from_x, dy = actor->player.y - from_y, distance = std::max(std::hypot(dx, dy), 0.01f);
            if (const float next_x = actor->player.x + dx / distance, next_y = actor->player.y + dy / distance; !level->unit_blocked(next_x, next_y, actor->player.shape)) {
                actor->knock = std::array{ float(actor->player.x), float(actor->player.y), next_x, next_y };
                set_pmode(kModeGH, now_ms);
                actor->pmode_until = now_ms + d2d::game::knock_ms(std::hypot(next_x - (*actor->knock)[0], next_y - (*actor->knock)[1]));
                knocked_now = true;
            }
        }
        for (std::size_t k = 0; k < 2; ++k)
            if (const auto curse = monster_curse(side[k].cursed, now_ms, k == 0 ? int(actor->psum[d2d::d2s::kCurseResistance]) : 0); curse.skill >= 0) {
                if (k == 0) {
                    // A player's shrine booster shares the 0x20 curse slot (FUN_0056e970):
                    // a landing monster curse removes it and runs a stamina shrine's
                    // removal callback (FUN_00583a40, stamina to max).
                    if (const int row = actor->boost.shrine; row > 0 && std::size_t(row) < game_data->shrines.size()
                        && game_data->shrines[std::size_t(row)].code == 14)
                        actor->character.stats.values[d2d::d2s::kStamina] = actor->character.stats.values[d2d::d2s::kMaxStamina];
                    actor->boost = {};
                }
                actor->curses[k] = curse;
                d2d::log::info("{} cursed: skill {} level {}", k ? "the merc" : "the player", curse.skill, curse.level);
            }
        put_goo(*actor, side[0].goo_frames, now_ms);
        if (actor->merc) put_goo(*actor->merc, side[1].goo_frames, now_ms);
        if (side[0].flashed >= 0) d2d::rules::add_one_shot(actor->one_shots, side[0].flashed, now_ms);
        if (side[1].flashed >= 0 && actor->merc) d2d::rules::add_one_shot(actor->merc->one_shots, side[1].flashed, now_ms);
        for (std::size_t k = 0; k < 2; ++k)
            if (const auto* skill = game_data->skills.get(side[k].marked.skill)) {
                if (now_ms >= actor->marks[k].until) d2d::log::info("{} marked: {}", k ? "the merc" : "the player", skill->auratarget);
                actor->marks[k] = { skill->id, side[k].marked.level, now_ms + std::uint32_t(std::max(calc(*skill, skill->auralen, side[k].marked.level), 5)) * 40 };
            }
        if (foe.blocked && actor->pmode < 0) set_pmode(kModeBL, now_ms);   // a block plays out (FBR)
        for (int landed = 0; landed < foe.hits; ++landed) wear_armor(now_ms);
        foe.damage = absorb(foe, now_ms);                   // leaves foe.frac what the absorbs left of the 256ths
        // Baal's inferno (hit 55, FUN_005acb60) writes the mana less its drain itself (FUN_00627260), with no floor,
        // before FUN_005adf10 rolls its damage (FUN_005a89a0): under Energy Shield the absorb took each record's drain
        // before its charge and left none here; with no shield the order doesn't matter.
        if (foe.mana_drop > 0) actor->character.stats.values[d2d::d2s::kMana] -= foe.mana_drop;
        frozen_armor_events(foe, now_ms);                    // after the absorbs, as FUN_0057dbf0 runs 0xb first (0x57dc43)
        // FUN_0057c6c0 takes the records one at a time (FUN_0057d4f0, 0x57d5c7): a record's strike events
        // (0x57c7cc..0x57c7f3: Iron Maiden's domeleedamage, Thorns'), then its striker's heal (FUN_0057c420, 0x57c826),
        // before the next record's. Once a record took the life, the player is in death mode and FUN_0057c6c0 returns
        // at FUN_005541b0 (modes 0 / 0x11) for the rest: their strike events (Iron Maiden's) and their own
        // (struck_events) raise nothing. Thorns (FUN_005d10c0) still answers them: FUN_0057d4f0 calls it after
        // FUN_0057c6c0 (0x57d64a), and neither it nor FUN_00622c40 asks whether the struck unit is dead.
        // What a record's events change in the live stats (a striker's death levelling the player up refills them)
        // the preview takes too, before that record's take.
        auto preview = drain_preview();
        for (const auto& blow : foe.blows) {
            const auto live = drain_preview();
            if (!preview.over) iron_maiden_back(blow, now_ms);
            thorns_back(blow, now_ms);
            if (!preview.over) struck_events(blow, now_ms);
            const auto after = drain_preview();
            preview.life += after.life - live.life; preview.mana += after.mana - live.mana;
            preview.stamina += after.stamina - live.stamina; preview.max_life += after.max_life - live.max_life;
            drain_heal(blow, preview);
        }
        // Mana Burn and the El drains (FUN_0057aa60 / FUN_0057aaa0: under one point left is none).
        for (const auto& [drained, stat] : { std::pair{ foe.mana_burn, d2d::d2s::kMana }, std::pair{ foe.stamina_drain, d2d::d2s::kStamina } }) {
            if (drained <= 0) continue;
            auto& value = actor->character.stats.values[stat];
            value -= drained;
            if (value < 0x100) value = 0;
            d2d::log::info("drained: -{} {}", drained / 256, stat == d2d::d2s::kMana ? "mana" : "stamina");
        }
        const int fine = foe.frac;
        foe.damage += int(actor->self_hurt >> 8);
        actor->self_hurt &= 255;
        using namespace d2d::d2s;
        bool died = false;
        // A blast (a trap object, an exploding barrel: take_blast) took the life itself: that death
        // first, before this frame's blows name another striker.
        if (!dead() && actor->struck_by.kind == 2 && actor->character.stats.values[kLife] <= 0) { die(now_ms); died = true; }
        if (foe.striker_id >= 0) actor->struck_by = { 1, foe.striker_id };
        // A player's Crushing Blows (FUN_005bffc0, its strike event 5 / 6 in FUN_0057c6c0) took the life before 0x57c844's heal.
        if (foe.crush_fine > 0 && !dead()) {
            auto& life = actor->character.stats.values[kLife];
            life -= foe.crush_fine;
            if (life < 0x100) life = 0;
            if (life <= 0) { die(now_ms); died = true; }
        }
        // What the gear's absorb took off the blows is given back as life first, a blow at a time (FUN_0057c6c0 -> FUN_0057a980, 0x57c844),
        // capped at the max life; the blows' totals then come off below.
        if (!foe.blows.empty() && !dead()) {
            auto& life = actor->character.stats.values[kLife];
            life += d2d::rules::absorb_heal(foe.blows, life, actor->character.stats.values[kMaxLife]);
        }
        if ((foe.damage > 0 || fine > 0) && !dead()) {      // a dead player takes no more (no second death)
            auto& life = actor->character.stats.values[kLife];
            // FUN_0057c6c0 takes the records off one at a time, so the killer (FUN_0054d8a0's) is the striker of the
            // record that took the life under one point (0x57c865), not the frame's last; the blows are in landing order.
            if (life - ((std::int64_t(foe.damage) << 8) + fine) < 0x100) {
                std::int64_t left = life;
                for (const auto& blow : foe.blows) {
                    left -= (std::int64_t(blow.damage) << 8) + blow.frac;
                    if (left < 0x100) {
                        if (blow.striker >= 0) actor->struck_by = { 1, blow.striker };
                        else if (blow.striker <= -2 && blow.striker % 2 == 0) actor->struck_by = { 0, (-2 - blow.striker) / 2 };   // a player's (hit_player)
                        break;
                    }
                }
            }
            life -= (std::int64_t(foe.damage) << 8) + fine;
            if (life < 0x100) life = 0;                     // under one whole point is dead (FUN_0057c6c0, 0057c865)
            if (life <= 0) { die(now_ms); died = true; }
        }
        for (const int divisor : foe.crushed) {             // Crushing Blows, after the hits (crushing_blow, FUN_005bffc0)
            if (died || dead()) break;
            auto& life = actor->character.stats.values[kLife];
            const std::int64_t crush = crushing_blow(life, divisor, foe.pick.damage_resist);
            life = std::max<std::int64_t>(life - crush, 0);
            d2d::log::info("crushing blow: -{} life", crush >> 8);
            if (life <= 0) { die(now_ms); died = true; }
        }
        // Stunned, every landed hit is a get-hit, however small, even one
        // absorbed to nothing (FUN_0057cee0: state 21 skips FUN_0057cb00's
        // too-small test; result flag 4 is the hit landing, FUN_0057ec10,
        // before any damage). That's all a stun does to a player: no input
        // is refused. A hit inside a get-hit or block starts no new one,
        // stunned or not (FUN_0057edd0 refuses mode 4 from modes 4 and 9).
        // Else the size test per landed blow (rules::struck_big).
        // The rolls are on the player's own seed (FUN_0057cb00: the struck unit's +0x20, 0x57cbb8).
        bool big = d2d::rules::struck_big(foe.blows, actor->character.stats.get(kMaxLife), actor->seed);
        // The player's own records with flag 4 (a Paladin's raise: FUN_005c2ff0) roll the same test at hit class 0,
        // with no attacker; a small one plays the struck sound (0x8000), as a monster's.
        const auto self_struck = std::exchange(actor->self_struck, {});
        // A self-hit's record is hit class 0 (+0x60): with no foe's blow landed this frame, its impact plays that.
        if (!self_struck.empty() && foe.hits == 0 && foe.soft_hits == 0) actor->struck_class = actor->shown_class = 0;
        for (const int total : self_struck)
            if (now_ms < actor->stunned || d2d::rules::get_hit(actor->character.stats.get(kMaxLife), total, 0, false, actor->seed)) big = true;   // state 0x15 first: no roll
        const bool struck = foe.hits > 0 || !self_struck.empty();
        // A real get-hit refuses another (FUN_0057edd0: GH from GH); a knockback slide is drawn as GH but is game.exe's
        // mode 0x13, which allows it (0x57ee0b), and the get-hit then ends the slide. A swing or cast is cut only if its skill allows it (FUN_0057eec0).
        const bool get_hit_running = actor->pmode == kModeGH && !actor->knock;
        if (!died && (big || (struck && now_ms < actor->stunned)) && actor->pmode != kModeBL && !get_hit_running && !knocked_now && hit_interrupts()) {
            if (skill_in_use()) cancel_swing();   // the swing's queued strike is gone with its mode
            actor->knock.reset();
            set_pmode(kModeGH, now_ms);
        }
        // Too small for mode 4 (FUN_0057cb00 returns 1): the server only sets
        // flag 0x8000. The client still plays the struck sounds, command 0x13
        // calling FUN_004cc5b0 with mode 0x13 (LAB_00461439). A miss or a block
        // never gets here (hits stays 0). An attack in progress is not cancelled.
        // A burner's soft hit (result flag 0x4000, no 4) sets the same 0x8000, even stunned.
        else if (!died && (struck || foe.soft_hits > 0) && actor->pmode != kModeGH && actor->pmode != kModeDT && actor->pmode != kModeDD) play_player_hit(now_ms);
    }

// Bosses' auras (Aura Enchanted), each at its level within its
// aurarange: Might, Blessed Aim, Fanaticism add their damage / to-hit %
// to the monsters there; Conviction cuts the foes' resistances and
// defense; Holy Fire, Shock and Freeze strike the foes every perdelay
// through FUN_0056b7e0 (integer-subtile area_reach, aurafilter LOS and
// town checks) and FUN_0056c8e0 -> FUN_0057c1e0 (MDR before resistance,
// then % and flat gear absorb in 256ths).

// Fanaticism's attackrate speeds their attacks (Monster::aura_rate);
// Holy Freeze's slow is the player's stats (update_fighters), from the
// list its pulse puts (Hero::boss_aura).

// That list: FUN_005d0920 (do 81) hands its target record to FUN_0056b7e0,
// whose callback FUN_005d07c0 (0x5d0bc7) puts it with FUN_005cedc0 ->
// FUN_0056e970: the player's one list of holywindcold (FUN_006256b0);
// the same skill at the same level only runs longer, a lower level than
// the one held is refused (0x56ead3), anything else replaces it. It lasts
// to the frame after the boss's next pulse (length FUN_0056cd50 + 1 - now,
// 0x5d09ab..0x5d09bd; event 12, FUN_00627460, ends it). So the slow starts
// on a pulse (d2d's frame loop runs update_fighters before this, so the stats
// take it a frame later; it ends on time), outlasts the boss's leaving by up to a pulse, and a weaker
// boss pulsing while a stronger one's list lasts adds nothing.
// Conviction (do 66, FUN_005cf3a0) puts its record the same way: its callback
// FUN_005cf2a0 (0x5cf349) -> FUN_005cedc0, length FUN_0056cd50 + 1 - now
// (0x5cf426..0x5cf43d). The player's list (Hero::conviction) cuts its foe's
// resistances and defense from the frame's start, and again from the pulse
// that puts a new one, so a pulse sees the lists put before it. A merc's and a pet's Conviction list is put the same
// way (Hero::merc_conviction, Pet::conviction): the pulse walks every unit its aurafilter takes, whoever owns it.
// A merc's Holy Freeze list too (Hero::merc_holy_freeze): its walk, attack and other modes' rates read it (merc.cpp);
// and a pet's (Pet::holy_freeze, in its buff_stats: pet_walk_pct and pet_speeds read it).
auto Fight::monster_auras(std::vector<Foe>& foes, std::uint32_t now_ms) -> void {
        for (auto& monster : monsters) monster.aura_dmg = monster.aura_th = monster.aura_rate = 0;
        // Each aura's reach (its aurarange in subtiles, FUN_0056b7e0), worked out once; <= 0 walks nothing.
        std::vector<int> reach(monsters.size(), 0);
        for (std::size_t index = 0; index < monsters.size(); ++index) {
            const auto& aura_monster = monsters[index];
            if (!aura_monster.alive() || !aura_monster.aura || aura_monster.aura_lvl < 1 || !near_players(aura_monster.unit.x, aura_monster.unit.y)) continue;
            if (const auto* skill = game_data->skills.get(aura_monster.aura)) {
                const d2d::rules::CalcEnv env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, aura_monster.stats.level, &rng };
                reach[index] = d2d::rules::eval_calc(game_data->skills, skill->aurarange, env, skill->id, aura_monster.aura_lvl);
            }
        }
        const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
        const auto in_radius = [&](std::size_t index, int target_x, int target_y) {
            return reach[index] > 0
                && d2d::rules::area_reach(target_x - monsters[index].unit.x.subtile(), target_y - monsters[index].unit.y.subtile(), reach[index]);
        };
        const auto takes_foe = [&](std::size_t index, const d2d::rules::Skill& skill, const Foe& foe) {
            if (!foe.alive || !in_radius(index, subtile(foe.x), subtile(foe.y))) return false;
            const auto& aura_monster = monsters[index];
            return d2d::rules::aura_walk_takes(skill.aura_filter, {
                .player = !foe.pet, .dead = false, .ally = aura_monster.align == 2, .in_town = in_town(level),
                .clear_line = filter_line(skill.aura_filter, aura_monster.unit.x, aura_monster.unit.y, foe.x, foe.y),
            });
        };
        // A player foe's hero, and the list a boss's enemy aura puts on it (Holy Freeze's, Conviction's), else null.
        const auto hero_at = [&](const Foe& foe) { return foe.pet || foe.id > -2 || foe.id % 2 != 0 ? nullptr : hero_of((-2 - foe.id) / 2); };
        const auto list_of = [](Hero& hero, const d2d::rules::Skill& skill) -> Hero::BossAura* {
            if (skill.srvdofunc == ServerDoFunction::kHolyFreeze) return &hero.boss_aura;
            if (skill.srvdofunc == ServerDoFunction::kEnemyAura && !skill.auratarget.empty()) return &hero.conviction;
            return nullptr;
        };
        // A merc foe's or a pet foe's Conviction list.
        const auto ally_conviction = [&](const Foe& foe) -> Hero::BossAura* {
            if (!foe.pet) return nullptr;
            for (Hero* hero : heroes) {
                if (foe.hireling) {
                    if (foe.id == -3 - 2 * hero->id) return &hero->merc_conviction;
                    continue;
                }
                for (auto& pet : hero->pets)
                    if (pet.monster.id == foe.id) return &pet.conviction;
            }
            return nullptr;
        };
        // A pet foe's owner and pet (by its monster's id), else nulls.
        const auto pet_of = [&](const Foe& foe) -> std::pair<Hero*, Pet*> {
            if (!foe.pet || foe.hireling) return {};
            for (Hero* hero : heroes)
                for (auto& pet : hero->pets)
                    if (pet.monster.id == foe.id) return { hero, &pet };
            return {};
        };
        // A merc foe's or a pet foe's Holy Freeze list: FUN_005d07c0 passes a monster unit whose MonStats coldeffect
        // is below 0 (0x5d0811..0x5d081d; the hireling and summon rows' is -50, a Hydra's blank), and FUN_0056e970
        // puts it on a monster whose MonStats row isn't npc (+0xd & 1, 0x56e9eb..0x56e9f4) and whose MonStats2 row has
        // isAtt (0x56e9f6..0x56ea08). Neither reads who owns the unit.
        const auto takes_holy_freeze = [&](const Monster& unit) {
            const auto row = std::size_t(unit.type);
            return unit.type >= 0 && row < game_data->monsters.types.size() && chill_pct(*game_data, unit) < 0
                && !(row < game_data->mon_is_npc.size() && game_data->mon_is_npc[row]) && game_data->monsters.types[row].is_att;
        };
        const auto ally_holy_freeze = [&](const Foe& foe) -> Hero::BossAura* {
            if (Pet* pet = pet_of(foe).second) return takes_holy_freeze(pet->monster) ? &pet->holy_freeze : nullptr;
            if (!foe.hireling) return nullptr;
            for (Hero* hero : heroes)
                if (foe.id == -3 - 2 * hero->id) return hero->merc && takes_holy_freeze(*hero->merc) ? &hero->merc_holy_freeze : nullptr;
            return nullptr;
        };
        const auto foe_list = [&](std::size_t foe_at, const d2d::rules::Skill& skill) -> Hero::BossAura* {
            if (Hero* hero = hero_at(foes[foe_at])) return list_of(*hero, skill);
            if (skill.srvdofunc == ServerDoFunction::kHolyFreeze) return ally_holy_freeze(foes[foe_at]);
            return skill.srvdofunc == ServerDoFunction::kEnemyAura && !skill.auratarget.empty() ? ally_conviction(foes[foe_at]) : nullptr;
        };
        // A unit holds one stat list per aura state (FUN_005cedc0 -> FUN_0056e970): a higher level replaces it, an equal
        // one renews it, a lower one is refused, so of two bosses' same enemy aura over a foe (or same friendly aura
        // over a monster) only the highest (the first at a tie: the same values) counts. The pulses stay each caster's own.
        std::vector<std::map<std::string, std::pair<int, std::size_t>>> holder(foes.size());
        std::vector<std::map<std::string, std::pair<int, std::size_t>>> friendly_holder(monsters.size());
        const auto friendly_state = [](const d2d::rules::Skill& skill, bool self) {
            if (self) return !skill.aurastate.empty() ? skill.aurastate : std::to_string(skill.id);
            return !skill.auratarget.empty() ? skill.auratarget
                                             : (!skill.aurastate.empty() ? skill.aurastate : std::to_string(skill.id));
        };
        for (std::size_t index = 0; index < monsters.size(); ++index) {
            const auto& aura_monster = monsters[index];
            if (!aura_monster.alive() || !aura_monster.aura || aura_monster.aura_lvl < 1 || !near_players(aura_monster.unit.x, aura_monster.unit.y)) continue;
            const auto* skill = game_data->skills.get(aura_monster.aura);
            if (!skill) continue;
            if (skill->srvdofunc == ServerDoFunction::kFriendlyAura) {
                for (std::size_t target = 0; target < monsters.size(); ++target) {
                    const auto& monster = monsters[target];
                    // FUN_005cf010 applies a friendly aura directly to its caster via FUN_0056b740 (0x5cf143)
                    // before walking allies via FUN_0056b7e0(check_no_aura=1) with skill->aura_filter (0x5cf224).
                    if (!monster.alive()) continue;
                    if (const auto* type_info = mon_type_at(*game_data, monster.type); target != index
                        && (!in_radius(index, monster.unit.x.subtile(), monster.unit.y.subtile())
                            || !filter_takes(skill->aura_filter, monster, aura_monster.unit.x, aura_monster.unit.y, d2d::rules::friends(aura_monster.align, monster.align))
                            || (type_info && type_info->no_aura)))
                        continue;
                    const std::string state = friendly_state(*skill, target == index);
                    const auto [held, fresh] = friendly_holder[target].try_emplace(state, aura_monster.aura_lvl, index);
                    if (!fresh && aura_monster.aura_lvl > held->second.first) held->second = { aura_monster.aura_lvl, index };
                }
                continue;
            }
            if (reach[index] <= 0) continue;
            const std::string state = skill->auratarget.empty() ? std::to_string(skill->id) : skill->auratarget;
            for (std::size_t at = 0; at < foes.size(); ++at) {
                if (foe_list(at, *skill)) continue;                    // its own list (below)
                if (!takes_foe(index, *skill, foes[at])) continue;
                const auto [held, fresh] = holder[at].try_emplace(state, aura_monster.aura_lvl, index);
                if (!fresh && aura_monster.aura_lvl > held->second.first) held->second = { aura_monster.aura_lvl, index };
            }
        }
        // Conviction's resistances and defense on a foe (`value`: each aurastat's). With `armor`, skill_armor_percent
        // joins it instead (a player's or a merc's: FUN_006223f0 scales its bare defense once by all of them).
        const auto cut = [](Foe& foe, const d2d::rules::Skill& skill, const auto& value, std::int64_t* armor = nullptr) {
            for (std::size_t i = 0; i < skill.aurastat.size(); ++i) {
                switch (skill.aurastat[i]) {
                    case 39: d2d::rules::add_resist(foe.fighter, 0, value(i)); break;       // fireresist: on the total, then the cap
                    case 41: d2d::rules::add_resist(foe.fighter, 1, value(i)); break;       // lightresist
                    case 43: d2d::rules::add_resist(foe.fighter, 2, value(i)); break;       // coldresist
                    case 171:                                                               // skill_armor_percent
                        if (armor) *armor += value(i);
                        else foe.fighter.defense += foe.fighter.defense * value(i) / 100;
                        break;
                    default: break;
                }
            }
        };
        // A player foe as it came in, and its hero's Conviction list on it while the list lasts.
        std::vector<std::optional<d2d::rules::Fighter>> bare(foes.size());
        const auto convict = [&](std::size_t foe_at) {
            Hero* hero = hero_at(foes[foe_at]);
            const Hero::BossAura* list = hero ? &hero->conviction : ally_conviction(foes[foe_at]);
            if (!list) return;
            auto& fighter = foes[foe_at].fighter;
            auto& own = bare[foe_at];
            if (!own) own = fighter;
            fighter.res = own->res; fighter.res_total = own->res_total; fighter.defense = own->defense;
            const auto& held = *list;
            const auto* skill = now_ms < held.until ? game_data->skills.get(held.skill) : nullptr;
            if (!skill) return;
            const d2d::rules::CalcEnv held_env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, held.monster_level, nullptr };
            const auto value = [&](std::size_t stat) { return d2d::rules::eval_calc(game_data->skills, skill->aura_calc[stat], held_env, skill->id, held.level); };
            std::int64_t armor = 0;
            if (!hero) {   // a merc's joins its own armor % (Fighter::armor); a pet's still cuts its defense
                cut(foes[foe_at], *skill, value, own->armor ? &armor : nullptr);
                if (own->armor && armor != 0) fighter.defense = int(own->armor->bare + own->armor->bare * (own->armor->pct + armor) / 100);
                return;
            }
            cut(foes[foe_at], *skill, value, &armor);
            if (armor != 0) fighter.defense = hero->defense(armor);
        };
        for (std::size_t at = 0; at < foes.size(); ++at) convict(at);
        for (std::size_t index = 0; index < monsters.size(); ++index) {
            auto& aura_monster = monsters[index];
            if (!aura_monster.alive() || !aura_monster.aura || aura_monster.aura_lvl < 1 || !near_players(aura_monster.unit.x, aura_monster.unit.y)) continue;
            const auto* skill = game_data->skills.get(aura_monster.aura);
            if (!skill) continue;
            const d2d::rules::CalcEnv env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, aura_monster.stats.level, &rng };
            auto val = [&](const d2d::rules::Calc& calc_row) { return d2d::rules::eval_calc(game_data->skills, calc_row, env, skill->id, aura_monster.aura_lvl); };
            if (skill->srvdofunc == ServerDoFunction::kFriendlyAura) {
                for (std::size_t target = 0; target < monsters.size(); ++target) {
                    auto& monster = monsters[target];
                    const std::string state = friendly_state(*skill, target == index);
                    if (const auto held = friendly_holder[target].find(state); held == friendly_holder[target].end() || held->second.second != index) continue;
                    for (std::size_t i = 0; i < skill->aurastat.size(); ++i) {
                        if (skill->aurastat[i] == 25) monster.aura_dmg += val(skill->aura_calc[i]);     // damagepercent
                        if (skill->aurastat[i] == 119) monster.aura_th += val(skill->aura_calc[i]);     // item_tohit_percent
                        if (skill->aurastat[i] == 68) monster.aura_rate += val(skill->aura_calc[i]);    // attackrate (Fanaticism)
                    }
                }
                continue;
            }
            if (reach[index] <= 0) continue;
            const std::string state = skill->auratarget.empty() ? std::to_string(skill->id) : skill->auratarget;
            for (std::size_t at = 0; at < foes.size(); ++at)
                if (const auto held = holder[at].find(state); held != holder[at].end() && held->second.second == index)
                    cut(foes[at], *skill, [&](std::size_t stat) { return val(skill->aura_calc[stat]); });
            if (now_ms < aura_monster.aura_next) continue;
            // Event 8 files its next pulse whoever is near (FUN_0056fcb0 -> FUN_0056cda0: no room or distance input,
            // tools/emu/boss_pulse_range.py), so a boss skipped past a pulse (no player within 30, its level left)
            // pulses next on its grid, not on the frame it comes back. aura_next 0: its start, a pulse at once (FUN_0056fc50).
            const bool late = aura_monster.aura_next != 0 && aura_due(*skill, aura_monster.aura_lvl, now_ms - 40) != now_ms / 40 * 40;
            aura_monster.aura_next = aura_due(*skill, aura_monster.aura_lvl, now_ms);
            if (late) continue;
            for (std::size_t at = 0; at < foes.size(); ++at) {
                auto* list = foe_list(at, *skill);
                if (!list || !takes_foe(index, *skill, foes[at])) continue;
                auto& held = *list;
                const bool lasts = now_ms < held.until && held.skill == skill->id;
                if (lasts && held.level > aura_monster.aura_lvl) continue;   // refused
                if (!lasts || held.level != aura_monster.aura_lvl) held = { skill->id, aura_monster.aura_lvl };
                held.monster_level = aura_monster.stats.level;              // FUN_005cedc0 sets the stats again
                held.until = aura_monster.aura_next + 40;                   // the frame after its next pulse
                if (skill->srvdofunc == ServerDoFunction::kEnemyAura) convict(at);
                if (const auto [owner, pet] = pet_of(foes[at]); pet && skill->srvdofunc == ServerDoFunction::kHolyFreeze) {
                    Hero& acting = *actor;
                    act_as(*owner);                                         // pet_buffs works its states out as its owner's
                    pet_buffs(*pet);                                        // its stats from the new list
                    act_as(acting);
                }
            }
            if (skill->etype < 0 || skill->etype > 2) continue;
            // FUN_0056e0c0 once a pulse (256ths, on the aura's monster's seed), before the walk:
            // every foe struck takes that roll through FUN_0056c8e0 -> FUN_0057c1e0 -> FUN_0057bf80 / FUN_0057bf10.
            const int rolled = d2d::rules::aura_element_roll(d2d::rules::elem_damage(game_data->skills, *skill, env, aura_monster.aura_lvl, false),
                                                             d2d::rules::elem_damage(game_data->skills, *skill, env, aura_monster.aura_lvl, true), aura_monster.seed);
            const auto slot = std::size_t(skill->etype);
            for (auto& foe : foes)
                if (takes_foe(index, *skill, foe)) {
                    const int raw_fine = aura_monster.stats.prime_evil && foe.fighter.prime_evil_pct != 100 && rolled > 0
                                             ? d2d::rules::mul_div(rolled, foe.fighter.prime_evil_pct, 100)
                                             : rolled;
                    const int mdr_fine = foe.fighter.mdr << 8;
                    const int res = foe.fighter.res[slot];
                    const int abs_pct = foe.fighter.absorb_pct[slot];
                    const int abs_flat = foe.fighter.absorb_flat[slot];
                    const int fine = d2d::rules::elemental_fine(raw_fine, mdr_fine, res, true, abs_pct, abs_flat);
                    const int took = d2d::rules::elemental_took(raw_fine, mdr_fine, res, true, abs_pct, abs_flat);
                    const int clamped = std::max(fine, 0);
                    const int dealt = clamped >> 8;
                    const int frac = clamped & 255;
                    foe.damage += dealt; foe.frac += frac; foe.elemental += dealt;
                    Foe::Blow blow{ dealt, 0, fine > 0, 0, dealt, false, frac, 0 };
                    blow.parts[slot] = { raw_fine >> 8, dealt, res, fine, abs_pct, abs_flat, took };
                    blow.mdr = foe.fighter.mdr;
                    blow.sum = fine;
                    blow.striker = aura_monster.id;
                    foe.blows.push_back(blow);
                    foe.striker_id = aura_monster.id;
                }
        }
    }

// A boss's Holy Freeze list on a pet goes at its frame (its state's end event 12, FUN_00627460), in town too, and
// pet_buffs takes its stats off.
auto Fight::pet_holy_freeze_end(Pet& pet, std::uint32_t now_ms) -> void {
        if (pet.holy_freeze.skill < 0 || now_ms < pet.holy_freeze.until) return;
        pet.holy_freeze = {};
        pet_buffs(pet);
    }

// A magic shrine's missiles from (x, y), at level clvl / 5 (1..8): the
// Storm Shrine's 16 fireballs (FUN_00582da0, missile 62) toward x = +-5k
// subtiles (k 1..4, + for odd k), y 5, -10, 15, -20; the Exploding and
// Poison Shrines' 6 potions (FUN_005830e0 / FUN_00583410, missiles 45 /
// 48) toward (-6, 6), (-6, -6), (0, 6), (0, -6), (6, 6), (6, -6).
// The client makes them all again for the eye (FUN_004bd0c0, FUN_004bd220, FUN_004bd360).

// Each is the operator's (the maker's params +4, param_1[2]: FUN_0059fa30
// takes only a player or monster there; +8, the shrine, is where it starts),
// so it strikes what that player's missiles strike: monsters, and players hostile to the operator (player_missile_hits).
auto Fight::shrine_missiles(int code, float x, float y, int clvl, std::uint32_t now_ms) -> void {
        const int lvl = std::clamp(clvl / 5, 1, 8);
        if (code == 19) {
            const auto found = game_data->missiles.find("fireball");
            const auto found_skill = game_data->skills.by_name.find("Fire Ball");
            if (found == game_data->missiles.end() || found_skill == game_data->skills.by_name.end()) return;
            for (int ring = 1; ring <= 4; ++ring)
                for (const int offset_y : { 5, -10, 15, -20 }) {
                    const float offset_x = float(ring % 2 ? 5 * ring : -5 * ring);
                    launch(found->second, *game_data->skills.get(found_skill->second), lvl, x, y, offset_x / 5, float(offset_y) / 5, found->second.range, now_ms);
                }
            return;
        }
        const auto found = game_data->missiles.find(code == 21 ? "explosivepotion" : "chokinggaspoition");
        if (found == game_data->missiles.end()) return;
        const auto& missile_info = found->second;
        const auto damage = d2d::rules::row_damage(missile_info.etype, missile_info.emin, missile_info.emax, missile_info.emin_lev, missile_info.emax_lev, missile_info.hitshift, missile_info.elen, missile_info.elen_lev, lvl);
        static constexpr std::pair<int, int> kBurst[] = { { -6, 6 }, { -6, -6 }, { 0, 6 }, { 0, -6 }, { 6, 6 }, { 6, -6 } };
        for (const auto& [dx, dy] : kBurst) {
            const float dir_x = float(dx) / 5, dir_y = float(dy) / 5, speed = missile_speed(missile_info, lvl), distance = std::hypot(dir_x, dir_y);
            Missile missile{ &missile_info, x, y, dir_x / distance * speed, dir_y / distance * speed, missile_heading(dir_x, dir_y), now_ms, now_ms + std::uint32_t(std::max(missile_info.range, 1)) * 40, {} };
            missile.friendly = true; missile.caster = actor->id; missile.row = damage; missile.burst = missile_info.hit_par1; missile.level = lvl;
            missile.aim_at = offset_target(x, y, dx, dy);
            seed_made(missile);
            pending.push_back(std::move(missile));
        }
    }

// The potions' hit functions (both rows AlwaysExplode: on a monster or where
// the Range runs out, once): 3 (explosivepotion) the row's damage on every
// monster whose whole subtile is within sHitPar1 of the potion's (FUN_005a9e10's
// walk FUN_0056bad0 -> FUN_0056b7e0 from the missile's path subtile, 0x5a9f74:
// rules::area_reach; a negative sHitPar1 strikes nobody, 0x56b80d;
// tools/emu/potion_burst_reach.py); 2 (chokinggaspoition, FUN_005a9d80 ->
// FUN_005a9370) a ring of HitSubMissile1, chokinggascloud, as burst's case
// 2 makes them: every sHitPar2'th of the 16 ways at its Param1 << 7, every
// sHitPar1'th of the odd ones at its Param2 << 7 (x 75 / 100), each its
// Range plus sHitPar3 x (SubStop - SubStart) frames; a cloud's own row (its
// poison, at the potion's level) on each monster it reaches, once
// (LastCollide).
// 0x5a9f90: 3's: nothing on a touch, the burst at the end.
auto Fight::shrine_potion_burst(Missile& missile, std::uint32_t now_ms) -> void {
        if (!missile.info || !missile.row || missile.frame >= 0) return;
        missile.frame = int(now_ms / 40);
        const auto& potion = *missile.info;
        if (potion.hit_func != 2) {
            // sHitPar1 0 takes the missile's skill calc in game.exe (at least 1), not traced for a shrine's potion: 1 here.
            const int radius = missile.burst != 0 ? missile.burst : 1;
            if (radius <= 0) return;
            const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
            for (std::size_t j = 0; j < monsters.size(); ++j)
                if (monsters[j].targetable() && d2d::rules::area_reach(monsters[j].unit.x.subtile() - at_x, monsters[j].unit.y.subtile() - at_y, radius))
                    land(j, d2d::rules::missile_blow(*missile.row, target_of(j), {}, missile_seed(missile, spawning.game)), true, now_ms, -1);   // a shrine's: no unit of the foes
            for (Hero* struck : heroes)                                   // the operator's foes among the players too
                if (may_strike(*struck) && d2d::rules::area_reach(struck->player.x.subtile() - at_x, struck->player.y.subtile() - at_y, radius))
                    land_on_player(*struck, d2d::rules::missile_blow(*missile.row, player_struck(*struck), {}, missile_seed(missile, spawning.game)));
            return;
        }
        const auto found = potion.hit_sub.empty() ? game_data->missiles.end() : game_data->missiles.find(potion.hit_sub);
        if (found == game_data->missiles.end()) return;
        const auto& cloud_info = found->second;
        const int loops = cloud_info.loop_frames(potion.hit_par3);
        const int frames = cloud_info.range + cloud_info.lev_range * missile.level + loops;
        const auto cloud_row = d2d::rules::row_damage(cloud_info.etype, cloud_info.emin, cloud_info.emax, cloud_info.emin_lev, cloud_info.emax_lev, cloud_info.hitshift,
                                                     cloud_info.elen, cloud_info.elen_lev, missile.level);
        const auto centre = [](float cells) { return (std::floor(cells * 5) + 0.5f) / 5; };
        const auto ways = [&](int first, int step, int velocity) {
            for (int way = first; way < 16; way += step) {
                const float dx = float(kRingWayX[std::size_t(way)]), dy = float(kRingWayY[std::size_t(way)]), span = std::hypot(dx, dy);
                const float speed = missile_speed((velocity << 7) * 75 / 100);
                Missile cloud{ &cloud_info, centre(missile.x), centre(missile.y), dx / span * speed, dy / span * speed, missile_heading(dx, dy), now_ms,
                               now_ms + std::uint32_t(std::max(frames, 1)) * 40, {} };
                cloud.friendly = true; cloud.caster = missile.caster; cloud.level = missile.level;
                cloud.row = cloud_row; cloud.row_cloud = true;
                cloud.aim_at = std::pair{ cloud.x + dx / 5, cloud.y + dy / 5 };
                seed_made(cloud);
                pending.push_back(std::move(cloud));
            }
        };
        ways(0, std::max(potion.hit_par2, 1), cloud_info.param1);
        if (potion.hit_par1 > 0) ways(1, potion.hit_par1, cloud_info.param2);
    }

// The player went to `to`: its monsters come back, the last level's are
// kept as they were; nothing in flight follows. Its monsters come as its
// rooms come into play (rooms_up). A town has a list of its own too: none
// spawn there, but a pet's think makes its young wherever it stands
// (FUN_005b2a00 has no town test), and they stay in the town's list.
auto Fight::enter(const Level* destination) -> void {
        if (in_town(destination)) actor->hit_records.drop_self(player_key());   // FUN_00553570 -> FUN_0057c980: drop records on entering town
        if (destination == mon_level) return;
        if (mon_level) kept[mon_level] = std::move(monsters);
        monsters.clear();
        if (const auto found = kept.find(destination); found != kept.end()) {
            monsters = std::move(found->second);
            kept.erase(found);
        }
        mon_level = destination;
        missiles.clear();
        pending.clear();
        kept_pending.erase(destination);
        kept_missiles.erase(destination);   // what a turn of its own left in flight (take_turn): nothing follows here either
        actor->attack_mon = actor->merc_target = -1;
        actor->hit_records.drop_self(player_key());   // FUN_00553570 -> FUN_0057c980: drop records on area change
        for (auto& pet : actor->pets) { pet.target = -1; pet.target_hero = -1; }
    }

auto Fight::take_turn(const Level* destination) -> void {
        if (destination == mon_level) return;
        if (mon_level) { kept[mon_level] = std::move(monsters); kept_missiles[mon_level] = std::move(missiles); kept_pending[mon_level] = std::move(pending); }
        monsters.clear(); missiles.clear(); pending.clear();
        if (const auto found = kept.find(destination); found != kept.end()) { monsters = std::move(found->second); kept.erase(found); }
        if (const auto found = kept_missiles.find(destination); found != kept_missiles.end()) { missiles = std::move(found->second); kept_missiles.erase(found); }
        if (const auto found = kept_pending.find(destination); found != kept_pending.end()) { pending = std::move(found->second); kept_pending.erase(found); }
        mon_level = destination;
    }

// The player at (x, y) in `here`: the rooms coming into play round
// the player populate (player_moved), their monsters joining `monsters`
// or the level's `kept`, room by room as populate() ran them (FUN_0052d160):
// the room's NPCs take their monster ids (FUN_00552ee0), then its spawns are
// made. `arrived`: just came in through a warp.
// (Named `here` because `level` would shadow the class member.)
auto Fight::rooms_up(const Level& here, float x, float y, bool arrived) -> void {
        spawning.populated.clear();
        static_cast<void>(player_moved(*game_data, spawning, here, x, y, arrived));   // its levels grown: `populated` has them by room
        const auto rooms = std::exchange(spawning.populated, {});
        // Each level's new spawns made in one pass, as the level's batch (spawn_monsters keeps the region's
        // joins across it); then the rooms in populate order, each its NPCs' ids, then its monsters.
        struct Batch { const Level* level; std::size_t from, to; std::vector<Monster> made; std::size_t next = 0; };
        std::vector<Batch> batches;
        for (const auto& room : rooms) {
            if (remote_monsters || room.spawns_to == room.spawns_from) continue;   // the rooms still come up (their objects); the host has the monsters
            auto batch = std::ranges::find(batches, room.level, &Batch::level);
            if (batch == batches.end()) batches.push_back({ room.level, room.spawns_from, room.spawns_to, {} });
            else { batch->from = std::min(batch->from, room.spawns_from); batch->to = std::max(batch->to, room.spawns_to); }
        }
        for (auto& batch : batches) {
            const auto& spawns = spawning.levels[batch.level].spawns;
            const auto& region = std::size_t(batch.level->id) < spawning.regions.size() ? spawning.regions[std::size_t(batch.level->id)] : d2d::rules::Region{};
            batch.made = spawn_monsters(*game_data, std::span(spawns).subspan(batch.from, batch.to - batch.from), region, rng, game_difficulty, game_players(), batch.level->id);
        }
        for (const auto& room : rooms) {
            for (const auto npc : room.npcs) spawning.number_npc(room.level->npcs[npc]);
            const auto batch = std::ranges::find(batches, room.level, &Batch::level);
            if (batch == batches.end()) continue;
            const Level* grown = room.level;
            const auto& spawns = spawning.levels[grown].spawns;
            // A spawn's leader is a `spawns` index (its placement's first); in the level's monster list it's
            // where that spawn landed, which other units made before (a quest's, a birth) and the rows
            // spawn_monsters skips move.
            auto& slots = spawning.levels[grown].spawn_slots;
            slots.resize(spawns.size(), -1);
            // The batch's made monsters before this room's: one per spawn of a row spawn_monsters takes.
            const auto takes = [&](std::size_t index) { return spawns[index].type >= 0 && std::size_t(spawns[index].type) < game_data->mon_npc.size(); };
            std::size_t next = 0;
            for (std::size_t index = batch->from; index < room.spawns_from; ++index) next += takes(index) ? 1 : 0;
            for (std::size_t index = room.spawns_from; index < room.spawns_to && next < batch->made.size(); ++index) {
                if (!takes(index)) continue;                                           // spawn_monsters' skip
                auto& monster = batch->made[next++];
                const auto& list = grown == mon_level ? monsters : kept[grown];       // add_monster's
                if (monster.leader == int(index)) monster.leader = int(list.size());   // its group's first: itself
                else if (monster.leader >= 0) monster.leader = std::size_t(monster.leader) < slots.size() ? slots[std::size_t(monster.leader)] : -1;
                slots[index] = add_monster(std::move(monster), grown);
                // In a SetBoss party (Spawn::party): its owner and group are that leader, made before it.
                if (const int party = spawns[index].party; party >= 0 && std::size_t(party) < slots.size() && slots[std::size_t(party)] >= 0) {
                    auto& joined = grown == mon_level ? monsters : kept[grown];
                    auto& made_one = joined[std::size_t(slots[index])];
                    made_one.leader = slots[std::size_t(party)];
                    made_one.party_owner = joined[std::size_t(made_one.leader)].id;
                }
            }
        }
    }

}  // namespace d2d::game
